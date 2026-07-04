# ─────────────────────────────────────────────────────────────────────────────
# REQUEST / RESPONSE SCHEMAS
# ─────────────────────────────────────────────────────────────────────────────
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, field_validator


class SignupRequest(BaseModel):
    email: EmailStr
    password: str

    @field_validator("password")
    @classmethod
    def password_min_length(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters long.")
        return v


class SignupResponse(BaseModel):
    message: str
    verification_link: str  # printed/returned in dev mode; would be emailed in prod


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: int
    email: str
    is_verified: bool
    created_at: datetime
    trial_runs_used: int
    trial_run_limit: int

    model_config = ConfigDict(from_attributes=True)


class JobAccessionOut(BaseModel):
    accession: str
    classification: str
    expected_species: str | None
    status: str
    result_data: list[dict] | None

    model_config = ConfigDict(from_attributes=True)


class JobOut(BaseModel):
    id: int
    filename: str
    status: str
    status_detail: str | None
    total_accessions: int
    created_at: datetime
    updated_at: datetime
    accessions: list[JobAccessionOut]

    model_config = ConfigDict(from_attributes=True)


class JobListItemOut(BaseModel):
    id: int
    filename: str
    status: str
    status_detail: str | None
    total_accessions: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
