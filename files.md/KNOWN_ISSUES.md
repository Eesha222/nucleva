# KNOWN_ISSUES.md — NUCLEVA
> © 2026 Eesha Joshi. All rights reserved.

This document tracks every known bug, limitation, open question, and potential risk currently present in the project, based on direct inspection of the latest working script and the full project history. See `PROJECT_HISTORY.md` for narrative context and `DECISIONS.md` for the reasoning behind designs that produced some of these issues.

---


## K-001: Stage-ordering bug in Galaxy reference-genome resolution

**Status**: Resolved. Found already fixed during 2026-07-05 documentation review — code inspection confirms the fix; this entry was simply never updated when it happened.

**Description (historical)**: `resolve_reference_genome()` in `galaxy_bridge.py` was designed to first check whether Galaxy's own server already has a needed reference genome built in — this requires an already-connected `GalaxyClient` instance. The pipeline's stage order previously ran reference-genome resolution **before** the stage that established the Galaxy connection.

**Resolution**: `galaxy_bridge.py`'s `run_galaxy_bridge()` now explicitly connects first (Stage A: `connect()` + `create_history()`), then detects workflow type (Stage B), *then* resolves the reference genome (Stage C, passed the already-live connection from Stage A), then generates the sample table and submits (Stage D). The function's own docstring documents this exact fix: *"An earlier version of this tried to resolve the reference genome (Stage C) before connecting to Galaxy (Stage A)... This file fixes that by connecting first."* Confirmed directly by reading `run_galaxy_bridge()`'s current implementation — this is not aspirational language, the code genuinely calls `connect()` before `resolve_reference_genome()`.

**Note**: this doesn't change Phase 2's overall status — `galaxy_bridge.py` is still not fully verified end-to-end (see `CLAUDE.md`, `PHASE1_BRIEF.md`), and Galaxy integration work generally remains deferred until after beta (`PHASE2_BRIEF.md` Task 4). This entry only concerns the specific stage-ordering bug, which is fixed.

---

## K-002: Hardcoded NCBI API key in `ena_pipeline.py`

**Status**: Resolved. Found already fixed during 2026-07-05 documentation review, same as K-001 — code inspection confirms the fix; this entry was never updated when it happened.

**Description (historical)**: The script's configuration section used to contain a constant holding a real-looking NCBI API key value directly in plain text in the file.

**Resolution**: `ena_pipeline.py`'s `NCBI_API_KEY` is now populated via `_load_ncbi_api_key()`, which reads `cfg.get("ncbi", {}).get("api_key", "")` from `config.json` — exactly the fix this entry originally proposed, following the same pattern already established for the Galaxy key. `config_template.json` correctly shows the placeholder shape (`"ncbi": {"api_key": "PASTE_YOUR_NCBI_API_KEY_HERE"}`). Confirmed `config.json` itself is gitignored and has no commit history in this repo (`git log --all -- config.json` returns nothing) — the key was never actually committed.

**Not yet confirmed**: whether the specific key that was originally exposed (in this project's own conversation history, per this entry's original text) was ever rotated on the NCBI account side — moving it out of the file doesn't undo prior exposure. That's a human action on the NCBI account, not something verifiable by reading the code. See `docs/SECURITY.md`.

---

## K-003: Galaxy API key shared directly in conversation

**Status**: Confirmed, unresolved (rotation not yet confirmed performed).

**Description**: During development, a real Galaxy API key was provided directly as a chat message to enable testing.

**Impact**: Any key shared in a conversation should be treated as potentially exposed/compromised going forward, regardless of the platform's own data handling practices, simply as a matter of standard key-hygiene practice.

**Possible solution**: Rotate this key in the Galaxy account's API key management settings, and update the local `config.json` with the new value.

---

## K-004: Two coexisting Galaxy-integration modules with overlapping responsibility

**Status**: Resolved. Found already fixed during 2026-07-05 documentation review — confirmed `galaxy_connector.py` no longer exists anywhere in the project.

**Description (historical)**: The project folder used to contain both `galaxy_connector.py` (an earlier implementation) and `galaxy_bridge.py`. `submit_to_galaxy()` called into `galaxy_bridge.py`, but `galaxy_connector.py` still existed in the project folder.

**Resolution**: `galaxy_connector.py` has been deleted — `galaxy_bridge.py` is now the only Galaxy-integration module in the project. One small leftover noticed while confirming this: `ena_pipeline.py` still has a comment (`# OPTIONAL — Galaxy Submission (uses galaxy_connector.py)`) naming the deleted file, right above `submit_to_galaxy()`, which itself correctly imports from `galaxy_bridge` — a stale comment, not a functional issue. Not fixed as part of this documentation pass since it's a one-line code comment, not a doc file; flagging for whenever `ena_pipeline.py` is next touched.

---

## K-005: `bioblend` referenced in documentation but not consistently used in implementation

**Status**: Resolved — but via the opposite fix from what this entry originally proposed, worth reading carefully. Found already changed during 2026-07-05 documentation review.

**Description (historical)**: The main script's docstring and installation instructions listed `bioblend` as a dependency for Galaxy integration, while `galaxy_bridge.py`'s actual implementation (`GalaxyClient`, a custom class talking to the Galaxy REST API directly via `requests`) didn't use it.

**Resolution**: `galaxy_bridge.py` has since been rewritten — there is no `GalaxyClient` class anymore (confirmed: zero matches for `GalaxyClient` anywhere in the codebase). Every Galaxy call (`connect()`, `create_history()`, `resolve_reference_genome()`'s genome lookup, sample submission, workflow invocation) now goes through `bioblend.galaxy.GalaxyInstance` directly. So documentation and implementation now agree — bioblend is genuinely required, not optional — which is the opposite direction from this entry's original proposed fix (which assumed the custom client would remain primary).

**New gap this creates, not yet resolved**: `bioblend` is not listed in `requirements.txt` (repo root) — the code will hard-fail at runtime (`sys.exit(1)` with an explicit error message) for anyone who installs from `requirements.txt` alone and then tries to use Galaxy integration. Worth adding `bioblend` to `requirements.txt` next time this file is touched.

**Also now stale as a result, flagged but not changed here**: `CLAUDE.md`'s "Libraries to Use" table still describes bioblend as "optional" with the custom client as primary, and its "Preferred Coding Style" section still describes `GalaxyClient` as "the one place object-oriented design was intentionally used" — neither is true anymore. `DECISIONS.md` D-013 ("Custom lightweight Galaxy REST client (`GalaxyClient`) alongside continued references to `bioblend`") is built entirely around a class that no longer exists. These weren't updated as part of this pass since it's a substantive rewrite of both files' Galaxy-architecture description, not a mechanical fix — flagging for a decision on how to handle it, rather than silently rewriting `CLAUDE.md`'s standing instructions or a past `DECISIONS.md` entry.

---

## K-006: World 2 (NCBI Entrez) and World 3 (UniProt) live network behavior not yet verified

**Status**: Resolved 2026-07-04 (World 3 verified earlier in Phase 1; World 2 verified during Phase 0 Task 1 Stage 3).

**Description**: The classification logic routing accessions to World 2 and World 3 has been verified correct. During the Session 12 multi-file run, World 3 (UniProt) queries were successfully run against real, live API calls, fetching metadata and FASTA sequences. World 2 (NCBI Entrez) query functions (`query_entrez_nucleotide()`) had not yet been confirmed working against live network calls at that time.

**Resolution**: Confirmed during Task 1 Stage 3's manual live-server verification (see `CHANGELOG.md`, 2026-07-04). A job containing a genuine RefSeq accession (`NC_045512.2`, the SARS-CoV-2 reference genome) was submitted through the running web app, routed via `fetch_one_routed()` -> `fetch_one_world2()` -> `query_entrez_nucleotide()`, and correctly returned real metadata, sequence data, and — notably — correctly flagged a genuine species mismatch (the record's actual organism, *Severe acute respiratory syndrome coronavirus 2*, against the test file's declared "Homo sapiens"), confirming both the fetch path and the species-verification logic (D-002) work correctly against live NCBI Entrez data. A genuine UniProt accession (`P69905`) in the same test job also confirmed World 3 continues to work correctly through the new web app path, not just the original CLI.

**Impact**: Both World 2 and World 3 live fetch paths are now confirmed working end-to-end, through both the original CLI and the new Nucleva web app.

---

## K-007: PDF reading verified only via syntax/logic checks, not a real PDF file

**Status**: Partially verified.

**Description**: `read_pdf()` has been confirmed to lazily import its PDF library correctly (so non-PDF users aren't forced to install it) and is syntactically correct, but has not been run against an actual real-world PDF file to confirm extraction quality, unlike the Excel and Word readers which have both been run against real files successfully.

**Impact**: Unknown whether real-world PDF extraction (text layout quirks, multi-column layouts, embedded tables) works as well in practice as the Word-document reader does, since PDFs can have much more varied internal text layout than Word documents.

**Possible solution**: Test against at least one real, text-based PDF (e.g. a journal paper's supplementary materials section) containing known accession numbers, and verify extraction accuracy the same way the Word-document reader was verified (Experiment 3 in `prompts/experiments.md`).

---

## K-008: Scanned/image-based PDFs are explicitly unsupported

**Status**: Known limitation, by design — not a bug.

**Description**: `read_pdf()` only extracts text that is already present as selectable text inside the PDF. A scanned image of a page (a photograph or scan with no underlying text layer) contains no extractable text at all, and the function will report finding no accession numbers in that case.

**Impact**: Older scanned journal papers or image-only PDF exports will not work with this tool as-is.

**Possible solution (future)**: Add OCR (optical character recognition) support as a fallback when no text is found — explicitly noted as a "future idea," not currently planned work.

---

## K-009: No automated test suite

**Status**: Known limitation.

**Description**: All verification performed so far (see `prompts/experiments.md`) has been manual: running the pipeline against real files and a hand-built reference table of accession examples, then checking the output by hand. There is no automated, repeatable test script that can be re-run quickly after future changes.

**Impact**: Risk of silent regressions when making future changes, since there's no fast, repeatable way to re-verify previously-working behavior (e.g. the classification logic's correctness against the full reference table) without manually re-running and re-checking everything.

**Possible solution**: Formalize the existing manual test cases (the full accession-reference-table classification test, the disambiguation test, the real-file read tests) into an actual automated test script that can be re-run on demand.

---

## K-010: No `.gitignore` or formal secrets-management tooling

**Status**: Known limitation.

**Description**: The separation between `config.json` (secret) and `config_template.json` (shareable) currently relies entirely on the project owner's manual discipline — there is no version-control system in place yet, and therefore no `.gitignore` or equivalent enforcing this separation automatically.

**Impact**: If/when this project is placed under version control or shared in any form, there is real risk of `config.json` being accidentally included if no automated safeguard exists.

**Possible solution**: If/when version control is introduced, add a `.gitignore` entry for `config.json` (and any other future secret-bearing file) as one of the very first setup steps, not an afterthought.

---

## K-011: Galaxy built-in genome list (`GALAXY_BUILTIN`) built from general knowledge, not a live, verified enumeration

**Status**: Open question, not yet verified.

**Description**: The lookup table mapping common species to short Galaxy genome identifiers was constructed from general knowledge of widely-used short genome build identifiers, not from directly querying a real Galaxy server's actual genome-listing endpoint and confirming what that specific server instance has loaded.

**Impact**: Some entries in this table may not actually correspond to what a specific real Galaxy server (e.g. the public instance being used for testing) has available, which would cause Strategy 1 of the genome-resolution cascade to report a false negative (assuming it isn't built in when it actually is, or vice versa) for some species.

**Possible solution**: Once K-001 (the stage-ordering bug) is fixed and a live connection to Galaxy is actually available during genome resolution, validate this lookup table against the real server's own genome-listing endpoint and correct any mismatches found.

---

## K-012: No final product/project name chosen

**Status**: Open, not blocking technical work.

**Description**: Several naming directions were proposed during discussion, but no final name was ever settled on.

**Impact**: Purely a branding/communication gap, not a technical issue — does not block any further development work.

**Possible solution**: Revisit naming once the product direction is further validated with real users, since a good name often becomes clearer once the actual value proposition (and target audience) is better understood from real feedback.

---

## K-013: No real external user validation performed yet

**Status**: Open, strategically significant.

**Description**: Despite being explicitly identified at one point as the single most valuable next step, no real outside researcher has yet actually used the tool (in any of the three proposed forms: run-on-their-behalf, web-interface-only, or compiled executable) at the time of this documentation.

**Impact**: All product-direction decisions to date rest on the project owner's own experience and reasoning, not on direct feedback from other potential users. This is a real, acknowledged gap in the validation of the product's broader value proposition.

**Possible solution**: Carry out the originally-recommended validation step — identify a small number of real researchers, run the tool on their behalf (per D-014, without sharing source code), and gather direct feedback before investing further in new feature work.

## K-014: Three test-isolation bugs — background job tests were silently writing to the real database, uploads directory, and outputs directory

**Status**: Fixed — bugs 1-2 on 2026-07-04 (Phase 0, Task 1, Stage 3); bug 3 on 2026-07-04 (Task 1, Stage 4). All three in test setup only — no application code was affected in any case.

**Description**: Three separate instances of the same root cause, found on two different days as each new Stage introduced another module with the same structural gap: code that runs outside FastAPI's request/response cycle can't be redirected by `app.dependency_overrides`, which only intercepts `Depends()`-injected values during normal request handling.
1. `nucleva/app/pipeline/runner.py`'s `run_job()` — the function a `BackgroundTasks` job actually runs — opens its own database session directly via `SessionLocal()` (the correct, standard pattern for background work, since `Depends(get_db)` isn't available outside a request). The automated test suite overrides `get_db` to point at a fresh, isolated per-test SQLite database, but that override has no effect on `run_job()`'s direct `SessionLocal()` call. As a result, every test that submitted a job had its background task silently write job-status updates to the **real** `nucleva/nucleva.db` on disk, while the test's own follow-up `GET` request (correctly routed through the override) read from the isolated test database instead — making every job look permanently stuck on `"queued"` from the test's perspective.
2. The identical bug existed for uploaded files: `POST /jobs/submit` writes the uploaded file to `config.UPLOADS_DIR` directly, also not injected via `Depends()`. Every automated test run since Task 1 Stage 2 was introduced had therefore been silently writing real files into the real `nucleva/uploads/` directory on disk, with no cleanup between runs.
3. **Found again in Stage 4**, same shape: `nucleva/app/pipeline/outputs.py`'s `generate_outputs()` writes generated Excel/FASTA files via `config.OUTPUTS_DIR` directly, also not dependency-injected. The very first test run after this module was written (before its corresponding `conftest.py` override existed yet) hit an unrelated bug in a test fake-fetch function (missing a `species_match` field `save_results()` requires), which crashed mid-write — but not before `generate_outputs()` had already run `job_dir.mkdir(parents=True, exist_ok=True)` against the real `nucleva/outputs/`, leaving two empty leftover directories (`outputs/1/1/`, `outputs/2/2/`) as debris. This was **not a fresh, undetected instance of the bug persisting** — the isolation fix (see below) was added in the very next edit, immediately after diagnosing the fake-fetch bug, before any further test runs. The two leftover directories were simply never cleaned up until a subsequent manual pollution check found them and traced their timestamps back to that one specific pre-fix run.

**Impact**: Investigated directly each time — no real data was ever corrupted or leaked. Bug #1: `run_job()`'s query for the job ID (which only ever existed in the isolated test database) against the real database simply found no matching row and no-opped, writing nothing — confirmed by directly querying `nucleva/nucleva.db` and finding all three tables empty. Bug #2 did have a real, if low-stakes, effect: ~29 stray uploaded files had accumulated in the real `nucleva/uploads/` directory before being noticed and deleted. Bug #3 left two empty directories (no actual output files were ever written to the real location) — deleted once found; a fresh full-suite re-run afterward confirmed `nucleva/outputs/` stayed completely empty.

**Fix**: In `nucleva/tests/conftest.py`'s shared `client` fixture, added `monkeypatch.setattr("nucleva.app.pipeline.runner.SessionLocal", TestingSessionLocal)`, `monkeypatch.setattr("nucleva.app.routers.jobs.UPLOADS_DIR", <a per-test temp directory>)`, and `monkeypatch.setattr("nucleva.app.pipeline.outputs.OUTPUTS_DIR", <a per-test temp directory>)` — all three now correctly resolve to the same isolated per-test state as everything else. Verified each time by re-running the full suite and confirming the real `nucleva/nucleva.db`, `nucleva/uploads/`, and `nucleva/outputs/` all remained untouched afterward. Given this pattern has now recurred three times across three stages, it's worth treating as a standing checklist item for any *future* new module that writes to disk or opens its own DB session outside request handling: it needs a matching `conftest.py` override the moment it's introduced, not after the fact.

---

## K-015: Global Entrez rate limiter is only global within a single running process

**Status**: Open, by design — documented constraint, not yet enforced by any deployment configuration.

**Description**: Task 1 Stage 3 added `entrez_rate_limiter` (a `SlidingWindowRateLimiter`, see `rate_limiter.py` and `DECISIONS.md` D-018) as a single shared object inside `ena_pipeline.py`, imported once by the Nucleva web app's `fetchers.py` bridge module. This correctly throttles every accession, every job, and every user's NCBI Entrez calls together, as long as the FastAPI app runs as exactly one OS process — but it is a plain in-memory Python object, so it provides **no coordination whatsoever across separate processes**. Two concrete cases where this matters:
1. `ena_pipeline.py`'s own `run_many_files()` (CLI multi-file mode) uses `ProcessPoolExecutor` to run up to 10 files concurrently — each spawned process gets its own independent copy of `entrez_rate_limiter`, so the CLI's own multi-file mode can still collectively exceed NCBI's real rate limit today. This is a pre-existing gap (predates Stage 3), not introduced or fixed by this change.
2. If the Nucleva web app is ever deployed with more than one worker process (e.g. `uvicorn --workers 2`, or multiple Gunicorn workers), each worker process would get its own independent rate limiter, silently reintroducing the exact cross-job over-limit risk Stage 3 was built to prevent.

**Impact**: No impact today — no deployment configuration exists yet (Task 3 hasn't started), and the current dev/beta plan assumes a single process. But this is a real, hard constraint on how Task 3's deployment step must be configured, not an incidental detail.

**Possible solution**: When Task 3's deployment work begins, the start command for the hosted app **must** run exactly one worker process (e.g. plain `uvicorn ... ` with no `--workers` flag, or `--workers 1` if using Gunicorn). If horizontal scaling beyond one process is ever needed, `entrez_rate_limiter` would need to move to shared external state (e.g. Redis-backed counters) instead of an in-memory object — not needed at current beta scale. Case 1 above (the CLI's own multi-process gap) is tracked separately and is not blocking for Task 1/Task 3.

---

## K-016: Multi-file submission (mirroring the CLI's up-to-10-files-at-once capability) is not implemented — explicitly deferred, not forgotten

**Status**: Confirmed deferred 2026-07-04, by explicit product decision — not a bug, not an oversight.

**Description**: `ena_pipeline.py`'s CLI supports submitting up to 10 files at once (`--input file1.xlsx file2.docx ...`, via `run_many_files()`/`ProcessPoolExecutor`). The Nucleva web app's `POST /jobs/submit` (Stage 2 onward) only ever accepted a single `UploadFile`. This gap was noticed and explicitly discussed during Task 1 Stage 4 planning; nothing in `PHASE0_BRIEF.md`'s Task 1 requirements or acceptance criteria ever called for multi-file submission (all of them refer to "a file," singular, including the 50+ accession concurrency test — that's 50+ accessions *in one file*, not 50 files) — so building it now would have been a scope addition, not something already asked for.

**Decision**: Leave it out of Task 1 entirely (including Stage 4) and log it here as a deliberate deferral for a future task/stage, so it isn't silently forgotten or silently bundled in without being asked for.

**Design notes for whenever it is built** (confirmed with the project owner, not yet implemented):
- Each uploaded file becomes its own `Job` row, independently classified — exactly like today's single-file path, just N times.
- Trial-limit counting must be **per file, not per submission request** — uploading 10 files in one request should consume 10 trial runs, not 1, since each file gets its own real fetch cost against NCBI/ENA/UniProt. This falls out of Stage 4's design for free: trial consumption is already reserved per-`Job` (see `DECISIONS.md` D-019), and one file -> one `Job` means "per file" and "per job" are the same thing. No new trial-limit logic would be needed.
- The user should see a clear warning before submitting a multi-file batch (e.g. "this will use 10 of your remaining trial runs"). This is a frontend concern — explicitly out of scope for Task 1 regardless — but the API side is already covered: `/auth/me` exposes `trial_runs_used`/`trial_run_limit`, which any future frontend can check before letting a user confirm a multi-file upload.

**Impact**: None today — no user-facing capability is missing relative to what Task 1 promised. Purely a scope-tracking note so this doesn't get silently reintroduced or silently forgotten.

**Possible solution**: Build as a new task/stage when there's an actual need for it (e.g. beta tester feedback specifically asks for it) — change `POST /jobs/submit`'s `file: UploadFile` parameter to `files: list[UploadFile]`, loop the existing single-file logic once per file.

---

## K-017: Four accession formats were invisible to `ACCESSION_PATTERN`/`classify_accession()` entirely — silently dropped, not even classified "unknown"

**Status**: Fixed 2026-07-05 (Phase 1, Task 2, coverage testing — "Fix 1").

**Description**: A 27-accession coverage-test file (`coverage_test_accessions.xlsx`, one example per documented category) submitted through the real running web app came back with only 26 accessions in the job — `SRP000032` (an SRA Study accession) had vanished before `classify_accession()` ever ran, because `ACCESSION_PATTERN` (the regex used to detect the accession column and extract values during file reading) had no alternative for `SRP`/`ERP`/`DRP`, only `PRJ[NED][AB]?\d+` for BioProject. A systematic pass testing every category `classify_accession()`'s own regex branches claim to support, plus documented sibling formats from the same database families, against the real `ACCESSION_PATTERN` object found one more gap of the identical shape: `AC_` (RefSeq genomic, alternate/haplotype assembly — e.g. `AC_000001`, confirmed live to resolve via NCBI Entrez right now) was missing from the RefSeq prefix list in both `ACCESSION_PATTERN` and `classify_accession()`.

**Impact**: A file containing any of these 4 real, valid accession types would have those rows silently disappear from the job with zero warning to the user — the most dangerous class of bug per `PHASE1_BRIEF.md` Task 2's own stated triage order (silent failures first). Confirmed this wasn't just a classification quirk: `SRP000032`, once recognized, was verified live to expand into 3,273 real run rows via ENA's portal API — the exact same "one accession, many runs" mechanism already used by BioProject accessions, so no fetch-side changes were needed once classification recognized it.

**Fix**: Added `SRP`/`ERP`/`DRP` (new `'sra_study'` type, added to `WORLD_1_TYPES`) and `AC_` (folded into the existing `'refseq'` type) to both `ACCESSION_PATTERN` and `classify_accession()`. `'sra_study'` was given its own type rather than reusing `'bioproject'`, since downstream output reports on the exact `record_type` string and the two are genuinely different accession families.

**Verified**: A 42-case reference table (reconstructed from `classify_accession()`'s own regex branches, since the project's original reference table was pasted into a chat during early development and never saved verbatim in the repo — see `PROJECT_HISTORY.md:526`) now passes 42/42, with zero regressions on the other 38 previously-working categories. Locked in as `tests/test_accession_classification.py`. Live-verified end-to-end: `SRP000032` expanded to 3,273 real ENA run rows through `fetch_one_routed()`; `AC_000001` correctly resolved real data (`Ovine mastadenovirus A`) through the existing nucleotide fetch path.

---

## K-018: RefSeq PROTEIN accessions misrouted to the nucleotide database; genome Assembly accessions never had a working fetch path at all

**Status**: Fixed 2026-07-05 (Phase 1, Task 2, coverage testing — "Fix 2").

**Description**: The same coverage-test file surfaced two distinct routing bugs, both producing silent `NOT_FOUND` results for genuinely valid, resolvable accessions:

1. **RefSeq protein (`NP_`/`XP_`/`YP_`/`WP_`/`AP_`)**: `classify_accession()` lumped these into the same `'refseq'` type as RefSeq *nucleotide* prefixes (`NC_`/`NG_`/`NM_`/etc.), and `'refseq'` was routed exclusively to `fetch_one_world2()`, which always queries NCBI Entrez `db=nuccore`. Protein accessions don't exist in `db=nuccore`. Confirmed live for all 5 prefixes: each resolves correctly and with the expected organism in `db=protein` (e.g. `NP_000537.3` = human p53, `WP_000000001.1` = a real *E. coli* protein) but returns nothing from `db=nuccore`. `AP_` was found to be affected by the same bug during Fix 2 design — it was already in the code's `'refseq'` list and had passed Fix 1's pattern-match test (it matched the pattern fine), but nobody had checked *which* database it actually lives in until this fix.
2. **Genome assembly (`GCA_`/`GCF_`)**: also routed to `fetch_one_world2()` (`db=nuccore`), which cannot resolve an assembly accession at all — confirmed live that `esummary`/`esearch` against `db=assembly` correctly finds these accessions (e.g. `GCF_000001405.40` = GRCh38.p14, a real, real record), but `efetch` explicitly rejects `rettype=fasta` for `db=assembly` ("Database: assembly - is not supported for rettype=fasta"). An assembly accession has no single fetchable sequence — it's a whole genome package (multi-hundred-MB to multi-GB) — so this was never fixable by pointing at a different database the same way the protein bug was.

**Impact**: Every valid RefSeq protein accession and every valid genome assembly accession a user submitted came back `NOT_FOUND`, indistinguishable from a genuinely nonexistent accession.

**Fix**:
1. **RefSeq protein** — new World 4 (`record_type = 'refseq_protein'`, new `WORLD_4_TYPES` set), following the project's own pre-documented extensibility convention (`CLAUDE.md`: "If a World 4 is ever added, continue this naming pattern — `fetch_one_world4`"). `query_entrez_protein()`/`fetch_one_refseq_protein()` mirror the existing nucleotide functions exactly, just against `db=protein`. Wired into `fetch_one_routed()` and into `save_results()`'s `record_world_mask` so these rows land in the "Sequence Records" sheet and FASTA output.
2. **Assembly** — deliberately metadata-only, per this project's own established rule (`CLAUDE.md` Performance Expectations: never bulk-download full genomes to the user's machine). `query_entrez_assembly()`/`fetch_one_assembly()` return organism, species-match, assembly status, and the official FTP path — no sequence content, so it's naturally excluded from FASTA output. Added a new `ftp_path` column to the "Sequence Records" sheet (the only actionable thing to give a user for an assembly row).
3. **Bug found and fixed while building the assembly fix**: `format_fasta_record()` crashed (`AttributeError: 'float' object has no attribute 'splitlines'`) on a real, reproduced scenario — an assembly row (no `_fasta_full` key) merged into the same DataFrame as a World 2/3/4 row that does have one becomes `NaN` in pandas once the column exists, not an absent key. Fixed by making `format_fasta_record()` reject non-string input the same way it already rejects `"N/A"`. Also fixed a related pre-existing inaccuracy this exposed: the "N sequences written" terminal message was silently reading `len(ok_world2)` (row count) instead of `write_fasta_file()`'s actual return value — harmless before this fix, since every "OK"-status World 2/3 row always had real FASTA content, but wrong now that an assembly row can be "OK" with zero sequence content.

**Verified**: Regression test file updated (5 rows' expected type corrected from `'refseq'` to `'refseq_protein'`); full reference-table + CLI + web-app suites re-run with zero regressions (97 CLI + 35 web app tests passing). The `format_fasta_record()` crash was reproduced with a real mixed DataFrame before being fixed, then re-run to confirm the fix. Live end-to-end through the actual running web app: a real mixed file (`NP_000537.3` + `GCF_000001405.40`) came back `completed`; the real downloaded Excel file's "Sequence Records" sheet showed the correct `ftp_path` for the assembly row and blank for the protein row; the real downloaded FASTA file contained only the protein sequence, with zero attempt to fetch the genome.

---

## K-019: Open question — how should Study/BioProject accessions that expand to very large row counts be handled?

**Status**: Open, unresolved — not a bug, a design question surfaced by K-017's fix.

**Description**: Fixing `SRP`/`ERP`/`DRP` (SRA Study) accessions to classify correctly (K-017) means they now route through the same multi-row-expansion mechanism BioProject accessions already use. Live-verified during that fix: one real Study accession (`SRP000032`) expanded to **3,273 real run rows** from a single row in the input file. BioProject accessions can be larger still — the README's own example cites a real BioProject with 39,394 runs. Neither the per-job trial-run accounting (`DECISIONS.md` D-019, one reservation per `Job` regardless of rows produced) nor the Excel output design (a single "All Results" sheet) has ever been evaluated against one accession producing thousands of rows.

**Impact**: None today — no real user has submitted a Study/BioProject accession through the web app yet; the 3,273-row case above was a one-off live verification, cleaned up immediately afterward. But it's a real, live-confirmed possibility waiting for the first real user who submits one.

**Possible solution**: Not yet decided between several directions (cap/paginate large single-accession expansions in the output, a pre-submission warning, per-row rather than per-job trial cost, or deciding current behavior is fine as-is). See `DECISIONS.md`'s open entry ("OPEN — not yet decided") for full framing — deliberately not resolved here or there yet.

**Update 2026-07-07 — a specific direction was designed, but NOT built**: while scoping K-024 (below), a concrete approach for this exact question was worked out and agreed, but deliberately deferred to a future pass rather than rushed in: a lightweight count-only pre-check against ENA's `/api/count` endpoint (confirmed live and working — `query=secondary_study_accession="SRP000032"` returns `3273`, matching the real row count exactly, for a fraction of the cost of the full `/filereport` fetch; BioProject-style `PRJ*` accessions use `query=study_accession="..."` instead — verified against a real public BioProject), then branch per accession: ≤5,000 rows → fetch fully and write that one accession's own dedicated output file; >5,000 rows → write a small file containing just the accession, the estimated count, and a "contact us for larger batches" message, with no partial data. This still needs: a new `JobAccession.output_path` column, branching in `runner.py`'s fetch dispatch, exclusion of these accessions from the main output file so they aren't double-counted, a new per-accession download endpoint, and test coverage including a live-verified case. **None of this is implemented yet** — do not treat K-019 as resolved. See K-024 for what actually shipped in the same pass (a flat cap unrelated to this question).

---

## K-020: Galaxy submission leaked World 2/3/4 placeholder "run accessions" past the exact-string filter

**Status**: Fixed 2026-07-06 (found via independent repo audit — see `Fable Suggested.md`, finding P9).

**Description**: `get_run_accessions()` in `galaxy_bridge.py` filtered out only the exact strings `"NOT_FOUND"`, `"N/A"`, and `""`. World 2/3/4 rows carry a placeholder `run_accession` value instead — e.g. `"N/A (sequence record, not a run)"` (`fetch_one_world2`/`fetch_one_refseq_protein`) or `"N/A (genome assembly, not a run)"` (`fetch_one_assembly`) — none of which equal the exact strings being filtered. On the integrated path (`ena_pipeline.py --input file --galaxy` → `process_one_file` → `submit_to_galaxy` → `run_galaxy_bridge` → `get_run_accessions`), these placeholders survived the filter and would have been submitted to Galaxy's `fasterq-dump` tool as if they were real run accessions. This directly contradicted this README's claim that "a two-layer filter ensures nothing invalid ever reaches Galaxy." The standalone `python3 galaxy_bridge.py --results file.xlsx` path was unaffected, since it reads the "All Results" sheet, which `save_results()` only ever populates with World 1 rows.

**Impact**: a mixed-world file submitted via `--galaxy` would have attempted to fetch nonsense "accessions" through `fasterq-dump` for every World 2/3/4 row, alongside genuine World 1 runs. Never observed in a live incident — found by code audit, not by a real submission (Galaxy integration is explicitly excluded from beta and not fully verified end-to-end, see `CLAUDE.md`).

**Fix**: Replaced the exact-string filter with a pattern-based one — excludes any value starting with `"N/A"`, equal to `"NOT_FOUND"`, or empty.

**Verified**: New regression test `tests/test_galaxy_bridge.py` — a DataFrame with `["SRR123", "N/A (sequence record, not a run)", "NOT_FOUND"]` returns exactly `["SRR123"]`.

---

## K-021: Root `requirements.txt` was missing `requests` and `openpyxl` — a fresh CLI install failed immediately

**Status**: Fixed 2026-07-06 (found via independent repo audit — see `Fable Suggested.md`, finding P4).

**Description**: Root `requirements.txt` listed only `pandas` and `bioblend`. `ena_pipeline.py` imports `requests` at module top level and writes Excel via the `openpyxl` engine (`save_results()`) — neither dependency was declared. A clean `pip install -r requirements.txt` followed by running the CLI raised `ModuleNotFoundError: requests` immediately, even though the README's separate manual install line (`pip install requests pandas openpyxl pymupdf`) masked this if followed instead. `nucleva/requirements.txt` was already complete and unaffected.

**Impact**: anyone installing strictly from the manifest could not run the CLI at all.

**Fix**: Added `requests>=2.31` and `openpyxl>=3.1` to root `requirements.txt`.

**Verified**: In a fresh venv, `pip install -r requirements.txt` succeeds, then `import requests, openpyxl, pandas, bioblend` and `import ena_pipeline` all succeed (previously the last two failed).

---

## K-022: Trial limit was bypassable via unlimited self-serve account creation

**Status**: Fixed 2026-07-08 — both compounding issues are now closed (found via independent repo audit — see `Fable Suggested.md`, finding P1).

**Description**: Two compounding issues. (1) `POST /auth/signup` returned the real email-verification token directly in the JSON response body (`verification_link`), not just printed server-side — any client could self-verify immediately with no access to an inbox at all. (2) `SignupRequest.email` (pydantic `EmailStr`) validates only *format*, not deliverability or uniqueness of a real inbox — so `x+1@…`, `x+2@…`, etc. are each a distinct `User` row, each seeded with its own 5-run `trial_run_limit`. Combined, the "5 free trial runs" limit (see D-007, D-019) was actually unlimited: sign up, self-verify using the token returned in the same response, use 5 runs, repeat with a new address.

**Impact**: unbounded free usage of external API calls (ENA/NCBI/DDBJ/UniProt) per unique visitor, undermining the entire purpose of the trial limit.

**Fix (2026-07-06 pass)**: Added a config-driven invite-code gate to signup — see `DECISIONS.md` D-023 for full reasoning. Bounds account creation to people holding a valid, single-use invite code, which is the right shape for a beta where testers are hand-invited (`PHASE1_BRIEF.md`, "Launching to real testers").

**Fix (2026-07-08 pass — closes the remaining half)**: Added `config.DEV_MODE` (`bool`, default `False` — secure by default), read live in `signup()`, not imported as a bound constant, so it stays overridable in tests. `SignupResponse.verification_link` is now `str | None`, populated only when `DEV_MODE` is true. The token is still printed server-side **unconditionally**, regardless of `DEV_MODE` — server console/log access is operator-only, not a remote attack surface, and this is what actually lets a beta operator manually relay the link to a hand-invited tester in the absence of a real email service (a deliberate design choice: gating the print too, as the original audit's step-by-step suggested, would leave real beta testers with no way to verify at all until real SMTP is built — see F4). Only the HTTP-response inclusion — the actual vulnerability — is gated. `nucleva/config_template.json` documents `"dev_mode": false`; local dev/tests set it `true` explicitly (`nucleva/tests/conftest.py`'s `client` fixture), mirroring how a real local `config.json` would.

**Verified**: `nucleva/tests/test_invite_gate.py` (5 tests, unchanged) plus two new `test_auth.py` cases — `test_signup_does_not_leak_token_when_dev_mode_off` (with `DEV_MODE` forced off, the response contains no token/link anywhere in its body) and `test_signup_with_dev_mode_off_can_still_be_verified_via_server_log` (confirms the token is still printed to server output and a real `/auth/verify` call using that printed token still succeeds — proving the account isn't orphaned by the fix). Full suite (174 tests: 129 root + 45 nucleva) passes.

---

## K-023: Upload filename path traversal — an authenticated user could write a file outside `uploads/`

**Status**: Fixed 2026-07-06 (found via independent repo audit — see `Fable Suggested.md`, finding P2).

**Description**: `POST /jobs/submit` built the stored file path directly from the client-supplied `file.filename` (`UPLOADS_DIR / f"{token}_{file.filename}"`). Starlette does not strip path components from the multipart filename, so a name like `../../../../tmp/evil.txt` traversed out of `uploads/` — the random hex-token prefix only lands on the first path segment; later `..` segments still walk up from there. The extension whitelist didn't help, since it only checks the string's suffix, which a traversal payload can still end in a whitelisted extension. Reproduced directly: this exact path join resolved to a location outside `nucleva/uploads/`. This directly contradicted this README's "File uploads: extension whitelist + filename sanitization" claim — no sanitization existed.

**Impact**: an authenticated user (trivial to become one before K-022's partial fix, and still possible if the invite gate is left unconfigured) could write an arbitrary file with a whitelisted extension to any directory the server process can write to.

**Fix**: The filename is now reduced to a bare basename (`Path(...).name`, which drops directory components) with leading dots stripped, before it is used to build the stored path; the extension whitelist checks this sanitized name. Added a defense-in-depth check that rejects the write if the resolved path doesn't land directly under `UPLOADS_DIR`.

**Verified**: `nucleva/tests/test_jobs.py::test_submit_filename_path_traversal_blocked` — uploads with filename `../../../../tmp/evil.txt`, asserts the stored file lands inside `uploads/` (basenamed to `*_evil.txt`) and that no `evil.txt` exists anywhere outside `uploads/`.

---

## K-024: No upload size cap or accession-count cap — one request could trigger unbounded work

**Status**: Fixed 2026-07-07 (found via independent repo audit — see `Fable Suggested.md`, finding P3).

**Description**: `POST /jobs/submit` read the entire uploaded file into memory with a plain `file.file.read()` — no size ceiling, so a multi-GB upload would be read fully into memory before anything rejected it. Separately, there was no cap on the number of accessions a single file could contain, and a single Study/BioProject accession can expand to thousands of fetched runs (see K-019 — `SRP000032` alone expanded to 3,273 rows live). Trial accounting is per-`Job`, not per-row (D-019), so one trial run could trigger tens of thousands of outbound ENA/NCBI/DDBJ calls and monopolize the shared Entrez rate limiter, starving every other user's fetches.

**Impact**: an authenticated user (trivial to become one before K-022's partial fix, and still possible if the invite gate is left unconfigured) could submit one request that reads an arbitrarily large file into memory and/or drives an effectively unbounded number of outbound API calls under a single trial reservation.

**Fix**: `submit_job` now reads the upload with a ceiling (`MAX_UPLOAD_BYTES = 5 MB`) and returns 413 if exceeded, and rejects (400) any file whose classification produces more than `MAX_ACCESSIONS_PER_JOB = 2000` accessions, asking the user to split the file. (First drafted at 500, matching `CLAUDE.md`'s "~500 samples" performance claim — but that number was never derived from real timing/rate-limiter math, just borrowed from an existing doc claim. Raised to 2000 on review, comfortably above 1,000 listed accessions already verified working live, since 500 was more conservative than proven reality.) This caps how many *distinct listed accessions* one file can contain — it is a completely different axis from K-019's concern and does **not** address it: a single Study/BioProject accession is one row against this cap and can still expand to tens of thousands of fetched rows once it's actually queried. See the K-019 update above for the (designed-but-not-yet-built) direction for that separate problem.

**Verified**: `nucleva/tests/test_jobs.py::test_submit_rejects_oversized_upload` and `::test_submit_rejects_too_many_accessions` — an upload over the byte ceiling returns 413, and a file with `MAX_ACCESSIONS_PER_JOB + 1` valid `SRR` accessions returns 400 with the split-the-file message and does not leave the uploaded file behind on disk. Full existing suite (43 tests) still passes.

---

## K-025: Web-app NCBI API key load is CWD-relative, not deploy-safe

**Status**: Fixed 2026-07-07 (found via independent repo audit — see `Fable Suggested.md`, finding P5).

**Description**: `ena_pipeline.py::_load_ncbi_api_key()` read `Path("config.json")` — a path resolved against the process's current working directory, not an absolute path next to the script. The documented launch command (`uvicorn nucleva.app.main:app`, run from the repo root) happened to make this resolve to the *root* `config.json` (the Galaxy/NCBI one), not `nucleva/config.json` (the JWT-secret one) — but this only worked by accident of where the process happened to be started from. There was also no environment-variable override, even though Task 3's own stated goal is "environment-variable-based secrets."

**Impact**: on a hosting platform where the working directory differs from what's assumed here, or where only `nucleva/config.json` is provisioned (as Task 3 step 3 implies), the NCBI key would silently fail to load — the Entrez rate limiter would silently fall back to the unauthenticated 3/sec ceiling instead of the keyed 10/sec ceiling, with nothing surfacing the misconfiguration. Never observed in a live incident (no deploy had happened yet); this was a pre-deploy correction to Task 3's scope, not a currently-active bug.

**Fix**: `_load_ncbi_api_key()` now checks the `NCBI_API_KEY` environment variable first (the deploy-time path — env vars are process-wide, immune to CWD entirely). Only if that's unset does it fall back to `config.json`, and now via an absolute path (`Path(__file__).resolve().parent / "config.json"`, i.e. always next to `ena_pipeline.py` itself) rather than the CWD-relative `Path("config.json")`. `nucleva/app/main.py` now prints a one-line startup warning if the resolved key is empty, so a misconfigured deploy is visible immediately instead of only showing up later as unexplained Entrez slowness.

**Verified**: `tests/test_ncbi_api_key.py` — an `NCBI_API_KEY` env var is confirmed to take priority over `config.json`; a `config.json` planted in an unrelated current working directory is confirmed **not** to be picked up (proving the CWD-independence, the core of the bug); no env var and no reachable file resolves to `""`, not a crash. Also manually confirmed against the real repo: with `NCBI_API_KEY` unset, `ena_pipeline.entrez_rate_limiter._max == 10` (the real root `config.json`'s key is found via the new absolute path), and setting `NCBI_API_KEY` in the environment is confirmed to override it. Full suite (129 root + 43 nucleva tests) still passes.

---

## K-026: SQLite is still in place; Postgres migration (Task 3) not yet started

**Status**: Open — this is Task 3's own scope (`PHASE1_BRIEF.md`), tracked here only so this document doesn't imply it's done.

**Description**: `nucleva/app/config.py::DATABASE_URL` is still hardcoded to `sqlite:///{DB_PATH}`. SQLite does not handle concurrent writers well — each background job opens its own session and commits after every accession (`runner.py`), so concurrent submissions from multiple testers will raise `OperationalError: database is locked` once real multi-user traffic arrives. `database.py` is already written so only `DATABASE_URL` needs to change (the `check_same_thread`/`sqlite` guard is conditional), so the migration itself is mechanical — it just hasn't been done, because no hosting platform has been chosen yet.

**Impact**: none today (single local user, single process). Becomes a real failure mode the moment 2+ testers submit jobs at the same time against a deployed instance still on SQLite.

**Note**: the audit that surfaced this (`Fable Suggested.md` P6) also traced the trial reserve/refund logic specifically and confirmed it is race-safe as designed (a single conditional `UPDATE ... WHERE trial_runs_used < trial_run_limit`) — that part is not a bug, only the SQLite write-contention risk is open here.

**Fix (not yet applied)**: complete Task 3's Postgres migration (set `DATABASE_URL` from an env var), pin the deploy to a single worker process (`--workers 1`, no default multi-worker), per K-015.

---

## K-027: The "large batch stays non-blocking" claim has never been checked against real fetch latency

**Status**: Open (found via independent repo audit — see `Fable Suggested.md`, finding P7).

**Description**: PHASE0 Task 1's acceptance criterion — "a 50+ accession batch completes without blocking other API requests" — is asserted done in the docs, but every test in `nucleva/tests/` stubs the real fetch (`conftest.py` monkeypatches `runner.fetch_one_routed` to an instant fake). The `BackgroundTasks`-based design (sync fetch handed to Starlette's threadpool) is correct in principle, but this specific claim has only ever been exercised against an instant fake, never against real network latency.

**Impact**: none known — the design is sound and the failure mode (if any) would show up as slow-but-not-broken responses, not silent corruption. This is a verification gap, not a confirmed defect.

**Possible fix (not yet applied)**: one live check — start a small job (~5 accessions, respecting the beta trial cap) and, while it runs, confirm `GET /health` and `GET /jobs/` from a second client both respond within about a second. No code change expected unless the check actually fails.

---

## K-028: Documentation ↔ code discrepancies (README.md, CLAUDE.md, DECISIONS.md)

**Status**: Fixed 2026-07-07 (found via independent repo audit — see `Fable Suggested.md`, finding P8).

**Description**: Several doc claims no longer matched the actual code:
- `README.md` described `pipeline_export.py` as an existing "universal reader" for Phase 2 exports — this file does not exist anywhere in the repo.
- `README.md`'s file-structure listing named `classifier.py` and `file_reader.py` — the actual files are `classify.py` and `fetchers.py`.
- `README.md`'s API endpoints table omitted `GET /jobs/{job_id}/download/{filetype}`, despite it being a core, already-implemented endpoint.
- `CLAUDE.md` described `GalaxyClient` as "the one place object-oriented design was intentionally used" — that class no longer exists (see K-005); `galaxy_bridge.py` now uses `bioblend.galaxy.GalaxyInstance` throughout.
- `DECISIONS.md` D-013 was written entirely around the now-removed `GalaxyClient` design, with no note that it had been superseded.

**Impact**: none to running code — these are all doc-only claims — but a real risk to anyone (including a future AI assistant) trusting the docs' description of the codebase's actual structure over the code itself.

**Fix**: `README.md`'s Phase 2 architecture section now marks the universal-reader/export design as not-yet-built rather than describing `pipeline_export.py` as if it exists; the file-structure listing now shows `classify.py`/`fetchers.py`; the endpoints table now includes the download route. `CLAUDE.md`'s Galaxy-architecture note now describes `bioblend.galaxy.GalaxyInstance` as the actual client in use. `DECISIONS.md` D-013 is now marked superseded (not deleted) with a pointer to the bioblend rewrite.

**Verified**: doc text cross-checked directly against `find nucleva/app/pipeline`, `grep -n "class GalaxyClient" galaxy_bridge.py` (no match), and `jobs.py`'s route list.

---

## K-029: Excel reader silently dropped multi-accession cells and prose-embedded accessions

**Status**: Fixed 2026-07-14 (Phase 1, Task 2 — real messy-file stress test; see `../TASK2_STRESS_TEST_REPORT.md`).

**Description**: `ena_pipeline.py::read_excel()` extracted accessions with `accessions = [a for a in all_vals if ACCESSION_PATTERN.match(a)]` (line 378). `ACCESSION_PATTERN.match(a)` is anchored at the **start** of the cell and kept the **entire cell string** — it never called `.findall()` and never split on delimiters. Two distinct silent failures resulted, both found by running real messy supplementary-style files through the actual running web app:
1. **Multi-accession cells** (`messy1_common_names_multi_accession.xlsx`): a cell holding several accessions under any delimiter (`"A, B"` / `"A; B"` / `"A / B"` / `"A B"`) *starts* with a valid accession, so `.match()` passed and the whole string was stored as one "accession." Every accession after the first was silently discarded — 21 real accessions collapsed to 10 mangled strings.
2. **Prose-embedded accessions** (`messy3_mixed_worlds_prose_embedded.xlsx`): a cell like `"Raw reads deposited as SRR12496221; reference genome NC_045512.2"` does **not** start with an accession, so `.match()` failed and the whole row was dropped. `read_excel()` had no free-text/`findall` path (that exists only in `read_docx()`/`read_pdf()`/`read_txt()`). 8 real accessions across 4 worlds collapsed to 1 mangled string, and the job then silently ended `failed` (see K-030).

**Impact**: the most dangerous class per `PHASE1_BRIEF.md` Task 2's triage order — wrong/lost data with no warning. A researcher uploading either file shape would get results silently missing most of their accessions (and, on the multi-accession path, `found` rows that silently represented only the first accession in the cell) with nothing surfaced to indicate it.

**Fix**: two surgical edits in `read_excel()` only — `ACCESSION_PATTERN` and `classify_accession()` were **not** touched (per `CLAUDE.md`'s "never change without asking" on the classification regex). (1) Extraction now iterates `ACCESSION_PATTERN.findall(cell)` over every cell in the detected accession column, order-preserving with duplicates collapsed, so multi-accession and prose cells both yield every accession. (2) The species loop now `findall`s each accession in a row's cell and maps each one to that row's species value, so `expected_species` is keyed per accession rather than per whole-cell string.

**Verified**: `tests/test_messy_file_extraction.py` (6 tests) written **first** and shown failing against the unfixed code for the two silent cases, then passing after the fix; the 42-case reference table (`tests/test_accession_classification.py`) and the full root (135) + nucleva (45) suites stay green (**180 total**). Live end-to-end through the running web app: `messy1` extraction went 10 → **21** (job `completed`, all 21 found) and `messy3` went 1 → **8** across all four worlds (job `completed`, previously silent `failed`); the two clean guards (`messy2`=6, `messy4`=5) were unchanged.

---

## K-030: Terminal job status carried no surfaced detail — a failed job told the API user nothing

**Status**: Fixed 2026-07-14 (Phase 1, Task 2).

**Description**: `nucleva/app/pipeline/runner.py::_fetch_all_accessions()` set `job.status` to `completed`/`partial`/`failed` but left `job.status_detail` as `None` for those fetch-outcome terminal states (it was only ever set on the trial-limit-rejected and internal-error paths). So a job that ended `failed` — e.g. `messy3` before the K-029 fix, where the single mangled accession was `NOT_FOUND` — surfaced a bare `failed` with `status_detail: null`, giving the user no indication of *why* it failed or that accessions had been lost. This is the API-layer half of the same silent-failure problem as K-029.

**Impact**: silent — the user could not distinguish "the file's accessions genuinely don't resolve" from "the parser dropped everything," since neither the reason nor the extraction count was surfaced in the failure.

**Fix**: `_fetch_all_accessions()` now always populates `status_detail` with the fetch breakdown for every terminal state: `completed` → "All N accession(s) returned data.", `partial` → "X of N … returned data; Y not found[, Z errored].", `failed` → "None of the N accession(s) extracted from this file returned data …". `Job.total_accessions` already surfaces the extraction count in the submit/GET responses, so together the API user now sees both how many accessions were extracted and what happened to them.

**Verified**: live jobs re-run through the web app after the fix each show a populated `status_detail` (e.g. `messy1` → "All 21 accession(s) returned data.", `messy3` → "All 8 accession(s) returned data."). No schema change was needed — `status_detail` already exists on `JobOut`.

---

## K-031: Species-column detection is English-header / Latin-binomial only — non-English headers and common names are silently not verified

**Status**: Open — acceptable v1 limitation (found during Task 2; deliberately deferred).

**Description**: `read_excel()` detects the species column two ways: an exact match of the column header against `SPECIES_COL_NAMES` (English keywords: `species`, `organism`, `scientific_name`, …), or, failing that, a content heuristic that looks for Latin-binomial-shaped values (`^[A-Z][a-z]+ [a-z]+`). A file whose species header is non-English (`messy4_spanish_headers_common_names.xlsx`: `"Especie (nombre común)"`) and whose values are lowercase common names (`"mono cangrejero"`, `"bonobo"`) matches neither, so the species column is silently not detected and no species verification runs (`expected_species` stays empty, `species_match` = "Not verified").

**Impact**: low. Accession extraction itself is **unaffected** — accession-column detection is content-based and language-independent, so all of `messy4`'s 5 accessions across 3 worlds were extracted and fetched correctly. The only effect is that species verification is skipped for such files; and since common names cannot be matched against the databases' Latin binomials anyway, no *false* mismatch is produced (the safe direction). Distinct from the `messy1` case, where an **English** "Species" header of common names *is* detected and does produce (correct-by-the-rules but noisy) common-name-vs-Latin mismatch flags.

**Possible solution (future)**: a common-name → Latin-binomial mapping and/or a multilingual set of species-header keywords. Not planned for v1 — logged here so the gap is visible rather than buried only in the stress-test report.

---

## K-032: Transient fetch failures (rate-limit / timeout / 5xx) silently mislabeled as NOT_FOUND across every world

**Status**: Resolved 2026-07-24.

**Discovery**: Job #10 (`mammals_2000_accessions.xlsx`, 2000 GenBank COI accessions sourced live from NCBI Nucleotide) completed `partial` with **196 "not found"** — yet every one of those 196 genuinely exists on NCBI. Direct NCBI queries confirmed all sampled not-founds exist (old `AF`/`KJ` and new `PV`/`PX` alike), and re-running them through the pipeline returned them successfully. The 196 were **false negatives**, not missing data. The not-found accessions were spread uniformly (~7–12%) across accession ages, which ruled out an ENA/recency sync-lag explanation — and in fact World 2 never queries ENA at all, it queries NCBI Entrez directly.

**Root cause — two coupled defects in `ena_pipeline.py`**:

1. **Silent error coercion.** Every fetch helper wrapped its request logic in `except Exception: return None`, collapsing transient failures (HTTP 429 rate-limit, timeouts, 5xx, malformed responses) into the *same* `None` a genuine empty result returns. The `fetch_one_*` wrappers then recorded all of it as `NOT_FOUND` — with no logging — so a throttled request was indistinguishable from missing data.

2. **Rate-limiter under-counting (verified per path — it was not uniform)**:
   - **World 2 nucleotide & World 4 protein**: acquired the shared NCBI limiter **once per call** but each call makes **two** Entrez requests (esummary + efetch) → real outbound rate ~**2×** the limiter's belief. Under a 2000-accession, 15-thread burst that pushed ~20 req/s against NCBI's 10/s ceiling, drawing the 429s that were then mislabeled.
   - **Assembly & World 1 NCBI SRA**: acquired the limiter **zero times** (Assembly had no `acquire()` at all; SRA was never limiter-gated) **and sent no API key**, so they ran effectively uncounted and at NCBI's keyless 3/s ceiling.
   - **World 1 ENA/DDBJ and World 3 UniProt**: separate services, correctly outside the NCBI limiter — no request-counting bug there.

**Fix** (applied to all paths): each query function now (a) returns `None` **only** for a genuine negative answer (empty idlist / empty body / an HTTP 404·400, which for DDBJ is a real "not in DDBJ"), (b) lets transient failures propagate as exceptions, and (c) acquires the NCBI limiter **per outbound request** and carries the API key on every NCBI Entrez call. Each `fetch_one_*` wrapper retries only transient failures and, if they persist, records a distinct **`ERROR`** status (`source_database: "… query failed (…) — not confirmed absent"`) with the real exception logged — never a false `NOT_FOUND`. Genuine empties still map to `NOT_FOUND` and no longer waste retries. World 1's ENA→SRA→DDBJ fallback now tracks whether any database failed transiently, so an unreachable database is never mistaken for a confirmed absence. `nucleva/app/pipeline/runner.py::_fetch_safe()` maps an `ERROR` record to the `error` per-accession outcome (surfaced in `status_detail` and the "Sequence Records" sheet), distinct from `not_found`.

**Verified**:
- **Job #10 re-run**: 196 not-found → **0** (193 found on a concurrent pass + 3 transient 429s correctly labeled `error`, all 3 then found on a gentle retry). Job #10 is now `completed`, **2000/2000 found**, outputs regenerated.
- **Unit tests**: `tests/test_world2_notfound_vs_error.py` (3) and `tests/test_all_worlds_notfound_vs_error.py` (10) assert transient→`ERROR` / genuine→`NOT_FOUND` for World 1/2/3/4/Assembly; `nucleva/tests/test_runner.py` asserts the `ERROR`→`error` mapping. Full suite green.
- **Live at-scale before/after** (genuinely-existing accessions, old behavior vs fixed, at concurrency 15): World 4 protein **10/120 false-not-found → 0**; Assembly **4/40 → 0** — the same ~8–10% signature as job #10. World 1 (60 SRA runs) and World 3 UniProt (120) showed 0 false negatives in both conditions: World 1 because ENA answers first for run accessions and short-circuits the SRA path, and UniProt because it is tolerant and was never NCBI-rate-limited — their labeling fix is covered by the unit tests.

**Residual (low severity, logged)**: UniProt (World 3) has **no dedicated rate limiter** — it is correctly outside the NCBI limiter, but the codebase throttles it not at all. At beta scale it has not been observed to 429; a dedicated UniProt limiter is a future hardening item, not a current fault.

---

## Cross-References
- [`../DECISIONS.md`](../DECISIONS.md) — decisions that produced several of these issues (D-008, D-011, D-013, D-014, D-017, D-018, D-019, D-021, D-022, D-023, and the open Study/BioProject-scale question referenced by K-019)
- [`../PROJECT_HISTORY.md`](../PROJECT_HISTORY.md) — full narrative context
- [`SECURITY.md`](SECURITY.md) — full detail on the security-related issues above (K-002, K-003, K-010, K-022, K-023)
- [`../Fable Suggested.md`](../Fable%20Suggested.md) — the independent repo audit that found K-020 through K-028
- [`../TASK2_STRESS_TEST_REPORT.md`](../TASK2_STRESS_TEST_REPORT.md) — the Task 2 real-messy-file stress test that found K-029, K-030, and K-031
