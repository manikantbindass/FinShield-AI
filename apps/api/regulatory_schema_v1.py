from enum import StrEnum

import sqlalchemy as sa

from apps.api.schema_v1 import metadata as workspace_metadata
from apps.api.schema_v1 import regulations


class DocumentKind(StrEnum):
    RBI_CIRCULAR = "RBI_CIRCULAR"
    RBI_NOTIFICATION = "RBI_NOTIFICATION"
    RBI_MASTER_DIRECTION = "RBI_MASTER_DIRECTION"
    PUBLIC_REGULATORY_GUIDANCE = "PUBLIC_REGULATORY_GUIDANCE"
    PUBLIC_CYBERSECURITY_GUIDANCE = "PUBLIC_CYBERSECURITY_GUIDANCE"
    SYNTHETIC = "SYNTHETIC"


metadata = sa.MetaData(naming_convention=workspace_metadata.naming_convention)
document_metadata = sa.Table(
    "regulatory_document_metadata",
    metadata,
    sa.Column(
        "regulation_id",
        sa.Uuid,
        sa.ForeignKey(regulations.c.id, ondelete="CASCADE"),
        primary_key=True,
    ),
    sa.Column("document_kind", sa.String(32), nullable=False, index=True),
    sa.Column("document_number", sa.String(120)),
    sa.Column("media_type", sa.String(32), nullable=False),
    sa.CheckConstraint(
        "document_kind IN (" + ", ".join(f"'{kind.value}'" for kind in DocumentKind) + ")",
        name="kind",
    ),
    sa.CheckConstraint(
        "media_type IN ('text/plain', 'text/html', 'application/pdf')", name="media_type"
    ),
)
