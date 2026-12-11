from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AliasChoices, Field, field_validator
from sqlalchemy import and_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.analytics import mapping_rows, one
from apps.api.auth import Principal, require
from apps.api.compliance_schema import PROFILE_FIELDS, add_control, control_profiles
from apps.api.db import add, audit, session
from apps.api.regulatory_change_schema import control_systems, systems
from apps.api.request_models import StrictInput, Text
from services.fraud_engine.scoring import risk_level

router = APIRouter(tags=["compliance"])
ASSESSMENT_RESULTS = {
    "PASS": "COMPLIANT",
    "PARTIAL": "PARTIALLY_COMPLIANT",
    "FAIL": "NON_COMPLIANT",
}


class Requirement(StrictInput):
    chunk_id: UUID
    statement: Text


class ControlDetails(StrictInput):
    title: str = Field(min_length=3, max_length=160, validation_alias=AliasChoices("name", "title"))
    description: Text
    requirement: Text
    implementation_guidance: Text
    evidence_required: Text
    risk_if_missing: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    owner: Annotated[str, Field(min_length=2, max_length=120)]
    status: Literal["DRAFT", "ACTIVE", "RETIRED", "NEEDS_REVIEW"]


class Control(ControlDetails):
    code: str = Field(
        pattern=r"^[A-Z][A-Z0-9-]{2,31}$", validation_alias=AliasChoices("control_id", "code")
    )


class Mapping(StrictInput):
    requirement_id: UUID
    control_id: UUID
    rationale: Text


class System(StrictInput):
    name: Annotated[str, Field(min_length=2, max_length=120)]


class ControlSystem(StrictInput):
    control_id: UUID
    system_id: UUID


class Evidence(StrictInput):
    mapping_id: UUID
    description: Text
    reference: Annotated[str, Field(min_length=3, max_length=512)]


class Assessment(StrictInput):
    mapping_id: UUID
    evidence_id: UUID | None = None
    status: Literal["PASS", "PARTIAL", "FAIL"]
    risk: Annotated[int, Field(ge=0, le=100)]
    rationale: Text
    remediation: Text

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, status):
        return next((code for code, label in ASSESSMENT_RESULTS.items() if label == status), status)


def save(db, actor, table, action, **data):
    try:
        row = add(db, table, org_id=actor.org_id, **data)
        audit(db, actor.org_id, actor.id, action, row)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Record conflicts with an existing entry") from exc
    return {"id": row}


def library_query(org_id):
    control = s.controls
    profile = control_profiles
    return (
        select(
            control,
            control.c.code.label("control_id"),
            control.c.title.label("name"),
            *(profile.c[field] for field in PROFILE_FIELDS),
        )
        .join(
            profile,
            and_(profile.c.org_id == control.c.org_id, profile.c.control_uuid == control.c.id),
        )
        .where(control.c.org_id == org_id)
    )


def assessed(row):
    return {
        **row,
        "result": ASSESSMENT_RESULTS[row["status"]],
        "risk_level": risk_level(row["risk"]),
    }


@router.get("/compliance")
def catalog(actor: Principal = Depends(require("compliance:read")), db: Session = Depends(session)):
    def recent(table):
        return mapping_rows(
            db,
            select(table)
            .where(table.c.org_id == actor.org_id)
            .order_by(table.c.created_at.desc(), table.c.id)
            .limit(100),
        )

    mapping = s.control_mappings
    relationships = (
        select(
            mapping,
            s.requirements.c.statement.label("requirement_statement"),
            s.controls.c.code.label("control_code"),
            s.controls.c.title.label("control_name"),
        )
        .join(s.requirements, s.requirements.c.id == mapping.c.requirement_id)
        .join(s.controls, s.controls.c.id == mapping.c.control_id)
        .where(mapping.c.org_id == actor.org_id)
        .order_by(mapping.c.created_at.desc(), mapping.c.id.desc())
        .limit(100)
    )
    return {
        "requirements": recent(s.requirements),
        "controls": mapping_rows(db, library_query(actor.org_id).order_by(s.controls.c.code)),
        "mappings": mapping_rows(db, relationships),
        "evidence": recent(s.evidence),
        "assessments": [assessed(row) for row in recent(s.compliance_assessments)],
        "systems": mapping_rows(
            db, select(systems).where(systems.c.org_id == actor.org_id).order_by(systems.c.name)
        ),
        "control_systems": mapping_rows(
            db,
            select(
                control_systems.c.control_id,
                control_systems.c.system_id,
                s.controls.c.code.label("control_code"),
                systems.c.name.label("system_name"),
            )
            .join(s.controls, s.controls.c.id == control_systems.c.control_id)
            .join(systems, systems.c.id == control_systems.c.system_id)
            .where(control_systems.c.org_id == actor.org_id)
            .order_by(s.controls.c.code, systems.c.name),
        ),
    }


@router.get("/compliance/mappings/{identifier}")
def control_trace(
    identifier: UUID,
    actor: Principal = Depends(require("compliance:read")),
    db: Session = Depends(session),
):
    org = actor.org_id
    mapping = one(db, s.control_mappings, org, identifier)
    requirement = one(db, s.requirements, org, mapping["requirement_id"])
    passage = one(db, s.chunks, org, requirement["chunk_id"])
    regulation = one(db, s.regulations, org, passage["regulation_id"])
    control = (
        db.execute(library_query(org).where(s.controls.c.id == mapping["control_id"]))
        .mappings()
        .one()
    )
    proof = s.evidence
    assessment = s.compliance_assessments
    assessments = mapping_rows(
        db,
        select(
            assessment,
            proof.c.description.label("evidence_description"),
            proof.c.reference.label("evidence_reference"),
            proof.c.verified.label("evidence_verified"),
        )
        .outerjoin(proof, and_(proof.c.org_id == org, proof.c.id == assessment.c.evidence_id))
        .where(assessment.c.org_id == org, assessment.c.mapping_id == identifier)
        .order_by(assessment.c.created_at.desc(), assessment.c.id.desc())
        .limit(100),
    )
    return {
        "regulation": dict(regulation),
        "passage": {key: passage[key] for key in ("id", "page", "position", "content")},
        "requirement": dict(requirement),
        "control": dict(control),
        "mapping": dict(mapping),
        "evidence": mapping_rows(
            db,
            select(proof)
            .where(proof.c.org_id == org, proof.c.mapping_id == identifier)
            .order_by(proof.c.created_at.desc(), proof.c.id.desc())
            .limit(100),
        ),
        "assessments": [assessed(row) for row in assessments],
    }


@router.post("/compliance/requirements", status_code=201)
def create_requirement(
    body: Requirement,
    actor: Principal = Depends(require("compliance:write")),
    db: Session = Depends(session),
):
    one(db, s.chunks, actor.org_id, body.chunk_id)
    return save(db, actor, s.requirements, "requirement.draft", **body.model_dump())


@router.post("/compliance/requirements/{identifier}/approve")
def approve_requirement(
    identifier: UUID,
    actor: Principal = Depends(require("compliance:write")),
    db: Session = Depends(session),
):
    one(db, s.requirements, actor.org_id, identifier, lock=True)
    db.execute(
        update(s.requirements)
        .where(s.requirements.c.id == identifier)
        .values(review_state="APPROVED")
    )
    audit(db, actor.org_id, actor.id, "requirement.approve", identifier)
    db.commit()
    return {"review_state": "APPROVED"}


@router.post("/compliance/controls", status_code=201)
def create_control(
    body: Control,
    actor: Principal = Depends(require("compliance:write")),
    db: Session = Depends(session),
):
    try:
        identifier = add_control(db, actor.org_id, **body.model_dump())
        audit(db, actor.org_id, actor.id, "control.create", identifier)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Control code already exists") from exc
    return {"id": identifier}


@router.put("/compliance/controls/{identifier}")
def update_control(
    identifier: UUID,
    body: ControlDetails,
    actor: Principal = Depends(require("compliance:write")),
    db: Session = Depends(session),
):
    control = one(db, s.controls, actor.org_id, identifier, lock=True)
    db.execute(
        s.controls.update()
        .where(s.controls.c.id == identifier)
        .values(title=body.title, description=body.description)
    )
    db.execute(
        control_profiles.update()
        .where(
            control_profiles.c.control_uuid == identifier, control_profiles.c.org_id == actor.org_id
        )
        .values(**body.model_dump(include=set(PROFILE_FIELDS)))
    )
    audit(db, actor.org_id, actor.id, "control.update", identifier)
    db.commit()
    return {"id": identifier, "control_id": control["code"]}


@router.post("/compliance/mappings", status_code=201)
def create_mapping(
    body: Mapping,
    actor: Principal = Depends(require("compliance:write")),
    db: Session = Depends(session),
):
    row = one(db, s.requirements, actor.org_id, body.requirement_id)
    if row["review_state"] != "APPROVED":
        raise HTTPException(409, "Requirement must be approved before mapping")
    one(db, s.controls, actor.org_id, body.control_id)
    return save(db, actor, s.control_mappings, "control.map", **body.model_dump())


@router.post("/compliance/systems", status_code=201)
def register_system(
    body: System,
    actor: Principal = Depends(require("compliance:write")),
    db: Session = Depends(session),
):
    return save(db, actor, systems, "compliance.system.register", name=body.name)


@router.post("/compliance/control-systems", status_code=201)
def link_system(
    body: ControlSystem,
    actor: Principal = Depends(require("compliance:write")),
    db: Session = Depends(session),
):
    one(db, s.controls, actor.org_id, body.control_id)
    one(db, systems, actor.org_id, body.system_id)
    try:
        db.execute(control_systems.insert().values(org_id=actor.org_id, **body.model_dump()))
        audit(
            db,
            actor.org_id,
            actor.id,
            "compliance.system.link",
            body.control_id,
            system_id=str(body.system_id),
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "System is already linked to this control") from exc
    return body.model_dump()


@router.post("/compliance/evidence", status_code=201)
def create_evidence(
    body: Evidence,
    actor: Principal = Depends(require("compliance:write")),
    db: Session = Depends(session),
):
    one(db, s.control_mappings, actor.org_id, body.mapping_id)
    return save(db, actor, s.evidence, "evidence.add", **body.model_dump())


@router.post("/compliance/evidence/{identifier}/verify")
def verify_evidence(
    identifier: UUID,
    actor: Principal = Depends(require("compliance:write")),
    db: Session = Depends(session),
):
    one(db, s.evidence, actor.org_id, identifier, lock=True)
    db.execute(update(s.evidence).where(s.evidence.c.id == identifier).values(verified=True))
    audit(db, actor.org_id, actor.id, "evidence.verify", identifier)
    db.commit()
    return {"verified": True}


@router.post("/compliance/assessments", status_code=201)
def assess(
    body: Assessment,
    actor: Principal = Depends(require("compliance:write")),
    db: Session = Depends(session),
):
    one(db, s.control_mappings, actor.org_id, body.mapping_id)
    proof = one(db, s.evidence, actor.org_id, body.evidence_id) if body.evidence_id else None
    if proof and proof["mapping_id"] != body.mapping_id:
        raise HTTPException(409, "Evidence belongs to a different control mapping")
    if body.status == "PASS" and not (proof and proof["verified"]):
        raise HTTPException(409, "A passing assessment requires verified evidence")
    return save(
        db,
        actor,
        s.compliance_assessments,
        "compliance.assess",
        assessor_id=actor.id,
        **body.model_dump(),
    )
