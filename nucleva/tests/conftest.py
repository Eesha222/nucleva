# ─────────────────────────────────────────────────────────────────────────────
# SHARED TEST FIXTURES
# ─────────────────────────────────────────────────────────────────────────────
"""
Each test gets a fresh, isolated SQLite database (a temp file) so tests don't
interfere with each other or with a developer's real nucleva.db. Shared here
(rather than duplicated per test module) since both auth and job tests need
the exact same isolated-client setup.

The `client` fixture also fakes out the real fetch step by default: /jobs/
submit's BackgroundTask executes synchronously inside TestClient's request
cycle (confirmed empirically — it blocks until done, it doesn't defer), so
without this, every submit test would make real ENA/NCBI/DDBJ/UniProt calls
and could take several real seconds per accession on retries. Tests that
want to exercise specific outcomes (partial/failed/error) override this with
their own monkeypatch.setattr on the same target.

It also points nucleva.app.pipeline.runner's SessionLocal at this same
isolated test database. run_job() opens its own DB session directly via
SessionLocal() (the standard pattern for BackgroundTasks — Depends()
overrides only apply within request handling, not background work), so
without this the background task would silently write to the real
nucleva/nucleva.db on disk instead of the per-test temp database.

Same isolation problem, same fix, for uploaded files: jobs.py writes
uploads to config.UPLOADS_DIR directly (not through a dependency), so
without overriding it every test run was littering the real
nucleva/uploads/ with leftover files that were never cleaned up. Stage 4
adds a third instance of the exact same problem: pipeline/outputs.py writes
generated Excel/FASTA files to config.OUTPUTS_DIR directly, so that's
overridden here too.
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


def result_row(accession, status="OK", source_database="FAKE (test)",
               species_match="Not verified (no expected species)", record_type="sra_run"):
    """
    A fully-shaped fake fetch result, matching every field ena_pipeline.py's
    real fetch_one()/fetch_one_world2()/fetch_one_world3() always populate —
    save_results() (reused unchanged for Stage 4 output generation) expects
    all of these to be present, since real fetch results always have them.
    Test fake-fetch functions should build on this rather than returning
    bare minimal dicts, which crash save_results() on a missing column in a
    way that can never happen with real fetch results.
    """
    return {
        "sample_accession": accession,
        "run_accession": accession if status == "OK" else "NOT_FOUND",
        "experiment_accession": "N/A",
        "species_in_db": "N/A",
        "expected_species": "N/A",
        "species_match": species_match,
        "tax_id": "N/A",
        "source_database": source_database,
        "library_strategy": "N/A",
        "library_layout": "N/A",
        "instrument_platform": "N/A",
        "instrument_model": "N/A",
        "fastq_ftp": "N/A",
        "status": status,
        "record_type": record_type,
    }


def _fake_fetch_always_found(accession, expected_species, session):
    return [result_row(accession, status="OK")]


@pytest.fixture()
def client(tmp_path, monkeypatch):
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

    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()
    outputs_dir = tmp_path / "outputs"
    outputs_dir.mkdir()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr("nucleva.app.pipeline.runner.fetch_one_routed", _fake_fetch_always_found)
    monkeypatch.setattr("nucleva.app.pipeline.runner.SessionLocal", TestingSessionLocal)
    monkeypatch.setattr("nucleva.app.routers.jobs.UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr("nucleva.app.pipeline.outputs.OUTPUTS_DIR", outputs_dir)
    # Real local dev sets dev_mode: true in config.json to get the verification
    # token back in the signup response instead of needing a real mail server —
    # tests mirror that same explicit opt-in (see config.py's DEV_MODE docstring
    # and K-022) rather than relying on the secure-by-default False.
    monkeypatch.setattr("nucleva.app.config.DEV_MODE", True)
    # Pin the beta self-serve flag to a known value so the suite is hermetic:
    # otherwise whatever a developer happens to have in their local (gitignored)
    # nucleva/config.json — e.g. beta_self_serve_verification: true for the
    # frontend demo — would bleed into tests. DEV_MODE=True above is what
    # exposes the link for the flow; this flag stays off by default and is
    # opted into per-test where its behavior is what's under test.
    monkeypatch.setattr("nucleva.app.config.BETA_SELF_SERVE_VERIFICATION", False)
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
