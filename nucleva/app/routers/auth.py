# ─────────────────────────────────────────────────────────────────────────────
# AUTH ROUTES — /auth/signup, /auth/verify, /auth/login, /auth/me
# ─────────────────────────────────────────────────────────────────────────────
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import config, models, schemas
from ..auth import create_access_token, get_current_user, hash_password, verify_password
from ..database import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=schemas.SignupResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: schemas.SignupRequest, db: Session = Depends(get_db)):
    existing = db.query(models.User).filter(models.User.email == payload.email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists.",
        )

    # Invite-code gate — active only when codes are configured (empty set =
    # gate off, signup open as before). Read config.INVITE_CODES at call time
    # (not a module-level import) so it stays overridable in tests.
    gate_active = bool(config.INVITE_CODES)
    if gate_active and (payload.invite_code or "") not in config.INVITE_CODES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing invite code.",
        )

    user = models.User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        verification_token=models.generate_verification_token(),
        # Only recorded when the gate is active; its unique constraint enforces
        # single-use (see models.User.invite_code).
        invite_code=payload.invite_code if gate_active else None,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # When the gate is active, the only unique field that can collide here
        # (email was already checked above) is a reused invite code.
        detail = (
            "This invite code has already been used." if gate_active
            else "An account with this email already exists."
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
    db.refresh(user)

    # No real email service wired up yet (see docs/KNOWN_ISSUES.md K-022 /
    # DECISIONS.md D-023 for why that's deliberately deferred, not this pass).
    # The token is always printed server-side — console/log access is
    # operator-only, not a remote attack surface — so a beta operator can
    # read it from logs and relay it out-of-band to a hand-invited tester.
    #
    # It is only included in the HTTP response when a deployment has explicitly
    # opted in, via either config.DEV_MODE (local dev/tests) or
    # config.BETA_SELF_SERVE_VERIFICATION (the invite-gated beta, where testers
    # self-verify through the frontend's one-time "Verify your email" card).
    # Both are read live, not imported, so tests can toggle them. Returning the
    # token to any caller UNCONDITIONALLY was the actual vulnerability (K-022) —
    # it let any client self-verify with zero inbox access; gating it behind an
    # explicit, per-deployment opt-in keeps a public launch secure by default.
    verification_link = f"/auth/verify?token={user.verification_token}"
    print(f"[dev] Verification link for {user.email}: {verification_link}")

    expose_link = config.DEV_MODE or config.BETA_SELF_SERVE_VERIFICATION
    return schemas.SignupResponse(
        message="Account created. Verify your email to log in.",
        verification_link=verification_link if expose_link else None,
    )


@router.get("/verify")
def verify(token: str, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.verification_token == token).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification link.",
        )
    user.is_verified = True
    user.verification_token = None
    db.commit()
    return {"message": "Email verified. You can now log in."}


@router.post("/resend-verification", response_model=schemas.SignupResponse)
def resend_verification(payload: schemas.ResendVerificationRequest, db: Session = Depends(get_db)):
    """Regenerate and re-surface an unverified account's verification link.

    Fixes the dead-end where a user who reaches the login screen before
    verifying is told "verify your email first" with no way back to the link.
    Requires the correct password (same credential check as login) precisely
    because, in beta, the link is returned in the response — email alone must
    not be enough to obtain another account's activation link. Rotating the
    token on each resend also invalidates any previously shown link.
    """
    user = db.query(models.User).filter(models.User.email == payload.email).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
        )
    if user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This email is already verified — you can log in.",
        )

    user.verification_token = models.generate_verification_token()
    db.commit()
    db.refresh(user)

    # Same server-side print + same opt-in gate as signup: the token only ever
    # reaches the client under an explicit DEV_MODE / beta self-serve opt-in.
    verification_link = f"/auth/verify?token={user.verification_token}"
    print(f"[dev] Verification link (resent) for {user.email}: {verification_link}")

    expose_link = config.DEV_MODE or config.BETA_SELF_SERVE_VERIFICATION
    return schemas.SignupResponse(
        message="Verification link regenerated.",
        verification_link=verification_link if expose_link else None,
    )


@router.post("/login", response_model=schemas.TokenResponse)
def login(payload: schemas.LoginRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == payload.email).first()
    invalid_credentials = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Incorrect email or password.",
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        raise invalid_credentials
    if not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email before logging in.",
        )

    token = create_access_token(user.id)
    return schemas.TokenResponse(access_token=token)
@router.post("/demo-login", response_model=schemas.TokenResponse)
def demo_login(db: Session = Depends(get_db)):
    """Automatically log visitors into the shared demo account."""
    
    demo_email = "demo@nucleva.local"

    user = db.query(models.User).filter(
        models.User.email == demo_email
    ).first()

    if user is None:
        user = models.User(
            email=demo_email,
            password_hash=hash_password("nucleva-demo-account"),
            is_verified=True,
            verification_token=None,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    token = create_access_token(user.id)
    return schemas.TokenResponse(access_token=token)

@router.get("/me", response_model=schemas.UserOut)
def me(current_user: models.User = Depends(get_current_user)):
    return schemas.UserOut(
        id=current_user.id,
        email=current_user.email,
        is_verified=current_user.is_verified,
        created_at=current_user.created_at,
        trial_runs_used=current_user.trial_runs_used,
        trial_run_limit=current_user.trial_run_limit,
    )
