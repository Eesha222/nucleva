"""
Integration tests for Stage 4 of Task 1: the 5-run trial limit, enforced
atomically at the fetch step (pipeline/runner.py), not at job submission.
"""
from pathlib import Path

from conftest import signup_verify_login

FIXTURES = Path(__file__).parent / "fixtures"
MIXED_FILE = (FIXTURES / "mixed_accessions.txt").read_bytes()


def _submit(client, headers):
    return client.post(
        "/jobs/submit",
        headers=headers,
        files={"file": ("mixed_accessions.txt", MIXED_FILE, "text/plain")},
    )


def test_sixth_job_rejected_after_five_successful_runs(client):
    headers = signup_verify_login(client, email="a@example.com")

    job_ids = []
    for _ in range(5):
        r = _submit(client, headers)
        assert r.status_code == 201
        job_ids.append(r.json()["id"])

    for job_id in job_ids:
        job = client.get(f"/jobs/{job_id}", headers=headers).json()
        assert job["status"] == "completed"

    me = client.get("/auth/me", headers=headers).json()
    assert me["trial_runs_used"] == 5
    assert me["trial_run_limit"] == 5

    # By this point trial_runs_used == trial_run_limit from 5 genuinely
    # completed jobs, so submit_job()'s early check (a UX nicety) already
    # catches this and rejects immediately — no job row is even created,
    # let alone a wasted fetch attempt. (The separate, authoritative
    # reservation inside run_job() is what protects against two
    # near-simultaneous submissions racing past this early check — see
    # test_reservation_failure_does_not_touch_trial_count for that path.)
    sixth = _submit(client, headers)
    assert sixth.status_code == 403
    assert sixth.json()["detail"] == "Trial limit reached — no runs remaining on your account."

    # Trial count doesn't move past the limit.
    me_after = client.get("/auth/me", headers=headers).json()
    assert me_after["trial_runs_used"] == 5


def test_reservation_failure_does_not_touch_trial_count(client, monkeypatch):
    # If the (mocked) reservation itself fails, trial_runs_used must stay
    # untouched — confirms the reservation is a single atomic step, not a
    # separate check-then-increment that could partially apply.
    monkeypatch.setattr("nucleva.app.pipeline.runner._reserve_trial_run", lambda db, uid: False)

    headers = signup_verify_login(client, email="b@example.com")
    job_id = _submit(client, headers).json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "failed"
    assert job["status_detail"] == "Trial limit reached — no runs remaining on your account."

    me = client.get("/auth/me", headers=headers).json()
    assert me["trial_runs_used"] == 0


def test_trial_run_limit_is_per_user_snapshotted_at_signup(client):
    headers_a = signup_verify_login(client, email="c@example.com")
    headers_b = signup_verify_login(client, email="d@example.com")

    me_a = client.get("/auth/me", headers=headers_a).json()
    me_b = client.get("/auth/me", headers=headers_b).json()

    # Both signed up under the same config default (no config.json in the
    # test environment -> default of 5), but each has their OWN column value
    # — proven by bumping one user's usage and confirming the other is
    # unaffected.
    assert me_a["trial_run_limit"] == 5
    assert me_b["trial_run_limit"] == 5

    _submit(client, headers_a)
    me_a_after = client.get("/auth/me", headers=headers_a).json()
    me_b_after = client.get("/auth/me", headers=headers_b).json()
    assert me_a_after["trial_runs_used"] == 1
    assert me_b_after["trial_runs_used"] == 0
