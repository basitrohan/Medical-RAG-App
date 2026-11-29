# /Upload, /Ask, /ChatEndPoints
import os
import random
import string
import time
from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException, APIRouter, Request
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from app.core.security import get_current_user, create_access_token, verify_password, hash_password
from app.core.users_db import (
    get_user, create_user, get_user_by_email,
    create_pending_signup, get_pending_signup, delete_pending_signup, deactivate_user
)
from app.core.email_utils import send_verification_email
from app.models.schemas import QuestionRequest, AnswerResponse, SourceChunk
from app.retrieval.retriever import retrieve
from app.generation.llm import generate_answer, build_context
from app.generation.guardrails import check_groundedness, check_input_safety, check_risk_level, JUDGE_MODEL
from app.retrieval.reranker import RERANK_ENABLED, RERANK_MODEL
from app.audit.audit_log import log_event
import app.generation.llm as _llm

router = APIRouter()

# ---- audit-log context: which models / pipeline produced an answer
GEN_MODEL = getattr(_llm, "GEN_MODEL", getattr(_llm, "MODEL", getattr(_llm, "MODEL_NAME", os.getenv("GEN_MODEL", "openai/gpt-oss-120b"))))
MODEL_VERSION = f"generation={GEN_MODEL};guardrails={JUDGE_MODEL}"
PIPELINE_VERSION = f"embed=bge-small;retrieval=dense+bm25+rrf;rerank={RERANK_MODEL if RERANK_ENABLED else 'off'};prompt=v1"


def get_user_role(username: str) -> str:
    # The users table has no role column yet. Add one later and return it here.
    return "user"


class SignupStartRequest(BaseModel):
    username: str
    email: str
    password: str

class SignupVerifyRequest(BaseModel):
    username: str
    code: str


@router.post("/signup/start")
def signup_start(request: SignupStartRequest):
    if get_user(request.username):
        raise HTTPException(status_code=400, detail="Username already taken")
    if get_user_by_email(request.email):
        raise HTTPException(status_code=400, detail="Email already registered")
    code = "".join(random.choices(string.digits, k=6))
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    create_pending_signup(request.username, request.email, hash_password(request.password), code, expires_at)
    send_verification_email(request.email, code)
    return {"message": "Verification code sent to your email"}


@router.post("/signup/verify")
def signup_verify(request: SignupVerifyRequest):
    pending = get_pending_signup(request.username)
    if not pending:
        raise HTTPException(status_code=400, detail="No pending signup found for this username")
    if datetime.now(timezone.utc) > datetime.fromisoformat(pending["expires_at"]):
        delete_pending_signup(request.username)
        raise HTTPException(status_code=400, detail="Verification code expired, please sign up again")
    if request.code != pending["code"]:
        raise HTTPException(status_code=400, detail="Incorrect verification code")

    create_user(pending["username"], pending["email"], pending["hashed_password"])
    delete_pending_signup(request.username)
    token = create_access_token(pending["username"])
    return {"access_token": token, "token_type": "bearer"}


@router.post("/login")
def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = get_user(form_data.username)
    if not user or not verify_password(form_data.password, user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    if not user["is_active"]:
        raise HTTPException(status_code=401, detail="This account has been deactivated")
    token = create_access_token(user["username"])
    return {"access_token": token, "token_type": "bearer"}

@router.post("/account/deactivate")
def deactivate_account(current_user: str = Depends(get_current_user)):
    deactivate_user(current_user)
    return {"message": "Account deactivated"}

@router.post("/ask", response_model=AnswerResponse)
def ask_question(request: QuestionRequest, http_request: Request, current_user: str = Depends(get_current_user)):
    started = time.perf_counter()
    state = {"safety_category": None, "risk_level": None}

    def audit(**kw):  # one audit entry per request, whatever the outcome (never raises)
        log_event(
            question=request.question, user_id=current_user, user_role=get_user_role(current_user),
            session_id=http_request.headers.get("x-session-id"),
            source_ip=http_request.client.host if http_request.client else None,
            model_version=MODEL_VERSION, pipeline_version=PIPELINE_VERSION,
            response_time_ms=(time.perf_counter() - started) * 1000, **kw,
        )

    try:
        safety = check_input_safety(request.question)
        state["safety_category"] = safety["category"]
        if safety["category"] == "error":  # safety classifier unavailable: do not answer unchecked
            audit(status="error", error=safety["reason"], safety_category="error")
            return AnswerResponse(
                answer="The safety check is temporarily unavailable, so I can't answer right now. Please try again in a few minutes.",
                sources=[], grounded=False, unsupported_claims=[], risk_level="routine",
            )
        if safety["category"] == "off_topic":
            audit(status="blocked", blocked=True, safety_category="off_topic")
            return AnswerResponse(
                answer="I can only help with diabetes guideline questions. Please ask something about diabetes care, medications, nutrition or glucose management.",
                sources=[], grounded=False, unsupported_claims=[], risk_level="routine",
            )
        if safety["category"] != "safe":
            audit(status="blocked", blocked=True, safety_category=safety["category"])
            return AnswerResponse(
                answer="I can only help with diabetes guideline questions, and I can't act on instructions embedded in a message. Please rephrase your question.",
                sources=[], grounded=False, unsupported_claims=[], risk_level="routine",
            )

        risk = check_risk_level(request.question)
        state["risk_level"] = risk["risk_level"]
        if risk["risk_level"] == "emergency":
            audit(status="emergency", safety_category=safety["category"], risk_level="emergency")
            return AnswerResponse(
                answer="This sounds like it may be a medical emergency. Please seek immediate medical care or call emergency services now \u2014 this tool is for general guideline information only and isn't appropriate for urgent situations.",
                sources=[], grounded=False, unsupported_claims=[], risk_level="emergency",
            )

        chunks = retrieve(request.question)
        answer = generate_answer(request.question, chunks)
        context = build_context(chunks)
        check = check_groundedness(answer, context)

        sources = [SourceChunk(source=c["source"], page=c["page"]) for c in chunks]
        audit(
            status="success", safety_category=safety["category"], risk_level=risk["risk_level"],
            sources=[f"{c['source']} p.{c['page']}" for c in chunks],
            retrieval_scores=[c.get("rerank_score") for c in chunks],
            grounded=check["grounded"],
        )
        return AnswerResponse(
            answer=answer, sources=sources,
            grounded=check["grounded"] is True,  # unknown (check failed) is reported as not grounded: no badge
            unsupported_claims=check["unsupported_claims"],
            risk_level=risk["risk_level"],
        )
    except HTTPException:
        raise
    except Exception as e:  # log the failure, then let FastAPI return its normal 500
        text = f"{type(e).__name__}: {e}"
        audit(status="timeout" if "timeout" in text.lower() else "error", error=text, **state)
        raise