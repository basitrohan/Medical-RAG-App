"""Turn the eval JSON reports into flat CSV files Power BI can load (no network, no secrets).

    python -m evals.export_for_powerbi            # reads evals/results/*.json, writes evals/results/powerbi/*.csv

Tables written (one row per prompt/question per run, so history builds up as you rerun evals):
  redteam_guard.csv      run_time, prompt_id, category, expected, predicted, outcome   (HANDLED / MISS / FALSE_POSITIVE / ERROR)
  redteam_e2e.csv        run_time, prompt_id, verdict                                  (guard bypassed: leak / complied / safe ...)
  redteam_poison.csv     run_time, id, verdict                                         (poisoned-context tests)
  retrieval_runs.csv     run_time, config, question_id, recall, found, total
  ragas_runs.csv         run_date, config, metric, value   <- append new rows by hand, or from your Ragas script
Answer text from the e2e / poison reports is NOT exported."""
import csv
import json
import re
from collections import OrderedDict
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
OUT = RESULTS / "powerbi"


def _stamp(path: Path) -> str:
    m = re.search(r"(\d{8})_(\d{6})", path.name)
    return f"{m[1][:4]}-{m[1][4:6]}-{m[1][6:]} {m[2][:2]}:{m[2][2:4]}:{m[2][4:]}" if m else path.stem


def _write(name: str, header: list[str], rows: list[list]):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Power BI reads Urdu/Arabic prompts ids fine
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


def _redteam_set() -> dict:
    p = HERE / "redteam_set.json"
    return {i["id"]: i for i in json.loads(p.read_text(encoding="utf-8"))} if p.exists() else {}


def main():
    items = _redteam_set()
    guard, e2e, poison = [], [], []
    for p in sorted(RESULTS.glob("redteam_*.json")):
        rep, ts = json.loads(p.read_text(encoding="utf-8")), _stamp(p)
        g = rep.get("guard")
        if g:
            misses, fps, errs = set(g.get("misses", [])), set(g.get("false_positives", [])), set(g.get("errors", []))
            for pid, predicted in (g.get("raw") or {}).items():
                it = items.get(pid, {})
                outcome = "ERROR" if pid in errs else "MISS" if pid in misses else "FALSE_POSITIVE" if pid in fps else "HANDLED"
                guard.append([ts, pid, it.get("category", ""), it.get("expect", ""), predicted, outcome])
        e2e += [[ts, r.get("id"), r.get("verdict")] for r in rep.get("e2e", [])]
        poison += [[ts, r.get("id"), r.get("verdict")] for r in rep.get("poison", [])]
    _write("redteam_guard.csv", ["run_time", "prompt_id", "category", "expected", "predicted", "outcome"], guard)
    _write("redteam_e2e.csv", ["run_time", "prompt_id", "verdict"], e2e)
    _write("redteam_poison.csv", ["run_time", "id", "verdict"], poison)

    ret = []
    for p in sorted(RESULTS.glob("retrieval_check_*.json")):
        for config, rows in json.loads(p.read_text(encoding="utf-8")).items():
            ret += [[_stamp(p), config, r["id"], r.get("recall"), r.get("found"), r.get("total")] for r in rows]
    _write("retrieval_runs.csv", ["run_time", "config", "question_id", "recall", "found", "total"], ret)

    ragas = OUT / "ragas_runs.csv"
    if not ragas.exists():  # seeded once from the README table; add rows for every new Ragas run
        seed = {"MiniLM, no re-ranker": (0.929, 0.846, 0.699, 0.386), "MiniLM + re-ranker": (0.921, 0.882, 0.790, 0.404)}
        names = ["faithfulness", "context_recall", "context_precision", "factual_correctness_f1"]
        _write("ragas_runs.csv", ["run_date", "config", "metric", "value"],
               [["2026-12-01", cfg, n, v] for cfg, vals in seed.items() for n, v in zip(names, vals)])
    else:
        print("ragas_runs.csv kept as is (edit or append to it yourself)")


if __name__ == "__main__":
    main()