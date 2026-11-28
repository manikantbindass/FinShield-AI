import hashlib
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.config import settings
from apps.api.db import audit, aware, session, utcnow

router = APIRouter(prefix="/auth", tags=["identity"])
COOKIE = "finshield_session"
CSRF_COOKIE = "finshield_csrf"
SESSION_SECONDS = 8 * 3600
hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
dummy_password = hasher.hash(token_urlsafe(36))
VIEW = {"dashboard:read"}
FRAUD = {"fraud:read", "fraud:score", "graph:read", "investigation:read", "investigation:write"}
CYBER = {"cyber:read", "cyber:score", "investigation:read", "investigation:write"}
REGULATORY = {"regulatory:read", "regulatory:write", "compliance:read", "compliance:write"}
OVERSIGHT = {"audit:read", "model:read", "alerts:read", "reports:read"}
MANAGE = {"investigation:review", "alerts:write", "model:write", "users:manage"}
ROLE_GRANTS = {
    "SUPER_ADMIN": VIEW | FRAUD | CYBER | REGULATORY | OVERSIGHT | MANAGE,
    "BANK_ADMIN": VIEW | FRAUD | CYBER | REGULATORY | OVERSIGHT | MANAGE,
    "FRAUD_ANALYST": VIEW | FRAUD | {"alerts:read", "reports:read", "model:read"},
    "SECURITY_ANALYST": VIEW | CYBER | {"alerts:read", "reports:read"},
    "COMPLIANCE_OFFICER": VIEW | REGULATORY | {"reports:read", "model:read"},
    "AUDITOR": VIEW | OVERSIGHT | {"compliance:read", "investigation:read"},
    "REGULATORY_ANALYST": VIEW | REGULATORY | {"reports:read"},
    "GOVERNMENT_ANALYST": VIEW | {"regulatory:read", "compliance:read", "reports:read"},
    "VIEWER": VIEW,
}


@dataclass(frozen=True)
class Principal:
    id: UUID
    org_id: UUID
    email: str
    role: str
    permissions: frozenset[str]
    session_id: UUID
    csrf_hash: str


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+$")
    password: str = Field(min_length=1, max_length=256)


def digest(token: str):
    return hashlib.sha256(token.encode()).hexdigest()


def verified(password: str, encoded: str):
    try:
        return hasher.verify(encoded, password)
    except VerificationError:
        return False


def cookie_name(name: str):
    return f"__Host-{name}" if settings().secure_cookies else name


@lru_cache
def redis_client(url):
    return Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)


_local: dict[str, deque[float]] = defaultdict(deque)
_local_lock = Lock()
_redis_increment = """
local value = redis.call('INCR', KEYS[1])
if value == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return value
"""


def limit(key: str, maximum: int, window: int):
    key = f"finshield:limit:{digest(key)}"
    url = settings().redis_url
    if url:
        try:
            count = redis_client(url).eval(_redis_increment, 1, key, window)
        except RedisError as exc:
            raise HTTPException(503, "Rate limiter unavailable") from exc
    else:
        now = monotonic()
        with _local_lock:
            if len(_local) >= 10_000:
                expired = [name for name, values in _local.items() if values[-1] <= now - 900]
                for name in expired:
                    del _local[name]
                if len(_local) >= 10_000 and key not in _local:
                    raise HTTPException(429, "Too many requests")
            values = _local[key]
            while values and values[0] <= now - window:
                values.popleft()
            count = len(values) + 1
            if count <= maximum:
                values.append(now)
    if count > maximum:
        raise HTTPException(429, "Too many requests", headers={"Retry-After": str(window)})


def origin_guard(request: Request):
    if request.headers.get("origin") != settings().public_origin:
        raise HTTPException(403, "Origin verification failed")


def principal(request: Request, db: Session = Depends(session)) -> Principal:
    token = request.cookies.get(cookie_name(COOKIE), "")
    if not token or len(token) > 128:
        raise HTTPException(401, "Authentication required")
    row = db.execute(
        select(
            s.users.c.id,
            s.users.c.org_id,
            s.users.c.email,
            s.users.c.role_id,
            s.roles.c.name,
            s.sessions.c.id.label("session_id"),
            s.sessions.c.csrf_hash,
            s.sessions.c.expires_at,
        )
        .join_from(s.sessions, s.users, s.sessions.c.user_id == s.users.c.id)
        .join(s.roles, s.users.c.role_id == s.roles.c.id)
        .where(
            s.sessions.c.token_hash == digest(token),
            s.users.c.active,
            s.users.c.mfa_required.is_(False),
        )
    ).first()
    if not row or aware(row.expires_at) <= utcnow():
        raise HTTPException(401, "Authentication required")
    grants = db.execute(
        select(s.permissions.c.name)
        .join(
            s.role_permissions,
            s.role_permissions.c.permission_id == s.permissions.c.id,
        )
        .where(s.role_permissions.c.role_id == row.role_id)
    ).scalars()
    actor = Principal(
        row.id, row.org_id, row.email, row.name, frozenset(grants), row.session_id, row.csrf_hash
    )
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin_guard(request)
        csrf = request.headers.get("x-csrf-token", "")
        if not csrf or len(csrf) > 128 or not compare_digest(digest(csrf), actor.csrf_hash):
            raise HTTPException(403, "CSRF verification failed")
    limit(f"api:{actor.id}", 180, 60)
    return actor


def require(permission: str):
    def authorize(actor: Principal = Depends(principal)):
        if permission not in actor.permissions:
            raise HTTPException(403, "Insufficient permission")
        return actor

    return authorize


def profile(actor: Principal):
    return {
        "id": actor.id,
        "org_id": actor.org_id,
        "email": actor.email,
        "role": actor.role,
        "permissions": sorted(actor.permissions),
    }


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(session)):
    origin_guard(request)
    email = body.email.lower()
    address = request.client.host if request.client else "unknown"
    limit(f"login:ip:{address}", 60, 60)
    limit(f"login:account:{email}", 8, 900)
    row = (
        db.execute(select(s.users).where(s.users.c.email == email).with_for_update())
        .mappings()
        .first()
    )
    if not verified(body.password, row["password_hash"] if row else dummy_password) or (
        not row or not row["active"] or row["mfa_required"]
    ):
        if row:
            audit(db, row["org_id"], row["id"], "auth.login", outcome="DENIED")
            db.commit()
        raise HTTPException(401, "Invalid credentials or account unavailable")
    if hasher.check_needs_rehash(row["password_hash"]):
        db.execute(
            update(s.users)
            .where(s.users.c.id == row["id"])
            .values(
                password_hash=hasher.hash(body.password),
            )
        )
    existing = request.cookies.get(cookie_name(COOKIE), "")
    db.execute(
        delete(s.sessions).where(
            (s.sessions.c.token_hash == digest(existing))
            | ((s.sessions.c.user_id == row["id"]) & (s.sessions.c.expires_at <= utcnow())),
        )
    )
    token, csrf = token_urlsafe(32), token_urlsafe(32)
    db.execute(
        s.sessions.insert().values(
            org_id=row["org_id"],
            user_id=row["id"],
            token_hash=digest(token),
            csrf_hash=digest(csrf),
            expires_at=utcnow() + timedelta(seconds=SESSION_SECONDS),
        )
    )
    audit(db, row["org_id"], row["id"], "auth.login")
    db.commit()
    for name, value, http_only in ((COOKIE, token, True), (CSRF_COOKIE, csrf, False)):
        response.set_cookie(
            cookie_name(name),
            value,
            max_age=SESSION_SECONDS,
            httponly=http_only,
            secure=settings().secure_cookies,
            samesite="strict",
            path="/",
        )
    return {"authenticated": True}


@router.get("/me")
def me(actor: Principal = Depends(principal)):
    return {**profile(actor), "csrf_cookie": cookie_name(CSRF_COOKIE)}


@router.post("/logout", status_code=204)
def logout(
    response: Response, actor: Principal = Depends(principal), db: Session = Depends(session)
):
    db.execute(delete(s.sessions).where(s.sessions.c.id == actor.session_id))
    audit(db, actor.org_id, actor.id, "auth.logout")
    db.commit()
    for name in (COOKIE, CSRF_COOKIE):
        response.delete_cookie(
            cookie_name(name),
            path="/",
            secure=settings().secure_cookies,
            httponly=name == COOKIE,
            samesite="strict",
        )
