import os
from pathlib import Path
from secrets import token_urlsafe

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from apps.api import auth
from apps.api.config import settings
from apps.api.db import database
from apps.api.main import create_app
from apps.api.passwords import hasher
from scripts.seed_demo import seed

EMAIL = "admin@example.invalid"
ORIGIN = "http://localhost:3000"


@pytest.fixture(scope="session")
def deployment(tmp_path_factory):
    configured = os.environ.get("FINSHIELD_TEST_DATABASE_URL")
    if configured and make_url(configured).database != "finshield_disposable_test":
        raise ValueError("Database tests require a dedicated finshield_disposable_test database")
    return (
        configured or f"sqlite:///{tmp_path_factory.mktemp('db').joinpath('suite.db').as_posix()}"
    )


@pytest.fixture
def workspace(monkeypatch, deployment):
    password = token_urlsafe(24)
    with monkeypatch.context() as env:
        env.setenv("ENVIRONMENT", "test")
        env.setenv("DATABASE_URL", deployment)
        env.setenv("PUBLIC_ORIGIN", ORIGIN)
        env.setenv("SECURE_COOKIES", "false")
        env.setenv("DEMO_MODE", "false")
        env.setenv("MODEL_PATH", "")
        for field in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "OTEL_EXPORTER_OTLP_ENDPOINT"):
            env.setenv(field, "")
        for field in ("NEO4J_URI", "NEO4J_PASSWORD", "REDIS_URL"):
            env.delenv(field, raising=False)
        if os.environ.get("FINSHIELD_TEST_REDIS_URL"):
            env.setenv("REDIS_URL", os.environ["FINSHIELD_TEST_REDIS_URL"])
        if os.environ.get("FINSHIELD_TEST_NEO4J_URI"):
            env.setenv("NEO4J_URI", os.environ["FINSHIELD_TEST_NEO4J_URI"])
            env.setenv("NEO4J_PASSWORD", os.environ["FINSHIELD_TEST_NEO4J_PASSWORD"])
        settings.cache_clear()
        auth._local.clear()
        if settings().redis_url:
            # CI uses a dedicated disposable Redis datastore.
            auth.redis_client(settings().redis_url).flushdb()
        migration = Config(str(Path(__file__).resolve().parent / "alembic.ini"))
        command.downgrade(migration, "base")
        command.upgrade(migration, "head")
        with Session(database(deployment)) as db, db.begin():
            org = seed(db, EMAIL, hasher.hash(password), customers=28, count=220)
        try:
            yield create_app(), org, password
        finally:
            database(deployment).dispose()
            settings.cache_clear()


def login(client, email, password):
    response = client.post(
        "/v1/auth/login", headers={"origin": ORIGIN}, json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return {"origin": ORIGIN, "x-csrf-token": client.cookies["finshield_csrf"]}


@pytest.fixture
def signed_in(workspace):
    app, org, password = workspace
    with TestClient(app) as client:
        yield client, login(client, EMAIL, password), org
