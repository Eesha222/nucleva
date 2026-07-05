# Fable Suggested.md — Nucleva Audit & Sequenced Execution Plan

*Read-only audit by Fable 5, 2026-07-06. No repository file was modified except this one (see final section).*

## How to read this document

This is a **sequenced execution plan**, ordered by real dependency — do the items in order, because later items assume earlier ones are done. It is NOT ordered by the 7 audit-section numbers from the prompt; findings from all 7 sections are interleaved into the order they should actually be executed.

Every item carries:
- **Severity**: `blocker` (fix before beta / before deploy), `important` (fix during beta prep, low-risk to defer briefly), `future` (post-beta).
- **Confidence**: `verified` (I read the exact code and/or ran a test/probe) vs. `inferred` (reasoned from code but not executed end-to-end). Anything touching a live external API or `config.json` is marked `inferred` where I could not run it, per the audit's own no-live-secrets rule.
- **Files/functions**, a **step-by-step fix** written for a less-capable model to apply later, and a **"done" check**.

**Three buckets, kept sharply separate** (the prompt asked for this):
- **BROKEN NOW** (reproducible today): items P1, P2, P3, P4-req, P9-galaxy.
- **REAL RISK AT SCALE** (fine at 1 user, bites at 5–10 or on a big accession): P5, P6, P7.
- **NOT-YET-BUILT / DOC-ONLY** (no code defect, but a claim or gap): P8 (docs), and everything under "Future Versions".

A quick map from the prompt's sections to where each lands:
- §1 Ground truth → P8 (doc discrepancies) + P0/P5 (config wiring).
- §2 Bugs → P4-req, P9-galaxy, P3.
- §3 Security → P1, P2, P3, P4-abuse.
- §4 Scale/concurrency → P5, P6, P7.
- §5 Galaxy → P9.
- §6 Improvement plan → P10.
- §7 Future → final section.

---

# TIER 0 — BLOCKERS (must precede the Task 3 deploy)

These gate the "hosted beta" in `PHASE1_BRIEF.md` Task 3. Task 3 already scopes secrets rotation, Postgres, HTTPS, and single-worker; the items below **refine or correct** that scope with things Task 3 does not currently mention. I flag explicitly where I'm adding to Task 3 vs. duplicating it.

---

## P1 — Email verification is self-serve; trial limit is bypassable by making accounts

- **Severity**: blocker
- **Confidence**: verified (read `routers/auth.py`, `schemas.py`, `models.py`)
- **Files/functions**: `nucleva/app/routers/auth.py::signup` (lines 14–40) and `::verify` (43–54); `nucleva/app/schemas.py::SignupResponse` (21–23); `nucleva/app/config.py` (add SMTP/dev-mode flag).

### What's actually wrong (two compounding issues)

1. **The verification token is returned in the HTTP response body**, not just printed server-side. `signup()` returns `SignupResponse(verification_link=...)` (line 37–40) containing `?token=<the real token>`. Any client that calls `POST /auth/signup` gets the token back immediately and can call `GET /auth/verify?token=...` itself. No email is ever needed. `docs/SECURITY.md` line 54 explicitly says this dev fallback "**must never be enabled in any real deployment**" — but it is the only code path that exists, and nothing switches it off for production.

2. **Even with that fixed, email verification does not bound trial usage.** `SignupRequest.email` is a pydantic `EmailStr` — it validates *format*, not deliverability or uniqueness of a real inbox. `a+1@gmail.com`, `a+2@gmail.com`, … are all distinct `User` rows, each seeded with `trial_runs_used=0` and `trial_run_limit=5` (`models.py` 33–39). So the "5 free runs" cap (`DECISIONS.md` D-007, D-019) is really "5 runs per email string," i.e. unlimited. This is the direct answer to the prompt's "can a user get unlimited free runs?" — **yes, trivially, by signing up again.**

### Attack path (verified by reading, not run against a live server)
`POST /auth/signup {email:"x+1@t.com",password:"aaaaaaaa"}` → response contains `verification_link` → `GET /auth/verify?token=...` → `POST /auth/login` → 5 runs → repeat with `x+2@t.com`. Fully scriptable, zero email access required.

### Fix — step by step
1. **Stop returning the token to the client.** In `routers/auth.py::signup`, remove `verification_link` from the returned `SignupResponse`. Change the response to a fixed message only, e.g. `SignupResponse(message="Account created. Check your email to verify.")`. Update `schemas.py::SignupResponse` to make `verification_link: str | None = None` (still allowed in dev, but not populated in prod — see step 3).
2. **Gate the dev convenience behind an explicit config flag.** In `config.py`, add `DEV_MODE: bool = _cfg.get("dev_mode", False)`. In `signup()`, only include the link / `print()` it when `DEV_MODE` is true. In `nucleva/config_template.json` add `"dev_mode": false`.
3. **For the beta specifically (this is the realistic near-term answer, not "wire up SMTP"):** because the beta is 5–10 *hand-invited* testers (`PHASE1_BRIEF.md` "Launching to real testers"), you do not need a production email service to close this hole. Two acceptable beta-grade options, pick one:
   - **(a) Invite-code gate**: add a required `invite_code` field to `SignupRequest`; keep a small set of valid codes in `config.json` (`"invite_codes": [...]`); reject signup if the code isn't present or already consumed. This directly bounds account creation to people you invited, which is exactly the trial-limit intent. **Recommended for beta.**
   - **(b) Real email verification**: wire an SMTP/transactional-email sender in `signup()` and never return the token. More work; only needed once signups are open to strangers.
4. Keep `verify()` as-is functionally; it's fine once the token is only delivered out-of-band.

### "Done" looks like
- `POST /auth/signup` response body contains **no** token/link when `dev_mode` is false (check the JSON).
- With the invite-code gate: a signup with a missing/wrong code returns 400; with a valid code succeeds; the same code cannot be reused.
- Manual check: you cannot create a second working account without a fresh invite code / real inbox.

---

## P2 — Upload filename path traversal: authenticated user can write files outside `uploads/`

- **Severity**: blocker
- **Confidence**: **verified by reproduction** (throwaway probe, not against the repo)
- **Files/functions**: `nucleva/app/routers/jobs.py::submit_job`, line 64 (`stored_path = UPLOADS_DIR / f"{secrets.token_hex(8)}_{file.filename}"`) and the `open(stored_path, "wb")` on 65–66.

### What's actually wrong
`file.filename` is attacker-controlled (it comes from the multipart `Content-Disposition`; Starlette does not strip path components). The `secrets.token_hex(8)_` prefix only lands on the *first* path component, so `..` segments *after* it still traverse up. The extension whitelist (line 56–62) does not help — the check passes as long as the name *ends* in a whitelisted suffix.

I reproduced the exact join used on line 64:
```
filename = "../../../../tmp/evil.txt"
UPLOADS_DIR / f"deadbeefdeadbeef_{filename}"
  →  .../nucleva/uploads/deadbeefdeadbeef_../../../../tmp/evil.txt
  →  resolves to:  /Users/eeshajoshi/Desktop/ena_pipeline/tmp/evil.txt   ← OUTSIDE uploads/
Path(filename).suffix.lower() == ".txt"   ← passes the whitelist
```
So a verified user (trivial to become one — see P1) can write an arbitrary file of any whitelisted extension to any directory the server process can write to (overwrite app files, fill a disk, drop files into a sibling path). This directly contradicts `README.md` line 424 ("File uploads: extension whitelist + **filename sanitization**") — there is no sanitization in the code.

### Fix — step by step
1. In `submit_job`, before building `stored_path`, reduce the filename to its bare basename and strip anything dangerous. Replace the current filename usage with:
   ```python
   from pathlib import Path
   safe_name = Path(file.filename or "upload").name          # drops any directory part
   safe_name = safe_name.lstrip(".") or "upload"              # no leading dots / empty
   ext = Path(safe_name).suffix.lower()
   ```
   Use `safe_name` (not `file.filename`) when composing `stored_path`:
   ```python
   stored_path = UPLOADS_DIR / f"{secrets.token_hex(8)}_{safe_name}"
   ```
2. **Defense in depth**: after building `stored_path`, verify it stays inside `UPLOADS_DIR`:
   ```python
   if UPLOADS_DIR.resolve() not in stored_path.resolve().parents:
       raise HTTPException(status_code=400, detail="Invalid file name.")
   ```
3. `Path(...).name` also neutralizes the `%2f` case (that one already stayed inside, but keep the basename step regardless).
4. Update `README.md` line 424 to match reality once fixed (this claim is currently false — see P8).

### "Done" looks like
- A `pytest` case that POSTs `file.filename = "../../evil.txt"` and asserts (a) the file does **not** appear anywhere outside `uploads/`, and (b) the stored path's parent is exactly `UPLOADS_DIR`.
- Re-run the probe pattern from this section and confirm the resolved path is now under `uploads/`.

---

## P3 — No upload size cap and no accession-count cap: one request → unbounded work & external API load

- **Severity**: blocker (abuse/DoS + NCBI-block risk) — this is both a §3 security item and a §4 scale item
- **Confidence**: verified (read `jobs.py::submit_job`, `runner.py`, and traced World-1 expansion in `ena_pipeline.py::query_ena`)
- **Files/functions**: `nucleva/app/routers/jobs.py::submit_job` (65–66 read; 91–98 accession row creation); `nucleva/app/pipeline/runner.py::_fetch_all_accessions`.

### What's actually wrong
- `submit_job` does `file.file.read()` (line 66) with **no size limit** — a multi-GB upload is read fully into memory.
- There is **no cap on the number of accessions** in a file, and **one Study/BioProject accession expands to thousands of run rows** inside `fetch_one` → `query_ena` (`result=read_run` returns every run). `docs/KNOWN_ISSUES.md` K-019 confirms `SRP000032` expanded to **3,273 rows** live, and the README cites a BioProject with **39,394 runs**.
- Trial accounting is **per `Job`, not per row** (`DECISIONS.md` D-019). So **one trial run can trigger tens of thousands of outbound NCBI/ENA calls.** Under the shared 3/sec-or-10/sec Entrez limiter that also means one job can monopolize the limiter for a very long time, starving every other user's World-2/3/4 fetches (see P6).

This is the concrete, code-level version of the open question in K-019 — but framed as a *beta safety* issue: it must have *some* bound before strangers upload real files, even if the "right" long-term design is deferred.

### Fix — step by step (minimal, beta-appropriate — do NOT over-build)
1. **Cap upload size.** In `submit_job`, stream-read with a ceiling instead of `file.file.read()`:
   ```python
   MAX_UPLOAD_BYTES = 5 * 1024 * 1024   # 5 MB — an accession list is tiny; real files are KBs
   data = file.file.read(MAX_UPLOAD_BYTES + 1)
   if len(data) > MAX_UPLOAD_BYTES:
       raise HTTPException(status_code=413, detail="File too large (max 5 MB).")
   # then write `data` to stored_path
   ```
2. **Cap accession count per job.** After `classify_file(...)` returns `classified`, before creating the Job:
   ```python
   MAX_ACCESSIONS_PER_JOB = 500   # matches CLAUDE.md's stated "~500 samples" performance target
   if len(classified) > MAX_ACCESSIONS_PER_JOB:
       stored_path.unlink(missing_ok=True)
       raise HTTPException(status_code=400,
           detail=f"This file has {len(classified)} accessions; the beta limit is {MAX_ACCESSIONS_PER_JOB}. Please split it.")
   ```
3. **Bound single-accession expansion.** In `runner.py::_fetch_safe` (or right after `fetch_one_routed` returns), if `len(records)` for a single accession exceeds a threshold (e.g. 1,000), truncate and set a per-accession note so the user is *told* rather than silently handed a giant sheet. Store the note in `result_data`. Pick the threshold conservatively for beta; K-019's "right" answer (pagination vs per-row cost) stays deferred.
4. Do **not** add per-row trial billing yet — that's a K-019 design decision gated on real feedback (`PHASE2_BRIEF.md` Task 6). Just bound the blast radius for beta.

### "Done" looks like
- Uploading a 10 MB file returns 413.
- A file with 600 single accessions returns 400 with the split message.
- A Study accession that expands beyond the row threshold produces a job that completes and carries a visible "truncated to N runs" note, not a silent 3,000-row dump.

---

## P4-req — Root `requirements.txt` is missing `requests` and `openpyxl`: a fresh CLI install fails

- **Severity**: blocker (for anyone installing the CLI from the manifest; also affects reproducibility of the whole Phase 1 stack)
- **Confidence**: **verified** (printed both requirements files; grepped imports)
- **Files/functions**: `requirements.txt` (repo root). `ena_pipeline.py` line 77 `import requests`; `save_results()` uses `engine="openpyxl"` (line 1637).

### What's actually wrong
Root `requirements.txt` contains only:
```
pandas>=2.0
bioblend>=1.9.0
```
But `ena_pipeline.py` imports `requests` at module top level (line 77) and writes Excel via the `openpyxl` engine. Neither is listed. A user who does `pip install -r requirements.txt` then `python3 ena_pipeline.py ...` hits `ModuleNotFoundError: requests` immediately, and would hit an openpyxl error at save time. (The README's manual `pip install requests pandas openpyxl pymupdf` line masks this — but the manifest is what a deployment or a new contributor will trust.) Note: `nucleva/requirements.txt` **is** complete (it lists requests/openpyxl/pandas) — only the root file is wrong.

### Fix — step by step
1. Edit root `requirements.txt` to:
   ```
   pandas>=2.0
   requests>=2.31
   openpyxl>=3.1
   bioblend>=1.9.0
   pymupdf>=1.24    # optional (PDF input); lazily imported in read_pdf()
   ```
   (Keep `pymupdf` if you want PDF input to work out of the box; it's lazily imported so listing it is safe. If you prefer to keep PDF optional, add a comment saying so and leave it out — but `requests`/`openpyxl` are **not** optional.)
2. This also partially satisfies `PHASE1_BRIEF.md` Task 3's implicit need for a trustworthy manifest before deploy.

### "Done" looks like
- In a clean venv: `pip install -r requirements.txt && python3 -c "import requests, openpyxl, pandas, bioblend"` succeeds, and `python3 ena_pipeline.py --input <smallfile>.txt` runs to the fetch step without an import error.

---

## P5 — Web-app NCBI API key & rate come from the *repo-root* `config.json`, not `nucleva/`; undocumented and fragile on deploy

- **Severity**: blocker for the deploy step (silent 3/sec throttling + unauthenticated NCBI calls if missed) — a §1 ground-truth gap that becomes a §4 problem
- **Confidence**: verified (read `ena_pipeline.py::_load_ncbi_api_key` line 107–118; `config.py`; `main.py` run instructions)
- **Files/functions**: `ena_pipeline.py::_load_ncbi_api_key` (uses `Path("config.json")` — **relative to CWD**); `entrez_rate_limiter` init (793–795); `nucleva/app/config.py` (separate `nucleva/config.json`).

### What's actually wrong
The web app imports `ena_pipeline.py` (via `fetchers.py`). At import time, `ena_pipeline` calls `_load_ncbi_api_key()` which reads `Path("config.json")` — a **relative** path resolved against the process working directory. `main.py`'s documented launch is `uvicorn nucleva.app.main:app` **from the repo root**, so this reads the *root* `config.json` (the Galaxy/NCBI one), **not** `nucleva/config.json` (the JWT-secret one). Consequences:
- The Entrez rate limiter's ceiling is chosen at import: `ENTREZ_RATE_WITH_KEY (10)` only if that root file exists *and* has `ncbi.api_key`; otherwise `ENTREZ_RATE_NO_KEY (3)` and every Entrez call goes unauthenticated.
- On a hosting platform, if you set secrets via env vars / only create `nucleva/config.json` (which is what `PHASE1_BRIEF.md` Task 3 step 3 implies), the NCBI key is silently absent → the app throttles at 3/sec and may hit NCBI IP blocks under beta load. Nothing surfaces this.

Task 3 currently says "rotate secrets, use env vars" but **does not mention that the NCBI key for the web app lives in a different file loaded by CWD** — this is the correction to add.

### Fix — step by step
1. Make the NCBI key load explicit and CWD-independent. In `ena_pipeline.py::_load_ncbi_api_key`, prefer an env var first, then an absolute path next to the script:
   ```python
   import os
   def _load_ncbi_api_key() -> str:
       env = os.environ.get("NCBI_API_KEY", "")
       if env:
           return env
       try:
           config_path = Path(__file__).resolve().parent / "config.json"   # not Path("config.json")
           if config_path.exists():
               with open(config_path) as f:
                   return json.load(f).get("ncbi", {}).get("api_key", "")
       except Exception:
           pass
       return ""
   ```
   (Env-var-first also aligns with Task 3's "environment-variable-based secrets" requirement.)
2. Document in `README.md` / deploy notes that the hosted app must supply `NCBI_API_KEY` (env var preferred). Add it to Task 3's secrets checklist.
3. **Consider** printing a one-line startup warning in `main.py` if `ena_pipeline.NCBI_API_KEY` is empty (so a misconfigured deploy is visible, not silent).

### "Done" looks like
- Start the app with `NCBI_API_KEY` set → `ena_pipeline.entrez_rate_limiter._max == 10`. Unset → `3` and a visible warning. (Check via a tiny `/health`-style debug print, then remove.)

---

## P6 — SQLite under concurrent background jobs will throw "database is locked"; single-worker is mandatory

- **Severity**: blocker for deploy — **already in Task 3 scope** (SQLite→Postgres, single process). Listed here to *confirm and sharpen*, not duplicate.
- **Confidence**: verified-by-trace (read `database.py`, `runner.py::_fetch_all_accessions`, `rate_limiter.py`, K-015)
- **Files/functions**: `nucleva/app/database.py` (SQLite engine, `check_same_thread=False`); `runner.py::_fetch_all_accessions` (per-accession `db.commit()` on the runner thread, lines 104–109); `runner.py::_reserve_trial_run`.

### What's actually true (correcting/confirming Task 3)
- **Trial reserve/refund is genuinely race-safe** — I traced it. `_reserve_trial_run` (runner.py 43–56) is a single conditional `UPDATE ... WHERE trial_runs_used < trial_run_limit`, and the DB serializes it. Two simultaneous jobs from the same user at 4/5 used: first UPDATE → 5 (rowcount 1), second → `WHERE 5 < 5` false → rowcount 0 → rejected. **No over-spend, no double-count.** So the prompt's "reserve-then-refund race condition" concern is, on inspection, **not** a bug. Say so to the user — it's correct as designed.
- **The real concurrency failure is write contention.** Each background job opens its own `SessionLocal()` and commits after every accession (runner.py 109). With 5–10 testers submitting at once, concurrent writers on one SQLite file will raise `OperationalError: database is locked`. That exception propagates out of `_fetch_all_accessions` into `run_job`'s `except` (runner.py 143–154), marking the job `failed` and refunding — so it's *visible*, not silent, but it means jobs fail under exactly the load the beta is meant to test.
- **Single-worker is mandatory** and Task 3 knows this (K-015): the Entrez limiter and the in-process design only hold with one OS process.

### Fix — step by step (mostly = execute Task 3, plus two concrete hardening steps)
1. **Do Task 3's Postgres migration.** `database.py` is already written so only `DATABASE_URL` changes (config.py line 50). Set `DATABASE_URL` from an env var; on Postgres drop the `check_same_thread` arg (the `startswith("sqlite")` guard already handles this).
2. **Pin single-worker in the start command** and record it: `uvicorn nucleva.app.main:app --host 0.0.0.0 --port $PORT` with **no** `--workers`, or `--workers 1`. Put this in the deploy doc next to K-015.
3. **Reduce commit chatter** (helps even on Postgres): in `_fetch_all_accessions`, consider committing in small batches rather than after every single accession, or at least wrap the loop so a transient lock retries once. Optional for Postgres; skip if it complicates things.
4. If you stay on SQLite for the very first smoke test, set `PRAGMA journal_mode=WAL` and a `busy_timeout` on connect to reduce (not eliminate) locking — but this is a stopgap, **not** a substitute for Postgres.

### "Done" looks like
- Task 3's own acceptance criterion: **2 simultaneous submissions** complete with no `database is locked` and no data crossover. Prove it with two real concurrent uploads from two accounts (respecting the 5-sample cap: e.g. 2 accounts × ~5 accessions each).

---

# TIER 1 — IMPORTANT (beta quality; do during Task 3 prep, after Tier 0)

---

## P7 — Confirm the fetch step actually stays non-blocking under a large job (Task 1 acceptance criterion never re-verified at scale)

- **Severity**: important
- **Confidence**: inferred (BackgroundTasks + threadpool design is sound; the specific "50+ accession batch stays responsive" criterion is asserted done in docs but the test suite monkeypatches the real fetch, so it was never exercised with real latency)
- **Files/functions**: `runner.py` (BackgroundTasks model, D-017); `nucleva/tests/conftest.py` line 101 (`_fake_fetch_always_found` replaces `fetch_one_routed`).

### What's actually true
The tests are good but **all of them stub the network** (`conftest.py` monkeypatches `runner.fetch_one_routed` to an instant fake). So "a 50+ accession batch completes without blocking other API requests" (PHASE0 Task 1 acceptance) was proven only against an instant fake, not real latency. The design (sync fetch handed to Starlette's threadpool via `BackgroundTasks`) is correct in principle, but Starlette's default threadpool is bounded (~40 threads) and every in-flight job consumes one. At beta scale this is fine; it's worth one real check rather than trusting the doc.

### Fix / verification — step by step
1. Do a **single** live check (respect the 5-sample cap by making the "large" job modest): with the server running, start one job of ~5 accessions **and** immediately hit `GET /health` and `GET /jobs/` from a second client; confirm both respond within a second while the job runs. This is enough to prove non-blocking without a big batch.
2. No code change expected. If it *does* block, the fix is to confirm `run_job` is being scheduled via `BackgroundTasks` (it is, jobs.py line 103) and that no synchronous fetch happens inside the request handler (it doesn't).

### "Done" looks like
- While a job is `running`, `GET /health` and `GET /jobs/` for another user both return promptly (< ~1s).

---

## P8 — Documentation ↔ code discrepancies (Ground Truth Check, §1)

- **Severity**: important (docs drive the non-CS owner's mental model and future models' actions; several claims are simply false)
- **Confidence**: verified (each cross-checked against code / file listing)
- **Files**: `README.md`, `files.md/CLAUDE.md`, `files.md/DECISIONS.md`.

Every discrepancy below is real and cited. Fix by editing the doc to match the code (the code is the ground truth in each case except where noted).

| # | Claim (doc) | Reality (code) | Action |
|---|---|---|---|
| 8a | `README.md` line 424: uploads get "**filename sanitization**" | No sanitization; path traversal works (P2) | After P2 lands, the claim becomes true — until then it's false. Don't ship the claim without P2. |
| 8b | `README.md` "File Structure" lists `nucleva/app/pipeline/classifier.py`, `file_reader.py` | Actual files are `classify.py`, `fetchers.py`, `outputs.py`, `runner.py` | Correct the file list. |
| 8c | `README.md` Phase 2 "Architecture" describes `pipeline_export.py` as "the universal reader" that "reads Phase 1's output once" | **`pipeline_export.py` does not exist** anywhere in the repo (verified: `ls` + grep both empty). `galaxy_bridge.py` reads the Excel directly via `get_results_dataframe`. | Delete the `pipeline_export.py` paragraphs, or mark them as a not-yet-built future design. This is an aspirational file described as if real. |
| 8d | `README.md` "API Endpoints" table omits `GET /jobs/{job_id}/download/{filetype}` | The endpoint exists (`jobs.py` 134–167) and is central to the product | Add the download endpoint to the table. |
| 8e | `README.md` line 253–254: Galaxy World-2/3 filter is "Built and **tested** — Two-layer filter confirmed working" | The integrated `--galaxy` path leaks World-2/3 placeholder strings to Galaxy (see P9) | Correct this claim; it is not true on the `ena_pipeline.py --galaxy` path. |
| 8f | `CLAUDE.md` "Libraries to Use" calls `bioblend` "optional" and `GalaxyClient` the primary Galaxy client; "Preferred Coding Style" calls `GalaxyClient` "the one place OO design was intentionally used" | **`GalaxyClient` no longer exists** (K-005 confirms; `galaxy_bridge.py` uses `bioblend.galaxy.GalaxyInstance` throughout). bioblend is now **required**. | Update `CLAUDE.md`'s Galaxy-architecture description. K-005 already flags this as needing a human decision — surface it. |
| 8g | `DECISIONS.md` D-013 is built entirely around `GalaxyClient` | Same as 8f — the class is gone | Mark D-013 as superseded (don't silently delete a decision record; add a "superseded by bioblend rewrite" note). |
| 8h | `ena_pipeline.py` line 1792 comment: "Galaxy Submission (uses `galaxy_connector.py`)" | `galaxy_connector.py` was deleted (K-004); the function imports from `galaxy_bridge` | One-line comment fix. |
| 8i | `auth.py` docstring (line 6) references `ARCHITECTURE.md` | No `ARCHITECTURE.md` in repo | Change the reference to `README.md`/`DECISIONS.md` or remove it. |

### "Done" looks like
- Each row above reconciled: the README file-structure block matches `find nucleva/app/pipeline`, the endpoints table includes the download route, and no doc references `pipeline_export.py`, `GalaxyClient`, `galaxy_connector.py`, or `ARCHITECTURE.md` as if they exist.

---

## P9 — Galaxy integration audit (§5): where it stands, and the one real bug

- **Severity**: important for Phase 2, but **Phase 2 is deliberately out of beta** (`PHASE1_BRIEF.md` Task 3, `PHASE2_BRIEF.md` Task 4). So this is "fix before Galaxy ships," not "before beta."
- **Confidence**: verified-by-trace for the bug and the build-state; the live end-to-end behavior is `inferred` (needs a Galaxy key I won't touch).

### Built vs. half-built vs. missing (traced through `galaxy_bridge.py`)
- **Built and coherent**: Stage A connect + history (`connect`, `create_history`), Stage B workflow-type *detection* (`detect_workflow_type` — but note it is **informational only**, line 74–75: it prints a category, it does **not** actually select a different tool/workflow — the README's "auto-detect analysis type → picks the workflow" is stronger than the code), Stage C genome resolution *given a live connection* (the K-001 stage-order bug is genuinely fixed — `run_galaxy_bridge` calls `connect()` before `resolve_reference_genome()`), Stage D sample table + `fasterq_dump` submission + optional workflow invoke.
- **Half-built / fragile**: `SPECIES_TO_DBKEY_HINTS` and the built-in genome list are hand-built, never validated against a real server (K-011). `describe_workflow_inputs` classifies inputs heuristically and `invoke_workflow_on_history` warns-and-continues when it can't map a dataset — so an "invoked" workflow may be missing inputs. Reference-genome upload from Ensembl is the known-flaky path (Task 4).
- **Does it complete end-to-end today?** **Cannot be confirmed** — the README itself marks live end-to-end as "⚠ Partial" (Ensembl FTP). By code, connect→history→sra-fetch submission can plausibly succeed for a pre-installed-genome species; the reference-upload path is where it breaks. Failure handling is reasonable: every Galaxy call is wrapped and degrades to a printed manual-fallback rather than crashing (good).

### The one real bug — World-2/3 placeholders leak to Galaxy on the integrated path
- **Confidence**: verified-by-trace (read both call sites)
- **Files/functions**: `ena_pipeline.py::process_one_file` (lines 1866–1877) → `submit_to_galaxy` (1795–1810) → `galaxy_bridge.py::run_galaxy_bridge` (528–571) → `get_run_accessions` (517–525).

**Trace**: On `ena_pipeline.py --input mixed.xlsx --galaxy`, `process_one_file` builds `ok_runs` from `results_df[status=="OK"]["run_accession"]` **without filtering by world** (1874). For a World-2/3/4 "OK" row, `run_accession` is the placeholder `"N/A (sequence record, not a run)"` (e.g. `fetch_one_world2` line 851). Because `ok_runs` is non-empty, it calls `submit_to_galaxy(output_path, results_df, ...)` passing the **full** DataFrame. `run_galaxy_bridge` receives `results_df` directly (not re-read from Excel), so `get_run_accessions` runs on all worlds and filters only the exact strings `("NOT_FOUND","N/A","")` (line 524) — the placeholder `"N/A (sequence record, not a run)"` is **not** equal to `"N/A"`, so it **survives** and gets submitted to `fasterq_dump` as if it were a run accession.

Note: the *standalone* path (`python3 galaxy_bridge.py --results file.xlsx`) is **safe**, because `get_results_dataframe` reads the "All Results" sheet, which `save_results` populates with World-1 rows only. The leak is specific to the in-process `--galaxy` flow passing the full df.

**Fix — step by step**
1. In `galaxy_bridge.py::get_run_accessions`, filter by value pattern, not exact strings:
   ```python
   run_accessions = [a for a in run_accessions
                     if a and not a.startswith("N/A") and a != "NOT_FOUND"]
   ```
   (Optionally also require it to look like a run accession: `re.match(r'^[SED]RR\d+$', a)`.)
2. **Better, at the source**: in `ena_pipeline.py::process_one_file`, restrict `ok_runs` to World-1 run accessions before deciding to submit — filter to rows whose `record_type` is in `WORLD_1_TYPES` (and, as now, `species_match` ✓ when species present). This makes the "only World 1 goes to Galaxy" guarantee (README line 194) actually hold in code.
3. Update README 8e claim after the fix.

**"Done" looks like**
- A unit test on `get_run_accessions` with a DataFrame containing `["SRR123", "N/A (sequence record, not a run)", "NOT_FOUND"]` returns exactly `["SRR123"]`.
- (Live, when Galaxy work resumes) a mixed World-1+World-2 file submitted with `--galaxy` sends only the SRR/ERR/DRR runs.

### Concrete path to make Galaxy reliable (answering the prompt's "propose the path")
This is **future** (post-beta, Task 4), but the concrete shape:
1. **Genome resolution fallback chain** (Task 4 already scopes this): Galaxy-installed check → Ensembl FTP with explicit timeout + exponential backoff (3 tries) → NCBI Datasets/UCSC goldenPath fallback → clear manual-upload error. Add per-call timeouts (bioblend/`requests` don't get one today in `resolve_reference_genome`).
2. **Don't let one genome failure kill the job** — `run_galaxy_bridge` currently `sys.exit(1)` on no run accessions (line 567) but genome failure already degrades gracefully; keep that property when adding the fallback chain.
3. **Make Stage B actually drive tool selection** if you want the README's claim to be true — otherwise soften the README to "detects and reports the likely analysis type."
4. **Validate `SPECIES_TO_DBKEY_HINTS` against a real server** once connected (K-011).

---

## P10 — Improvement plan grounded in what a real researcher needs (§6)

Only items that a beta tester running real accessions will actually feel. **Explicitly excluded as premature** for a 5–10 person beta (I was tempted, and am flagging them per the prompt): building a task queue/Celery (D-017 correctly defers it), per-row trial billing (K-019, needs feedback), OCR for scanned PDFs (K-008), a polished frontend, admin analytics UI, multi-file upload (K-016/Task 5). Do **not** build these now.

- **P10a — Surface *why* accessions weren't found, per row (important, verified gap).** Today a not-found row carries a `source_database` like "Not found in ENA / NCBI / DDBJ" but the web UI/JSON exposes `result_data` raw. Ensure the download Excel's "Not Found" sheet and the `/jobs/{id}` response make the reason legible in plain language (PHASE0 Task 1 req #6 asked for this; verify it actually reads well on a real partial job). Low effort, high tester-trust payoff.
- **P10b — A visible per-job feedback link (Task 3 should-have, cheap).** `PHASE1_BRIEF.md` Task 3 step 6 already scopes it; make sure it's actually rendered/returned after a job completes, since without a frontend the only place is the API response or a static note.
- **P10c — Job progress signal.** A tester watching a large (even 100-accession) job has only `queued/running` with no percentage. `total_accessions` is stored; expose a `completed_accessions` count (cheap: `len([ja for ja in job.accessions if ja.status != "queued"])`) in `JobOut` so a future UI can show progress. Important because "unexplained spinner" is called out as a beta must-avoid (Task 3).
- **P10d — Plain-language partial-job summary.** When status is `partial`, include a one-line `status_detail` like "12 of 15 resolved; 3 not found" (currently `status_detail` is only set on failures, models.py 63). Small change in `_fetch_all_accessions`.

Each is a small, well-scoped change; none add infrastructure.

---

# TIER 2 — FUTURE VERSIONS (§7): what comes after current phases, with a real path

These are genuinely *not-yet-built*, gated on beta signal per `PHASE2_BRIEF.md`. Listed with an execution path, not just a name.

- **F1 — Galaxy reliability + fold into the web flow (PHASE2 Task 4).** Path: build the genome fallback chain (P9 above), add a mocked Ensembl-failure test, then a real end-to-end run for one pre-installed and one fallback species; *then* decide whether Galaxy becomes an opt-in post-job step in the web app (a real UX design, not just a bug fix). **Gate**: beta feedback question "would direct Galaxy submission make this a must-have?" answers yes.
- **F2 — Multi-file submission (PHASE2 Task 5, K-016).** Path: change `POST /jobs/submit` `file: UploadFile` → `files: list[UploadFile]`, loop the existing single-file logic once per file, one `Job` per file. Trial cost is per file (falls out of D-019 for free). **Gate**: testers actually ask for it. Interacts with P3's caps — apply the per-job caps per file.
- **F3 — Study/BioProject large-expansion handling (K-019, DECISIONS "OPEN").** Path: decide among (a) cap+paginate output, (b) pre-submission "this expands to ~N runs — continue?" warning, (c) per-row trial cost. P3 installs a *safety* bound now; F3 is the *product* decision. **Gate**: a real user submits a Study/BioProject.
- **F4 — Real email + open signup (extends P1).** Path: transactional email provider, remove invite-code gate, add signup rate-limiting and a real uniqueness/deliverability check. **Gate**: moving beyond hand-invited testers.
- **F5 — Pricing/segmentation (PHASE2 Task 6).** Path: analyze retention (do testers return on a second project) and which segment engaged; charge for convenience/integration, not data. **Gate**: beta retention data exists. Before any pricing: confirm NCBI registration done (Task 3 step 5, still open), UniProt attribution visible in exports, ToS live in-product (D-016).
- **F6 — Cross-process rate limiting (K-015).** Only if you ever need >1 web worker: move `entrez_rate_limiter` to Redis-backed counters. **Gate**: horizontal scaling need — not at beta scale.

---

# What I did NOT touch and why

- **`config.json` (both root and `nucleva/`)** — never opened, per the explicit instruction. All secrets findings (P1, P5) reason from `config_template.json`, code, and docs only. This means I could **not** confirm whether the exposed NCBI/Galaxy keys were actually *rotated* (K-002/K-003 "rotation not confirmed") — that remains a human action to verify on the NCBI/Galaxy accounts.
- **Live external APIs (ENA/NCBI/DDBJ/UniProt/Galaxy) and Galaxy end-to-end** — not exercised. I respected the no-live-secrets rule and did not have a Galaxy key; Galaxy findings (P9) are code-traced, and I marked live behavior `inferred`. The 5-sample live-test cap was therefore not consumed by me — I flagged the specific ≤5-sample checks (P6, P7) for you/the executor to run.
- **Deep classification-regex correctness for exotic accession types** — `CLAUDE.md` forbids changing classification logic without re-verifying against the authoritative reference table, and K-017/K-018 show it was recently and carefully fixed with a 42-case regression test. I read it, confirmed `ACCESSION_PATTERN` and `classify_accession` are now aligned (the K-017 gap is closed), and deliberately did **not** propose regex changes — that would be high-risk, low-value churn against explicit guidance.
- **The reserve-then-refund "race"** — I *did* examine it (prompt asked) and concluded it is **correct**, not a bug (see P6). I chose not to "fix" a non-defect.
- **`prompt_history.md`, `PROJECT_HISTORY.md`, `experiments.md`, `COMPLIANCE_REVIEW.md`, `TERMS_OF_SERVICE.md`, full `CHANGELOG.md`/`DECISIONS.md` bodies** — skimmed/indexed for cross-references but not line-audited; they are narrative/record docs, not executable surface, so deep-diving them would spend your budget without changing what needs to be executed.
- **The existing test suites' internals** — I confirmed *what they cover* (and the key gap: real fetch is stubbed, P7) but did not rewrite tests; each fix above names the specific test to add.

# Confirmation of no code changes

I modified exactly one file in this repository: **`Fable Suggested.md`** (this file). No other repository file — source, doc, config, test, or fixture — was created, edited, or deleted. My only writes outside this file were throwaway probe scripts in the session scratchpad (`/private/tmp/.../scratchpad/`), which is outside the repo. All proposed fixes above are written as instructions to apply later; none were applied to the actual codebase.

---

## Sequenced execution order (one-line recap)

1. **P4-req** (fix root requirements — unblocks running anything) →
2. **P1** (close verification/trial bypass) →
3. **P2** (upload path traversal) →
4. **P3** (size/accession caps) →
5. **P5** (NCBI key wiring for web app) →
6. **P6** (Postgres + single worker = Task 3, verified) →
7. **P8** (fix doc claims — several are now-false) →
8. **P7** (one live non-blocking check) →
9. **P10a–d** (tester-facing polish) →
10. **P9** (Galaxy placeholder fix — before Galaxy ships, not before beta) →
11. **Future F1–F6** (gated on beta feedback).

Tier 0 (P1–P6) must be complete before the Task 3 deploy goes public. Tier 1 (P7–P10) during beta prep. Tier 2 after real feedback.
