"""Admin-only endpoints. Every action needs role=admin (checked in the DB per request) and is audit-logged."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.audit.audit_log import ensure_schema, log_event, query_events, verify_chain
from app.core.ratelimit import client_ip, limiter
from app.core.security import require_admin
from app.core.users_db import (
    ROLES, delete_login_challenge, delete_pending_signup, delete_user_permanently,
    get_user, list_users, set_user_active, set_user_role,
)

router = APIRouter(prefix="/admin")


class RoleRequest(BaseModel):
    role: str


class ActiveRequest(BaseModel):
    active: bool


def _audit(admin: str, request: Request, action: str):
    log_event(question=action, status="admin", user_id=admin, user_role="admin",
              session_id=request.headers.get("x-session-id"), source_ip=client_ip(request))


def _target(admin: str, username: str) -> dict:
    user = get_user(username)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user["username"].lower() == admin.lower():
        raise HTTPException(status_code=400, detail="You cannot change your own role or status")
    return user


@router.get("/users")
def users(request: Request, admin: str = Depends(require_admin)):
    limiter.check(f"admin:{admin}", 60, 60)
    out = []
    for u in list_users():
        last = query_events(user_id=u["username"], limit=1)
        out.append({**u, "last_active": last[0]["timestamp_utc"] if last else None})
    return {"users": out}


@router.post("/users/{username}/role")
def change_role(username: str, body: RoleRequest, request: Request, admin: str = Depends(require_admin)):
    limiter.check(f"admin:{admin}", 60, 60)
    if body.role not in ROLES:
        raise HTTPException(status_code=400, detail=f"role must be one of {list(ROLES)}")
    target = _target(admin, username)
    set_user_role(target["username"], body.role)
    _audit(admin, request, f"set_role {target['username']} {target['role']}->{body.role}")
    return {"username": target["username"], "role": body.role}


@router.post("/users/{username}/active")
def change_active(username: str, body: ActiveRequest, request: Request, admin: str = Depends(require_admin)):
    limiter.check(f"admin:{admin}", 60, 60)
    target = _target(admin, username)
    set_user_active(target["username"], body.active)
    _audit(admin, request, f"set_active {target['username']} {bool(target['is_active'])}->{body.active}")
    return {"username": target["username"], "is_active": body.active}


@router.get("/audit/verify")
def audit_verify(request: Request, admin: str = Depends(require_admin)):
    limiter.check(f"admin:{admin}", 60, 60)
    ensure_schema()  # an empty log is valid
    ok, n, bad = verify_chain()
    return {"ok": ok, "entries_checked": n, "first_bad_id": bad}


@router.delete("/users/{username}")
def delete_user(username: str, request: Request, admin: str = Depends(require_admin)):
    """Permanent removal of the account. Their audit-log entries are kept (the log is append-only)."""
    limiter.check(f"admin:{admin}", 60, 60)
    target = _target(admin, username)
    if target["role"] == "admin":
        raise HTTPException(status_code=400, detail="Change this admin to a normal user before deleting the account")
    delete_user_permanently(target["username"])
    delete_login_challenge(target["username"])
    delete_pending_signup(target["username"])
    _audit(admin, request, f"delete_user {target['username']}")
    return {"deleted": target["username"]}


@router.get("/users/{username}/logs")
def user_logs(username: str, request: Request, limit: int = 50, offset: int = 0, admin: str = Depends(require_admin)):
    """Audit entries for one account (works for deleted accounts too). Viewing them is itself audit-logged."""
    limiter.check(f"admin:{admin}", 60, 60)
    _audit(admin, request, f"view_logs {username[:64]}")
    return {"username": username, "events": query_events(user_id=username, limit=limit, offset=offset)}


@router.get("/logs")
def all_logs(request: Request, status: str | None = None, limit: int = 50, offset: int = 0, admin: str = Depends(require_admin)):
    limiter.check(f"admin:{admin}", 60, 60)
    _audit(admin, request, f"view_logs all{' status=' + status[:20] if status else ''}")
    return {"events": query_events(status=status, limit=limit, offset=offset)}
