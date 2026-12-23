from pathlib import Path
import json
import numpy as np
import os, shutil, tempfile
from functools import lru_cache
from threading import Lock
import re

from urllib.parse import urlparse, parse_qs

from youtube_transcript_api import YouTubeTranscriptApi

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


def fetch_transcript(video_id):

    from requests import Session

    class BoundedSession(Session):
        def request(self, *args, **kwargs):
            kwargs["timeout"] = (5, 15)
            return super().request(*args, **kwargs)

    api = YouTubeTranscriptApi(http_client=BoundedSession())

    transcript = api.fetch(video_id, languages=["en"])

    return [
        {
            "text": snippet.text,
            "start_time": snippet.start,
            "end_time": snippet.start + snippet.duration,
            "duration": snippet.duration,
            "video_id": video_id,
        }
        for snippet in transcript
    ]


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
