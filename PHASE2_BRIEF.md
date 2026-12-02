# Nucleva — Phase 2 Engineering Brief (Post-Beta)

*What comes after real user feedback — decisions to make with data, not guesses.*
*Prepared July 2026. Do not start this phase until Phase 1's beta has been live
with real testers for a meaningful period and feedback has actually come in.*

> **How to use this document:** unlike Phase 0 and Phase 1, this brief is
> intentionally conditional — several tasks here are only "go" if beta
> feedback specifically points that direction. Don't execute all of it by
> default; use the feedback-gated framing in each section to decide what's
> actually worth building next.

---

## Context

By this point: Task 0 (FASTA bug) and Task 1 (full web app: auth, upload,
classification, real fetching, rate limiting, output, trial limits) are done
and verified. Task 2 (stress-testing) hardened the classification engine
against real messy data. Task 3 deployed a real, hosted beta to 5-10 invited
testers. This phase is about what to do with what you learned.

Two genuinely open strategic questions were raised during Phase 0's business
discussion, deliberately left unresolved until now:
1. Is the core accession-resolution-and-classification engine compelling
   enough on its own, or is Galaxy integration the actual reason people would
   pay/keep using this?
2. What's the right first paying-customer segment — individual
   researchers/grad students, or core facilities/labs doing repeated
   large-batch work?

Both should now have real answers from beta feedback, not guesses.

---

## TASK 4 (conditional): Fix the Ensembl FTP issue in galaxy_bridge.py

### Gate condition

Only start this task if beta feedback explicitly signals real demand for
direct Galaxy submission — specifically, look at answers to the feedback
question "would direct Galaxy submission make this a must-have for you?" from
Phase 1. If the response is lukewarm or mixed, deprioritize this in favor of
whatever beta feedback identifies as the more pressing gap instead.

### Context (if gate condition is met)

Known limitation, still open as of Phase 0/1: Ensembl's FTP server has been
intermittently unreliable when accessed from Galaxy's servers. Current
workaround is manual (upload the reference genome by hand, or use a
pre-installed genome).

### Requirements

1. Reproduce the failure with the exact species/genome combination that
   failed before; capture the actual error (timeout, connection refused,
   malformed response) rather than guessing at the failure mode.
2. Build a real fallback chain: check if the genome is already installed on
   the target Galaxy server first (already exists) → retry Ensembl FTP with
   exponential backoff → fall back to an alternative source (NCBI genome
   FTP/Datasets API, or UCSC goldenPath) if Ensembl fails after retries →
   only as a last resort, fail that stage clearly with manual-upload
   instructions.
3. Don't let one genome failure kill the whole job — unaffected accessions
   should still complete.
4. Add an explicit timeout on the Ensembl FTP call.
5. Once fixed and verified end-to-end, decide whether to fold Galaxy
   submission into the main web app flow (as an opt-in step after job
   completion) rather than leaving it CLI/bridge-only — this is a real UX
   decision, not just a bug fix, and should be scoped as its own mini-design
   discussion before implementation.

### Acceptance criteria

- A test simulating an Ensembl FTP failure (mocked, not dependent on the real
  flaky server) confirms correct fallback behavior.
- A full pipeline run completes end-to-end for both a Galaxy-pre-installed
  species and one requiring the fallback chain.
- `KNOWN_ISSUES.md` updated to reflect resolution.

---

## TASK 5: Multi-file submission (deferred from Phase 1)

### Gate condition

Only build this if beta feedback or your own usage reveals people frequently
want to process several files in one action. If nobody's asked for it, it's
not worth the added complexity yet.

### Requirements (if gate condition is met)

- `POST /jobs/submit` accepts multiple files in one request, creating one
  independent `Job` row per file (each separately classified, fetched, and
  reported).
- Per the design already agreed in Task 1: trial-run consumption is per file
  submitted, not per submission action — 10 files consumes 10 trial runs.
- Add a clear pre-submission warning in the UI: "this will use N of your
  remaining trial runs" before the user confirms.
- Consider whether the existing rate limiter and job runner architecture
  (ThreadPoolExecutor per job, single-threaded DB writes) scales cleanly to
  several jobs running concurrently, or whether it needs adjustment.

---

## TASK 6: Pricing and monetization — resolve with real data

### What to actually decide, using beta feedback

1. **Segment**: did individual researchers/grad students or
   labs/core-facilities get more value, ask more follow-up questions, or show
   more willingness to pay? Let actual behavior during beta answer this, not
   assumption.
2. **Pricing model**: given the databases underlying Nucleva are free public
   APIs (confirmed via the original compliance review — NCBI, ENA, DDBJ,
   UniProt, Galaxy AFL 3.0), you're charging for convenience/integration, not
   data access. Common patterns worth considering: a generous free tier (X
   runs/month) plus a paid tier for higher volume or priority processing; or
   a flat monthly rate for individuals plus a "contact us" tier for
   labs/facilities wanting higher volume or (if built) Galaxy integration.
3. **Retention over signups**: the single most important metric from beta —
   do testers come back and use it again on a second project. This matters
   far more than raw signup count when deciding whether the product is ready
   to charge for.

### Before any pricing decision

Confirm the legal/compliance groundwork from the original review is actually
done, not just planned: NCBI registration completed, UniProt attribution
visible in exports, ToS clearly separating software ownership from
sequence-data ownership (already drafted per `DECISIONS.md` D-016 — confirm
it's live and visible in the actual product, not just written in a file).

---

## Cross-Cutting Instructions

- Every task in this document is conditional on real signal, not
  assumption — resist the urge to build features because they seem
  impressive rather than because testers asked for them.
- Keep the same documentation discipline as Phase 0/1: update
  `KNOWN_ISSUES.md`, `CHANGELOG.md`, `DECISIONS.md`, and the README status
  table as decisions are made and work is completed, not retroactively.
- If beta feedback contradicts an assumption made anywhere in Phase 0 or
  Phase 1's briefs (e.g., if Galaxy integration turns out to matter far more
  than expected, or far less), say so explicitly and update the relevant
  brief rather than silently working around the mismatch.
