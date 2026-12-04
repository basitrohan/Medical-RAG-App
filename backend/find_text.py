import re
from app.retrieval.vector_store import get_collection

data = get_collection().get(include=["documents", "metadatas"])
pat = re.compile(r"24\s*[–-]\s*28\s*weeks", re.I)
hits = [(m["source"], m["page"], d) for d, m in zip(data["documents"], data["metadatas"]) if pat.search(d)]
print(len(data["documents"]), "chunks in index;", len(hits), "contain '24–28 weeks'")
for s, p, d in hits[:6]:
    i = pat.search(d).start()
    print(f"\n{s} p.{p}: ...{d[max(0, i-150):i+150]}...")