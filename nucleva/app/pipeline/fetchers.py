# ─────────────────────────────────────────────────────────────────────────────
# FETCH BRIDGE — reuses the Phase 1 CLI's fetch dispatch logic
# ─────────────────────────────────────────────────────────────────────────────
"""
Stage 3 of Task 1: thin bridge onto ena_pipeline.py's fetch_one_routed(),
which already dispatches World 1 (ENA -> NCBI SRA -> DDBJ), World 2 (NCBI
Entrez), and World 3 (UniProt) accessions to the correct fetch path and
returns a uniformly-shaped result list. Reused directly rather than
duplicated (PHASE0_BRIEF Task 1 requirement #1) — same import pattern as
Stage 2's classify.py.

fetch_one_routed()'s World 2 path already goes through ena_pipeline.py's
module-level entrez_rate_limiter, so importing it here is what makes that
limiter genuinely global across every job from every user: this module
(and therefore ena_pipeline.py) is only ever loaded once per running
FastAPI process.

Stage 4 also reuses save_results() (multi-sheet Excel + Task 0's corrected
FASTA writer) unchanged — see pipeline/outputs.py.
"""
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ena_pipeline import MAX_WORKERS, NCBI_API_KEY, fetch_one_routed, save_results  # noqa: E402
