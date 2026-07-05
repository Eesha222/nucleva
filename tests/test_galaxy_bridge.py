"""
Tests for galaxy_bridge.get_run_accessions (P9 in Fable Suggested.md).

The confirmed defect: the old filter excluded only the exact strings
"NOT_FOUND", "N/A", and "", so World 2/3/4 placeholder run_accession values
like "N/A (sequence record, not a run)" slipped through and were submitted to
Galaxy's fasterq-dump tool as if they were real run accessions. This test
locks in the pattern-based fix: anything starting with "N/A", equal to
"NOT_FOUND", or empty is excluded.
"""

import sys
from pathlib import Path

import pandas as pd

# Import from the repo root regardless of where pytest is invoked from.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from galaxy_bridge import get_run_accessions  # noqa: E402


def test_get_run_accessions_excludes_non_run_placeholders():
    df = pd.DataFrame({
        "run_accession": ["SRR123", "N/A (sequence record, not a run)", "NOT_FOUND"],
    })
    assert get_run_accessions(df) == ["SRR123"]
