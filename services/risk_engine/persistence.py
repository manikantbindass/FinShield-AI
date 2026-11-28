from sqlalchemy import select

from apps.api import schema_v1 as s
from apps.api.db import add


def persist_score(db, org_id, domain, subject_id, result):
    score_id = add(
        db,
        s.risk_scores,
        org_id=org_id,
        domain=domain,
        score=result["risk_score"],
        level=result["risk_level"],
        method=result["method"],
        confidence=result["confidence"],
        **{"transaction_id" if domain == "fraud" else "event_id": subject_id},
    )
    if result["factors"]:
        db.execute(
            s.risk_factors.insert(),
            [{"org_id": org_id, "score_id": score_id, **factor} for factor in result["factors"]],
        )
    if result["confidence"] is not None:
        version_id = db.execute(
            select(s.model_versions.c.id).where(
                s.model_versions.c.org_id == org_id,
                s.model_versions.c.version == result["method"],
                s.model_versions.c.status == "APPROVED",
            )
        ).scalar_one_or_none()
        if version_id is None:
            raise ValueError("Serving model version requires approval")
        add(
            db,
            s.model_predictions,
            org_id=org_id,
            version_id=version_id,
            score_id=score_id,
            probability=result["confidence"],
        )
    if result["risk_score"] >= 60:
        title = "Suspicious transaction" if domain == "fraud" else "Elevated cyber event"
        incident_id = add(
            db,
            s.incidents,
            org_id=org_id,
            score_id=score_id,
            title=title,
            severity=result["risk_level"],
        )
        add(db, s.alerts, org_id=org_id, incident_id=incident_id, message=title)
    return score_id
