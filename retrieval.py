import numpy as np


from collections import defaultdict
from functools import lru_cache


from langchain_core.documents import Document

from ingestion import tokenize_text
from config import RERANKER_MODEL


@lru_cache(maxsize=1)
def get_reranker():
    import torch
    from sentence_transformers import CrossEncoder

    torch.set_num_threads(2)

    device = "cuda" if torch.cuda.is_available() else "cpu"

    print("Loading reranker on:", device)

    return CrossEncoder(RERANKER_MODEL, device=device)


def retrieve_bm25(question, resources, k=8):

    scores = resources["bm25"].get_scores(tokenize_text(question))

    ranked_indices = np.argsort(scores)[::-1]

    top_indices = [idx for idx in ranked_indices if scores[idx] > 0][:k]

    return [resources["chunks"][idx] for idx in top_indices]


def reciprocal_rank_fusion(ranked_lists, rrf_k=60, top_k=8):

    fused_scores = defaultdict(float)

    document_map = {}

    for ranked_docs in ranked_lists:

        for rank, doc in enumerate(ranked_docs, start=1):

            chunk_id = doc.metadata["chunk_id"]

            document_map[chunk_id] = doc

            fused_scores[chunk_id] += 1 / (rrf_k + rank)

    ranked_ids = sorted(fused_scores, key=fused_scores.get, reverse=True)

    return [document_map[chunk_id] for chunk_id in ranked_ids[:top_k]]


def retrieve_hybrid(question, resources):

    dense_docs = resources["vector_store"].similarity_search(question, k=8)

    sparse_docs = retrieve_bm25(question, resources, k=8)

    return reciprocal_rank_fusion([dense_docs, sparse_docs], top_k=8)


def rerank_documents(question, docs, top_k=4):

    if not docs:
        return []

    pairs = [(question, doc.page_content) for doc in docs]

    scores = get_reranker().predict(pairs, show_progress_bar=False)

    ranked_results = sorted(
        zip(docs, scores), key=lambda item: float(item[1]), reverse=True
    )

    return [doc for doc, score in ranked_results[:top_k]]


def retrieve_temporal_context(resources, timestamp, window=30):

    start = max(0, timestamp - window)
    end = timestamp + window

    segments = [
        segment
        for segment in resources["transcript"]
        if segment["start_time"] <= end and segment["end_time"] >= start
    ]

    if not segments:
        return []

    start_time = segments[0]["start_time"]

    end_time = max(segment["end_time"] for segment in segments)

    video_id = resources["video_id"]

    if sum(len(c["text"]) for c in segments) > 3800:
        return []
    return [
        Document(
            page_content=" ".join(s["text"] for s in segments),
            metadata={
                "video_id": video_id,
                "start_time": start_time,
                "end_time": end_time,
                "retrieval_type": "temporal",
                "source": (
                    f"https://www.youtube.com/watch"
                    f"?v={video_id}&t={int(start_time)}s"
                ),
            },
        )
    ]


def deduplicate_context(docs, resources):

    used_segments = set()
    unique_docs = []

    transcript = resources["transcript"]
    video_id = resources["video_id"]

    for doc in docs:

        start = doc.metadata["start_time"]
        end = doc.metadata["end_time"]

        segments = []

        for idx, segment in enumerate(transcript):

            if (
                segment["start_time"] >= start - 1e-6
                and segment["end_time"] <= end + 1e-6
                and idx not in used_segments
            ):

                segments.append((idx, segment))
                used_segments.add(idx)

        groups = []

        for idx, segment in segments:

            if not groups or idx != groups[-1][-1][0] + 1:

                groups.append([])

            groups[-1].append((idx, segment))

        for group in groups:

            captions = [segment for idx, segment in group]

            actual_start = captions[0]["start_time"]

            actual_end = max(s["end_time"] for s in captions)

            metadata = doc.metadata.copy()

            metadata.update(
                {
                    "start_time": actual_start,
                    "end_time": actual_end,
                    "duration": actual_end - actual_start,
                    "source": (
                        f"https://www.youtube.com/watch"
                        f"?v={video_id}&t={int(actual_start)}s"
                    ),
                }
            )

            unique_docs.append(
                Document(
                    page_content=" ".join(s["text"] for s in captions),
                    metadata=metadata,
                )
            )

    return unique_docs


def retrieve_context(question, resources, timestamp=None, window=30):

    candidates = retrieve_hybrid(question, resources)

    docs = rerank_documents(question, candidates)

    if timestamp is not None:

        temporal_docs = retrieve_temporal_context(resources, timestamp, window)

        docs = temporal_docs + docs

    return deduplicate_context(docs, resources)
