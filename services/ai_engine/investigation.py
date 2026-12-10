from datetime import UTC, timedelta
from uuid import UUID

from sqlalchemy import and_, select

from apps.api import schema_v1 as s
from apps.api.db import aware
from services.graph_engine.graph import analyze, investigation_topology, transaction_rows

TRANSFER_LIMIT = 20
GRAPH_LIMIT = 200
CONTAINMENT_REVIEW = "containment-review"


def triggering_record(db, org_id, incident):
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
    accounts = [row["account_id"]]
    if incident["transaction_id"]:
        recipient = db.scalar(
            select(s.beneficiaries.c.account_id).where(
                s.beneficiaries.c.org_id == org_id,
                s.beneficiaries.c.id == row["beneficiary_id"],
            )
        )
        if recipient not in accounts:
            accounts.append(recipient)
    return row, accounts


def transfer_details(db, org_id, rows):
    transfers, scores = s.transactions, s.risk_scores
    details = db.execute(
        select(
            transfers.c.id,
            transfers.c.amount_minor,
            transfers.c.currency,
            scores.c.id.label("score_id"),
            scores.c.score,
            scores.c.level,
            scores.c.method,
            scores.c.confidence,
        )
        .outerjoin(
            scores,
            and_(scores.c.org_id == transfers.c.org_id, scores.c.transaction_id == transfers.c.id),
        )
        .where(transfers.c.org_id == org_id, transfers.c.id.in_([UUID(row["tx"]) for row in rows]))
    ).mappings()
    by_id = {str(row["id"]): row for row in details}
    result = []
    for row in rows:
        details = by_id[row["tx"]]
        result.append(
            {
                "id": row["tx"],
                "time": row["occurred_at"].astimezone(UTC).isoformat(),
                "kind": "transaction",
                "amount_minor": details["amount_minor"],
                "currency": details["currency"],
                "from_account": row["source"],
                "to_account": row["target"],
                "risk": {
                    "id": str(details["score_id"]),
                    **{key: details[key] for key in ("score", "level", "method", "confidence")},
                }
                if details["score_id"]
                else None,
            }
        )
    return result


def investigation(db, org_id, incident_id, *, verify_graph=True):
    incident = (
        db.execute(
            select(
                s.incidents.c.title,
                s.incidents.c.severity,
                s.incidents.c.created_at,
                s.risk_scores.c.score,
                s.risk_scores.c.method,
                s.risk_scores.c.confidence,
                s.risk_scores.c.id.label("score_id"),
                s.risk_scores.c.transaction_id,
                s.risk_scores.c.event_id,
            )
            .join(
                s.risk_scores,
                and_(
                    s.incidents.c.score_id == s.risk_scores.c.id,
                    s.risk_scores.c.org_id == s.incidents.c.org_id,
                ),
            )
            .where(s.incidents.c.org_id == org_id, s.incidents.c.id == incident_id)
        )
        .mappings()
        .first()
    )
    if incident is None:
        return None

    subject, account_ids = triggering_record(db, org_id, incident)
    event_time = aware(subject["occurred_at"]).astimezone(UTC)
    start, end = event_time - timedelta(days=7), event_time + timedelta(days=1)
    rows = transaction_rows(db, org_id, account_ids, since=start, until=end, limit=GRAPH_LIMIT + 1)
    trigger = str(incident["transaction_id"])
    if incident["transaction_id"] and all(row["tx"] != trigger for row in rows[:TRANSFER_LIMIT]):
        primary = transaction_rows(db, org_id, transfer_id=incident["transaction_id"], limit=1)
        rows = [*primary, *(row for row in rows if row["tx"] != trigger)][: GRAPH_LIMIT + 1]
    graph_sample, graph_state, verified = (
        investigation_topology(rows[:GRAPH_LIMIT], org_id)
        if verify_graph
        else (rows[:GRAPH_LIMIT], "relational-projection", 0)
    )
    graph = analyze(graph_sample, truncated=len(rows) > GRAPH_LIMIT)
    anchor_ids = {str(identifier) for identifier in account_ids}
    patterns = [item for item in graph["signals"] if anchor_ids.intersection(item["nodes"])][:10]
    related = transfer_details(db, org_id, rows[:TRANSFER_LIMIT])

    accounts = {
        str(row.id): row.label
        for row in db.execute(
            select(s.accounts.c.id, s.accounts.c.label).where(
                s.accounts.c.org_id == org_id, s.accounts.c.id.in_(account_ids)
            )
        )
    }
    for row in rows[:TRANSFER_LIMIT]:
        accounts[row["source"]] = row["source_label"]
        accounts[row["target"]] = row["target_label"]

    evidence = {}

    def cite(kind, identifier, label):
        identifier = str(identifier)
        reference = f"{kind}:{identifier}"
        evidence.setdefault(
            reference, {"ref": reference, "type": kind, "id": identifier, "label": label}
        )
        return reference

    incident_ref = cite("incident", incident_id, "Incident record")
    score_ref = cite("risk_score", incident["score_id"], "Triggering risk score")
    trigger_kind = "transaction" if incident["transaction_id"] else "cyber_event"
    trigger_ref = cite(
        trigger_kind,
        subject["id"],
        "Triggering transfer" if trigger_kind == "transaction" else "Triggering telemetry",
    )
    triggering_event = {
        "id": str(subject["id"]),
        "time": event_time.isoformat(),
        "kind": "transaction" if trigger_kind == "transaction" else subject["kind"],
        "phase": "trigger",
        "evidence_ref": trigger_ref,
    }
    actual_trigger = next((row for row in related if row["id"] == triggering_event["id"]), None)
    timeline = [
        {**(actual_trigger or {}), **triggering_event},
        {
            "id": str(incident_id),
            "time": aware(incident["created_at"]).astimezone(UTC).isoformat(),
            "kind": "incident flagged",
            "evidence_ref": incident_ref,
        },
    ]
    totals = {}
    high_risk = []
    for item in related:
        item["evidence_ref"] = cite("transaction", item["id"], "Related transfer")
        item["phase"] = (
            "before"
            if item["time"] < triggering_event["time"]
            else "after"
            if item["time"] > triggering_event["time"]
            else "at trigger time"
        )
        if item["id"] != triggering_event["id"]:
            timeline.append(item)
        totals[item["currency"]] = totals.get(item["currency"], 0) + item["amount_minor"]
        if item["risk"]:
            item["risk"]["evidence_ref"] = cite(
                "risk_score", item["risk"]["id"], "Related transfer risk score"
            )
            if item["risk"]["score"] >= 60 and item["id"] != triggering_event["id"]:
                high_risk.append(item)
    timeline.sort(key=lambda item: (item["time"], item["kind"], item["id"]))

    factors = db.execute(
        select(s.risk_factors.c.id, s.risk_factors.c.label, s.risk_factors.c.contribution)
        .where(s.risk_factors.c.org_id == org_id, s.risk_factors.c.score_id == incident["score_id"])
        .order_by(s.risk_factors.c.contribution.desc(), s.risk_factors.c.id)
    ).mappings()
    risk_factors = [
        {
            "label": row["label"],
            "contribution": row["contribution"],
            "evidence_ref": cite("risk_factor", row["id"], row["label"]),
        }
        for row in factors
    ]
    affected = [
        {
            "type": "account",
            "id": identifier,
            "label": label,
            "role": "Incident account" if identifier in anchor_ids else "Counterparty",
            "evidence_ref": cite("account", identifier, label),
        }
        for identifier, label in accounts.items()
    ]
    for kind, column, label in (
        ("device", "device_id", "Trigger device"),
        ("ip_address", "ip_id", "Trigger IP entity"),
    ):
        identifier = str(subject[column])
        affected.append(
            {
                "type": kind,
                "id": identifier,
                "label": label,
                "evidence_ref": cite(kind, identifier, label),
            }
        )

    findings = []
    if high_risk:
        findings.append(
            {
                "kind": "additional high-risk transfers",
                "count": len(high_risk),
                "statement": f"The sampled activity includes {len(high_risk)} other transfers scored at least 60/100.",
                "evidence_refs": [item["risk"]["evidence_ref"] for item in high_risk],
            }
        )
    for pattern in patterns:
        refs = [
            cite("account", identifier, accounts.get(identifier, "Graph account"))
            for identifier in pattern["nodes"]
        ]
        refs.extend(
            cite("transaction", identifier, "Graph evidence transfer")
            for identifier in pattern.get("transaction_ids", ())
        )
        if "entity" in pattern:
            kind = "device" if pattern["type"] == "shared device" else "ip_address"
            refs.append(cite(kind, pattern["entity"]["id"], pattern["entity"]["label"]))
        pattern["evidence_refs"] = refs
        explanation = f"The graph found {pattern['type']} involving {pattern['account_count']} linked accounts."
        if "elapsed_seconds" in pattern:
            explanation = f"Two transfers linked three accounts within {pattern['elapsed_seconds']:g} seconds."
        findings.append(
            {
                "kind": pattern["type"],
                "count": pattern["account_count"],
                "statement": explanation,
                "evidence_refs": refs,
            }
        )
    if risk_factors:
        findings.append(
            {
                "kind": "triggering risk factors",
                "count": len(risk_factors),
                "statement": f"The triggering score has {len(risk_factors)} recorded risk factors.",
                "evidence_refs": [item["evidence_ref"] for item in risk_factors],
            }
        )

    actions = [
        {
            "id": "verify-source",
            "label": "Verify the triggering activity and risk factors against source records.",
            "impact": "review",
            "evidence_refs": [trigger_ref, score_ref],
        }
    ]
    if related:
        actions.append(
            {
                "id": "reconcile-transfers",
                "label": "Reconcile the sampled transfers with the payment ledger and known counterparties.",
                "impact": "review",
                "evidence_refs": [item["evidence_ref"] for item in related[:5]],
            }
        )
    if patterns:
        actions.append(
            {
                "id": "trace-network",
                "label": "Trace the linked accounts and verify the graph relationships against transaction and authentication records.",
                "impact": "review",
                "evidence_refs": patterns[0]["evidence_refs"],
            }
        )
    if trigger_kind == "cyber_event":
        actions.append(
            {
                "id": "review-authentication",
                "label": "Review the account's session history and corroborate the triggering telemetry.",
                "impact": "review",
                "evidence_refs": [trigger_ref, affected[0]["evidence_ref"]],
            }
        )
    if incident["severity"] == "CRITICAL" and findings:
        actions.append(
            {
                "id": CONTAINMENT_REVIEW,
                "label": "Review whether a temporary account restriction is warranted.",
                "impact": "high",
                "evidence_refs": [score_ref, *findings[0]["evidence_refs"][:3]],
            }
        )

    limitations = [
        "The evidence window covers seven days before and one day after the triggering activity.",
        "The transaction analysis shows up to 20 related transfers and the graph analyzes up to 200.",
        "Confidence reflects the source risk model when available. Pattern matches are leads for analyst review.",
    ]
    if len(rows) > TRANSFER_LIMIT:
        limitations.append("Additional transfers exist within the evidence window.")
    if graph_state in {"neo4j-incomplete", "neo4j-unavailable"}:
        limitations.append(
            "The report uses the ledger-derived graph because the Neo4j snapshot could not verify every sampled relationship."
        )
    summary = f"{incident['title']} scored {incident['score']}/100 ({incident['severity']}) using {incident['method']}."
    return {
        "executive_summary": summary,
        "incident_timeline": timeline,
        "affected_entities": list(accounts),
        "transaction_analysis": {
            "related_transactions": len(related),
            "transactions": related,
            "totals_minor_by_currency": totals,
            "unscored_transactions": sum(item["risk"] is None for item in related),
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
        },
        "graph_analysis": {
            "transfer_sample": graph["sample_size"],
            "components": graph["components"],
            "projection": "neo4j" if graph_state == "neo4j" else "relational-projection",
            "status": graph_state,
            "neo4j_verified_transfers": verified,
            "patterns": patterns,
        },
        "risk_factors": risk_factors,
        "evidence": list(evidence.values()),
        "recommended_actions": [item["label"] for item in actions],
        "confidence": incident["confidence"],
        "limitations": limitations,
        "entity_details": affected,
        "findings": findings,
        "action_plan": actions,
        "narrative": {"source": "evidence", "finding_indices": list(range(min(3, len(findings))))},
    }


def explain(report, prioritized=None):
    if prioritized is not None:
        report["narrative"] = {"source": "provider-prioritized", "finding_indices": prioritized}
    statements = [
        report["findings"][index]["statement"] for index in report["narrative"]["finding_indices"]
    ]
    report["executive_summary"] = " ".join([report["executive_summary"], *statements])
    return report
