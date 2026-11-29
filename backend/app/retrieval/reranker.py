"""Cross-encoder reranker: reads the question and each candidate chunk together and scores relevance.
First-stage search (dense + BM25) is fast but rough; this re-orders its candidates more precisely."""
import os

RERANK_ENABLED = os.getenv("RERANK_ENABLED", "true").lower() in ("1", "true", "yes")
RERANK_MODEL = os.getenv("RERANK_MODEL", "BAAI/bge-reranker-base")

_model = None


def _get_model():
    global _model
    if _model is None:  # loaded once, on first use (keeps app start-up and imports light)
        from sentence_transformers import CrossEncoder
        _model = CrossEncoder(RERANK_MODEL, max_length=512)
    return _model


def rerank(query: str, docs: list, top_k: int = 5) -> list:
    """Return the top_k docs ordered by cross-encoder relevance. Each doc gets a 'rerank_score'.
    If reranking is off or fails, the incoming (RRF) order is kept, so search never breaks."""
    if not RERANK_ENABLED or len(docs) <= 1:
        return docs[:top_k]
    try:
        scores = _get_model().predict([(query, d["text"]) for d in docs], batch_size=16, show_progress_bar=False)
    except Exception as e:
        print(f"[reranker] failed ({type(e).__name__}: {e}); using RRF order")
        return docs[:top_k]
    ranked = sorted(zip(docs, scores), key=lambda p: float(p[1]), reverse=True)[:top_k]
    return [{**d, "rerank_score": float(s)} for d, s in ranked]
