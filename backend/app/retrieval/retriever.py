# similarity search logic
from app.ingestion.embedder import embed_query
from app. retrieval.vector_store import get_collection
from app.retrieval.bm25_search import bm25_search

RRF_K = 60 #standard constant for reciprocal rank fusion

def _dense_search(query: str, top_k: int = 20) -> list:
    collection = get_collection()
    query_embedding = embed_query(query)
    results = collection.query(query_embeddings=[query_embedding], n_results=top_k)

    return[
        {
            "id":cid,
            "text":text,
            "source":meta["source"], 
            "page":meta["page"]
        }
        for cid, text, meta in zip(
            results["ids"][0], results["documents"][0], results["metadatas"][0]
        )
    ]

def retrieve(query: str, top_k: int = 5) -> list:
    """Hybrid search: fuses dense (semantic) + sparse (keyword) rankings."""
    dense_results = _dense_search(query, top_k=20)
    sparse_results = bm25_search(query, top_k=20)

    scores = {}
    docs_by_id = {}

    for rank, r in enumerate(dense_results):
        scores[r["id"]] = scores.get(r["id"],0) + 1 / (RRF_K + rank + 1)
        docs_by_id[r["id"]] = r

    for rank, r in enumerate(sparse_results):
        scores[r["id"]] = scores.get(r["id"],0) + 1 / (RRF_K + rank + 1)
        docs_by_id[r["id"]] = r

    ranked_ids = sorted(scores, key=scores.get, reverse=True)[:top_k]
    return [docs_by_id[i] for i in ranked_ids]

if __name__ == "__main__":
    question = "What is the target A1C for most nonpregnant adults with diabetes?"
    for i, r in enumerate(retrieve(question),1):
        print(f"\n ---Match{i} ({r['source']}, page{r['page']})---")
        print(r["text"][:200])