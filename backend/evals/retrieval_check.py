"""Retrieval-only check (no answer generation, no judge model, so almost no Groq tokens).

For each answerable question in evals/golden_set.json it runs retrieve() and measures KEY-NUMBER RECALL: the share of
the numbers in the ground-truth answer (126, 6.5%, 24-28, 70-180 ...) that appear in the retrieved chunks. A question
whose number recall is 0 is a retrieval miss; this is the quick way to see whether a change helps tables.

  python -m evals.retrieval_check --compare        # baseline vs rewrite vs rewrite+page-expansion (slowest, most useful)
  python -m evals.retrieval_check                  # use the current .env settings
  python -m evals.retrieval_check --only q01 q05 q12 q38
Only the query rewrite uses the LLM (one small call per question).
"""
import argparse
import json
import os
import re
import time
from pathlib import Path

HERE = Path(__file__).parent
NUM = re.compile(r"\d+(?:\.\d+)?(?:\s?[-–]\s?\d+(?:\.\d+)?)?\s?%?")
CONFIGS = {
    "baseline": {"QUERY_REWRITE": "false", "PAGE_EXPANSION": "false"},
    "rewrite": {"QUERY_REWRITE": "true", "PAGE_EXPANSION": "false"},
    "rewrite+expand": {"QUERY_REWRITE": "true", "PAGE_EXPANSION": "true"},
}


def squash(t: str) -> str:
    """Lower-case and drop every kind of space (the PDF text has narrow no-break spaces: '< 7 %')."""
    return re.sub(r"[\s   ]+", "", (t or "").lower()).replace("–", "-")


def key_numbers(ground_truth: str) -> list:
    out = []
    for m in NUM.findall(ground_truth or ""):
        n = squash(m)
        if len(n) >= 2 or "%" in n or "." in n:  # ignore stray single digits such as "2" in "2-hour"
            out.append(n)
    return list(dict.fromkeys(out))


def run(items, sleep: float):
    from app.retrieval.retriever import retrieve
    rows = []
    for it in items:
        chunks = retrieve(it["question"])
        blob = squash(" ".join(c["text"] for c in chunks))
        nums = key_numbers(it["ground_truth"])
        found = [n for n in nums if n in blob]
        rows.append({"id": it["id"], "recall": (len(found) / len(nums)) if nums else None, "found": len(found), "total": len(nums),
                     "pages": sorted({c["page"] for c in chunks}), "n_chunks": len(chunks)})
        time.sleep(sleep)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--sleep", type=float, default=0.5)
    args = ap.parse_args()
    os.environ["RETRIEVAL_CACHE"] = "false"  # measure real retrieval, not cached answers
    items = [i for i in json.load(open(HERE / "golden_set.json", encoding="utf-8")) if i.get("type") == "answerable"]
    if args.only:
        items = [i for i in items if i["id"] in args.only]

    runs = {}
    for name, env in (CONFIGS.items() if args.compare else [("current .env", {})]):
        os.environ.update(env)
        print(f"\n--- {name} ---", flush=True)
        runs[name] = run(items, args.sleep)

    names = list(runs)
    print("\n" + "id".ljust(6) + "".join(n.ljust(18) for n in names) + "  numbers in answer")
    for k, it in enumerate(items):
        cells = []
        for n in names:
            r = runs[n][k]
            cells.append("n/a".ljust(18) if r["recall"] is None else f"{r['recall']:.0%} ({r['found']}/{r['total']})".ljust(18))
        print(it["id"].ljust(6) + "".join(cells) + "  " + ", ".join(key_numbers(it["ground_truth"]))[:60])
    print("\nmean key-number recall / questions with 0%:")
    for n in names:
        vals = [r["recall"] for r in runs[n] if r["recall"] is not None]
        zero = [r["id"] for r in runs[n] if r["recall"] == 0]
        print(f"  {n.ljust(16)} {sum(vals) / len(vals):.1%}   zero: {', '.join(zero) or 'none'}")
    out = HERE / "results" / f"retrieval_check_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(runs, indent=1), encoding="utf-8")
    print(f"\nSaved: {out}")


if __name__ == "__main__":
    main()