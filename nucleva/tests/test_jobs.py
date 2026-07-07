"""
Integration tests for Stage 2 of Task 1: file upload + job model +
accession classification. No live database fetching happens at this stage —
these tests only check that files are parsed, accessions classified, and
jobs/ownership are handled correctly.
"""
from pathlib import Path

from conftest import signup_verify_login

FIXTURES = Path(__file__).parent / "fixtures"


def _upload(client, headers, filename, content, content_type="text/plain"):
    return client.post(
        "/jobs/submit",
        headers=headers,
        files={"file": (filename, content, content_type)},
    )


def test_submit_requires_auth(client):
    r = _upload(client, {}, "mixed_accessions.txt", b"ERR1234567")
    assert r.status_code in (401, 403)


def test_submit_filename_path_traversal_blocked(client, tmp_path):
    """P2: a malicious upload filename must not write outside uploads/.

    `tmp_path` is the same object the `client` fixture used to build the
    per-test uploads dir, so we can inspect the real filesystem here.
    """
    headers = signup_verify_login(client, email="traversal@example.com")
    uploads_dir = tmp_path / "uploads"

    r = _upload(client, headers, "../../../../tmp/evil.txt", b"accession\nSRR12345678\n")
    assert r.status_code == 201  # accepted — classification finds the accession

    # The stored file must live directly inside uploads/, basenamed to evil.txt.
    stored = list(uploads_dir.glob("*_evil.txt"))
    assert len(stored) == 1
    assert stored[0].parent.resolve() == uploads_dir.resolve()

    # Nothing escaped: no evil.txt anywhere under tmp_path outside uploads/.
    escaped = [p for p in tmp_path.rglob("*evil.txt")
               if p.parent.resolve() != uploads_dir.resolve()]
    assert escaped == []


def test_submit_rejects_unsupported_extension(client):
    headers = signup_verify_login(client, email="b@example.com")
    r = _upload(client, headers, "photo.png", b"\x89PNG\r\n", content_type="image/png")
    assert r.status_code == 400
    assert "Unsupported file type" in r.json()["detail"]


def test_submit_rejects_file_with_no_accessions(client):
    headers = signup_verify_login(client, email="c@example.com")
    r = _upload(client, headers, "empty.txt", b"nothing useful in here")
    assert r.status_code == 400
    assert "No accessions found" in r.json()["detail"]


def test_submit_rejects_oversized_upload(client):
    """P3: an upload over MAX_UPLOAD_BYTES must be rejected, not read fully
    into memory."""
    from nucleva.app.routers.jobs import MAX_UPLOAD_BYTES

    headers = signup_verify_login(client, email="oversized@example.com")
    oversized = b"A" * (MAX_UPLOAD_BYTES + 1)
    r = _upload(client, headers, "huge.txt", oversized)
    assert r.status_code == 413
    assert "too large" in r.json()["detail"].lower()


def test_submit_rejects_too_many_accessions(client):
    """P3: a file expanding to more than MAX_ACCESSIONS_PER_JOB accessions
    must be rejected with a clear split-the-file message, and the uploaded
    file must not be left behind on disk."""
    from nucleva.app.routers.jobs import MAX_ACCESSIONS_PER_JOB

    headers = signup_verify_login(client, email="toomany@example.com")
    lines = "\n".join(f"SRR{1000000 + i}" for i in range(MAX_ACCESSIONS_PER_JOB + 1))
    r = _upload(client, headers, "too_many.txt", lines.encode())
    assert r.status_code == 400
    assert "beta limit" in r.json()["detail"]
    assert str(MAX_ACCESSIONS_PER_JOB) in r.json()["detail"]


def test_submit_creates_job_with_classified_accessions(client):
    headers = signup_verify_login(client, email="d@example.com")
    content = (FIXTURES / "mixed_accessions.txt").read_bytes()
    r = _upload(client, headers, "mixed_accessions.txt", content)
    assert r.status_code == 201
    body = r.json()

    assert body["filename"] == "mixed_accessions.txt"
    assert body["status"] == "queued"
    assert body["total_accessions"] == 4

    by_accession = {a["accession"]: a for a in body["accessions"]}
    assert by_accession["ERR1234567"]["classification"] == "sra_run"
    assert by_accession["NC_045512.2"]["classification"] == "refseq"
    assert by_accession["AB123456.1"]["classification"] == "genbank_nucleotide"
    assert by_accession["P12345"]["classification"] == "uniprot_protein"
    assert all(a["status"] == "queued" for a in body["accessions"])
    assert all(a["expected_species"] == "Sus scrofa" for a in body["accessions"])


def test_list_jobs_only_returns_own_jobs(client):
    headers_1 = signup_verify_login(client, email="user1@example.com")
    headers_2 = signup_verify_login(client, email="user2@example.com")
    content = (FIXTURES / "mixed_accessions.txt").read_bytes()

    _upload(client, headers_1, "mixed_accessions.txt", content)
    _upload(client, headers_2, "mixed_accessions.txt", content)

    r1 = client.get("/jobs/", headers=headers_1)
    r2 = client.get("/jobs/", headers=headers_2)
    assert len(r1.json()) == 1
    assert len(r2.json()) == 1
    assert r1.json()[0]["id"] != r2.json()[0]["id"]


def test_get_job_blocks_cross_user_access(client):
    owner_headers = signup_verify_login(client, email="owner@example.com")
    other_headers = signup_verify_login(client, email="other@example.com")
    content = (FIXTURES / "mixed_accessions.txt").read_bytes()

    submit_resp = _upload(client, owner_headers, "mixed_accessions.txt", content)
    job_id = submit_resp.json()["id"]

    owner_get = client.get(f"/jobs/{job_id}", headers=owner_headers)
    assert owner_get.status_code == 200

    other_get = client.get(f"/jobs/{job_id}", headers=other_headers)
    assert other_get.status_code == 404


def test_get_nonexistent_job_returns_404(client):
    headers = signup_verify_login(client, email="e@example.com")
    r = client.get("/jobs/999999", headers=headers)
    assert r.status_code == 404
