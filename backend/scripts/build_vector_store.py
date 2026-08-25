import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from app.ingestion.embedder import embed_texts
from app.retrieval.vector_store import add_chunks, get_collection

PROCESSED_DIR = Path("data/processed")

def run():
    collection = get_collection()
    chunk_files = sorted(PROCESSED_DIR.glob("*_chunk.json"))

    for chunk_file in chunk_files:
        source_name = chunk_file.stem.replace("_chunk", "")

        if collection.get(ids=[f"{source_name}_0"])["ids"]:
            print(f"Skipping {source_name} (already stored)")
            continue

        print(f"Embedding {source_name}...")
        chunks = json.loads(chunk_file.read_text(encoding="utf-8"))
        texts = [c["text"] for c in chunks]
        embeddings = embed_texts(texts)

        add_chunks(source_name, chunks, embeddings)
        print(f"  stored {len(chunks)} chunks")

    print(f"Total chunks in collection: {collection.count()}")

if __name__ == "__main__":
    run()