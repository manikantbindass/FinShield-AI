from secrets import token_urlsafe

from fastapi.testclient import TestClient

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


def test_account_throttle_and_error_redaction(workspace):
    app, _, _ = workspace
    with TestClient(app) as client:
        for _ in range(8):
            assert (
                client.post(
                    "/v1/auth/login",
                    headers={"origin": ORIGIN},
                    json={"email": EMAIL, "password": token_urlsafe(16)},
                ).status_code
                == 401
            )
        locked = client.post(
            "/v1/auth/login",
            headers={"origin": ORIGIN},
            json={"email": EMAIL, "password": token_urlsafe(16)},
        )
        assert locked.status_code == 429 and locked.headers["retry-after"] == "900"
        marker = token_urlsafe(18)
        invalid = client.post(
            "/v1/auth/login",
            headers={"origin": ORIGIN},
            json={"email": EMAIL, "password": marker * 20},
        )
        assert invalid.status_code == 422 and marker not in invalid.text


def test_upload_guard(signed_in):
    client, headers, _ = signed_in
    path = "/v1/regulatory/documents"
    oversized = client.post(path, content=b"x" * 2_100_001, headers=headers)
    assert oversized.status_code == 413
    encoded = client.post(path, content=b"dummy", headers={**headers, "content-encoding": "gzip"})
    assert encoded.status_code == 415
