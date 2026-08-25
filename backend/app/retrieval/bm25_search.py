from rank_bm25 import BM25Okapi
from app.retrieval.vector_store import get_collection

_bm25 = None
_bm25_ids = None
_bm25_documents = None
_bm25_metadatas = None

def _build_bm25_index():
    global _bm25, _bm25_ids, _bm25_documents, _bm25_metadatas
    collection = get_collection()
    data = collection.get(include=["documents","metadatas"])
    _bm25_ids = data["ids"]
    _bm25_documents = data["documents"]
    _bm25_metadatas = data["metadatas"]
    tokenized = [doc.lower().split() for doc in _bm25_documents]
    _bm25 = BM25Okapi(tokenized)

def bm25_search(query: str, top_k: int = 20) -> list:
    """Keyword search - catches exact terms dense search might miss."""
    if _bm25 is None:
        _build_bm25_index()

    scores = _bm25.get_scores(query.lower().split())
    ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]

    return[
        {
            "id": _bm25_ids[i],
            "text": _bm25_documents[i],
            "source": _bm25_metadatas[i]["source"],
            "page": _bm25_metadatas[i]["page"],
        }
        for i in ranked
    ]