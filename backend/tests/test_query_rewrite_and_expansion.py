import types

import pytest

pytest.importorskip("sentence_transformers")
pytest.importorskip("chromadb")
pytest.importorskip("rank_bm25")

from app.retrieval import query_rewrite as qr
from app.retrieval import retriever as rt


def test_clean_queries_validates_and_limits():
    raw = ["Criteria for the diagnosis of diabetes", "criteria for the diagnosis of diabetes", "x" * 300, 5, "  ", "A1C 6.5%", "fasting plasma glucose 126", "extra"]
    out = qr.clean_queries(raw, "What A1C diagnoses diabetes?")
    assert out == ["Criteria for the diagnosis of diabetes", "A1C 6.5%", "fasting plasma glucose 126"]


def test_clean_queries_drops_the_original_and_non_lists():
    assert qr.clean_queries(["what is a1c"], "What is A1C") == []
    assert qr.clean_queries("not a list", "q") == []


def test_rewrite_fails_open(monkeypatch):
    monkeypatch.setattr(qr, "make_client", lambda: object())
    def boom(*a, **k): raise RuntimeError("rate limited")
    monkeypatch.setattr(qr, "chat", boom)
    qr._client = None
    assert qr.rewrite_queries("q") == []


def _doc(i, text="t", page=1): return {"id": i, "text": text, "source": "ADA", "page": page}


@pytest.fixture
def stub(monkeypatch):
    monkeypatch.setenv("RETRIEVAL_CACHE", "false")
    seen = {}
    monkeypatch.setattr(rt, "_dense_search", lambda q, top_k=20: [_doc("d-" + q[:3])] if q != "orig" else [_doc("A"), _doc("B")])
    monkeypatch.setattr(rt, "bm25_search", lambda q, top_k=20: [_doc("B")] if q == "orig" else [_doc("C")])
    def fake_rerank(q, cands, top_k):
        seen["q"], seen["ids"] = q, [c["id"] for c in cands]
        return cands[:top_k]
    monkeypatch.setattr(rt, "rerank", fake_rerank)
    return seen


def test_rewrite_off_searches_only_the_original(stub, monkeypatch):
    monkeypatch.delenv("QUERY_REWRITE", raising=False)
    monkeypatch.setattr(rt, "rewrite_queries", lambda q: pytest.fail("must not be called"))
    rt.retrieve("orig")
    assert stub["q"] == "orig" and set(stub["ids"]) == {"A", "B"}


def test_rewrite_on_adds_candidates_and_reranks_against_the_original(stub, monkeypatch):
    monkeypatch.setenv("QUERY_REWRITE", "true")
    monkeypatch.setattr(rt, "rewrite_queries", lambda q: ["zzz table"])
    rt.retrieve("orig")
    assert stub["q"] == "orig"                      # the cross-encoder still judges against the real question
    assert "d-zzz" in stub["ids"] and "C" in stub["ids"]


def test_cache_key_changes_with_flags(monkeypatch):
    monkeypatch.delenv("QUERY_REWRITE", raising=False)
    monkeypatch.setattr(rt, "get_collection", lambda: types.SimpleNamespace(count=lambda: 10))
    a = rt._fingerprint(5)
    monkeypatch.setenv("QUERY_REWRITE", "true")
    assert a != rt._fingerprint(5)


def test_page_expansion_adds_numeric_siblings_only(monkeypatch):
    monkeypatch.setenv("PAGE_EXPANSION", "true")
    coll = types.SimpleNamespace(get=lambda where, include: {
        "ids": ["top", "n1", "n2", "txt", "ref"],
        "documents": ["top chunk 70%", "time in range 70% below 54", "other 25% above 250", "no numbers here", "References 2011;34 " * 9],
        "metadatas": [{"source": "ADA", "page": 7}] * 5})
    monkeypatch.setattr(rt, "get_collection", lambda: coll)
    out = rt._expand_pages("time in range below 54", [_doc("top", "top chunk 70%", page=7)])
    ids = [r["id"] for r in out]
    assert ids[0] == "top" and set(ids[1:]) == {"n1", "n2"} and all(r.get("expanded") for r in out[1:])


def test_page_expansion_off_is_noop(monkeypatch):
    monkeypatch.delenv("PAGE_EXPANSION", raising=False)
    r = [_doc("top")]
    assert rt._expand_pages("q", r) is r