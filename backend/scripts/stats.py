import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from app.retrieval.vector_store import get_collection, CHROMA_DIR

RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")


def print_stats():
    pdf_count = len(list(RAW_DIR.glob("*.pdf")))
    chunk_file_count = len(list(PROCESSED_DIR.glob("*_chunk.json")))

    collection = get_collection()
    total_vectors = collection.count()

    sample = collection.get(limit=1, include=["embeddings"])
    embedding_dim = len(sample["embeddings"][0]) if len(sample["embeddings"]) else "unknown"

    print(f"[STATS] PDFs in data/raw/: {pdf_count}")
    print(f"[STATS] Documents processed (chunk files): {chunk_file_count}")
    print(f"[STATS] Total chunks in vector store: {total_vectors}")
    print(f"[STATS] Embedding dimensions: {embedding_dim}")
    print(f"[STATS] Vector store location: {CHROMA_DIR}")


if __name__ == "__main__":
    print_stats()