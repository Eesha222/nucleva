"""
Integration tests for Stage 1 of Task 1: FastAPI foundation + auth.

Shared fixtures (isolated per-test SQLite db via the `client` fixture) live
in conftest.py.
"""
import sys

import pytest
from fastapi.testclient import TestClient


def _signup(client, email="researcher@example.com", password="correcthorse123"):
    return client.post("/auth/signup", json={"email": email, "password": password})


def test_health():
    from nucleva.app.main import app as raw_app

    with TestClient(raw_app) as c:
        r = c.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "healthy"}


def test_signup_creates_unverified_user(client):
    r = _signup(client)
    assert r.status_code == 201
    body = r.json()
    assert "verification_link" in body
    assert "token=" in body["verification_link"]


def test_signup_duplicate_email_rejected(client):
    _signup(client)
    r = _signup(client)
    assert r.status_code == 400


def test_signup_short_password_rejected(client):
    r = _signup(client, password="short")
    assert r.status_code == 422


def test_login_before_verification_rejected(client):
    _signup(client)
    r = client.post("/auth/login", json={"email": "researcher@example.com", "password": "correcthorse123"})
    assert r.status_code == 403


def test_login_wrong_password_rejected(client):
    _signup(client)
    r = client.post("/auth/login", json={"email": "researcher@example.com", "password": "wrongpassword"})
    assert r.status_code == 401


def test_full_signup_verify_login_me_flow(client):
    signup_body = _signup(client).json()
    token = signup_body["verification_link"].split("token=")[1]

    verify_resp = client.get("/auth/verify", params={"token": token})
    assert verify_resp.status_code == 200

    login_resp = client.post(
        "/auth/login", json={"email": "researcher@example.com", "password": "correcthorse123"}
    )
    assert login_resp.status_code == 200
    access_token = login_resp.json()["access_token"]
    assert login_resp.json()["token_type"] == "bearer"

    me_resp = client.get("/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    assert me_resp.status_code == 200
    me_body = me_resp.json()
    assert me_body["email"] == "researcher@example.com"
    assert me_body["is_verified"] is True
    assert me_body["trial_runs_used"] == 0
    assert me_body["trial_run_limit"] == 5


def test_me_without_token_rejected(client):
    r = client.get("/auth/me")
    assert r.status_code in (401, 403)  # FastAPI's HTTPBearer returns 403 when header is missing entirely


def test_me_with_garbage_token_rejected(client):
    r = client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401


def test_verify_with_invalid_token_rejected(client):
    r = client.get("/auth/verify", params={"token": "does-not-exist"})
    assert r.status_code == 400


def test_signup_does_not_leak_token_when_dev_mode_off(client, monkeypatch):
    """P1/K-022: the real vulnerability was the verification token being
    returned to any HTTP caller, not printed server-side. With DEV_MODE off
    (the secure default a real deployment must run with), the response must
    contain no token/link in any form — a client should have no way to
    self-verify without ever seeing the operator's server logs."""
    monkeypatch.setattr("nucleva.app.config.DEV_MODE", False)

    r = _signup(client, email="secure@example.com")
    assert r.status_code == 201
    body = r.json()
    assert body.get("verification_link") is None
    assert "token=" not in str(body)


def test_signup_with_dev_mode_off_can_still_be_verified_via_server_log(client, monkeypatch, capsys):
    """The token is still printed server-side regardless of DEV_MODE — this
    is what lets a beta operator manually relay it to a hand-invited tester
    in the absence of a real email service. Confirms the account isn't
    orphaned just because the response stopped leaking the token."""
    monkeypatch.setattr("nucleva.app.config.DEV_MODE", False)

    r = _signup(client, email="manual-verify@example.com")
    assert r.status_code == 201
    assert r.json().get("verification_link") is None

    printed = capsys.readouterr().out
    assert "token=" in printed
    token = printed.split("token=")[1].split()[0].strip()

    verify_resp = client.get("/auth/verify", params={"token": token})
    assert verify_resp.status_code == 200


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
