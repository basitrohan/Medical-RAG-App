import importlib
import os
import sys
import types

import pytest

REF1 = ("References 43. Hernandez TL, Friedman JE. Patterns of glycemia in normal pregnancy. Diabetes Care 2011;34:1660–1668 "
        "44. Battelino T, Danne T. Clinical targets for CGM. Diabetes Care 2019;42:1593–1603")
REF2 = " ".join(f"{i}. Author A, Author B. Title. Diabetes Care 20{10+i%10};{30+i}:100–110" for i in range(10))
REC = "Recommendations Gestational diabetes screening should be performed at 24–28 weeks of gestation."
MIXED = "Recommendations Screen early. " + REF2   # has guidance + many citations: must be kept


@pytest.fixture
def retr(monkeypatch):
    def stub(name, **attrs):
        m = types.ModuleType(name); m.__dict__.update(attrs); monkeypatch.setitem(sys.modules, name, m); return m
    docs = {}
    stub("app.ingestion.embedder", embed_query=lambda q: [0.0])
    stub("app.retrieval.vector_store", get_collection=lambda: types.SimpleNamespace(query=lambda **kw: {
        "ids": [[d["id"] for d in docs["dense"]]], "documents": [[d["text"] for d in docs["dense"]]],
        "metadatas": [[{"source": d["source"], "page": d["page"]} for d in docs["dense"]]]}))
    stub("app.retrieval.bm25_search", bm25_search=lambda q, top_k=20: docs["sparse"])
    stub("app.retrieval.reranker", rerank=lambda q, c, top_k=5: c[:top_k], RERANK_ENABLED=False, RERANK_MODEL="off")
    sys.modules.pop("app.retrieval.retriever", None)
    mod = importlib.import_module("app.retrieval.retriever")
    mod._docs = docs
    yield mod
    sys.modules.pop("app.retrieval.retriever", None)


def d(i, text): return {"id": f"c{i}", "text": text, "source": "s", "page": i}


def test_is_reference_chunk_rules(retr):
    assert retr.is_reference_chunk(REF1) and retr.is_reference_chunk("  references 1. x") and retr.is_reference_chunk(REF2)
    assert not retr.is_reference_chunk(REC) and not retr.is_reference_chunk(MIXED) and not retr.is_reference_chunk("")


def test_reference_chunks_are_dropped_and_real_ones_fill_the_top(retr):
    retr._docs["dense"] = [d(1, REF1), d(2, REC), d(3, REF2), d(4, "Other guidance text.")]
    retr._docs["sparse"] = [d(1, REF1), d(5, "More guidance."), d(2, REC)]
    out = retr.retrieve("q", top_k=5)
    ids = [c["id"] for c in out]
    assert "c1" not in ids and "c3" not in ids
    assert ids[0] == "c2" and set(ids) == {"c2", "c4", "c5"}   # c2 is ranked first by both searches


def test_filter_can_be_switched_off(retr, monkeypatch):
    monkeypatch.setattr(retr, "EXCLUDE_REFERENCES", False)
    retr._docs["dense"] = [d(1, REF1), d(2, REC)]; retr._docs["sparse"] = []
    assert [c["id"] for c in retr.retrieve("q")] == ["c1", "c2"]


def test_overfetch_requests_more_than_it_keeps(retr):
    assert retr.FETCH_K > retr.KEEP_K >= 5


def test_top_k_comes_from_env_as_an_int_and_is_the_default(monkeypatch):
    monkeypatch.setenv("RETRIEVE_TOP_K", "8")
    sys.modules.pop("app.retrieval.retriever", None)
    for name, attrs in {
        "app.ingestion.embedder": {"embed_query": lambda q: [0.0]},
        "app.retrieval.vector_store": {"get_collection": lambda: None},
        "app.retrieval.bm25_search": {"bm25_search": lambda q, top_k=20: []},
        "app.retrieval.reranker": {"rerank": lambda q, c, top_k=5: c[:top_k], "RERANK_ENABLED": False, "RERANK_MODEL": "off"},
    }.items():
        m = types.ModuleType(name); m.__dict__.update(attrs); monkeypatch.setitem(sys.modules, name, m)
    mod = importlib.import_module("app.retrieval.retriever")
    assert mod.TOP_K == 8 and isinstance(mod.TOP_K, int)
    import inspect
    assert inspect.signature(mod.retrieve).parameters["top_k"].default == 8
    sys.modules.pop("app.retrieval.retriever", None)
