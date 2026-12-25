# AI-Based Multimodal Lecture Assistant

**[▶ Launch the live demo](https://multimodal-lecture-assistant.streamlit.app/)** · [How it works](#how-the-chain-works) · [Run locally](#run-locally)

Ask a question about a YouTube lecture, attach a screenshot of the board, and jump back to the explanation through timestamped citations. A student can ask *“Why is he crossing out the 4?”* without knowing the term *edge relaxation*.

> **Try a sample lecture without any setup**
>
> Open the [live app](https://multimodal-lecture-assistant.streamlit.app/) and select **Dijkstra's Algorithm · 05:40** or **Bellman-Ford Algorithm · 06:04**. Each demo loads a screenshot and timestamp, then submits the first question. Click a citation to replay the explanation or ask a follow-up in the same chat.

**Python · Streamlit · LangChain · Gemini · FAISS · BM25 · Sentence Transformers · FastAPI**

## Example — a question about the board

[![Open the live app to explore the crossed-out 4 at vertex 3 in Dijkstra’s algorithm](web/graph.png)](https://multimodal-lecture-assistant.streamlit.app/)

| | Dijkstra’s algorithm, Abdul Bari |
|---|---|
| Question | Why is he crossing out the 4? |
| Input | The screenshot above and the playback time [05:40](https://www.youtube.com/watch?v=XB4MIexjvY0&t=340s) |
| Expected explanation | The direct path from 1 to 3 costs 4. Going through vertex 2 costs 2 + 1 = 3. Relaxing the edge from 2 to 3 lowers the tentative distance from 4 to 3. |
| Transcript evidence | [05:05–06:13](https://www.youtube.com/watch?v=XB4MIexjvY0&t=305s) covers the selection of vertex 2 and the updates to its neighbors. |
| Follow-up | What happens to vertex 4 next? |

The screenshot identifies the value the student means. The transcript supplies the instructor’s explanation. The citation starts at the first caption in the supporting passage, which can be earlier than the screenshot.

## How the chain works

```mermaid
flowchart TD
    Q[Question, optional screenshot, time and recent chat] --> R[Rewrite a standalone search query]
    R --> D[FAISS semantic retrieval]
    R --> S[BM25 keyword retrieval]
    D --> F[Reciprocal rank fusion]
    S --> F
    F --> X[MiniLM cross-encoder reranking]
    T[Captions near the selected time] --> C[Combine and deduplicate captions]
    X --> C
    C --> G[Gemini answer with source identifiers]
    Q --> G
    G --> L[Validate source IDs and link to YouTube timestamps]
```

- [Ingestion](ingestion.py) reuses cached transcripts or fetches existing English captions through Supadata. It groups complete captions into roughly 1,000-character chunks with up to 200 characters of overlap. It keeps the video ID and time range of each chunk.
- [Retrieval](retrieval.py) fuses the two rankings, scores up to eight candidates with a cross-encoder and keeps four. If a time is specified, it adds nearby captions from a 30-second window on each side. Overlapping passages share each caption only once.
- [The LangChain pipeline](lecture_chain.py) uses the original question, image and up to five prior turns. It maps source identifiers to URLs from retrieved metadata and labels screenshot evidence separately.
- The [Streamlit app](streamlit_app.py) and the [FastAPI backend](app.py) share the same processing function. The [browser interface](web/) uses the API, and the [terminal client](run.py) runs the same chain. Changing lectures resets the conversation.

## Run locally

Use Python 3.12 or 3.13. From the project directory in Windows PowerShell, run the following commands.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.9.1+cpu
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

On Linux or macOS, use `source .venv/bin/activate` and `cp .env.example .env`. On macOS, skip the separate CPU wheel command and install from `requirements.txt`.

**For full Q&A**, set `GOOGLE_API_KEY` in your local `.env` using [Google AI Studio](https://aistudio.google.com/apikey). Keep the file private. The generation and embedding model names can be changed in `.env`.

**For retrieval only**, leave `GOOGLE_API_KEY` empty. The app uses local MiniLM embeddings and returns relevant passages with timestamps. Image interpretation and generated explanations require Gemini. The first run downloads the required local models.

For new YouTube links, set `SUPADATA_API_KEY` in `.env` to fetch captions automatically. The two sample lectures include captions. You can also supply your own timestamped transcript.

### Streamlit

To run the same interface as the [live demo](https://multimodal-lecture-assistant.streamlit.app/), start Streamlit and open [localhost:8501](http://localhost:8501).

```powershell
python -m streamlit run streamlit_app.py
```

### FastAPI and terminal

```powershell
python -m uvicorn app:app --host 127.0.0.1 --port 8080
```

Open [localhost:8080](http://127.0.0.1:8080). Select **Open lecture** to change the video. Upload a photo, paste a screenshot or use a saved board. The clock accepts `10:06` or `606` seconds. Open **Retrieval details** under a response to inspect the search query and source intervals.

For terminal use, run `python run.py`. To use the chain directly, call it from Python in the project directory.

```python
from lecture_chain import lecture_chain

answer = lecture_chain.invoke({
    "session_id": "graph-lesson",
    "youtube_url": "https://www.youtube.com/watch?v=XB4MIexjvY0",
    "question": "Why is he crossing out the 4?",
    "image_path": "web/graph.png",
    "timestamp": 340,
})
print(answer["answer"])
```

## Experiments and tests

The two Colab notebooks document the project's progression. The [baseline](notebooks/01_Vanilla_RAG.ipynb) uses a flattened transcript and vector search. The [multimodal notebook](notebooks/02_Multimodal_RAG.ipynb) compares retrieval strategies, adds temporal context and tests follow-up questions. Set a Colab secret named `GOOGLE_API_KEY` before running them.

```shell
python -m unittest discover -s tests -v
node --test tests/test_web.cjs
```

The Python tests use real local retrieval and mock external model generation and new-video downloads. They cover screenshot handling, citation validity, request checks and caption imports. The JavaScript tests cover YouTube links, timestamps and subtitles. Node.js is only needed for these JavaScript tests.

## Data and limitations

- The examples use Abdul Bari’s [Dijkstra](https://www.youtube.com/watch?v=XB4MIexjvY0) and [Bellman–Ford](https://www.youtube.com/watch?v=FtN3BYH2Zes) lectures. Screenshots and captions belong to their respective creators. Two numeric embedding matrices support these examples. Runtime caches and uploaded images are excluded from Git.
- Automatic fetching sends the video URL to Supadata and requires existing English captions. If captions are unavailable, open **Add transcript (optional)** in Streamlit to paste timestamped text or upload a TXT, SRT, VTT or JSON file. The assistant analyzes captions and the screenshots you provide.
- With Gemini configured, questions, relevant captions, attached images and recent messages can be sent to Google. The app removes temporary screenshot files after each request. Avoid sensitive content.
- A valid citation identifies a retrieved passage. It does not guarantee that a generated claim or calculation is correct. Check the linked explanation, particularly for handwritten edge weights.
- [Optional hosting instructions](docs/hosting.md) describe the separate Modal launcher and usage limits. Running locally does not publish a website.
