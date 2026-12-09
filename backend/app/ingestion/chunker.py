# Hybrid chunking + table-aware chunking
#
# Text    -> Docling HybridChunker (structure-aware, heading context kept), unchanged.
# Tables  -> one chunk per table when it fits, otherwise split ROW-WISE with the header row repeated in
#            every piece, each prefixed with section headings + table caption + page. Numbers therefore
#            never lose their column header ("Age 25-34 | 5.7%" always travels with its header row).
# Set TABLE_AWARE_CHUNKS=false to go back to plain HybridChunker output.
import logging
import os

from docling.chunking import HybridChunker
from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
from docling_core.types.doc import DocItemLabel, TableItem
from transformers import AutoTokenizer

log = logging.getLogger(__name__)

EMBED_MODEL_ID = "BAAI/bge-small-en-v1.5"
TABLE_AWARE = os.getenv("TABLE_AWARE_CHUNKS", "true").lower() in ("1", "true", "yes")
MAX_TABLE_TOKENS = int(os.getenv("MAX_TABLE_CHUNK_TOKENS", "400"))  # bge-small reads 512 tokens; leave room for context

_tokenizer = HuggingFaceTokenizer(tokenizer=AutoTokenizer.from_pretrained(EMBED_MODEL_ID))
_chunker = HybridChunker(tokenizer=_tokenizer)


def _count(text: str) -> int:
    return _tokenizer.count_tokens(text)


def _split_table(markdown: str, context: str, budget: int) -> list[str]:
    """Split a markdown table row-wise; every piece starts with the header row + separator."""
    lines = [ln for ln in markdown.splitlines() if ln.strip()]
    if len(lines) < 3:  # no data rows: keep as is
        return [markdown.strip()]
    header, rows = lines[:2], lines[2:]
    base = _count(context + "\n" + "\n".join(header)) + 12  # + "(part i of n)" label
    pieces, cur, cur_tokens = [], [], base
    for row in rows:
        t = _count(row) + 1
        if cur and cur_tokens + t > budget:
            pieces.append("\n".join(header + cur))
            cur, cur_tokens = [], base
        cur.append(row)
        cur_tokens += t
    if cur:
        pieces.append("\n".join(header + cur))
    return pieces


def _table_chunks(doc) -> list[dict]:
    chunks, headings = [], []  # headings: list of (level, text)
    for item, level in doc.iterate_items():
        label = getattr(item, "label", None)
        if label in (DocItemLabel.SECTION_HEADER, DocItemLabel.TITLE):
            lvl = getattr(item, "level", level) or 1
            headings = [h for h in headings if h[0] < lvl] + [(lvl, item.text.strip())]
            continue
        if not isinstance(item, TableItem):
            continue
        md = item.export_to_markdown(doc).strip()
        if not md:
            continue
        caption = (item.caption_text(doc) or "").strip()
        page = item.prov[0].page_no if item.prov else None
        context = " > ".join(h[1] for h in headings)
        if caption:
            context = f"{context}\nTable: {caption}" if context else f"Table: {caption}"
        pieces = _split_table(md, context, MAX_TABLE_TOKENS)
        for i, piece in enumerate(pieces, 1):
            label_txt = f" (part {i} of {len(pieces)})" if len(pieces) > 1 else ""
            text = f"{context}{label_txt}\n{piece}" if context else f"{label_txt.strip()}\n{piece}".strip()
            chunks.append({"text": text, "page": page, "kind": "table"})
    return chunks


def _without_tables(doc):
    """Copy of the document with table items removed, so HybridChunker never merges a table into a text chunk."""
    copy = doc.model_copy(deep=True)
    copy.delete_items(node_items=[i for i, _ in copy.iterate_items() if isinstance(i, TableItem)])
    return copy


def _is_pure_table(chunk) -> bool:  # fallback filter (only used if the table-free copy could not be made)
    items = chunk.meta.doc_items or []
    return bool(items) and all(getattr(i, "label", None) == DocItemLabel.TABLE for i in items)


def chunk_document(doc):
    """Split a parsed Docling document into embedding-ready chunks: [{"text", "page", "kind"}]."""
    tables, text_doc, filter_tables = None, doc, False
    if TABLE_AWARE:
        try:
            tables = _table_chunks(doc)
            try:
                text_doc = _without_tables(doc)
            except Exception as e:
                log.warning("could not remove tables before text chunking (%s); filtering table chunks instead", type(e).__name__)
                filter_tables = True
        except Exception as e:  # never lose the document because of the table pass
            log.warning("table-aware chunking failed (%s: %s); using HybridChunker output for tables", type(e).__name__, e)
            tables = None

    chunks = []
    for chunk in _chunker.chunk(text_doc):
        if filter_tables and _is_pure_table(chunk):
            continue
        page = None
        if chunk.meta.doc_items and chunk.meta.doc_items[0].prov:
            page = chunk.meta.doc_items[0].prov[0].page_no
        chunks.append({
            "text": _chunker.contextualize(chunk),  # include heading context
            "page": page,
            "kind": "text",
        })
    return chunks + (tables or [])


if __name__ == "__main__":
    from app.ingestion.document_parser import load_document

    doc = load_document("data/raw/dc26s001.pdf")
    chunks = chunk_document(doc)
    n_tab = sum(c["kind"] == "table" for c in chunks)
    print(f"Got {len(chunks)} chunks ({n_tab} table chunks)")
    print("---First Chunk---")
    print(chunks[0]["text"][:300])
    print(f"(page{chunks[0]['page']})")