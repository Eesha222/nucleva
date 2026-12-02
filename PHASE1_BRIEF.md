# Nucleva — Phase 1 Engineering Brief

*Stress-test the classification engine, then deploy a real beta.*
*Prepared July 2026, following Phase 0's completion (Task 0 + Task 1 done).*

> **How to use this document:** two tasks, in priority order. Task 2 (stress
> testing) should substantially precede Task 3 (deployment) — you want the
> classification engine hardened against real messy data before strangers are
> using it on a live server. Some overlap is fine (sourcing test files while
> researching hosting platforms), but don't deploy on top of an unstress-tested
> parser.

---

## Context

Phase 0 delivered a genuinely working product: real auth, real file upload,
real classification, real fetching against ENA/NCBI/DDBJ/UniProt with a global
rate limiter, real Excel/FASTA output, an authenticated download endpoint, and
per-user trial-limit enforcement with crash-fairness (reserve-then-refund) and
grandfathering for early testers. All verified against real live APIs, not
just mocked tests. Task 1 is complete.

What's still true, from `PHASE0_BRIEF.md`'s original framing: the app has never
been tested against real-world messy input files (only clean test files and
your own manual uploads), and it has never been deployed anywhere — it only
runs on your laptop.

Read `KNOWN_ISSUES.md`, `DECISIONS.md`, and the README's Current Status table
before starting either task — they reflect the true, verified state of the
project, not aspirational claims.

---

## TASK 2: Stress-test the classification engine against real messy files

### Goal

Validate — or break — the "auto-detects file format / accession column /
species column, handles any layout" claims using files the parser was never
designed around, sourced from actual published papers rather than clean
internal test files.

### Requirements

1. Source 5-10 real supplementary data files from published papers across
   different journals and subfields. Deliberately seek out messiness:
   - Excel files with merged header cells, multiple sheets, or accessions
     embedded in prose within a cell (e.g. "Accession: SRR12345 (paired-end)")
   - Word tables with inconsistent column ordering
   - PDFs with accessions in running text, multi-column layouts, or — a real
     case already found during sourcing — tables rendered as scanned images
     rather than extractable text
   - At least one file mixing accessions from more than one "world" in the
     same column or row context
   - At least one file with non-English column headers or informal/common
     species names rather than binomial Latin names
2. Run each file through the actual web app (upload via `POST /jobs/submit`,
   not just the standalone CLI) exactly as a real user would, and record every
   failure mode precisely: silent misclassification, wrong column detected,
   crash, hang, accessions silently skipped, or a PDF table that extracts as
   blank (a known real failure mode found during test-file sourcing — confirm
   whether the app fails loudly or silently on this case).
3. Triage in this order:
   - **Silent failures first** — wrong data returned with no warning is the
     most dangerous class of bug, since a researcher could unknowingly ship
     bad results. Fix or add explicit detection/warning here before anything
     else.
   - **Crashes/hangs second** — bad, but at least visible to the user.
   - **Missed-but-flagged accessions last** — acceptable for v1 as long as the
     user is clearly told what was skipped and why.
4. Add regression tests using trimmed/redacted copies of the real problem
   files, stored in `tests/fixtures/`, so these exact failure modes can't
   silently reappear later. Follow the same pattern already established for
   the Task 0 FASTA regression fixture.

### Acceptance criteria

- A written report (a markdown file is fine) listing each source file, what
  broke, and whether it was fixed, deferred, or classified as an acceptable
  known limitation — same standard as the Task 0 diagnosis.
- Zero tolerance for unresolved silent-failure cases before any real tester
  sees the app — every one must be fixed or converted into a clear, surfaced
  warning.
- A regression test suite that runs all fixture files automatically and fails
  loudly if a previously-fixed bug reappears.
- Update `KNOWN_ISSUES.md` and `CHANGELOG.md` with what was found and fixed,
  following the project's established documentation discipline.

---

## TASK 3: Deploy a real, hosted beta

### Goal

Turn Nucleva from "runs on my laptop" into a live, reachable web application
that real invited testers can use from their own computers.

### Requirements

1. **Choose a hosting platform** — Railway, Render, or Fly.io. Compare on:
   ease of Postgres add-on setup, free/cheap tier limits realistic for a small
   beta (5-10 users), and whether the default deploy is single-process (a hard
   requirement — see Phase 0's rate-limiter design, which only works correctly
   under a single FastAPI process).
2. **Switch the database from SQLite to Postgres.** SQLite is already known to
   misbehave under concurrent writes; this is a hard requirement before real
   multi-user traffic, not optional polish.
3. **Rotate secrets before deployment.** The NCBI and Galaxy API keys were
   confirmed exposed in a chat transcript during earlier development
   (confirmed never committed to git, no real risk so far, but rotate them
   now as clean practice before going live). Set up environment-variable-based
   secrets on the hosting platform rather than a committed `config.json`.
4. **Confirm HTTPS is active** — usually automatic on these platforms, but
   verify rather than assume.
5. **Register with NCBI** — email `eutilities@ncbi.nlm.nih.gov` with Nucleva's
   tool name and a real contact email before production traffic goes out, per
   the original compliance review. Free, one-time, not yet done.
6. **Add a lightweight in-product feedback mechanism** — even a simple link
   shown after a job completes (Google Form, Tally, or a mailto) is enough.
   Don't rely on testers remembering to email unprompted.
7. **Explicitly set the config so your first invited testers get the higher
   trial_run_limit** (5, per the grandfathering design from Task 1 Stage 4)
   before opening to anyone else — remember this requires manually updating
   the config value after your last invited tester signs up, not something
   the code automates.

### Acceptance criteria

- A tester with no prior context can, on their own computer with nothing
  installed, sign up, upload a real accession file, receive a completed or
  clearly-partial job, and download a correctly-formatted Excel and FASTA
  file — with zero manual intervention from you.
- The hosted instance survives at least 2 simultaneous test submissions
  without errors or any data crossover between users.
- Secrets are stored as environment variables on the hosting platform, not
  committed anywhere in the repo.
- Feedback mechanism is visibly present and testable before the first real
  tester is invited.

---

## Launching to real testers (after both tasks above are done)

1. Prepare a short, specific ask for testers — not "try it out," but
   something like: *"Upload one of your own real accession lists, tell me
   what broke, and tell me honestly whether it saved you time versus what
   you'd normally do."*
2. Send the URL directly to 5-10 people — individuals you can reach
   personally, not a public announcement.
3. Explicitly ask in the feedback mechanism: *"Would direct Galaxy submission
   make this a must-have for you?"* — this answers the open strategic
   question (from Phase 0's business discussion) about whether Galaxy
   integration is genuinely your best differentiator or a nice-to-have, using
   real signal instead of assumption.
4. Watch for the strongest real signal: does anyone come back and use it a
   second time on a different project. That matters more than "it worked once."

---

## Cross-Cutting Instructions

- Same discipline as Phase 0: work in small, reviewable commits; don't mark
  anything done without acceptance criteria actually passing; update
  `KNOWN_ISSUES.md`/`CHANGELOG.md`/README status table as things are found and
  fixed, not after the fact.
- If Task 2 uncovers that a "Built and tested" claim elsewhere in the docs
  doesn't actually hold up against real data, say so explicitly rather than
  quietly patching around it — same standard that caught the false Phase 3
  status claim in Phase 0.
- Deferred from Phase 0, still deferred here: multi-file submission (upload
  several files in one action) and Task 4 (Ensembl/Galaxy fix) — do not start
  either unless beta feedback specifically signals it's the priority.
