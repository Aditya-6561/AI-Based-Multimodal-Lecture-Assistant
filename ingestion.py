from pathlib import Path
import json
import numpy as np
import os, shutil, tempfile
from functools import lru_cache
from threading import Lock
import re

from urllib.parse import urlparse, parse_qs

import time
import requests
from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError

from langchain_core.documents import Document
from langchain_community.vectorstores import FAISS

from rank_bm25 import BM25Okapi

from config import (
    CACHE_DIR,
    get_embeddings,
    DEMO_IDS,
    DEMO_DIR,
    EMBEDDING_MODEL,
    CHUNK_SIZE,
    CHUNK_OVERLAP,
)


def extract_video_id(url):

    url = url.strip()

    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url):
        return url

    parsed = urlparse(url)

    host = parsed.hostname or ""

    if host == "youtu.be":
        video_id = parsed.path.strip("/").split("/")[0]

    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com"):

        if parsed.path == "/watch":

            video_id = parse_qs(parsed.query).get("v", [""])[0]

        elif parsed.path.startswith(("/shorts/", "/embed/", "/live/")):

            video_id = parsed.path.split("/")[2]

        else:
            raise ValueError("Invalid YouTube URL")

    else:
        raise ValueError("Invalid YouTube URL")

    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("Invalid video ID")

    return video_id


class _Caption(BaseModel):
    text: str
    offset: float = Field(ge=0, allow_inf_nan=False)
    duration: float = Field(ge=0, allow_inf_nan=False)


def fetch_transcript(video_id):

    # Step 1: Read Supadata API key
    key = os.getenv("SUPADATA_API_KEY", "").strip()

    if not key:
        raise HTTPException(
            503,
            "Supadata API key is missing."
        )

    api = "https://api.supadata.ai/v1/transcript"

    # Step 2: Handle Supadata API requests
    def get(endpoint, **params):

        try:
            r = requests.get(
                endpoint,
                headers={"x-api-key": key},
                params=params,
                timeout=(5, 25),
                allow_redirects=False
            )

            if r.status_code == 206:
                raise HTTPException(
                    422,
                    "No existing captions are available."
                )

            if r.status_code == 429:
                raise HTTPException(
                    429,
                    "Supadata rate or credit limit reached."
                )

            if r.status_code not in (200, 202):
                raise HTTPException(
                    502,
                    f"Supadata returned HTTP {r.status_code}."
                )

            data = r.json()

        except (requests.RequestException, ValueError):
            raise HTTPException(
                502,
                "Could not read Supadata's response."
            ) from None

        if not isinstance(data, dict):
            raise HTTPException(
                502,
                "Unexpected Supadata response."
            )

        return data

    # Step 3: Fetch existing YouTube captions
    print(
        "Fetching native captions from Supadata:",
        video_id,
        flush=True
    )

    data = get(
        api,
        url=f"https://www.youtube.com/watch?v={video_id}",
        lang="en",
        mode="native",
        text="false"
    )

    # Step 4: Handle asynchronous responses
    if data.get("jobId"):

        job = api + "/" + data["jobId"]
        deadline = time.monotonic() + 60

        while time.monotonic() < deadline:

            time.sleep(2)

            data = get(job)

            if data.get("status") == "completed":
                data = data.get("result") or data
                break

            if data.get("status") == "failed":
                raise HTTPException(
                    502,
                    "Supadata could not fetch the captions."
                )

        else:
            raise HTTPException(
                504,
                "Caption retrieval timed out."
            )

    # Step 5: Validate transcript response
    rows = data.get("content") if isinstance(data, dict) else None

    if not isinstance(rows, list) or not rows:
        raise HTTPException(
            422,
            "No timestamped captions were returned."
        )

    if str(data.get("lang", "")).lower().split("-")[0] != "en":
        raise HTTPException(
            422,
            "No English captions were returned."
        )

    # Step 6: Convert into our existing transcript format
    transcript = []

    try:
        for row in rows:

            cue = _Caption.model_validate(row)

            if cue.text.strip():

                transcript.append({
                    "text": cue.text.strip(),
                    "start_time": cue.offset / 1000,
                    "end_time": (
                        cue.offset + cue.duration
                    ) / 1000,
                    "duration": cue.duration / 1000,
                    "video_id": video_id
                })

    except ValidationError:
        raise HTTPException(
            502,
            "Invalid Supadata caption data."
        ) from None

    if not transcript:
        raise HTTPException(
            422,
            "The captions were empty."
        )

    return sorted(
        transcript,
        key=lambda cue: cue["start_time"]
    )


def tokenize_text(text):

    return re.findall(r"\b\w+\b", text.lower())


def create_timestamp_chunks(
    transcript, video_id, chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP
):

    chunks = []
    start = 0

    while start < len(transcript):

        end = start
        current_length = 0

        while end < len(transcript):

            text = transcript[end]["text"]

            added_length = len(text)

            if end > start:
                added_length += 1

            if current_length + added_length > chunk_size and end > start:
                break

            current_length += added_length
            end += 1

        segments = transcript[start:end]

        text = " ".join(segment["text"] for segment in segments)

        start_time = segments[0]["start_time"]

        end_time = max(segment["end_time"] for segment in segments)

        chunks.append(
            Document(
                page_content=text,
                metadata={
                    "chunk_id": len(chunks),
                    "video_id": video_id,
                    "start_time": start_time,
                    "end_time": end_time,
                    "duration": end_time - start_time,
                    "source": (
                        f"https://www.youtube.com/watch"
                        f"?v={video_id}&t={int(start_time)}s"
                    ),
                },
            )
        )

        if end == len(transcript):
            break

        overlap_length = 0
        next_start = end

        while next_start > start + 1:

            length = len(transcript[next_start - 1]["text"]) + 1

            if overlap_length + length > chunk_overlap:
                break

            overlap_length += length
            next_start -= 1

        start = max(start + 1, next_start)

    return chunks


# Only plain JSON and numeric matrices are cached. Never unpickle a supplied index.
_lock = Lock()


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _read_vectors(folder, chunks):
    info = _json(folder / "metadata.json")
    if (
        info.get("embedding_model") != EMBEDDING_MODEL
        or info.get("chunk_size") != CHUNK_SIZE
        or info.get("chunk_overlap") != CHUNK_OVERLAP
        or info.get("total_chunks") != len(chunks)
    ):
        return None
    rows = np.load(folder / "vectors.npy", allow_pickle=False)
    if rows.ndim != 2 or rows.shape[0] != len(chunks) or not np.isfinite(rows).all():
        return None
    return rows


def _save(folder, transcript, chunks, rows):
    with tempfile.TemporaryDirectory(dir=CACHE_DIR) as tmp:
        tmp = Path(tmp)
        for name, obj in [
            ("transcript", transcript),
            (
                "chunks",
                [
                    dict(page_content=d.page_content, metadata=d.metadata)
                    for d in chunks
                ],
            ),
            (
                "metadata",
                dict(
                    embedding_model=EMBEDDING_MODEL,
                    chunk_size=CHUNK_SIZE,
                    chunk_overlap=CHUNK_OVERLAP,
                    total_chunks=len(chunks),
                ),
            ),
        ]:
            (tmp / (name + ".json")).write_text(
                json.dumps(obj, ensure_ascii=False), encoding="utf-8"
            )
        np.save(tmp / "vectors.npy", rows, allow_pickle=False)
        folder.mkdir(exist_ok=True)
        for path in tmp.iterdir():
            os.replace(path, folder / path.name)
    # Only evict application-created entries under our runtime cache.
    entries = sorted(
        [
            p
            for p in CACHE_DIR.iterdir()
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", p.name)
            and (p / "vectors.npy").is_file()
            and not p.is_symlink()
        ],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in entries[24:]:
        shutil.rmtree(old, ignore_errors=True)


@lru_cache(maxsize=10)
def _load_video(video_id):
    folder = CACHE_DIR / video_id
    source = DEMO_DIR / video_id if video_id in DEMO_IDS else folder
    transcript = (
        _json(source / "transcript.json")
        if (source / "transcript.json").exists()
        else fetch_transcript(video_id)
    )
    return _index(video_id, transcript, (folder, source))


def _index(video_id, transcript, folders=()):
    if not transcript or not any(tokenize_text(c["text"]) for c in transcript):
        raise ValueError("No English captions were found.")
    if len(transcript) > 5000 or sum(len(s["text"]) for s in transcript) > 52000:
        raise ValueError(
            "This lecture is too long for the hosted demo. Try a shorter lecture."
        )
    chunks = create_timestamp_chunks(transcript, video_id)
    if len(chunks) > 72:
        raise ValueError("This lecture needs too many chunks. Try a shorter video.")
    embeddings = get_embeddings()
    rows = None
    for directory in dict.fromkeys(folders):
        try:
            saved_chunks = _json(directory / "chunks.json")
            if [c["page_content"] for c in saved_chunks] == [
                c.page_content for c in chunks
            ]:
                rows = _read_vectors(directory, chunks)
                if rows is not None:
                    break
        except (OSError, ValueError, TypeError, KeyError):
            continue
    if rows is None:
        rows = np.array(
            embeddings.embed_documents([d.page_content for d in chunks]),
            dtype=np.float32,
        )
        if folders:
            _save(folders[0], transcript, chunks, rows)
    store = FAISS.from_embeddings(
        [(d.page_content, v.tolist()) for d, v in zip(chunks, rows)],
        embeddings,
        metadatas=[d.metadata for d in chunks],
    )
    return dict(
        video_id=video_id,
        transcript=transcript,
        chunks=chunks,
        vector_store=store,
        bm25=BM25Okapi([tokenize_text(d.page_content) for d in chunks]),
    )


@lru_cache(maxsize=4)
def _uploaded(video_id, cues):
    # Key by the full validated contents. Private uploads never replace another user's
    # YouTube index and are not written to the shared disk cache.
    transcript = [
        dict(start_time=a, end_time=b, text=t, duration=b - a, video_id=video_id)
        for a, b, t in cues
    ]
    return _index(video_id, transcript)


def from_captions(video_id, cues):
    with _lock:
        return _uploaded(video_id, tuple(cues))


def prepare_video(youtube_url):
    video_id = extract_video_id(youtube_url)
    with _lock:
        return _load_video(video_id)
