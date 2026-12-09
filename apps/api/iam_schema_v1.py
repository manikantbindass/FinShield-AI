import sqlalchemy as sa

from apps.api import schema_v1 as base

metadata = sa.MetaData(naming_convention=base.metadata.naming_convention)

login_state = sa.Table(
    "iam_login_state",
    metadata,
    sa.Column(
        "user_id", sa.Uuid, sa.ForeignKey(base.users.c.id, ondelete="CASCADE"), primary_key=True
    ),
    sa.Column("failed_attempts", sa.Integer, nullable=False),
    sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("locked_until", sa.DateTime(timezone=True)),
    sa.CheckConstraint("failed_attempts > 0", name="positive_attempt_count"),
)

session_assurance = sa.Table(
    "iam_session_assurance",
    metadata,
    sa.Column(
        "session_id",
        sa.Uuid,
        sa.ForeignKey(base.sessions.c.id, ondelete="CASCADE"),
        primary_key=True,
    ),
    sa.Column("level", sa.String(16), nullable=False),
    sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("level IN ('PASSWORD', 'MFA')", name="valid_level"),
)
