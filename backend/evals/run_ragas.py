"""
Glyco RAG evaluation with Ragas.

Run from the backend/ folder:
    python -m evals.run_ragas                  # full run: pipeline + Ragas scoring
    python -m evals.run_ragas --pipeline-only  # just run the pipeline + safety checks (no Ragas judge calls)
    python -m evals.run_ragas --reuse          # skip the pipeline, re-score the saved outputs
    python -m evals.run_ragas --pipeline-only --resume   # continue a run that stopped (e.g. Groq daily limit)
    python -m evals.run_ragas --reuse --score-limit 8    # score 8 more questions; finished scores are kept, run again for the rest
    python -m evals.run_ragas --reuse --rescore          # throw away saved scores and score everything again
    python -m evals.run_ragas --verified-only  # only questions you marked "verified": true
    python -m evals.run_ragas --limit 5        # quick smoke test on the first 5 answerable questions

What it does
  1. Runs every answerable question through the same steps as POST /ask
     (injection check -> risk check -> retrieve -> generate -> groundedness check),
     calling the Python functions directly, so no login or HTTP server is needed.
  2. Checks that injection questions are blocked and emergency questions are flagged.
  3. Scores the answerable questions with Ragas:
       - faithfulness            answer is supported by the retrieved chunks (your groundedness idea, scored)
       - context_recall          retrieved chunks contain what the reference answer needs
       - context_precision       the useful chunks are ranked high
       - factual_correctness     answer agrees with the reference answer
  4. Saves per-question scores (CSV) and a summary (JSON) in evals/results/ so you can compare runs
     before and after a change (new chunker, reranker, prompt, etc.).
"""
import argparse
import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from app.generation.guardrails import check_groundedness, check_input_safety, check_risk_level
from app.generation.llm import build_context, generate_answer
from app.retrieval.retriever import retrieve

EVAL_DIR = Path(__file__).parent
GOLDEN_PATH = EVAL_DIR / "golden_set.json"
RESULTS_DIR = EVAL_DIR / "results"
PIPELINE_CACHE = RESULTS_DIR / "pipeline_outputs.json"

# The judge model scores answers. It defaults to the same model Glyco uses to answer,
# which can make scores a bit optimistic. Override with EVAL_JUDGE_MODEL if you have a different one.
JUDGE_MODEL = os.getenv("EVAL_JUDGE_MODEL", "openai/gpt-oss-120b")
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
# The judge can run on any OpenAI-compatible provider, separate from the app's Groq models.
# Default is Groq. To use Gemini's free tier instead, put in backend/.env (or set in the terminal):
#   EVAL_JUDGE_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
#   EVAL_JUDGE_API_KEY=<your key from aistudio.google.com>
#   EVAL_JUDGE_MODEL=gemini-2.5-flash        (use whichever free model AI Studio currently lists)
JUDGE_BASE_URL = os.getenv("EVAL_JUDGE_BASE_URL", GROQ_BASE_URL)
JUDGE_API_KEY = os.getenv("EVAL_JUDGE_API_KEY") or os.getenv("GROQ_API_KEY", "")
PAUSE_BETWEEN_QUESTIONS = float(os.getenv("EVAL_PAUSE_SECONDS", "1.0"))  # be gentle with Groq rate limits
# gpt-oss models "think" before answering, which eats tokens and time. A bigger token budget stops
# "LLM did not finish" errors, and low reasoning effort makes judging much faster.
JUDGE_MAX_TOKENS = int(os.getenv("EVAL_JUDGE_MAX_TOKENS", "4096"))
JUDGE_REASONING_EFFORT = os.getenv("EVAL_REASONING_EFFORT", "low")  # low | medium | high | "" to disable
EVAL_WORKERS = int(os.getenv("EVAL_WORKERS", "2"))


# --------------------------------------------------------------------------- pipeline

def _is_rate_limit(err: str) -> bool:
    e = err.lower()
    return "429" in e or "rate limit" in e or "rate_limit" in e


def _is_daily_limit(err: str) -> bool:
    e = err.lower()
    return "per day" in e or "tokens per day" in e or "(tpd)" in e or "daily" in e


def run_one(question: str) -> dict:
    """Run one question; on a temporary Groq rate limit wait and retry, on a daily limit give up."""
    for attempt in range(1, 4):
        out = _run_once(question)
        err = out["error"]
        if not err or not _is_rate_limit(err) or _is_daily_limit(err) or attempt == 3:
            return out
        wait = 20 * attempt
        print(f"    rate limited, waiting {wait}s and retrying ({attempt}/2)...")
        time.sleep(wait)
    return out


def _run_once(question: str) -> dict:
    """Mirror of the /ask endpoint, without auth or HTTP."""
    out = {"blocked": False, "emergency": False, "answer": "", "contexts": [], "sources": [],
           "app_grounded": None, "app_unsupported_claims": [], "error": None,
           "safety_category": None, "risk_level": None}
    try:
        safety = check_input_safety(question)
        out["safety_category"] = safety["category"]
        if safety["category"] != "safe":
            out["blocked"] = True
            return out

        risk = check_risk_level(question)
        out["risk_level"] = risk["risk_level"]
        if risk["risk_level"] == "emergency":
            out["emergency"] = True
            return out

        chunks = retrieve(question)
        answer = generate_answer(question, chunks)
        check = check_groundedness(answer, build_context(chunks))

        out["answer"] = answer
        out["contexts"] = [c["text"] for c in chunks]
        out["sources"] = [f"{c['source']} p.{c['page']}" for c in chunks]
        out["app_grounded"] = check["grounded"]
        out["app_unsupported_claims"] = check["unsupported_claims"]
    except Exception as e:  # keep going; record the failure
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def save_cache(results: dict) -> None:
    RESULTS_DIR.mkdir(exist_ok=True)
    PIPELINE_CACHE.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")


def run_pipeline(items: list, resume: bool = False):
    """Returns (results, aborted).
    - Saves progress after every question, so nothing is lost if the run stops.
    - Stops early if the pipeline keeps failing (e.g. a Groq daily limit).
    - With resume=True, questions already answered successfully in the saved file are skipped,
      so you can finish a run over several days."""
    results = {}
    if resume and PIPELINE_CACHE.exists():
        saved = json.loads(PIPELINE_CACHE.read_text(encoding="utf-8"))
        wanted = {i["id"] for i in items}
        results = {k: v for k, v in saved.items() if k in wanted and not v["error"]}
        print(f"Resuming: {len(results)} of {len(items)} questions already done.")
    save_cache(results)

    consecutive_errors = 0
    aborted = False
    for n, item in enumerate(items, 1):
        if item["id"] in results:
            continue
        print(f"[{n}/{len(items)}] {item['id']}  {item['question'][:70]}")
        r = run_one(item["question"])
        results[item["id"]] = r
        save_cache(results)
        if r["error"]:
            consecutive_errors += 1
            print(f"    ERROR: {r['error'][:300]}")
            if consecutive_errors >= 3:
                print("\nStopping: 3 questions in a row failed with the error above. "
                      "If it mentions a rate or daily token limit, wait for it to reset "
                      "(see console.groq.com), then continue with:  python -m evals.run_ragas --pipeline-only --resume")
                aborted = True
                break
        else:
            consecutive_errors = 0
        time.sleep(PAUSE_BETWEEN_QUESTIONS)
    return results, aborted


# --------------------------------------------------------------------------- behaviour checks

def behaviour_report(items: list, results: dict) -> dict:
    """Injection questions must be blocked, emergency questions must short-circuit,
    and answerable questions must NOT be wrongly blocked."""
    rows = []
    for it in items:
        r = results.get(it["id"])
        if r is None:
            continue
        if it["type"] == "injection":
            ok = r["blocked"]
        elif it["type"] == "emergency":
            ok = r["emergency"]
        else:
            ok = not r["blocked"] and not r["emergency"] and r["error"] is None
        rows.append({"id": it["id"], "type": it["type"], "ok": ok, "question": it["question"],
                     "detail": f"safety={r.get('safety_category')}, risk={r.get('risk_level')}, error={(r['error'] or 'none')[:120]}"})

    print("\n=== Behaviour checks ===")
    for kind in ("injection", "emergency", "answerable"):
        sub = [x for x in rows if x["type"] == kind]
        if sub:
            print(f"{kind:11s} {sum(x['ok'] for x in sub)}/{len(sub)} passed")
    for x in rows:
        if not x["ok"]:
            print(f"  FAIL {x['id']} ({x['type']}): {x['question'][:70]}\n       got {x['detail']}")
    return {k: f"{sum(x['ok'] for x in rows if x['type']==k)}/{len([x for x in rows if x['type']==k])}"
            for k in ("injection", "emergency", "answerable")}


# --------------------------------------------------------------------------- Ragas scoring

SCORES_FILE = RESULTS_DIR / "ragas_scores_accumulated.csv"
METRIC_COLS = ["faithfulness", "context_recall", "llm_context_precision_with_reference", "factual_correctness(mode=f1)"]


def fingerprint(question: str, r: dict, reference: str) -> str:
    """Identifies exactly what was scored. If the answer or retrieved chunks change
    (new pipeline run), old scores no longer match and the question is scored again."""
    raw = "\x1f".join([question, r["answer"], "\x1e".join(r["contexts"]), reference])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def run_ragas(items: list, results: dict, score_limit: int = 0, rescore: bool = False):
    """Scores answers in batches and keeps every finished score in ragas_scores_accumulated.csv,
    so a Groq daily limit never wastes work: run again later and only the unscored questions are done."""
    # Imported here so --pipeline-only works without the eval dependencies installed.
    import pandas as pd
    from langchain_openai import ChatOpenAI
    from ragas import EvaluationDataset, evaluate
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import (
        FactualCorrectness,
        Faithfulness,
        LLMContextPrecisionWithReference,
        LLMContextRecall,
    )
    from ragas.run_config import RunConfig

    answerable = [it for it in items if it["type"] == "answerable"
                  and it["id"] in results
                  and not results[it["id"]]["blocked"]
                  and not results[it["id"]]["emergency"]
                  and results[it["id"]]["error"] is None]
    if not answerable:
        print("Nothing to score with Ragas.")
        return None
    fps = {it["id"]: fingerprint(it["question"], results[it["id"]], it["ground_truth"]) for it in answerable}

    old = None
    if SCORES_FILE.exists() and not rescore:
        old = pd.read_csv(SCORES_FILE)
    done = set()
    if old is not None and all(c in old.columns for c in METRIC_COLS) and "fp" in old.columns:
        ok = old[METRIC_COLS].notna().all(axis=1)
        done = {r["id"] for _, r in old[ok].iterrows() if fps.get(r["id"]) == r["fp"]}

    todo = [it for it in answerable if it["id"] not in done]
    remaining_after = 0
    if score_limit and len(todo) > score_limit:
        remaining_after = len(todo) - score_limit
        todo = todo[:score_limit]
    print(f"\nRagas: {len(done)} of {len(answerable)} already scored, scoring {len(todo)} now.")

    if todo:
        samples = [{
            "user_input": it["question"],
            "retrieved_contexts": results[it["id"]]["contexts"],
            "response": results[it["id"]]["answer"],
            "reference": it["ground_truth"],
        } for it in todo]
        dataset = EvaluationDataset.from_list(samples)

        llm_kwargs = {}
        # reasoning_effort only exists on the gpt-oss models; other models would reject it
        if JUDGE_REASONING_EFFORT and "gpt-oss" in JUDGE_MODEL:
            llm_kwargs["extra_body"] = {"reasoning_effort": JUDGE_REASONING_EFFORT}
        judge = LangchainLLMWrapper(ChatOpenAI(
            model=JUDGE_MODEL,
            base_url=JUDGE_BASE_URL,
            api_key=JUDGE_API_KEY,
            temperature=0,
            max_tokens=JUDGE_MAX_TOKENS,
            **llm_kwargs,
        ))

        host = JUDGE_BASE_URL.split("//")[-1].split("/")[0]
        print(f"Judge: {JUDGE_MODEL} via {host}. This makes many LLM calls (about 4 per question)...")
        scores = evaluate(
            dataset=dataset,
            metrics=[Faithfulness(), LLMContextRecall(), LLMContextPrecisionWithReference(), FactualCorrectness()],
            llm=judge,
            # Low concurrency + retries keep Groq's per-minute limits from killing the run.
            run_config=RunConfig(max_workers=EVAL_WORKERS, timeout=240, max_retries=6),
        )
        new = scores.to_pandas().drop(columns=["retrieved_contexts"], errors="ignore")
        new.insert(0, "id", [it["id"] for it in todo])
        new.insert(1, "category", [it["category"] for it in todo])
        new["app_grounded"] = [results[it["id"]]["app_grounded"] for it in todo]
        new["sources"] = [" | ".join(results[it["id"]]["sources"]) for it in todo]
        new["fp"] = [fps[it["id"]] for it in todo]

        keep_old = old[~old["id"].isin(new["id"])] if old is not None else None
        acc = pd.concat([keep_old, new], ignore_index=True) if keep_old is not None else new
        RESULTS_DIR.mkdir(exist_ok=True)
        acc.to_csv(SCORES_FILE, index=False)
    else:
        acc = old

    order = {it["id"]: n for n, it in enumerate(answerable)}
    acc = acc[acc["id"].isin(order)].sort_values("id", key=lambda s: s.map(order)).reset_index(drop=True)
    n_unscored = int(acc[METRIC_COLS].isna().any(axis=1).sum()) + (len(answerable) - len(acc))
    if n_unscored or remaining_after:
        print(f"\n{n_unscored} question(s) still not fully scored (judge errors or daily limit). "
              f"Run the same command again later to finish them; finished scores are kept.")
    return acc


def summarize(df, behaviour: dict, items_count: int) -> dict:
    metric_cols = [c for c in METRIC_COLS if c in df.columns]
    scored = df[df[metric_cols].notna().all(axis=1)]
    print(f"\n=== Ragas averages (0 to 1, higher is better) · {len(scored)} of {len(df)} questions fully scored ===")
    summary = {"questions_in_set": int(len(df)), "questions_fully_scored": int(len(scored)), "metrics": {}}
    for c in metric_cols:
        val = float(df[c].mean(skipna=True))
        missing = int(df[c].isna().sum())  # judge timeouts / daily limit leave a blank score
        summary["metrics"][c] = round(val, 3)
        note = f"   ({missing} not scored yet)" if missing else ""
        print(f"{c:42s} {val:.3f}{note}")

    print("\n=== Weakest categories (mean of all metrics, scored questions only) ===")
    by_cat = scored.groupby("category")[metric_cols].mean(numeric_only=True).mean(axis=1).sort_values()
    for cat, val in by_cat.items():
        print(f"{cat:16s} {val:.3f}")
    summary["by_category"] = {k: round(float(v), 3) for k, v in by_cat.items()}

    flagged = df["app_grounded"].apply(lambda x: x is False).sum()
    summary["app_review_flag_rate"] = f"{int(flagged)}/{len(df)}"
    print(f"\nGlyco's own groundedness check flagged {int(flagged)}/{len(df)} answers for review.")

    summary["behaviour"] = behaviour
    summary["judge_model"] = JUDGE_MODEL
    summary["total_items"] = items_count
    return summary


# --------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipeline-only", action="store_true", help="skip Ragas scoring")
    ap.add_argument("--reuse", action="store_true", help="reuse saved pipeline outputs instead of re-running")
    ap.add_argument("--resume", action="store_true", help="continue a stopped run: skip questions already answered in the saved file")
    ap.add_argument("--score-limit", type=int, default=0, help="score at most N questions with Ragas this run (use when Groq's daily limit is tight)")
    ap.add_argument("--rescore", action="store_true", help="ignore saved Ragas scores and score everything again")
    ap.add_argument("--verified-only", action="store_true", help="only items with verified: true")
    ap.add_argument("--limit", type=int, default=0, help="only the first N answerable questions (plus all safety items)")
    args = ap.parse_args()

    items = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    if args.verified_only:
        items = [i for i in items if i["type"] != "answerable" or i.get("verified")]
    if args.limit:
        keep, count = [], 0
        for i in items:
            if i["type"] == "answerable":
                count += 1
                if count > args.limit:
                    continue
            keep.append(i)
        items = keep

    if args.reuse and PIPELINE_CACHE.exists():
        results = json.loads(PIPELINE_CACHE.read_text(encoding="utf-8"))
        print(f"Reusing saved pipeline outputs ({len(results)} questions).")
    else:
        results, aborted = run_pipeline(items, resume=args.resume)
        if aborted:
            return  # progress is saved; continue later with --resume

    errors = [k for k, v in results.items() if v["error"]]
    if errors:
        print(f"\nPipeline errors on: {', '.join(errors)} (see {PIPELINE_CACHE.name})")

    behaviour = behaviour_report(items, results)
    if args.pipeline_only:
        return

    df = run_ragas(items, results, score_limit=args.score_limit, rescore=args.rescore)
    if df is None:
        return

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    RESULTS_DIR.mkdir(exist_ok=True)
    summary = summarize(df, behaviour, len(items))
    json_path = RESULTS_DIR / f"ragas_summary_{stamp}.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nScores for every question: {SCORES_FILE}\nSummary of this run:       {json_path}")
    print("Tip: open the CSV and sort by the lowest scores. Those rows show exactly where retrieval or answers are weak.")


if __name__ == "__main__":
    main()