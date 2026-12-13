from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api.analytics import mapping_rows, one
from apps.api.auth import Principal, require
from apps.api.cyber_schema import AssetType, assessments, assets
from apps.api.db import add, audit, session, utcnow
from apps.api.regulatory_change_schema import systems
from apps.api.request_models import StrictInput
from services.risk_engine.asset_risk import AssetRiskInputs, AssetSignals, Severity, score_asset
from services.risk_engine.nvd import CVE_PATTERN, UnverifiedSeverity, lookup_severity

router = APIRouter(prefix="/cyber/assets", tags=["cyber assets"])


class Asset(StrictInput):
    name: str = Field(min_length=2, max_length=120)
    asset_type: AssetType


class Assessment(AssetSignals):
    evidence_reference: str = Field(min_length=3, max_length=256)
    cve_id: str | None = Field(default=None, pattern=CVE_PATTERN)
    vulnerability_severity: Severity | None = None

    @model_validator(mode="after")
    def severity_source(self):
        if (self.cve_id is None) == (self.vulnerability_severity is None):
            raise ValueError("Supply either a CVE ID or an internal severity rating.")
        return self


@router.get("")
def inventory(actor: Principal = Depends(require("cyber:read")), db: Session = Depends(session)):
    latest = (
        select(assessments.c.id)
        .where(assessments.c.org_id == actor.org_id, assessments.c.asset_id == assets.c.id)
        .order_by(assessments.c.created_at.desc(), assessments.c.id.desc())
        .correlate(assets)
        .limit(1)
        .scalar_subquery()
    )
    return mapping_rows(
        db,
        select(
            assets.c.id,
            assets.c.asset_type,
            systems.c.name,
            assessments.c.risk_score,
            assessments.c.risk_level,
            assessments.c.created_at.label("assessed_at"),
        )
        .select_from(assets)
        .join(systems, systems.c.id == assets.c.id)
        .outerjoin(assessments, assessments.c.id == latest)
        .where(assets.c.org_id == actor.org_id)
        .order_by(assessments.c.risk_score.desc().nulls_last(), systems.c.name),
    )


@router.post("", status_code=201)
def register(
    body: Asset,
    actor: Principal = Depends(require("cyber:score")),
    db: Session = Depends(session),
):
    identifier = db.scalar(
        select(systems.c.id).where(
            systems.c.org_id == actor.org_id, func.lower(systems.c.name) == func.lower(body.name)
        )
    )
    try:
        if identifier is None:
            identifier = add(db, systems, org_id=actor.org_id, name=body.name)
        add(db, assets, id=identifier, org_id=actor.org_id, asset_type=body.asset_type)
        audit(db, actor.org_id, actor.id, "cyber.asset.register", identifier)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Asset name already registered or concurrently created.") from exc
    return {"id": identifier}


@router.get("/{asset_id}/assessments")
def history(
    asset_id: UUID,
    actor: Principal = Depends(require("cyber:read")),
    db: Session = Depends(session),
):
    one(db, assets, actor.org_id, asset_id)
    return mapping_rows(
        db,
        select(assessments)
        .where(assessments.c.org_id == actor.org_id, assessments.c.asset_id == asset_id)
        .order_by(assessments.c.created_at.desc(), assessments.c.id.desc())
        .limit(100),
    )


@router.post("/{asset_id}/assessments", status_code=201)
def assess(
    asset_id: UUID,
    body: Assessment,
    actor: Principal = Depends(require("cyber:score")),
    db: Session = Depends(session),
):
    one(db, assets, actor.org_id, asset_id)
    nvd = None
    if body.cve_id:
        try:
            nvd = lookup_severity(body.cve_id)
        except UnverifiedSeverity as exc:
            raise HTTPException(422, str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(503, "NVD lookup unavailable. Retry the assessment later.") from exc
    inputs = AssetRiskInputs(
        **body.model_dump(include=set(AssetSignals.model_fields)),
        vulnerability_severity=nvd["base_score"] if nvd else body.vulnerability_severity,
    )
    result = score_asset(inputs)
    identifier = add(
        db,
        assessments,
        asset_id=asset_id,
        org_id=actor.org_id,
        assessor_id=actor.id,
        created_at=utcnow(),
        evidence_reference=body.evidence_reference,
        nvd=nvd,
        **result,
    )
    audit(
        db,
        actor.org_id,
        actor.id,
        "cyber.asset.assess",
        identifier,
        asset_id=str(asset_id),
        risk_score=result["risk_score"],
        source="NVD" if nvd else "INTERNAL",
    )
    response = dict(one(db, assessments, actor.org_id, identifier))
    db.commit()
    return response
