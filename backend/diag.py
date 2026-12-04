import re, sys
from dotenv import load_dotenv
load_dotenv()   # makes scripts use your .env (same reranker as the app)
from app.retrieval.retriever import _dense_search, RRF_K, RERANK_CANDIDATES, _drop_references
from app.retrieval.bm25_search import bm25_search
from app.retrieval.reranker import rerank

q, pat = sys.argv[1], re.compile(sys.argv[2], re.I)
is_t = lambda r: bool(pat.search(r["text"]))
def rank_of(l):
    return next((i for i, r in enumerate(l, 1) if is_t(r)), "not in top %d" % len(l))

dense, sparse = _dense_search(q, 100), bm25_search(q, 100)
print("dense:", rank_of(dense), "| bm25:", rank_of(sparse))
dense, sparse = _drop_references(dense[:30]), _drop_references(sparse[:30])
sc, docs = {}, {}
for l in (dense, sparse):
    for k, r in enumerate(l):
        sc[r["id"]] = sc.get(r["id"], 0) + 1 / (RRF_K + k + 1); docs[r["id"]] = r
fused = [docs[i] for i in sorted(sc, key=sc.get, reverse=True)]
print("fused:", rank_of(fused))
out = rerank(q, fused[:RERANK_CANDIDATES], top_k=RERANK_CANDIDATES)
print("after rerank:", rank_of(out))
for i, r in enumerate(out[:6], 1):
    print(i, r["source"], r["page"], round(r.get("rerank_score", 0), 2), "<== TARGET" if is_t(r) else "")
for r in out[:8]:
    m = pat.search(r["text"])
    if m:
        print("\n---", r["source"], r["page"], "---\n", r["text"][max(0, m.start()-400):m.end()+400])