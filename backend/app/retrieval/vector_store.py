# Vector DB interface
import chromadb

CHROMA_DIR = "data/vector_store"
COLLECTION_NAME = "diabetes_guidelines"

def get_collection():
    client = chromadb.PersistentClient(path=CHROMA_DIR)
    return client.get_or_create_collection(
        name = COLLECTION_NAME,
        metadata = {"hnsw:space":"cosine"}, #matches how bge embeddings are normalized
    )

def add_chunks(source_name:str, chunks:list, embeddings:list):
    """Store one document's chunks + embeddings in Chroma"""
    collection = get_collection()
    ids = [f"{source_name}_{i}" for i in range(len(chunks))]
    documents = [c["text"] for c in chunks]
    metadatas = [
        {"source": source_name, "page": c["page"] if c["page"] is not None else -1}
        for c in chunks
    ]
    collection.add(ids = ids, embeddings = embeddings, documents = documents, metadatas = metadatas)