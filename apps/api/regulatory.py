import base64
import binascii
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, HttpUrl
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.analytics import mapping_rows, one
from apps.api.auth import Principal, require
from apps.api.config import settings
from apps.api.db import audit, session
from apps.api.regulatory_schema_v1 import DocumentKind, document_metadata
from apps.api.request_models import StrictInput
from services.compliance_engine.retrieval import answer, ingest
from services.document_engine.parsing import requirement_candidates

router = APIRouter(tags=["regulatory intelligence"])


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
