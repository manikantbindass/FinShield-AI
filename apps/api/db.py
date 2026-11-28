from datetime import UTC, datetime
from functools import lru_cache
from uuid import UUID

from sqlalchemy import create_engine, event, insert
from sqlalchemy.orm import Session

from apps.api import schema_v1 as schema
from apps.api.config import settings


def utcnow():
    return datetime.now(UTC)


def aware(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


@lru_cache
def database(url: str):
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def sqlite_constraints(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    return engine


def session():
    with Session(database(settings().database_url)) as db:
        yield db


def add(db: Session, table, **data) -> UUID:
    return db.execute(insert(table).values(**data).returning(table.c.id)).scalar_one()


def audit(
    db: Session,
    org_id: UUID,
    actor_id: UUID | None,
    action: str,
    subject_id: UUID | None = None,
    outcome: str = "SUCCESS",
    **details,
):
    add(
        db,
        schema.audit_logs,
        org_id=org_id,
        actor_id=actor_id,
        action=action,
        subject_id=subject_id,
        outcome=outcome,
        details=details,
    )
