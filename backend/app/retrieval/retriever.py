# similarity search logic
import os
import re

from app.ingestion.embedder import embed_query
from app.retrieval.vector_store import get_collection
from app.retrieval.bm25_search import bm25_search
from app.retrieval.reranker import rerank

RRF_K = 60  # standard constant for reciprocal rank fusion
RERANK_CANDIDATES = int(os.getenv("RERANK_CANDIDATES", "20"))  # how many fused results the reranker looks at
EXCLUDE_REFERENCES = os.getenv("EXCLUDE_REFERENCES", "true").lower() in ("1", "true", "yes")
FETCH_K = 30   # over-fetch per search so enough real content is left after dropping reference pages
KEEP_K = 20    # per-search results kept (after the filter) for fusion
TOP_K = int(os.getenv("RETRIEVE_TOP_K", "5"))  # chunks finally sent to the model (set RETRIEVE_TOP_K=8 in .env)

_CITATION = re.compile(r"\b(?:19|20)\d{2};\d+")  # "Diabetes Care 2011;34:1660" style journal citations


def is_reference_chunk(text: str) -> bool:
    """Bibliography pages match topic keywords but contain no guidance, so they waste top-k slots.
    True for chunks that start with 'References', or are almost all citations without any recommendation text."""
    t = (text or "").lstrip()
    if t[:10].lower().startswith("references"):
        return True
    return len(_CITATION.findall(t)) >= 8 and "recommend" not in t.lower()


def _dense_search(query: str, top_k: int = 20) -> list:
    collection = get_collection()
    query_embedding = embed_query(query)
    results = collection.query(query_embeddings=[query_embedding], n_results=top_k)

    return [
        {
            "id": cid,
            "text": text,
            "source": meta["source"],
            "page": meta["page"],
        }
        for cid, text, meta in zip(
            results["ids"][0], results["documents"][0], results["metadatas"][0]
        )
    ]


def _drop_references(results: list) -> list:
    if not EXCLUDE_REFERENCES:
        return results[:KEEP_K]
    return [r for r in results if not is_reference_chunk(r["text"])][:KEEP_K]


def retrieve(query: str, top_k: int = TOP_K) -> list:
    """Hybrid search: fuses dense (semantic) + sparse (keyword) rankings with RRF,
    then a cross-encoder reranks the best candidates and keeps the top_k.
    Bibliography chunks are dropped before fusion."""
    dense_results = _drop_references(_dense_search(query, top_k=FETCH_K))
    sparse_results = _drop_references(bm25_search(query, top_k=FETCH_K))

    scores = {}
    docs_by_id = {}

    for rank, r in enumerate(dense_results):
        scores[r["id"]] = scores.get(r["id"], 0) + 1 / (RRF_K + rank + 1)
        docs_by_id[r["id"]] = r

    for rank, r in enumerate(sparse_results):
        scores[r["id"]] = scores.get(r["id"], 0) + 1 / (RRF_K + rank + 1)
        docs_by_id[r["id"]] = r

    ranked_ids = sorted(scores, key=scores.get, reverse=True)[:max(RERANK_CANDIDATES, top_k)]
    candidates = [docs_by_id[i] for i in ranked_ids]
    return rerank(query, candidates, top_k=top_k)


if __name__ == "__main__":
    question = "What is the target A1C for most nonpregnant adults with diabetes?"
    for i, r in enumerate(retrieve(question), 1):
        print(f"\n ---Match{i} ({r['source']}, page{r['page']}, rerank={r.get('rerank_score', 'off'):.3f})---"
              if 'rerank_score' in r else f"\n ---Match{i} ({r['source']}, page{r['page']})---")
        print(r["text"][:200])
