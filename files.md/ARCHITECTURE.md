# ARCHITECTURE.md — Nucleva
> © 2026 Eesha Joshi. All rights reserved.
> Last updated: Day 3 — Core API Pipeline Integration

This document describes the **as-built** technical architecture of Nucleva as it exists at the end of each development day. For design rationale and trade-offs, see `DECISIONS.md`. For known gaps, see `KNOWN_ISSUES.md`.

---

## Overview

Nucleva is a FastAPI web backend that wraps the production-validated `ena_pipeline.py` accession resolution logic into a secure, multi-user API service. The project is being built in phases:

| Phase | Status |
|-------|--------|
| Day 1 — Foundation (folders, DB, config, health check) | ✅ Complete |
| Day 2 — Authentication (signup, verify, login, JWT) | ✅ Complete |
| Day 3 — Pipeline Integration (file upload, classify, job tracking) | ✅ Complete |
| Day 4 — Async Fetch Workers (ENA/NCBI/DDBJ real queries) | 🔲 Upcoming |
| Day 5 — Galaxy Bridge (submit runs to Galaxy) | 🔲 Upcoming |
| Day 6 — Frontend UI | 🔲 Upcoming |

---

## Project File Tree (as of Day 3)

```
nucleva/
├── config.json              ← Runtime config (API keys, secrets) — NEVER commit
├── config_template.json     ← Safe copy-and-fill template for new devs
├── requirements.txt         ← All Python dependencies (pinned minimums)
├── nucleva.db               ← SQLite database (auto-created on first run)
├── uploads/                 ← Per-user uploaded files (auto-created)
│   └── <user_id>/
│       └── <timestamp>_<filename>
├── venv/                    ← Python virtual environment (git-ignored)
└── app/
    ├── __init__.py
    ├── main.py              ← FastAPI app, router registration, lifespan hooks
    ├── config.py            ← Settings loaded from config.json via Pydantic
    ├── database.py          ← SQLAlchemy engine, session, Base declaration
    ├── models.py            ← ORM models: User, Job
    ├── auth.py              ← Password hashing, JWT, trial-limit helpers
    ├── schemas.py           ← Pydantic request/response validation schemas
    ├── routers/
    │   ├── __init__.py
    │   ├── auth.py          ← POST /auth/signup, /auth/verify, /auth/login, GET /auth/me
    │   └── jobs.py          ← POST /jobs/submit, GET /jobs/{id}, GET /jobs/
    └── pipeline/
        ├── __init__.py
        ├── classifier.py    ← Accession type classification (World 1/2/3)
        ├── file_reader.py   ← Parse .xlsx/.csv/.docx/.txt → accession list
        └── runner.py        ← Orchestrates parse → classify → DB update
```

---

## Component Architecture — Day 3

```
                     User (browser / curl / frontend)
                              │
                   ┌──────────▼──────────┐
                   │   FastAPI (main.py)  │
                   │   /auth   /jobs /health
                   └──────────┬──────────┘
                              │
          ┌───────────────────┼──────────────────────┐
          │                   │                      │
   ┌──────▼──────┐   ┌────────▼────────┐   ┌────────▼───────┐
   │ routers/    │   │  routers/       │   │  app/auth.py   │
   │ auth.py     │   │  jobs.py        │   │ (helpers only) │
   │             │   │                 │   └────────────────┘
   │ signup      │   │ submit_job ─────┼──► pipeline/runner.py
   │ verify      │   │ get_job_status  │       │
   │ login       │   │ list_jobs       │       ├──► file_reader.py
   │ /auth/me    │   └─────────────────┘       │     (parse file)
   └──────┬──────┘                             └──► classifier.py
          │                                          (World 1/2/3)
   ┌──────▼──────────────────────────────────────────────────┐
   │                     SQLite Database                      │
   │     users table              jobs table                  │
   │   id, email, password     id, user_id, filename          │
   │   is_verified, token      status, sample_count           │
   │   trial_runs_used         found_count, duration_seconds  │
   │   trial_limit (=5)        error_message, created_at      │
   └──────────────────────────────────────────────────────────┘
```

---

## The Three Accession Worlds

Nucleva understands three fundamentally different types of biological data accessions, each requiring a different API backend (implemented in full in Day 4):

### World 1 — Raw Sequencing Reads (SRA / BioSample)
| Prefix examples | Meaning |
|---|---|
| `SAMN`, `SAME`, `SAMD` | BioSample (NCBI) |
| `ERS`, `SRS`, `DRS` | ENA/SRA/DDBJ sample |
| `ERX`, `SRX`, `DRX` | Experiment |
| `ERR`, `SRR`, `DRR` | Run accession |
| `PRJNA`, `PRJEB`, `PRJD` | BioProject |

→ Queried via: **ENA Portal API → NCBI SRA → DDBJ** (in order)
→ Output: FASTQ download URLs + run metadata

### World 2 — Assembled/Annotated Sequences
| Prefix examples | Meaning |
|---|---|
| `NC_`, `NM_`, `NP_`, etc. | RefSeq records |
| `GCF_`, `GCA_` | Genome assemblies |
| `ON804887.1` | GenBank nucleotide (version dot required) |
| `ABCD010000001` | WGS/TSA/TLS contigs |

→ Queried via: **NCBI Entrez E-utilities (efetch/esummary)**
→ Output: FASTA sequence + record metadata

### World 3 — Protein Records (UniProt)
| Examples | Pattern |
|---|---|
| `P04637`, `Q9Y6K9` | Old 6-char format |
| `A0A022YWF9` | New 10-char format |

→ Queried via: **UniProt REST API**
→ Output: FASTA sequence + protein metadata

**Key disambiguation rule:** GenBank nucleotide accessions always contain a version dot (`.1`, `.2`). UniProt accessions never do. This single rule, applied in strict check order in `classifier.py`, reliably separates them.

---

## API Endpoint Reference (Day 3)

### Auth Endpoints (`/auth`)
| Method | Path | Auth required | Description |
|--------|------|--------------|-------------|
| POST | `/auth/signup` | No | Register new account. Returns verification link. |
| GET | `/auth/verify` | No | Verifies email via token in URL. |
| POST | `/auth/login` | No | Returns a signed JWT access token. |
| GET | `/auth/me` | Yes (Bearer JWT) | Returns current user profile + trial status. |

### Jobs Endpoints (`/jobs`)
| Method | Path | Auth required | Description |
|--------|------|--------------|-------------|
| POST | `/jobs/submit` | Yes (Bearer JWT) | Upload file → parse → classify → create job. Returns job summary. |
| GET | `/jobs/{job_id}` | Yes (Bearer JWT) | Get status + metadata for a specific job. |
| GET | `/jobs/` | Yes (Bearer JWT) | List all jobs submitted by current user. |

### System Endpoints
| Method | Path | Auth required | Description |
|--------|------|--------------|-------------|
| GET | `/health` | No | Returns `{"status": "healthy"}` |
| GET | `/` | No | Welcome message + link to `/docs` |

---

## Database Schema

### `users` table
| Column | Type | Notes |
|--------|------|-------|
| `id` | Integer PK | Auto-increment |
| `email` | String UNIQUE | Required, indexed |
| `hashed_password` | String | bcrypt hash |
| `is_verified` | Boolean | Default False; set True after email verification |
| `verification_token` | String | UUID v4, cleared after use |
| `trial_runs_used` | Integer | Default 0; incremented on successful submit |
| `trial_limit` | Integer | Default 5; max free pipeline runs |
| `is_active` | Boolean | Default True; can disable accounts |
| `created_at` | DateTime | UTC timestamp |
| `last_login` | DateTime | Updated on each successful login |
| `country` | String | Optional; for analytics |

### `jobs` table
| Column | Type | Notes |
|--------|------|-------|
| `id` | Integer PK | Auto-increment |
| `user_id` | Integer FK | References `users.id`, cascade delete |
| `filename` | String | Sanitized uploaded filename |
| `status` | String | `pending` / `running` / `completed` / `failed` |
| `sample_count` | Integer | Total accessions found in file |
| `found_count` | Integer | Set by fetch workers in Day 4 |
| `not_found_count` | Integer | Set by fetch workers in Day 4 |
| `mismatch_count` | Integer | Species mismatches; set in Day 4 |
| `output_path` | String | Path to output Excel (Day 4) |
| `error_message` | Text | Populated on failure |
| `duration_seconds` | Float | Wall-clock time for job |
| `created_at` | DateTime | UTC timestamp |
| `updated_at` | DateTime | Updated on every status change |

---

## Configuration (`config.json`)

```json
{
  "app": {
    "secret_key": "CHANGE_THIS_IN_PRODUCTION",
    "access_token_expire_minutes": 60
  },
  "ncbi": {
    "api_key": ""
  },
  "galaxy": {
    "url": "https://usegalaxy.org",
    "api_key": ""
  }
}
```

- `config.json` is gitignored — credentials never committed.
- `config_template.json` is the safe version committed to source control.

---

## Security Design

| Concern | Approach |
|---------|----------|
| Passwords | bcrypt hash (work factor 12) — never stored in plain text |
| Sessions | Signed JWT (HS256) with configurable expiry (default 60 min) |
| Email verification | UUID v4 token sent in verification URL before account activation |
| Trial limits | Hard server-side check before every job submission; cannot be bypassed by client |
| File uploads | Extension whitelist + filename sanitization before save |
| API secrets | Loaded from `config.json` at startup; not embedded in code |
| User data isolation | All job queries filter by `user_id = current_user.id` |

---

## What Is Not Yet Implemented

| Feature | Day planned |
|---------|-------------|
| Real ENA/NCBI/DDBJ API fetch | Day 4 |
| Parallel workers (ThreadPoolExecutor) | Day 4 |
| Resume/checkpoint from interrupted job | Day 4 |
| Excel output generation | Day 4 |
| Galaxy bridge (upload runs, trigger workflow) | Day 5 |
| Email sending (SMTP) | Day 5 |
| Frontend UI | Day 6 |
| HTTPS / reverse proxy | Deployment phase |
| Rate limiting | Deployment phase |
