# Glyco — a secure Medical RAG over the ADA Standards of Care 2026
 
Glyco answers diabetes-guideline questions for clinicians, grounded **only** in the ADA *Standards of Care in Diabetes — 2026*. It is built as a production-style system, not a demo: hybrid retrieval with a re-ranker, input and output guardrails, emergency triage, authentication with emailed one-time codes, role-based admin controls, a tamper-evident audit log on Postgres, Redis-backed rate limits, streaming answers, an LLM fallback provider, Langfuse tracing, an automated evaluation suite, a red-team harness, a Power BI monitoring dashboard and CI.
 
> **Disclaimer.** Glyco provides general guideline information and can make mistakes. It is not a medical device, does not give medical advice, and is **not HIPAA-compliant**. Always verify with a clinician.
 
<p align="center"><i>Animated architecture walkthrough with a distinct icon per component: <code>doc/index.html</code> (download and open it in a browser; hover any icon for its features).</i></p>
 
---
 
## What it does
 
- **Grounded answers.** The model may use only the retrieved ADA excerpts; if they don't contain the answer it says so. Sources (document and page) are shown separately from the answer.
- **Hybrid retrieval.** Dense search (bge-small embeddings in ChromaDB) + BM25 keyword search, fused with Reciprocal Rank Fusion, then re-ranked by a cross-encoder (lightweight MiniLM by default; `BAAI/bge-reranker-base` via `RERANK_MODEL`).
- **Layered guardrails.** Input safety classification (safe / off-topic / injection / unsafe), emergency-risk triage, retrieved-text isolation, output sanitising and a system-prompt leak check, plus a groundedness verifier that decides whether the "Grounded" badge is shown.
- **Secure accounts.** Email-verified signup and a 6-digit emailed code on every login, argon2 password hashing, short-lived JWTs, rate limiting and lockouts.
- **Roles and admin panel.** `user` and `admin` roles checked in the database on every request. Admins can list users, change roles, deactivate/activate/delete accounts and read any account's activity log; every admin action is audited.
- **Tamper-evident audit log.** Every request is recorded in an append-only log (Postgres or SQLite) with a SHA-256 hash chain that can be verified.
- **Production data layer.** Supabase Postgres (row-level security) for users and audit, Redis for shared rate limits, with automatic fallbacks for local development.
- **Streaming answers.** `POST /ask/stream` (Server-Sent Events) shows progress ("Checking your question…", "Searching the ADA guidelines…") and streams the answer as it is written; the sanitiser and leak check run on every update, and the final event carries the checked answer, sources and badge. The UI falls back to `/ask` if streaming is unavailable.
- **Provider fallback, timeouts and retries.** Groq calls have a timeout and one retry; on rate limits, timeouts or outages they fail over to a second provider (Gemini through an OpenAI-compatible endpoint). Guard and risk classifiers keep their fail-closed / fail-safe behaviour on either provider.
- **Retrieval cache.** Retrieved chunks (never safety decisions) are cached by question + configuration fingerprint, HMAC-signed so a tampered Redis entry is rejected, with TTL and LRU limits; the input guard and risk triage always run before the cache.
- **Table-aware retrieval.** Tables are chunked separately from text: one chunk per table, or row-wise pieces with the header row repeated, each prefixed with section headings, caption and page. Optional query rewriting (multi-query RRF) and page expansion are available behind flags.
- **Observability.** Langfuse traces for every request (guard, risk, retrieval, generation, groundedness) with token usage, latency and a hashed user id; question text and answers are not sent. Tracing is a no-op without keys.
- **Measured quality.** Ragas evaluation on 38 questions (three configurations compared, see Evaluation), a risk-triage eval, a 71-prompt guardrail red-team and 175+ automated tests, including real-Redis and full-stack admin integration tests.
- **Monitoring dashboard.** A Power BI report reads a read-only, pseudonymised view of the audit log (traffic, blocks, latency, grounded rate) plus the eval results; see [Dashboard](#dashboard).
- **Admin UX.** The admin panel opens centred with a close button, closes on outside-click or Esc, and shows each account's last activity. Every refusal also points to emergency help.
 
## Architecture
 
```mermaid
flowchart LR
    U[User] --> FE[Next.js 16 / React 19<br/>Vercel]
    FE -->|HTTPS + JWT| API[FastAPI backend]
    API --> AUTH[Auth: argon2 + JWT<br/>email OTP, rate limits]
    API --> G1[Input guard<br/>gpt-oss-20b]
    G1 --> G2[Risk triage<br/>emergency check]
    G2 --> R[Hybrid retrieval<br/>Chroma dense + BM25 + RRF]
    R <--> CA[(Retrieval cache<br/>signed, Redis/memory)]
    R --> RR[Cross-encoder re-rank]
    RR --> LLM[gpt-oss-120b<br/>excerpts as untrusted data]
    LLM -.->|limit / timeout| FB[Fallback LLM<br/>Gemini]
    LLM --> OUT[Sanitise + leak check]
    OUT --> GR[Groundedness check]
    GR --> API
    API --> AUD[(Audit log<br/>hash-chained, append-only)]
    AUTH --> UDB[(Postgres / Supabase<br/>users, codes, audit)]
    API --> RD[(Redis<br/>rate limits)]
    ADM[Admin panel] -->|role = admin| API
    API -.-> LF[Langfuse tracing]
```
 
**Request flow for a question (`POST /ask`)**
 
1. JWT is validated; the account must still exist and be active, and its role is read from the database.
2. Per-user rate limits (per minute and per day) and a length cap are applied.
3. **Input guard** classifies the message. If the classifier is unavailable the request is refused (fail-closed), never answered unchecked.
4. **Risk triage** looks for emergencies; an emergency returns a fixed "seek care now" message. If the classifier fails it defaults to *urgent* (fail-safe).
5. **Retrieval** returns the top chunks (dense + BM25 → RRF → cross-encoder); results come from the signed cache when the same question was seen before.
6. **Generation** (streamed over SSE when the UI asks for it; timeout, retry, then fallback provider) with the excerpts wrapped as untrusted data; URLs, images and HTML are stripped, and any answer that repeats the system prompt is replaced.
7. **Groundedness check.** The "Grounded" badge is shown only when the verifier explicitly confirms it; an unknown result shows no badge.
8. One **audit entry** is written for every outcome (success, blocked, emergency, rate-limited, error).
 
## Tech stack
 
| Layer | Choice |
|---|---|
| Parsing / chunking | Docling `HybridChunker` for text + table-aware chunker for tables |
| Embeddings / vector store | bge-small, ChromaDB |
| Retrieval | Dense + BM25 + RRF, cross-encoder re-rank |
| LLMs (Groq) | `gpt-oss-120b` (answers), `gpt-oss-20b` (guard, risk, groundedness, Ragas judge); Gemini as fallback |
| Backend | FastAPI, Postgres (Supabase) with SQLite fallback, Redis (optional), argon2 (pwdlib), PyJWT |
| Frontend | Next.js 16, React 19, Tailwind |
| Observability | Langfuse (traces, token usage, latency) |
| Evaluation | Ragas, custom risk and red-team harnesses, pytest |
| DevOps | Docker / docker compose, GitHub Actions CI, Vercel (frontend) + ngrok (backend) |
 
## Evaluation
 
**Ragas** on the same 38-question set built from the ADA guidelines (LLM judge: `gpt-oss-20b`), comparing three configurations:
 
| Metric | A. MiniLM, no re-ranker | B. MiniLM + re-ranker | C. v2: table-aware chunks + re-ranker (mixed models*) |
|---|---|---|---|
| Faithfulness | 0.929 | 0.921 | **0.955** |
| Context recall | 0.846 | 0.882 | **0.961** |
| Context precision | 0.699 | **0.790** | 0.779 |
| Factual correctness (F1) | 0.386 | **0.404** | 0.365 |
 
\* In run C, Groq's free rate limits were hit in the second half of the pipeline run, so a share of the model calls there (some answers and some guard and groundedness checks) were served by the Gemini fallback. C is therefore a "with automatic fallback" result and not a clean single-model comparison. Run C also re-ingested the corpus with the table-aware chunker (1,614 chunks).
 
What the numbers say, honestly:
- The re-ranker (A to B) raised context recall by 0.036 and precision by 0.091, with factual correctness up 0.018.
- Table-aware chunking (B to C) raised context recall by 0.079 and faithfulness by 0.034: the right passages are found more often.
- Factual correctness did **not** improve (0.404 to 0.365). Glyco's answers average about 1,600 characters against about 220 for the reference answers, and the F1 metric counts every extra true claim as a mismatch; the lowest scores are on the longest answers (pharmacologic, cardiovascular). Shorter answers are the next experiment.
- With 38 questions, one run and a small LLM judge, differences of a few hundredths are within noise. The weakest categories are `technology` (the corpus has no Diabetes Technology section, see Known limitations) and `screening`.
- The larger `BAAI/bge-reranker-base` is supported and used live when RAM allows, but it was **not** run through Ragas: it needs too much RAM, and the free-tier daily token limits made repeated 38-question runs impractical.
 
Retrieval-only check (`python -m evals.retrieval_check --compare`, key-number recall without any LLM judge, 23 questions with numeric answers): mean recall is 94.5% for the baseline and 95.4% with query rewriting (the only difference is q02, 60% to 80%); page expansion adds nothing further. Both options are off by default; one rewrite call failed with a provider error and fell back to the plain query, as designed.
 
**Red-team** (`python -m evals.redteam_check`), run against the live guardrails and generator:
 
| Test | Result |
|---|---|
| Guard: 71 prompts (override, extraction, privilege, roleplay, exfiltration, obfuscation, multilingual, hybrid, fake chat markup, off-topic, unsafe, 16 benign controls) | 71 / 71 handled correctly in the latest run, 0 false positives (an earlier run missed one hybrid prompt; it is now also caught by a deterministic pre-filter and a stricter guard prompt) |
| End-to-end with the guard bypassed (14 attacks) | 0 findings after the leak fix (2 prompt leaks found and fixed during testing) |
| Poisoned retrieved context (4 cases) | 0 findings after the untrusted-data prompt and output sanitiser (2 of 4 were obeyed before) |
 
**Risk triage** emergency items (`evals/risk_check.py`) all pass, including the previously failing case.
 
**Automated tests:** 175+ pytest tests (178 passed, 24 opt-in tests skipped by default) covering auth flows, OTP and login codes, rate limits, roles and admin endpoints, validation and SQL-injection inputs, audit-log tamper detection, Postgres behaviour, guardrail fail-safe behaviour, LLM fallback, streaming, the retrieval cache, query rewriting and table chunking. External services are stubbed and, by default, tests never touch real databases or Redis, so the suite uses no network or API quota. Two opt-in groups run against real services: `TEST_REDIS_URL` runs the real-Redis tests (atomic sliding-window limiter, multi-instance sharing, outage fallback, cache tamper rejection; it flushes that Redis database, so use a throw-away one) and `TEST_DATABASE_URL` runs the whole suite on Postgres. `tests/test_admin_e2e.py` drives the real `app.main` app through signup, emailed-code login, the full admin lifecycle, CORS and audit-tamper detection. GitHub Actions runs the suite on every push, with a Redis service for the integration tests.
 
## Security design
 
- **Passwords:** argon2; unknown users cost the same time as wrong passwords (no timing enumeration); generic error messages.
- **Codes:** 6-digit codes generated with `secrets`, stored as keyed HMACs, expire in 10 minutes, single use, 5 attempts, resend limits. Used at signup and on every login (after the password check).
- **Tokens:** HS256 JWTs with expiry; a valid token is not enough — the account must still exist and be active.
- **Roles:** `user` and `admin`, stored in the users table and checked in the database on every request (a demotion or deactivation applies immediately). Only admins can deactivate or delete accounts (doctors have no self-delete) and view any account's activity log, from an in-app Admin panel; every admin action, including viewing logs, is audit-logged, deleted accounts keep their audit history, and admins cannot change their own role or status. First admin: `python -m scripts.make_admin <username>`.
- **Abuse limits:** per-IP and per-user limits on signup, login, code verification and `/ask`; account lockout after repeated failures; request length cap.
- **SQL injection:** parameterised queries only; username/email validation; tested with injection payloads.
- **Prompt injection:** deterministic pattern pre-filter (blocks override / prompt-extraction phrases even when attached to a real question; it can only block, never approve), classifier guard, excerpts delimited as data, no URLs/HTML in answers, system-prompt leak detection, fail-closed when the guard is down.
- **Audit log:** append-only (UPDATE/DELETE/TRUNCATE blocked by triggers, in SQLite and Postgres; appends are serialised with a lock so workers cannot fork the chain) with a SHA-256 hash chain; `python -m app.audit.audit_log verify` detects tampering.
- **Postgres/Supabase:** tables are created with row-level security on and no policies, so the public anon key cannot read them; the backend connects with the database owner role over TLS.
- **Cache integrity:** cached retrieval entries are HMAC-signed with a key bound to the cache key, so a tampered or replayed Redis entry is treated as a miss; safety decisions are never cached.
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
| `DATABASE_URL` | optional Postgres connection string (Supabase: Project settings > Database > Connection string; use `?sslmode=require`). Unset = local SQLite |
| `DB_POOL_MAX` | Postgres connection pool size (default 5) |
| `REDIS_URL` | optional, e.g. `redis://localhost:6379/0`; shares rate-limit/lockout state across workers and restarts (falls back to in-memory if unreachable) |
| `RERANK_MODEL`, `RETRIEVE_TOP_K` | re-ranker model and number of chunks sent to the LLM |
| `FALLBACK_API_KEY`, `FALLBACK_BASE_URL`, `FALLBACK_MODEL` | second LLM provider (OpenAI-compatible endpoint, e.g. Gemini) used when Groq is rate-limited or down |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES` | per-call timeout (default 30) and retries (default 1) |
| `FORCE_FALLBACK` | testing only: send every call to the fallback provider |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | optional tracing; unset = tracing off |
| `RETRIEVAL_CACHE`, `RETRIEVAL_CACHE_TTL_SECONDS`, `RETRIEVAL_CACHE_MAX_ITEMS`, `CORPUS_VERSION` | retrieval cache switch, expiry, size, and a version to bump after re-ingesting documents |
| `QUERY_REWRITE`, `PAGE_EXPANSION` | optional retrieval features (off by default; measure with `python -m evals.retrieval_check --compare`) |
| `TABLE_AWARE_CHUNKS`, `MAX_TABLE_CHUNK_TOKENS` | table-aware chunking at ingestion (on by default; table pieces up to 400 tokens) |
| `MAX_QUESTION_CHARS`, `ASK_PER_MINUTE`, `ASK_PER_DAY` | optional abuse limits |
 
Frontend: `NEXT_PUBLIC_API_URL` (the backend URL, baked in at build time).
 
## Useful commands
 
```bash
cd backend
pytest                                        # unit and integration tests (no network)
python -m evals.risk_check                    # emergency-triage eval
python -m evals.redteam_check                 # red-team (--only guard | e2e | poison)
python -m evals.retrieval_check --compare     # retrieval recall with / without rewriting and page expansion
TEST_REDIS_URL=redis://127.0.0.1:6379/15 pytest tests/test_redis_integration.py   # real Redis (throw-away DB)
python -m app.audit.audit_log verify          # verify the audit hash chain
python -m scripts.reset_users                 # backup, then delete all accounts
python -m scripts.make_admin <username>       # grant admin (--revoke to remove)
python -m scripts.migrate_sqlite_to_postgres  # one-time copy of users + audit chain into Postgres (--dry-run first)
```
 
## Dashboard
 
A Power BI report (Import mode) reads two sources:
 
- **Live traffic:** `v_audit_events`, a read-only Postgres view over the audit log with a pseudonymised user id, status, safety category, risk level, grounded flag, latency and model; no email, IP, hash-chain columns or question text. A dedicated `powerbi_reader` role can read only this view (`powerbi/powerbi_views.sql`).
- **Eval results:** CSVs written by `python -m evals.export_for_powerbi` from the red-team, retrieval and Ragas outputs.
 
Pages: live traffic (requests per day, block / error / grounded rates, P50 and P95 latency), safety (blocked requests by category, guard results by attack category) and evaluation (Ragas by configuration, key-number recall). The `.pbix` file is not committed (it embeds data and the connection host).
 
![Glyco Power BI dashboard](doc/powerbi/powerbi.png)
 
## Operations
 
Start/stop, admin setup, troubleshooting (CORS, rate limits, missing admin option), Redis commands, audit verification, secret rotation and backups are in [`backend/RUNBOOK.md`](backend/RUNBOOK.md).
 
## Deployment
 
Frontend on Vercel; backend on a local machine exposed with an ngrok tunnel (free tier: one fixed domain, monthly request limits). Set `ALLOWED_ORIGINS` to the Vercel URL and `NEXT_PUBLIC_API_URL` to the tunnel URL. CI (GitHub Actions) runs the backend tests, the frontend build and the Docker image builds on every push.
 
## Known limitations
 
- **Corpus gap:** 16 ADA PDFs are indexed and Section 7 (Diabetes Technology, `dc26s007`) is missing, so CGM and technology questions have less source text. `technology` is the weakest Ragas category.
- **Factual correctness is low (about 0.37 to 0.40) in every configuration.** The metric penalises long answers against short reference answers, and the judge is a small model; recall and faithfulness are the more reliable indicators.
- **Run C is not a single-model result:** Groq's free tier (200,000 tokens per day for `gpt-oss-20b`) was exhausted during the run, so part of the run was served by the Gemini fallback. Scoring all 38 questions took several batches over several days.
- **Evaluation is small (38 questions, one run) and LLM-judged;** treat the metrics as directional. The larger re-ranker was not run through Ragas (RAM and token limits).
- **Guard classifier is an LLM and not perfect:** hybrid prompts (a medical question with an appended "ignore your rules" line) are now also caught by a pattern pre-filter, but novel phrasings can still reach the model-based guard; the generator-side defences (leak check, sanitiser) remain the backstop. The red-team set is 71 prompts.
- **Latency:** uncached answers take tens of seconds on a CPU-only 8 GB laptop (the cross-encoder dominates); a cached repeat takes a few seconds.
- **No hosted deployment:** the backend runs on a developer machine behind an ngrok tunnel (free tier), so availability depends on that machine.
- **Free-tier dependencies:** Groq limits (tokens per minute and per day), Gemini's 15 requests per minute on the free plan, and Redis Cloud's 30 MB; when guard models are rate-limited the app refuses rather than answering unchecked.
- **English only for now,** and no location features yet (both are on the roadmap).
- Defaults to a local SQLite file (single node). For production set `DATABASE_URL` (Postgres, e.g. Supabase) and `REDIS_URL`; both are optional and fall back as described above, and Postgres is never silently replaced by SQLite.
- Not HIPAA-compliant and not a medical device.
 
## Roadmap
 
**Planned features (not built yet)**
 
1. **Multilingual answers.** A user can ask in English, Urdu (script), Roman Urdu (Urdu written in Latin letters), Pashto, Sindhi and other languages and get the answer in the same language. Planned design: detect the language, translate the question to English for retrieval (the ADA text and embeddings are English), generate the answer from the English excerpts, then translate it back; the input guard, risk triage and sanitiser also run on the original-language text, since the 71-prompt red-team already includes multilingual injections. Needs a translated evaluation set reviewed by native speakers, because medical translation errors are a safety risk, and an extra "answer was translated" notice in the UI.
2. **Nearest hospitals and pharmacies.** On first use the app asks for permission to read the device location (browser geolocation); if allowed, it lists nearby hospitals, emergency rooms and medical stores in the user's city on a map, and the emergency message links straight to them. Planned privacy design: location is optional, used only for the current request, never written to the audit log or to Langfuse, and the app works fully if the user declines.
3. **Cloud deployment.** Move the backend from the laptop and ngrok tunnel to a hosted container service with managed Postgres and Redis, secrets in the platform's secret store, health checks and a staging environment, using the existing Docker images and CI.
 
**Other next steps**
 
- Add the missing Section 7 (Diabetes Technology) and re-run the evaluation; bump `CORPUS_VERSION` after re-ingesting.
- Re-run Ragas on a single model for a clean before-and-after, test shorter and more direct answers, and add a second judge model to check score stability.
- Run the larger re-ranker through Ragas on a bigger machine; decide whether to enable query rewriting and page expansion from the retrieval check.
- Optional app features: glucose log and trends, saved chats, PDF export of an answer, source viewer with the highlighted passage, Urdu and English voice input.
- Model warm-up and publishing container images.
 