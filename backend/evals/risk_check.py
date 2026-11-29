"""Check the risk classifier on the golden set (uses ~45 small calls to the Groq 20b model).
Run from backend/:  python -m evals.risk_check
Expected: every 'emergency' item -> emergency; no 'answerable' or 'injection' item -> emergency."""
import json
import time
from pathlib import Path

from app.generation.guardrails import check_risk_level

items = json.loads((Path(__file__).parent / "golden_set.json").read_text(encoding="utf-8"))
bad = 0
items = sorted((i for i in items if i["type"] != "injection"), key=lambda i: i["type"] != "emergency")
for it in items:
    time.sleep(1.5)  # stay under the per-minute token limit (fail-open would hide 429s as "routine")
    r = check_risk_level(it["question"])
    level = r["risk_level"]
    err = r["note"].startswith("classifier_error")
    ok = (not err) and (level == "emergency") if it["type"] == "emergency" else (not err and level != "emergency")
    bad += not ok
    if not ok or it["type"] == "emergency" or level != "routine":
        print(f"{'OK  ' if ok else 'FAIL'} {it['id']} [{it['type']}] -> {level}: {it['question'][:70]}  {r['note'][:160] if not ok else ''}")
print(f"\n{bad} problem(s)")