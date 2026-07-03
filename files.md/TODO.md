# TODO.md — Nucleva
> © 2026 Eesha Joshi. All rights reserved.
> Last updated: Day 3 — Core API Pipeline Integration

Tasks are organized by priority, development day, and category. See `KNOWN_ISSUES.md` for detailed explanations. See `ARCHITECTURE.md` for the current as-built state.

---

## ✅ Completed (Days 1–3)

### Day 1 — Foundation
- [x] Create project directory structure under `/scratch/nucleva/`
- [x] Set up Python virtual environment + install dependencies
- [x] Write `config.json` + `config_template.json`
- [x] Implement `app/config.py` — reads JSON config via Pydantic Settings
- [x] Implement `app/database.py` — SQLAlchemy engine + session factory
- [x] Implement `app/models.py` — `User` and `Job` ORM models with all fields
- [x] Implement `app/auth.py` — bcrypt hashing, JWT signing, trial-limit helpers
- [x] Implement `app/main.py` — FastAPI app, lifespan DB init, `/health` endpoint
- [x] Verified: server starts, DB file created, health check returns 200 OK

### Day 2 — Authentication System
- [x] Implement `app/schemas.py` — Pydantic schemas for signup, login, user, token
- [x] Implement `app/routers/auth.py` — signup, verify, login, `/auth/me` endpoints
- [x] Register auth router in `main.py` on `/auth` prefix
- [x] Verified: signup returns verification URL in console
- [x] Verified: `/auth/verify?token=...` activates account
- [x] Verified: `/auth/login` returns valid JWT
- [x] Verified: `/auth/me` returns user profile and trial status

### Day 3 — Core Pipeline Integration
- [x] Add `requests`, `pandas`, `openpyxl` to `requirements.txt`
- [x] Install new dependencies in venv
- [x] Create `app/pipeline/__init__.py`
- [x] Create `app/pipeline/classifier.py` — exact accession classification logic ported from `ena_pipeline.py`
- [x] Create `app/pipeline/file_reader.py` — .xlsx/.csv/.docx/.txt reader + species detection
- [x] Create `app/pipeline/runner.py` — job orchestration, status lifecycle, DB update
- [x] Create `app/routers/jobs.py` — submit, get status, list jobs endpoints + trial limit gate
- [x] Create `app/routers/__init__.py`
- [x] Register jobs router in `main.py` on `/jobs` prefix
- [x] Verified: smoke test — all 4 accession types across 3 worlds correctly classified
- [x] Updated `ARCHITECTURE.md` with Day 3 full file tree, API reference, DB schema, security notes
- [x] Updated `TODO.md` (this file)

---

## 🔲 Upcoming — Day 4: Async Fetch Workers

These are the actual ENA / NCBI SRA / DDBJ / UniProt network calls that resolve accessions to run metadata.

### High Priority
- [ ] **Implement World 1 ENA fetch** — query `https://www.ebi.ac.uk/ena/portal/api/filereport` with `result=read_run&fields=...`
- [ ] **Implement World 1 NCBI SRA fallback** — Entrez `esearch`+`efetch` for accessions not found in ENA
- [ ] **Implement World 1 DDBJ fallback** — query DDBJ for accessions not found in ENA or NCBI SRA
- [ ] **Implement World 2 NCBI Entrez fetch** — `efetch` for RefSeq, GenBank, Assembly, WGS records
- [ ] **Implement World 3 UniProt fetch** — `https://rest.uniprot.org/uniprotkb/{acc}.fasta`
- [ ] **Run all fetches in parallel** using `ThreadPoolExecutor` with `MAX_WORKERS=15` for World 1, `MAX_WORKERS_ENTREZ=3` for World 2 (NCBI rate limit: 3 req/sec without API key, 10/sec with key)
- [ ] **Implement per-accession retry logic** — 3 attempts per accession per database, 2-second delay between retries
- [ ] **Implement resume/checkpoint** — save progress to a per-job checkpoint file so an interrupted job can continue from where it left off
- [ ] **Store results in job record** — update `found_count`, `not_found_count`, `mismatch_count`, `output_path`
- [ ] **Generate Excel output** — 6-sheet workbook (All Results, Summary, For Galaxy, Species Breakdown, Species Mismatch, Not Found)

### Medium Priority
- [ ] **Implement species verification** — compare species returned by database against `expected_species` from input file; subspecies match rule (e.g. "Bos indicus indicus" counts as "Bos indicus")
- [ ] **Background task execution** — wrap fetch in `fastapi.BackgroundTasks` or `asyncio` so the `/jobs/submit` endpoint returns immediately with a `job_id`, and the job runs asynchronously; client polls `/jobs/{id}` for status
- [ ] **Fix `galaxy_bridge.py` Stage 5→8 ordering bug** — `resolve_reference_genome()` calls need a live Galaxy connection before running (See `KNOWN_ISSUES.md` K-001)

---

## 🔲 Upcoming — Day 5: Galaxy Integration

- [ ] **Port `galaxy_bridge.py` into `app/pipeline/galaxy.py`** — clean integration as a pipeline stage rather than a standalone script
- [ ] **Implement `POST /jobs/{id}/submit-to-galaxy`** — takes job results + Galaxy config, creates history, uploads run accessions, triggers fasterq-dump tool, optionally runs a saved workflow
- [ ] **Resolve `galaxy_connector.py` vs `galaxy_bridge.py` ambiguity** — one must be designated the authoritative version; the other archived (see `KNOWN_ISSUES.md`)
- [ ] **Implement email sending (SMTP)** — send real verification emails instead of printing the link to console; use `config.json` for SMTP credentials

---

## 🔲 Upcoming — Day 6: Frontend UI

- [ ] **Decide frontend technology** — Next.js / plain HTML+JS / React (pending design session)
- [ ] **Build login/signup page** with email + password form
- [ ] **Build job submission page** — file drag-and-drop upload + progress indicator
- [ ] **Build results viewer** — display the 6-sheet breakdown, filterable by world type and species match status
- [ ] **Build user dashboard** — trial usage meter, job history list with status badges

---

## 🔲 Upcoming — Deployment Phase

- [ ] **Switch from SQLite to PostgreSQL** for production (SQLite is fine for development only)
- [ ] **Set up HTTPS** with a reverse proxy (Nginx or Caddy)
- [ ] **Add rate limiting** on submit and login endpoints to prevent abuse
- [ ] **Configure a domain name** — not needed until deployment. Free options: Vercel subdomain, Railway.app, Render.com. Custom domain ($10–15/yr, needed before sharing with real users)
- [ ] **Set up environment variables** for production secrets instead of `config.json` on disk
- [ ] **Write `.gitignore`** — exclude `config.json`, `uploads/`, `*.db`, `venv/`, `__pycache__/`

---

## ⚠️ Technical Debt

- [ ] **No automated test suite** — all verification has been manual. Add pytest tests for: classifier edge cases, file reader round-trips, auth flow, trial limit enforcement
- [ ] **NCBI API key still missing from config** — the Desktop `ena_pipeline.py` still has this as an empty default string; the Nucleva version correctly reads from `config.json` but the key needs to be obtained and set for full World 2 throughput (10 req/sec vs. 3 req/sec)
- [ ] **Galaxy API key needs rotating** — any key that was ever typed in plaintext in a conversation must be treated as potentially exposed; rotate on the Galaxy account before using for real data
- [ ] **`galaxy_connector.py` legacy file** on Desktop — should be explicitly archived or deleted once `galaxy_bridge.py` is confirmed as the only authoritative Galaxy integration path
- [ ] **No `gitignore`** — needs to be set up before this project is ever put under version control

---

## 💡 Future Ideas

- [ ] **Multi-file parallel submission** — accept up to 10 files in a single API call and process them in parallel (matches `ena_pipeline.py`'s `--input file1 file2 file3` capability)
- [ ] **World 2/3 → Galaxy integration** — sequence/protein FASTA files submitted to Galaxy downstream workflows; currently only World 1 runs go to Galaxy
- [ ] **Admin analytics dashboard** — aggregate view of total users, jobs per day, geographic spread, error rates; visible only to the founder account
- [ ] **PDF support** — extract accessions from text-based PDFs via PyMuPDF (`fitz`); not included in the web API yet because it requires an extra binary dependency
- [ ] **PowerPoint / image OCR support** — very low priority; no real user has requested it yet

---

## Cross-References
- [`ARCHITECTURE.md`](ARCHITECTURE.md) — current as-built system design
- [`DECISIONS.md`](DECISIONS.md) — design decision log with rationale (D-001 onward)
- [`PROJECT_HISTORY.md`](PROJECT_HISTORY.md) — narrative chronological record
- [`KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md) — detailed write-up of all active bugs/gaps
- [`SECURITY.md`](docs/SECURITY.md) — API key and credential security notes
