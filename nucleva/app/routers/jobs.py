# ─────────────────────────────────────────────────────────────────────────────
# JOB ROUTES — POST /jobs/submit, GET /jobs/, GET /jobs/{job_id}
# ─────────────────────────────────────────────────────────────────────────────
"""
File upload + job creation + accession classification (Stage 2), and real
fetch execution (Stage 3). Submitting a job enqueues a FastAPI
BackgroundTask (run_job) that actually calls ENA/NCBI/DDBJ/Entrez/UniProt
for every accession — see nucleva/app/pipeline/runner.py for why
BackgroundTasks rather than asyncio.
"""
import secrets
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user
from ..config import UPLOADS_DIR
from ..database import get_db
from ..pipeline.classify import SUPPORTED_EXTENSIONS, classify_file
from ..pipeline.runner import run_job

router = APIRouter(prefix="/jobs", tags=["jobs"])

# filetype (URL path param) -> (Job column holding the path, download media type)
_DOWNLOAD_KINDS = {
    "excel": ("excel_path", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "fasta": ("fasta_path", "text/plain"),
}


@router.post("/submit", response_model=schemas.JobOut, status_code=status.HTTP_201_CREATED)
def submit_job(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    # No separate is_verified check needed here: /auth/login already refuses
    # to issue a token to an unverified user, so get_current_user() reaching
    # this point already guarantees a verified user.
    #
    # This is a UX nicety only — it saves uploading and classifying a file
    # for a job that would immediately be rejected — NOT the authoritative
    # enforcement. That happens atomically inside run_job() right before
    # fetching starts (see pipeline/runner.py), which is what actually
    # prevents two near-simultaneous submissions from both slipping through.
    if current_user.trial_runs_used >= current_user.trial_run_limit:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Trial limit reached — no runs remaining on your account.",
        )

    # Reduce the client-supplied filename to a bare basename before it ever
    # touches the filesystem. file.filename is attacker-controlled and Starlette
    # does not strip path components, so a name like "../../../../tmp/evil.txt"
    # would otherwise escape UPLOADS_DIR — the random token prefix only lands on
    # the first path segment, and later ".." segments still traverse up. See P2.
    safe_name = Path(file.filename or "upload").name   # drops any directory part
    safe_name = safe_name.lstrip(".") or "upload"      # no leading dots / empty

    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Supported: "
                   f"{', '.join(sorted(SUPPORTED_EXTENSIONS))}",
        )

    stored_path = UPLOADS_DIR / f"{secrets.token_hex(8)}_{safe_name}"
    # Defense in depth: never write outside UPLOADS_DIR even if the basename
    # step above is ever weakened.
    if UPLOADS_DIR.resolve() not in stored_path.resolve().parents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file name.",
        )
    with open(stored_path, "wb") as fh:
        fh.write(file.file.read())

    try:
        classified = classify_file(str(stored_path))
    except ValueError as e:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    if not classified:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No accessions found in this file.",
        )

    job = models.Job(
        user_id=current_user.id,
        filename=file.filename,
        stored_path=str(stored_path),
        status="queued",
        total_accessions=len(classified),
    )
    db.add(job)
    db.flush()  # assigns job.id before creating child rows

    for item in classified:
        db.add(models.JobAccession(
            job_id=job.id,
            accession=item["accession"],
            classification=item["classification"],
            expected_species=item["expected_species"],
            status="queued",
        ))

    db.commit()
    db.refresh(job)

    background_tasks.add_task(run_job, job.id)
    return job


@router.get("/", response_model=list[schemas.JobListItemOut])
def list_jobs(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    return (
        db.query(models.Job)
        .filter(models.Job.user_id == current_user.id)
        .order_by(models.Job.created_at.desc())
        .all()
    )


@router.get("/{job_id}", response_model=schemas.JobOut)
def get_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    job = db.query(models.Job).filter(models.Job.id == job_id).first()
    if job is None or job.user_id != current_user.id:
        # Same 404 whether the job doesn't exist or belongs to someone else —
        # don't leak which job IDs exist to other users.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return job


@router.get("/{job_id}/download/{filetype}")
def download_job_output(
    job_id: int,
    filetype: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    job = db.query(models.Job).filter(models.Job.id == job_id).first()
    if job is None or job.user_id != current_user.id:
        # Same 404-not-403 ownership pattern as GET /jobs/{job_id} — Task 1
        # acceptance criteria requires user B's JWT never reveal anything
        # about user A's job, including whether the job ID exists at all.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")

    if filetype not in _DOWNLOAD_KINDS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown file type '{filetype}'. Expected 'excel' or 'fasta'.",
        )

    column, media_type = _DOWNLOAD_KINDS[filetype]
    path_str = getattr(job, column)
    if not path_str or not Path(path_str).exists():
        if job.status in ("queued", "running"):
            detail = "This job hasn't finished processing yet."
        elif filetype == "fasta":
            detail = "This job has no FASTA output — no World 2/3 sequence records were found."
        else:
            detail = "No output file is available for this job."
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

    path = Path(path_str)
    download_name = f"{Path(job.filename).stem}_{filetype}{path.suffix}"
    return FileResponse(path, media_type=media_type, filename=download_name)
