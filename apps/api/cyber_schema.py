from enum import StrEnum
from uuid import uuid4

import sqlalchemy as sa

from apps.api import schema_v1 as s
from apps.api.regulatory_change_schema import systems


class AssetType(StrEnum):
    API = "API"
    SERVER = "SERVER"
    DATABASE = "DATABASE"
    PAYMENT_GATEWAY = "PAYMENT_GATEWAY"
    MOBILE_APPLICATION = "MOBILE_APPLICATION"
    INTERNET_BANKING = "INTERNET_BANKING"
    IDENTITY_PROVIDER = "IDENTITY_PROVIDER"
    CLOUD_SERVICE = "CLOUD_SERVICE"
    KUBERNETES_CLUSTER = "KUBERNETES_CLUSTER"
    THIRD_PARTY_SERVICE = "THIRD_PARTY_SERVICE"


metadata = sa.MetaData(naming_convention=s.metadata.naming_convention)
assets = sa.Table(
    "cyber_assets",
    metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("org_id", sa.Uuid, nullable=False),
    sa.Column("asset_type", sa.String(32), nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
    sa.UniqueConstraint("org_id", "id"),
    sa.ForeignKeyConstraint(["org_id", "id"], [systems.c.org_id, systems.c.id]),
    sa.CheckConstraint(
        "asset_type IN (" + ", ".join(repr(kind.value) for kind in AssetType) + ")",
        name="asset_type",
    ),
)

assessments = sa.Table(
    "cyber_asset_assessments",
    metadata,
    sa.Column("id", sa.Uuid, primary_key=True, default=uuid4),
    sa.Column("org_id", sa.Uuid, nullable=False),
    sa.Column("asset_id", sa.Uuid, nullable=False),
    sa.Column("assessor_id", sa.Uuid, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("evidence_reference", sa.String(256), nullable=False),
    sa.Column("nvd", sa.JSON(none_as_null=True)),
    sa.Column("risk_score", sa.Integer, nullable=False),
    sa.Column("risk_level", sa.String(10), nullable=False),
    sa.Column("method", sa.String(32), nullable=False),
    sa.Column("factors", sa.JSON, nullable=False),
    sa.ForeignKeyConstraint(["org_id", "asset_id"], [assets.c.org_id, assets.c.id]),
    sa.ForeignKeyConstraint(["org_id", "assessor_id"], [s.users.c.org_id, s.users.c.id]),
    sa.CheckConstraint("risk_score BETWEEN 0 AND 100", name="risk_range"),
    sa.CheckConstraint("risk_level IN ('LOW','MEDIUM','HIGH','CRITICAL')", name="risk_level"),
    sa.CheckConstraint("length(trim(evidence_reference)) > 0", name="evidence"),
)
sa.Index(
    "ix_cyber_asset_latest",
    assessments.c.org_id,
    assessments.c.asset_id,
    assessments.c.created_at.desc(),
    assessments.c.id.desc(),
)
