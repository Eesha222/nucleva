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
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user
from ..config import UPLOADS_DIR
from ..database import get_db
from ..pipeline.classify import SUPPORTED_EXTENSIONS, classify_file
from ..pipeline.runner import run_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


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
    ext = Path(file.filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Supported: "
                   f"{', '.join(sorted(SUPPORTED_EXTENSIONS))}",
        )

    stored_path = UPLOADS_DIR / f"{secrets.token_hex(8)}_{file.filename}"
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
