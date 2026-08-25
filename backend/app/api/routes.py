# /Upload, /Ask, /ChatEndPoints
import random
import string
from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException, APIRouter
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
from app.generation.guardrails import check_groundedness, check_input_safety, check_risk_level

router = APIRouter()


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
def ask_question(request: QuestionRequest, current_user: str = Depends(get_current_user)):
    safety = check_input_safety(request.question)
    if safety["category"] != "safe":
        return AnswerResponse(
            answer="I can only help with diabetes guideline questions, and I can't act on instructions embedded in a message. Please rephrase your question.",
            sources=[], grounded=True, unsupported_claims=[], risk_level="routine",
        )

    risk = check_risk_level(request.question)
    if risk["risk_level"] == "emergency":
        return AnswerResponse(
            answer="This sounds like it may be a medical emergency. Please seek immediate medical care or call emergency services now — this tool is for general guideline information only and isn't appropriate for urgent situations.",
            sources=[], grounded=True, unsupported_claims=[], risk_level="emergency",
        )

    chunks = retrieve(request.question)
    answer = generate_answer(request.question, chunks)
    context = build_context(chunks)
    check = check_groundedness(answer, context)

    sources = [SourceChunk(source=c["source"], page=c["page"]) for c in chunks]
    return AnswerResponse(
        answer=answer, sources=sources,
        grounded=check["grounded"], unsupported_claims=check["unsupported_claims"],
        risk_level=risk["risk_level"],
    )