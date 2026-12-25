import streamlit as st
import base64
import time
from fastapi import HTTPException
from app import Query, process, enforce_limit
from ingestion import extract_video_id
from config import (
    MAX_HISTORY_TURNS,
    WEB_DIR,
    CACHE_DIR,
    DEMO_IDS
)
import uuid
# Load sample lecture
def load_demo(video_id, seconds, filename, prompt):

    url = f"https://www.youtube.com/watch?v={video_id}"

    st.session_state["lecture_url"] = url
    st.session_state[f"time_{url}"] = seconds

    st.session_state["demo"] = {
        "url": url,
        "timestamp": seconds,
        "filename": filename
    }

    st.session_state["demo_question"] = prompt

    st.session_state.messages = []
    st.session_state.history = []
# Page configuration
st.set_page_config(
    page_title="AI-Based Multimodal Lecture Assistant",
    page_icon="🎓",
    layout="wide"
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
    unsafe_allow_html=True
)


# Sidebar
with st.sidebar:

    st.header("Lecture Settings")

    if "lecture_url" not in st.session_state:

        st.session_state["lecture_url"] = (
            "https://www.youtube.com/watch?v=XB4MIexjvY0"
        )

    youtube_url = st.text_input(
        "Enter YouTube URL",
        key="lecture_url"
    )



    st.subheader("📷 Screenshot")

    uploaded_file = st.file_uploader(
        "Upload lecture screenshot",
        type=["png", "jpg", "jpeg", "webp"],
        max_upload_size=3,
        key=f"image_{youtube_url}"
    )

    if uploaded_file is not None:
        st.image(
            uploaded_file,
            caption="Uploaded Screenshot",
            width="stretch"
        )



    st.subheader("⏱️ Video Timestamp")

    timestamp = st.number_input(
        "Timestamp in seconds (optional)",
        min_value=0,
        max_value=86400,
        value=None,
        step=1,
        placeholder="Example: 340",
        key=f"time_{youtube_url}"
    )


    clear_chat = st.button(
        "🗑️ Clear Conversation",
        width="stretch"
    )
# Check whether a sample lecture is active
demo = st.session_state.get("demo")

use_board = bool(
    demo
    and not clear_chat
    and uploaded_file is None
    and youtube_url == demo["url"]
    and timestamp == demo["timestamp"]
)

if use_board:

    st.sidebar.image(
        str(WEB_DIR / demo["filename"]),
        caption="Sample lecture screenshot",
        width="stretch"
    )

else:

    st.session_state.pop("demo", None)
# Main application layout
video_col, chat_col = st.columns(
    [1.1, 1],
    gap="large"
)

# Left panel - Video
with video_col:

    st.subheader("Lecture Player")

    if youtube_url.strip():

        try:

            video_id = extract_video_id(
                youtube_url.strip()
            )

            video_url = (
                f"https://www.youtube.com/watch?v={video_id}"
            )

            st.video(
                video_url,
                start_time=timestamp or 0
            )

            if timestamp is not None:

                minutes, seconds = divmod(
                    int(timestamp), 60
                )

                st.caption(
                    f"Selected timestamp • "
                    f"{minutes:02d}:{seconds:02d}"
                )

            st.link_button(
                "Open on YouTube ↗",
                f"{video_url}&t={int(timestamp or 0)}s",
                width="stretch"
            )

        except (ValueError, IndexError):

            st.warning("Please enter a valid YouTube URL.")


# Right panel - Chat
with chat_col:

    st.subheader("AI Assistant")

    chat_box = st.container(
        height=260,
        border=True,
        autoscroll=True
    )
# Initialize conversation
if (
    "messages" not in st.session_state
    or st.session_state.get("video_url") != youtube_url
    or clear_chat
):

    st.session_state.messages = []
    st.session_state.history = []
    st.session_state.video_url = youtube_url
# Chat input
question = chat_col.chat_input(
    "Ask a question about the lecture...",
    max_chars=700
)
# Automatically submit demo question once
demo_question = st.session_state.pop(
    "demo_question", None
)

if demo_question:
    question = demo_question


# Welcome message
if not st.session_state.messages and not question:

    with chat_box:

        st.markdown("### Explore a sample lecture")

        if uploaded_file is None:

            st.caption(
                "Try a demo with a preloaded screenshot "
                "and timestamp."
            )

            st.button(
                "Dijkstra's Algorithm · 05:40",
                key="dijkstra_demo",
                width="stretch",
                on_click=load_demo,
                args=(
                    "XB4MIexjvY0",
                    340,
                    "graph.png",
                    "Why is the value 4 at vertex 3 "
                    "being crossed out?"
                )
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
                    "using the graph and lecture transcript."
                )
            )

        else:

            st.caption(
                "Your screenshot is ready. "
                "Ask a question about it below."
            )
# Display previous messages
for message in st.session_state.messages:

    with chat_box.chat_message(message["role"]):

        st.markdown(message["content"])

        if "response_time" in message:

            st.caption(
                f"⚡ Generated in {message['response_time']:.2f}s"
                f"  •  {message['passages']} passages retrieved"
            )




if question:

    if not youtube_url.strip():
        st.warning("Please enter a YouTube URL.")
        st.stop()

    with chat_box.chat_message("user"):
        st.markdown(question)

    # Prepare screenshot
    image_data = None

    if uploaded_file is not None:

        encoded_image = base64.b64encode(
            uploaded_file.getvalue()
        ).decode("utf-8")

        image_data = (
            f"data:{uploaded_file.type};base64,"
            f"{encoded_image}"
        )

    # Generate answer
    with chat_box.chat_message("assistant"):

        with st.spinner("Analyzing lecture..."):

            try:

                video_id = extract_video_id(
                    youtube_url.strip()
                )

                request = Query(
                    youtube_url=youtube_url.strip(),
                    question=question,
                    timestamp=timestamp,
                    image=image_data,
                    board=use_board,
                    history=st.session_state.history[
                        -MAX_HISTORY_TURNS:
                    ]
                )

                # Calls our existing RAG chain
                is_new_video = (
    video_id not in DEMO_IDS
    and not (
        CACHE_DIR / video_id / "transcript.json"
    ).is_file()
)               
                enforce_limit(
    st.session_state.rate_limit_id,
    new_video=is_new_video
)
                start_time = time.perf_counter()

                response = process(request, video_id)
                
                response_time = (
                    time.perf_counter() - start_time
                )

                answer = response["answer"]

                st.markdown(answer)

                st.caption(
                    f"⚡ Generated in {response_time:.2f}s"
                    f"  •  {len(response['evidence'])} passages retrieved"
                )

                # Show retrieval details
                with st.expander("🔍 Retrieval Details"):

                    st.write(
                        "Rewritten Query:",
                        response["retrieval_query"]
                    )

                    st.write(
                        "Retrieved passages:",
                        len(response["evidence"])
                    )

                # Save conversation
                st.session_state.messages.extend([
                    {
                        "role": "user",
                        "content": question
                    },
                    {
    "role": "assistant",
    "content": answer,
    "response_time": response_time,
    "passages": len(response["evidence"])
}
                ])

                st.session_state.history.append({
                    "question": question,
                    "answer": response["memory_answer"][:1800]
                })

            except HTTPException as e:
                st.error(e.detail)

            except ValueError:
                st.error("Please check your URL and inputs.")

            except Exception:
                st.error("Unable to generate an answer. Please retry.")