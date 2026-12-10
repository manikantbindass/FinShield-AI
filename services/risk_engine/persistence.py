from apps.api import schema_v1 as s
from apps.api.db import add


def persist_score(db, org_id, domain, subject_id, result, *, model_version_id=None):
    if result["confidence"] is not None and model_version_id is None:
        raise ValueError("A model prediction requires its approved model version")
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
        add(
            db,
            s.model_predictions,
            org_id=org_id,
            version_id=model_version_id,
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
