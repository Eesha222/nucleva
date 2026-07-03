"""
Integration tests for Stage 1 of Task 1: FastAPI foundation + auth.

Each test gets a fresh, isolated SQLite database (a temp file) so tests don't
interfere with each other or with a developer's real nucleva.db.
"""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root

from nucleva.app.database import Base, get_db  # noqa: E402
from nucleva.app.main import app  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    db_path = tmp_path / "test_nucleva.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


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


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
