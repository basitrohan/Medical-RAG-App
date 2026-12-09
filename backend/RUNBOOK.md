# Glyco runbook

Backend: FastAPI on your PC, exposed by ngrok. Frontend: Vercel. Data: Supabase Postgres + Redis Cloud.

## Start / stop
```
cd backend
.venv\Scripts\activate
uvicorn app.main:app --host 0.0.0.0 --port 8000
ngrok http --domain=sneak-denatured-clatter.ngrok-free.dev 8000
```
Health check: `GET /` returns `{"status":"ok"}`. If the app shows a CORS error, check the ngrok window first: ngrok offline looks like CORS.

## Make / remove an admin
```
python -m scripts.make_admin <username>            # make admin
python -m scripts.make_admin <username> --revoke
```
Sign up first, then run it. Log out and in again. Admin panel is in the profile menu. Roles are read from the DB on every request, so changes apply at once.

## Common problems
| Symptom | Cause | Fix |
|---|---|---|
| "Failed to fetch" / CORS error | ngrok or uvicorn not running; wrong origin | start both; `ALLOWED_ORIGINS` must be the stable Vercel domain (no per-deploy URLs, no trailing path) |
| CORS error but ngrok shows only OPTIONS | frontend not sending `ngrok-skip-browser-warning` | redeploy latest frontend (`lib/admin.ts`) |
| 429 on login | rate limit (5 bad passwords / 5 min per user, 30 logins / 5 min per IP) | wait 5 min, or clear Redis keys `rl:login:*` |
| No admin option | role not admin, or old frontend | check `users.role` in Supabase, redeploy Vercel |
| No login code email | Gmail app password invalid | rotate it, update `SMTP_APP_PASSWORD`, restart |
| Answers say "temporarily unavailable" | guard/risk model call failed (fails closed on purpose) | check Groq quota/key; fallback provider kicks in if `FALLBACK_API_KEY` set |
| Slow answers (60-85 s) | BAAI reranker on CPU | use MiniLM reranker or accept |
| `rl:` keys not appearing | Redis unreachable, app silently uses in-memory limiter | check `REDIS_URL`, uvicorn log line "using in-memory limiter" |

## Redis
- Down or unreachable: the app keeps working (in-memory rate limits, no retrieval cache). Not a reason to panic; limits then reset on restart and are per process.
- Inspect: `redis-cli -u $REDIS_URL --scan --pattern "rl:*"`; cache keys are `glyco:rc:v1:*`.
- Clear retrieval cache (after re-ingesting documents): delete `glyco:rc:v1:*` or bump `CORPUS_VERSION`.
- Unblock a user: `DEL rl:login:user:<username>` and `rl:login:ip:<ip>`.

## Audit log
- Admin panel > Verify, or `GET /admin/audit/verify`. `ok:false` + `first_bad_id` means the log was edited: preserve the DB, don't "fix" rows.
- The log is append-only (DB triggers + hash chain). Deleted users' entries stay.

## Secrets / rotation
Rotate in this order, restart uvicorn after each: `JWT_SECRET_KEY` (logs everyone out, invalidates retrieval cache), Groq key, Gemini fallback key, Gmail app password, Redis password, Supabase DB password, Langfuse keys. Never commit `.env`, `data/*.db`, backups.

## Backups / restore
Supabase: dashboard > Database > Backups (or `pg_dump "$DATABASE_URL" > glyco.sql`, keep it out of git). Restore with `psql`. Chroma index is rebuildable by re-running ingestion.

## Tests
```
pytest                                   # 90+ tests, no network, SQLite + fakes
TEST_REDIS_URL=redis://127.0.0.1:6379/15 pytest tests/test_redis_integration.py     # real Redis (throw-away DB only)
TEST_DATABASE_URL=postgresql://... pytest                                           # whole suite on real Postgres (drops tables!)
```
Never point TEST_* at production Redis/Supabase. Quick Redis: `docker run -d --rm -p 6379:6379 redis:7-alpine`.

## Disclaimers
General guideline information only; not medical advice; no HIPAA compliance claimed.