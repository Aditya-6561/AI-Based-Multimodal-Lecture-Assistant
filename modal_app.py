"""One Python web service. Only the named application files go into its image."""

from pathlib import Path
import modal

NAME = "lecturelens-rag"
SECRET = "lecturelens-rag-gemini"
app = modal.App(NAME)
root = Path(__file__).resolve().parent
# Avoid uploading the working directory, notebooks, .env files or local caches.
image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libgomp1")
    .pip_install("torch==2.9.1+cpu", index_url="https://download.pytorch.org/whl/cpu")
    .pip_install_from_requirements(str(root / "requirements.txt"))
    .env(
        {
            "HF_HUB_DISABLE_XET": "1",
            "OMP_NUM_THREADS": "2",
            "TOKENIZERS_PARALLELISM": "false",
        }
    )
    .run_commands(
        'python -c "from sentence_transformers import CrossEncoder, SentenceTransformer; '
        "CrossEncoder('cross-encoder/ms-marco-MiniLM-L6-v2',device='cpu'); "
        "SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2',device='cpu')\""
    )
    .env({"HF_HUB_OFFLINE": "1", "LECTURE_CACHE": "/tmp/lecture-cache"})
)
FILES = [
    "app.py",
    "config.py",
    "ingestion.py",
    "lecture_chain.py",
    "retrieval.py",
    "requirements.txt",
    "web/app.js",
    "web/study.js",
    "web/index.html",
    "web/style.css",
    "web/icon.svg",
    "web/dm-sans.ttf",
    "web/dm-sans-LICENSE.txt",
    "web/lessons.json",
    "web/graph.png",
    "web/bellman.png",
]
for vid in ("XB4MIexjvY0", "FtN3BYH2Zes"):
    FILES.extend(
        f"lectures/{vid}/{f}"
        for f in ("transcript.json", "chunks.json", "metadata.json", "vectors.npy")
    )
for f in FILES:
    image = image.add_local_file(root / f, "/root/" + f)


@app.function(
    image=image,
    max_containers=1,
    cpu=2,
    memory=3072,
    timeout=155,
    scaledown_window=90,
    secrets=[modal.Secret.from_name(SECRET, required_keys=["GOOGLE_API_KEY"])],
)
@modal.concurrent(max_inputs=8)
@modal.asgi_app()
def website():
    from app import app as api

    return api
