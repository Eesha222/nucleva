# ─────────────────────────────────────────────────────────────────────────────
# REQUEST / RESPONSE SCHEMAS
# ─────────────────────────────────────────────────────────────────────────────
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, field_validator


class SignupRequest(BaseModel):
    email: EmailStr
    password: str
    # Optional at the schema level; the router requires it only when the
    # invite-code gate is active (config.INVITE_CODES non-empty). Keeping it
    # optional here means gate-off signups (dev/tests) work unchanged.
    invite_code: str | None = None

    @field_validator("password")
    @classmethod
    def password_min_length(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters long.")
        return v


class SignupResponse(BaseModel):
    message: str
    # Only populated when config.DEV_MODE is true (see routers/auth.py::signup)
    # — None in a real deployment, where the token is printed server-side for
    # the operator to relay out-of-band instead, never returned to the client.
    verification_link: str | None = None


class ResendVerificationRequest(BaseModel):
    # Same shape as login on purpose: resending the verification link requires
    # proving ownership with the correct password, because in beta the link is
    # returned in the response body. Email alone must never be enough, or anyone
    # could pull an unverified account's activation link and take it over.
    email: EmailStr
    password: str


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
