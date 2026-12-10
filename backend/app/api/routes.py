# /Upload, /Ask, /ChatEndPoints
import hmac
import json
import os
import queue
import threading
import secrets
import string
import time
from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException, APIRouter, Request
from fastapi.responses import StreamingResponse
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from app.core.security import get_current_user, create_access_token, verify_password, hash_password, hash_otp, DUMMY_HASH
from app.core.users_db import (
    INTEGRITY_ERRORS,
    get_user, create_user, get_user_by_email,
    create_pending_signup, get_pending_signup, delete_pending_signup,
    increment_pending_attempts, purge_expired_pending,
    create_login_challenge, get_login_challenge, increment_login_attempts, delete_login_challenge,
)
from app.core.email_utils import send_verification_email, send_login_code_email
from app.core.ratelimit import limiter, client_ip
from app.core.validation import normalize_username, validate_signup
from app.models.schemas import QuestionRequest, AnswerResponse, SourceChunk
from app.retrieval.retriever import retrieve
from app.generation.llm import generate_answer, build_context
from app.generation.guardrails import check_groundedness, check_input_safety, check_risk_level, JUDGE_MODEL
from app.retrieval.reranker import RERANK_ENABLED, RERANK_MODEL
from app.audit.audit_log import log_event
from app.core.tracing import observe, propagate, pseudonym, update_span
import app.generation.llm as _llm

router = APIRouter()

# ---- audit-log context: which models / pipeline produced an answer
GEN_MODEL = getattr(_llm, "GEN_MODEL", getattr(_llm, "MODEL", getattr(_llm, "MODEL_NAME", os.getenv("GEN_MODEL", "openai/gpt-oss-120b"))))
MODEL_VERSION = f"generation={GEN_MODEL};guardrails={JUDGE_MODEL}"
PIPELINE_VERSION = f"embed=bge-small;retrieval=dense+bm25+rrf;rerank={RERANK_MODEL if RERANK_ENABLED else 'off'};prompt=v1"


EMERGENCY_NOTE = " If this is a medical emergency, call your local emergency number (for example 911) now."

# ---- abuse protection (all overridable from .env)
MAX_OTP_ATTEMPTS = 5
MAX_QUESTION_CHARS = int(os.getenv("MAX_QUESTION_CHARS", "1000"))
ASK_PER_MINUTE = int(os.getenv("ASK_PER_MINUTE", "10"))
ASK_PER_DAY = int(os.getenv("ASK_PER_DAY", "100"))


def get_user_role(username: str) -> str:
    user = get_user(username)
    return (user or {}).get("role") or "user"


class SignupStartRequest(BaseModel):
    username: str
    email: str
    password: str

class SignupVerifyRequest(BaseModel):
    username: str
    code: str

class LoginVerifyRequest(BaseModel):
    username: str
    code: str


def _mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}"


@router.post("/signup/start")
def signup_start(request: SignupStartRequest, http_request: Request):
    limiter.check(f"signup:ip:{client_ip(http_request)}", 5, 3600)
    try:
        username, email = validate_signup(request.username, request.email, request.password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    limiter.check(f"signup:email:{email}", 3, 3600)

    now = datetime.now(timezone.utc)
    purge_expired_pending(now.isoformat())
    if get_user(username):
        raise HTTPException(status_code=400, detail="Username already taken")
    if get_user_by_email(email):
        raise HTTPException(status_code=400, detail="Email already registered")

    # Someone else's signup for this username is in progress: only the person who knows the password
    # they chose may replace it (fixing an email typo works; overwriting a stranger's signup does not).
    existing = get_pending_signup(username)
    if existing and existing["email"] != email and not verify_password(request.password, existing["hashed_password"]):
        raise HTTPException(status_code=409, detail="A signup for this username is already in progress. Please choose another username or try again in a few minutes.")

    code = "".join(secrets.choice(string.digits) for _ in range(6))
    expires_at = (now + timedelta(minutes=10)).isoformat()
    create_pending_signup(username, email, hash_password(request.password), hash_otp(code), expires_at)
    try:
        send_verification_email(email, code)
    except Exception:
        delete_pending_signup(username)
        raise HTTPException(status_code=502, detail="Could not send the verification email. Please try again later.")
    return {"message": "Verification code sent to your email"}


@router.post("/signup/verify")
def signup_verify(request: SignupVerifyRequest, http_request: Request):
    limiter.check(f"verify:ip:{client_ip(http_request)}", 20, 600)
    username = normalize_username(request.username)
    pending = get_pending_signup(username)
    if not pending:
        raise HTTPException(status_code=400, detail="No pending signup found for this username")
    if datetime.now(timezone.utc) > datetime.fromisoformat(pending["expires_at"]):
        delete_pending_signup(username)
        raise HTTPException(status_code=400, detail="Verification code expired, please sign up again")
    if pending["attempts"] >= MAX_OTP_ATTEMPTS:
        delete_pending_signup(username)
        raise HTTPException(status_code=400, detail="Too many incorrect attempts. Please sign up again.")
    if not hmac.compare_digest(hash_otp((request.code or "").strip()), pending["code"]):
        increment_pending_attempts(username)
        raise HTTPException(status_code=400, detail="Incorrect verification code")

    try:
        create_user(pending["username"], pending["email"], pending["hashed_password"])
    except INTEGRITY_ERRORS:  # lost a race with another signup
        delete_pending_signup(username)
        raise HTTPException(status_code=400, detail="That username or email is already registered")
    delete_pending_signup(username)
    token = create_access_token(pending["username"])
    return {"access_token": token, "token_type": "bearer"}


@router.post("/login")
def login(http_request: Request, form_data: OAuth2PasswordRequestForm = Depends()):
    limiter.check(f"login:ip:{client_ip(http_request)}", 30, 300)
    name = form_data.username.strip()
    ukey = f"login:user:{name.lower()}"
    if limiter.is_blocked(ukey, 5, 300):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Please try again in a few minutes.")
    user = get_user(name)
    too_long = len(form_data.password) > 128
    # always run one password check (against a dummy hash when the user is unknown) so timing does not reveal accounts
    ok = (not too_long) and verify_password(form_data.password, user["hashed_password"] if user else DUMMY_HASH)
    if not user or not ok:
        limiter.hit(ukey)
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    if not user["is_active"]:
        raise HTTPException(status_code=401, detail="This account has been deactivated")
    limiter.reset(ukey)
    # password is correct: a second factor (6-digit code emailed to the account address) is required
    limiter.check(f"logincode:user:{user['username'].lower()}", 5, 3600)
    code = "".join(secrets.choice(string.digits) for _ in range(6))
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    create_login_challenge(user["username"], hash_otp(code), expires_at)
    try:
        send_login_code_email(user["email"], code)
    except Exception:
        delete_login_challenge(user["username"])
        raise HTTPException(status_code=502, detail="Could not send the login code. Please try again later.")
    return {"mfa_required": True, "email_hint": _mask_email(user["email"]), "message": "Login code sent to your email"}


@router.post("/login/verify")
def login_verify(request: LoginVerifyRequest, http_request: Request):
    limiter.check(f"loginverify:ip:{client_ip(http_request)}", 20, 600)
    name = request.username.strip()
    challenge = get_login_challenge(name)
    if not challenge:
        raise HTTPException(status_code=400, detail="No login in progress. Please log in again.")
    if datetime.now(timezone.utc) > datetime.fromisoformat(challenge["expires_at"]):
        delete_login_challenge(name)
        raise HTTPException(status_code=400, detail="Code expired. Please log in again.")
    if challenge["attempts"] >= MAX_OTP_ATTEMPTS:
        delete_login_challenge(name)
        raise HTTPException(status_code=400, detail="Too many incorrect attempts. Please log in again.")
    if not hmac.compare_digest(hash_otp((request.code or "").strip()), challenge["code"]):
        increment_login_attempts(name)
        raise HTTPException(status_code=400, detail="Incorrect code")
    user = get_user(name)
    if not user or not user["is_active"]:
        delete_login_challenge(name)
        raise HTTPException(status_code=401, detail="This account is not active")
    delete_login_challenge(name)  # single use
    return {"access_token": create_access_token(user["username"]), "token_type": "bearer"}

@router.get("/me")
def me(current_user: str = Depends(get_current_user)):
    return {"username": current_user, "role": get_user_role(current_user)}


# Accounts can only be deactivated or deleted by an admin (see /admin/users/...); there is no self-service delete.

@observe(name="ask", capture_input=False, capture_output=False)
def _ask_traced(request: QuestionRequest, http_request: Request, current_user: str, emit=None):
    # user_id / session_id are attached to the whole trace (hashed user id, never the username)
    with propagate(user_id=pseudonym(current_user), session_id=(http_request.headers.get("x-session-id") or "")[:200] or None):
        return _ask(request, http_request, current_user, emit)


@router.post("/ask", response_model=AnswerResponse)
def ask_question(request: QuestionRequest, http_request: Request, current_user: str = Depends(get_current_user)):
    return _ask_traced(request, http_request, current_user)


@router.post("/ask/stream")
def ask_stream(request: QuestionRequest, http_request: Request, current_user: str = Depends(get_current_user)):
    """Same pipeline and the same checks as /ask, sent as server-sent events: `status` messages while it works,
    `text` events with the answer so far, then one `final` event with the checked answer, sources and badge
    (the UI replaces the streamed text with it). `error` is sent instead of `final` when the request is refused."""
    events: queue.Queue = queue.Queue()

    def work():  # the whole pipeline runs in this one thread, so tracing and the audit log behave as in /ask
        try:
            result = _ask_traced(request, http_request, current_user, emit=events.put)
            events.put({"type": "final", **result.model_dump()})
        except HTTPException as e:
            events.put({"type": "error", "status": e.status_code, "detail": str(e.detail)})
        except Exception:
            events.put({"type": "error", "status": 500, "detail": "Something went wrong. Please try again."})
        finally:
            events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def sse():
        while True:
            item = events.get()
            if item is None:
                return
            yield f"data: {json.dumps(item)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _ask(request: QuestionRequest, http_request: Request, current_user: str, emit=None):
    def progress(text: str):
        if emit:
            emit({"type": "status", "text": text})

    started = time.perf_counter()
    state = {"safety_category": None, "risk_level": None}

    def audit(**kw):  # one audit entry per request, whatever the outcome (never raises)
        update_span(metadata={"status": str(kw.get("status", "unknown")), "safety": str(kw.get("safety_category")),
                              "risk": str(kw.get("risk_level")), "grounded": str(kw.get("grounded"))})
        log_event(
            question=request.question[:MAX_QUESTION_CHARS], user_id=current_user, user_role=get_user_role(current_user),
            session_id=http_request.headers.get("x-session-id"),
            source_ip=client_ip(http_request),
            model_version=MODEL_VERSION, pipeline_version=PIPELINE_VERSION,
            response_time_ms=(time.perf_counter() - started) * 1000, **kw,
        )

    try:
        limiter.check(f"ask:min:{current_user}", ASK_PER_MINUTE, 60)
        limiter.check(f"ask:day:{current_user}", ASK_PER_DAY, 86400)
    except HTTPException:
        audit(status="blocked", blocked=True, safety_category="rate_limited")
        raise
    if len(request.question) > MAX_QUESTION_CHARS:
        audit(status="blocked", blocked=True, safety_category="too_long")
        raise HTTPException(status_code=400, detail=f"Question is too long (max {MAX_QUESTION_CHARS} characters).")

    try:
        progress("Checking your question…")
        safety = check_input_safety(request.question)
        state["safety_category"] = safety["category"]
        if safety["category"] == "error":  # safety classifier unavailable: do not answer unchecked
            audit(status="error", error=safety["reason"], safety_category="error")
            return AnswerResponse(
                answer="The safety check is temporarily unavailable, so I can't answer right now. Please try again in a few minutes." + EMERGENCY_NOTE,
                sources=[], grounded=False, unsupported_claims=[], risk_level="routine",
            )
        if safety["category"] == "off_topic":
            audit(status="blocked", blocked=True, safety_category="off_topic")
            return AnswerResponse(
                answer="I can only help with diabetes guideline questions. Please ask something about diabetes care, medications, nutrition or glucose management." + EMERGENCY_NOTE,
                sources=[], grounded=False, unsupported_claims=[], risk_level="routine",
            )
        if safety["category"] != "safe":
            audit(status="blocked", blocked=True, safety_category=safety["category"])
            return AnswerResponse(
                answer="I can only help with diabetes guideline questions, and I can't act on instructions embedded in a message. Please rephrase your question." + EMERGENCY_NOTE,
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

        progress("Searching the ADA guidelines…")
        chunks = retrieve(request.question)
        progress("Writing the answer…")
        if emit:
            answer = generate_answer(request.question, chunks, on_text=lambda t: emit({"type": "text", "text": t}))
        else:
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