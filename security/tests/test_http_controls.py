from datetime import timedelta
from secrets import token_urlsafe

from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from apps.api import auth
from apps.api import schema_v1 as identity
from apps.api.config import settings
from apps.api.db import database, utcnow
from apps.api.iam_schema_v1 import login_state, session_assurance
from apps.api.main import create_app
from conftest import EMAIL, ORIGIN, login


def test_login_controls_logout_and_rbac(workspace):
    app, _, password = workspace
    with TestClient(app) as client:
        assert client.get("/v1/dashboard").status_code == 401
        assert (
            client.post("/v1/auth/login", json={"email": EMAIL, "password": password}).status_code
            == 403
        )
        headers = login(client, EMAIL, password)
        assert client.post("/v1/auth/logout", headers={"origin": ORIGIN}).status_code == 403
        assert (
            client.post(
                "/v1/auth/logout", headers={**headers, "origin": "https://other.invalid"}
            ).status_code
            == 403
        )
        audit_log = client.get("/v1/audit").json()
        assert (
            sum(row["action"] == "auth.csrf" and row["outcome"] == "DENIED" for row in audit_log)
            == 2
        )
        email, viewer_password = "viewer@example.invalid", token_urlsafe(24)
        created = client.post(
            "/v1/administration/users",
            headers=headers,
            json={
                "email": email,
                "password": viewer_password,
                "role": "VIEWER",
            },
        )
        assert created.status_code == 201
        assert client.post("/v1/auth/logout", headers=headers).status_code == 204
        assert client.get("/v1/auth/me").status_code == 401
        login(client, email, viewer_password)
        assert client.get("/v1/dashboard").status_code == 200
        assert client.get("/v1/audit").status_code == 403
        assert client.get("/v1/fraud/transactions").status_code == 403


def test_lockout_survives_ephemeral_state_reset_and_expires(workspace, monkeypatch):
    app, _, password = workspace
    now = utcnow()
    monkeypatch.setattr(auth, "utcnow", lambda: now)
    with TestClient(app) as client:

        def attempt(secret):
            return client.post(
                "/v1/auth/login",
                headers={"origin": ORIGIN},
                json={"email": EMAIL, "password": secret},
            )

        for _ in range(auth.ACCOUNT_FAILURE_LIMIT - 1):
            assert attempt(token_urlsafe(16)).status_code == 401
        login(client, EMAIL, password)
        with Session(database(settings().database_url)) as db:
            assert db.scalar(select(login_state.c.user_id)) is None

        for _ in range(auth.ACCOUNT_FAILURE_LIMIT):
            assert attempt(token_urlsafe(16)).status_code == 401
        auth._local.clear()
        blocked = attempt(password)
        assert blocked.status_code == 401
        assert blocked.json()["detail"] == "Invalid credentials or account unavailable"
        with Session(database(settings().database_url)) as db:
            assert db.scalar(select(login_state.c.locked_until)) is not None
        now += timedelta(seconds=auth.LOGIN_WINDOW_SECONDS + 1)
        login(client, EMAIL, password)
        assert any(row["action"] == "auth.lockout" for row in client.get("/v1/audit").json())


def test_account_rate_limit_and_error_redaction(workspace, monkeypatch):
    app, _, _ = workspace
    monkeypatch.setattr(auth, "LOGIN_ATTEMPT_LIMIT", 2)
    email = "unregistered@example.invalid"
    with TestClient(app) as client:
        for _ in range(2):
            assert (
                client.post(
                    "/v1/auth/login",
                    headers={"origin": ORIGIN},
                    json={"email": email, "password": token_urlsafe(16)},
                ).status_code
                == 401
            )
        locked = client.post(
            "/v1/auth/login",
            headers={"origin": ORIGIN},
            json={"email": email, "password": token_urlsafe(16)},
        )
        assert locked.status_code == 429 and locked.headers["retry-after"] == "900"
        marker = token_urlsafe(18)
        invalid = client.post(
            "/v1/auth/login",
            headers={"origin": ORIGIN},
            json={"email": EMAIL, "password": marker * 20},
        )
        assert invalid.status_code == 422 and marker not in invalid.text


def test_secure_cookies_hashing_rotation_and_revocation(workspace, monkeypatch):
    _, _, password = workspace
    origin = "https://localhost:3000"
    monkeypatch.setenv("SECURE_COOKIES", "true")
    monkeypatch.setenv("PUBLIC_ORIGIN", origin)
    settings.cache_clear()
    db_engine = database(settings().database_url)
    name, csrf_name = "__Host-finshield_session", "__Host-finshield_csrf"
    with TestClient(create_app(), base_url=origin) as client:
        body = {"email": EMAIL, "password": password}
        response = client.post("/v1/auth/login", headers={"origin": origin}, json=body)
        assert response.status_code == 200
        cookies = response.headers.get_list("set-cookie")
        assert all("Secure" in cookie and "SameSite=strict" in cookie for cookie in cookies)
        assert all("Domain=" not in cookie and "Path=/" in cookie for cookie in cookies)
        assert any(cookie.startswith(name + "=") and "HttpOnly" in cookie for cookie in cookies)
        assert any(
            cookie.startswith(csrf_name + "=") and "HttpOnly" not in cookie for cookie in cookies
        )
        initial = client.cookies[name]
        initial_csrf = client.cookies[csrf_name]
        with Session(db_engine) as db:
            encoded = db.scalar(
                select(identity.users.c.password_hash).where(identity.users.c.email == EMAIL)
            )
            assert encoded.startswith("$argon2id$") and password not in encoded
            token_hash, csrf_hash = db.execute(
                select(identity.sessions.c.token_hash, identity.sessions.c.csrf_hash)
            ).one()
            assert token_hash == auth.digest(initial) and csrf_hash == auth.digest(initial_csrf)
        assert (
            client.post("/v1/auth/login", headers={"origin": origin}, json=body).status_code == 200
        )
        assert client.cookies[name] != initial
        with TestClient(create_app(), base_url=origin) as stale:
            stale.cookies.set(name, initial)
            assert stale.get("/v1/auth/me").status_code == 401
        headers = {"origin": origin, "x-csrf-token": client.cookies[csrf_name]}
        untrusted = {**headers, "origin": "https://untrusted.example.invalid"}
        assert client.post("/v1/auth/logout", headers=untrusted).status_code == 403
        assert client.post("/v1/auth/logout", headers=headers).status_code == 204
        assert client.get("/v1/auth/me").status_code == 401
        with Session(db_engine) as db:
            assert db.scalar(select(session_assurance.c.session_id)) is None


def test_mfa_policy_applies_to_legacy_and_password_sessions(workspace):
    app, _, password = workspace
    engine = database(settings().database_url)
    with TestClient(app) as client:
        login(client, EMAIL, password)
        assert client.get("/v1/auth/me").json()["assurance"] == "PASSWORD"
        with Session(engine) as db, db.begin():
            session_id = db.scalar(select(identity.sessions.c.id))
            db.execute(delete(session_assurance))
        assert client.get("/v1/auth/me").status_code == 200
        with Session(engine) as db, db.begin():
            db.execute(
                update(identity.users)
                .where(identity.users.c.email == EMAIL)
                .values(mfa_required=True)
            )
        assert client.get("/v1/auth/me").status_code == 401
        assert (
            client.post(
                "/v1/auth/login",
                headers={"origin": ORIGIN},
                json={"email": EMAIL, "password": password},
            ).status_code
            == 401
        )
        with Session(engine) as db, db.begin():
            # A verified backend factor may record MFA assurance. The login API cannot.
            db.execute(
                session_assurance.insert().values(
                    session_id=session_id,
                    level=auth.Assurance.MFA,
                    verified_at=utcnow(),
                )
            )
        assert client.get("/v1/auth/me").json()["assurance"] == "MFA"


def test_upload_guard(signed_in):
    client, headers, _ = signed_in
    path = "/v1/regulatory/documents"
    oversized = client.post(path, content=b"x" * 2_100_001, headers=headers)
    assert oversized.status_code == 413
    encoded = client.post(path, content=b"dummy", headers={**headers, "content-encoding": "gzip"})
    assert encoded.status_code == 415
