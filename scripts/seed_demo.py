from datetime import date
from getpass import getpass
from pathlib import Path
from sys import stdin

from argon2 import Type, extract_parameters
from argon2.exceptions import InvalidHashError
from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.auth import ROLE_GRANTS
from apps.api.compliance_schema import add_control
from apps.api.config import settings
from apps.api.cyber_schema import AssetType, assets
from apps.api.db import add, audit, database, utcnow
from apps.api.passwords import hasher
from apps.api.regulatory_change_schema import control_systems, systems
from ml.datasets.synthetic import identity, records
from scripts.seed_demo_history import seed_history
from services.compliance_engine.retrieval import ingest
from services.fraud_engine.scoring import FraudFeatures, score_fraud
from services.risk_engine.cyber import CyberSignals, score_event
from services.risk_engine.persistence import persist_score

DEMO_SEED = 417
SAMPLE_DOCUMENT = (
    Path(__file__).resolve().parents[1]
    / "regulatory"
    / "documents"
    / "synthetic-payment-controls.txt"
)


def sync_roles(db):
    roles = dict(db.execute(select(s.roles.c.name, s.roles.c.id)).all())
    permissions = dict(db.execute(select(s.permissions.c.name, s.permissions.c.id)).all())
    current = set(
        db.execute(
            select(
                s.role_permissions.c.role_id,
                s.role_permissions.c.permission_id,
            )
        ).all()
    )
    for name in sorted(set().union(*ROLE_GRANTS.values())):
        if name not in permissions:
            permissions[name] = add(db, s.permissions, name=name)
    for role, grants in ROLE_GRANTS.items():
        if role not in roles:
            roles[role] = add(db, s.roles, name=role)
        for grant in sorted(grants):
            pair = roles[role], permissions[grant]
            if pair not in current:
                add(db, s.role_permissions, role_id=pair[0], permission_id=pair[1])
    return roles


def seed_system_inventory(db, org_id, auth_control, log_control):
    gateway = add(db, systems, org_id=org_id, name="Payment Gateway")
    mobile = add(db, systems, org_id=org_id, name="Mobile Banking")
    db.execute(
        control_systems.insert(),
        [
            {"org_id": org_id, "control_id": control, "system_id": system}
            for control, system in (
                (auth_control, gateway),
                (auth_control, mobile),
                (log_control, gateway),
            )
        ],
    )


def seed_cyber_assets(db, org_id):
    names = {
        AssetType.API: "Payments API",
        AssetType.SERVER: "Clearing server",
        AssetType.DATABASE: "Core ledger database",
        AssetType.PAYMENT_GATEWAY: "Payment Gateway",
        AssetType.MOBILE_APPLICATION: "Mobile Banking",
        AssetType.INTERNET_BANKING: "Internet Banking",
        AssetType.IDENTITY_PROVIDER: "Staff identity provider",
        AssetType.CLOUD_SERVICE: "Statement archive",
        AssetType.KUBERNETES_CLUSTER: "Banking services cluster",
        AssetType.THIRD_PARTY_SERVICE: "Settlement partner",
    }
    known = dict(
        db.execute(
            select(func.lower(systems.c.name), systems.c.id).where(systems.c.org_id == org_id)
        ).all()
    )
    registered = set(db.scalars(select(assets.c.id).where(assets.c.org_id == org_id)))
    for kind, name in names.items():
        identifier = known.get(name.lower()) or add(db, systems, org_id=org_id, name=name)
        if identifier not in registered:
            add(db, assets, id=identifier, org_id=org_id, asset_type=kind)


def seed(db, email, password_hash, customers=160, count=1440, *, at=None):
    org_id = identity(DEMO_SEED, "org")
    at = at or utcnow()
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(41701)"))
    if db.scalar(select(s.organizations.c.id).where(s.organizations.c.id == org_id)):
        seed_cyber_assets(db, org_id)
        seed_history(db, org_id, DEMO_SEED, at)
        return org_id
    roles = sync_roles(db)
    add(db, s.organizations, id=org_id, name="Synthetic Banking Workspace")
    actor = add(
        db,
        s.users,
        org_id=org_id,
        email=email.lower(),
        password_hash=password_hash,
        role_id=roles["SUPER_ADMIN"],
    )
    for name, row in records(customers, count, 0.13, DEMO_SEED, at):
        db.execute(insert(s.metadata.tables[name]), row)
        if name == "transactions":
            result = score_fraud(FraudFeatures.model_validate(row["features"]))
            persist_score(db, org_id, "fraud", row["id"], result)
        elif name == "cyber_events":
            result = score_event(CyberSignals.model_validate(row["signals"]))
            persist_score(db, org_id, "cyber", row["id"], result)
    document, _ = ingest(
        db,
        org_id,
        SAMPLE_DOCUMENT.read_bytes(),
        "text/plain",
        title="Synthetic payment security standard",
        publisher="FinShield AI",
        source_url="https://example.invalid/finshield/synthetic-payment-controls",
        published_on=date(2026, 1, 1),
        synthetic=True,
    )
    passage = db.scalar(
        select(s.chunks.c.id)
        .where(s.chunks.c.regulation_id == document)
        .order_by(s.chunks.c.position)
        .limit(1)
    )
    requirement = add(
        db,
        s.requirements,
        org_id=org_id,
        chunk_id=passage,
        review_state="APPROVED",
        statement="Require MFA for privileged users of payment systems.",
    )
    control = add_control(
        db,
        org_id=org_id,
        code="AUTH-001",
        title="Privileged access MFA",
        description="Verify a second authentication factor for payment administrators.",
        requirement="Strong authentication for privileged and high-risk payment workflows.",
        implementation_guidance="Require MFA for privileged access and step-up approval for high-risk payments.",
        evidence_required="MFA configuration, enrollment export, and a privileged workflow test.",
        risk_if_missing="HIGH",
        owner="Identity and Access Management",
        status="ACTIVE",
    )
    logging_control = add_control(
        db,
        org_id=org_id,
        code="LOG-001",
        title="Authentication audit trail",
        description="Collect authentication events for privileged payment workflows.",
        requirement="Trace privileged authentication and approvals.",
        implementation_guidance="Send successful and failed privileged sign-ins to the audit collector.",
        evidence_required="Collector configuration and redacted sample authentication events.",
        risk_if_missing="HIGH",
        owner="Security Operations",
        status="DRAFT",
    )
    seed_system_inventory(db, org_id, control, logging_control)
    seed_cyber_assets(db, org_id)
    mapping = add(
        db,
        s.control_mappings,
        org_id=org_id,
        requirement_id=requirement,
        control_id=control,
        rationale="MFA enrollment demonstrates the control.",
    )
    proof = add(
        db,
        s.evidence,
        org_id=org_id,
        mapping_id=mapping,
        description="Synthetic MFA configuration covers standard privileged accounts.",
        reference="demo://evidence/mfa-configuration",
        verified=True,
    )
    add(
        db,
        s.compliance_assessments,
        org_id=org_id,
        assessor_id=actor,
        mapping_id=mapping,
        evidence_id=proof,
        status="PARTIAL",
        risk=61,
        rationale="Emergency accounts lack evidence.",
        remediation="Expand MFA coverage to identified privileged and high-risk workflows.",
    )
    model = add(db, s.models, org_id=org_id, name="FinShield fraud benchmark")
    add(
        db,
        s.model_versions,
        org_id=org_id,
        model_id=model,
        version="baseline-rules-v1",
        status="CANDIDATE",
        metrics={},
        card={
            "kind": "weighted rules",
            "training_data": "none",
            "limitation": "Rule weights are illustrative.",
        },
    )
    audit(db, org_id, actor, "demo.seed")
    seed_history(db, org_id, DEMO_SEED, at)
    return org_id


def main():
    config = settings()
    if not config.demo_mode:
        raise SystemExit("Set DEMO_MODE=true to seed the synthetic workspace")
    if config.demo_admin_password_hash:
        password_hash = config.demo_admin_password_hash.get_secret_value()
        try:
            kind = extract_parameters(password_hash).type
        except InvalidHashError:
            kind = None
        if kind != Type.ID:
            raise SystemExit("DEMO_ADMIN_PASSWORD_HASH must be an Argon2id hash")
    else:
        if not stdin.isatty():
            raise SystemExit("Supply DEMO_ADMIN_PASSWORD_HASH or run the seed interactively")
        password = getpass("New local demo password: ")
        if not 14 <= len(password) <= 256:
            raise SystemExit("Use a password of 14 to 256 characters")
        password_hash = hasher.hash(password)
    with Session(database(config.database_url)) as db, db.begin():
        seed(db, config.demo_admin_email, password_hash)
    print("Synthetic workspace initialized")


if __name__ == "__main__":
    main()
