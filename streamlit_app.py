import base64
import html
import json
import re
import time
import uuid
from hashlib import sha256

import streamlit as st
from fastapi import HTTPException
from app import Query, process, enforce_limit
from ingestion import extract_video_id
from config import MAX_HISTORY_TURNS, WEB_DIR, CACHE_DIR, DEMO_IDS

# Read timestamps from YouTube's transcript panel and standard subtitle files.
_CLOCK = r"(?:\d{1,2}:)?\d{1,3}:[0-5]\d(?:[.,]\d{1,3})?"
_LINE = re.compile(rf"^\[?({_CLOCK})\]?(?!\d)\s*(.*)$")
_RANGE = re.compile(rf"^({_CLOCK})\s*-->\s*({_CLOCK})(?:\s+.*)?$")
_VTT_TAG = re.compile(
    r"</?(?:c|v|i|b|u|lang|ruby|rt)(?:[.\s][^>]*)?>|<" + _CLOCK + r">", re.I
)


def seconds(clock):
    parts = clock.replace(",", ".").split(":")
    if len(parts) == 3 and int(parts[1]) >= 60:
        raise ValueError("Check the minutes in your caption timestamps.")
    value = 0.0
    for part in parts:
        value = value * 60 + float(part)
    return value


def read_youtube_text(text):
    """Copied captions can have a timestamp above or beside the spoken words."""
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or re.match(r"^Chapter \d+\s*:", line, re.I):
            continue
        match = _LINE.match(line)
        if match:
            t = seconds(match[1])
            if lines and t < lines[-1][0]:
                raise ValueError("Paste the captions in chronological order.")
            if not lines or t != lines[-1][0]:
                lines.append((t, []))
            line = match[2]
        if lines and line:
            lines[-1][1].append(line)

    # YouTube displays start times only. Keep each start intact for citations.
    for i, (t, words) in enumerate(lines):
        end = lines[i + 1][0] if i + 1 < len(lines) else min(t + 3, 86400)
        if words:
            yield t, end, " ".join(words)


def read_subtitles(text):
    for block in re.split(r"\n[ \t]*\n", text):
        lines = block.strip().splitlines()
        if not lines or lines[0].startswith(("NOTE", "STYLE", "REGION")):
            continue
        if lines[0].startswith("WEBVTT"):
            lines = lines[1:]
            if not any("-->" in line for line in lines):
                continue
        i = 0 if "-->" in lines[0] else 1
        match = _RANGE.match(lines[i].strip()) if i < len(lines) else None
        if not match:
            raise ValueError("Check the timestamp ranges in your SRT or VTT file.")
        words = " ".join(lines[i + 1 :])
        words = html.unescape(_VTT_TAG.sub("", words)).strip()
        if words:
            yield seconds(match[1]), seconds(match[2]), words


def read_json_captions(text, video_id):
    rows = json.loads(text)
    if not isinstance(rows, list):
        raise ValueError("Use a JSON list of timestamped captions.")
    for row in rows:
        if isinstance(row, dict):
            if row.get("video_id") and row["video_id"] != video_id:
                raise ValueError(
                    "The JSON belongs to another video. Check the YouTube URL."
                )
            start = row.get("start_time", row.get("start"))
            end = row.get("end_time", row.get("end"))
            if end is None and "duration" in row:
                end = float(start) + float(row["duration"])
            yield start, end, row.get("text")
        elif isinstance(row, list) and len(row) == 3:
            yield tuple(row)
        else:
            raise ValueError(
                "Each JSON caption needs a start time, an end time and text."
            )


def parse_captions(text, video_id, file_name=""):
    text = text.lstrip("\ufeff").strip().replace("\r\n", "\n").replace("\r", "\n")
    name = file_name.lower()
    if name.endswith(".json") or text.startswith(("[{", "[[", "[\n")):
        rows = read_json_captions(text, video_id)
    elif (
        name.endswith((".srt", ".vtt"))
        or text.startswith("WEBVTT")
        or "-->" in text[:180]
    ):
        rows = read_subtitles(text)
    else:
        rows = read_youtube_text(text)

    cues = []
    size = 0
    try:
        for start, end, words in rows:
            start, end = float(start), float(end)
            if not 0 <= start < end <= 86400:
                raise ValueError(
                    "Each caption needs increasing start and end times within 24 hours."
                )
            if not isinstance(words, str) or not 0 < len(words.strip()) <= 1500:
                raise ValueError(
                    "Each caption needs 1 to 1,500 characters. Keep the timestamps visible."
                )
            size += len(words.strip())
            if len(cues) >= 5000 or size > 52000:
                raise ValueError(
                    "Use a shorter excerpt with up to 5,000 captions and 52,000 text characters."
                )
            cues.append((start, end, words.strip()))
    except (json.JSONDecodeError, TypeError, OverflowError, RecursionError):
        raise ValueError("Check your caption file and its timestamp format.") from None
    if not cues:
        raise ValueError(
            "Include timestamps in the transcript, such as 0:05 followed by the spoken words."
        )
    return sorted(cues, key=lambda cue: cue[0])


def transcript_input(url):
    """Only the current video's captions may override automatic fetching."""
    if not url.strip():
        return None, None
    try:
        vid = extract_video_id(url.strip())
    except (ValueError, IndexError):
        return None, None

    with st.expander("Add transcript (optional)"):
        st.caption(
            "If automatic loading fails, open the video description on YouTube, select Show transcript and copy the lines with timestamps."
        )
        st.link_button(
            "Open lecture on YouTube", f"https://www.youtube.com/watch?v={vid}"
        )
        pasted = st.text_area(
            "Paste a timestamped transcript",
            key=f"transcript_text_{vid}",
            placeholder="0:00 Introduction\n0:08 The first example ...",
            height=112,
            max_chars=160000,
        )
        upload = st.file_uploader(
            "Or upload captions",
            type=["txt", "srt", "vtt", "json"],
            max_upload_size=1,
            key=f"transcript_file_{vid}",
        )
        st.caption(
            "Added captions replace automatic retrieval for this video. Caption text may be sent to Gemini for indexing and answers."
        )
    if upload is None and not pasted.strip():
        return None, None
    if upload is not None and pasted.strip():
        return (
            None,
            "Use either pasted text or an uploaded caption file. Clear one to continue.",
        )
    try:
        text = upload.getvalue().decode("utf-8-sig") if upload is not None else pasted
        cues = parse_captions(text, vid, upload.name if upload is not None else "")
    except UnicodeDecodeError:
        return None, "Save your captions as a UTF-8 text file."
    except ValueError as error:
        # Parser errors from malformed numeric fields may contain private text.
        if str(error).startswith(
            ("Check ", "Use ", "Each ", "Include ", "Paste ", "The JSON ")
        ):
            return None, str(error)
        return None, "Check that your timestamps are valid numbers."
    st.success(f"{len(cues)} captions ready")
    return cues, None


# Load sample lecture
def load_demo(video_id, seconds, filename, prompt):

    url = f"https://www.youtube.com/watch?v={video_id}"

    st.session_state["lecture_url"] = url
    st.session_state[f"time_{url}"] = seconds

    st.session_state["demo"] = {"url": url, "timestamp": seconds, "filename": filename}

    st.session_state["demo_question"] = prompt

    st.session_state.messages = []
    st.session_state.history = []


# Page configuration
st.set_page_config(
    page_title="AI-Based Multimodal Lecture Assistant", page_icon="🎓", layout="wide"
)
# Unique identifier for each browser session
if "rate_limit_id" not in st.session_state:
    st.session_state.rate_limit_id = uuid.uuid4().hex
st.markdown(
    """
    <h2 style="font-weight:700; margin-bottom:0;">
        Multimodal
        <span style="color:#2DD4BF;">
            Lecture Assistant
        </span>
    </h2>

    <p style="color:#94A3B8; font-size:15px;">
        Watch lectures, ask questions and explore
        explanations with timestamped references.
    </p>
    """,
    unsafe_allow_html=True,
)


# Sidebar
with st.sidebar:

    st.header("Lecture Settings")

    if "lecture_url" not in st.session_state:

        st.session_state["lecture_url"] = "https://www.youtube.com/watch?v=XB4MIexjvY0"

    youtube_url = st.text_input("Enter YouTube URL", key="lecture_url")

    captions, caption_error = transcript_input(youtube_url)
    if caption_error:
        st.error(caption_error)
    caption_id = sha256(repr(captions).encode()).hexdigest() if captions else None

    st.subheader("📷 Screenshot")
    uploaded_file = st.file_uploader(
        "Upload lecture screenshot",
        type=["png", "jpg", "jpeg", "webp"],
        max_upload_size=3,
        key=f"image_{youtube_url}",
    )

    if uploaded_file is not None:
        st.image(uploaded_file, caption="Uploaded Screenshot", width="stretch")

    st.subheader("⏱️ Video Timestamp")

    timestamp = st.number_input(
        "Timestamp in seconds (optional)",
        min_value=0,
        max_value=86400,
        value=None,
        step=1,
        placeholder="Example: 340",
        key=f"time_{youtube_url}",
    )

    clear_chat = st.button("🗑️ Clear Conversation", width="stretch")
# Check whether a sample lecture is active
demo = st.session_state.get("demo")

use_board = bool(
    demo
    and not clear_chat
    and not captions
    and not caption_error
    and uploaded_file is None
    and youtube_url == demo["url"]
    and timestamp == demo["timestamp"]
)

if use_board:

    st.sidebar.image(
        str(WEB_DIR / demo["filename"]),
        caption="Sample lecture screenshot",
        width="stretch",
    )

else:

    st.session_state.pop("demo", None)
# Main application layout
video_col, chat_col = st.columns([1.1, 1], gap="large")

# Left panel - Video
with video_col:

    st.subheader("Lecture Player")

    if youtube_url.strip():

        try:

            video_id = extract_video_id(youtube_url.strip())

            video_url = f"https://www.youtube.com/watch?v={video_id}"

            st.video(video_url, start_time=timestamp or 0)

            if timestamp is not None:

                minutes, seconds = divmod(int(timestamp), 60)

                st.caption(f"Selected timestamp • " f"{minutes:02d}:{seconds:02d}")

            st.link_button(
                "Open on YouTube ↗",
                f"{video_url}&t={int(timestamp or 0)}s",
                width="stretch",
            )

        except (ValueError, IndexError):

            st.warning("Please enter a valid YouTube URL.")


# Right panel - Chat
with chat_col:

    st.subheader("AI Assistant")

    chat_box = st.container(height=260, border=True, autoscroll=True)
# Never send a previous video's answer as context for a different transcript.
if st.session_state.get("video_url") != youtube_url or clear_chat:
    st.session_state.pop("retry_caption_question", None)

if (
    "messages" not in st.session_state
    or st.session_state.get("video_url") != youtube_url
    or clear_chat
    or st.session_state.get("caption_id") != caption_id
):

    st.session_state.messages = []
    st.session_state.history = []
    st.session_state.video_url = youtube_url
    st.session_state.caption_id = caption_id
# Chat input
question = chat_col.chat_input(
    "Ask a question about the lecture...", max_chars=700, disabled=bool(caption_error)
)
# Automatically submit demo question once
demo_question = st.session_state.pop("demo_question", None)

if demo_question:
    question = demo_question


# Welcome message
if not st.session_state.messages and not question:

    with chat_box:

        if caption_error:
            st.info(
                "Check the transcript in Lecture Settings or remove it to use automatic loading."
            )
        elif captions:
            st.markdown("### Transcript ready")
            st.caption(
                "Ask about this lecture, or add a screenshot and a timestamp for a specific moment."
            )
            previous = st.session_state.get("retry_caption_question")
            if previous:
                st.text(previous)
                if st.button(
                    "Retry with transcript", key="retry_captions", type="primary"
                ):
                    question = previous
        elif uploaded_file is None:
            st.markdown("### Explore a sample lecture")
            st.caption("Try a demo with a preloaded screenshot " "and timestamp.")

            st.button(
                "Dijkstra's Algorithm · 05:40",
                key="dijkstra_demo",
                width="stretch",
                on_click=load_demo,
                args=(
                    "XB4MIexjvY0",
                    340,
                    "graph.png",
                    "Why is the value 4 at vertex 3 " "being crossed out?",
                ),
            )

            st.button(
                "Bellman-Ford Algorithm · 06:04",
                key="bellman_demo",
                width="stretch",
                on_click=load_demo,
                args=(
                    "FtN3BYH2Zes",
                    364,
                    "bellman.png",
                    "During the second iteration, which "
                    "incoming edge improves the distance "
                    "of vertex 2? Explain the calculation "
                    "using the graph and lecture transcript.",
                ),
            )

        else:

            st.caption("Your screenshot is ready. " "Ask a question about it below.")
# Display previous messages
for message in st.session_state.messages:

    with chat_box.chat_message(message["role"]):

        st.markdown(message["content"])

        if "response_time" in message:

            st.caption(
                f"⚡ Generated in {message['response_time']:.2f}s"
                f"  •  {message['passages']} passages retrieved"
            )


if question and not caption_error:
    # When the automatic fetch failed, the new-video slot was already counted.
    # A retry with captions still uses the ordinary question limits.
    retrying = st.session_state.pop("retry_caption_question", None) is not None

    if not youtube_url.strip():
        st.warning("Please enter a YouTube URL.")
        st.stop()

    with chat_box.chat_message("user"):
        st.markdown(question)

    # Prepare screenshot
    image_data = None

    if uploaded_file is not None:

        encoded_image = base64.b64encode(uploaded_file.getvalue()).decode("utf-8")

        image_data = f"data:{uploaded_file.type};base64," f"{encoded_image}"

    # Generate answer
    with chat_box.chat_message("assistant"):

        with st.spinner("Analyzing lecture..."):

            try:

                video_id = extract_video_id(youtube_url.strip())

                request = Query(
                    youtube_url=youtube_url.strip(),
                    question=question,
                    timestamp=timestamp,
                    image=image_data,
                    board=use_board,
                    captions=captions,
                    history=st.session_state.history[-MAX_HISTORY_TURNS:],
                )

                # Count new custom indexes once per session, not once per follow-up.
                if captions:
                    index_id = (video_id, caption_id)
                    is_new_video = (
                        not retrying
                        and index_id
                        not in st.session_state.get("indexed_captions", set())
                    )
                else:
                    is_new_video = (
                        video_id not in DEMO_IDS
                        and not (CACHE_DIR / video_id / "transcript.json").is_file()
                    )
                enforce_limit(st.session_state.rate_limit_id, new_video=is_new_video)
                start_time = time.perf_counter()

                response = process(request, video_id)

                response_time = time.perf_counter() - start_time

                if captions:
                    st.session_state.setdefault("indexed_captions", set()).add(index_id)
                answer = response["answer"]

                st.markdown(answer)

                st.caption(
                    f"⚡ Generated in {response_time:.2f}s"
                    f"  •  {len(response['evidence'])} passages retrieved"
                )

                # Show retrieval details
                with st.expander("🔍 Retrieval Details"):

                    st.write("Rewritten Query:", response["retrieval_query"])

                    st.write("Retrieved passages:", len(response["evidence"]))

                # Save conversation
                st.session_state.messages.extend(
                    [
                        {"role": "user", "content": question},
                        {
                            "role": "assistant",
                            "content": answer,
                            "response_time": response_time,
                            "passages": len(response["evidence"]),
                        },
                    ]
                )

                st.session_state.history.append(
                    {"question": question, "answer": response["memory_answer"][:1800]}
                )

            except HTTPException as e:
                if (
                    not captions
                    and e.status_code == 422
                    and "caption" in str(e.detail).lower()
                ):
                    st.session_state.retry_caption_question = question
                    # The API groups multiple caption errors. Show only safe,
                    # recognizable causes when the original exception is available.
                    cause = type(e.__context__).__name__
                    if cause in {"RequestBlocked", "IpBlocked"}:
                        problem = "YouTube blocked the server's caption request."
                    elif cause == "NoTranscriptFound":
                        problem = "No matching English transcript was found."
                    elif cause == "TranscriptsDisabled":
                        problem = "Captions are disabled for this video."
                    else:
                        problem = "The lecture captions could not be loaded."
                    st.warning(
                        f"{problem} In Lecture Settings, open "
                        "**Add transcript (optional)**. Paste the timestamped transcript "
                        "or upload captions, then click **Retry with transcript**."
                    )
                else:
                    st.error(e.detail)

            except ValueError:
                st.error("Please check your URL and inputs.")

            except Exception:
                st.error("Unable to generate an answer. Please retry.")
