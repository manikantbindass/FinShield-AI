"""Initial tenant-scoped financial risk schema.

Revision ID: 0001
"""

from alembic import op

from apps.api.schema_v1 import metadata

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    metadata.create_all(bind, checkfirst=False)


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
