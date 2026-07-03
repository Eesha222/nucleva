# ─────────────────────────────────────────────────────────────────────────────
# DATABASE MODELS
# ─────────────────────────────────────────────────────────────────────────────
import secrets
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Integer, String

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

    # Trial limit enforced server-side (Task 1 requirement #4) — counted only
    # when a job actually reaches the fetch step, not at submission time, so
    # it can't be bypassed by resubmitting a job that never ran.
    trial_runs_used = Column(Integer, default=0, nullable=False)

    # `jobs` relationship is added in Stage 2 once the Job model exists.


def generate_verification_token() -> str:
    return secrets.token_urlsafe(32)
