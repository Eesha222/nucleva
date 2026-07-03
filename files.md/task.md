# Tasks — Nucleva Project

## Day 1 — Foundation ✅
- [x] Create project directories and skeleton structure
- [x] Create config files (`config.json`, `config_template.json`)
- [x] Create `requirements.txt` with FastAPI & SQLAlchemy dependencies
- [x] Create application files:
  - [x] `app/__init__.py`
  - [x] `app/config.py` (reads config.json)
  - [x] `app/database.py` (SQLite connection engine)
  - [x] `app/models.py` (User & Job SQLAlchemy models)
  - [x] `app/auth.py` (Drafted auth helpers & trial checks)
  - [x] `app/main.py` (FastAPI app & health check endpoint)
- [x] Verify the foundation:
  - [x] Initialize python virtual environment
  - [x] Install dependencies
  - [x] Run FastAPI uvicorn server
  - [x] Verify database file creation
  - [x] Test the health check endpoint

## Day 2 — Authentication System ✅
- [x] Create `app/schemas.py` with Pydantic validation models
- [x] Create `app/routers/auth.py` with signup, login, verify, and user profile endpoints
- [x] Modify `app/main.py` to register the auth router
- [x] Verify the authentication system:
  - [x] Start FastAPI uvicorn server
  - [x] Test signup endpoint and verify console link output
  - [x] Test email verification endpoint
  - [x] Test login endpoint and obtain JWT token
  - [x] Test access-restricted profile endpoint (`/auth/me`)

## Day 3 — Core API Pipeline Integration ✅
- [x] Update `requirements.txt` to add pipeline dependencies (`requests`, `pandas`, `openpyxl`)
- [x] Create `app/routers/__init__.py`
- [x] Create `app/pipeline/` subdirectory
  - [x] `app/pipeline/__init__.py`
  - [x] `app/pipeline/classifier.py` — accession classification logic (World 1/2/3)
  - [x] `app/pipeline/file_reader.py` — Excel/CSV/DOCX/TXT accession extraction
  - [x] `app/pipeline/runner.py` — orchestrates parse jobs with trial-limit enforcement
- [x] Create `app/routers/jobs.py` — job submission and status endpoints
- [x] Update `app/main.py` to register the jobs router
- [x] Update all MD project documentation files with full technical detail
- [x] Verify the pipeline integration:
  - [x] Smoke test: all 4 accession types across 3 worlds correctly classified ✅
  - [x] All pipeline modules import cleanly ✅
  - [x] `PROJECT_HISTORY.md` — Sessions 13/14/15 added
  - [x] `ARCHITECTURE.md` — fully rewritten for Day 3 state
  - [x] `TODO.md` — fully updated with Day 4/5/6/Deployment roadmap
