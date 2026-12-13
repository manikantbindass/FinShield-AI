from secrets import token_urlsafe

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.config import settings
from apps.api.cyber_schema import AssetType, assets
from apps.api.db import add, database
from apps.api.regulatory_change_schema import systems
from conftest import login
from services.risk_engine import nvd
from services.risk_engine.asset_risk import FACTORS, AssetRiskInputs, score_asset

ASSETS = "/v1/cyber/assets"
SIGNALS = {
    "asset_criticality": 90,
    "exploitability": 60,
    "exposure": 70,
    "patch_age_days": 45,
    "incident_history": 2,
    "dependency_risk": 40,
    "business_impact": 90,
    "evidence_reference": "Synthetic review fixture",
}


def test_score_contributions_and_caps():
    values = {key: 0 for key, *_ in FACTORS}
    assert score_asset(AssetRiskInputs(**values))["risk_score"] == 0
    for key, _, weight, cap in FACTORS:
        signal = AssetRiskInputs(**{**values, key: cap})
        result = score_asset(signal)
        assert result["risk_score"] == weight
        assert result["factors"][0]["key"] == key
    full = {key: cap for key, _, _, cap in FACTORS}
    full.update(patch_age_days=1000, incident_history=500)
    result = score_asset(AssetRiskInputs(**full))
    assert result["risk_score"] == 100
    assert result["risk_level"] == "CRITICAL"


def test_register_and_assess_assets(signed_in):
    client, headers, _ = signed_in
    inventory = client.get(ASSETS).json()
    assert {item["asset_type"] for item in inventory} == set(AssetType)
    assert all(item["risk_score"] is None for item in inventory)
    system = client.post(
        "/v1/compliance/systems", headers=headers, json={"name": "Risk API"}
    ).json()
    asset = {"name": "Risk API", "asset_type": "API"}
    assert client.post(ASSETS, headers=headers, json=asset).json()["id"] == system["id"]
    assert client.post(ASSETS, headers=headers, json=asset).status_code == 409
    assert (
        client.post(ASSETS, headers=headers, json={**asset, "name": "Transfer API"}).status_code
        == 201
    )
    path = f"{ASSETS}/{system['id']}/assessments"
    body = {**SIGNALS, "vulnerability_severity": 5}
    for invalid in (
        SIGNALS,
        {**body, "evidence_reference": " "},
        {**body, "exposure": 101},
        {**body, "incident_history": -1},
        {**body, "vulnerability_severity": 10.1},
        {**body, "cve_id": "CVE-2019-1010218"},
    ):
        assert client.post(path, headers=headers, json=invalid).status_code == 422
    first = client.post(path, headers=headers, json=body)
    assert first.status_code == 201, first.text
    assert first.json()["risk_score"] == 62
    assert first.json()["risk_level"] == "HIGH"
    assert first.json()["nvd"] is None
    second = client.post(path, headers=headers, json={**body, "patch_age_days": 0}).json()
    assert second["risk_score"] == 57
    assert second["risk_level"] == "MEDIUM"
    assert client.get(path).json() == [second, first.json()]
    assert client.get(ASSETS).json()[0]["risk_score"] == 57
    assert {"cyber.asset.assess", "cyber.asset.register"} <= {
        entry["action"] for entry in client.get("/v1/audit").json()
    }


def test_nvd_verification_and_failures(signed_in, monkeypatch):
    client, headers, _ = signed_in
    identifier = client.get(ASSETS).json()[0]["id"]
    path = f"{ASSETS}/{identifier}/assessments"
    # Numeric subset of the NVD documentation example, retrieved from the official CVE API.
    cve = "CVE-2019-1010218"
    metric = {
        "source": "nvd@nist.gov",
        "type": "Primary",
        "cvssData": {"version": "3.1", "baseScore": 7.5},
    }
    record = {"id": cve, "vulnStatus": "Modified", "metrics": {"cvssMetricV31": [metric]}}
    payload = {"vulnerabilities": [{"cve": record}]}

    def fetch(url, **kwargs):
        assert url == nvd.NVD_ENDPOINT and kwargs["params"] == {"cveIds": cve}
        assert kwargs["follow_redirects"] is False
        return httpx.Response(200, json=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(nvd.httpx, "get", fetch)
    body = {**SIGNALS, "cve_id": cve}
    result = client.post(path, headers=headers, json=body)
    assert result.status_code == 201, result.text
    saved = result.json()
    assert saved["nvd"]["url"] == f"https://nvd.nist.gov/vuln/detail/{cve}"
    assert saved["nvd"]["base_score"] == 7.5 and saved["risk_score"] == 67
    assert saved["factors"][0]["contribution"] == 15
    for invalid in (
        {"vulnerabilities": []},
        {"vulnerabilities": [{"cve": {**record, "vulnStatus": "Rejected"}}]},
        {"vulnerabilities": [{"cve": {**record, "id": "mismatch"}}]},
        {"vulnerabilities": [{"cve": {**record, "metrics": {}}}]},
    ):
        payload = invalid
        assert client.post(path, headers=headers, json=body).status_code == 422

    def unavailable(*args, **kwargs):
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(nvd.httpx, "get", unavailable)
    assert client.post(path, headers=headers, json=body).status_code == 503
    assert client.get(path).json() == [saved]


def test_asset_permissions_and_org_isolation(signed_in):
    client, headers, _ = signed_in
    with Session(database(settings().database_url)) as db, db.begin():
        org = add(db, s.organizations, name="Other cyber workspace")
        identifier = add(db, systems, org_id=org, name="External service")
        add(db, assets, id=identifier, org_id=org, asset_type="API")
    path = f"{ASSETS}/{identifier}/assessments"
    assert str(identifier) not in {asset["id"] for asset in client.get(ASSETS).json()}
    assert client.get(path).status_code == 404
    body = {**SIGNALS, "vulnerability_severity": 0}
    assert client.post(path, headers=headers, json=body).status_code == 404
    password = token_urlsafe(24)
    email = "viewer-cyber@example.invalid"
    assert (
        client.post(
            "/v1/administration/users",
            headers=headers,
            json={"email": email, "password": password, "role": "VIEWER"},
        ).status_code
        == 201
    )
    with TestClient(client.app) as viewer:
        viewer_headers = login(viewer, email, password)
        assert viewer.get(ASSETS).status_code == 403
        assert viewer.post(path, headers=viewer_headers, json=body).status_code == 403
