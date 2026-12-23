"""HTTP adapter for AI-Based Multimodal Lecture Assistant. Each browser tab owns its own short chat history."""

import base64
import binascii
import io
import os
import secrets
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Annotated
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, StringConstraints, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from config import HAS_GEMINI, WEB_DIR, MAX_HISTORY_TURNS, DEMO_IDS, CACHE_DIR
from ingestion import extract_video_id, prepare_video, from_captions
from lecture_chain import lecture_chain, sessions

app = FastAPI(title="AI-Based Multimodal Lecture Assistant", docs_url=None, redoc_url=None, openapi_url=None)
MAX_BODY = 5 * 1024 * 1024
slots = threading.BoundedSemaphore(2)
calls = {}
mutex = threading.Lock()


def enforce_limit(client, new_video=False):
    # Single-process limits. Add gateway limits when scaling beyond a demo.
    now = time.monotonic()
    with mutex:
        for name in list(calls):
            if not calls[name] or calls[name][-1] <= now - 86400:
                del calls[name]
        plans = [
            ("all", int(os.getenv("REQUESTS_PER_DAY", "100")), 86400),
            ("client-" + client, 8, 60),
        ]
        if new_video:
            plans.append(("new", int(os.getenv("NEW_VIDEOS_PER_DAY", "10")), 86400))
        for name, limit, duration in plans:
            q = calls.get(name, deque())
            while q and q[0] <= now - duration:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(
                    429,
                    "Request limit reached. Wait before trying again, or use a saved lecture if the new-video limit was reached.",
                )
        for name, *_ in plans:
            calls.setdefault(name, deque()).append(now)


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(max_length=700)
    answer: str = Field(max_length=1800)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    youtube_url: str = Field(min_length=1, max_length=1024)


Time = Annotated[float, Field(ge=0, le=86400, allow_inf_nan=False)]
Cue = tuple[
    Time,
    Time,
    Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)
    ],
]


class Query(Selection):
    captions: list[Cue] | None = Field(default=None, min_length=1, max_length=5000)
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=700)
    ]
    timestamp: float | None = Field(default=None, ge=0, le=86400, allow_inf_nan=False)
    history: list[Turn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)
    image: str | None = Field(default=None, max_length=4600000)
    board: bool = False


def decode_screenshot(data, folder):
    try:
        header, encoded = data.split(",", 1)
        if header not in {
            "data:image/png;base64",
            "data:image/jpeg;base64",
            "data:image/webp;base64",
        }:
            raise ValueError()
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 3300000:
            raise ValueError()
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as image:
            if image.width * image.height > 12000000 or getattr(
                image, "is_animated", False
            ):
                raise ValueError()
            image.thumbnail((1600, 1600))
            path = Path(folder) / "frame.png"
            ImageOps.exif_transpose(image).convert("RGB").save(path, format="PNG")
            return path
    except (
        ValueError,
        OSError,
        SyntaxError,
        Image.DecompressionBombError,
        binascii.Error,
    ):
        raise HTTPException(
            400, "Use a PNG, JPEG or WebP screenshot under 3 MB and 12 megapixels."
        ) from None


def process(data, video_id):
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Both study slots are busy. Please try again shortly.")
    sid = secrets.token_hex(24)
    try:
        if isinstance(data, Query) and (data.image or data.board) and not HAS_GEMINI:
            raise HTTPException(
                503, "Image analysis needs Gemini on the server. Try transcript search."
            )
        if not isinstance(data, Query):
            video = prepare_video(video_id)
            return {
                "id": video_id,
                "captions": [
                    [c["start_time"], c["end_time"], c["text"]]
                    for c in video["transcript"]
                ],
            }
        with tempfile.TemporaryDirectory(prefix="lecture-") as tmp:
            image = None
            if data.image:
                image = decode_screenshot(data.image, tmp)
            elif data.board:
                if video_id not in DEMO_IDS:
                    raise HTTPException(400, "This lecture has no saved board.")
                image = WEB_DIR / (
                    "graph.png" if video_id == "XB4MIexjvY0" else "bellman.png"
                )
            if data.captions is not None:
                cues = data.captions
                if any(a >= b for a, b, t in cues) or any(
                    x[0] > y[0] for x, y in zip(cues, cues[1:])
                ):
                    raise HTTPException(400, "Check the order of your caption times.")
                video = from_captions(video_id, cues)
            else:
                video = prepare_video(video_id)
            sessions[sid] = dict(
                history=[t.model_dump() for t in data.history],
                video_id=video_id,
                image_path=None,
                timestamp=None,
            )
            result = lecture_chain.invoke(
                {
                    "session_id": sid,
                    "resources": video,
                    "youtube_url": video_id,
                    "image_path": image,
                    "question": data.question,
                    "timestamp": data.timestamp,
                }
            )
            return {
                key: result[key]
                for key in (
                    "answer",
                    "sources",
                    "retrieval_query",
                    "evidence",
                    "memory_answer",
                )
            }
    except HTTPException:
        raise
    except Exception as exc:
        # Raw SDK exceptions can contain authentication material or request content.
        name = type(exc).__name__
        if name in (
            "RequestBlocked",
            "IpBlocked",
            "TranscriptsDisabled",
            "NoTranscriptFound",
            "VideoUnavailable",
            "AgeRestricted",
            "YouTubeRequestFailed",
            "CouldNotRetrieveTranscript",
            "PoTokenRequired",
        ):
            raise HTTPException(
                422,
                "English captions are unavailable or YouTube blocked this host. Try a sample lecture or import a caption file.",
            ) from None
        if any(
            code in str(exc)
            for code in (
                "API_KEY_INVALID",
                "API key not valid",
                "API_KEY_LEAKED",
                "PERMISSION_DENIED",
            )
        ):
            raise HTTPException(
                503,
                "The server's Gemini key was rejected. Ask the owner to replace it.",
            ) from None
        if "404" in str(exc) and "model" in str(exc).lower():
            raise HTTPException(
                503,
                "Google could not find the configured model. Check the model names in the server settings.",
            ) from None
        if "429" in str(exc) or "RateLimit" in name:
            raise HTTPException(
                429, "Gemini quota reached. Please retry later."
            ) from None
        if isinstance(exc, ValueError) and str(exc).startswith(
            ("This lecture", "No English")
        ):
            raise HTTPException(422, str(exc)) from None
        print("Lecture service error type:", name, flush=True)
        raise HTTPException(
            503,
            "Lecture service unavailable. Retry in a moment or check the server configuration.",
        ) from None
    finally:
        sessions.pop(sid, None)
        slots.release()


async def parse_request(request, schema):
    if (
        request.headers.get("content-type", "").split(";")[0].lower()
        != "application/json"
    ):
        raise HTTPException(415, "Send JSON.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise HTTPException(413, "Request too large.")
        body.extend(chunk)
    try:
        data = schema.model_validate_json(body)
        video_id = extract_video_id(data.youtube_url)
    except (ValidationError, ValueError, IndexError):
        raise HTTPException(
            400, "Check the YouTube URL, question, timestamp and image size."
        ) from None
    new = (
        not getattr(data, "captions", None)
        and video_id not in DEMO_IDS
        and not (CACHE_DIR / video_id / "transcript.json").exists()
    )
    enforce_limit(request.client.host if request.client else "local", new)
    return await run_in_threadpool(process, data, video_id)


@app.middleware("http")
async def response_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/status")
def status():
    return {"mode": "gemini" if HAS_GEMINI else "extractive"}


@app.post("/api/lecture")
async def open_lecture(request: Request):
    return await parse_request(request, Selection)


@app.post("/api/ask")
async def ask(request: Request):
    return await parse_request(request, Query)


@app.get("/")
def home():
    return FileResponse(WEB_DIR / "index.html")


app.mount("/", StaticFiles(directory=str(WEB_DIR)), name="web")
