# similarity search logic
import os

from app.ingestion.embedder import embed_query
from app.retrieval.vector_store import get_collection
from app.retrieval.bm25_search import bm25_search
from app.retrieval.reranker import rerank

RRF_K = 60  # standard constant for reciprocal rank fusion
RERANK_CANDIDATES = int(os.getenv("RERANK_CANDIDATES", "20"))  # how many fused results the reranker looks at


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


def retrieve(query: str, top_k: int = 5) -> list:
    """Hybrid search: fuses dense (semantic) + sparse (keyword) rankings with RRF,
    then a cross-encoder reranks the best candidates and keeps the top_k."""
    dense_results = _dense_search(query, top_k=20)
    sparse_results = bm25_search(query, top_k=20)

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
