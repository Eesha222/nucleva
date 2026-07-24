# CHANGELOG.md — NUCLEVA
> © 2026 Eesha Joshi. All rights reserved.

All notable changes to this project are documented here. Version numbers are assigned retroactively based on the project's actual development history (see `PROJECT_HISTORY.md` for full narrative detail) since no formal versioning was used during initial development.

This project follows the spirit of [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`.


## [Unreleased]

### Fixed — 2026-07-24 (Fetch reliability — transient failures mislabeled as NOT_FOUND across all worlds)
Investigating job #10 (`mammals_2000_accessions.xlsx`, 2000 live GenBank COI accessions) — which completed `partial` with **196 "not found"** despite every accession genuinely existing on NCBI — traced the false negatives to two coupled defects in `ena_pipeline.py`, then extended the fix to every fetch path (see `docs/KNOWN_ISSUES.md` **K-032**):

- **Silent error coercion**: every fetch helper used `except Exception: return None`, so transient failures (HTTP 429 rate-limit, timeouts, 5xx) were indistinguishable from a genuine empty result and were recorded as `NOT_FOUND` with no logging.
- **Rate-limiter under-counting** (verified per path, not uniform): World 2 nucleotide & World 4 protein acquired the NCBI limiter once per call but made two Entrez requests (**2×** the true rate); Assembly & World 1 NCBI SRA acquired it **zero** times and sent no API key (effectively uncounted, keyless 3/s). Under a 2000-accession / 15-thread burst this drew the 429s that were then mislabeled.

**Fix**: query functions now return `None` only for a genuine negative answer (empty result / HTTP 404·400 — the latter is DDBJ's real "not here"), let transient failures propagate, and acquire the NCBI limiter **per request** with the API key on every Entrez call. Each `fetch_one_*` retries only transient failures and, if they persist, records a distinct **`ERROR`** status with the real exception logged — never a false `NOT_FOUND`. World 1's ENA→SRA→DDBJ fallback tracks per-database transient failures so an unreachable database isn't mistaken for a confirmed absence. `runner.py::_fetch_safe()` maps `ERROR` records to a per-accession `error` outcome (surfaced in `status_detail`), distinct from `not_found`. ENA/DDBJ/UniProt are separate services and remain correctly outside the NCBI limiter.

**Verified**: job #10 re-run **196 → 0** not-found (now `completed`, 2000/2000 found, outputs regenerated). 13 new regression tests (`tests/test_world2_notfound_vs_error.py`, `tests/test_all_worlds_notfound_vs_error.py`) plus a runner mapping test; full suite **199 green**. Live at-scale before/after (old behavior vs fixed, concurrency 15, all genuinely-existing accessions): World 4 protein **10/120 false-not-found → 0**, Assembly **4/40 → 0** (same ~8–10% signature as job #10); World 1 (60 SRA runs) and World 3 UniProt (120) showed 0 false negatives in both conditions — World 1 because ENA short-circuits the SRA path for run accessions, UniProt because it is tolerant and never NCBI-rate-limited (their labeling fix is unit-test-covered). **Residual (logged)**: UniProt has no dedicated rate limiter — a future hardening item, not a current fault.

### Added — 2026-07-24 (Demo web frontend + intentional beta email verification)
A single-page web frontend (plain HTML/CSS/vanilla JS, no framework) served from FastAPI at `/`, covering the full user flow with no manual API calls: **signup → email verification → login → file upload → live job status → authenticated Excel/FASTA download**. It is served same-origin so the browser's `fetch()` calls to `/auth` and `/jobs` need no CORS handling; `/docs` remains available for the raw API. Downloads use an authenticated blob fetch (a plain `<a href>` can't send the bearer token), and the jobs list polls `GET /jobs/` while any job is `queued`/`running` and stops when all settle.

Email verification for the invite-only beta is now an **explicit, documented product step** rather than a dev shortcut: a new `BETA_SELF_SERVE_VERIFICATION` config flag (secure-by-default **off**) lets `POST /auth/signup` return the one-time verification link so the frontend can show it once, right after signup. Production stays secure by default — with both `DEV_MODE` and this flag off, no token ever reaches the client (the K-022 guarantee). A new **`POST /auth/resend-verification`** endpoint (requires the account password, rotates the token) recovers the login-screen dead-end where an unverified user who reached login had no way back to their link.

Two implementation fixes worth noting: the upload dropzone was a `<label for=…>` that **both** wrapped the file input and pointed at it, which double-fires the activation click and makes browsers suppress the file dialog — clicking did nothing; it's now a plain element with an explicit click handler plus keyboard support. An inline SVG favicon was added (clears the console 404 and gives the tab an icon).

**Verified**: the full signup → verify → login → upload → status → download flow driven end-to-end through real Chrome (Playwright) — click-to-pick (via the actual `filechooser` event), drag-and-drop, and an end-to-end job submission all pass with a clean console; the resend recovery was reproduced live (login blocked `403` → resend → verify → login `200`, old link invalidated by rotation). Resend-verification regression tests added, and the test suite was made hermetic against a local `nucleva/config.json` (beta flag pinned off; the no-leak tests assert both opt-ins off).

### Fixed — 2026-07-14 (Task 2 stress test — silent Excel-extraction failures)
Task 2's real-messy-file stress test (per `PHASE1_BRIEF.md`) ran 4 real supplementary-style files through the actual running web app (multipart upload, real auth, live ENA/NCBI/UniProt fetches) — not the CLI. It found **two silent failures**, both rooted in `ena_pipeline.py::read_excel()` line 378, where accessions were extracted with `ACCESSION_PATTERN.match(a)` — anchored at the cell start and keeping the whole cell string, never `findall`/splitting:

- **Multi-accession cells (`messy1`)** — cells holding several accessions under mixed delimiters (`,` `;` `/` space) kept only the whole cell as one "accession," silently dropping every accession after the first: 21 real accessions collapsed to 10 mangled strings.
- **Prose-embedded accessions (`messy3`)** — cells with accessions buried in prose don't *start* with an accession, so the whole row was dropped: 8 accessions across 4 worlds collapsed to 1 mangled string, and the job then ended a bare `failed` with no explanation.

**Fix**: `read_excel()` now extracts via `ACCESSION_PATTERN.findall()` over each cell in the detected accession column (order-preserving, duplicates collapsed), and re-keys `expected_species` per extracted accession. `ACCESSION_PATTERN` and `classify_accession()` were **not** touched (per `CLAUDE.md`). Separately, `nucleva/app/pipeline/runner.py` now populates `status_detail` on every terminal state (completed/partial/failed) with the fetch breakdown, so a failed job is never silent again (the extraction count was already surfaced via `Job.total_accessions`).

**Verified**: regression tests written first and shown red against the unfixed code (`tests/test_messy_file_extraction.py`, 6 tests), green after the fix; the 42-case reference table and full root (135) + nucleva (45) suites stay green — **180 total**. Live re-submission through the running web app: `messy1` 10 → **21** (`completed`, all found), `messy3` 1 → **8** across all worlds (`completed`, was silent `failed`), `messy2`=6 / `messy4`=5 unchanged, every job carrying a populated `status_detail`.

**Deferred (logged, not fixed)**: species-column detection is English-header / Latin-binomial only, so non-English headers and common names (`messy4` Spanish) are silently not verified — a low-severity limitation (accession extraction is unaffected, and common names can't be verified against Latin DB names anyway). Scanned-image PDF (K-008) and text-PDF (K-007) remain **untested**, not passed — all 4 stress-test files are `.xlsx`, no PDF. See `docs/KNOWN_ISSUES.md` K-029/K-030/K-031 and `TASK2_STRESS_TEST_REPORT.md`.

### Fixed — 2026-07-08 (P1: closed the remaining signup trial-limit bypass)
The 2026-07-06 pass closed the unlimited-accounts angle of K-022 (invite-code gate) but left the underlying issue open: `POST /auth/signup` still returned the real verification token directly in its JSON response body, so any client could self-verify with zero inbox access — if the invite gate were ever left unconfigured in a real deployment, the original bypass would return in full.

Added `config.DEV_MODE` (`bool`, default `False` — secure by default), read live in `signup()` rather than imported as a bound constant so it stays overridable in tests. `SignupResponse.verification_link` is now `str | None`, populated only when `DEV_MODE` is true; `nucleva/config_template.json` documents `"dev_mode": false`. The token is still printed server-side **unconditionally** — console/log access is operator-only, not a remote attack surface, and it's what lets a beta operator manually relay the link to a hand-invited tester until real email is built (F4). Local dev/tests set `DEV_MODE` true explicitly (`nucleva/tests/conftest.py`), mirroring how a real local `config.json` would.

New tests confirm the response leaks nothing when `DEV_MODE` is off, and that the account can still be verified via the server-printed token (proving the fix doesn't orphan real signups). Full suite: 174 tests (129 root + 45 nucleva) passing. See `docs/KNOWN_ISSUES.md` K-022 (now fully Fixed), `DECISIONS.md` D-023, `SECURITY.md`.

### Fixed — 2026-07-07 (P5: NCBI API key load was CWD-relative, not deploy-safe)
`ena_pipeline.py::_load_ncbi_api_key()` read `Path("config.json")` — resolved against the process's current working directory, not an absolute path next to the script. The documented launch command happened to make this work today by accident of where the process starts from, but on a hosting platform with a different working directory (or where only `nucleva/config.json` is provisioned), the key would silently fail to load and the Entrez rate limiter would silently fall back to the unauthenticated 3/sec ceiling instead of 10/sec — with nothing surfacing the misconfiguration.

Fixed: an `NCBI_API_KEY` environment variable now takes priority (env vars are process-wide, immune to CWD); the `config.json` fallback is now resolved via `Path(__file__).resolve().parent`, always next to `ena_pipeline.py` itself, never the caller's cwd. `nucleva/app/main.py` now prints a one-line startup warning if the resolved key is empty, so a misconfigured deploy is visible immediately rather than showing up later as unexplained Entrez slowness. New regression tests (`tests/test_ncbi_api_key.py`) lock in both the env-var priority and the CWD-independence (a `config.json` planted in an unrelated directory is confirmed not to be picked up). See `docs/KNOWN_ISSUES.md` K-025.

### Fixed / Added — 2026-07-07 (independent repo audit follow-up — abuse caps + doc corrections)
Continuation of the 2026-07-06 audit pass below, closing two more findings from `Fable Suggested.md`:

- **No upload size cap or accession-count cap (P3)** — `POST /jobs/submit` read uploads with no size ceiling and classified files with no limit on distinct accessions, so one request could read an arbitrarily large file into memory and/or drive an effectively unbounded number of outbound ENA/NCBI/DDBJ calls under a single trial reservation. Added a 5 MB upload ceiling (413 if exceeded) and a cap of 2,000 distinct listed accessions per file (400 if exceeded, with a message asking the user to split the file). The accession cap was first drafted at 500 (matching a `CLAUDE.md` performance claim) but raised to 2,000 on review, since 500 was more conservative than the 1,000 listed accessions already verified working live. **Important scope note**: this cap bounds how many accessions a file *lists* — it does not bound how many rows a single Study/BioProject accession *expands to* once fetched (K-019's concern), which sails through this cap untouched. A specific design for that separate problem (an ENA count-only pre-check, then a per-accession output file or a size-limited flag file) was scoped during this pass but deliberately **not built** — see `docs/KNOWN_ISSUES.md` K-019's 2026-07-07 update and K-024.
- **Stale documentation (P8)** — `README.md` described a `pipeline_export.py` module that doesn't exist anywhere in the repo, listed non-existent `classifier.py`/`file_reader.py` files instead of the real `classify.py`/`fetchers.py`/`outputs.py`, and its API table omitted the working `GET /jobs/{job_id}/download/{filetype}` endpoint. `CLAUDE.md` still described the removed `GalaxyClient` class as the project's one intentional use of OO design, when `galaxy_bridge.py` has used `bioblend.galaxy.GalaxyInstance` throughout since the K-005 rewrite. `DECISIONS.md` D-013 was built entirely around that removed class with no note that it was superseded. All corrected to match the actual code; D-013 marked superseded rather than deleted. See `docs/KNOWN_ISSUES.md` K-028.
- Also added `docs/KNOWN_ISSUES.md` tracking entries for three previously-undocumented open gaps found in the same audit, so the docs don't silently imply they're resolved: K-025 (web-app NCBI key load is CWD-relative, not deploy-safe), K-026 (SQLite/Postgres migration for Task 3 not yet started), K-027 (the "large batch stays non-blocking" claim has never been checked against real fetch latency).

### Fixed / Added — 2026-07-06 (independent repo audit — security & dependency fixes)
An independent, read-only audit of the full repository (`Fable Suggested.md`) found and this pass fixed four issues, in dependency order (each verified with a passing regression test before commit):

- **Root `requirements.txt` missing `requests`/`openpyxl`** — a clean `pip install -r requirements.txt` followed by running the CLI raised `ModuleNotFoundError: requests` immediately. Added both packages. See `docs/KNOWN_ISSUES.md` K-021.
- **Trial limit bypassable via unlimited self-serve accounts** — `POST /auth/signup` returned its own verification token in the response body (self-verify with no inbox), and email-format validation doesn't bound distinct real users, so anyone could create unlimited 5-run accounts. Added a config-driven invite-code gate (`config.INVITE_CODES`, off by default, single-use enforced via a unique `User.invite_code` column) to bound account creation to hand-invited beta testers. The token-in-response-body issue itself remains a separate, still-open follow-up. See `docs/KNOWN_ISSUES.md` K-022, `DECISIONS.md` D-023.
- **Upload filename path traversal** — `POST /jobs/submit` built the stored file path directly from the client-supplied filename, which Starlette does not sanitize; a name like `../../../../tmp/evil.txt` escaped `uploads/` while still passing the extension whitelist. Filenames are now reduced to a bare basename before touching the filesystem, plus a defense-in-depth check that the resolved path stays under `UPLOADS_DIR`. See `docs/KNOWN_ISSUES.md` K-023.
- **Galaxy submission leaked World 2/3/4 placeholders** — `galaxy_bridge.py::get_run_accessions()` filtered only the exact strings `"NOT_FOUND"`/`"N/A"`/`""`, so World 2/3/4 rows' placeholder `run_accession` values (e.g. `"N/A (sequence record, not a run)"`) survived and would have been submitted to Galaxy's `fasterq-dump` tool on the integrated `--galaxy` path. Replaced with a pattern-based filter. See `docs/KNOWN_ISSUES.md` K-020.

### Fixed — 2026-07-05 (Phase 1, Task 2 — accession classification coverage testing)
Before starting the broader messy-real-file stress test, ran a targeted
27-accession coverage file (one example per documented category: SRA
SRR/SRX/SRS/SRP, BioProject/BioSample, genome assemblies, RefSeq
nucleotide/protein, GenBank nucleotide, UniProt Swiss-Prot/TrEMBL) through
the actual running web app — not just the CLI — to check classification
coverage before testing against messy real-world files. Found and fixed four
distinct bugs, in two sequential, separately-approved fixes.

**Fix 1 — pattern gaps (accessions invisible before classification ever ran):**
- `SRP`/`ERP`/`DRP` (SRA Study accessions — the sibling of Sample/Experiment/
  Run/BioProject, all four of which already worked) had no entry at all in
  `ACCESSION_PATTERN`, the regex used to detect the accession column and
  extract values during file reading. A file containing `SRP000032` had it
  silently vanish from the job — 27 accessions in, 26 accessions out, with
  zero warning. New `'sra_study'` record type added (`WORLD_1_TYPES`), not
  merged into `'bioproject'`, since downstream output reports on the exact
  type string. Live-verified: `SRP000032` correctly expanded to 3,273 real
  ENA run rows once recognized — the identical "one accession, many runs"
  mechanism BioProject accessions already use, so no fetch-side changes were
  needed.
- `AC_` (RefSeq genomic, alternate/haplotype assembly) was missing from the
  RefSeq prefix list in both `ACCESSION_PATTERN` and `classify_accession()`
  — found by diffing the code's 13-prefix list against NCBI's actual current
  RefSeq prefix table. Confirmed live and current, not deprecated:
  `AC_000001` resolves right now (`Ovine mastadenovirus A, complete genome`).
- See `docs/KNOWN_ISSUES.md` K-017 for full detail.

**Fix 2 — routing bugs (correctly recognized, sent to the wrong database):**
- `NP_`/`XP_`/`YP_`/`WP_`/`AP_` (RefSeq **protein**) were lumped into the
  same `'refseq'` type as RefSeq **nucleotide** prefixes, and `'refseq'`
  only ever routed to `fetch_one_world2()`, which always queries NCBI Entrez
  `db=nuccore` — a database these accessions don't exist in. Confirmed live
  for all 5 prefixes that they resolve correctly (with the expected
  organism) in `db=protein` and not in `db=nuccore`. `AP_` was found
  affected by the same bug mid-fix — it had already passed Fix 1's
  pattern-match test, but nobody had checked which database it actually
  lives in. Fixed via a new World 4 (`'refseq_protein'`, `WORLD_4_TYPES`),
  following the extensibility pattern `CLAUDE.md` had already pre-approved
  ("If a World 4 is ever added, continue this naming pattern —
  `fetch_one_world4`"). `query_entrez_protein()`/`fetch_one_refseq_protein()`
  mirror the existing nucleotide functions exactly, just `db=protein`.
- `GCA_`/`GCF_` (genome assembly) accessions were also routed to
  `fetch_one_world2()` (`db=nuccore`), which cannot resolve them at all.
  Confirmed live this isn't fixable by pointing at a different database the
  same way as protein: `esearch`/`esummary` against `db=assembly` correctly
  finds these accessions, but `efetch` explicitly rejects
  `rettype=fasta` for `db=assembly` — an assembly has no single fetchable
  sequence, it's a whole genome package (multi-hundred-MB to multi-GB).
  Per this project's own established rule (`CLAUDE.md` Performance
  Expectations: never bulk-download full genomes to the user's machine),
  the fix is deliberately metadata-only: `query_entrez_assembly()`/
  `fetch_one_assembly()` return organism, species-match, assembly status,
  and the official FTP path — no sequence content. Added a new `ftp_path`
  column to the "Sequence Records" sheet, the only actionable thing to give
  a user for an assembly row.
- **A real crash found and fixed while building the assembly fix**:
  `format_fasta_record()` raised `AttributeError: 'float' object has no
  attribute 'splitlines'` — reproduced directly, not just reasoned about —
  when an assembly row (no `_fasta_full` key) is merged into the same
  DataFrame as a World 2/3/4 row that has one: pandas fills the missing key
  with `NaN` (a float) once the column exists at all, not with an absent
  key. Fixed by making `format_fasta_record()` reject non-string input the
  same way it already rejects `"N/A"`. Also fixed a related, now-exposed
  inaccuracy: the "N sequences written" terminal message read
  `len(ok_world2)` (row count) instead of `write_fasta_file()`'s actual
  return value — harmless before this fix (every "OK" World 2/3 row always
  had real FASTA content), wrong now that an assembly row can be "OK" with
  zero sequence content.
- See `docs/KNOWN_ISSUES.md` K-018 for full detail.

**Verification, both fixes**: a 42-case accession-type reference table
(reconstructed from `classify_accession()`'s own regex branches, since the
project's original reference table was pasted into a chat during early
development and never saved verbatim in the repo — see
`PROJECT_HISTORY.md:526`), now locked in as `tests/test_accession_classification.py`,
passes 42/42 with zero regressions on the 38 categories that already worked.
Full suite re-run after both fixes: 97 CLI tests + 35 web app tests, all
passing. Live end-to-end verification through the actual running web app
(not just the CLI) for both fixes: `SRP000032`/`AC_000001` (Fix 1) and a
real mixed file of `NP_000537.3` + `GCF_000001405.40` (Fix 2) — the latter
came back `completed`, with the real downloaded Excel file's "Sequence
Records" sheet showing the correct `ftp_path` for the assembly row, and the
real downloaded FASTA file containing only the protein sequence with zero
attempt to fetch the genome.

Design reasoning for both Fix 2 choices (World 4 vs. merging into World 2;
metadata-only for assembly vs. any form of download) recorded in
`DECISIONS.md` D-021/D-022. One open question surfaced but deliberately
**not** resolved during this work: Study/BioProject accessions can expand
to thousands of output rows from a single input row (live-verified:
`SRP000032` alone produced 3,273 real run rows) — output/UX design and
trial-run accounting at that scale haven't been evaluated. See
`docs/KNOWN_ISSUES.md` K-019 and the corresponding open entry in
`DECISIONS.md`.

### Added — 2026-07-04 (Phase 0, Task 1, Stage 4 of 4 — outputs, downloads, trial limit)
> **Status: DONE — code, 47 automated tests, and live end-to-end verification
> against real APIs all complete. Task 1 as a whole is now done.** See the
> "Verified" entry at the end of this section for the live-run detail.

- **Output generation** (`nucleva/app/pipeline/outputs.py`): `generate_outputs(job)`
  reuses `ena_pipeline.py`'s `save_results()` completely unchanged — builds
  the same DataFrame shape the CLI's own `fetch_all()` produces from
  everything already stored in each `JobAccession.result_data` since Stage
  3, and lets `save_results()` write the multi-sheet Excel file and (via
  Task 0's corrected `write_fasta_file()`) the companion FASTA file for any
  World 2/3 sequence records. No new Excel/FASTA-writing logic was added.
  Files are written once, immediately after a job's fetch step finishes, to
  `nucleva/outputs/<user_id>/<job_id>/results.xlsx` — not regenerated on
  every download request. `Job.excel_path`/`Job.fasta_path` (new nullable
  columns) record where they ended up; `fasta_path` stays `None` for jobs
  with no World 2/3 hits, which is expected, not an error.
- **`GET /jobs/{job_id}/download/{filetype}`** (`filetype` is `excel` or
  `fasta`): authenticated, ownership-checked with the same 404-not-403
  pattern as `GET /jobs/{job_id}` (a job ID's existence is never revealed
  to a user who doesn't own it — PHASE0_BRIEF Task 1 acceptance criterion).
  Returns a specific, plain-language 404 reason when a file isn't
  available: job not finished yet, vs. this job genuinely has no FASTA
  output, vs. no output at all (e.g. a trial-limit-rejected job).
- **Trial-limit enforcement** (PHASE0_BRIEF requirement #4), via an atomic
  reserve-then-refund design (`DECISIONS.md` D-019) — not a simple
  before/after gate:
  - `pipeline/runner.py`'s `_reserve_trial_run()` atomically increments
    `trial_runs_used` in one conditional `UPDATE ... WHERE trial_runs_used
    < trial_run_limit`, executed at the top of `run_job()` **before any
    external API call**. If it affects zero rows, the job is immediately
    marked `"failed"` with `status_detail = "Trial limit reached..."` and
    zero fetch calls happen. The atomicity (enforced by the database, not
    a Python read-then-write) is what makes this correct even if the same
    user submits two jobs at nearly the same moment.
  - If the fetch step then crashes due to a genuine internal error (not a
    trial-limit rejection, not a real fetch outcome), `_refund_trial_run()`
    gives the reservation back — a bug on this project's side should not
    cost the user one of their limited trial runs.
  - If the fetch step genuinely completes — `completed`, `partial`, or
    even `failed`-because-nothing-was-found — the reservation is **kept**:
    real external API cost was incurred regardless of outcome. Also kept
    (not refunded) if output generation crashes *after* a successful
    fetch, since the expensive/limited part (real API calls) already
    happened by that point.
  - `POST /jobs/submit` also does a cheap early read-only check (403 if
    already at the limit) purely as a UX nicety — avoids uploading and
    classifying a file for a job that would immediately fail — but this is
    explicitly **not** the authoritative enforcement; `run_job()`'s atomic
    reservation is.
- **Per-user `trial_run_limit`** (`DECISIONS.md` D-020): moved from a
  single global `TRIAL_RUN_LIMIT` config constant (still the *default for
  new signups*) to a column on each `User` row, snapshotted once at signup
  time. This is what makes grandfathering possible: the project owner's
  first 5-10 invited beta testers, signing up while the config default is
  still `5`, permanently keep `5` even after that default is later lowered
  (e.g. to `3`) for everyone who signs up afterward — no manual per-user
  action needed, though the owner does need to remember to actually change
  `config.json` after the last invited tester signs up, before opening
  signups more broadly.
- **Deferred, not built**: multi-file submission (mirroring the CLI's
  up-to-10-files-at-once capability) — confirmed as an explicit scope
  decision during Stage 4 planning, not an oversight. See
  `docs/KNOWN_ISSUES.md` K-016 for the full reasoning and the design notes
  for if/when it's built later (trial-limit counting would be per file,
  falling out of the per-`Job` reservation design above for free).
- **A third instance of Stage 3's test-isolation bug pattern, found and
  fixed the same session** (`docs/KNOWN_ISSUES.md` K-014, updated):
  `pipeline/outputs.py`'s `generate_outputs()` writes to
  `config.OUTPUTS_DIR` directly, the same structural gap as Stage 3's
  `SessionLocal`/`UPLOADS_DIR` bugs. The very first test run after this
  module was written (before its `conftest.py` override existed) hit an
  unrelated bug in a test fake-fetch function and crashed mid-write,
  leaving two empty leftover directories in the real `nucleva/outputs/` as
  debris — not a bug that persisted after the fix, which was added in the
  very next edit. Traced by timestamp, cleaned up, and confirmed with a
  fresh full-suite re-run that `nucleva/outputs/` stays completely empty.
- 47 automated tests passing project-wide (12 new for Stage 4, across
  `test_downloads.py` and `test_trial_limit.py`): completed/partial/failed
  jobs each consume exactly one trial run, a crash during fetching is
  refunded, a crash during output generation is not, the 6th job after 5
  genuine completions is correctly rejected (by the early `submit_job()`
  check, since by then `trial_runs_used` has already reached the limit
  through real completions — not a race), two users' trial counts are
  independent, download ownership is enforced, and a job with no World 2/3
  hits correctly has no FASTA file to download.
- **Live end-to-end verification against real external APIs** (not
  mocked), completing Task 1: submitted a real mixed-world file (`SRR000001`
  — World 1, ENA; `NC_045512.2` — World 2, NCBI Entrez; `P69905` — World 3,
  UniProt; plus one fabricated WGS-style accession expected not to exist)
  through a running `uvicorn` server. Job correctly landed on `partial` (3
  found, 1 `not_found`). The real downloaded Excel file was opened and
  inspected directly: 6 correctly-populated sheets (All Results, Sequence
  Records, Summary, For Galaxy, Species Breakdown, Not Found), with
  `P69905` correctly identified as real human hemoglobin subunit alpha and
  `NC_045512.2` correctly flagged as a species mismatch (its real organism
  is *Severe acute respiratory syndrome coronavirus 2*, not the "Homo
  sapiens" declared in the test file). The real downloaded FASTA file was
  checked programmatically against every one of Task 0's acceptance
  criteria: zero blank lines between records, every header immediately
  preceded by a sequence line, and consistent 70-column wrapping across
  both records. A second real user, signed up separately, was confirmed
  blocked with `404` attempting to fetch both the first user's job metadata
  and its downloads. The full 5-run trial limit was exercised against 5
  genuinely completed jobs (not mocked) — `trial_runs_used` correctly
  reached `5`, a real 6th submission was rejected with `403` by
  `submit_job()`'s early check, and `trial_runs_used` never moved past `5`.
  Server log reviewed directly: no errors across the entire run. Automated
  suite re-confirmed passing (47/47) afterward, and all manual-verification
  artifacts (uploaded files, generated outputs, test user accounts) were
  cleaned up from the real `nucleva.db`/`uploads/`/`outputs/` afterward.
  **This completes Task 1 as a whole.**

### Added — 2026-07-04 (Phase 0, Task 1, Stage 3 of 4 — job execution)
- `nucleva/app/pipeline/runner.py` — `run_job(job_id)`, the function that
  actually executes a submitted job's fetch step. `POST /jobs/submit` now
  enqueues this as a FastAPI `BackgroundTasks` task immediately after
  creating the job, so the HTTP response returns instantly (confirmed
  0.015s against a live server) while the real fetching happens afterward.
- **Why `BackgroundTasks` and not `asyncio`**: the reused fetch logic
  (`requests` + `ThreadPoolExecutor`, unchanged from `ena_pipeline.py`) is
  synchronous, blocking I/O. Calling it directly inside an `async def`
  route would block the event loop for every other request on the server
  while one job fetched. `BackgroundTasks` hands a plain sync function to
  Starlette's threadpool instead, which keeps the rest of the API
  responsive. This is the "simplest, adequate for beta-scale concurrency"
  option named directly in `PHASE0_BRIEF.md` Task 1 requirement #2.
- **Concurrency model inside one job**: `run_job()` fetches every accession
  in a job concurrently via `ThreadPoolExecutor(max_workers=MAX_WORKERS)` —
  the exact same 15-worker pattern `ena_pipeline.py`'s own `fetch_all()`
  already uses for the CLI, reused rather than inventing new concurrency
  logic. **Database writes are single-threaded**, however: worker threads
  only perform the network fetch and return a result; the one background-
  task thread that owns the DB session processes each future's result via
  `as_completed()` and writes it, one at a time, as it completes.
  SQLAlchemy sessions are not safe for concurrent use across threads, so
  this separation (concurrent fetch, serial DB write) is required for
  correctness, not just a stylistic choice.
- **Job status lifecycle** (`nucleva/app/models.py` `Job.status`):
  `queued -> running -> completed | failed | partial`. Set to `"running"`
  as soon as the background task starts, then rolled up from every
  accession's individual outcome once all fetches finish: `"completed"` if
  every accession was found, `"failed"` if none were, `"partial"`
  otherwise — so a 200-accession job with 3 failures is correctly marked
  `partial`, not `failed` (PHASE0_BRIEF Task 1 requirement #3).
- **Per-accession status** (`JobAccession.status`): `found` / `not_found` /
  `error`. `error` is a new state not present in `ena_pipeline.py`'s own
  fetch functions (which fold every failure mode into `NOT_FOUND`) — it's
  raised one level up, in `runner.py`'s `_fetch_safe()` wrapper, and only
  fires if `fetch_one_routed()` itself raises an unexpected exception for
  that one accession (a genuine bug or unhandled edge case), as opposed to
  a clean "tried ENA/NCBI/DDBJ, genuinely not there" result. The raw
  exception message is stored in the new `JobAccession.result_data` column
  alongside every other accession's raw fetch result.
- **Crash safety net**: if anything unexpected fails during the whole fetch
  step (not just one accession), `run_job()` catches it, prints the error,
  and marks the job `"failed"` rather than leaving it stuck on `"running"`
  forever — because to a tester that would look identical to the server
  having silently died mid-job, with no way to tell the difference or
  retry.
- `nucleva/app/pipeline/fetchers.py` — thin bridge importing
  `fetch_one_routed` and `MAX_WORKERS` directly from `ena_pipeline.py`
  (same reuse pattern as Stage 2's `classify.py`), rather than duplicating
  the dispatch logic. This is also what makes the rate limiter below
  genuinely global: `fetch_one_routed()`'s World 2 path already goes
  through `ena_pipeline.py`'s module-level `entrez_rate_limiter`, and since
  this bridge module is only ever imported once per running FastAPI
  process, every job from every user shares that same limiter instance.
- 6 new automated tests (`nucleva/tests/test_runner.py`), all using a
  monkeypatched fake `fetch_one_routed` for determinism (see "Two test-
  isolation bugs" below for why real network calls in the automated suite
  were rejected) — completed/failed/partial status rollup, per-accession
  `error` on an unexpected exception, and the crash-safety-net path. 35
  automated tests passing project-wide.
- **Live verification against real external APIs** (not mocked): submitted
  a real mixed-world file — a genuine SRA run accession (`SRR000001`,
  World 1 → ENA), a genuine RefSeq accession (`NC_045512.2`, the SARS-CoV-2
  reference genome, World 2 → NCBI Entrez), a genuine UniProt accession
  (`P69905`, World 3 → UniProt REST), and one fabricated WGS-style
  accession (`ZZZZ99999999`, World 2, expected not to exist) — against a
  live `uvicorn` server. Result: job correctly landed on `partial` status
  (3 `found`, 1 `not_found`), and the pipeline correctly flagged a genuine
  species mismatch on real data (`NC_045512.2` is *Severe acute respiratory
  syndrome coronavirus 2*, not the "Homo sapiens" declared in the test
  file's species column) — proof the species-verification logic (D-002)
  still works correctly end-to-end through the new web app path, not just
  in the original CLI. This also resolves `docs/KNOWN_ISSUES.md` K-006:
  World 2 (NCBI Entrez) live network behavior is now confirmed working,
  alongside World 3 (UniProt), which was already confirmed in an earlier
  Phase 1 session.
- **Two test-isolation bugs found and fixed** (in test setup, not
  application code) while carrying out the live verification above:
  1. `run_job()` opens its own SQLAlchemy session directly via
     `SessionLocal()` — the correct, standard pattern for `BackgroundTasks`
     work, since FastAPI's `Depends()` override mechanism (used to swap in
     an isolated test database for regular request handling) only applies
     within request handling, not background tasks. Without accounting for
     this, every test that submitted a job had its background task silently
     write status updates to the **real** `nucleva/nucleva.db` on disk
     instead of the test's isolated temp database, while the test's own
     `GET` request (correctly routed through the override) read from the
     isolated one — so every job appeared stuck on `"queued"` from the
     test's point of view. **Fixed** by monkeypatching
     `nucleva.app.pipeline.runner.SessionLocal` to the same test session
     factory inside the `client` test fixture
     (`nucleva/tests/conftest.py`). Confirmed by direct inspection that no
     actual test data had leaked into the real database (all affected
     queries returned no matching row and no-opped, since the job IDs only
     existed in the isolated test database).
  2. The same class of bug existed for uploaded files: `POST /jobs/submit`
     writes to `config.UPLOADS_DIR` directly (also not dependency-injected),
     so every automated test run since Stage 2 was introduced had been
     silently writing real files into the real `nucleva/uploads/` directory
     with no cleanup. **Fixed** the same way — monkeypatching
     `nucleva.app.routers.jobs.UPLOADS_DIR` to a per-test temp directory in
     the same fixture. ~29 accumulated stray files from earlier test runs
     this session were found and deleted as part of this fix.

### Added — 2026-07-04 (Phase 0, Task 1, Stage 3 of 4 — global rate limiter)
- `rate_limiter.py` (new file, repo root) — `SlidingWindowRateLimiter`, a
  generic, dependency-free rate limiter enforcing "no more than N calls to
  `.acquire()` in any trailing 1-second window." Placed at the repo root
  (not inside `nucleva/`) specifically so the dependency direction stays
  one-way: `nucleva` already imports from `ena_pipeline.py` (Stage 2's
  `classify.py` pattern), and this keeps the CLI script from ever needing
  to import anything from the web app's package.
- **In `ena_pipeline.py`**: replaced `_entrez_semaphore =
  threading.Semaphore(MAX_WORKERS_ENTREZ)` — a concurrency cap, not an
  actual rate cap — with `entrez_rate_limiter =
  SlidingWindowRateLimiter(ENTREZ_RATE_WITH_KEY if NCBI_API_KEY else
  ENTREZ_RATE_NO_KEY)`, and updated `fetch_one_world2()`'s single call site
  accordingly. No changes to classification, the ENA→NCBI→DDBJ fallback
  order, or retry logic — confined entirely to the Entrez throttling
  mechanism. Diff reviewed line-by-line with the project owner before
  committing (touches the original CLI script directly).
- **Bug fixed as part of this same change**: `MAX_WORKERS_ENTREZ` was
  hardcoded to `3` regardless of whether an NCBI API key was configured, so
  the CLI never actually used NCBI's faster 10-requests/sec allowance even
  when a real key was present in `config.json` — it was silently
  rate-limiting itself 3x more aggressively than necessary. Replaced with
  two explicit constants, `ENTREZ_RATE_NO_KEY = 3` and
  `ENTREZ_RATE_WITH_KEY = 10`, selected dynamically based on whether
  `NCBI_API_KEY` is set.
- **Why this had to happen now, in Stage 3, not deferred**: the original
  per-process semaphore only throttled Entrez calls within one Python
  process. The web app can run many jobs from many different users
  concurrently within a *single* `uvicorn` process — up to 10 simultaneous
  jobs, each internally capable of issuing several concurrent Entrez calls,
  could collectively have exceeded NCBI's actual rate limit even though
  each individual job's semaphore looked correctly capped in isolation.
  Because `fetch_one_world2()` (used by both the CLI and, via
  `fetch_one_routed()`, the web app) is the single function every Entrez
  call passes through, and this module is only ever loaded once per running
  FastAPI process, one shared `entrez_rate_limiter` instance now genuinely
  throttles every accession, every job, and every user together — not
  per-job, not per-process-within-the-CLI's-own-multi-file-mode. Satisfies
  PHASE0_BRIEF Task 1 requirement #7 directly.
- **Known, explicitly documented limitation carried forward** (see
  `docs/KNOWN_ISSUES.md`): this is a true global limiter only within a
  single running process. It does not coordinate across separate OS
  processes — including `ena_pipeline.py`'s own `ProcessPoolExecutor`
  multi-file CLI mode, and any future multi-worker deployment of the web
  app. The web app currently assumes exactly one `uvicorn` process; no
  deployment configuration exists yet (Task 3), so this is a hard
  requirement to carry into that work, not yet enforced by anything today.
- Verified with a standalone throttle test (12 `.acquire()` calls at a
  configured rate of 5/sec correctly took ~2.0 seconds wall-clock, not
  instant) and confirmed live that `entrez_rate_limiter` correctly resolves
  to 10/sec when a real NCBI API key is present in the local `config.json`.

### Added — 2026-07-04 (Phase 0, Task 1, Stage 2 of 4)
- `POST /jobs/submit`, `GET /jobs/`, `GET /jobs/{job_id}` — file upload,
  job creation, and accession classification, reusing
  `ena_pipeline.py`'s `read_input_file()` / `classify_accession()` directly
  via a new thin bridge module, `nucleva/app/pipeline/classify.py`, rather
  than duplicating that logic (PHASE0_BRIEF Task 1 requirement #1).
- New `Job` and `JobAccession` SQLAlchemy models (`nucleva/app/models.py`):
  a job belongs to one user and has many per-accession child rows, each
  storing its own classification, any expected species from the uploaded
  file, and (as of this stage) a `status` field that stays `"queued"` until
  Stage 3 wires in real fetching.
- Cross-user ownership enforced as a `404 Not Found` (not `403 Forbidden`)
  on `GET /jobs/{job_id}` for a job belonging to a different user — a
  `403` would confirm the job ID exists at all, even if inaccessible; `404`
  reveals nothing about other users' job IDs. This same pattern is what
  Stage 4's authenticated download endpoint will need.
- **Safety fix, contained to the new bridge module**: `read_input_file()`
  calls `sys.exit()` on unrecoverable parse errors — correct behavior for a
  CLI, but calling it from inside a running web server would kill the
  whole server process on a single bad upload, not just fail that one
  request. `classify.py`'s `classify_file()` catches `SystemExit` and
  converts it into an ordinary `ValueError` -> `400 Bad Request` response.
  `ena_pipeline.py` itself is unchanged.
- 17 tests passing (`nucleva/tests/test_jobs.py`): unsupported file
  extension rejected, file with no extractable accessions rejected,
  correct classification of a real mixed World 1/2/3 accession fixture
  with species carried over from the file, list/get endpoints scoped to
  the authenticated user only, cross-user access blocked with `404`.
  Extracted the shared isolated-test-database `client` fixture out of
  `test_auth.py` into a new `nucleva/tests/conftest.py` so it isn't
  duplicated between test files.
- Manual live-server verification: real signup → verify → login → file
  upload → correctly classified accessions
  (`sra_run`/`refseq`/`genbank_nucleotide`/`uniprot_protein`) returned,
  each with the species carried over from the uploaded file.
- Added `pandas`, `openpyxl`, `requests` to `nucleva/requirements.txt` —
  transitively required because `classify.py` imports `ena_pipeline.py`
  directly, and that module hard-imports these at the top level regardless
  of which specific function is being called.

### Added — 2026-07-03 (Phase 0, Task 1, Stage 1 of 4)
- `nucleva/` — new FastAPI web app foundation. Previously did not exist as
  running code anywhere in the project (only a Streamlit dashboard with
  mocked placeholder data); README/ARCHITECTURE docs describing it as
  partially built were inaccurate. See `README.md` "Current Status" for the
  correction.
- SQLite database via SQLAlchemy (`nucleva/app/database.py`, `models.py`).
- `User` model with bcrypt-hashed passwords (bcrypt used directly, not
  `passlib`, which is unmaintained and breaks against bcrypt>=4.x).
- JWT authentication (`python-jose`, HS256): `POST /auth/signup`,
  `GET /auth/verify`, `POST /auth/login`, `GET /auth/me`, `GET /health`.
  Email verification is dev-mode only for now — link is printed/returned
  rather than emailed, since no email service is wired up yet.
- `trial_runs_used` column added to `User` now (ahead of Stages 3-4 actually
  using it) to avoid a later schema migration.
- 10 passing integration tests (`nucleva/tests/test_auth.py`) plus manual
  end-to-end verification against a live running server.
- Remaining Task 1 work (file upload + job tracking, real database fetching,
  output files/download endpoint, trial-limit enforcement) tracked as
  Stages 2-4 — see `PHASE0_BRIEF.md`.

### Fixed — 2026-07-03 (Phase 0, Task 0)
- FASTA export wrote an extra blank line between every record
  (`fh.write(seq + "\n\n")`), confirmed via a real 231-record export file
  (231 records, 231 blank lines, a perfect 1-to-1 match). Many alignment
  tools treat a blank line as a record boundary rather than ignorable
  whitespace, silently corrupting downstream alignments.
- Introduced `format_fasta_record()` / `write_fasta_file()` in
  `ena_pipeline.py` as the single shared FASTA export path, so the CLI and
  future web app export both go through the same fix point. Records are now
  written back-to-back with zero blank lines, consistently re-wrapped at 70
  columns, file ends with exactly one trailing newline.
- Verified: 12 passing tests (`tests/test_fasta_export.py`) including a
  regression fixture (`tests/fixtures/pigs_trimmed_buggy.fasta`); re-ran the
  original 231-record bug file through the fix (231 blank lines → 0); and a
  manual MUSCLE 5.3 alignment of fixed output showed clean record boundaries
  with no corruption/gap artifacts.

### Known issues carried forward — see `docs/KNOWN_ISSUES.md`
- Stage-ordering bug in Galaxy reference-genome resolution (resolver needs a connected Galaxy client that isn't established until a later stage)
- Hardcoded NCBI API key present directly in `ena_pipeline.py` — needs to move to `config.json` and be rotated
- `galaxy_connector.py` and `galaxy_bridge.py` coexist with overlapping responsibility
- PDF reading verified only via syntax/logic checks, not against a real PDF file
- No final product name chosen
- **Resolved this session**: World 2 (NCBI Entrez) live network path — confirmed working via Stage 3's live verification above (K-006, now fully resolved for both World 2 and World 3)
- **New**: the global Entrez rate limiter added in Stage 3 only enforces NCBI's rate limit correctly within a single running process — see K-015 in `docs/KNOWN_ISSUES.md` for the deployment constraint this creates

---

## [0.6.0] — Multi-File Concurrency & Parallel Dataset Processing

### Added
- Multi-file CLI support: `--input` now accepts multiple input files (`nargs="+"`) to be run together.
- `run_many_files()` — coordinates concurrent processing of up to 10 datasets in parallel using OS-level `ProcessPoolExecutor`.
- `_run_one_file_worker()` and `process_one_file()` — handles modularized single-file pipeline runs, keeping logging, checkpoints, and output files independent.
- Safe per-file checkpoint naming (`ena_pipeline_checkpoint_<safe_name>.json`) preventing race conditions during concurrent runs.

### Verified
- Executed the pipeline concurrently on 6 Excel datasets (`samplefile1.xlsx` through `samplefile6.xlsx`) containing over 200 samples/accessions.
- **World 3 (UniProt) Verified Live**: Confirmed live querying against the external UniProt REST API, successfully retrieving organism metadata, sequence lengths, protein names, and FASTA sequences.

---

## [0.5.0] — Mixed Accession-Type Support (World 1 / World 2 / World 3)

### Added
- `classify_accession()` — classifies any accession string into a specific type across three "worlds"
- World 2 support: RefSeq, genome assembly, GenBank nucleotide, and WGS/contig accessions, queried via NCBI Entrez E-utilities, returning FASTA sequences and metadata
- World 3 support: UniProt protein accessions, queried via the UniProt REST API, returning FASTA sequences and metadata
- `fetch_one_routed()` — single dispatch point classifying and routing each accession to the correct world-specific fetch path
- New "Sequence Records" output sheet for World 2/3 results
- Accompanying `.fasta` output file containing every retrieved World 2/3 sequence
- Per-world breakdown printed to the terminal before fetching begins
- Disambiguation logic distinguishing GenBank nucleotide accessions (always have a version-number suffix) from UniProt accessions (never have one)

### Changed
- `ACCESSION_PATTERN` expanded into one combined regex covering all known accession types across all three worlds
- `fetch_all()` now classifies the full batch up front and reports the type breakdown
- `save_results()` restructured to split World 1 (sequencing runs) and World 2/3 (sequence/protein records) into separate sheets, with a unified per-world summary

### Verified
- 100% correct classification against a full reference table of accession examples spanning all RefSeq sub-types, genome assemblies, GenBank nucleotide records, WGS contigs, and both UniProt accession length formats
- Correct disambiguation between easily-confusable GenBank and UniProt example pairs

---

## [0.4.0] — Galaxy Integration Rebuild (Stages 5–8)

### Added
- `galaxy_bridge.py` — new module implementing workflow-type detection, reference-genome resolution, sample-table generation, and Galaxy submission as one connected pipeline
- `detect_workflow_type()` — maps `library_strategy` to a workflow category (RNA-seq, variant calling, ChIP-seq, ATAC-seq, amplicon, etc.)
- `resolve_reference_genome()` — five-strategy cascade for finding a reference genome: Galaxy built-in genome list → Ensembl (across all six kingdom-specific endpoints) → NCBI RefSeq → manual prompt
- `generate_sample_table()` — builds a Galaxy-compatible sample table directly from verified pipeline results
- `GalaxyClient` class — lightweight custom REST client wrapping the Galaxy API (history creation, dataset upload, workflow invocation)
- `GALAXY_BUILTIN` lookup table mapping ~20 common species to Galaxy's standard built-in genome identifiers

### Changed
- `submit_to_galaxy()` in `ena_pipeline.py` rewritten to call `galaxy_bridge.run_galaxy_bridge()` instead of the earlier `galaxy_connector.py` path

### Fixed (partially — see Known Issues)
- Initial hardcoded species-remapping approach (e.g. mapping one specific cattle subspecies to its parent species' reference genome) was replaced with the general multi-strategy cascade above, after being identified as insufficiently general for real-world data diversity

### Known issue introduced
- Reference-genome resolution's first strategy requires a connected Galaxy client, but currently runs before the stage that establishes that connection — not yet fixed

---

## [0.3.0] — File Format Expansion and Phase 1 Solidification

### Added
- `read_docx()` — extracts accessions and species mentions from Word documents (any layout: tables, paragraphs, lists, directly-exported pages)
- `read_pdf()` — extracts accessions and species mentions from text-based PDFs (lazy-imports its PDF library so non-PDF users don't need it installed)
- `read_txt()` — extracts accessions and species mentions from plain text files
- `read_input_file()` — master router dispatching to the correct reader based on file extension
- Smart messy-file handling in `read_excel()`: detects buried/shifted header rows, detects species columns by content pattern (not just by name) when no exact name match is found
- BioSample-ID prioritization over run-accession IDs when both are present in the same file

### Fixed
- Species-extraction regex bug that incorrectly captured trailing words (e.g. extracting "Homo sapiens Accession" instead of "Homo sapiens")

### Verified
- 177/177 accessions on a clean Excel file
- 80/80 accessions on a real Word document, with corrected species extraction
- 493/493 accessions on a large, messy, directly-exported Excel file, including 341 correctly-flagged species mismatches

---

## [0.2.0] — Species Verification and Multi-Database Support

### Added
- `species_match()` — case-insensitive, subspecies-aware species comparison
- Species column auto-detection in input files (by name and, later, by content pattern)
- `query_ncbi()` and `query_ddbj()` — fallback database queries for samples not found in ENA
- 3-database fallback chain: ENA → NCBI SRA → DDBJ
- "Species Breakdown" and "Species Mismatch" output sheets

### Changed
- Accession pattern expanded to cover all known INSDC BioSample/SRA prefixes, not just `SAMN`
- Species is now read from the input file itself (via an optional column) rather than passed as a single command-line flag

---

## [0.1.0] — Initial Working Pipeline

### Added
- First working version of `ena_pipeline.py`
- Excel file reading with auto-detected accession column
- ENA Portal API querying
- Multi-sheet Excel output (Run Accessions, Summary, For Galaxy)
- Optional Galaxy submission via `bioblend`
- Parallel processing via `ThreadPoolExecutor` (15 workers) — replacing an initial sequential version that would have taken approximately 18 hours for ~178 samples, reduced to 2–4 minutes
- Retry logic (3 attempts per accession) and resume-from-checkpoint capability
- Live progress bar with ETA

### Fixed
- Initial file-reading bug that undercounted accessions due to reading only partial file output
