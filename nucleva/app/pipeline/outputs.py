# ─────────────────────────────────────────────────────────────────────────────
# OUTPUT GENERATION — multi-sheet Excel + FASTA per job
# ─────────────────────────────────────────────────────────────────────────────
"""
Stage 4 of Task 1: builds the same DataFrame shape ena_pipeline.py's own
fetch_all() produces — one row per fetch result, already stored verbatim in
each JobAccession.result_data since Stage 3 — then reuses save_results()
completely unchanged to write a multi-sheet Excel file and (via Task 0's
corrected write_fasta_file()) a companion FASTA file for any World 2/3
sequence records. No new Excel/FASTA-writing logic lives here.

Files are written once, immediately after a job's fetch step finishes (see
pipeline/runner.py), to a per-user, per-job location — not regenerated on
every download request.
"""
import pandas as pd

from .. import models
from ..config import OUTPUTS_DIR
from .fetchers import save_results


def generate_outputs(job: models.Job) -> None:
    """
    Populates job.excel_path and job.fasta_path in place. Raises on failure
    (disk I/O, save_results() errors) — the caller decides what that means
    for job status; this function's only job is writing files.
    """
    all_records = [r for ja in job.accessions for r in (ja.result_data or [])]
    if not all_records:
        return  # nothing was ever fetched — e.g. a trial-limit-rejected job

    df = pd.DataFrame(all_records)
    has_species = any(ja.expected_species for ja in job.accessions)

    job_dir = OUTPUTS_DIR / str(job.user_id) / str(job.id)
    job_dir.mkdir(parents=True, exist_ok=True)
    excel_path = job_dir / "results.xlsx"

    save_results(df, str(excel_path), has_species)

    job.excel_path = str(excel_path)
    # save_results() only writes a FASTA file if there are World 2/3 records
    # with sequence data — check for it rather than assuming it exists.
    fasta_path = excel_path.with_name(excel_path.stem + "_sequences.fasta")
    job.fasta_path = str(fasta_path) if fasta_path.exists() else None
