from uuid import uuid4

import sqlalchemy as sa

from apps.api import schema_v1 as s

metadata = sa.MetaData(naming_convention=s.metadata.naming_convention)
systems = sa.Table(
    "compliance_systems",
    metadata,
    sa.Column("id", sa.Uuid, primary_key=True, default=uuid4),
    sa.Column("org_id", sa.Uuid, sa.ForeignKey(s.organizations.c.id), nullable=False),
    sa.Column("name", sa.String(120), nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
    sa.UniqueConstraint("org_id", "id"),
    sa.CheckConstraint("length(trim(name)) > 0", name="name"),
)
sa.Index(
    "uq_compliance_systems_org_name", systems.c.org_id, sa.func.lower(systems.c.name), unique=True
)
control_systems = sa.Table(
    "control_systems",
    metadata,
    sa.Column("org_id", sa.Uuid, primary_key=True),
    sa.Column("control_id", sa.Uuid, primary_key=True),
    sa.Column("system_id", sa.Uuid, primary_key=True),
    sa.ForeignKeyConstraint(
        ["org_id", "control_id"], [s.controls.c.org_id, s.controls.c.id], ondelete="CASCADE"
    ),
    sa.ForeignKeyConstraint(
        ["org_id", "system_id"], [systems.c.org_id, systems.c.id], ondelete="CASCADE"
    ),
)
sa.Index("ix_control_systems_org_system", control_systems.c.org_id, control_systems.c.system_id)

change_reports = sa.Table(
    "regulatory_change_reports",
    metadata,
    sa.Column("org_id", sa.Uuid, nullable=False),
    sa.Column("regulation_id", sa.Uuid, primary_key=True),
    sa.Column("previous_regulation_id", sa.Uuid),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
    sa.Column("status", sa.String(16), nullable=False),
    sa.Column("severity", sa.String(10), nullable=False),
    sa.Column("report", sa.JSON, nullable=False),
    sa.ForeignKeyConstraint(
        ["org_id", "regulation_id"],
        [s.regulations.c.org_id, s.regulations.c.id],
        ondelete="CASCADE",
    ),
    sa.ForeignKeyConstraint(
        ["org_id", "previous_regulation_id"], [s.regulations.c.org_id, s.regulations.c.id]
    ),
    sa.CheckConstraint(
        "(status = 'BASELINE' AND previous_regulation_id IS NULL AND severity = 'NONE') "
        "OR (status = 'UNCHANGED' AND previous_regulation_id IS NOT NULL AND severity = 'NONE') "
        "OR (status = 'CHANGED' AND previous_regulation_id IS NOT NULL "
        "AND severity IN ('LOW','MEDIUM','HIGH','CRITICAL'))",
        name="status",
    ),
    sa.CheckConstraint("regulation_id <> previous_regulation_id", name="different_editions"),
)
sa.Index(
    "ix_regulatory_changes_org_recent",
    change_reports.c.org_id,
    change_reports.c.created_at.desc(),
    change_reports.c.regulation_id,
)
