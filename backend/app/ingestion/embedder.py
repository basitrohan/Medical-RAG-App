# Embedding Generation
from sentence_transformers import SentenceTransformer

EMBED_MODEL_ID = "BAAI/bge-small-en-v1.5"

_model = SentenceTransformer(EMBED_MODEL_ID)

def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a list of chunk texts (no instructions prefix - thats query-only)."""
    embeddings = _model.encode(texts, normalize_embeddings=True)
    return embeddings.tolist()

QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "

def embed_query(query: str) -> list:
    """Embed a user's question — uses the prefix bge-small expects for queries."""
    embedding = _model.encode(QUERY_INSTRUCTION + query, normalize_embeddings=True)
    return embedding.tolist()

if __name__ == "__main__":
    import json
    from pathlib import Path

    chunks = json.loads(Path("data/processed/dc26s001_chunk.json").read_text(encoding="utf-8"))
    texts = [c["text"] for c in chunks]
    vectors = embed_texts(texts)

    print(f"Embedded {len(vectors)} chunks")
    print(f"Vector length: {len(vectors[0])}")