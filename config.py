import os
from pathlib import Path
from functools import lru_cache
from dotenv import load_dotenv
from langchain_core.embeddings import Embeddings

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
WEB_DIR = BASE_DIR / "web"
DEMO_DIR = BASE_DIR / "lectures"
DEMO_IDS = {"XB4MIexjvY0", "FtN3BYH2Zes"}
CACHE_DIR = Path(os.environ.get("LECTURE_CACHE", str(BASE_DIR / "cache")))
CACHE_DIR.mkdir(parents=True, exist_ok=True)
CHUNK_SIZE, CHUNK_OVERLAP, MAX_HISTORY_TURNS = 1000, 200, 5
HAS_GEMINI = bool(os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"))
GENERATION_MODEL = os.getenv("GENERATION_MODEL", "gemini-3.1-flash-lite")
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L6-v2")
LOCAL_MODEL = os.getenv("LOCAL_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
EMBEDDING_MODEL = (
    os.getenv("EMBEDDING_MODEL", "models/gemini-embedding-001")
    if HAS_GEMINI
    else "local"
)
os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


@lru_cache(maxsize=1)
def get_llm():
    if not HAS_GEMINI:
        raise RuntimeError("Configure GOOGLE_API_KEY on the server to enable Gemini.")
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=GENERATION_MODEL,
        temperature=0.2,
        max_retries=1,
        timeout=55,
        max_tokens=1400,
    )


class LocalEmbeddings(Embeddings):
    @lru_cache(maxsize=1)
    def _model(self):
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(LOCAL_MODEL, device="cpu")

    def embed_documents(self, texts):
        return (
            self._model()
            .encode(texts, normalize_embeddings=True, show_progress_bar=False)
            .tolist()
        )

    def embed_query(self, text):
        return self.embed_documents([text])[0]


@lru_cache(maxsize=1)
def get_embeddings():
    if EMBEDDING_MODEL == "local":
        return LocalEmbeddings()
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    return GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)
