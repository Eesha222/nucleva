# Nucleva — Phase 0 Engineering Brief

*Finish the core product, fix the FASTA output bug, and prep for beta.*
*Prepared July 2026.*

> **How to use this document:** four tasks, in priority order. Do not start a
> later task until the one before it passes its acceptance criteria. Task 0
> (the FASTA formatting bug) goes first — it's small, isolated, and currently
> corrupting every downstream alignment a user runs.

---

## Project Context

You are working on Nucleva, a bioinformatics web application that resolves
biological sample accession numbers (from SRA/BioSample, GenBank/RefSeq, or
UniProt) into verified, analysis-ready data. The project has three components:

1. `ena_pipeline/` — a working, tested standalone Python CLI script (Phase 1)
   that classifies accessions into three "worlds" (World 1: raw reads, World 2:
   assembled sequences, World 3: proteins) and fetches data from
   ENA/NCBI/DDBJ/UniProt.
2. `galaxy_bridge.py` — a Galaxy integration layer (Phase 2). Built but not
   fully verified end-to-end; has a known Ensembl FTP reliability issue. This
   is being deliberately excluded from the beta launch — see Task 3.
3. `nucleva/` — a FastAPI web app (Phase 3) with working auth, job tracking,
   and file upload/classification, but the actual database-fetching step is
   not yet wired up. This is the single biggest gap between prototype and real
   product.

Read the existing code in `ena_pipeline/ena_pipeline.py`, `galaxy_bridge.py`,
and `nucleva/app/` before writing anything. Do not assume — trace how
classification, job creation, and the CLI's fetch logic currently work, and
reuse that logic rather than reimplementing it inside the web app.

---

## TASK 0 (P0, do first): Fix the FASTA output formatting bug

> **Status (2026-07-03): DONE.** Fixed in `ena_pipeline.py` via shared
> `format_fasta_record()`/`write_fasta_file()` functions. All acceptance
> criteria met: 12 automated tests passing, regression fixture in
> `tests/fixtures/`, the original 231-record bug file re-run with 231 blank
> lines → 0, and a manual MUSCLE 5.3 alignment confirming clean record
> boundaries. See `CHANGELOG.md` for full detail.

### Confirmed defect

Comparing the app's FASTA output (`Pigs1.fasta`, 231 records) against a
correctly-formatted reference FASTA of the same type of data confirms a
specific, consistent bug:

> **Bug confirmed:** the app's output file contains exactly one blank line
> between every record — 231 blank lines for 231 records, a perfect 1-to-1
> match. A correctly-formatted FASTA file has the next `>header` line
> immediately follow the last sequence line of the previous record, with zero
> blank lines in between.

**App output (bug)** — note the blank line before the next header:

```
...
AAACCAGAAAAGGAGGACCACCCCTCCCCAAGACTCAAGGAAGGAGACTAACTCCGCCATCAGCACCCAA
AGCTGAAATTCTAACTAAACTATTCCCTGC

>ON804887.1 Sus scrofa domesticus breed HDK75 mitochondrion, complete genome
CAACCAAAACAAGCATTCCATTCGTATGCAAACCAAAACGCCAAGTACTTAATTACTATCTTTAAAACAA
...
```

**Reference file (correct)** — no blank line, header follows immediately:

```
...
ATCATCGAAAACAACCTATTAAAATGAAGAGTCTTCGTAGTATATAAAATACCCTGGTCTTGTAAACCAG
AAAAGGAGGGCCACCCCTCCCCAAGACTCAAGGAAGGAGACTAACTCCGCCATCAGCACCCAAAGCTGAA
ATTCTAACTAAACTATTCCCTG
>PP763919.1 Isolate AgondaGoan2 complete genome
CAACCAAAACAAGCATTCCATTCGTATGCAAACCAAAACGCCAAGTACTTAATTACTATCTTTAAAACAA
...
```

### Why this matters

- Multiple sequence alignment tools (MUSCLE, MAFFT, ClustalW) and parsers vary
  in how they handle blank lines inside a FASTA file — many treat an empty
  line as a malformed record boundary rather than ignorable whitespace, which
  can silently introduce gap characters, truncate a record, or cause an
  outright parse failure depending on the tool.
- This is exactly the kind of "silent wrong data" failure flagged as highest
  priority in the Phase 1 stress-testing task — a researcher could align a
  Nucleva-exported FASTA, get a corrupted tree, and never know the input file
  was the problem.
- Every FASTA export from Nucleva is affected (World 2 GenBank/RefSeq
  sequences and World 3 UniProt protein sequences both go through the same
  export step), so this blocks trusting any FASTA output from the app, not
  just this one file.

### Root cause (most likely)

This pattern — exactly one blank line per record, appearing consistently —
almost always comes from one of these in the FASTA-writing code:

- Each record is built from a template that already ends in a newline (e.g.
  `f">{header}\n{wrapped_seq}\n"`) and then the writer adds another `"\n"`
  after writing it, or joins records with `"\n".join(records)` where each
  record string already has its own trailing newline — the join adds a second
  one.
- A manual loop that does something like `write(header); write(seq);
  write("\n")` intending to separate records, when the sequence-writing step
  already ends each line with a newline character.

Locate the exact function that assembles/writes FASTA output (likely in
`ena_pipeline.py` or a shared export module) and confirm which of these it is
before patching — don't guess-and-check.

### Fix requirements

1. Remove the extra newline so records are written back-to-back: last
   sequence line of record N, immediately followed by the `>` header line of
   record N+1, with no blank line between them.
2. Confirm consistent line wrapping within each record (60/70/80 chars is
   standard — the CLI currently uses 70, which is fine; just apply it
   consistently, including the final, shorter line of each record — no
   padding or truncation).
3. File should end with exactly one trailing newline after the very last
   sequence line — not zero, not multiple.
4. Fix this once in the shared export function, not per-caller — if Task 1's
   web app FASTA export and the Phase 1 CLI's FASTA export currently share
   code, only one fix location is needed; if they've drifted into separate
   implementations, unify them here so the bug can't exist in one place and
   not the other.

### Acceptance criteria

- Automated test: parse the output FASTA and assert zero blank lines exist
  anywhere in the file.
- Automated test: assert every `>` header line is immediately preceded by a
  sequence line (not a blank line) for every record except the first.
- Automated test: re-run the exact file that surfaced this bug (keep a
  trimmed copy as a regression fixture) and confirm the fixed output has 0
  blank lines where the original had 231.
- Manual validation: take a fixed output file and run it through an actual
  alignment tool (e.g. MUSCLE via the documented MEGA workflow in the README)
  and confirm it aligns without unexpected gap patterns at record boundaries.
- Spot-check line wrapping width is consistent across at least 3 different
  records in the output, including correct handling of the final (shorter)
  line of each record.

---

## TASK 1 (P0, blocking): Wire real database fetching into the web app

> **Status (2026-07-04): DONE — all 4 stages complete, including live end-to-end verification. Task 1 as a whole is done.**
>
> This task assumed an existing FastAPI web app with auth and job tracking
> already built ("Day 1-3 complete" per the old README table). That app did
> not exist anywhere in the project when this work started — only a
> Streamlit dashboard (`app.py`) with hardcoded placeholder fetch data.
> `CLAUDE.md` already carried a more accurate note to this effect. See the
> corrected `README.md` "Current Status" table for detail.
>
> Being built in 4 stages, confirmed with the user, one check-in per stage:
> - **Stage 1 — DONE (2026-07-03):** FastAPI foundation, SQLite database,
>   signup/verify/login/JWT auth (`nucleva/`). 10 passing tests + manual
>   live-server verification. See `CHANGELOG.md`.
> - **Stage 2 — DONE (2026-07-04):** file upload + job model + accession
>   classification (`POST /jobs/submit`, `GET /jobs/`, `GET /jobs/{id}`),
>   reusing `ena_pipeline.py`'s `read_input_file()`/`classify_accession()`
>   directly via a new `nucleva/app/pipeline/classify.py` bridge module. No
>   live external database calls happened at this stage — every accession
>   was created with status `"queued"`. 17 passing tests + manual
>   live-server verification. See `CHANGELOG.md`.
> - **Stage 3 — DONE (2026-07-04):** wired in real ENA → NCBI SRA → DDBJ /
>   Entrez / UniProt fetching (requirements 1, 2, 6, 7 below), reusing the
>   CLI's `fetch_one_routed()` dispatcher via a new
>   `nucleva/app/pipeline/fetchers.py` bridge module, executed through a new
>   `nucleva/app/pipeline/runner.py` via FastAPI `BackgroundTasks`. Also
>   added a genuinely global NCBI Entrez rate limiter (requirement 7),
>   replacing the CLI's old per-process semaphore and fixing a pre-existing
>   bug where the CLI never used its full 10/sec allowance even with an API
>   key configured. Job status lifecycle (`queued -> running -> completed |
>   failed | partial`) and per-accession status (`found`/`not_found`/
>   `error`) are both implemented, ahead of the acceptance-test-level
>   verification of that lifecycle which is Stage 4's job (see requirement 3
>   below). 35 passing tests + a live end-to-end run against real ENA/NCBI
>   Entrez/UniProt APIs, correctly producing a `partial` job status and
>   correctly catching a genuine species mismatch on real data. Two
>   test-isolation bugs were found and fixed along the way (real database
>   and real uploads directory were being silently written to by the
>   automated test suite) — see `CHANGELOG.md` and `docs/KNOWN_ISSUES.md`
>   K-014 for full detail. Full technical writeup: `CHANGELOG.md`;
>   architecture reasoning: `DECISIONS.md` D-017 (job execution model) and
>   D-018 (rate limiter design); open deployment constraint this creates:
>   `docs/KNOWN_ISSUES.md` K-015.
> - **Stage 4 — DONE (2026-07-04), last piece of Task 1. Task 1 as a whole
>   is now complete.** Built: output generation (multi-sheet Excel +
>   corrected FASTA file per Task 0, reusing `save_results()` unchanged),
>   authenticated `GET /jobs/{job_id}/download/{filetype}` with ownership
>   verification, and trial-limit enforcement (requirement 4) via an atomic
>   reserve-then-refund design — a trial run is reserved before fetching
>   starts (so it can't be bypassed by two near-simultaneous submissions),
>   refunded if the fetch step crashes due to an internal error, but kept if
>   fetching genuinely completes (even with nothing found) or if output
>   generation fails *after* fetching succeeded, since real external API
>   cost was already incurred by that point. Also added a per-user
>   `trial_run_limit` column (snapshotted at signup from the config
>   default) so early beta testers can be permanently grandfathered at a
>   higher limit even after the default is later lowered for new signups.
>   47 automated tests passing (all of Task 1's), including the
>   acceptance-criteria-level tests from requirements 3-5 below. **Live
>   end-to-end verification completed and passed** (same bar Stages 1-3
>   each cleared): a real mixed-world file submitted through a running
>   `uvicorn` server correctly came back `partial`; the real downloaded
>   Excel file was opened and its 6 sheets checked, including a correctly
>   -flagged species mismatch on real data; the real downloaded FASTA file
>   was checked against every one of Task 0's acceptance criteria; a second
>   real user was confirmed blocked (`404`) from downloading the first
>   user's output; and the full 5-run trial limit was exercised against 5
>   genuinely completed jobs followed by a real 6th rejection (`403`), with
>   `trial_runs_used` never moving past 5. See `CHANGELOG.md` and
>   `DECISIONS.md` D-019/D-020 for full detail; `docs/KNOWN_ISSUES.md`
>   K-014 for a third instance of the test-isolation bug pattern (outputs
>   directory) found and fixed the same way as Stage 3's two; K-016 for the
>   confirmed-deferred multi-file-submission decision.

### Goal

When a user submits a job via `POST /jobs/submit`, the job must actually call
the correct external database(s) for every classified accession and return
real, verified results — not placeholder/mock data.

### Requirements

1. **Reuse, don't duplicate.** Refactor the Phase 1 CLI's fetch logic (ENA →
   NCBI SRA → DDBJ fallback for World 1, Entrez esummary/efetch for World 2,
   UniProt REST API for World 3) into an importable module, e.g.
   `nucleva/app/pipeline/fetchers.py`, shared by both the CLI and the web app.
   If tightly coupled to argparse/CLI I/O, extract the pure logic first. This
   same module is where Task 0's FASTA-writing fix should live.
2. **Async-safe execution.** FastAPI is async; the existing `requests` +
   `ThreadPoolExecutor` approach will block the event loop if called naively.
   Use FastAPI `BackgroundTasks` for MVP (simplest, adequate for beta-scale
   concurrency), or `run_in_executor` if wrapping blocking calls. State and
   justify the choice in a code comment — jobs may take minutes for large
   files (the README cites a BioProject with 39,394 runs).
3. **Job status lifecycle:** `queued → running → completed | failed | partial`.
   Persist per-accession status (found / not_found / error) alongside the job,
   not just one job-level status — a 200-accession job with 3 failures should
   not be marked fully failed.
4. Confirm the 5-run trial limit is enforced against the actual fetch step,
   not just at job creation, so it can't be bypassed via retries or
   resubmission.
5. **Output generation:** multi-sheet Excel (results, species verification,
   "For Galaxy" sheet) and the corrected FASTA file (per Task 0's fix),
   written to a per-user, per-job storage location. Serve via an authenticated
   `GET /jobs/{job_id}/download/{filetype}` endpoint that verifies `user_id`
   ownership before serving.
6. **Error handling:** fall back ENA → NCBI SRA → DDBJ exactly as Phase 1
   does; only mark `NOT_FOUND` if all three fail. Surface failures in plain
   language, not raw stack traces or generic 500s.
7. **Rate-limit compliance:** NCBI requires a registered tool name + email (or
   API key) and caps requests at 3/sec unauthenticated or 10/sec with a key.
   Implement a rate limiter/semaphore around outbound NCBI calls so concurrent
   jobs from multiple users can't collectively exceed this — build this now,
   not as a retrofit after a block happens in production.

### Acceptance criteria

- A small mixed-world file (SRR + GenBank + UniProt accessions) submitted via
  the API returns a completed job with a downloadable, correctly-formatted
  Excel file and FASTA file (verify against Task 0's criteria too).
- A file with one deliberately invalid accession among valid ones results in a
  `partial` status, valid ones resolved correctly, invalid one clearly marked
  `NOT_FOUND` with a reason.
- A user who has used their 5 trial runs is correctly rejected on a 6th
  submission — verified with an integration test.
- Two different users' job outputs are never accessible to each other — test
  by attempting to download user B's output using user A's JWT.
- A 50+ accession batch completes without blocking other API requests —
  verify another user's request stays responsive while a large job runs.

**Explicitly out of scope for Task 1:** frontend UI (Day 6 per the README) —
a working API is the goal, not a polished interface. Also explicitly
deferred, confirmed 2026-07-04 during Stage 4 planning: multi-file
submission mirroring the CLI's up-to-10-files-at-once capability —
`POST /jobs/submit` accepts one file per request. Nothing in this brief's
requirements or acceptance criteria ever called for it, so it's logged as a
deliberate future decision rather than built now — see `docs/KNOWN_ISSUES.md`
K-016 for the full reasoning and the design notes for whenever it is built.

---

## TASK 2 (P1): Stress-test Phase 1 against real, messy input files

### Goal

Validate (or break) the "auto-detects file format / accession column /
species column" claims using files Nucleva didn't design its parser around.

### Requirements

1. Source 5-10 real supplementary data tables from published papers across
   different journals/subfields — not pre-cleaned files. Include: Excel files
   with merged headers or accessions embedded in text; Word tables with
   inconsistent column order; PDFs with accessions in running text or
   multi-column layouts; at least one file mixing multiple "worlds" in the
   same column; at least one file with non-English headers or non-standard
   species naming.
2. Run each file through the existing CLI unmodified first and record every
   failure mode — silent misclassification, wrong column detected, crash,
   hang, or accessions skipped without error — with the specific file and row
   that triggered it. Do not fix anything yet.
3. Triage in this order: (1) silent failures — highest priority, most
   dangerous; (2) crashes/hangs — bad but visible; (3) missed-but-flagged
   accessions — acceptable for v1 if clearly surfaced to the user.
4. Add regression tests using trimmed/redacted versions of the actual problem
   files, stored in `tests/fixtures/`, so these exact failure modes can't
   silently reappear.

### Acceptance criteria

- A written report listing each source file, what broke, and whether it was
  fixed, deferred, or classified as an acceptable known limitation.
- All silent-failure cases fixed or converted into a clearly surfaced
  warning/error before any user testing — zero tolerance for silent
  wrong-data cases.
- A regression test suite that runs all fixture files automatically and fails
  loudly if a previously-fixed bug reappears.

---

## TASK 3 (P1): Prepare the beta — explicitly excluding Galaxy (Phase 2)

### Scope decision

Phase 2 (Galaxy integration) is deliberately excluded from the beta launch.
It's the least-tested part of the stack, requires testers to already have a
Galaxy account (unnecessary friction and a filter on your beta pool), and if
something breaks during beta it will be unclear whether it's a Nucleva bug or
Galaxy infrastructure flakiness. The core value proposition — accession
resolution — is fully testable without it.

### Beta must-haves

- Signup/login (already built).
- File upload — Excel, Word, PDF, or txt (already built).
- Real fetch integration (Task 1) — nothing else matters until this works.
- Job status (queued/running/completed/partial) so testers aren't staring at
  an unexplained spinner.
- Downloadable Excel output + correctly-formatted FASTA file (Task 0).
- Clear, plain-language error messages for failed/partial jobs.
- Trial limit enforcement, already scoped in Task 1 — keeps NCBI/UniProt API
  usage bounded under unpredictable beta traffic.

### Beta should-haves

- A one-line in-app note: "Galaxy integration is in development — coming
  soon," plus a feedback-form question asking whether testers would use
  direct Galaxy submission if available — use this as validation input for
  prioritizing Task 4 (Galaxy fix) later.
- A lightweight in-product feedback mechanism (e.g. a link shown after a job
  completes) rather than relying on testers to email unprompted.

### Explicitly cut from beta

- Frontend polish (Day 6) — functional and unpolished is fine; broken is not.
- Payments/pricing — beta is free.
- Galaxy integration entirely (see scope decision above).
- Admin dashboards or usage-analytics UI — build minimal logging for your own
  visibility instead.

### Deployment requirements (not optional for a real beta)

- Host on a platform such as Railway, Render, or Fly.io rather than running
  locally.
- Switch from SQLite to Postgres — SQLite can lock or misbehave under
  concurrent writes from even 5-10 simultaneous testers.
- Confirm HTTPS is active (most hosting platforms provide this automatically,
  but verify).
- Rotate the JWT secret key and all `config.json` values away from local dev
  defaults before anything is public-facing.

### Acceptance criteria

- A tester with no prior context can sign up, upload a real accession file,
  receive a completed or clearly-partial job, and download a
  correctly-formatted Excel and FASTA file without any manual intervention
  from you.
- The hosted instance survives at least 2 simultaneous test submissions
  without errors or data crossover between users.
- Feedback mechanism is visibly present and testable before the first tester
  is invited.

---

## TASK 4 (P2, deferred): Fix the Ensembl FTP issue in galaxy_bridge.py

This task is deliberately sequenced after the beta (Task 3), not before it,
since Phase 2 is excluded from beta scope. Revisit once beta feedback
indicates real demand for direct Galaxy submission.

### Context

Known limitation: "Ensembl's FTP server has been intermittently unreliable
when accessed from Galaxy's servers (two repeated failures observed)."
Current workaround is manual (upload the reference genome by hand or use a
pre-installed genome).

### Requirements

1. Reproduce the failure first with the exact species/genome combination that
   failed before, and capture the actual error (timeout, connection refused,
   malformed response) — don't guess at the failure mode.
2. Build a real fallback chain: (1) check if the genome is already installed
   on the target Galaxy server — already exists; (2) retry the Ensembl FTP
   fetch with exponential backoff (e.g. 3 attempts, 2s/4s/8s); (3) fall back
   to an alternative source (NCBI genome FTP/Datasets API, or UCSC
   goldenPath) if Ensembl fails after retries; (4) only as a last resort, fail
   that stage clearly with manual-upload instructions.
3. Don't let one genome failure kill the whole job — SampleTable generation
   and FASTQ fetching for unaffected accessions should still complete.
4. Add an explicit timeout on the Ensembl FTP call rather than relying on
   library defaults.

### Acceptance criteria

- A test that simulates an Ensembl FTP failure (mocked, not dependent on the
  real flaky server) confirms correct fallback behavior and a usable result
  or clear actionable error.
- A full pipeline run (Stage A through F) completes end-to-end at least once
  for a Galaxy-pre-installed species and once for a species requiring the
  fallback chain.
- `docs/KNOWN_ISSUES.md` updated to reflect the new behavior or the entry
  removed if fully resolved.

---

## Cross-Cutting Instructions

- Work in small, reviewable commits with clear messages describing what
  changed and why.
- Do not mark any task done without the acceptance criteria actually passing
  — write the tests, run them, show the output.
- Document any implementation decisions not covered here (e.g. task queue
  choice) briefly in a code comment or `DECISIONS.md`, then move on — don't
  block on asking for clarification on details that don't change product
  behavior.
- If Task 1 or Task 2 reveals that a previously "Built and tested" README
  item doesn't actually work as described, say so explicitly rather than
  quietly patching around it.
- At the end, update the "Current Status" table in the main README to reflect
  what's actually true after this work — including marking Task 0's FASTA bug
  as fixed and adding it to the changelog.
