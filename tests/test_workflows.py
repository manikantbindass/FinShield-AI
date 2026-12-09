from secrets import token_urlsafe
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.config import settings
from apps.api.db import add, database, utcnow
from conftest import login
from services.compliance_engine.retrieval import INSUFFICIENT


def test_overview_and_related_analytics(signed_in):
    client, headers, _ = signed_in
    assert client.get("/health/ready").status_code == 200
    overview = client.get("/v1/dashboard").json()
    assert overview["scores"]["compliance"] == 61
    assert len(overview["trend"]) == 14
    assert overview["counts"]["suspicious_transactions"] > 0
    latest = client.get("/v1/fraud/transactions?limit=5").json()
    more = client.get(f"/v1/fraud/transactions?limit=5&before={latest[-1]['id']}").json()
    assert not {row["id"] for row in latest} & {row["id"] for row in more}
    score = client.post(f"/v1/fraud/transactions/{latest[0]['id']}/score", headers=headers)
    assert score.status_code == 200
    assert score.json()["risk_score"] == latest[0]["score"]
    graph = client.get("/v1/graph")
    assert graph.status_code == 200, graph.text
    assert graph.json()["nodes"] and graph.json()["components"] > 0
    assert graph.json()["projection"] == (
        "neo4j" if settings().neo4j_uri else "relational-projection"
    )
    cyber = client.get("/v1/cyber/events").json()
    assert (
        client.post(f"/v1/cyber/events/{cyber[0]['id']}/score", headers=headers).status_code == 200
    )


def test_investigation_requires_a_second_user(signed_in):
    client, headers, _ = signed_in
    row = next(item for item in client.get("/v1/incidents").json() if item["state"] == "OPEN")
    report = client.post(f"/v1/incidents/{row['id']}/investigation", headers=headers)
    assert report.status_code == 201
    assert report.json()["report"]["evidence"]
    path = f"/v1/investigations/{report.json()['id']}/review"
    assert client.post(path, headers=headers, json={"decision": "APPROVED"}).status_code == 403
    password = token_urlsafe(24)
    email = "reviewer@example.invalid"
    assert (
        client.post(
            "/v1/administration/users",
            headers=headers,
            json={
                "email": email,
                "password": password,
                "role": "BANK_ADMIN",
            },
        ).status_code
        == 201
    )
    with TestClient(client.app) as reviewer:
        reviewer_headers = login(reviewer, email, password)
        assert (
            reviewer.post(path, headers=reviewer_headers, json={"decision": "APPROVED"}).status_code
            == 200
        )
        assert (
            reviewer.post(path, headers=reviewer_headers, json={"decision": "REJECTED"}).status_code
            == 409
        )


def test_grounded_regulatory_and_control_chain(signed_in):
    client, headers, _ = signed_in
    result = client.post(
        "/v1/regulatory/query",
        headers=headers,
        json={
            "question": "What does the payment security standard say about privileged authentication?",
        },
    ).json()
    assert result["sources"][0]["synthetic"] is True
    assert result["answer"].startswith("[1] ")
    document = client.get("/v1/regulatory/documents").json()[0]
    candidates = client.get(
        f"/v1/regulatory/documents/{document['id']}/requirement-candidates"
    ).json()
    assert any(
        candidate["chunk_id"] == result["sources"][0]["id"]
        and "multi-factor" in candidate["statement"]
        for candidate in candidates
    )
    no_evidence = client.post(
        "/v1/regulatory/query",
        headers=headers,
        json={
            "question": "Quantum livestock harvest greenhouse",
        },
    ).json()
    assert no_evidence == {"answer": INSUFFICIENT, "sources": []}
    body = {"chunk_id": result["sources"][0]["id"], "statement": "Record authentication events."}
    requirement = client.post("/v1/compliance/requirements", headers=headers, json=body).json()[
        "id"
    ]
    catalog = client.get("/v1/compliance").json()
    data = {
        "requirement_id": requirement,
        "control_id": catalog["controls"][0]["id"],
        "rationale": "Logs support review of enrollment evidence.",
    }
    assert client.post("/v1/compliance/mappings", headers=headers, json=data).status_code == 409
    assert (
        client.post(
            f"/v1/compliance/requirements/{requirement}/approve", headers=headers
        ).status_code
        == 200
    )
    mapping = client.post("/v1/compliance/mappings", headers=headers, json=data).json()["id"]
    proof = client.post(
        "/v1/compliance/evidence",
        headers=headers,
        json={
            "mapping_id": mapping,
            "description": "Sample test evidence",
            "reference": "demo://audit/1",
        },
    ).json()["id"]
    assessment = {
        "mapping_id": mapping,
        "evidence_id": proof,
        "status": "PASS",
        "risk": 20,
        "rationale": "Observed MFA records",
        "remediation": "Review access quarterly",
    }
    assert (
        client.post("/v1/compliance/assessments", headers=headers, json=assessment).status_code
        == 409
    )
    assert (
        client.post(f"/v1/compliance/evidence/{proof}/verify", headers=headers).status_code == 200
    )
    assert (
        client.post("/v1/compliance/assessments", headers=headers, json=assessment).status_code
        == 201
    )


def test_model_governance_and_alert_triage(signed_in):
    client, headers, _ = signed_in
    model = next(item for item in client.get("/v1/models").json() if item["status"] == "CANDIDATE")
    path = f"/v1/models/{model['id']}/review"
    data = {
        "status": "APPROVED",
        "limitations": "Synthetic data only",
        "mitigations": "Analyst review",
    }
    assert client.post(path, headers=headers, json=data).status_code == 200
    assert client.post(path, headers=headers, json=data).status_code == 409
    assert client.get("/v1/governance/assessments").json()[0]["status"] == "APPROVED"
    item = client.get("/v1/alerts").json()[0]
    assert client.post(f"/v1/alerts/{item['id']}/acknowledge", headers=headers).json()[
        "acknowledged"
    ]
    assert "alert.acknowledge" in {row["action"] for row in client.get("/v1/audit").json()}


def test_cross_tenant_reference_is_never_resolved(signed_in):
    client, headers, _ = signed_in
    with Session(database(settings().database_url)) as db, db.begin():
        external = add(db, s.organizations, name="Other synthetic workspace")
        role = db.scalar(select(s.roles.c.id).where(s.roles.c.name == "VIEWER"))
        user = add(
            db,
            s.users,
            org_id=external,
            email="another@example.invalid",
            password_hash="disabled-for-test",
            role_id=role,
            active=False,
        )
    response = client.patch(
        f"/v1/administration/users/{user}", headers=headers, json={"active": True}
    )
    assert response.status_code == 404


def test_record_then_score_a_pseudonymous_transaction(signed_in):
    client, headers, org = signed_in
    with Session(database(settings().database_url)) as db:
        row = (
            db.execute(select(s.transactions).where(s.transactions.c.org_id == org).limit(1))
            .mappings()
            .one()
        )
    body = {key: str(row[key]) for key in ("account_id", "beneficiary_id", "device_id", "ip_id")}
    body.update(
        id=str(uuid4()),
        amount_minor=row["amount_minor"],
        currency="INR",
        features=row["features"],
        occurred_at=utcnow().isoformat(),
    )
    path = "/v1/fraud/transactions"
    assert client.post(path, headers=headers, json=body).status_code == 201
    assert client.post(path, headers=headers, json=body).status_code == 409
    score = client.post(f"{path}/{body['id']}/score", headers=headers)
    assert score.status_code == 200
    assert score.json()["transaction_id"] == body["id"]
