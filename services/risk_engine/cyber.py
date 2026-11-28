from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from services.fraud_engine.scoring import risk_level


class CyberSignals(BaseModel):
    model_config = ConfigDict(extra="forbid")
    failed_logins: Annotated[int, Field(ge=0, le=10000)]
    new_device: bool
    unusual_location: bool
    credential_alert: bool
    privilege_change: bool
    endpoint_signal: Literal["NONE", "LOW", "HIGH"] = "NONE"


def score_event(event: CyberSignals):
    weights = {
        "Repeated authentication failures": min(event.failed_logins * 4, 28),
        "Unrecognized device": 12 if event.new_device else 0,
        "Unusual login geography": 15 if event.unusual_location else 0,
        "Credential exposure signal": 35 if event.credential_alert else 0,
        "Privilege change": 18 if event.privilege_change else 0,
        "Endpoint protection signal": {"NONE": 0, "LOW": 8, "HIGH": 25}[event.endpoint_signal],
    }
    score = min(100, sum(weights.values()))
    factors = [
        {"label": label, "contribution": value}
        for label, value in sorted(weights.items(), key=lambda item: -item[1])
        if value
    ]
    return {
        "risk_score": score,
        "risk_level": risk_level(score),
        "method": "cyber-rules-v1",
        "confidence": None,
        "reasons": [item["label"] for item in factors],
        "factors": factors,
    }
