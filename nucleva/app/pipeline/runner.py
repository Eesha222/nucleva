# ─────────────────────────────────────────────────────────────────────────────
# JOB RUNNER — executes a job's fetch step in the background
# ─────────────────────────────────────────────────────────────────────────────
"""
Stage 3 of Task 1: runs via FastAPI BackgroundTasks rather than asyncio,
because the reused fetch logic (requests + ThreadPoolExecutor, unchanged
from ena_pipeline.py) is synchronous, blocking I/O — calling it directly
inside an async endpoint would block the event loop for every other
request. BackgroundTasks hands a sync function like this one to
Starlette's threadpool instead, which is simplest and adequate for
beta-scale concurrency (PHASE0_BRIEF Task 1 requirement #2).

A background task gets its own DB session, opened here — it can't reuse
the request's session, which is already closed by the time this runs.

Concurrency note: worker threads only perform the network fetch itself
(pure function, no DB access). All database writes happen back on this
function's own thread, one at a time, as each future completes —
SQLAlchemy sessions aren't safe for concurrent use from multiple threads.

Trial-limit accounting (Task 1 requirement #4, Stage 4): a trial run is
reserved atomically, in the database, before any fetching starts — this is
what makes it impossible to bypass via two near-simultaneous submissions
from the same user (the database serializes the conditional UPDATE, not a
Python-side read-then-write). If the fetch step then crashes due to an
internal error (not a real fetch outcome — see the two try/except blocks in
run_job()), that reservation is refunded, since the user shouldn't lose a
trial run to our own bug. A crash during output generation, after fetching
already succeeded, is NOT refunded — real external API cost was already
incurred by that point.
"""
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy import update

from .. import models
from ..database import SessionLocal
from .fetchers import MAX_WORKERS, fetch_one_routed
from .outputs import generate_outputs


def _reserve_trial_run(db, user_id: int) -> bool:
    """
    Atomically increments trial_runs_used only if still under the user's own
    trial_run_limit, in one conditional UPDATE. Returns whether it succeeded.
    Safe under concurrent job submissions from the same user — the database
    enforces the check, not a Python-side read-then-write.
    """
    result = db.execute(
        update(models.User)
        .where(models.User.id == user_id, models.User.trial_runs_used < models.User.trial_run_limit)
        .values(trial_runs_used=models.User.trial_runs_used + 1)
    )
    db.commit()
    return result.rowcount > 0


def _refund_trial_run(db, user_id: int) -> None:
    """Compensating decrement for a job that reserved a trial run but then
    crashed due to an internal error before completing a real fetch attempt.
    Floor-protected at 0 the same way the reservation is capped at the limit."""
    db.execute(
        update(models.User)
        .where(models.User.id == user_id, models.User.trial_runs_used > 0)
        .values(trial_runs_used=models.User.trial_runs_used - 1)
    )
    db.commit()


def _fetch_safe(accession: str, expected_species: dict, session: requests.Session):
    """Runs in a worker thread. Never raises — an unexpected failure becomes
    a per-accession "error" result instead of crashing the whole job."""
    try:
        records = fetch_one_routed(accession, expected_species, session)
    except Exception as e:
        return "error", [{"sample_accession": accession, "status": "ERROR", "error": str(e)}]
    # Distinguish three outcomes, not two: a record now carries status="ERROR"
    # when the fetch hit a transient failure (timeout / HTTP 429 / 5xx) that
    # couldn't be confirmed as a genuine absence — that must count as "error",
    # not "not_found", or we'd reintroduce the job #10 mislabel.
    if any(r.get("status") == "OK" for r in records):
        return "found", records
    if any(r.get("status") == "ERROR" for r in records):
        return "error", records
    return "not_found", records


def _fetch_all_accessions(db, job: models.Job) -> None:
    accessions = {ja.id: ja for ja in job.accessions}
    expected_species = {
        ja.accession: ja.expected_species
        for ja in accessions.values() if ja.expected_species
    }

    # Shared session with a connection pool sized for MAX_WORKERS concurrent
    # threads — mirrors ena_pipeline.py's own fetch_all() setup.
    session = requests.Session()
    adapter = requests.adapters.HTTPAdapter(
        pool_connections=MAX_WORKERS, pool_maxsize=MAX_WORKERS, max_retries=0
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)

    try:
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            future_map = {
                executor.submit(_fetch_safe, ja.accession, expected_species, session): ja_id
                for ja_id, ja in accessions.items()
            }
            for future in as_completed(future_map):
                ja = accessions[future_map[future]]
                outcome, records = future.result()
                ja.status = outcome
                ja.result_data = records
                db.commit()
    finally:
        session.close()

    # Per PHASE0_BRIEF requirement #3: a job with some failures is "partial",
    # not "failed" — only mark "failed" if literally nothing was found.
    #
    # status_detail is always populated with the extraction/fetch outcome so the
    # result is never silent to the API user (Task 2: silent failures must be
    # surfaced). total_accessions on the job already surfaces how many accessions
    # were extracted from the file; this adds the fetch breakdown, so a job that
    # ends "failed" tells the user *why* instead of showing a bare status (the
    # messy3 prose-file case — see TASK2_STRESS_TEST_REPORT.md).
    outcomes = [ja.status for ja in accessions.values()]
    total = len(outcomes)
    n_found = sum(1 for s in outcomes if s == "found")
    n_not_found = sum(1 for s in outcomes if s == "not_found")
    n_error = sum(1 for s in outcomes if s == "error")
    err_note = f", {n_error} errored" if n_error else ""

    unique = set(outcomes)
    if unique == {"found"}:
        job.status = "completed"
        job.status_detail = f"All {total} accession(s) returned data."
    elif "found" not in unique:
        job.status = "failed"
        job.status_detail = (
            f"None of the {total} accession(s) extracted from this file returned "
            f"data ({n_not_found} not found{err_note}). Check the accessions are "
            f"valid and that each cell's accessions were separated as expected."
        )
    else:
        job.status = "partial"
        job.status_detail = (
            f"{n_found} of {total} accession(s) returned data; "
            f"{n_not_found} not found{err_note}."
        )
    db.commit()


def run_job(job_id: int) -> None:
    db = SessionLocal()
    try:
        job = db.query(models.Job).filter(models.Job.id == job_id).first()
        if job is None:
            return  # job was deleted before this background task ran

        if not _reserve_trial_run(db, job.user_id):
            job.status = "failed"
            job.status_detail = "Trial limit reached — no runs remaining on your account."
            db.commit()
            return  # zero external API calls for a trial-limit-rejected job

        job.status = "running"
        db.commit()

        try:
            _fetch_all_accessions(db, job)
        except Exception as e:
            # Whatever else goes wrong, never leave a job stuck on "running"
            # forever — a tester would just see an unexplained spinner. This
            # is a genuine internal error, not a fetch outcome, so refund the
            # trial run reserved above rather than charging the user for a
            # bug on our side.
            print(f"[nucleva] Job {job_id} crashed during fetch: {e}")
            job.status = "failed"
            job.status_detail = "Internal error while fetching — please try again."
            _refund_trial_run(db, job.user_id)
            db.commit()
            return

        try:
            generate_outputs(job)
            db.commit()
        except Exception as e:
            # Fetching already succeeded and spent real external API calls by
            # this point, so this is NOT refunded — only a crash during the
            # fetch step itself is.
            print(f"[nucleva] Job {job_id} crashed during output generation: {e}")
            job.status = "failed"
            job.status_detail = "Fetching succeeded but preparing your results failed — please contact support."
            db.commit()
    finally:
        db.close()
