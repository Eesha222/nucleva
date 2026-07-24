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
    # Both opt-ins off = the secure production posture. DEV_MODE and
    # BETA_SELF_SERVE_VERIFICATION each independently expose the link, so the
    # no-leak guarantee only holds when neither is set.
    monkeypatch.setattr("nucleva.app.config.DEV_MODE", False)
    monkeypatch.setattr("nucleva.app.config.BETA_SELF_SERVE_VERIFICATION", False)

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
    monkeypatch.setattr("nucleva.app.config.BETA_SELF_SERVE_VERIFICATION", False)

    r = _signup(client, email="manual-verify@example.com")
    assert r.status_code == 201
    assert r.json().get("verification_link") is None

    printed = capsys.readouterr().out
    assert "token=" in printed
    token = printed.split("token=")[1].split()[0].strip()

    verify_resp = client.get("/auth/verify", params={"token": token})
    assert verify_resp.status_code == 200


# ── Resend verification ──────────────────────────────────────────────────────
# Covers the login dead-end fix: a user who reaches the login screen before
# verifying can regenerate their link instead of being stuck.

def test_resend_verification_rescues_unverified_login(client):
    """The end-to-end escape: signup -> (skip verify) -> login is blocked 403
    -> resend -> verify with the fresh link -> login now succeeds."""
    email, pw = "stuck@example.com", "correcthorse123"
    _signup(client, email=email, password=pw)

    blocked = client.post("/auth/login", json={"email": email, "password": pw})
    assert blocked.status_code == 403  # the dead-end

    resent = client.post("/auth/resend-verification", json={"email": email, "password": pw})
    assert resent.status_code == 200
    link = resent.json()["verification_link"]
    assert "token=" in link

    token = link.split("token=")[1]
    assert client.get("/auth/verify", params={"token": token}).status_code == 200
    assert client.post("/auth/login", json={"email": email, "password": pw}).status_code == 200


def test_resend_verification_requires_correct_password(client):
    """The link is returned in the response body in beta, so email alone must
    never be enough to obtain another account's activation link."""
    email = "owner@example.com"
    _signup(client, email=email, password="correcthorse123")

    r = client.post("/auth/resend-verification", json={"email": email, "password": "wrongpassword9"})
    assert r.status_code == 401
    assert "token=" not in str(r.json())


def test_resend_verification_rejects_already_verified(client):
    """Once verified there's nothing to resend — surface a clear message, not
    a fresh token."""
    email, pw = "done@example.com", "correcthorse123"
    token = _signup(client, email=email, password=pw).json()["verification_link"].split("token=")[1]
    client.get("/auth/verify", params={"token": token})

    r = client.post("/auth/resend-verification", json={"email": email, "password": pw})
    assert r.status_code == 400
    assert "already verified" in r.json()["detail"].lower()


def test_resend_verification_rotates_token_invalidating_old_link(client):
    """Each resend rotates the token, so a previously shown link stops working
    — a leaked or stale link can't later be used to activate the account."""
    email, pw = "rotate@example.com", "correcthorse123"
    old_link = _signup(client, email=email, password=pw).json()["verification_link"]

    new_link = client.post(
        "/auth/resend-verification", json={"email": email, "password": pw}
    ).json()["verification_link"]
    assert new_link != old_link

    old_token = old_link.split("token=")[1]
    assert client.get("/auth/verify", params={"token": old_token}).status_code == 400
    new_token = new_link.split("token=")[1]
    assert client.get("/auth/verify", params={"token": new_token}).status_code == 200


def test_resend_verification_not_exposed_when_opted_out(client, monkeypatch):
    """With both opt-ins off (production posture), resend still rotates + prints
    server-side but must not return the link to the client — same K-022
    guarantee as signup."""
    monkeypatch.setattr("nucleva.app.config.DEV_MODE", False)
    monkeypatch.setattr("nucleva.app.config.BETA_SELF_SERVE_VERIFICATION", False)
    email, pw = "prod@example.com", "correcthorse123"
    _signup(client, email=email, password=pw)

    r = client.post("/auth/resend-verification", json={"email": email, "password": pw})
    assert r.status_code == 200
    assert r.json().get("verification_link") is None
    assert "token=" not in str(r.json())


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
