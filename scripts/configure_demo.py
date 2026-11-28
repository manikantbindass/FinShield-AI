import argparse
import os
from getpass import getpass
from pathlib import Path
from secrets import token_hex


def main():
    parser = argparse.ArgumentParser(description="Write a local FinShield Compose environment")
    parser.add_argument(
        "--generate-password",
        action="store_true",
        help="Generate the demo sign-in password in the ignored .env file",
    )
    args = parser.parse_args()
    password = token_hex(16) if args.generate_password else getpass("New local demo password: ")
    if not 14 <= len(password) <= 128 or not all(
        character.isascii() and (character.isalnum() or character in "!._-")
        for character in password
    ):
        parser.error("Use 14 to 128 letters, digits or !._-")
    values = {
        "PUBLIC_ORIGIN": "http://localhost:3000",
        "POSTGRES_PASSWORD": token_hex(24),
        "REDIS_PASSWORD": token_hex(24),
        "NEO4J_PASSWORD": token_hex(24),
        "DEMO_ADMIN_EMAIL": "analyst@example.invalid",
        "DEMO_ADMIN_PASSWORD": password,
        "GRAFANA_PASSWORD": token_hex(24),
    }
    try:
        descriptor = os.open(Path(".env"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        parser.error(".env already exists")
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        for key, value in values.items():
            output.write(f"{key}={value}\n")
    print("Local configuration written to .env")


if __name__ == "__main__":
    main()
