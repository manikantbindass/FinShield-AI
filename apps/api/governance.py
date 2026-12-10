from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.analytics import mapping_rows, one
from apps.api.auth import Credentials, Principal, require
from apps.api.db import add, audit, session
from apps.api.passwords import hasher
from apps.api.request_models import StrictInput, Text

router = APIRouter(tags=["governance"])
Role = Literal[
    "BANK_ADMIN",
    "FRAUD_ANALYST",
    "SECURITY_ANALYST",
    "COMPLIANCE_OFFICER",
    "AUDITOR",
    "REGULATORY_ANALYST",
    "GOVERNMENT_ANALYST",
    "VIEWER",
]


class NewUser(Credentials):
    password: SecretStr = Field(min_length=14, max_length=256)
    role: Role


class UserStatus(StrictInput):
    active: bool


class ModelReview(StrictInput):
    status: Literal["APPROVED", "REJECTED", "RETIRED"]
    limitations: Text
    mitigations: Text


@router.get("/models")
def models(actor: Principal = Depends(require("model:read")), db: Session = Depends(session)):
    return mapping_rows(
        db,
        select(s.model_versions, s.models.c.name)
        .join(s.models, s.model_versions.c.model_id == s.models.c.id)
        .where(s.model_versions.c.org_id == actor.org_id)
        .order_by(s.model_versions.c.created_at.desc(), s.model_versions.c.id)
        .limit(50),
    )


@router.get("/governance/assessments")
def assessments(actor: Principal = Depends(require("model:read")), db: Session = Depends(session)):
    return mapping_rows(
        db,
        select(s.ai_risk_assessments)
        .where(s.ai_risk_assessments.c.org_id == actor.org_id)
        .order_by(s.ai_risk_assessments.c.created_at.desc(), s.ai_risk_assessments.c.id)
        .limit(100),
    )


@router.post("/models/{identifier}/review")
def model_review(
    identifier: UUID,
    body: ModelReview,
    actor: Principal = Depends(require("model:write")),
    db: Session = Depends(session),
):
    version = one(db, s.model_versions, actor.org_id, identifier, lock=True)
    transitions = {"CANDIDATE": {"APPROVED", "REJECTED"}, "APPROVED": {"RETIRED"}}
    if body.status not in transitions.get(version["status"], set()):
        raise HTTPException(409, "Invalid model lifecycle transition")
    add(
        db,
        s.ai_risk_assessments,
        org_id=actor.org_id,
        version_id=identifier,
        reviewer_id=actor.id,
        **body.model_dump(),
    )
    db.execute(
        update(s.model_versions)
        .where(s.model_versions.c.id == identifier)
        .values(status=body.status)
    )
    audit(db, actor.org_id, actor.id, "model.review", identifier, status=body.status)
    db.commit()
    return {"status": body.status}


@router.get("/administration/users")
def users(actor: Principal = Depends(require("users:manage")), db: Session = Depends(session)):
    return mapping_rows(
        db,
        select(
            s.users.c.id,
            s.users.c.email,
            s.roles.c.name.label("role"),
            s.users.c.active,
            s.users.c.mfa_required,
        )
        .join(s.roles, s.roles.c.id == s.users.c.role_id)
        .where(s.users.c.org_id == actor.org_id)
        .order_by(s.users.c.email)
        .limit(100),
    )


@router.post("/administration/users", status_code=201)
def create_user(
    body: NewUser,
    actor: Principal = Depends(require("users:manage")),
    db: Session = Depends(session),
):
    if body.role == "BANK_ADMIN" and actor.role != "SUPER_ADMIN":
        raise HTTPException(403, "Only a super admin may provision bank administrators")
    role = db.scalar(select(s.roles.c.id).where(s.roles.c.name == body.role))
    try:
        row = add(
            db,
            s.users,
            org_id=actor.org_id,
            email=body.email.lower(),
            role_id=role,
            password_hash=hasher.hash(body.password.get_secret_value()),
        )
        audit(db, actor.org_id, actor.id, "user.create", row, role=body.role)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "User identifier is unavailable") from exc
    return {"id": row}


@router.patch("/administration/users/{identifier}")
def set_status(
    identifier: UUID,
    body: UserStatus,
    actor: Principal = Depends(require("users:manage")),
    db: Session = Depends(session),
):
    target = one(db, s.users, actor.org_id, identifier, lock=True)
    target_role = db.scalar(select(s.roles.c.name).where(s.roles.c.id == target["role_id"]))
    if (
        identifier == actor.id
        or target_role == "SUPER_ADMIN"
        or (target_role == "BANK_ADMIN" and actor.role != "SUPER_ADMIN")
    ):
        raise HTTPException(403, "User status requires a different authorized administrator")
    db.execute(update(s.users).where(s.users.c.id == identifier).values(active=body.active))
    if not body.active:
        db.execute(delete(s.sessions).where(s.sessions.c.user_id == identifier))
    audit(db, actor.org_id, actor.id, "user.status", identifier, active=body.active)
    db.commit()
    return {"active": body.active}
