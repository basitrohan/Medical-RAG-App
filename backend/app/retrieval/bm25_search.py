import re

from rank_bm25 import BM25Okapi
from app.retrieval.vector_store import get_collection

_bm25 = None
_bm25_ids = None
_bm25_documents = None
_bm25_metadatas = None

# Words that carry no meaning for keyword matching. Without this, a question like
# "What ... are used to ..." matches thousands of chunks on common words alone.
_STOP = frozenset("""a an and are as at be been but by can do does did for from has have how if in into is it its of on or
should so than that the their then there these they this to was we were what when where which who whom why will with you your
used use using""".split())
_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")  # keeps a1c, 6.5, 126; drops punctuation like "glucose," and "diabetes?"


def tokenize(text: str) -> list:
    """Lower-case word tokens, no punctuation, no stop words, plural 's' stripped (guidelines -> guideline)."""
    out = []
    for t in _TOKEN.findall((text or "").lower()):
        if t in _STOP:
            continue
        if len(t) > 3 and t.endswith("s") and not t.endswith(("ss", "us", "is")) and t != "diabetes":
            t = t[:-1]
        out.append(t)
    return out


def _build_bm25_index():
    global _bm25, _bm25_ids, _bm25_documents, _bm25_metadatas
    collection = get_collection()
    data = collection.get(include=["documents","metadatas"])
    _bm25_ids = data["ids"]
    _bm25_documents = data["documents"]
    _bm25_metadatas = data["metadatas"]
    tokenized = [tokenize(doc) for doc in _bm25_documents]
    _bm25 = BM25Okapi(tokenized)

def bm25_search(query: str, top_k: int = 20) -> list:
    """Keyword search - catches exact terms dense search might miss."""
    if _bm25 is None:
        _build_bm25_index()

    scores = _bm25.get_scores(tokenize(query))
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
