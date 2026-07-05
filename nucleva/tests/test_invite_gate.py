"""
Tests for the signup invite-code gate (P1 in Fable Suggested.md — the
invite-code option).

The gate is config-driven: active only when config.INVITE_CODES is non-empty.
An empty set (the default in dev/tests) leaves signup open, so these tests
patch config.INVITE_CODES per-case to exercise both states. Single-use is
enforced by the unique constraint on User.invite_code.
"""
import sys

import pytest


def _signup(client, email, password="correcthorse123", invite_code=None):
    payload = {"email": email, "password": password}
    if invite_code is not None:
        payload["invite_code"] = invite_code
    return client.post("/auth/signup", json=payload)


def test_gate_inactive_allows_signup_without_code(client, monkeypatch):
    monkeypatch.setattr("nucleva.app.config.INVITE_CODES", set())
    assert _signup(client, "a@example.com").status_code == 201


def test_gate_active_valid_code_succeeds(client, monkeypatch):
    monkeypatch.setattr("nucleva.app.config.INVITE_CODES", {"CODE1"})
    assert _signup(client, "a@example.com", invite_code="CODE1").status_code == 201


def test_gate_active_missing_code_rejected(client, monkeypatch):
    monkeypatch.setattr("nucleva.app.config.INVITE_CODES", {"CODE1"})
    assert _signup(client, "a@example.com").status_code == 403


def test_gate_active_wrong_code_rejected(client, monkeypatch):
    monkeypatch.setattr("nucleva.app.config.INVITE_CODES", {"CODE1"})
    assert _signup(client, "a@example.com", invite_code="WRONG").status_code == 403


def test_gate_active_code_is_single_use(client, monkeypatch):
    monkeypatch.setattr("nucleva.app.config.INVITE_CODES", {"CODE1"})
    assert _signup(client, "a@example.com", invite_code="CODE1").status_code == 201
    # Same code, different email → rejected as already used.
    assert _signup(client, "b@example.com", invite_code="CODE1").status_code == 400


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
