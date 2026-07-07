# ─────────────────────────────────────────────────────────────────────────────
# NUCLEVA — FastAPI application entrypoint
# ─────────────────────────────────────────────────────────────────────────────
"""
Run from the ena_pipeline/ repo root (so `nucleva.app.pipeline.fetchers` can
import the sibling ena_pipeline.py module directly — see Task 1 Stage 3):

    uvicorn nucleva.app.main:app --reload --port 8089
"""
from fastapi import FastAPI

from .database import Base, engine
from .pipeline.fetchers import NCBI_API_KEY
from .routers import auth as auth_router
from .routers import jobs as jobs_router

Base.metadata.create_all(bind=engine)

if not NCBI_API_KEY:
    # Not fatal — Entrez calls still work, just throttled to 3/sec instead of
    # 10/sec (see ena_pipeline.py's entrez_rate_limiter). Silent under-throttling
    # was exactly the failure mode K-025 flagged, so surface it at startup
    # instead of only finding out from slow World 2/3 fetches later.
    print(
        "⚠️  NCBI_API_KEY not set — Entrez requests will be rate-limited to "
        "3/sec instead of 10/sec. Set the NCBI_API_KEY environment variable "
        "(preferred) or ncbi.api_key in config.json before real beta traffic."
    )

app = FastAPI(title="Nucleva", version="0.1.0")

app.include_router(auth_router.router)
app.include_router(jobs_router.router)


@app.get("/health")
def health():
    return {"status": "healthy"}
