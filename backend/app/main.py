import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import router
from app.api.admin import router as admin_router
from app.core.users_db import init_db

init_db()

from app.core import db as _db
from app.core.ratelimit import limiter as _limiter
print(f"[startup] database: {'POSTGRES' if _db.is_pg() else 'SQLITE (local file)'}; rate limiter: {'REDIS' if type(_limiter).__name__ == 'FallbackLimiter' else 'in-memory'}")

# API docs are an attack-surface map: off unless you opt in (ENABLE_DOCS=true in .env for local work)
ENABLE_DOCS = os.getenv("ENABLE_DOCS", "false").lower() in ("1", "true", "yes")
app = FastAPI(
    title="Diabetes Guideline RAG API",
    docs_url="/docs" if ENABLE_DOCS else None,
    redoc_url="/redoc" if ENABLE_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_DOCS else None,
)

# comma-separated list; whitespace and trailing slashes are tolerated
allowed_origins = [
    o.strip().rstrip("/")
    for o in os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000").split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cache-Control", "no-store")
    return response


app.include_router(router)
app.include_router(admin_router)

@app.get("/")
def root():
    return {"status": "ok"}
