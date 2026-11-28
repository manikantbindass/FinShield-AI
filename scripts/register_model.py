import argparse
import json
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.config import settings
from apps.api.db import add, audit, database


def main():
    parser = argparse.ArgumentParser(
        description="Register a locally trained model for human review"
    )
    parser.add_argument("--organization", required=True, type=UUID)
    parser.add_argument("--artifact", required=True, type=Path)
    options = parser.parse_args()
    manifest = json.loads(options.artifact.with_suffix(".json").read_text(encoding="utf-8"))
    digest = sha256(options.artifact.read_bytes()).hexdigest()
    if manifest["sha256"] != digest:
        parser.error("Artifact does not match its manifest hash")
    with Session(database(settings().database_url)) as db, db.begin():
        org_id = options.organization
        model = db.scalar(
            select(s.models.c.id).where(
                s.models.c.org_id == org_id,
                s.models.c.name == "FinShield fraud benchmark",
            )
        )
        if model is None:
            model = add(db, s.models, org_id=org_id, name="FinShield fraud benchmark")
        version = add(
            db,
            s.model_versions,
            org_id=org_id,
            model_id=model,
            status="CANDIDATE",
            version=manifest["version"],
            metrics=manifest["metrics"],
            card={**manifest["card"], "sha256": digest},
        )
        audit(db, org_id, None, "model.register", version)
    print(version)


if __name__ == "__main__":
    main()
