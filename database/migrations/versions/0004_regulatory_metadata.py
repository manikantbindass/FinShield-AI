"""Store classification and source identifiers for indexed regulatory documents."""

from alembic import op

from apps.api.regulatory_schema_v1 import metadata

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
