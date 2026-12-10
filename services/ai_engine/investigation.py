from sqlalchemy import select

from apps.api import schema_v1 as s
from apps.api.db import aware
from services.graph_engine.graph import analyze, transaction_rows


def investigation(db, org_id, incident_id):
    incident = (
        db.execute(
            select(
                s.incidents.c.title,
                s.incidents.c.severity,
                s.risk_scores.c.score,
                s.risk_scores.c.method,
                s.risk_scores.c.confidence,
                s.risk_scores.c.id,
                s.risk_scores.c.transaction_id,
                s.risk_scores.c.event_id,
            )
            .join(s.risk_scores, s.incidents.c.score_id == s.risk_scores.c.id)
            .where(s.incidents.c.org_id == org_id, s.incidents.c.id == incident_id)
        )
        .mappings()
        .first()
    )
    if incident is None:
        return None
    subject = s.transactions if incident["transaction_id"] else s.cyber_events
    row = (
        db.execute(
            select(subject).where(
                subject.c.org_id == org_id,
                subject.c.id == (incident["transaction_id"] or incident["event_id"]),
            )
        )
        .mappings()
        .one()
    )
    account = row["account_id"]
    recipient = None
    if incident["transaction_id"]:
        recipient = db.execute(
            select(s.beneficiaries.c.account_id).where(
                s.beneficiaries.c.org_id == org_id,
                s.beneficiaries.c.id == row["beneficiary_id"],
            )
        ).scalar_one()
    entities = list(dict.fromkeys(str(item) for item in (account, recipient) if item is not None))
    account_ids = [account] if recipient is None else [account, recipient]
    transactions = (
        db.execute(
            select(
                s.transactions.c.id,
                s.transactions.c.occurred_at,
                s.transactions.c.amount_minor,
                s.transactions.c.currency,
                s.transactions.c.account_id,
                s.beneficiaries.c.account_id.label("recipient"),
            )
            .join(s.beneficiaries, s.transactions.c.beneficiary_id == s.beneficiaries.c.id)
            .where(
                s.transactions.c.org_id == org_id,
                s.transactions.c.account_id.in_(account_ids)
                | s.beneficiaries.c.account_id.in_(account_ids),
            )
            .order_by(s.transactions.c.occurred_at.desc(), s.transactions.c.id)
            .limit(20)
        )
        .mappings()
        .all()
    )
    factors = (
        db.execute(
            select(s.risk_factors.c.label, s.risk_factors.c.contribution)
            .where(
                s.risk_factors.c.org_id == org_id,
                s.risk_factors.c.score_id == incident["id"],
            )
            .order_by(s.risk_factors.c.contribution.desc())
        )
        .mappings()
        .all()
    )
    related = [
        {
            "id": str(item["id"]),
            "time": aware(item["occurred_at"]).isoformat(),
            "kind": "transaction",
            "amount_minor": item["amount_minor"],
            "currency": item["currency"],
            "from_account": str(item["account_id"]),
            "to_account": str(item["recipient"]),
        }
        for item in transactions
    ]
    event = {
        "id": str(row["id"]),
        "time": aware(row["occurred_at"]).isoformat(),
        "kind": "transaction" if incident["transaction_id"] else row["kind"],
    }
    timeline = sorted(
        [event, *(item for item in related if item["id"] != event["id"])],
        key=lambda item: item["time"],
    )
    counterparts = {item["to_account"] for item in related if item["from_account"] in entities}
    graph_scope = transaction_rows(db, org_id, account_ids, limit=200)
    graph = analyze(graph_scope)
    return {
        "executive_summary": f"{incident['title']} scored {incident['score']}/100 "
        f"({incident['severity']}) using {incident['method']}.",
        "incident_timeline": timeline,
        "affected_entities": entities,
        "transaction_analysis": {"related_transactions": len(related), "transactions": related},
        "graph_analysis": {
            "outbound_counterparties": len(counterparts),
            "device": str(row["device_id"]),
            "ip_entity": str(row["ip_id"]),
            "transfer_sample": graph["sample_size"],
            "components": graph["components"],
            "patterns": [item for item in graph["signals"] if set(item["nodes"]) & set(entities)][
                :10
            ],
        },
        "risk_factors": [dict(item) for item in factors],
        "evidence": [
            {"type": event["kind"], "id": event["id"]},
            {"type": "risk_score", "id": str(incident["id"])},
        ],
        "recommended_actions": [
            "Verify the flagged activity against source records.",
            "Review the related accounts and relevant authentication signals.",
            "Escalate to an authorized reviewer if the evidence supports escalation.",
        ],
        "confidence": incident["confidence"],
        "limitations": [
            "The report covers the most recent 20 related transfers in this workspace.",
            "Risk signals require analyst validation. Report approval authorizes no external action.",
        ],
    }
