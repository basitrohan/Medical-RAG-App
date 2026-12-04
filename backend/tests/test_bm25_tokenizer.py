import importlib
import sys
import types

import pytest

DOCS = [
    "Table 2.2 Criteria for the diagnosis of diabetes. FPG ≥126 mg/dL (7.0 mmol/L). 2-h PG ≥200 mg/dL during OGTT. A1C ≥6.5% (48 mmol/mol).",
    "Gestational diabetes: screen at 24–28 weeks. Glucose targets in pregnancy: fasting <95 mg/dL.",
    "Hypoglycemia is treated with 15 g of glucose. Recheck glucose after 15 minutes.",
    "Metformin may cause vitamin B12 deficiency. Check B12 periodically in people with neuropathy.",
    "Physical activity: at least 150 minutes per week of aerobic activity for adults with diabetes.",
]


@pytest.fixture
def bm(monkeypatch):
    coll = types.SimpleNamespace(get=lambda include=None: {
        "ids": [f"c{i}" for i in range(len(DOCS))], "documents": DOCS,
        "metadatas": [{"source": "s", "page": i} for i in range(len(DOCS))]})
    m = types.ModuleType("app.retrieval.vector_store"); m.get_collection = lambda: coll
    monkeypatch.setitem(sys.modules, "app.retrieval.vector_store", m)
    sys.modules.pop("app.retrieval.bm25_search", None)
    mod = importlib.import_module("app.retrieval.bm25_search")
    yield mod
    sys.modules.pop("app.retrieval.bm25_search", None)


def test_tokenize_strips_punctuation_stopwords_and_plurals(bm):
    t = bm.tokenize("What A1C, fasting glucose, and 2-hour OGTT values are used to diagnose diabetes?")
    assert "a1c" in t and "glucose" in t and "diabetes" in t and "value" in t and "ogtt" in t
    assert "what" not in t and "and" not in t and "used" not in t
    assert not any(ch in w for w in t for ch in ",?-")
    assert "6.5" in bm.tokenize("A1C ≥6.5% (48 mmol/mol)") and "126" in bm.tokenize("FPG ≥126 mg/dL")


def test_diagnosis_table_is_found_for_the_q01_question(bm):
    r = bm.bm25_search("What A1C, fasting glucose, and 2-hour OGTT values are used to diagnose diabetes?", top_k=3)
    assert r[0]["id"] == "c0"


def test_search_returns_expected_fields_and_respects_top_k(bm):
    r = bm.bm25_search("vitamin B12 metformin", top_k=2)
    assert len(r) == 2 and r[0]["id"] == "c3" and set(r[0]) == {"id", "text", "source", "page"}
