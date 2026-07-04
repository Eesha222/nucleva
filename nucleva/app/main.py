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
from .routers import auth as auth_router
from .routers import jobs as jobs_router

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Nucleva", version="0.1.0")

app.include_router(auth_router.router)
app.include_router(jobs_router.router)


@app.get("/health")
def health():
    return {"status": "healthy"}
