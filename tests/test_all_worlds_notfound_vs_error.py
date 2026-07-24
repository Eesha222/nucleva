"""
Regression tests extending the job #10 false-negative fix to every fetch path:
World 1 (ENA/NCBI SRA/DDBJ), World 3 (UniProt), World 4 (RefSeq protein), and
Assembly.

The invariant under test, per path:
  - a GENUINE empty answer (the query returns None) -> status NOT_FOUND
  - a TRANSIENT failure that never resolves (the query raises) -> status ERROR

Before this fix every path had `except Exception: return None`, which collapsed
both into a silent NOT_FOUND. See docs/KNOWN_ISSUES.md.
"""
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root
import ena_pipeline as ep  # noqa: E402


@pytest.fixture(autouse=True)
def _fast_retries(monkeypatch):
    monkeypatch.setattr(ep, "MAX_RETRIES", 2)
    monkeypatch.setattr(ep, "RETRY_DELAY", 0)


def _timeout(*a, **k):
    raise requests.exceptions.Timeout("read timed out")


def _empty(*a, **k):
    return None


# ── World 4: RefSeq protein ───────────────────────────────────────────────────
def test_world4_protein_transient_is_error(monkeypatch):
    monkeypatch.setattr(ep, "query_entrez_protein", _timeout)
    row = ep.fetch_one_refseq_protein("NP_000001.1", {})
    assert row["status"] == "ERROR"
    assert "not confirmed absent" in row["source_database"]


def test_world4_protein_genuine_is_notfound(monkeypatch):
    monkeypatch.setattr(ep, "query_entrez_protein", _empty)
    row = ep.fetch_one_refseq_protein("NP_999999.9", {})
    assert row["status"] == "NOT_FOUND"
    assert row["source_database"] == "Not found in NCBI Protein"


# ── Assembly ──────────────────────────────────────────────────────────────────
def test_assembly_transient_is_error(monkeypatch):
    monkeypatch.setattr(ep, "query_entrez_assembly", _timeout)
    row = ep.fetch_one_assembly("GCF_000001405.40", {})
    assert row["status"] == "ERROR"
    assert "not confirmed absent" in row["source_database"]
    assert "ftp_path" in row  # shape parity with the OK/NOT_FOUND rows


def test_assembly_genuine_is_notfound(monkeypatch):
    monkeypatch.setattr(ep, "query_entrez_assembly", _empty)
    row = ep.fetch_one_assembly("GCF_000000000.0", {})
    assert row["status"] == "NOT_FOUND"
    assert row["source_database"] == "Not found in NCBI Assembly"


# ── World 3: UniProt ──────────────────────────────────────────────────────────
def test_world3_uniprot_transient_is_error(monkeypatch):
    monkeypatch.setattr(ep, "query_uniprot", _timeout)
    row = ep.fetch_one_world3("P69905", {})
    assert row["status"] == "ERROR"
    assert "not confirmed absent" in row["source_database"]


def test_world3_uniprot_genuine_is_notfound(monkeypatch):
    # A real UniProt 404 makes query_uniprot return None (not raise).
    monkeypatch.setattr(ep, "query_uniprot", _empty)
    row = ep.fetch_one_world3("X0X0X0", {})
    assert row["status"] == "NOT_FOUND"
    assert row["source_database"] == "Not found in UniProt"


# ── World 1: ENA -> NCBI SRA -> DDBJ ─────────────────────────────────────────
def test_world1_all_transient_is_error(monkeypatch):
    monkeypatch.setattr(ep, "query_ena", _timeout)
    monkeypatch.setattr(ep, "query_ncbi", _timeout)
    monkeypatch.setattr(ep, "query_ddbj", _timeout)
    rows = ep.fetch_one("SRR000001", {}, session=None)
    assert rows[0]["status"] == "ERROR"
    assert "not confirmed absent" in rows[0]["source_database"]


def test_world1_all_empty_is_notfound(monkeypatch):
    monkeypatch.setattr(ep, "query_ena", _empty)
    monkeypatch.setattr(ep, "query_ncbi", _empty)
    monkeypatch.setattr(ep, "query_ddbj", _empty)
    rows = ep.fetch_one("SRR999999", {}, session=None)
    assert rows[0]["status"] == "NOT_FOUND"
    assert rows[0]["source_database"] == "Not found in ENA / NCBI / DDBJ"


def test_world1_one_transient_others_empty_is_error(monkeypatch):
    # ENA errors transiently; SRA and DDBJ give a clean "not here". Because ENA
    # never gave a verdict, this must NOT be reported as a confirmed absence.
    monkeypatch.setattr(ep, "query_ena", _timeout)
    monkeypatch.setattr(ep, "query_ncbi", _empty)
    monkeypatch.setattr(ep, "query_ddbj", _empty)
    rows = ep.fetch_one("SRR123456", {}, session=None)
    assert rows[0]["status"] == "ERROR"


def test_world1_falls_through_to_second_db_on_transient(monkeypatch):
    # ENA errors, but NCBI SRA has it -> OK via fallback, no error surfaced.
    monkeypatch.setattr(ep, "query_ena", _timeout)
    monkeypatch.setattr(ep, "query_ncbi",
                        lambda acc, sess: [{"run_accession": "SRR123456",
                                            "scientific_name": "Homo sapiens"}])
    monkeypatch.setattr(ep, "query_ddbj", _empty)
    rows = ep.fetch_one("SRR123456", {}, session=None)
    assert rows[0]["status"] == "OK"
    assert rows[0]["source_database"] == "NCBI SRA"
