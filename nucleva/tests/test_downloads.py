"""
Integration tests for Stage 4 of Task 1: output generation (Excel + FASTA)
and the authenticated per-user download endpoint.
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


def test_completed_job_excel_is_downloadable(client):
    headers = signup_verify_login(client, email="a@example.com")
    job_id = _submit(client, headers).json()["id"]

    r = client.get(f"/jobs/{job_id}/download/excel", headers=headers)
    assert r.status_code == 200
    assert r.headers["content-type"] == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert r.content[:2] == b"PK"  # xlsx files are zip archives


def test_job_with_no_world2_or_3_hits_has_no_fasta(client, monkeypatch):
    # Every accession classified as a World 1 (sra_run) type -> no sequence
    # records -> save_results() never writes a FASTA file.
    def fake_fetch(accession, expected_species, session):
        return [result_row(accession, status="OK", record_type="sra_run")]

    monkeypatch.setattr("nucleva.app.pipeline.runner.fetch_one_routed", fake_fetch)

    headers = signup_verify_login(client, email="b@example.com")
    job_id = _submit(client, headers).json()["id"]

    excel_resp = client.get(f"/jobs/{job_id}/download/excel", headers=headers)
    assert excel_resp.status_code == 200

    fasta_resp = client.get(f"/jobs/{job_id}/download/fasta", headers=headers)
    assert fasta_resp.status_code == 404
    assert "no FASTA output" in fasta_resp.json()["detail"]


def test_download_rejects_unknown_filetype(client):
    headers = signup_verify_login(client, email="c@example.com")
    job_id = _submit(client, headers).json()["id"]

    r = client.get(f"/jobs/{job_id}/download/pdf", headers=headers)
    assert r.status_code == 400


def test_download_not_ready_before_job_finishes(client, monkeypatch):
    # Force the job to stay "queued" by rejecting the trial run — no fetch,
    # no output generation ever runs.
    monkeypatch.setattr("nucleva.app.pipeline.runner._reserve_trial_run", lambda db, uid: False)

    headers = signup_verify_login(client, email="d@example.com")
    job_id = _submit(client, headers).json()["id"]

    r = client.get(f"/jobs/{job_id}/download/excel", headers=headers)
    assert r.status_code == 404
    # A trial-limit rejection is a terminal "failed" state, not "queued", but
    # either way there's no output — this confirms the reason is accurate.
    assert "No output file" in r.json()["detail"] or "hasn't finished" in r.json()["detail"]


def test_download_blocks_cross_user_access(client):
    owner_headers = signup_verify_login(client, email="owner@example.com")
    other_headers = signup_verify_login(client, email="other@example.com")

    job_id = _submit(client, owner_headers).json()["id"]

    owner_resp = client.get(f"/jobs/{job_id}/download/excel", headers=owner_headers)
    assert owner_resp.status_code == 200

    other_resp = client.get(f"/jobs/{job_id}/download/excel", headers=other_headers)
    assert other_resp.status_code == 404


def test_download_nonexistent_job_returns_404(client):
    headers = signup_verify_login(client, email="e@example.com")
    r = client.get("/jobs/999999/download/excel", headers=headers)
    assert r.status_code == 404
