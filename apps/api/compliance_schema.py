import sqlalchemy as sa

from apps.api import schema_v1 as s
from apps.api.db import add

CONTROL_STATUSES = ("DRAFT", "ACTIVE", "RETIRED", "NEEDS_REVIEW")
RISK_LEVELS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
PROFILE_FIELDS = (
    "requirement",
    "implementation_guidance",
    "evidence_required",
    "risk_if_missing",
    "owner",
    "status",
)

metadata = sa.MetaData(naming_convention=s.metadata.naming_convention)
control_profiles = sa.Table(
    "control_profiles",
    metadata,
    sa.Column("control_uuid", sa.Uuid, primary_key=True),
    sa.Column("org_id", sa.Uuid, nullable=False, index=True),
    sa.Column("requirement", sa.Text, nullable=False),
    sa.Column("implementation_guidance", sa.Text, nullable=False),
    sa.Column("evidence_required", sa.Text, nullable=False),
    sa.Column("risk_if_missing", sa.String(10), nullable=False),
    sa.Column("owner", sa.String(120), nullable=False),
    sa.Column("status", sa.String(20), nullable=False),
    sa.ForeignKeyConstraint(
        ["org_id", "control_uuid"], [s.controls.c.org_id, s.controls.c.id], ondelete="CASCADE"
    ),
    sa.CheckConstraint(
        "status IN (" + ", ".join(repr(value) for value in CONTROL_STATUSES) + ")", name="status"
    ),
    sa.CheckConstraint(
        "risk_if_missing IN ('LOW','MEDIUM','HIGH','CRITICAL') "
        "OR (risk_if_missing = 'UNRATED' AND status = 'NEEDS_REVIEW')",
        name="risk_if_missing",
    ),
    sa.CheckConstraint(
        "length(trim(requirement)) > 0 AND length(trim(implementation_guidance)) > 0 "
        "AND length(trim(evidence_required)) > 0 AND length(trim(owner)) > 0",
        name="required_fields",
    ),
)


def add_control(db, org_id, *, code, title, description, **profile):
    identifier = add(db, s.controls, org_id=org_id, code=code, title=title, description=description)
    db.execute(control_profiles.insert().values(control_uuid=identifier, org_id=org_id, **profile))
    return identifier
