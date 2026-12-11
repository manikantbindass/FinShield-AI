from datetime import UTC, datetime, time, timedelta
from pickle import UnpicklingError
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.auth import Principal, require
from apps.api.config import settings
from apps.api.db import add, audit, session, utcnow
from services.fraud_engine.scoring import FraudFeatures, artifact_content, load_model, score_fraud
from services.graph_engine.detail import account_network
from services.graph_engine.graph import ProjectionError, network
from services.risk_engine.cyber import CyberSignals, score_event
from services.risk_engine.persistence import persist_score

router = APIRouter(tags=["risk intelligence"])


class EventSubject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    account_id: UUID
    device_id: UUID
    ip_id: UUID
    occurred_at: AwareDatetime


class TransferInput(EventSubject):
    beneficiary_id: UUID
    merchant_id: UUID | None = None
    amount_minor: int = Field(gt=0, le=1_000_000_000_000_000)
    currency: Literal["INR"]
    features: FraudFeatures


class TelemetryInput(EventSubject):
    kind: Literal["LOGIN", "PAYMENT_AUTH", "ENDPOINT", "PRIVILEGE_CHANGE"]
    signals: CyberSignals


def mapping_rows(db, query):
    return [dict(row) for row in db.execute(query).mappings()]


def one(db, table, org_id, identifier, *, lock=False):
    query = select(table).where(table.c.org_id == org_id, table.c.id == identifier)
    row = db.execute(query.with_for_update() if lock else query).mappings().first()
    if row is None:
        raise HTTPException(404, "Record not found")
    return row


def dashboard_data(db, org_id):
    score = s.risk_scores
    incident = s.incidents
    today = utcnow().date()
    earliest = today - timedelta(days=13)
    subjects = score.outerjoin(
        s.transactions, score.c.transaction_id == s.transactions.c.id
    ).outerjoin(
        s.cyber_events,
        score.c.event_id == s.cyber_events.c.id,
    )
    occurred = func.coalesce(s.transactions.c.occurred_at, s.cyber_events.c.occurred_at)
    utc = func.timezone("UTC", occurred) if db.bind.dialect.name == "postgresql" else occurred
    day = func.date(utc)
    rows = db.execute(
        select(score.c.domain, day, func.avg(score.c.score), func.count())
        .select_from(subjects)
        .where(
            score.c.org_id == org_id,
            occurred >= datetime.combine(earliest, time.min, UTC),
            occurred < datetime.combine(today + timedelta(days=1), time.min, UTC),
        )
        .group_by(score.c.domain, day)
    ).all()
    daily = {(domain, str(on)): round(mean, 1) for domain, on, mean, _ in rows}
    domain_scores = {}
    for domain in ("fraud", "cyber"):
        samples = [(mean, count) for name, _, mean, count in rows if name == domain]
        domain_scores[domain] = (
            round(sum(mean * count for mean, count in samples) / sum(count for _, count in samples))
            if samples
            else None
        )
    a = s.compliance_assessments
    latest = (
        select(a.c.id)
        .where(a.c.org_id == org_id)
        .order_by(
            a.c.mapping_id,
            a.c.created_at.desc(),
            a.c.id.desc(),
        )
    )
    if db.bind.dialect.name == "postgresql":
        latest = latest.distinct(a.c.mapping_id)
    else:
        ranked = (
            select(
                a.c.id,
                func.row_number()
                .over(
                    partition_by=a.c.mapping_id,
                    order_by=(a.c.created_at.desc(), a.c.id.desc()),
                )
                .label("rank"),
            )
            .where(a.c.org_id == org_id)
            .subquery()
        )
        latest = select(ranked.c.id).where(ranked.c.rank == 1)
    compliance = db.scalar(select(func.avg(a.c.risk)).where(a.c.id.in_(latest)))
    domain_scores["compliance"] = round(compliance) if compliance is not None else None
    present = [value for value in domain_scores.values() if value is not None]
    counts = {
        "suspicious_transactions": db.scalar(
            select(func.count())
            .select_from(score)
            .where(
                score.c.org_id == org_id,
                score.c.domain == "fraud",
                score.c.score >= 60,
            )
        ),
        "active_investigations": db.scalar(
            select(func.count())
            .select_from(incident)
            .where(
                incident.c.org_id == org_id,
                incident.c.state == "REVIEWING",
            )
        ),
        "critical_alerts": db.scalar(
            select(func.count())
            .select_from(
                s.alerts.join(incident, s.alerts.c.incident_id == incident.c.id),
            )
            .where(
                s.alerts.c.org_id == org_id,
                incident.c.severity == "CRITICAL",
                s.alerts.c.acknowledged.is_(False),
            )
        ),
    }
    trend = []
    for index in range(14):
        date = (earliest + timedelta(days=index)).isoformat()
        points = {domain: daily.get((domain, date)) for domain in ("fraud", "cyber")}
        values = [value for value in points.values() if value is not None]
        trend.append(
            {
                "date": date,
                **points,
                "overall": round(sum(values) / len(values), 1) if values else None,
            }
        )
    recent = mapping_rows(
        db,
        select(
            incident.c.id,
            incident.c.title,
            incident.c.severity,
            incident.c.state,
            incident.c.created_at,
            score.c.domain,
        )
        .join(score, incident.c.score_id == score.c.id)
        .where(incident.c.org_id == org_id)
        .order_by(incident.c.created_at.desc(), incident.c.id)
        .limit(8),
    )
    transfers = s.transactions
    destinations = mapping_rows(
        db,
        select(
            s.accounts.c.label,
            func.count().label("transfers"),
            func.count(func.distinct(transfers.c.account_id)).label("counterparties"),
        )
        .select_from(
            transfers.join(
                s.beneficiaries, transfers.c.beneficiary_id == s.beneficiaries.c.id
            ).join(s.accounts, s.beneficiaries.c.account_id == s.accounts.c.id)
        )
        .where(
            transfers.c.org_id == org_id, transfers.c.occurred_at >= utcnow() - timedelta(days=14)
        )
        .group_by(s.accounts.c.id, s.accounts.c.label)
        .order_by(func.count(func.distinct(transfers.c.account_id)).desc(), s.accounts.c.label)
        .limit(5),
    )
    return {
        "scores": {
            **domain_scores,
            "overall": round(sum(present) / len(present)) if present else None,
        },
        "counts": counts,
        "trend": trend,
        "recent": recent,
        "networks": destinations,
        "as_of": utcnow(),
    }


@router.get("/dashboard")
def dashboard(
    actor: Principal = Depends(require("dashboard:read")), db: Session = Depends(session)
):
    return dashboard_data(db, actor.org_id)


@router.get("/reports/summary")
def report(actor: Principal = Depends(require("reports:read")), db: Session = Depends(session)):
    data = dashboard_data(db, actor.org_id)
    return {key: data[key] for key in ("scores", "counts", "trend", "as_of")}


@router.get("/fraud/transactions")
def transactions(
    actor: Principal = Depends(require("fraud:read")),
    db: Session = Depends(session),
    limit: int = Query(30, ge=1, le=100),
    before: UUID | None = None,
):
    t, r = s.transactions, s.risk_scores
    query = (
        select(
            t.c.id,
            t.c.account_id,
            t.c.amount_minor,
            t.c.currency,
            t.c.occurred_at,
            r.c.score,
            r.c.level,
        )
        .outerjoin(r, r.c.transaction_id == t.c.id)
        .where(t.c.org_id == actor.org_id)
    )
    if before:
        cursor = one(db, t, actor.org_id, before)
        query = query.where(
            or_(
                t.c.occurred_at < cursor["occurred_at"],
                and_(t.c.occurred_at == cursor["occurred_at"], t.c.id < before),
            )
        )
    return mapping_rows(db, query.order_by(t.c.occurred_at.desc(), t.c.id.desc()).limit(limit))


@router.get("/cyber/events")
def cyber(
    actor: Principal = Depends(require("cyber:read")),
    db: Session = Depends(session),
    limit: int = Query(30, ge=1, le=100),
):
    t, r = s.cyber_events, s.risk_scores
    return mapping_rows(
        db,
        select(t.c.id, t.c.kind, t.c.occurred_at, r.c.score, r.c.level)
        .outerjoin(r, r.c.event_id == t.c.id)
        .where(t.c.org_id == actor.org_id)
        .order_by(t.c.occurred_at.desc(), t.c.id)
        .limit(limit),
    )


def explain(db, org_id, domain, identity):
    scores = s.risk_scores
    subject = scores.c.transaction_id if domain == "fraud" else scores.c.event_id
    existing = (
        db.execute(select(scores).where(scores.c.org_id == org_id, subject == identity))
        .mappings()
        .first()
    )
    if existing is None:
        return None
    factors = mapping_rows(
        db,
        select(s.risk_factors.c.label, s.risk_factors.c.contribution)
        .where(s.risk_factors.c.score_id == existing["id"], s.risk_factors.c.org_id == org_id)
        .order_by(s.risk_factors.c.contribution.desc(), s.risk_factors.c.label),
    )
    return {
        f"{'transaction' if domain == 'fraud' else 'event'}_id": identity,
        "risk_score": existing["score"],
        "risk_level": existing["level"],
        "method": existing["method"],
        "confidence": existing["confidence"],
        "factors": factors,
        "reasons": [factor["label"] for factor in factors],
    }


def record_input(db, actor, table, body, structured_field):
    fields = {
        "account_id": s.accounts,
        "device_id": s.devices,
        "ip_id": s.ip_addresses,
        "beneficiary_id": s.beneficiaries,
        "merchant_id": s.merchants,
    }
    data = body.model_dump()
    data["occurred_at"] = body.occurred_at.astimezone(UTC)
    if data["occurred_at"] > utcnow() + timedelta(minutes=5):
        raise HTTPException(422, "Event time cannot be more than five minutes in the future")
    data[structured_field] = getattr(body, structured_field).model_dump(mode="json")
    for field, referenced in fields.items():
        if data.get(field) is not None:
            one(db, referenced, actor.org_id, data[field])
    try:
        identifier = add(db, table, org_id=actor.org_id, **data)
        audit(db, actor.org_id, actor.id, f"{table.name}.record", identifier)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Event identifier is unavailable") from exc
    return {"id": identifier}


@router.post("/fraud/transactions", status_code=201)
def record_transfer(
    body: TransferInput,
    actor: Principal = Depends(require("fraud:score")),
    db: Session = Depends(session),
):
    return record_input(db, actor, s.transactions, body, "features")


@router.post("/cyber/events", status_code=201)
def record_telemetry(
    body: TelemetryInput,
    actor: Principal = Depends(require("cyber:score")),
    db: Session = Depends(session),
):
    return record_input(db, actor, s.cyber_events, body, "signals")


def fraud_result(db, org_id, features):
    path = settings().model_path
    if not path:
        return score_fraud(features), None
    try:
        digest, _ = artifact_content(path)
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Serving model is unavailable") from exc
    versions = s.model_versions
    approved = db.execute(
        select(versions.c.id, versions.c.version)
        .where(
            versions.c.org_id == org_id,
            versions.c.status == "APPROVED",
            versions.c.card["sha256"].as_string() == digest,
        )
        .order_by(versions.c.id)
        .with_for_update(read=True)
    ).all()
    if not approved:
        raise HTTPException(409, "Configured serving model hash requires approval")
    try:
        artifact = load_model(path, digest)
    except (
        OSError,
        ImportError,
        EOFError,
        UnpicklingError,
        ValueError,
        AttributeError,
        TypeError,
    ) as exc:
        raise HTTPException(503, "Serving model is unavailable") from exc
    version = next((row for row in approved if row.version == artifact["version"]), None)
    if version is None:
        raise HTTPException(409, "Configured serving model version requires approval")
    try:
        return score_fraud(features, artifact), version.id
    except (ImportError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, "Serving model could not score the transaction") from exc


def score_record(db, actor, domain, identifier):
    table = s.transactions if domain == "fraud" else s.cyber_events
    row = one(db, table, actor.org_id, identifier, lock=True)
    existing = explain(db, actor.org_id, domain, identifier)
    if existing:
        return existing
    version_id = None
    if domain == "fraud":
        result, version_id = fraud_result(
            db, actor.org_id, FraudFeatures.model_validate(row["features"])
        )
    else:
        result = score_event(CyberSignals.model_validate(row["signals"]))
    score_id = persist_score(
        db, actor.org_id, domain, identifier, result, model_version_id=version_id
    )
    audit(db, actor.org_id, actor.id, f"{domain}.score", score_id)
    db.commit()
    return explain(db, actor.org_id, domain, identifier)


@router.post("/fraud/transactions/{identifier}/score")
def score_transaction(
    identifier: UUID,
    actor: Principal = Depends(require("fraud:score")),
    db: Session = Depends(session),
):
    return score_record(db, actor, "fraud", identifier)


@router.post("/cyber/events/{identifier}/score")
def score_cyber(
    identifier: UUID,
    actor: Principal = Depends(require("cyber:score")),
    db: Session = Depends(session),
):
    return score_record(db, actor, "cyber", identifier)


@router.get("/graph")
def graph(
    actor: Principal = Depends(require("graph:read")),
    db: Session = Depends(session),
    days: int | None = Query(None, ge=1, le=90),
):
    since = utcnow() - timedelta(days=days) if days is not None else None
    try:
        return network(db, actor.org_id, since=since)
    except (DriverError, Neo4jError, ProjectionError) as exc:
        raise HTTPException(503, "Graph datastore unavailable") from exc


@router.get("/graph/accounts/{identifier}")
def graph_account(
    identifier: UUID,
    actor: Principal = Depends(require("graph:read")),
    db: Session = Depends(session),
    days: int | None = Query(None, ge=1, le=90),
    device_id: UUID | None = None,
    ip_id: UUID | None = None,
):
    if device_id is not None and ip_id is not None:
        raise HTTPException(422, "Select one shared entity")
    account = one(db, s.accounts, actor.org_id, identifier)
    since = utcnow() - timedelta(days=days) if days is not None else None
    try:
        result = account_network(
            db, actor.org_id, account, since=since, device_id=device_id, ip_id=ip_id
        )
    except (DriverError, Neo4jError, ProjectionError) as exc:
        raise HTTPException(503, "Graph datastore unavailable") from exc
    if result is None:
        raise HTTPException(404, "Shared entity has no matching transfers for this account")
    return result
