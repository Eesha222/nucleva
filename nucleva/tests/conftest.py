# ─────────────────────────────────────────────────────────────────────────────
# SHARED TEST FIXTURES
# ─────────────────────────────────────────────────────────────────────────────
"""
Each test gets a fresh, isolated SQLite database (a temp file) so tests don't
interfere with each other or with a developer's real nucleva.db. Shared here
(rather than duplicated per test module) since both auth and job tests need
the exact same isolated-client setup.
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


def signup_verify_login(client, email="researcher@example.com", password="correcthorse123"):
    """Full signup -> verify -> login flow, returns a ready-to-use auth header dict."""
    signup_body = client.post("/auth/signup", json={"email": email, "password": password}).json()
    token = signup_body["verification_link"].split("token=")[1]
    client.get("/auth/verify", params={"token": token})
    login_resp = client.post("/auth/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
