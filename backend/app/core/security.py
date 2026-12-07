import hashlib
import hmac
import logging
import os
import jwt
from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from dotenv import load_dotenv

from app.core.users_db import get_user

load_dotenv()

SECRET_KEY = os.environ["JWT_SECRET_KEY"]
if len(SECRET_KEY) < 32:
    logging.getLogger(__name__).warning(
        "JWT_SECRET_KEY is shorter than 32 characters. Use a long random value: "
        "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
    )
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

password_hash = PasswordHash.recommended()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

# Verified against when a username does not exist, so "unknown user" and "wrong password"
# take the same time (prevents username enumeration by timing).
DUMMY_HASH = password_hash.hash("dummy-password-used-only-for-timing")


def hash_password(password: str) -> str:
    return password_hash.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return password_hash.verify(plain_password, hashed_password)

def hash_otp(code: str) -> str:
    """Verification codes are stored as an HMAC (keyed with the JWT secret), never in plaintext."""
    return hmac.new(SECRET_KEY.encode(), code.encode(), hashlib.sha256).hexdigest()

def create_access_token(username: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode({"sub": username, "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(token: str = Depends(oauth2_scheme)) -> str:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired, please log in again")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")
    username = payload.get("sub")
    if username is None:
        raise HTTPException(status_code=401, detail="Invalid token")
    # a valid token is not enough: the account must still exist and be active
    user = get_user(username)
    if not user or not user["is_active"]:
        raise HTTPException(status_code=401, detail="This account is not active")
    return user["username"]


def require_admin(username: str = Depends(get_current_user)) -> str:
    """Admin-only routes. The role is read from the database on every request, so a demotion or
    deactivation takes effect immediately, even for tokens that were issued earlier."""
    user = get_user(username)
    if not user or user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user["username"]
