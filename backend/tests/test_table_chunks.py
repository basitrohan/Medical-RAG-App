"""Builds a small DoclingDocument by hand (no PDF, no OCR) and checks the table-aware chunker.
Needs: pip install docling docling-core transformers (+ network the first time for the bge tokenizer)."""
import pytest

pytest.importorskip("docling")
from docling_core.types.doc import DoclingDocument, DocItemLabel, ProvenanceItem, BoundingBox, Size  # noqa: E402
from docling_core.types.doc.document import TableData, TableCell  # noqa: E402

from app.ingestion import chunker  # noqa: E402


def make_doc(n_rows):
    doc = DoclingDocument(name="t")
    prov = lambda: ProvenanceItem(page_no=7, bbox=BoundingBox(l=0, t=0, r=1, b=1), charspan=(0, 1))
    doc.add_page(page_no=7, size=Size(width=600, height=800))
    h = doc.add_heading("2. Screening", level=1)
    doc.add_heading("Table 2.1 Gestational diabetes screening", level=2)
    doc.add_text(label=DocItemLabel.PARAGRAPH, text="Screen all pregnant women between 24 and 28 weeks of gestation.", prov=prov())
    rows = [["Test", "Threshold"]] + [[f"Week {i}", f"{100 + i} mg/dL"] for i in range(n_rows)]
    cells = [TableCell(text=t, start_row_offset_idx=r, end_row_offset_idx=r + 1, start_col_offset_idx=c,
                       end_col_offset_idx=c + 1, column_header=(r == 0)) for r, row in enumerate(rows) for c, t in enumerate(row)]
    data = TableData(num_rows=len(rows), num_cols=2, table_cells=cells)
    doc.add_table(data=data, prov=prov())
    return doc


def test_small_table_is_one_chunk_with_context_and_header():
    chunks = chunker.chunk_document(make_doc(4))
    tabs = [c for c in chunks if c["kind"] == "table"]
    assert len(tabs) == 1 and tabs[0]["page"] == 7
    t = tabs[0]["text"]
    assert "Screening" in t and "Test" in t and "Threshold" in t and "Week 3" in t
    assert any(c["kind"] == "text" for c in chunks)  # the paragraph is still chunked as text


def test_table_is_not_duplicated_by_hybrid_chunker():
    chunks = chunker.chunk_document(make_doc(4))
    assert sum("Week 3" in c["text"] for c in chunks) == 1


def test_big_table_splits_by_rows_and_repeats_header(monkeypatch):
    monkeypatch.setattr(chunker, "MAX_TABLE_TOKENS", 80)
    tabs = [c for c in chunker.chunk_document(make_doc(60)) if c["kind"] == "table"]
    assert len(tabs) > 1
    for i, c in enumerate(tabs, 1):
        assert f"part {i} of {len(tabs)}" in c["text"]
        assert "Test" in c["text"] and "Threshold" in c["text"]  # header repeated in every piece
        assert chunker._count(c["text"]) <= 120
    joined = "\n".join(c["text"] for c in tabs)
    assert all(f"Week {i} " in joined for i in range(60))  # no row lost


def test_switch_off_returns_plain_hybrid_output(monkeypatch):
    monkeypatch.setattr(chunker, "TABLE_AWARE", False)
    assert all(c["kind"] == "text" for c in chunker.chunk_document(make_doc(4)))