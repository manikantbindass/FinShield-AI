from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api import analytics
from apps.api import schema_v1 as s
from apps.api.config import settings
from apps.api.db import add, database, utcnow
from services.fraud_engine.explanation import probability_shap
from services.fraud_engine.scoring import FEATURES, LABELS, artifact_content, load_model


def test_approved_pipeline_scores_and_persists_shap(signed_in, tmp_path, monkeypatch):
    np = pytest.importorskip("numpy")
    pytest.importorskip("shap")
    pytest.importorskip("xgboost")

    from ml.pipelines.train import dataset, train

    client, headers, org = signed_in
    path = tmp_path / "fraud.joblib"
    report = train(path, observations=500)
    for split in ("validation", "held_out"):
        assert set(report["metrics"][split]) == {
            "logistic",
            "random_forest",
            "xgboost",
            "isolation_forest",
        }
        assert report["metrics"][split]["isolation_forest"]["brier_score"] is None
    assert set(report["metrics"]["winner_sample_mean_abs_shap_pp"]) == set(FEATURES)

    artifact_path = str(path)
    digest, _ = artifact_content(artifact_path)
    assert digest == report["sha256"]
    artifact = load_model(artifact_path, digest)
    rows, _ = dataset(184, 500)
    probabilities = artifact["model"].predict_proba(rows)[:, 1]
    row = rows[int(np.argmax(probabilities))]
    explained = probability_shap(artifact["model"], [row], artifact["baseline"])
    expected_probability = float(probabilities.max())
    assert float(explained.base_values[0] + explained.values[0].sum()) == pytest.approx(
        expected_probability
    )
    expected_factors = sorted(
        (
            (label, float(value) * 100)
            for label, value in zip(LABELS, explained.values[0], strict=True)
            if value >= 0.01
        ),
        key=lambda item: (-item[1], item[0]),
    )[:5]
    assert expected_factors

    with Session(database(settings().database_url)) as db, db.begin():
        transfer = (
            db.execute(select(s.transactions).where(s.transactions.c.org_id == org).limit(1))
            .mappings()
            .one()
        )
        model_id = db.scalar(select(s.models.c.id).where(s.models.c.org_id == org))
        version_id = add(
            db,
            s.model_versions,
            org_id=org,
            model_id=model_id,
            version=report["version"],
            status="CANDIDATE",
            metrics=report["metrics"],
            card={**report["card"], "sha256": digest},
        )
    identifier = uuid4()
    data = {
        key: str(transfer[key]) for key in ("account_id", "beneficiary_id", "device_id", "ip_id")
    }
    data.update(
        id=str(identifier),
        amount_minor=transfer["amount_minor"],
        currency="INR",
        features=dict(zip(FEATURES, row.tolist(), strict=True)),
        occurred_at=utcnow().isoformat(),
    )
    monkeypatch.setenv("MODEL_PATH", artifact_path)
    settings.cache_clear()
    assert client.post("/v1/fraud/transactions", headers=headers, json=data).status_code == 201
    score_url = f"/v1/fraud/transactions/{identifier}/score"
    with monkeypatch.context() as guard:

        def forbidden_loader(*_):
            pytest.fail("A candidate artifact must never be loaded by the API")

        guard.setattr(analytics, "load_model", forbidden_loader)
        assert client.post(score_url, headers=headers).status_code == 409
    response = client.post(
        f"/v1/models/{version_id}/review",
        headers=headers,
        json={"status": "APPROVED", "limitations": "Synthetic data", "mitigations": "Human review"},
    )
    assert response.status_code == 200
    response = client.post(score_url, headers=headers)
    assert response.status_code == 200, response.text
    scored = response.json()
    assert scored["transaction_id"] == str(identifier)
    assert scored["confidence"] == pytest.approx(expected_probability)
    assert scored["risk_score"] == round(expected_probability * 100)
    assert scored["method"] == report["version"]
    assert scored["reasons"] == [factor["label"] for factor in scored["factors"]]
    assert {
        factor["label"]: factor["contribution"] for factor in scored["factors"]
    } == pytest.approx({label: round(value, 2) for label, value in expected_factors})
    assert client.post(score_url, headers=headers).json() == scored
    with Session(database(settings().database_url)) as db:
        prediction = db.execute(
            select(s.model_predictions.c.version_id, s.model_predictions.c.probability)
            .join(s.risk_scores, s.risk_scores.c.id == s.model_predictions.c.score_id)
            .where(s.risk_scores.c.transaction_id == identifier)
        ).one()
    assert prediction.version_id == version_id
    assert prediction.probability == pytest.approx(expected_probability)
