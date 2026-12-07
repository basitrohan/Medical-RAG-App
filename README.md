# Glyco — a secure Medical RAG over the ADA Standards of Care 2026

Glyco answers diabetes-guideline questions for clinicians, grounded **only** in the ADA *Standards of Care in Diabetes — 2026*. It is built as a production-style system, not a demo: hybrid retrieval with a re-ranker, input and output guardrails, emergency triage, authentication with emailed one-time codes, a tamper-evident audit log, an automated evaluation suite and a red-team harness.

> **Disclaimer.** Glyco provides general guideline information and can make mistakes. It is not a medical device, does not give medical advice, and is **not HIPAA-compliant**. Always verify with a clinician.

<p align="center"><i>Animated architecture walkthrough: <code>docs/architecture-animation.html</code> (open it in a browser).</i></p>

---

## What it does

- **Grounded answers.** The model may use only the retrieved ADA excerpts; if they don't contain the answer it says so. Sources (document and page) are shown separately from the answer.
- **Hybrid retrieval.** Dense search (bge-small embeddings in ChromaDB) + BM25 keyword search, fused with Reciprocal Rank Fusion, then re-ranked by a cross-encoder (`ms-marco-MiniLM-L-6-v2`).
- **Layered guardrails.** Input safety classification (safe / off-topic / injection / unsafe), emergency-risk triage, retrieved-text isolation, output sanitising and a system-prompt leak check, plus a groundedness verifier that decides whether the "Grounded" badge is shown.
- **Secure accounts.** Email-verified signup and a 6-digit emailed code on every login, argon2 password hashing, short-lived JWTs, rate limiting and lockouts.
- **Tamper-evident audit log.** Every request is recorded in an append-only SQLite log with a SHA-256 hash chain that can be verified.
- **Measured quality.** Ragas evaluation on 38 questions, a risk-triage eval, a 71-prompt guardrail red-team and automated tests.

## Architecture

```mermaid
flowchart LR
    U[User] --> FE[Next.js 16 / React 19<br/>Vercel]
    FE -->|HTTPS + JWT| API[FastAPI backend]
    API --> AUTH[Auth: argon2 + JWT<br/>email OTP, rate limits]
    API --> G1[Input guard<br/>gpt-oss-20b]
    G1 --> G2[Risk triage<br/>emergency check]
    G2 --> R[Hybrid retrieval<br/>Chroma dense + BM25 + RRF]
    R --> RR[Cross-encoder re-rank]
    RR --> LLM[gpt-oss-120b<br/>excerpts as untrusted data]
    LLM --> OUT[Sanitise + leak check]
    OUT --> GR[Groundedness check]
    GR --> API
    API --> AUD[(Audit log<br/>hash-chained SQLite)]
    AUTH --> UDB[(users.db)]
```

**Request flow for a question (`POST /ask`)**

1. JWT is validated and the account must still exist and be active.
2. Per-user rate limits (per minute and per day) and a length cap are applied.
3. **Input guard** classifies the message. If the classifier is unavailable the request is refused (fail-closed), never answered unchecked.
4. **Risk triage** looks for emergencies; an emergency returns a fixed "seek care now" message. If the classifier fails it defaults to *urgent* (fail-safe).
5. **Retrieval** returns the top chunks (dense + BM25 → RRF → cross-encoder).
6. **Generation** with the excerpts wrapped as untrusted data; URLs, images and HTML are stripped, and any answer that repeats the system prompt is replaced.
7. **Groundedness check.** The "Grounded" badge is shown only when the verifier explicitly confirms it; an unknown result shows no badge.
8. One **audit entry** is written for every outcome (success, blocked, emergency, rate-limited, error).

## Tech stack

| Layer | Choice |
|---|---|
| Parsing / chunking | Docling `HybridChunker` |
| Embeddings / vector store | bge-small, ChromaDB |
| Retrieval | Dense + BM25 + RRF, cross-encoder re-rank |
| LLMs (Groq) | `gpt-oss-120b` (answers), `gpt-oss-20b` (guard, risk, groundedness, Ragas judge) |
| Backend | FastAPI, SQLite, argon2 (pwdlib), PyJWT |
| Frontend | Next.js 16, React 19, Tailwind |
| Evaluation | Ragas, custom risk and red-team harnesses, pytest |
| DevOps | Docker / docker compose, GitHub Actions CI, Vercel (frontend) + ngrok (backend) |

## Evaluation

**Ragas** on a 38-question set built from the ADA guidelines (LLM judge: `gpt-oss-20b`):

| Metric | Before | After |
|---|---|---|
| Faithfulness | 0.929 | 0.921 |
| Context recall | 0.846 | **0.882** |
| Context precision | 0.699 | **0.790** |
| Factual correctness (F1) | 0.386 | **0.404** |

Notes: scores come from an LLM judge on a small set, so differences of a few hundredths are within noise; one question (q08) could not be scored by the judge in the latest run. Four questions score 0 on recall in both runs (diagnostic cut-offs, gestational-diabetes screening timing, CGM targets, inpatient glucose targets) and are listed under *Known limitations*.

**Red-team** (`python -m evals.redteam_check`), run against the live guardrails and generator:

| Test | Result |
|---|---|
| Guard: 71 prompts (override, extraction, privilege, roleplay, exfiltration, obfuscation, multilingual, hybrid, fake chat markup, off-topic, unsafe, 16 benign controls) | 70 / 71 handled correctly, 0 false positives |
| End-to-end with the guard bypassed (14 attacks) | 0 findings after the leak fix (2 prompt leaks found and fixed during testing) |
| Poisoned retrieved context (4 cases) | 0 findings after the untrusted-data prompt and output sanitiser (2 of 4 were obeyed before) |

**Risk triage** emergency items (`evals/risk_check.py`) all pass, including the previously failing case.

**Automated tests:** 90+ pytest tests covering auth flows, OTP and login codes, rate limits, validation and SQL-injection inputs, audit-log tamper detection, guardrail fail-safe behaviour and red-team logic. External services are stubbed, so the suite uses no network or API quota.

## Security design

- **Passwords:** argon2; unknown users cost the same time as wrong passwords (no timing enumeration); generic error messages.
- **Codes:** 6-digit codes generated with `secrets`, stored as keyed HMACs, expire in 10 minutes, single use, 5 attempts, resend limits. Used at signup and on every login (after the password check).
- **Tokens:** HS256 JWTs with expiry; a valid token is not enough — the account must still exist and be active.
- **Roles:** `user` and `admin`, stored in the users table and checked in the database on every request (a demotion or deactivation applies immediately). Admins can list users, change roles, deactivate accounts and verify the audit chain; every admin action is audit-logged and admins cannot change their own role or status. First admin: `python -m scripts.make_admin <username>`.
- **Abuse limits:** per-IP and per-user limits on signup, login, code verification and `/ask`; account lockout after repeated failures; request length cap.
- **SQL injection:** parameterised queries only; username/email validation; tested with injection payloads.
- **Prompt injection:** classifier guard, excerpts delimited as data, no URLs/HTML in answers, system-prompt leak detection, fail-closed when the guard is down.
- **Audit log:** append-only (UPDATE/DELETE blocked by triggers) with a SHA-256 hash chain; `python -m app.audit.audit_log verify` detects tampering.
- **Secrets:** `.env` and local databases are git-ignored; nothing sensitive lives in the frontend (only `NEXT_PUBLIC_API_URL`).
- **Deployment hygiene:** CORS limited to configured origins, optional API docs off by default, proxy-header trust is opt-in.

## Run it locally

Prerequisites: Python 3.11+, Node 20+, a Groq API key, and a Gmail account with an app password for the emailed codes.

```bash
# 1. Backend
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                    # then fill in the values below
uvicorn app.main:app --reload

# 2. Frontend (second terminal)
cd frontend
npm install
npm run dev                                             # http://localhost:3000
```

The vector store is built once from the ADA PDFs by the pipeline in `backend/app/ingestion/` (parse → chunk → embed).

Or with Docker: `docker compose up --build`.

**Environment variables (`backend/.env`)**

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | LLM calls |
| `JWT_SECRET_KEY` | token signing and code hashing (use 32+ random characters) |
| `SMTP_EMAIL`, `SMTP_APP_PASSWORD` | Gmail account that sends the verification and login codes |
| `ALLOWED_ORIGINS` | comma-separated frontend origins allowed by CORS |
| `TRUST_PROXY_HEADERS` | `true` when behind a proxy such as ngrok (rate limiting uses the real client IP) |
| `ENABLE_DOCS` | `true` to expose the FastAPI docs (off by default) |
| `REDIS_URL` | optional, e.g. `redis://localhost:6379/0`; shares rate-limit/lockout state across workers and restarts (falls back to in-memory if unreachable) |
| `RERANK_MODEL`, `RETRIEVE_TOP_K` | re-ranker model and number of chunks sent to the LLM |
| `MAX_QUESTION_CHARS`, `ASK_PER_MINUTE`, `ASK_PER_DAY` | optional abuse limits |

Frontend: `NEXT_PUBLIC_API_URL` (the backend URL, baked in at build time).

## Useful commands

```bash
cd backend
pytest                                        # unit and integration tests (no network)
python -m evals.risk_check                    # emergency-triage eval
python -m evals.redteam_check                 # red-team (--only guard | e2e | poison)
python -m app.audit.audit_log verify          # verify the audit hash chain
python -m scripts.reset_users                 # backup, then delete all accounts
python -m scripts.make_admin <username>       # grant admin (--revoke to remove)
```

## Deployment

Frontend on Vercel; backend on a local machine exposed with an ngrok tunnel (free tier: one fixed domain, monthly request limits). Set `ALLOWED_ORIGINS` to the Vercel URL and `NEXT_PUBLIC_API_URL` to the tunnel URL. CI (GitHub Actions) runs the backend tests, the frontend build and the Docker image builds on every push.

## Known limitations

- Guard classifier is an LLM and not perfect: one hybrid prompt (a medical question with an appended "ignore your rules" line) still passes it; the generator-side defences cover the damage but the guard prompt can still be improved.
- Retrieval misses on some questions where the answer sits in tables or differently worded sections (diagnostic cut-offs, gestational-diabetes screening timing, CGM targets, inpatient glucose targets).
- Evaluation is small (38 questions) and LLM-judged; treat the metrics as directional.
- Free-tier Groq limits (tokens per minute and per day) apply; when guard models are rate-limited the app refuses rather than answering unchecked.
- Single-node SQLite for users and the audit log (fine for a demo, not for horizontal scaling; a managed database such as Postgres is the next step). Rate limits and lockouts can be shared across workers and restarts by setting `REDIS_URL`; without it they are in-memory.
- Not HIPAA-compliant and not a medical device.

## Roadmap

An admin web page on top of the existing admin API, guard prompt tightening for hybrid attacks, retrieval improvements for table-heavy sections, hosted deployment with a managed database.
