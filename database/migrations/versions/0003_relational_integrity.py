"""Enforce relational invariants and index workspace queries.

Revision ID: 0003
"""

from alembic import op

from apps.api.schema_v3 import (
    ASSESSMENT_EVIDENCE_FK,
    ASSESSMENT_EVIDENCE_KEY,
    CHECKS,
    EVIDENCE_KEY,
    INDEXES,
    OLD_EVIDENCE_FK,
    PREDICTION_KEY,
    REPLACED_INDEXES,
)

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

EVIDENCE_UNIQUE = "uq_evidence_org_id_mapping_id_id"
PREDICTION_UNIQUE = "uq_model_predictions_org_id_version_id_score_id"


def upgrade():
    with op.batch_alter_table("evidence") as batch:
        batch.create_unique_constraint(op.f(EVIDENCE_UNIQUE), EVIDENCE_KEY)
    with op.batch_alter_table("model_predictions") as batch:
        batch.create_unique_constraint(op.f(PREDICTION_UNIQUE), PREDICTION_KEY)
    for name, checks in CHECKS.items():
        with op.batch_alter_table(name) as batch:
            for key, condition in checks.items():
                batch.create_check_constraint(op.f(f"ck_{name}_{key}"), condition)
            if name == "compliance_assessments":
                batch.drop_constraint(op.f(OLD_EVIDENCE_FK), type_="foreignkey")
                batch.create_foreign_key(
                    op.f(ASSESSMENT_EVIDENCE_FK),
                    "evidence",
                    ASSESSMENT_EVIDENCE_KEY,
                    EVIDENCE_KEY,
                )
    for index in INDEXES:
        index.create(op.get_bind())
    for index in REPLACED_INDEXES:
        op.drop_index(index.name, table_name=index.table.name)


def downgrade():
    for index in INDEXES:
        op.drop_index(index.name, table_name=index.table.name)
    for name, checks in CHECKS.items():
        with op.batch_alter_table(name) as batch:
            for key in checks:
                batch.drop_constraint(op.f(f"ck_{name}_{key}"), type_="check")
            if name == "compliance_assessments":
                batch.drop_constraint(op.f(ASSESSMENT_EVIDENCE_FK), type_="foreignkey")
                batch.create_foreign_key(
                    op.f(OLD_EVIDENCE_FK),
                    "evidence",
                    ("org_id", "evidence_id"),
                    ("org_id", "id"),
                )
    with op.batch_alter_table("model_predictions") as batch:
        batch.drop_constraint(op.f(PREDICTION_UNIQUE), type_="unique")
    with op.batch_alter_table("evidence") as batch:
        batch.drop_constraint(op.f(EVIDENCE_UNIQUE), type_="unique")
    for index in REPLACED_INDEXES:
        index.create(op.get_bind())
