# similarity search logic
import os
import re

from app.ingestion.embedder import embed_query
from app.retrieval.vector_store import get_collection
from app.retrieval.bm25_search import bm25_search
from app.retrieval.reranker import rerank
from app.core.tracing import observe, update_span
from app.retrieval import cache as _rcache
from app.retrieval.query_rewrite import rewrite_queries
from app.retrieval.reranker import RERANK_ENABLED, RERANK_MODEL

RRF_K = 60  # standard constant for reciprocal rank fusion
RERANK_CANDIDATES = int(os.getenv("RERANK_CANDIDATES", "20"))  # how many fused results the reranker looks at
EXCLUDE_REFERENCES = os.getenv("EXCLUDE_REFERENCES", "true").lower() in ("1", "true", "yes")
FETCH_K = 30   # over-fetch per search so enough real content is left after dropping reference pages
KEEP_K = 20    # per-search results kept (after the filter) for fusion
TOP_K = int(os.getenv("RETRIEVE_TOP_K", "5"))  # chunks finally sent to the model (set RETRIEVE_TOP_K=8 in .env)

def _flag(name: str) -> bool:
    return os.getenv(name, "false").strip().lower() in ("1", "true", "yes", "on")


# query rewriting: extra search queries in the guideline's own vocabulary (off until you have measured it: evals/retrieval_check.py)
def _rewrite_on() -> bool: return _flag("QUERY_REWRITE")
def _rewrite_weight() -> float: return float(os.getenv("REWRITE_WEIGHT", "0.7"))  # rewritten queries count a bit less than the original
# page expansion: also send the best-matching sibling chunks from the top result's page (tables are often split into pieces)
def _expand_on() -> bool: return _flag("PAGE_EXPANSION")
def _expand_max() -> int: return int(os.getenv("PAGE_EXPANSION_MAX", "2"))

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


def _fingerprint(top_k: int) -> str:
    """Everything that changes which chunks come back; part of the cache key so stale entries are never served."""
    try:
        corpus = get_collection().count()
    except Exception:
        corpus = -1
    return "|".join(str(x) for x in (RERANK_ENABLED, RERANK_MODEL, RERANK_CANDIDATES, top_k, EXCLUDE_REFERENCES,
                                     FETCH_K, KEEP_K, RRF_K, corpus, os.getenv("CORPUS_VERSION", ""),
                                     _rewrite_on(), _rewrite_weight(), _expand_on(), _expand_max()))


@observe(name="retrieve", capture_input=False, capture_output=False)
def retrieve(query: str, top_k: int = TOP_K) -> list:
    """Cached wrapper around the hybrid search. The cache is consulted only here, i.e. after the API has already run
    the input guard and risk triage for this request; it stores guideline chunks only (see app/retrieval/cache.py)."""
    if not _rcache.enabled():
        return _retrieve_uncached(query, top_k)
    cache = _rcache.get_cache()
    key = cache.make_key(query, _fingerprint(top_k))
    hit = cache.get(key)
    if hit is not None:
        update_span(metadata={"retrieval_cache": "hit"})
        return hit
    results = _retrieve_uncached(query, top_k)
    cache.set(key, results)
    update_span(metadata={"retrieval_cache": "miss"})
    return results


_WORD = re.compile(r"[a-z0-9]+")


def _expand_pages(query: str, results: list) -> list:
    """Add up to PAGE_EXPANSION_MAX sibling chunks from the page of the best result (table rows / notes that were split
    into separate chunks), preferring ones that share words with the question and contain numbers."""
    if not _expand_on() or not results:
        return results
    try:
        top = results[0]
        got = get_collection().get(where={"$and": [{"source": top["source"]}, {"page": top["page"]}]},
                                   include=["documents", "metadatas"])
    except Exception:
        return results
    have = {r["id"] for r in results}
    qwords = set(_WORD.findall(query.lower()))
    scored = []
    for cid, text, meta in zip(got["ids"], got["documents"], got["metadatas"]):
        if cid in have or is_reference_chunk(text) or not re.search(r"\d", text):
            continue
        overlap = len(qwords & set(_WORD.findall(text.lower())))
        scored.append((overlap, cid, text, meta))
    scored.sort(key=lambda t: -t[0])
    extra = [{"id": cid, "text": text, "source": meta["source"], "page": meta["page"], "expanded": True}
             for _, cid, text, meta in scored[:_expand_max()]]
    return results + extra


def _retrieve_uncached(query: str, top_k: int = TOP_K) -> list:
    """Hybrid search: dense (semantic) + sparse (keyword) rankings fused with RRF, for the question and, when enabled,
    its rewritten variants; then a cross-encoder reranks the best candidates against the ORIGINAL question and keeps
    the top_k. Bibliography chunks are dropped before fusion. Optionally adds sibling chunks from the top page."""
    queries = [(query, 1.0)]
    if _rewrite_on():
        queries += [(q, _rewrite_weight()) for q in rewrite_queries(query)]

    scores, docs_by_id = {}, {}
    for q, weight in queries:
        for results in (_drop_references(_dense_search(q, top_k=FETCH_K)), _drop_references(bm25_search(q, top_k=FETCH_K))):
            for rank, r in enumerate(results):
                scores[r["id"]] = scores.get(r["id"], 0) + weight / (RRF_K + rank + 1)
                docs_by_id[r["id"]] = r

    ranked_ids = sorted(scores, key=scores.get, reverse=True)[:max(RERANK_CANDIDATES, top_k)]
    candidates = [docs_by_id[i] for i in ranked_ids]
    return _expand_pages(query, rerank(query, candidates, top_k=top_k))


if __name__ == "__main__":
    question = "What is the target A1C for most nonpregnant adults with diabetes?"
    for i, r in enumerate(retrieve(question), 1):
        print(f"\n ---Match{i} ({r['source']}, page{r['page']}, rerank={r.get('rerank_score', 'off'):.3f})---"
              if 'rerank_score' in r else f"\n ---Match{i} ({r['source']}, page{r['page']})---")
        print(r["text"][:200])