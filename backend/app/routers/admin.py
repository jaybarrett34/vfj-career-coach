"""Dev-only account management (create Pro dev accounts for teammates, reset passwords, list, delete).

Locked down:
- Disabled entirely (404, as if it doesn't exist) unless ADMIN_SECRET is set (>= 32 chars). Set it only in the
  Vercel dashboard (Settings → Environment Variables, marked Sensitive) and remove it when you're done.
- Every call needs `Authorization: Bearer <ADMIN_SECRET>`, compared in constant time.
- Rate-limited per IP; every action is logged (never the password); not listed in the API docs.
Use backend/scripts/admin.py to call it.
"""

from __future__ import annotations

import hmac
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.security import ratelimit
from app.security.identity import revoke_all
from app.security.passwords import hash_password

log = logging.getLogger("vfj.admin")
router = APIRouter(prefix="/api/admin", tags=["admin"], include_in_schema=False)


def require_admin(request: Request, authorization: str = Header("")) -> None:
    secret = get_settings().admin_secret
    if len(secret) < 32:
        raise HTTPException(404)  # feature off: indistinguishable from a missing route
    ratelimit.hit(request, "admin", "pro", None)
    if not hmac.compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
        log.warning("admin auth failed from %s", ratelimit.client_ip(request))
        raise HTTPException(404)


class AccountIn(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=200)
    tier: str = Field("pro", pattern="^(free|pro)$")


def _out(u: User) -> dict:
    return {"username": u.username, "tier": u.tier, "source": u.tier_source, "created": u.created_at}


@router.get("/users", dependencies=[Depends(require_admin)])
def list_users(db: Session = Depends(get_db)):
    return [_out(u) for u in db.scalars(select(User).where(User.kind == "user").order_by(User.created_at.desc()).limit(200))]


@router.post("/users", dependencies=[Depends(require_admin)])
def upsert_user(body: AccountIn, request: Request, db: Session = Depends(get_db)):
    """Create a dev account, or reset an existing one's password/tier (also signs it out everywhere)."""
    username = body.username.strip().lower()
    u = db.scalar(select(User).where(User.username == username))
    created = u is None
    if created:
        u = User(kind="user", username=username, name=username)
        db.add(u)
    u.password_hash = hash_password(body.password)
    u.tier, u.tier_source = ("pro", "admin") if body.tier == "pro" else ("free", "none")
    db.flush()
    if not created:
        revoke_all(db, u.id)
    log.info("admin %s user=%s tier=%s from %s", "created" if created else "updated", username, body.tier,
             ratelimit.client_ip(request))
    return {"created": created, **_out(u)}


@router.delete("/users/{username}", dependencies=[Depends(require_admin)])
def delete_user(username: str, request: Request, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.username == username.lower(), User.kind == "user"))
    if not u:
        raise HTTPException(404, "No such user.")
    db.delete(u)
    log.info("admin deleted user=%s from %s", username, ratelimit.client_ip(request))
    return {"deleted": username}
