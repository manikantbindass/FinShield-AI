"""Add control library profiles and preserve existing control mappings."""

import sqlalchemy as sa
from alembic import op

from apps.api import schema_v1 as s
from apps.api.compliance_schema import control_profiles, metadata

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    metadata.create_all(connection, checkfirst=False)
    mapping = s.control_mappings
    requirement = s.requirements
    objective = (
        sa.select(requirement.c.statement)
        .join(mapping, mapping.c.requirement_id == requirement.c.id)
        .where(
            mapping.c.control_id == s.controls.c.id,
            mapping.c.org_id == s.controls.c.org_id,
            requirement.c.org_id == s.controls.c.org_id,
            requirement.c.review_state == "APPROVED",
            sa.func.length(sa.func.trim(requirement.c.statement)) > 0,
        )
        .order_by(mapping.c.created_at, mapping.c.id)
        .limit(1)
        .scalar_subquery()
    )
    connection.execute(
        control_profiles.insert().from_select(
            list(control_profiles.c.keys()),
            sa.select(
                s.controls.c.id,
                s.controls.c.org_id,
                sa.func.coalesce(objective, "Define the control requirement."),
                sa.literal("Record approved implementation guidance."),
                sa.literal("Identify acceptable evidence."),
                sa.literal("UNRATED"),
                sa.literal("Unassigned"),
                sa.literal("NEEDS_REVIEW"),
            ),
        )
    )


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
