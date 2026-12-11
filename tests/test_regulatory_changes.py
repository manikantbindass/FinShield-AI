from base64 import b64encode
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.config import settings
from apps.api.db import add, database
from services.compliance_engine.retrieval import ingest

DOCUMENTS = "/v1/regulatory/documents"
CHANGES = "/v1/regulatory/changes"
REVISION = (
    Path(__file__).resolve().parents[1]
    / "regulatory/documents/synthetic-payment-controls-revision.txt"
).read_bytes()


def upload(client, headers, data, **options):
    return client.post(
        DOCUMENTS,
        headers=headers,
        json={
            "source_url": "https://example.invalid/change-fixture",
            "synthetic": True,
            "media": "text/plain",
            "content_base64": b64encode(data).decode(),
            **options,
        },
    )


def test_upload_detects_mfa_change_and_traces_only_linked_systems(signed_in):
    client, headers, _ = signed_in
    baseline = client.get(DOCUMENTS).json()[0]
    assert client.get(f"{CHANGES}/{baseline['id']}").json()["status"] == "BASELINE"
    response = upload(client, headers, REVISION)
    assert response.status_code == 201, response.text
    edition = response.json()["id"]
    report = client.get(f"{CHANGES}/{edition}").json()
    assert report["previous_edition"]["id"] == baseline["id"]
    assert report["new_edition"]["id"] == edition
    assert report["comparison_basis"] == "AUTOMATIC"
    assert report["status"] == "CHANGED"
    assert report["severity"] == "HIGH"
    assert report["obligation_change_count"] == 1
    change = next(item for item in report["changes"] if item["obligation_change"])
    assert change["type"] == "MODIFIED"
    assert "must use multi-factor authentication" in change["before"]["text"]
    assert "must use phishing-resistant multi-factor authentication" in change["after"]["text"]
    for document_id, side in ((baseline["id"], "before"), (edition, "after")):
        source = change[side]
        passages = client.get(f"{DOCUMENTS}/{document_id}/passages").json()
        assert any(
            row["id"] == source["chunk_id"] and source["text"] in row["content"] for row in passages
        )
    (requirement,) = report["affected_requirements"]
    assert requirement["change_number"] == change["number"]
    assert [row["code"] for row in report["affected_controls"]] == ["AUTH-001"]
    assert [(row["name"], row["control_codes"]) for row in report["affected_systems"]] == [
        ("Mobile Banking", ["AUTH-001"]),
        ("Payment Gateway", ["AUTH-001"]),
    ]
    assert report["recommended_actions"]
    assert upload(client, headers, REVISION).json() == {"id": edition, "chunks_added": 0}
    assert [row["id"] for row in client.get(CHANGES).json()].count(edition) == 1
    unchanged = upload(client, headers, b"\xef\xbb\xbf" + REVISION, published_on="2026-03-01")
    assert unchanged.status_code == 201, unchanged.text
    report = client.get(f"{CHANGES}/{unchanged.json()['id']}").json()
    assert report["status"] == "UNCHANGED" and report["severity"] == "NONE"
    assert report["previous_edition"]["id"] == edition


def test_ambiguous_predecessor_and_explicit_revision_link(signed_in):
    client, headers, _ = signed_in
    common = {"title": "Synthetic retention fixture", "publisher": "FinShield AI"}
    candidates = [
        upload(client, headers, text, published_on="2025-01-01", **common).json()["id"]
        for text in (
            b"Banks must retain settlement receipts for 90 days.",
            b"Operators must verify signatures.",
        )
    ]
    revised = (
        b"Banks may retain settlement receipts for 30 days. "
        b"Operators may not disable receipt verification."
    )
    response = upload(client, headers, revised, published_on="2025-02-01", **common)
    assert response.status_code == 201, response.text
    edition = response.json()["id"]
    report = client.get(f"{CHANGES}/{edition}").json()
    assert report["status"] == "BASELINE" and report["comparison_basis"] == "AMBIGUOUS"
    corrected = upload(client, headers, revised, previous_regulation_id=candidates[0])
    assert corrected.status_code == 201, corrected.text
    assert corrected.json() == {"id": edition, "chunks_added": 0}
    report = client.get(f"{CHANGES}/{edition}").json()
    assert report["previous_edition"]["id"] == candidates[0]
    assert report["comparison_basis"] == "EXPLICIT"
    assert report["severity"] == "HIGH"
    assert {diff["type"] for diff in report["changes"] if diff["obligation_change"]} == {
        "MODIFIED",
        "ADDED",
    }
    assert report["affected_controls"] == report["affected_systems"] == []
    assert upload(client, headers, revised, previous_regulation_id=candidates[1]).status_code == 422


def test_change_reports_and_system_bindings_are_tenant_scoped(signed_in):
    client, headers, _ = signed_in
    with Session(database(settings().database_url)) as db, db.begin():
        org = add(db, s.organizations, name="Foreign regulatory workspace")
        foreign, _ = ingest(
            db,
            org,
            b"Banks must retain settlement receipts for 15 days.",
            "text/plain",
            title="Foreign fixture",
            publisher="FinShield AI",
            source_url="https://example.invalid/foreign",
            published_on=date(2025, 1, 1),
            synthetic=True,
        )
    assert client.get(f"{CHANGES}/{foreign}").status_code == 404
    rejected = upload(client, headers, REVISION, previous_regulation_id=str(foreign))
    assert rejected.status_code == 422
    assert all(row["published_on"] != "2026-02-01" for row in client.get(DOCUMENTS).json())
    catalog = client.get("/v1/compliance").json()
    auth = next(control for control in catalog["controls"] if control["control_id"] == "AUTH-001")
    assert (
        client.post(
            "/v1/compliance/systems", headers=headers, json={"name": "payment gateway"}
        ).status_code
        == 409
    )
    response = client.post("/v1/compliance/systems", headers=headers, json={"name": "Settlements"})
    assert response.status_code == 201, response.text
    link = {"control_id": auth["id"], "system_id": response.json()["id"]}
    assert (
        client.post("/v1/compliance/control-systems", headers=headers, json=link).status_code == 201
    )
    assert (
        client.post("/v1/compliance/control-systems", headers=headers, json=link).status_code == 409
    )
    imported = upload(client, headers, REVISION)
    report = client.get(f"{CHANGES}/{imported.json()['id']}").json()
    assert "Settlements" in {system["name"] for system in report["affected_systems"]}
