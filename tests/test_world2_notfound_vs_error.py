"""
Regression tests for the job #10 false-negative bug.

fetch_one_world2() must distinguish a GENUINE absence (NCBI answered, the
accession isn't in db=nuccore) from a TRANSIENT failure (timeout / HTTP 429
rate-limit / 5xx). The original code collapsed both into a single None via
`except Exception: return None` and recorded every one as NOT_FOUND — which
mislabeled ~10% of a real 2000-accession job whose records all existed.

See the fetch-path analysis in the investigation of job #10.
"""
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root
import ena_pipeline as ep  # noqa: E402


@pytest.fixture(autouse=True)
def _no_retry_sleep(monkeypatch):
    # Keep these tests fast and deterministic: real retry backoff sleeps.
    monkeypatch.setattr(ep, "MAX_RETRIES", 2)
    monkeypatch.setattr(ep, "RETRY_DELAY", 0)


def test_transient_failure_is_error_not_notfound(monkeypatch):
    """An HTTP 429 (or any transport error) that survives all retries must be
    ERROR, never a false NOT_FOUND — the accession may well exist."""
    def boom(accession, session):
        raise requests.HTTPError("429 Client Error: Too Many Requests")
    monkeypatch.setattr(ep, "query_entrez_nucleotide", boom)

    row = ep.fetch_one_world2("PV403069.1", {})

    assert row["status"] == "ERROR"
    assert row["run_accession"] == "ERROR"
    assert "not confirmed absent" in row["source_database"]
    # It must NOT be recorded as a genuine absence.
    assert row["source_database"] != "Not found in NCBI Nucleotide"


def test_genuine_absence_is_notfound(monkeypatch):
    """NCBI answering with an empty idlist (query returns None) is the only
    thing that legitimately maps to NOT_FOUND."""
    monkeypatch.setattr(ep, "query_entrez_nucleotide", lambda accession, session: None)

    row = ep.fetch_one_world2("XX000000.1", {})

    assert row["status"] == "NOT_FOUND"
    assert row["source_database"] == "Not found in NCBI Nucleotide"


def test_transient_then_success_recovers(monkeypatch):
    """A transient failure on the first attempt followed by success must return
    OK — retries exist precisely so a blip doesn't become a permanent miss."""
    calls = {"n": 0}
    def flaky(accession, session):
        calls["n"] += 1
        if calls["n"] == 1:
            raise requests.exceptions.Timeout("read timed out")
        return {
            "accession": accession, "scientific_name": "Bos taurus", "tax_id": "9913",
            "title": "Bos taurus mitochondrion", "sequence_length": 16338,
            "molecule_type": "genomic", "submission_date": "2020/01/01",
            "fasta_sequence": ">x\nACGT", "record_type": "genbank_nucleotide",
        }
    monkeypatch.setattr(ep, "query_entrez_nucleotide", flaky)

    row = ep.fetch_one_world2("AF490528.1", {})

    assert row["status"] == "OK"
    assert row["species_in_db"] == "Bos taurus"
    assert calls["n"] == 2  # failed once, retried, succeeded
