"""
Integration tests for Stage 3 of Task 1: real fetch execution wired into the
job lifecycle. fetch_one_routed() itself is monkeypatched per-test (the
`client` fixture already fakes it to "always found" by default — see
conftest.py) so these tests are deterministic and don't depend on live
network calls or NCBI/ENA/DDBJ/UniProt actually being reachable.

A real end-to-end run against the live APIs is verified manually (same
approach as Stages 1-2), not in this automated suite.
"""
from pathlib import Path

from conftest import result_row, signup_verify_login

FIXTURES = Path(__file__).parent / "fixtures"
MIXED_FILE = (FIXTURES / "mixed_accessions.txt").read_bytes()


def _submit(client, headers):
    return client.post(
        "/jobs/submit",
        headers=headers,
        files={"file": ("mixed_accessions.txt", MIXED_FILE, "text/plain")},
    )


def test_job_completes_when_every_accession_is_found(client):
    # Uses the client fixture's default fake (always "OK").
    headers = signup_verify_login(client, email="a@example.com")
    job_id = _submit(client, headers).json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "completed"
    assert all(a["status"] == "found" for a in job["accessions"])
    assert all(a["result_data"][0]["status"] == "OK" for a in job["accessions"])


def test_job_failed_when_nothing_is_found(client, monkeypatch):
    def fake_fetch(accession, expected_species, session):
        return [result_row(accession, status="NOT_FOUND", source_database="nowhere")]

    monkeypatch.setattr("nucleva.app.pipeline.runner.fetch_one_routed", fake_fetch)

    headers = signup_verify_login(client, email="b@example.com")
    job_id = _submit(client, headers).json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "failed"
    assert all(a["status"] == "not_found" for a in job["accessions"])


def test_job_partial_when_results_are_mixed(client, monkeypatch):
    def fake_fetch(accession, expected_species, session):
        if accession == "ERR1234567":
            return [result_row(accession, status="OK", source_database="ENA")]
        return [result_row(accession, status="NOT_FOUND", source_database="nowhere")]

    monkeypatch.setattr("nucleva.app.pipeline.runner.fetch_one_routed", fake_fetch)

    headers = signup_verify_login(client, email="c@example.com")
    job_id = _submit(client, headers).json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "partial"
    by_accession = {a["accession"]: a for a in job["accessions"]}
    assert by_accession["ERR1234567"]["status"] == "found"
    assert by_accession["NC_045512.2"]["status"] == "not_found"


def test_accession_marked_error_on_unexpected_fetch_exception(client, monkeypatch):
    def fake_fetch(accession, expected_species, session):
        if accession == "P12345":
            raise RuntimeError("simulated crash for this one accession")
        return [result_row(accession, status="OK")]

    monkeypatch.setattr("nucleva.app.pipeline.runner.fetch_one_routed", fake_fetch)

    headers = signup_verify_login(client, email="d@example.com")
    job_id = _submit(client, headers).json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "partial"
    by_accession = {a["accession"]: a for a in job["accessions"]}
    assert by_accession["P12345"]["status"] == "error"
    assert "simulated crash" in by_accession["P12345"]["result_data"][0]["error"]
    assert by_accession["ERR1234567"]["status"] == "found"


def test_transient_fetch_error_counts_as_error_not_notfound(client, monkeypatch):
    # A record carrying status="ERROR" (a transient failure the fetch layer
    # couldn't confirm as a genuine absence — e.g. a persistent HTTP 429) must
    # map to the "error" outcome, never "not_found". This is the job #10
    # mislabel, guarded at the runner boundary.
    def fake_fetch(accession, expected_species, session):
        if accession == "ERR1234567":
            return [result_row(accession, status="OK", source_database="ENA")]
        return [result_row(accession, status="ERROR",
                           source_database="NCBI Nucleotide query failed (HTTPError) — not confirmed absent")]

    monkeypatch.setattr("nucleva.app.pipeline.runner.fetch_one_routed", fake_fetch)

    headers = signup_verify_login(client, email="err-notfound@example.com")
    job_id = _submit(client, headers).json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "partial"
    by_accession = {a["accession"]: a for a in job["accessions"]}
    assert by_accession["NC_045512.2"]["status"] == "error"
    assert by_accession["ERR1234567"]["status"] == "found"
    assert "errored" in job["status_detail"]


def test_job_never_left_running_if_fetch_setup_crashes(client, monkeypatch):
    class _BoomSession:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("simulated total fetch-setup failure")

    monkeypatch.setattr("nucleva.app.pipeline.runner.requests.Session", _BoomSession)

    headers = signup_verify_login(client, email="e@example.com")
    job_id = _submit(client, headers).json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "failed"
    assert job["status_detail"] == "Internal error while fetching — please try again."
    # Nothing ever got a chance to run — accessions stay at their pre-fetch status.
    assert all(a["status"] == "queued" for a in job["accessions"])

    # A crash during the fetch step itself is refunded — the trial run
    # reserved before fetching started should be given back.
    me = client.get("/auth/me", headers=headers).json()
    assert me["trial_runs_used"] == 0


def test_completed_job_consumes_exactly_one_trial_run(client):
    headers = signup_verify_login(client, email="g@example.com")
    _submit(client, headers)

    me = client.get("/auth/me", headers=headers).json()
    assert me["trial_runs_used"] == 1


def test_job_with_nothing_found_still_consumes_a_trial_run(client, monkeypatch):
    # Genuinely fetching and finding nothing is a real, completed fetch
    # attempt (real external API cost incurred) — distinct from a crash,
    # and NOT refunded.
    def fake_fetch(accession, expected_species, session):
        return [result_row(accession, status="NOT_FOUND")]

    monkeypatch.setattr("nucleva.app.pipeline.runner.fetch_one_routed", fake_fetch)

    headers = signup_verify_login(client, email="h@example.com")
    _submit(client, headers)

    me = client.get("/auth/me", headers=headers).json()
    assert me["trial_runs_used"] == 1


def test_output_generation_crash_not_refunded(client, monkeypatch):
    # Fetching succeeds (real API cost already incurred) but packaging the
    # results crashes — this should NOT be refunded, per the confirmed
    # design: only a crash during the fetch step itself is.
    def boom(job):
        raise RuntimeError("simulated output generation failure")

    monkeypatch.setattr("nucleva.app.pipeline.runner.generate_outputs", boom)

    headers = signup_verify_login(client, email="i@example.com")
    job_id = _submit(client, headers).json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "failed"
    assert "preparing your results failed" in job["status_detail"]

    me = client.get("/auth/me", headers=headers).json()
    assert me["trial_runs_used"] == 1


def test_submit_response_reflects_pre_fetch_state(client):
    # The POST response is serialized before the background task runs, so it
    # should still show "queued" even though the job is fully processed by
    # the time the HTTP call returns.
    headers = signup_verify_login(client, email="f@example.com")
    body = _submit(client, headers).json()
    assert body["status"] == "queued"
    assert all(a["status"] == "queued" for a in body["accessions"])
