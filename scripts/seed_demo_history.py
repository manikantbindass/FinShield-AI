from datetime import timedelta
from secrets import token_urlsafe

from sqlalchemy import func, insert, select, update

from apps.api import schema_v1 as s
from apps.api.db import add, audit
from apps.api.passwords import hasher
from ml.datasets.synthetic import identity
from services.ai_engine.investigation import explain, investigation


def seed_history(db, org_id, seed, at):
    version_id = identity(seed, "offline-model-version")
    if db.scalar(select(s.model_versions.c.id).where(s.model_versions.c.id == version_id)):
        return
    author = db.execute(
        select(s.users.c.id)
        .join(s.roles, s.roles.c.id == s.users.c.role_id)
        .where(s.users.c.org_id == org_id, s.roles.c.name == "SUPER_ADMIN")
        .order_by(s.users.c.created_at, s.users.c.id)
        .limit(1)
    ).scalar_one()
    reviewer = add(
        db,
        s.users,
        org_id=org_id,
        email=f"training-reviewer-{org_id.hex[:12]}@example.invalid",
        role_id=db.scalar(select(s.roles.c.id).where(s.roles.c.name == "BANK_ADMIN")),
        password_hash=hasher.hash(token_urlsafe(32)),
        active=False,
    )
    model = db.execute(
        select(s.models.c.id).where(
            s.models.c.org_id == org_id, s.models.c.name == "FinShield fraud benchmark"
        )
    ).scalar_one()
    score = s.risk_scores
    sample = (
        select(
            score.c.id,
            score.c.score,
            func.row_number()
            .over(partition_by=score.c.level, order_by=score.c.id)
            .label("sample_row"),
        )
        .where(score.c.org_id == org_id, score.c.domain == "fraud")
        .subquery()
    )
    observations = db.execute(
        select(sample.c.id, sample.c.score).where(sample.c.sample_row <= 6)
    ).all()
    reviewed_at = at - timedelta(days=7)
    add(
        db,
        s.model_versions,
        id=version_id,
        org_id=org_id,
        model_id=model,
        version="synthetic-offline-baseline-v1",
        status="APPROVED",
        created_at=reviewed_at,
        metrics={"illustrative_evaluation_rows": len(observations)},
        card={"kind": "illustrative probability mapping", "usage": "offline demonstration only"},
    )
    add(
        db,
        s.ai_risk_assessments,
        org_id=org_id,
        version_id=version_id,
        reviewer_id=reviewer,
        status="APPROVED",
        created_at=reviewed_at,
        limitations="Uses synthetic observations and has no validated production calibration.",
        mitigations="Restrict to training and analyst demonstration. Human review is required.",
    )
    if observations:
        db.execute(
            insert(s.model_predictions),
            [
                dict(
                    org_id=org_id,
                    version_id=version_id,
                    score_id=score_id,
                    probability=round(0.05 + 0.9 * value / 100, 4),
                )
                for score_id, value in observations
            ],
        )

    incident = s.incidents
    cases = db.scalars(
        select(incident.c.id)
        .join(score, score.c.id == incident.c.score_id)
        .join(s.transactions, s.transactions.c.id == score.c.transaction_id)
        .where(
            incident.c.org_id == org_id,
            incident.c.state == "OPEN",
            s.transactions.c.occurred_at <= at - timedelta(days=1),
            ~select(s.investigations.c.id)
            .where(s.investigations.c.incident_id == incident.c.id)
            .exists(),
        )
        .order_by(s.transactions.c.occurred_at, incident.c.id)
        .limit(2)
    ).all()
    for case, approved in zip(cases, (True, False), strict=False):
        report_id = add(
            db,
            s.investigations,
            org_id=org_id,
            incident_id=case,
            author_id=author,
            report=explain(investigation(db, org_id, case, verify_graph=False)),
            created_at=at - timedelta(hours=3 if approved else 1),
            review_state="APPROVED" if approved else "PENDING",
            reviewer_id=reviewer if approved else None,
            reviewed_at=at - timedelta(hours=2) if approved else None,
        )
        db.execute(
            update(incident)
            .where(incident.c.id == case)
            .values(state="CLOSED" if approved else "REVIEWING")
        )
        if approved:
            db.execute(
                update(s.alerts).where(s.alerts.c.incident_id == case).values(acknowledged=True)
            )
        audit(db, org_id, reviewer if approved else author, "demo.investigation", report_id)
    audit(db, org_id, reviewer, "demo.model_assessment", version_id, predictions=len(observations))
