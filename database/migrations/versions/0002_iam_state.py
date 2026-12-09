"""Track durable sign-in lockouts and session assurance.

Revision ID: 0002
"""

from alembic import op

from apps.api.iam_schema_v1 import metadata

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
