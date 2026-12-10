from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from math import isfinite
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from services.fraud_engine.explanation import probability_shap

Signal = Annotated[FiniteFloat, Field(ge=0, le=1)]
SHAP_ARTIFACT_FORMAT = 2


class FraudFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    amount_ratio: Annotated[FiniteFloat, Field(ge=0, le=100)]
    frequency_hour: Annotated[int, Field(ge=0, le=10000)]
    account_age_days: Annotated[int, Field(ge=0, le=36500)]
    beneficiary_age_days: Annotated[int, Field(ge=0, le=36500)]
    device_age_days: Annotated[int, Field(ge=0, le=36500)]
    login_anomaly: Signal
    ip_anomaly: Signal
    time_anomaly: Signal
    location_anomaly: Signal
    velocity_ratio: Annotated[FiniteFloat, Field(ge=0, le=100)]
    historical_risk: Signal
    network_risk: Signal


FEATURES = tuple(FraudFeatures.model_fields)
LABELS = (
    "Unusual transaction amount",
    "Unusual hourly frequency",
    "Recently opened account",
    "New beneficiary",
    "New device",
    "Unusual login activity",
    "Unusual IP activity",
    "Unusual time of day",
    "Unusual geographic activity",
    "High transaction velocity",
    "Elevated historical risk",
    "Elevated network risk",
)
WEIGHTS = (15, 10, 5, 10, 10, 12, 7, 4, 9, 10, 5, 10)


def risk_level(score: int):
    if score >= 80:
        return "CRITICAL"
    if score >= 60:
        return "HIGH"
    if score >= 35:
        return "MEDIUM"
    return "LOW"


def signals(f: FraudFeatures):
    return (
        min(max(0, f.amount_ratio - 1) / 5, 1),
        min(f.frequency_hour / 15, 1),
        max(0, 30 - f.account_age_days) / 30,
        max(0, 14 - f.beneficiary_age_days) / 14,
        max(0, 10 - f.device_age_days) / 10,
        f.login_anomaly,
        f.ip_anomaly,
        f.time_anomaly,
        f.location_anomaly,
        min(max(0, f.velocity_ratio - 1) / 5, 1),
        f.historical_risk,
        f.network_risk,
    )


@lru_cache(maxsize=2)
def artifact_content(path):
    with Path(path).open("rb") as source:
        data = source.read(50_000_001)
    if len(data) > 50_000_000:
        raise ValueError("Fraud model artifact exceeds the supported size")
    return sha256(data).hexdigest(), data


@lru_cache(maxsize=2)
def load_model(path, digest):
    import joblib

    actual, data = artifact_content(path)
    if actual != digest:
        raise ValueError("Fraud model artifact hash mismatch")
    artifact = joblib.load(BytesIO(data))
    if not isinstance(artifact, dict) or tuple(artifact.get("features", ())) != FEATURES:
        raise ValueError("Fraud model feature contract mismatch")
    if artifact.get("format_version", 1) not in {1, SHAP_ARTIFACT_FORMAT}:
        raise ValueError("Fraud model format version is unsupported")
    if (
        not isinstance(artifact.get("version"), str)
        or not callable(getattr(artifact.get("model"), "predict_proba", None))
        or len(artifact.get("baseline", ())) != len(FEATURES)
        or not all(isfinite(value) for value in artifact["baseline"])
    ):
        raise ValueError("Fraud model artifact is incomplete")
    return artifact


def explain_legacy_model(model, values, predicted, baseline):
    # Feature replacement works for all benchmark models. Effects are not additive.
    effects = []
    for index, label in enumerate(LABELS):
        alternative = values.copy()
        alternative[index] = baseline[index]
        effect = (predicted - float(model.predict_proba([alternative])[0][1])) * 100
        if isfinite(effect) and effect > 0.1:
            effects.append((label, effect))
    return effects


def score_fraud(features: FraudFeatures, artifact: dict | None = None):
    if artifact is not None:
        values = [getattr(features, name) for name in FEATURES]
        model = artifact["model"]
        probability = float(model.predict_proba([values])[0][1])
        if not isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("Fraud model probability is invalid")
        score = round(probability * 100)
        if artifact.get("format_version") == SHAP_ARTIFACT_FORMAT:
            explained = probability_shap(model, [values], artifact["baseline"])
            contributions = zip(LABELS, explained.values[0] * 100, strict=True)
        else:
            contributions = explain_legacy_model(model, values, probability, artifact["baseline"])
        method = artifact["version"]
    else:
        contributions = list(
            zip(
                LABELS,
                (
                    a * b
                    for a, b in zip(
                        signals(features),
                        WEIGHTS,
                        strict=True,
                    )
                ),
                strict=True,
            )
        )
        score = min(100, round(sum(value for _, value in contributions)))
        probability = None
        method = "weighted-rules-v1"
    ranked = sorted(
        ((label, value) for label, value in contributions if isfinite(value) and value >= 1),
        key=lambda item: (-item[1], item[0]),
    )
    factors = [
        {"label": label, "contribution": round(float(value), 2)} for label, value in ranked[:5]
    ]
    return {
        "risk_score": score,
        "risk_level": risk_level(score),
        "confidence": probability,
        "method": method,
        "reasons": [row["label"] for row in factors],
        "factors": factors,
    }
