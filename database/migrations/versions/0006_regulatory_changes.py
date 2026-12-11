"""Store regulatory edition comparisons and control-to-system links."""

from alembic import op

from apps.api.regulatory_change_schema import metadata

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
