"""Admin-only endpoints. Every action needs role=admin (checked in the DB per request) and is audit-logged."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.audit.audit_log import ensure_schema, log_event, verify_chain
from app.core.ratelimit import client_ip, limiter
from app.core.security import require_admin
from app.core.users_db import ROLES, get_user, list_users, set_user_active, set_user_role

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
    return {"users": list_users()}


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
