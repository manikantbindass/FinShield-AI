from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.analytics import mapping_rows, one
from apps.api.auth import Principal, require
from apps.api.config import settings
from apps.api.db import add, audit, session, utcnow
from services.ai_engine.investigation import explain, investigation
from services.ai_engine.prioritization import prioritize

router = APIRouter(tags=["case management"])


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["APPROVED", "REJECTED"]
    approved_action_ids: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(
        default_factory=list,
        max_length=5,
    )


class DraftOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    use_provider: bool = False


@router.get("/incidents")
def incidents(
    actor: Principal = Depends(require("investigation:read")), db: Session = Depends(session)
):
    return mapping_rows(
        db,
        select(s.incidents)
        .where(s.incidents.c.org_id == actor.org_id)
        .order_by(s.incidents.c.created_at.desc(), s.incidents.c.id)
        .limit(100),
    )


@router.get("/investigations")
def investigations(
    actor: Principal = Depends(require("investigation:read")), db: Session = Depends(session)
):
    return mapping_rows(
        db,
        select(s.investigations)
        .where(s.investigations.c.org_id == actor.org_id)
        .order_by(s.investigations.c.created_at.desc(), s.investigations.c.id)
        .limit(25),
    )


@router.get("/investigations/{identifier}")
def investigation_report(
    identifier: UUID,
    actor: Principal = Depends(require("investigation:read")),
    db: Session = Depends(session),
):
    report = one(db, s.investigations, actor.org_id, identifier)
    log = s.audit_logs
    decision = (
        db.scalar(
            select(log.c.details)
            .where(
                log.c.org_id == actor.org_id,
                log.c.subject_id == identifier,
                log.c.action == "investigation.review",
            )
            .order_by(log.c.created_at.desc(), log.c.id)
            .limit(1)
        )
        or {}
    )
    return {**report, "approved_action_ids": decision.get("approved_action_ids", [])}


def pending_report(db, org_id, incident_id):
    return (
        db.execute(
            select(s.investigations.c.id, s.investigations.c.report).where(
                s.investigations.c.incident_id == incident_id,
                s.investigations.c.org_id == org_id,
                s.investigations.c.review_state == "PENDING",
            )
        )
        .mappings()
        .first()
    )


@router.post("/incidents/{identifier}/investigation", status_code=201)
def investigate(
    identifier: UUID,
    body: DraftOptions | None = None,
    actor: Principal = Depends(require("investigation:write")),
    db: Session = Depends(session),
):
    incident = one(db, s.incidents, actor.org_id, identifier)
    if incident["state"] == "CLOSED":
        raise HTTPException(409, "Incident is closed")
    existing = pending_report(db, actor.org_id, identifier)
    if existing:
        return dict(existing)
    report = investigation(db, actor.org_id, identifier)
    db.rollback()
    if report is None:
        raise HTTPException(404, "Record not found")
    use_provider = bool(body and body.use_provider)
    ranked = prioritize(settings(), report["findings"]) if use_provider else None
    explain(report, ranked)

    incident = one(db, s.incidents, actor.org_id, identifier, lock=True)
    if incident["state"] == "CLOSED":
        raise HTTPException(409, "Incident is closed")
    existing = pending_report(db, actor.org_id, identifier)
    if existing:
        return dict(existing)
    try:
        report_id = add(
            db,
            s.investigations,
            org_id=actor.org_id,
            incident_id=identifier,
            author_id=actor.id,
            report=report,
        )
    except IntegrityError as exc:
        db.rollback()
        existing = pending_report(db, actor.org_id, identifier)
        if existing:
            return dict(existing)
        raise HTTPException(409, "The incident changed while drafting the report") from exc
    db.execute(update(s.incidents).where(s.incidents.c.id == identifier).values(state="REVIEWING"))
    audit(
        db,
        actor.org_id,
        actor.id,
        "investigation.draft",
        report_id,
        provider_requested=use_provider,
        narrative_source=report["narrative"]["source"],
    )
    db.commit()
    return {"id": report_id, "report": report}


@router.post("/investigations/{identifier}/review")
def review(
    identifier: UUID,
    body: Review,
    actor: Principal = Depends(require("investigation:review")),
    db: Session = Depends(session),
):
    report = one(db, s.investigations, actor.org_id, identifier)
    one(db, s.incidents, actor.org_id, report["incident_id"], lock=True)
    report = one(db, s.investigations, actor.org_id, identifier, lock=True)
    if report["author_id"] == actor.id:
        raise HTTPException(403, "A different user must review the report")
    if report["review_state"] != "PENDING":
        raise HTTPException(409, "Report was already reviewed")
    available = {
        item["id"] for item in report["report"].get("action_plan", []) if item["impact"] == "high"
    }
    approved = set(body.approved_action_ids)
    if approved and (
        body.decision != "APPROVED"
        or not approved <= available
        or len(approved) != len(body.approved_action_ids)
    ):
        raise HTTPException(422, "Approve only proposed high-impact actions on an approved report")
    changed = db.execute(
        update(s.investigations)
        .where(s.investigations.c.id == identifier, s.investigations.c.review_state == "PENDING")
        .values(
            review_state=body.decision,
            reviewer_id=actor.id,
            reviewed_at=utcnow(),
        )
    )
    if not changed.rowcount:
        raise HTTPException(409, "Report was already reviewed")
    db.execute(
        update(s.incidents)
        .where(s.incidents.c.id == report["incident_id"])
        .values(
            state="CLOSED" if body.decision == "APPROVED" else "OPEN",
        )
    )
    audit(
        db,
        actor.org_id,
        actor.id,
        "investigation.review",
        identifier,
        decision=body.decision,
        approved_action_ids=sorted(approved),
    )
    db.commit()
    return {"review_state": body.decision}


@router.get("/alerts")
def alerts(actor: Principal = Depends(require("alerts:read")), db: Session = Depends(session)):
    return mapping_rows(
        db,
        select(s.alerts, s.incidents.c.severity)
        .join(s.incidents, s.alerts.c.incident_id == s.incidents.c.id)
        .where(s.alerts.c.org_id == actor.org_id)
        .order_by(s.alerts.c.acknowledged, s.alerts.c.created_at.desc(), s.alerts.c.id)
        .limit(100),
    )


@router.post("/alerts/{identifier}/acknowledge")
def acknowledge(
    identifier: UUID,
    actor: Principal = Depends(require("alerts:write")),
    db: Session = Depends(session),
):
    row = one(db, s.alerts, actor.org_id, identifier, lock=True)
    if not row["acknowledged"]:
        db.execute(update(s.alerts).where(s.alerts.c.id == identifier).values(acknowledged=True))
        audit(db, actor.org_id, actor.id, "alert.acknowledge", identifier)
        db.commit()
    return {"acknowledged": True}


@router.get("/audit")
def audit_log(actor: Principal = Depends(require("audit:read")), db: Session = Depends(session)):
    return mapping_rows(
        db,
        select(s.audit_logs)
        .where(s.audit_logs.c.org_id == actor.org_id)
        .order_by(s.audit_logs.c.created_at.desc(), s.audit_logs.c.id)
        .limit(100),
    )
