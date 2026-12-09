import argparse
import getpass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.auth import Credentials
from apps.api.config import settings
from apps.api.db import add, audit, database
from apps.api.passwords import hasher
from scripts.seed_demo import sync_roles


def main():
    parser = argparse.ArgumentParser(
        description="Provision an organization and its first administrator"
    )
    parser.add_argument("--organization", required=True)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    password = getpass.getpass("Administrator password: ")
    if len(password) < 14 or password != getpass.getpass("Repeat password: "):
        parser.error("Passwords must match and contain at least 14 characters")
    if not 3 <= len(args.organization.strip()) <= 120:
        parser.error("Organization name must contain 3 to 120 characters")
    credentials = Credentials(email=args.email, password=password)
    with Session(database(settings().database_url)) as db, db.begin():
        if db.bind.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(41701)"))
        if db.scalar(
            select(s.organizations.c.id).where(s.organizations.c.name == args.organization.strip())
        ):
            parser.error("Organization already exists")
        roles = sync_roles(db)
        org_id = add(db, s.organizations, name=args.organization.strip())
        actor = add(
            db,
            s.users,
            org_id=org_id,
            role_id=roles["SUPER_ADMIN"],
            email=credentials.email.lower(),
            password_hash=hasher.hash(credentials.password.get_secret_value()),
        )
        audit(db, org_id, actor, "organization.bootstrap")
    print(f"Created organization {org_id}")


if __name__ == "__main__":
    main()
