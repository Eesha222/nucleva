# ─────────────────────────────────────────────────────────────────────────────
# DATABASE MODELS
# ─────────────────────────────────────────────────────────────────────────────
import secrets
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from .config import TRIAL_RUN_LIMIT
from .database import Base


def _utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    is_verified = Column(Boolean, default=False, nullable=False)
    verification_token = Column(String, unique=True, index=True, nullable=True)
    created_at = Column(DateTime, default=_utcnow, nullable=False)

    # Trial limit enforced server-side (Task 1 requirement #4) — reserved
    # atomically at the fetch step (see pipeline/runner.py), not at job
    # submission, so it can't be bypassed by resubmitting a job that never
    # ran. Refunded if the fetch step crashes due to an internal error (not
    # a limit rejection, not a genuine not-found result).
    trial_runs_used = Column(Integer, default=0, nullable=False)
    # Per-user limit, snapshotted from config.TRIAL_RUN_LIMIT at signup time
    # rather than read live from config on every check. This is what makes
    # grandfathering possible: early beta testers who sign up while the
    # config default is still e.g. 5 keep 5 forever, even after the config
    # default is later lowered for everyone who signs up afterward.
    trial_run_limit = Column(Integer, default=lambda: TRIAL_RUN_LIMIT, nullable=False)

    # Invite code this account was created with, when the signup invite-code
    # gate is active (config.INVITE_CODES non-empty). The unique constraint is
    # what enforces single-use: a second signup with the same code raises an
    # IntegrityError. Nullable, and multiple NULLs are allowed as distinct by
    # both SQLite and Postgres, so gate-off accounts (invite_code = None) are
    # unaffected.
    invite_code = Column(String, unique=True, nullable=True)

    jobs = relationship("Job", back_populates="user", cascade="all, delete-orphan")


def generate_verification_token() -> str:
    return secrets.token_urlsafe(32)


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    filename = Column(String, nullable=False)  # original name as uploaded
    stored_path = Column(String, nullable=False)  # location under nucleva/uploads/
    # Lifecycle per PHASE0_BRIEF Task 1 requirement #3: queued -> running ->
    # completed | failed | partial. Stage 2 only ever creates "queued" jobs —
    # Stage 3 is what drives the rest of this lifecycle.
    status = Column(String, default="queued", nullable=False)
    # Plain-language reason for a job-level failure (trial limit reached,
    # internal crash, output generation failure) — None for normal
    # completed/partial jobs. Per-accession failure detail already lives in
    # JobAccession.result_data; this is the job-level equivalent.
    status_detail = Column(String, nullable=True)
    total_accessions = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)
    # Set once Stage 4 output generation succeeds; None until then (or
    # permanently, if the job never reached a state where output makes sense).
    excel_path = Column(String, nullable=True)
    # None if the job genuinely has no World 2/3 sequence records to export,
    # not just "not generated yet" — check excel_path/status to distinguish.
    fasta_path = Column(String, nullable=True)

    user = relationship("User", back_populates="jobs")
    accessions = relationship(
        "JobAccession",
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobAccession.id",
    )


class JobAccession(Base):
    __tablename__ = "job_accessions"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=False, index=True)
    accession = Column(String, nullable=False)
    classification = Column(String, nullable=False)  # classify_accession() result
    expected_species = Column(String, nullable=True)  # from the uploaded file, if present
    # Per-accession status (Task 1 requirement #3: found / not_found / error),
    # kept separate from Job.status so a job with a few failures isn't marked
    # fully failed. Stays "queued" until Stage 3 actually fetches it.
    status = Column(String, default="queued", nullable=False)
    # Raw result row(s) from fetch_one_routed() (or a synthesized error row) —
    # a list of dicts, stored as-is. Populated once Stage 3 fetches this
    # accession; None until then.
    result_data = Column(JSON, nullable=True)

    job = relationship("Job", back_populates="accessions")
