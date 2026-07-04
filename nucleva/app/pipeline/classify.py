# ─────────────────────────────────────────────────────────────────────────────
# CLASSIFICATION BRIDGE — reuses the Phase 1 CLI's file reading + classification
# ─────────────────────────────────────────────────────────────────────────────
"""
Stage 2 of Task 1: no live database fetching happens here. This module only
extracts accessions from an uploaded file and classifies each one, reusing
ena_pipeline.py's read_input_file() / classify_accession() rather than
duplicating that logic (per PHASE0_BRIEF Task 1 requirement #1).
"""
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ena_pipeline import classify_accession, read_input_file  # noqa: E402

SUPPORTED_EXTENSIONS = {".xlsx", ".xls", ".csv", ".tsv", ".ods", ".docx", ".pdf", ".txt"}


def classify_file(filepath: str) -> list[dict]:
    """
    Returns one dict per accession found in the file:
      {"accession": ..., "classification": ..., "expected_species": ... or None}

    read_input_file() calls sys.exit() on unrecoverable parse errors (it's
    written for CLI use, where that's the right behavior) — inside a running
    web server that would kill the process instead of just failing this one
    request, so it's converted into a catchable error here rather than
    changing the shared CLI function's behavior.
    """
    try:
        accessions, expected_species = read_input_file(filepath)
    except SystemExit as e:
        raise ValueError(
            "Could not extract any accessions from this file — check that it "
            "has a recognizable accession column (Excel/CSV/TSV/ODS) or "
            "contains accession numbers in its text (Word/PDF/txt)."
        ) from e

    return [
        {
            "accession": acc,
            "classification": classify_accession(acc),
            "expected_species": expected_species.get(acc),
        }
        for acc in accessions
    ]
