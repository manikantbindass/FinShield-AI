from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from services.fraud_engine.scoring import risk_level

Rating = Annotated[int, Field(strict=True, ge=0, le=100)]
Severity = Annotated[float, Field(strict=True, ge=0, le=10, allow_inf_nan=False, multiple_of=0.1)]


class AssetSignals(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    asset_criticality: Rating
    exploitability: Rating
    exposure: Rating
    patch_age_days: int = Field(strict=True, ge=0, le=36500)
    incident_history: int = Field(strict=True, ge=0, le=1000000)
    dependency_risk: Rating
    business_impact: Rating


class AssetRiskInputs(AssetSignals):
    vulnerability_severity: Severity


# Weights are points out of 100. Caps define when a factor reaches its full weight.
FACTORS = (
    ("asset_criticality", "Asset criticality", 15, 100),
    ("vulnerability_severity", "Vulnerability severity", 20, 10),
    ("exploitability", "Exploitability", 15, 100),
    ("exposure", "Exposure", 10, 100),
    ("patch_age_days", "Patch age in days", 10, 90),
    ("incident_history", "Incidents in 12 months", 10, 5),
    ("dependency_risk", "Dependency risk", 10, 100),
    ("business_impact", "Business impact", 10, 100),
)


def score_asset(inputs: AssetRiskInputs):
    factors = []
    for key, label, weight, cap in FACTORS:
        value = getattr(inputs, key)
        factors.append(
            {
                "key": key,
                "label": label,
                "value": value,
                "cap": cap,
                "weight": weight,
                "contribution": round(weight * min(value, cap) / cap, 2),
            }
        )
    factors.sort(key=lambda factor: -factor["contribution"])
    total = round(sum(factor["contribution"] for factor in factors), 2)
    score = int(total + 0.5)
    return {
        "method": "asset-risk-v1",
        "risk_score": score,
        "risk_level": risk_level(score),
        "factors": factors,
    }
