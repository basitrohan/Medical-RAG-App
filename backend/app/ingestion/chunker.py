# hybrid chunking logic
from docling.chunking import HybridChunker
from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
from transformers import AutoTokenizer

EMBED_MODEL_ID = "BAAI/bge-small-en-v1.5"

_tokenizer = HuggingFaceTokenizer(tokenizer=AutoTokenizer.from_pretrained(EMBED_MODEL_ID))
_chunker = HybridChunker(tokenizer=_tokenizer)

def chunk_document(doc):
    """Split a parsed Docling document into embedding-ready chunks."""
    chunks = []
    for chunk in _chunker.chunk(doc):
        page = None
        if chunk.meta.doc_items and chunk.meta.doc_items[0].prov:
            page = chunk.meta.doc_items[0].prov[0].page_no
        chunks.append({
            "text":_chunker.contextualize(chunk), #include heading context
            "page" : page,
        })
    return chunks

if __name__ == "__main__":
    from app.ingestion.document_parser import load_document

    doc = load_document("data/raw/dc26s001.pdf")
    chunks = chunk_document(doc)
    print(f"Got {len(chunks)} chunks")
    print("---First Chunk---")
    print(chunks[0]["text"][:300])
    print(f"(page{chunks[0]['page']})")