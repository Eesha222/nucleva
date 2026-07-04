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
"""
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

from .. import models
from ..database import SessionLocal
from .fetchers import MAX_WORKERS, fetch_one_routed


def _fetch_safe(accession: str, expected_species: dict, session: requests.Session):
    """Runs in a worker thread. Never raises — an unexpected failure becomes
    a per-accession "error" result instead of crashing the whole job."""
    try:
        records = fetch_one_routed(accession, expected_species, session)
    except Exception as e:
        return "error", [{"sample_accession": accession, "status": "ERROR", "error": str(e)}]
    found = any(r.get("status") == "OK" for r in records)
    return ("found" if found else "not_found"), records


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
    statuses = {ja.status for ja in accessions.values()}
    if statuses == {"found"}:
        job.status = "completed"
    elif "found" not in statuses:
        job.status = "failed"
    else:
        job.status = "partial"
    db.commit()


def run_job(job_id: int) -> None:
    db = SessionLocal()
    try:
        job = db.query(models.Job).filter(models.Job.id == job_id).first()
        if job is None:
            return  # job was deleted before this background task ran

        job.status = "running"
        db.commit()

        try:
            _fetch_all_accessions(db, job)
        except Exception as e:
            # Whatever else goes wrong, never leave a job stuck on "running"
            # forever — a tester would just see an unexplained spinner.
            print(f"[nucleva] Job {job_id} crashed during fetch: {e}")
            job.status = "failed"
            db.commit()
    finally:
        db.close()
