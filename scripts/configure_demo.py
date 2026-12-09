import argparse
import os
from getpass import getpass
from pathlib import Path
from secrets import token_hex
from tempfile import mkstemp

from apps.api.passwords import hasher

ENV_FILE = Path(".env")
LEGACY_KEY = "DEMO_ADMIN_PASSWORD="


def hash_entry(password):
    return f"DEMO_ADMIN_PASSWORD_HASH='{hasher.hash(password)}'"


def migrate_password(parser):
    if ENV_FILE.is_symlink() or not ENV_FILE.is_file():
        parser.error("Migration requires a local .env file")
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines(keepends=True)
    legacy = [line for line in lines if line.startswith(LEGACY_KEY)]
    if not legacy and any(line.startswith("DEMO_ADMIN_PASSWORD_HASH=") for line in lines):
        print("Demo password hash is already configured")
        return
    if len(legacy) != 1 or any(line.startswith("DEMO_ADMIN_PASSWORD_HASH=") for line in lines):
        parser.error("Expected one legacy demo password entry and no hash entry")
    password = legacy[0].removeprefix(LEGACY_KEY).rstrip("\r\n")
    if not valid_password(password):
        parser.error("Legacy demo password needs the unquoted format written by configure_demo")
    entry = hash_entry(password)
    descriptor, filename = mkstemp(dir=ENV_FILE.parent)
    replacement = Path(filename)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            output.writelines(
                f"{entry}\n" if line.startswith(LEGACY_KEY) else line for line in lines
            )
        replacement.replace(ENV_FILE)
    finally:
        replacement.unlink(missing_ok=True)
    print("Demo password hash migrated in .env")


def valid_password(password):
    return 14 <= len(password) <= 128 and all(
        character.isascii() and (character.isalnum() or character in "!._-")
        for character in password
    )


def main():
    parser = argparse.ArgumentParser(description="Write a local FinShield Compose environment")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--generate-password",
        action="store_true",
        help="Generate and print the demo sign-in password once",
    )
    mode.add_argument("--migrate", action="store_true", help="Hash the existing demo password")
    args = parser.parse_args()
    if args.migrate:
        migrate_password(parser)
        return
    if ENV_FILE.exists():
        parser.error(".env already exists. Run with --migrate to hash a legacy demo password.")
    password = token_hex(16) if args.generate_password else getpass("New local demo password: ")
    if not valid_password(password):
        parser.error("Use 14 to 128 letters, digits or !._-")
    values = {
        "PUBLIC_ORIGIN": "http://localhost:3000",
        "POSTGRES_PASSWORD": token_hex(24),
        "REDIS_PASSWORD": token_hex(24),
        "NEO4J_PASSWORD": token_hex(24),
        "DEMO_ADMIN_EMAIL": "analyst@example.invalid",
        "GRAFANA_PASSWORD": token_hex(24),
    }
    entry = hash_entry(password)
    try:
        descriptor = os.open(ENV_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        parser.error(".env already exists")
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        for key, value in values.items():
            output.write(f"{key}={value}\n")
        output.write(f"{entry}\n")
    print(password if args.generate_password else "Local configuration written to .env")


if __name__ == "__main__":
    main()
