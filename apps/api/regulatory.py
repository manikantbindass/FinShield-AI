import base64
import binascii
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, HttpUrl
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.analytics import mapping_rows, one
from apps.api.auth import Principal, require
from apps.api.config import settings
from apps.api.db import add, audit, session
from apps.api.regulatory_schema_v1 import DocumentKind, document_metadata
from services.compliance_engine.retrieval import answer, ingest
from services.document_engine.parsing import requirement_candidates

router = APIRouter(tags=["regulatory intelligence"])
Text = Annotated[str, Field(min_length=3, max_length=2000)]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Document(StrictInput):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    publisher: str | None = Field(default=None, min_length=3, max_length=120)
    source_url: HttpUrl
    published_on: date | None = None
    synthetic: bool
    document_kind: DocumentKind | None = None
    document_number: str | None = Field(default=None, min_length=1, max_length=120)
    media: Literal["text/plain", "text/html", "application/pdf"]
    content_base64: str = Field(min_length=4, max_length=2_000_000)


class Question(StrictInput):
    question: Annotated[str, Field(min_length=3, max_length=500)]
    use_provider: bool = False
    document_kind: DocumentKind | None = None
    regulation_id: UUID | None = None


class Requirement(StrictInput):
    chunk_id: UUID
    statement: Text


class Control(StrictInput):
    code: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9-]{2,31}$")]
    title: Annotated[str, Field(min_length=3, max_length=160)]
    description: Text


class Mapping(StrictInput):
    requirement_id: UUID
    control_id: UUID
    rationale: Text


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


def save(db, actor, table, action, **data):
    try:
        row = add(db, table, org_id=actor.org_id, **data)
        audit(db, actor.org_id, actor.id, action, row)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Record conflicts with an existing entry") from exc
    return {"id": row}


@router.get("/regulatory/documents")
def documents(
    actor: Principal = Depends(require("regulatory:read")), db: Session = Depends(session)
):
    return mapping_rows(
        db,
        select(
            s.regulations,
            document_metadata.c.document_kind,
            document_metadata.c.document_number,
            document_metadata.c.media_type,
        )
        .outerjoin(document_metadata, document_metadata.c.regulation_id == s.regulations.c.id)
        .where(s.regulations.c.org_id == actor.org_id)
        .order_by(s.regulations.c.created_at.desc(), s.regulations.c.id)
        .limit(100),
    )


@router.get("/regulatory/documents/{identifier}/passages")
def passages(
    identifier: UUID,
    actor: Principal = Depends(require("regulatory:read")),
    db: Session = Depends(session),
):
    one(db, s.regulations, actor.org_id, identifier)
    return mapping_rows(
        db,
        select(s.chunks.c.id, s.chunks.c.page, s.chunks.c.position, s.chunks.c.content)
        .where(s.chunks.c.org_id == actor.org_id, s.chunks.c.regulation_id == identifier)
        .order_by(s.chunks.c.position)
        .limit(500),
    )


@router.get("/regulatory/documents/{identifier}/requirement-candidates")
def extraction(
    identifier: UUID,
    actor: Principal = Depends(require("regulatory:read")),
    db: Session = Depends(session),
):
    return requirement_candidates(passages(identifier, actor, db))


@router.post("/regulatory/documents", status_code=201)
def index(
    body: Document,
    actor: Principal = Depends(require("regulatory:write")),
    db: Session = Depends(session),
):
    if body.source_url.scheme != "https" or body.source_url.username or body.source_url.password:
        raise HTTPException(422, "Source must be an HTTPS URL without credentials")
    try:
        data = base64.b64decode(body.content_base64, validate=True)
        identifier, count = ingest(
            db,
            actor.org_id,
            data,
            body.media,
            title=body.title,
            publisher=body.publisher,
            source_url=str(body.source_url),
            published_on=body.published_on,
            synthetic=body.synthetic,
            document_kind=body.document_kind,
            document_number=body.document_number,
        )
        if count:
            audit(db, actor.org_id, actor.id, "regulation.index", identifier, chunks=count)
        db.commit()
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Document was already indexed by a concurrent request") from exc
    return {"id": identifier, "chunks_added": count}


@router.post("/regulatory/query")
def query(
    body: Question,
    actor: Principal = Depends(require("regulatory:read")),
    db: Session = Depends(session),
):
    response = answer(
        db,
        actor.org_id,
        body.question,
        settings(),
        use_provider=body.use_provider,
        document_kind=body.document_kind,
        regulation_id=body.regulation_id,
    )
    audit(
        db,
        actor.org_id,
        actor.id,
        "regulation.query",
        sources=len(response["sources"]),
        provider_requested=body.use_provider,
    )
    db.commit()
    return response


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

    return {
        "requirements": recent(s.requirements),
        "controls": recent(s.controls),
        "mappings": recent(s.control_mappings),
        "evidence": recent(s.evidence),
        "assessments": recent(s.compliance_assessments),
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
    return save(db, actor, s.controls, "control.create", **body.model_dump())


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
