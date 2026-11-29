# Glyco — Diabetes Guideline RAG Assistant

A full-stack Retrieval-Augmented Generation (RAG) system that answers clinical questions about diabetes management, grounded strictly in the American Diabetes Association's *Standards of Care in Diabetes*. Built as a reusable template for evidence-grounded clinical decision support.

> ⚠️ **Disclaimer:** This tool provides general information from published guidelines. It is not a substitute for professional medical judgment and is not appropriate for urgent or emergency situations.

---

## What it does

A clinician asks a question in plain language ("What is the target A1C for most adults with diabetes?") and receives an answer that is:

- **Grounded** — generated only from retrieved guideline text, not the model's general knowledge
- **Cited** — every answer links back to the source document and page number
- **Checked** — a second LLM pass verifies the answer is actually supported by what was retrieved, and flags anything that isn't
- **Screened** — every question is checked for prompt injection and clinical urgency before it's answered

---

## Key features

| Area | Implementation |
|---|---|
| Document parsing | [Docling](https://github.com/docling-project/docling) — structure-aware PDF parsing (headings, tables, layout) |
| Chunking | Docling's `HybridChunker` — structure- and token-aware, sized to the embedding model's limits |
| Embeddings | `BAAI/bge-small-en-v1.5` (sentence-transformers), run locally |
| Vector store | ChromaDB |
| Retrieval | Hybrid search — dense (embedding similarity) + sparse (BM25 keyword) combined via Reciprocal Rank Fusion |
| Generation | Groq API (`openai/gpt-oss-120b`) |
| Hallucination guard | Second LLM pass (`openai/gpt-oss-20b`) fact-checks the answer against retrieved context |
| Prompt injection guard | Classifier screens every question before it reaches retrieval or generation |
| Clinical risk triage | Classifies each question as routine / urgent / emergency; emergencies short-circuit to a safety message |
| Authentication | JWT (PyJWT + pwdlib/Argon2), with email-verified signup (OTP) |
| Audit logging | PostgreSQL, hash-chained for tamper-evidence — every question, retrieved context, answer, and safety verdict is permanently logged |
| Frontend | React (Vite) — chat UI with markdown rendering, source citations, dark mode |
| Deployment | Docker + Docker Compose |

---

## Architecture

```
Ingestion (offline, run once per document set)
  PDF → Docling (parse & structure) → Hybrid chunking → Embedding → ChromaDB

Query (per question)
  React UI → FastAPI
    → Prompt-injection check
    → Risk triage (emergency questions stop here)
    → Hybrid retrieval (dense + BM25 → RRF)
    → LLM generation (Groq)
    → Groundedness check
    → Audit log (PostgreSQL, hash-chained)
    → Response (answer + sources + safety flags) → React UI
```

---

## Project structure

```
backend/
  app/
    api/            # FastAPI routes
    core/            # auth, users DB, audit DB, email, config
    generation/       # LLM calls, guardrails (injection/risk/groundedness)
    ingestion/       # Docling parsing, chunking, embedding
    retrieval/       # vector store, BM25, hybrid retriever
    models/          # Pydantic schemas
    main.py
  scripts/           # ingest, build vector store, user management, audit verification
  data/             # raw PDFs, processed output, vector store
  Dockerfile

frontend/
  src/
    components/       # chat UI, auth screens
    services/api.js    # backend API client
  Dockerfile

docker-compose.yml
```

---

## Running locally

**Backend:**
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
uvicorn app.main:app --reload
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev
```

**Environment variables** (`backend/.env`):
```
GROQ_API_KEY=
JWT_SECRET_KEY=
SMTP_EMAIL=
SMTP_APP_PASSWORD=
DATABASE_URL=            # PostgreSQL, for audit logs
ALLOWED_ORIGINS=
```

**With Docker Compose** (backend + frontend together):
```bash
docker compose up --build
```

---

## Ingesting new documents

```bash
cd backend
python scripts/ingest.py            # parse + chunk all PDFs in data/raw/
python scripts/build_vector_store.py # embed + store in ChromaDB
```

## Verifying audit log integrity

```bash
python scripts/verify_audit_log.py
```
Recomputes the hash chain end-to-end — any tampered row is flagged.

---

## Roadmap / not yet built

- PHI redaction on incoming questions
- Per-client configuration (system prompt, branding, topic scope) without code changes
- CI/CD pipeline (GitHub Actions → automated deploy)
- Website embed widget and WhatsApp Business integration
- PostgreSQL migration for user accounts (currently SQLite)

---

## Tech stack

**Backend:** Python, FastAPI, Docling, sentence-transformers, ChromaDB, rank-bm25, Groq, PyJWT, pwdlib, psycopg, PostgreSQL, SQLite
**Frontend:** React, Vite, react-markdown
**Infra:** Docker, Docker Compose