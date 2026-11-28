from uuid import uuid4

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

metadata = sa.MetaData(
    naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)
UUID = sa.Uuid
EMBEDDING_DIM = 384


def field(name, kind, nullable=False, **kwargs):
    return sa.Column(name, kind, nullable=nullable, **kwargs)


def ref(name, table, nullable=False):
    return sa.Column(name, UUID, sa.ForeignKey(f"{table}.id"), nullable=nullable, index=True)


def tenant_ref(name, table, nullable=False):
    return field(name, UUID, nullable=nullable, index=True), sa.ForeignKeyConstraint(
        ["org_id", name], [f"{table}.org_id", f"{table}.id"]
    )


def table(name, *columns, tenant=True):
    scope = (
        [
            ref("org_id", "organizations"),
            sa.UniqueConstraint("org_id", "id"),
        ]
        if tenant
        else []
    )
    return sa.Table(
        name,
        metadata,
        sa.Column("id", UUID, primary_key=True, default=uuid4),
        *scope,
        field("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        *columns,
    )


organizations = table("organizations", field("name", sa.String(120), unique=True), tenant=False)
roles = table("roles", field("name", sa.String(32), unique=True), tenant=False)
permissions = table("permissions", field("name", sa.String(48), unique=True), tenant=False)
role_permissions = table(
    "role_permissions",
    ref("role_id", "roles"),
    ref("permission_id", "permissions"),
    sa.UniqueConstraint("role_id", "permission_id"),
    tenant=False,
)
users = table(
    "users",
    field("email", sa.String(254), unique=True),
    field("password_hash", sa.Text),
    ref("role_id", "roles"),
    field("active", sa.Boolean, server_default=sa.true()),
    field("mfa_required", sa.Boolean, server_default=sa.false()),
)
sessions = table(
    "sessions",
    *tenant_ref("user_id", "users"),
    field("token_hash", sa.String(64), unique=True),
    field("csrf_hash", sa.String(64)),
    field("expires_at", sa.DateTime(timezone=True), index=True),
)
customers = table("customers", field("name", sa.String(120)), field("segment", sa.String(24)))
accounts = table(
    "accounts",
    *tenant_ref("customer_id", "customers"),
    field("label", sa.String(48)),
    sa.UniqueConstraint("org_id", "label"),
)
devices = table("devices", field("label", sa.String(48)), sa.UniqueConstraint("org_id", "label"))
ip_addresses = table(
    "ip_addresses",
    field("address", sa.String(45)),
    sa.UniqueConstraint("org_id", "address"),
)
merchants = table("merchants", field("name", sa.String(100)))
beneficiaries = table(
    "beneficiaries",
    *tenant_ref("account_id", "accounts"),
    field("label", sa.String(48)),
)
transactions = table(
    "transactions",
    *tenant_ref("account_id", "accounts"),
    *tenant_ref("beneficiary_id", "beneficiaries"),
    *tenant_ref("device_id", "devices"),
    *tenant_ref("ip_id", "ip_addresses"),
    *tenant_ref("merchant_id", "merchants", True),
    field("amount_minor", sa.BigInteger),
    field("currency", sa.String(3)),
    field("occurred_at", sa.DateTime(timezone=True), index=True),
    field("features", sa.JSON),
    field("synthetic_scenario", sa.String(48), nullable=True),
    sa.CheckConstraint("amount_minor > 0", name="positive_amount"),
)
sa.Index("ix_transactions_org_occurred", transactions.c.org_id, transactions.c.occurred_at)
cyber_events = table(
    "cyber_events",
    *tenant_ref("account_id", "accounts"),
    *tenant_ref("device_id", "devices"),
    *tenant_ref("ip_id", "ip_addresses"),
    field("kind", sa.String(32)),
    field("occurred_at", sa.DateTime(timezone=True), index=True),
    field("signals", sa.JSON),
)
risk_scores = table(
    "risk_scores",
    *tenant_ref("transaction_id", "transactions", True),
    *tenant_ref("event_id", "cyber_events", True),
    field("domain", sa.String(24)),
    field("score", sa.Integer),
    field("level", sa.String(16)),
    field("method", sa.String(80)),
    field("confidence", sa.Float, nullable=True),
    sa.CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
    sa.CheckConstraint("confidence IS NULL OR confidence BETWEEN 0 AND 1", name="confidence_range"),
    sa.CheckConstraint(
        "(transaction_id IS NOT NULL AND event_id IS NULL AND domain = 'fraud') OR "
        "(transaction_id IS NULL AND event_id IS NOT NULL AND domain = 'cyber')",
        name="score_subject",
    ),
    sa.UniqueConstraint("org_id", "transaction_id"),
    sa.UniqueConstraint("org_id", "event_id"),
)
risk_factors = table(
    "risk_factors",
    *tenant_ref("score_id", "risk_scores"),
    field("label", sa.String(160)),
    field("contribution", sa.Float),
)
incidents = table(
    "incidents",
    *tenant_ref("score_id", "risk_scores"),
    field("title", sa.String(160)),
    field("severity", sa.String(16)),
    field("state", sa.String(16), server_default="OPEN"),
    sa.CheckConstraint("state IN ('OPEN','REVIEWING','CLOSED')", name="incident_state"),
)
alerts = table(
    "alerts",
    *tenant_ref("incident_id", "incidents"),
    field("message", sa.String(200)),
    field("acknowledged", sa.Boolean, server_default=sa.false()),
)
investigations = table(
    "investigations",
    *tenant_ref("incident_id", "incidents"),
    *tenant_ref("author_id", "users"),
    field("report", sa.JSON),
    field("review_state", sa.String(20), server_default="PENDING"),
    field("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    *tenant_ref("reviewer_id", "users", True),
    sa.CheckConstraint("review_state IN ('PENDING','APPROVED','REJECTED')", name="review_state"),
)
audit_logs = table(
    "audit_logs",
    *tenant_ref("actor_id", "users", True),
    field("action", sa.String(64)),
    field("subject_id", UUID, nullable=True),
    field("outcome", sa.String(24)),
    field("details", sa.JSON),
)
sa.Index("ix_audit_org_created", audit_logs.c.org_id, audit_logs.c.created_at)
regulations = table(
    "regulations",
    field("title", sa.String(200)),
    field("publisher", sa.String(120)),
    field("source_url", sa.Text),
    field("published_on", sa.Date),
    field("sha256", sa.String(64)),
    field("synthetic", sa.Boolean),
    sa.UniqueConstraint("org_id", "sha256"),
)
chunks = table(
    "regulatory_chunks",
    *tenant_ref("regulation_id", "regulations"),
    field("position", sa.Integer),
    field("page", sa.Integer, nullable=True),
    field("content", sa.Text),
    field("embedding", Vector(EMBEDDING_DIM).with_variant(sa.JSON, "sqlite")),
    sa.UniqueConstraint("regulation_id", "position"),
)
sa.Index(
    "ix_regulatory_chunk_embedding",
    chunks.c.embedding,
    postgresql_using="hnsw",
    postgresql_ops={"embedding": "vector_cosine_ops"},
).ddl_if(dialect="postgresql")
requirements = table(
    "requirements",
    *tenant_ref("chunk_id", "regulatory_chunks"),
    field("statement", sa.Text),
    field("review_state", sa.String(20), server_default="DRAFT"),
)
controls = table(
    "controls",
    field("code", sa.String(32)),
    field("title", sa.String(160)),
    field("description", sa.Text),
    sa.UniqueConstraint("org_id", "code"),
)
control_mappings = table(
    "control_mappings",
    *tenant_ref("requirement_id", "requirements"),
    *tenant_ref("control_id", "controls"),
    field("rationale", sa.Text),
    sa.UniqueConstraint("requirement_id", "control_id"),
)
evidence = table(
    "evidence",
    *tenant_ref("mapping_id", "control_mappings"),
    field("description", sa.Text),
    field("reference", sa.String(512)),
    field("verified", sa.Boolean, server_default=sa.false()),
)
compliance_assessments = table(
    "compliance_assessments",
    *tenant_ref("evidence_id", "evidence", True),
    *tenant_ref("mapping_id", "control_mappings"),
    *tenant_ref("assessor_id", "users"),
    field("status", sa.String(20)),
    field("risk", sa.Integer),
    field("rationale", sa.Text),
    field("remediation", sa.Text),
    sa.CheckConstraint("risk BETWEEN 0 AND 100", name="risk_range"),
    sa.CheckConstraint("status IN ('PASS','PARTIAL','FAIL')", name="assessment_status"),
)
models = table("models", field("name", sa.String(100)), sa.UniqueConstraint("org_id", "name"))
model_versions = table(
    "model_versions",
    *tenant_ref("model_id", "models"),
    field("version", sa.String(100)),
    field("status", sa.String(20)),
    field("metrics", sa.JSON),
    field("card", sa.JSON),
    sa.UniqueConstraint("model_id", "version"),
)
model_predictions = table(
    "model_predictions",
    *tenant_ref("version_id", "model_versions"),
    *tenant_ref("score_id", "risk_scores"),
    field("probability", sa.Float),
    sa.CheckConstraint("probability BETWEEN 0 AND 1", name="probability_range"),
)
ai_risk_assessments = table(
    "ai_risk_assessments",
    *tenant_ref("version_id", "model_versions"),
    *tenant_ref("reviewer_id", "users"),
    field("status", sa.String(24)),
    field("limitations", sa.Text),
    field("mitigations", sa.Text),
)
