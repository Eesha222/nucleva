# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────
"""
Loads nucleva/config.json (gitignored, holds real secrets) with a fallback to
a dev-only default so a fresh checkout runs immediately without setup.

Mirrors ena_pipeline.py's own config.json / config_template.json pattern:
keep secrets out of code, keep a shareable template in the repo.
"""
import json
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # nucleva/
CONFIG_PATH = BASE_DIR / "config.json"
DB_PATH = BASE_DIR / "nucleva.db"
UPLOADS_DIR = BASE_DIR / "uploads"
OUTPUTS_DIR = BASE_DIR / "outputs"

_DEV_DEFAULT_SECRET = "dev-only-insecure-secret-" + secrets.token_hex(8)


def _load_config() -> dict:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            return json.load(f)
    print(
        "⚠️  nucleva/config.json not found — using a generated dev-only JWT "
        "secret. Copy config_template.json to config.json and set a real "
        "secret_key before this app is exposed to real users (see Task 3: "
        "rotate secrets before beta)."
    )
    return {}


_cfg = _load_config()

SECRET_KEY: str = _cfg.get("secret_key") or _DEV_DEFAULT_SECRET
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES: int = _cfg.get("access_token_expire_minutes", 60)
# Default trial-run limit for NEW signups only — snapshotted onto each
# User.trial_run_limit at signup time (see models.py), not read live on every
# check. Changing this later never affects already-created accounts, which
# is exactly what makes grandfathering early beta testers at a higher limit
# possible: sign them up while this is still e.g. 5, then lower it here for
# everyone who signs up afterward.
TRIAL_RUN_LIMIT: int = _cfg.get("trial_run_limit", 5)

# Invite-code gate for signup. The gate is ACTIVE only when this set is
# non-empty — an empty list (the default in a fresh checkout / dev / tests)
# leaves signup open exactly as before, so nothing here changes existing
# behavior until you actually populate invite_codes in config.json for the
# beta. One code is single-use (enforced by a unique column on User).
INVITE_CODES: set = set(_cfg.get("invite_codes", []))

# Controls whether POST /auth/signup returns the real email-verification
# token/link in its JSON response body. Defaults to False (secure by
# default) — a real deployment must not leak this, since any client that
# received it could self-verify with no inbox access at all (see
# docs/KNOWN_ISSUES.md K-022). The token is still printed server-side
# regardless of this flag (console/log access is operator-only, not a
# remote attack surface), which is how a hand-invited beta with no email
# service wired up yet actually verifies real testers: the operator reads
# the token from server logs and relays it out-of-band. Local dev/tests
# set this True explicitly (see nucleva/tests/conftest.py) to keep the
# convenient in-response token for iterating without a mail server.
DEV_MODE: bool = _cfg.get("dev_mode", False)

# Beta self-service email verification. When true, POST /auth/signup returns the
# verification link in its response so the frontend can display it once, right
# after signup (see nucleva/app/static/index.html). This is a DELIBERATE product
# decision for the invite-gated beta, which has no mail server wired up yet: an
# operator-relayed, out-of-band token (the DEV_MODE=False path) is the right
# posture for a public launch, but not usable for a hands-on beta where testers
# self-verify. It is a distinct, explicitly-named flag rather than a reuse of
# DEV_MODE precisely so this intent is legible: production stays secure by
# default (both flags false -> no token ever returned to a client, per K-022),
# and enabling self-serve verification is an auditable, documented choice made
# per-deployment in config.json. See docs/DECISIONS.md and docs/KNOWN_ISSUES.md.
BETA_SELF_SERVE_VERIFICATION: bool = _cfg.get("beta_self_serve_verification", False)

DATABASE_URL = f"sqlite:///{DB_PATH}"

UPLOADS_DIR.mkdir(exist_ok=True)
OUTPUTS_DIR.mkdir(exist_ok=True)
