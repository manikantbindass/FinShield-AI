"""Schema additions owned by Alembic revision 0003."""

import sqlalchemy as sa

from apps.api import schema_v1 as base

CHECKS = {
    "transactions": {
        "currency_code": "length(currency) = 3 AND substr(currency, 1, 1) BETWEEN 'A' AND 'Z' "
        "AND substr(currency, 2, 1) BETWEEN 'A' AND 'Z' "
        "AND substr(currency, 3, 1) BETWEEN 'A' AND 'Z'",
    },
    "cyber_events": {
        "telemetry_kind": "kind IN ('LOGIN', 'PAYMENT_AUTH', 'ENDPOINT', 'PRIVILEGE_CHANGE')",
    },
    "risk_scores": {"risk_level": "level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')"},
    "risk_factors": {"contribution_range": "contribution > 0 AND contribution <= 100"},
    "incidents": {"severity": "severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')"},
    "investigations": {
        "review_details": "(review_state = 'PENDING' AND reviewer_id IS NULL AND reviewed_at IS NULL) "
        "OR (review_state IN ('APPROVED', 'REJECTED') AND reviewer_id IS NOT NULL "
        "AND reviewed_at IS NOT NULL AND reviewer_id <> author_id)",
    },
    "requirements": {"review_state": "review_state IN ('DRAFT', 'APPROVED')"},
    "compliance_assessments": {"passing_evidence": "status <> 'PASS' OR evidence_id IS NOT NULL"},
    "model_versions": {
        "lifecycle_status": "status IN ('CANDIDATE', 'APPROVED', 'REJECTED', 'RETIRED')",
    },
    "ai_risk_assessments": {
        "review_status": "status IN ('APPROVED', 'REJECTED', 'RETIRED')",
    },
}
EVIDENCE_KEY = ("org_id", "mapping_id", "id")
ASSESSMENT_EVIDENCE_KEY = ("org_id", "mapping_id", "evidence_id")
OLD_EVIDENCE_FK = "fk_compliance_assessments_org_id_evidence_id_evidence"
ASSESSMENT_EVIDENCE_FK = "fk_compliance_assessments_evidence_mapping"
PREDICTION_KEY = ("org_id", "version_id", "score_id")

metadata = sa.MetaData(naming_convention=base.metadata.naming_convention)
for original in base.metadata.sorted_tables:
    original.to_metadata(metadata)
tables = metadata.tables
for index in tables["regulatory_chunks"].indexes:
    if index.dialect_options["postgresql"].get("using") == "hnsw":
        index.ddl_if(dialect="postgresql")

for name, checks in CHECKS.items():
    for key, condition in checks.items():
        tables[name].append_constraint(sa.CheckConstraint(condition, name=key))

tables["evidence"].append_constraint(sa.UniqueConstraint(*EVIDENCE_KEY))
tables["model_predictions"].append_constraint(sa.UniqueConstraint(*PREDICTION_KEY))
assessments = tables["compliance_assessments"]
old_evidence_ref = next(
    fk for fk in assessments.foreign_key_constraints if fk.name == OLD_EVIDENCE_FK
)
assessments.constraints.remove(old_evidence_ref)
for element in old_evidence_ref.elements:
    element.parent.foreign_keys.remove(element)
    assessments.foreign_keys.remove(element)
assessments.append_constraint(
    sa.ForeignKeyConstraint(
        ASSESSMENT_EVIDENCE_KEY,
        [f"evidence.{column}" for column in EVIDENCE_KEY],
        name=ASSESSMENT_EVIDENCE_FK,
    )
)

REPLACED_INDEXES = tuple(
    index
    for table, name in (
        ("transactions", "ix_transactions_org_occurred"),
        ("audit_logs", "ix_audit_org_created"),
    )
    for index in tables[table].indexes
    if index.name == name
)
for index in REPLACED_INDEXES:
    index.table.indexes.remove(index)

transactions = tables["transactions"].c
cyber_events = tables["cyber_events"].c
risk_factors = tables["risk_factors"].c
investigations = tables["investigations"].c
alerts = tables["alerts"].c
assessment_columns = assessments.c
pending_review = investigations.review_state == "PENDING"


def recent_index(name):
    columns = tables[name].c
    return sa.Index(f"ix_{name}_org_recent", columns.org_id, columns.created_at.desc(), columns.id)


INDEXES = (
    sa.Index(
        "ix_transactions_org_occurred_id",
        transactions.org_id,
        transactions.occurred_at.desc(),
        transactions.id.desc(),
    ),
    sa.Index(
        "ix_transactions_org_account_occurred",
        transactions.org_id,
        transactions.account_id,
        transactions.occurred_at.desc(),
    ),
    sa.Index(
        "ix_transactions_org_beneficiary_occurred",
        transactions.org_id,
        transactions.beneficiary_id,
        transactions.occurred_at.desc(),
    ),
    sa.Index(
        "ix_cyber_events_org_occurred_id",
        cyber_events.org_id,
        cyber_events.occurred_at.desc(),
        cyber_events.id,
    ),
    sa.Index(
        "ix_risk_factors_org_score_contribution",
        risk_factors.org_id,
        risk_factors.score_id,
        risk_factors.contribution.desc(),
    ),
    sa.Index(
        "uq_investigations_pending_incident",
        investigations.org_id,
        investigations.incident_id,
        unique=True,
        postgresql_where=pending_review,
        sqlite_where=pending_review,
    ),
    sa.Index(
        "ix_alerts_org_acknowledged_created",
        alerts.org_id,
        alerts.acknowledged,
        alerts.created_at.desc(),
        alerts.id,
    ),
    sa.Index(
        "ix_compliance_assessments_org_mapping_latest",
        assessment_columns.org_id,
        assessment_columns.mapping_id,
        assessment_columns.created_at.desc(),
        assessment_columns.id.desc(),
    ),
    *(
        recent_index(name)
        for name in (
            "incidents",
            "investigations",
            "audit_logs",
            "regulations",
            "model_versions",
            "ai_risk_assessments",
        )
    ),
)
