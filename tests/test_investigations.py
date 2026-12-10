import json
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api import cases
from apps.api import schema_v1 as s
from apps.api.config import Settings, settings
from apps.api.db import add, aware, database
from conftest import login
from services.ai_engine import prioritization
from services.graph_engine import graph


def test_report_window_evidence_and_explicit_human_approval(signed_in):
    client, headers, org = signed_in
    with Session(database(settings().database_url)) as db, db.begin():
        incident, trigger = db.execute(
            select(s.incidents.c.id, s.risk_scores.c.transaction_id)
            .join(s.risk_scores, s.risk_scores.c.id == s.incidents.c.score_id)
            .where(
                s.incidents.c.org_id == org,
                s.incidents.c.state == "OPEN",
                s.incidents.c.severity == "CRITICAL",
                s.risk_scores.c.transaction_id.is_not(None),
            )
            .order_by(s.incidents.c.id)
            .limit(1)
        ).one()
        transfer = dict(
            db.execute(select(s.transactions).where(s.transactions.c.id == trigger))
            .mappings()
            .one()
        )
        instant = aware(transfer["occurred_at"])
        for second in range(1, 25):
            add(
                db,
                s.transactions,
                **{**transfer, "id": uuid4(), "occurred_at": instant + timedelta(seconds=second)},
            )
        outside = add(
            db,
            s.transactions,
            **{**transfer, "id": uuid4(), "occurred_at": instant + timedelta(days=2)},
        )
    path = f"/v1/incidents/{incident}/investigation"
    result = client.post(path, headers=headers)
    assert result.status_code == 201, result.text
    record = result.json()
    report = record["report"]
    assert set(report) >= {
        "executive_summary",
        "incident_timeline",
        "affected_entities",
        "transaction_analysis",
        "graph_analysis",
        "risk_factors",
        "evidence",
        "recommended_actions",
        "confidence",
        "limitations",
    }
    assert report["narrative"]["source"] == "evidence"
    assert len(report["transaction_analysis"]["transactions"]) == 20
    assert report["transaction_analysis"]["transactions"][0]["id"] == str(trigger)
    assert all(
        item["id"] != str(outside) for item in report["transaction_analysis"]["transactions"]
    )
    times = [datetime.fromisoformat(item["time"]) for item in report["incident_timeline"]]
    assert times == sorted(times)
    assert (
        sum(item["phase"] == "trigger" for item in report["incident_timeline"] if "phase" in item)
        == 1
    )
    refs = {item["ref"] for item in report["evidence"]}
    assert all(item["evidence_ref"] in refs for item in report["incident_timeline"])
    assert all(
        set(item["evidence_refs"]) <= refs for item in [*report["findings"], *report["action_plan"]]
    )
    assert report["confidence"] is None
    assert client.post(path, headers=headers).json() == record

    high_impact = next(item["id"] for item in report["action_plan"] if item["impact"] == "high")
    report_url = f"/v1/investigations/{record['id']}"
    review = f"{report_url}/review"
    decision = {"decision": "APPROVED", "approved_action_ids": [high_impact]}
    assert client.get(report_url).json()["approved_action_ids"] == []
    assert client.post(review, headers=headers, json=decision).status_code == 403
    email, secret = "investigation-reviewer@example.invalid", token_urlsafe(24)
    reviewer = client.post(
        "/v1/administration/users",
        headers=headers,
        json={"email": email, "password": secret, "role": "BANK_ADMIN"},
    )
    assert reviewer.status_code == 201
    with TestClient(client.app) as human:
        reviewer_headers = login(human, email, secret)
        for invalid in (
            {"decision": "REJECTED", "approved_action_ids": [high_impact]},
            {"decision": "APPROVED", "approved_action_ids": ["verify-source"]},
            {"decision": "APPROVED", "approved_action_ids": ["unlisted-action"]},
        ):
            assert human.post(review, headers=reviewer_headers, json=invalid).status_code == 422
        assert human.post(review, headers=reviewer_headers, json=decision).status_code == 200
        reviewed = human.get(report_url).json()
        assert reviewed["approved_action_ids"] == [high_impact]
        assert reviewed["report"] == report
        assert human.post(review, headers=reviewer_headers, json=decision).status_code == 409
    with Session(database(settings().database_url)) as db:
        event = (
            db.execute(
                select(s.audit_logs).where(
                    s.audit_logs.c.org_id == org,
                    s.audit_logs.c.action == "investigation.review",
                    s.audit_logs.c.subject_id == UUID(record["id"]),
                )
            )
            .mappings()
            .one()
        )
        assert event["actor_id"] == UUID(reviewer.json()["id"])
        assert event["details"]["approved_action_ids"] == [high_impact]
        assert (
            db.scalar(select(s.transactions.c.id).where(s.transactions.c.id == trigger)) == trigger
        )


def test_provider_ranking_receives_only_fixed_facts_and_rejects_untrusted_output(monkeypatch):
    config = Settings(
        _env_file=None,
        llm_base_url="https://provider.example.invalid/v1",
        llm_model="test-prioritizer",
    )
    marker = token_urlsafe(18)
    findings = [
        {"kind": "shared device", "count": 3, "statement": marker, "evidence_refs": [marker]},
        {
            "kind": "rapid transfer chains",
            "count": 2,
            "statement": marker,
            "evidence_refs": [marker],
        },
    ]
    responses = iter(
        (
            {"content": '{"findings":[1,0]}'},
            {"content": '{"findings":[9]}'},
            {"content": '{"findings":[1],"action":"invalid"}'},
            {"content": '{"findings":[0]}', "tool_calls": [{"name": "invalid"}]},
        )
    )

    def provider(request):
        payload = json.loads(request.content)
        assert marker not in request.content.decode()
        assert "tools" not in payload
        assert json.loads(payload["messages"][1]["content"]) == [
            {"index": 0, "kind": "shared device", "count": 3},
            {"index": 1, "kind": "rapid transfer chains", "count": 2},
        ]
        return httpx.Response(200, json={"choices": [{"message": next(responses)}]})

    with httpx.Client(transport=httpx.MockTransport(provider)) as mock:
        monkeypatch.setattr(prioritization.httpx, "post", mock.post)
        assert prioritization.prioritize(config, findings) == [1, 0]
        assert all(prioritization.prioritize(config, findings) is None for _ in range(3))


def test_model_opt_in_and_cross_tenant_report_lookup(signed_in, monkeypatch):
    client, headers, org = signed_in
    sent = []

    def rank(_config, findings):
        sent.append(findings)
        return [len(findings) - 1]

    monkeypatch.setattr(cases, "prioritize", rank)
    identifiers = [
        item["id"]
        for item in client.get("/v1/incidents").json()
        if item["state"] == "OPEN" and item["severity"] == "CRITICAL"
    ]
    first = f"/v1/incidents/{identifiers[0]}/investigation"
    assert client.post(first, headers=headers).status_code == 201
    assert client.post(first, headers=headers, json={"use_provider": True}).status_code == 201
    assert not sent
    next_report = client.post(
        f"/v1/incidents/{identifiers[1]}/investigation",
        headers=headers,
        json={"use_provider": True},
    ).json()
    assert len(sent) == 1 and next_report["report"]["narrative"]["source"] == "provider-prioritized"
    assert client.get(f"/v1/investigations/{next_report['id']}").json()["approved_action_ids"] == []

    with Session(database(settings().database_url)) as db, db.begin():
        tenant = add(db, s.organizations, name="Foreign synthetic investigation")
        role = db.scalar(select(s.roles.c.id).where(s.roles.c.name == "BANK_ADMIN"))
        analyst = add(
            db,
            s.users,
            org_id=tenant,
            role_id=role,
            email="foreign-investigation@example.invalid",
            password_hash="inactive-fixture",
            active=False,
        )
        customer = add(db, s.customers, org_id=tenant, name="Synthetic", segment="RETAIL")
        account = add(db, s.accounts, org_id=tenant, customer_id=customer, label="FOREIGN-001")
        device = add(db, s.devices, org_id=tenant, label="FOREIGN-DEVICE")
        address = add(db, s.ip_addresses, org_id=tenant, address="2001:db8::9")
        event = add(
            db,
            s.cyber_events,
            org_id=tenant,
            account_id=account,
            device_id=device,
            ip_id=address,
            kind="LOGIN",
            occurred_at=datetime.now(UTC),
            signals={},
        )
        score = add(
            db,
            s.risk_scores,
            org_id=tenant,
            event_id=event,
            domain="cyber",
            score=89,
            level="CRITICAL",
            method="fixture",
        )
        incident_id = add(
            db,
            s.incidents,
            org_id=tenant,
            score_id=score,
            title="Foreign incident",
            severity="CRITICAL",
        )
        report_id = add(
            db,
            s.investigations,
            org_id=tenant,
            incident_id=incident_id,
            author_id=analyst,
            report={},
        )
        assert tenant != org
    assert (
        client.post(f"/v1/incidents/{incident_id}/investigation", headers=headers).status_code
        == 404
    )
    assert client.get(f"/v1/investigations/{report_id}").status_code == 404
    assert (
        client.post(
            f"/v1/investigations/{report_id}/review", headers=headers, json={"decision": "APPROVED"}
        ).status_code
        == 404
    )


def test_graph_evidence_uses_read_transaction_and_preserves_fallback(monkeypatch):
    org = uuid4()
    source = {"tx": str(uuid4()), "source": str(uuid4()), "occurred_at": datetime.now(UTC)}
    observations = iter(([{"tx": source["tx"], "source": source["source"]}], []))

    def run(query, **parameters):
        assert query == graph.READ
        assert parameters == {"org": str(org), "ids": [source["tx"]]}
        return SimpleNamespace(data=lambda: next(observations))

    read_only = SimpleNamespace(execute_read=lambda work: work(SimpleNamespace(run=run)))
    monkeypatch.setattr(
        graph, "driver", lambda *_: SimpleNamespace(session=lambda: nullcontext(read_only))
    )
    monkeypatch.setattr(
        graph,
        "settings",
        lambda: SimpleNamespace(
            neo4j_uri="fixture", neo4j_user="fixture", neo4j_password="fixture"
        ),
    )
    assert graph.investigation_topology([source], org) == ([source], "neo4j", 1)
    assert graph.investigation_topology([source], org) == ([source], "neo4j-incomplete", 0)
