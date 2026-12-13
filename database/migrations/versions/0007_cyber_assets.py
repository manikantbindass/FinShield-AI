"""Link cyber assets to the system inventory and retain scored assessment history."""

from alembic import op

from apps.api.cyber_schema import metadata

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
