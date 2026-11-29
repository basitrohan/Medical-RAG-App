"""Quick before/after look at retrieval for the questions that failed in Ragas (no judge calls, no Groq tokens).
Run from backend/:   python -m evals.rerank_check
Shows, for each question, the top-5 chunks with and without the reranker and whether the key numbers
from the reference answer appear in them."""
import json
import re
from pathlib import Path

import app.retrieval.reranker as rr
from app.retrieval.retriever import retrieve

IDS = ["q01", "q05", "q12", "q17", "q38", "q09", "q20", "q29", "q36"]
items = {i["id"]: i for i in json.loads((Path(__file__).parent / "golden_set.json").read_text(encoding="utf-8"))}


def numbers(text):
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def hit_rate(chunks, ref):
    want = numbers(ref)
    have = numbers(" ".join(c["text"] for c in chunks))
    return f"{len(want & have)}/{len(want)}" if want else "n/a"


for qid in IDS:
    it = items.get(qid)
    if not it:
        continue
    print(f"\n=== {qid}: {it['question']}")
    for label, on in (("no rerank", False), ("rerank   ", True)):
        rr.RERANK_ENABLED = on
        res = retrieve(it["question"])
        print(f"  {label}  ref-numbers found in top5: {hit_rate(res, it['ground_truth'])}   "
              + " | ".join(f"{c['source']} p.{c['page']}" for c in res))
