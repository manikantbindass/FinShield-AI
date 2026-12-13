from pathlib import Path
from secrets import token_urlsafe

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.compliance_schema import control_profiles
from apps.api.config import settings
from apps.api.db import add, database, utcnow
from apps.api.passwords import hasher
from conftest import EMAIL
from scripts import seed_demo
from services.compliance_engine.retrieval import answer, embed
from services.document_engine.parsing import parse_document

ENTITIES = (
    s.users,
    s.roles,
    s.permissions,
    s.organizations,
    s.accounts,
    s.customers,
    s.transactions,
    s.devices,
    s.ip_addresses,
    s.beneficiaries,
    s.merchants,
    s.alerts,
    s.incidents,
    s.investigations,
    s.risk_scores,
    s.risk_factors,
    s.audit_logs,
    s.regulations,
    s.requirements,
    s.controls,
    s.evidence,
    s.compliance_assessments,
    s.models,
    s.model_versions,
    s.model_predictions,
    s.ai_risk_assessments,
)


def seed_legacy_document(db, org_id, data, media, **attributes):
    digest, passages = parse_document(data, media)
    identifier = add(db, s.regulations, org_id=org_id, sha256=digest, **attributes)
    db.execute(
        s.chunks.insert(),
        [
            {
                "org_id": org_id,
                "regulation_id": identifier,
                "position": position,
                "embedding": embed(passage["content"]),
                **passage,
            }
            for position, passage in enumerate(passages, 1)
        ],
    )
    return identifier, len(passages)


def seed_legacy_control(db, org_id, *, code, title, description, **_profile):
    return add(db, s.controls, org_id=org_id, code=code, title=title, description=description)


def test_upgrade_preserves_rows_and_reseeding_is_idempotent(deployment, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", deployment)
    monkeypatch.setenv("ENVIRONMENT", "test")
    settings.cache_clear()
    engine = database(deployment)
    migration = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    password_hash = hasher.hash(token_urlsafe(24))
    try:
        command.downgrade(migration, "base")
        command.upgrade(migration, "0002")
        with monkeypatch.context() as legacy, Session(engine) as db, db.begin():
            legacy.setattr(seed_demo, "seed_history", lambda *_: None)
            legacy.setattr(seed_demo, "ingest", seed_legacy_document)
            legacy.setattr(seed_demo, "add_control", seed_legacy_control)
            legacy.setattr(seed_demo, "seed_system_inventory", lambda *_: None)
            legacy.setattr(seed_demo, "seed_cyber_assets", lambda *_: None)
            org = seed_demo.seed(db, EMAIL, password_hash, customers=28, count=220)
            account = db.execute(select(s.users).where(s.users.c.email == EMAIL)).mappings().one()
            transfer = db.execute(select(s.transactions).limit(1)).mappings().one()
            assert db.scalar(select(func.count()).select_from(s.model_predictions)) == 0
        command.upgrade(migration, "head")
        assert "ix_transactions_org_occurred_id" in {
            index["name"] for index in inspect(engine).get_indexes("transactions")
        }
        with Session(engine) as db, db.begin():
            assert seed_demo.seed(db, EMAIL, password_hash) == org
            profiles = {
                row.code: row
                for row in db.execute(
                    select(s.controls.c.code, control_profiles).join(
                        control_profiles, control_profiles.c.control_uuid == s.controls.c.id
                    )
                )
            }
            assert (
                profiles["AUTH-001"].requirement
                == "Require MFA for privileged users of payment systems."
            )
            assert profiles["AUTH-001"].status == "NEEDS_REVIEW"
            assert profiles["LOG-001"].owner == "Unassigned"
            counts = [db.scalar(select(func.count()).select_from(table)) for table in ENTITIES]
            assert all(counts)
            assert seed_demo.seed(db, EMAIL, password_hash) == org
            assert [
                db.scalar(select(func.count()).select_from(table)) for table in ENTITIES
            ] == counts
            assert (
                db.execute(select(s.users).where(s.users.c.id == account["id"])).mappings().one()
                == account
            )
        command.downgrade(migration, "0002")
        assert "ix_transactions_org_occurred" in {
            index["name"] for index in inspect(engine).get_indexes("transactions")
        }
        command.upgrade(migration, "head")
        command.check(migration)
        with Session(engine) as db:
            assert (
                db.execute(select(s.transactions).where(s.transactions.c.id == transfer["id"]))
                .mappings()
                .one()
                == transfer
            )
            legacy_answer = answer(
                db,
                org,
                "What does the payment security standard say about privileged authentication?",
                settings(),
            )
            assert legacy_answer["sources"][0]["document_kind"] is None
            assert legacy_answer["sources"][0]["synthetic"] is True
    finally:
        engine.dispose()
        settings.cache_clear()


def test_database_rejects_inconsistent_workflow_records(workspace):
    _, org, _ = workspace
    with Session(database(settings().database_url)) as db, db.begin():
        transfer = db.scalar(select(s.transactions.c.id).limit(1))
        pending = (
            db.execute(select(s.investigations).where(s.investigations.c.review_state == "PENDING"))
            .mappings()
            .one()
        )
        assessment = db.execute(select(s.compliance_assessments)).mappings().one()
        requirement = db.scalar(select(s.requirements.c.id))
        control = add(db, s.controls, org_id=org, code="TEST-01", title="Test", description="Test")
        other_mapping = add(
            db,
            s.control_mappings,
            org_id=org,
            requirement_id=requirement,
            control_id=control,
            rationale="Separate mapping in the same tenant",
        )
        prediction = db.execute(select(s.model_predictions).limit(1)).mappings().one()
        foreign_org = add(db, s.organizations, name="Separate database test tenant")
        foreign_customer = add(
            db, s.customers, org_id=foreign_org, name="Synthetic", segment="RETAIL"
        )
        foreign_account = add(
            db, s.accounts, org_id=foreign_org, customer_id=foreign_customer, label="TEST-ACCOUNT"
        )
        cases = {
            "ck_transactions_currency_code": s.transactions.update()
            .where(s.transactions.c.id == transfer)
            .values(currency="123"),
            "fk_transactions_org_id_account_id_accounts": s.transactions.update()
            .where(s.transactions.c.id == transfer)
            .values(account_id=foreign_account),
            "ck_investigations_review_details": s.investigations.update()
            .where(s.investigations.c.id == pending["id"])
            .values(
                review_state="APPROVED", reviewer_id=pending["author_id"], reviewed_at=utcnow()
            ),
            "uq_investigations_pending_incident": s.investigations.insert().values(
                org_id=org,
                incident_id=pending["incident_id"],
                author_id=pending["author_id"],
                report={},
            ),
            "fk_compliance_assessments_evidence_mapping": s.compliance_assessments.update()
            .where(s.compliance_assessments.c.id == assessment["id"])
            .values(mapping_id=other_mapping),
            "ck_compliance_assessments_passing_evidence": s.compliance_assessments.update()
            .where(s.compliance_assessments.c.id == assessment["id"])
            .values(status="PASS", evidence_id=None),
            "uq_model_predictions_org_id_version_id_score_id": s.model_predictions.insert().values(
                org_id=org,
                version_id=prediction["version_id"],
                score_id=prediction["score_id"],
                probability=prediction["probability"],
            ),
        }
        for constraint, statement in cases.items():
            with pytest.raises(IntegrityError) as error, db.begin_nested():
                db.execute(statement)
            if db.get_bind().dialect.name == "postgresql":
                assert error.value.orig.diag.constraint_name == constraint
