# DECISIONS.md — Engineering Decision Records

Each entry documents a major decision, the context it was made in, alternatives considered, tradeoffs, and the reasoning for the final choice. See `PROJECT_HISTORY.md` for the full narrative this is distilled from.

---

## D-001: Parallel processing via `ThreadPoolExecutor` instead of sequential requests

**Decision**: Use Python's `ThreadPoolExecutor` with 15 workers for all World 1 (ENA/NCBI/DDBJ) requests.

**Context**: The original sequential script (one request at a time, with a fixed delay) was projected to take ~18 hours for ~178 samples.

**Alternatives considered**: None seriously explored — the task is I/O-bound (waiting on network responses), making threaded concurrency the obvious fix. `asyncio`-based async HTTP was not considered, as it would add complexity without a corresponding benefit for this workload size.

**Pros**: Simple to implement and reason about; reduced runtime from ~18 hours to 2–4 minutes for similar sample counts; easy for a non-CS-background owner to understand conceptually ("doing many lookups at once instead of one at a time").

**Cons**: Thread-based concurrency has more overhead than async for very large worker counts; not an issue at the current scale (15–20 workers).

**Reason for choosing**: Simplicity and immediate, large performance win, with a model the project owner could understand and trust.

**Future implications**: If sample counts grow into the tens of thousands, an async rewrite might become worth the added complexity — not needed at current scale.

---

## D-002: Species verification with subspecies-as-match logic

**Decision**: A database-reported species counts as matching an expected species if either string starts with the other (case-insensitive), not just on exact string equality.

**Context**: Real datasets reported subspecies-level names (e.g. a more specific three-part name) from the database side, while the file's expected-species column used the more general two-part species name, or vice versa.

**Alternatives considered**: Exact string match only (would have falsely flagged correct subspecies-level matches as mismatches); a full taxonomic lookup against a formal taxonomy database (rejected as unnecessary complexity for the actual need).

**Pros**: Correctly handles the common real-world case of subspecies notation; simple string-based implementation, easy to explain and debug.

**Cons**: Could theoretically produce a false positive match between two unrelated species if one happens to be a text-prefix of another's name — considered a negligible risk in practice given real species-naming conventions.

**Reason for choosing**: This was an explicit, deliberate product requirement stated directly, not an incidental implementation detail.

**Future implications**: This logic must not be "simplified" back to exact-match without explicit instruction — see `CLAUDE.md`.

---

## D-003: Three-database fallback order — ENA → NCBI SRA → DDBJ

**Decision**: Always try ENA first, then NCBI SRA, then DDBJ, stopping at the first database that has the data.

**Context**: A single sample accession may exist in any combination of these three INSDC member databases, and submission timing/mirroring delays mean any one of them might be temporarily missing a given record.

**Alternatives considered**: Querying all three simultaneously and merging results (rejected — wastes API calls in the common case where ENA already has the answer); a user-selectable database flag (rejected in favor of full automatic coverage, since the goal is "never miss a sample if it exists anywhere in INSDC").

**Pros**: Maximizes coverage while minimizing unnecessary API calls in the common case; matches the original manual workflow this tool was built to replace (which also started from ENA).

**Cons**: Slightly slower in the rare case where a sample is genuinely only in DDBJ, since two failed lookups happen first.

**Reason for choosing**: ENA's API is fastest with the most complete metadata for international datasets; NCBI is the largest database and strongest for US-submitted samples; DDBJ is rare but catches the remainder. This ordering reflects real-world data distribution, not an arbitrary choice.

**Future implications**: Do not reorder without re-examining real usage data first — see `CLAUDE.md`.

---

## D-004: Web app over desktop app

**Decision**: If/when a user-facing interface is built, it should be a web application, not a downloadable desktop application.

**Context**: A direct comparison was made against established desktop bioinformatics tools as the alternative model.

**Alternatives considered**: A MEGA-style desktop application.

**Pros of web app**: Zero installation friction (just visit a URL); instant updates for all users; works identically across operating systems; matches the tool's inherently network-dependent nature (it calls external APIs regardless); matches the precedent of comparable existing tools in this space, which are themselves all web-based.

**Cons of web app**: Requires the owner to take on hosting costs, uptime responsibility, and direct responsibility for user data privacy — costs a desktop app would shift onto the user's own machine instead.

**Pros of desktop app**: Zero hosting cost; no server-side privacy obligations.

**Cons of desktop app**: High installation friction; manual update process; separate builds needed per OS; fundamentally mismatched with a tool that is "internet in, internet out" by nature; would feel out of place compared to how similar existing tools in this space are delivered.

**Reason for choosing**: The tool's fundamental dependency on external network APIs, combined with strong ecosystem precedent for web-delivered tools in this exact space, made the web app the clearly better technical fit despite the added hosting/privacy responsibility.

**Future implications**: Hosting, uptime, and privacy-architecture decisions (see D-005) follow directly from this choice and must be designed for from the start of any Phase 3 work.

---

## D-005: Privacy architecture — public data, private association

**Decision**: Treat the underlying accession/species data as already public (since it is published openly on source databases), and instead focus privacy protection specifically on **which user is associated with which combination of public data points** — i.e., protect the metadata of usage, not the data itself.

**Context**: A direct, explicit tension was identified: wanting no other user to see what anyone else is researching, while also wanting full founder-level access to everything for support and business purposes — these two goals cannot both be absolutely true simultaneously.

**Alternatives considered**: Full data anonymization with no founder access at all (rejected — explicitly stated as undesirable, since founder visibility for support/debugging/business insight was a stated requirement); per-session auto-deletion of all results (rejected — users explicitly expected to be able to revisit past results later).

**Pros**: Resolves the stated tension honestly rather than overpromising an impossible absolute privacy guarantee; standard, well-understood architecture pattern (row-level access control keyed by user ID); founder dashboard limited to aggregates protects both users and the founder (reduces liability and the temptation to look at individual content).

**Cons**: Requires careful discipline in dashboard/admin tooling design to never accidentally surface individual user content even though it is technically queryable in the underlying database.

**Reason for choosing**: This is the realistic, honest middle ground between the stated (mutually exclusive in their absolute form) requirements, and matches how comparable real platforms handle the same tension.

**Future implications**: Any Phase 3 admin/founder dashboard must be built from the start to only expose aggregate queries — never a query path that returns one specific user's job history or file contents directly. See `docs/SECURITY.md`.

---

## D-006: IP-based geolocation only, never precise device GPS

**Decision**: If location-based usage analytics are ever built, use IP-derived country/city level data only.

**Context**: A stated requirement was wanting visibility into where the tool is being used geographically.

**Alternatives considered**: Requesting precise device GPS location via browser permission prompts.

**Pros of IP-based approach**: Requires no special user permission or prompt; standard practice for this kind of aggregate usage insight; sufficient resolution for the actual stated goal.

**Cons**: Less precise than GPS (city/country level only, not exact coordinates) — considered an acceptable and appropriate tradeoff.

**Reason for choosing**: Requesting precise GPS for what otherwise feels like an offline-feeling accession-lookup tool would be a disproportionate, trust-eroding overreach relative to the actual stated need.

**Future implications**: Do not add device-location permission requests to any future frontend without a clear, separate justification beyond general usage analytics.

---

## D-007: Email + password authentication with a small free-trial limit, not a fully open tool

**Decision**: If/when Phase 3 is built, require email/password signup with email verification, and limit free usage to a small fixed number of runs per account (5, as stated), with persistent per-account history.

**Context**: Balancing low signup friction against the need for basic accountability, persistence, and a future monetization path.

**Alternatives considered**: A fully open, no-account tool (rejected — no persistence, no usage tracking, no path to monetization or abuse prevention); a heavier signup process collecting more information upfront (rejected — explicitly described as wanting "just basic registration like mail and password," i.e. minimal friction).

**Pros**: Low friction (just email + password) while still enabling persistence, per-user isolation, and a natural trial-to-paid funnel; email verification provides basic anti-abuse protection without being onerous.

**Cons**: Still more friction than a fully open tool; requires building real auth infrastructure (Phase 3 scope) rather than a trivial upload form.

**Reason for choosing**: Explicitly stated as the desired middle ground — both validate the core idea with real users quickly *and* have accounts/persistence/isolation from day one, rather than choosing one or the other.

**Future implications**: The trial-limit logic (`check_trial`/`increment_trial` in `auth.py`) and the `User.trial_runs_used`/`trial_limit` fields in `models.py` are built around this decision and should not be removed without a corresponding product decision to change the monetization model.

---

## D-008: Galaxy API key stored in a separate, non-shared config file

**Decision**: The Galaxy API key lives only in a local `config.json`, never inside `ena_pipeline.py` itself. A `config_template.json` with a placeholder value is the version meant to be shared.

**Context**: The intent to potentially sell or share the pipeline script eventually, combined with the practical need for the script to authenticate against a personal Galaxy account during development and testing.

**Alternatives considered**: Hardcoding the key directly into the script (this was actually the original `GALAXY_CONFIG` approach in the very first version of the script, later explicitly identified as a security risk and replaced); prompting for the key interactively on every run (rejected as unnecessary friction for a key that doesn't change often).

**Pros**: Script itself stays safe to share or eventually sell without leaking credentials; key can be rotated by editing one small file without touching the main codebase; clear separation between "safe to share" and "never share" files.

**Cons**: Requires the user to remember to keep `config.json` out of anything they share — relies on user discipline, not a technical guarantee.

**Reason for choosing**: Directly motivated by the explicit business intent (potentially selling the tool later) and an explicit discussion of "what will be better and not a security threat."

**Future implications**: **This same pattern has not yet been applied to the NCBI API key, which is currently hardcoded directly in `ena_pipeline.py`** — this is flagged as an active inconsistency in `docs/SECURITY.md` and should be fixed by moving it into `config.json` alongside the Galaxy key, with the currently-exposed key rotated afterward.

---

## D-009: "Two/Three Worlds" architecture for accession classification, instead of one universal handler

**Decision**: Split accession handling into separate, independently-routed "worlds" (sequencing runs, sequence records, protein records) rather than trying to extend a single universal accession-handling code path to cover everything.

**Context**: A request to support GenBank/RefSeq/UniProt accessions in addition to the existing SRA/BioSample support, with an explicit requirement that a single file could mix any combination of types.

**Alternatives considered**: Extending the existing single `fetch_one()`/`ACCESSION_PATTERN` system incrementally to also handle the new formats (rejected — the new formats require an entirely different API, a different response shape, and a different output type (FASTA vs. FASTQ), making a single unified code path unnecessarily tangled).

**Pros**: Each world's query logic, error handling, and output shape can evolve independently; new worlds can be added later (a "World 4") following the same established pattern without disturbing existing worlds; classification logic is centralized in one function (`classify_accession`) that's easy to test exhaustively against a reference table.

**Cons**: Slightly more code overall than a single unified path; requires a routing layer (`fetch_one_routed`) to dispatch correctly.

**Reason for choosing**: The fundamental difference in API, data shape, and output type between sequencing-run data and sequence-record data made a clean conceptual split the more maintainable long-term choice, and this was validated by how cleanly UniProt (a third, even more different API) was added later using the same pattern.

**Future implications**: Any future accession type (e.g. a fourth distinct database/format) should follow the same pattern: a dedicated classification check, a dedicated query function, a dedicated per-accession fetch function, and a new branch in `fetch_one_routed()`. See `CLAUDE.md` naming conventions.

---

## D-010: Disambiguating GenBank nucleotide vs. UniProt accessions by version-suffix presence

**Decision**: Classify an accession as GenBank nucleotide only if it has a version-number suffix (e.g. `.1`); classify it as UniProt only if it has no such suffix and matches UniProt's specific length/pattern rules.

**Context**: Both formats are short combinations of 1-2 letters followed by digits, making them structurally easy to confuse without a reliable distinguishing rule.

**Alternatives considered**: Querying both NCBI and UniProt for any ambiguous accession and seeing which one responds (rejected — wasteful, slower, and unnecessary once a reliable static rule was found); a strict length-based rule alone (rejected — both formats have overlapping possible lengths).

**Pros**: Single reliable, officially-documented structural rule (confirmed directly from NCBI and UniProt's own documentation); zero extra network calls needed for disambiguation; verified 100% correct against an explicit disambiguation test pairing easily-confused examples.

**Cons**: Relies on both organizations continuing to follow their documented accession-format conventions — considered a reasonable assumption given these are long-established, stable identifier systems.

**Reason for choosing**: This is the actual, officially-confirmed structural difference between the two formats, not a heuristic guess — making it the correct and most efficient choice.

**Future implications**: Do not change the order of these two checks in `classify_accession()` (GenBank check must come before UniProt check) without re-verifying against the full disambiguation test set described in `prompts/experiments.md`.

---

## D-011: Galaxy's built-in genome database checked before any external download

**Decision**: When resolving a reference genome for a Galaxy workflow, first check whether Galaxy's own server already has that genome built in (by a short genome identifier), before attempting any external download from Ensembl or NCBI.

**Context**: Repeated, real failures attempting to download reference genome files directly from an external FTP-style file server into Galaxy, plus an explicit rejection of an earlier, narrower hardcoded species-mapping approach as insufficiently general.

**Alternatives considered**: A hardcoded per-species remapping table (tried first, explicitly rejected as not generalizing to real-world species diversity); always downloading from Ensembl regardless of what Galaxy already has locally (rejected after repeated real download failures against external file servers).

**Pros**: Zero download/upload needed at all when a built-in genome is available — both faster and far more reliable than depending on an external file server's uptime; covers the most commonly-used handful of species with no network fragility at all; falls through gracefully to broader external sources (now spanning all six Ensembl kingdom-specific databases, not just the main vertebrate one) for less common species.

**Cons**: Requires an already-connected Galaxy client to query the built-in genome list, which introduced a real stage-ordering bug (see `docs/KNOWN_ISSUES.md`) — this is a known, unresolved consequence of this decision that must be fixed by reordering the pipeline stages, not by abandoning the decision itself.

**Reason for choosing**: Directly addresses both the demonstrated unreliability of external file-server downloads and the explicit demand for a solution that generalizes beyond a handful of hardcoded test species.

**Future implications**: The stage-ordering fix (connect to Galaxy before attempting genome resolution, not after) is required before this strategy can actually function as designed. **Update, 2026-07-05**: confirmed already fixed — see `docs/KNOWN_ISSUES.md` K-001 (now marked Resolved) for detail on the current, corrected stage order in `galaxy_bridge.py`.

---

## D-012: World 2/3 output is FASTA + metadata only, with Galaxy integration explicitly deferred

**Decision**: For sequence-record (World 2) and protein-record (World 3) accessions, the pipeline currently only produces a FASTA file and metadata — it does not attempt to feed these into Galaxy at all, unlike World 1 (sequencing-run) data.

**Context**: When generalizing the pipeline to support GenBank/RefSeq/UniProt accessions, an explicit scoping question was asked and answered before any code was written.

**Alternatives considered**: Building full Galaxy integration for World 2/3 data simultaneously with the classification/fetching logic (explicitly rejected for this phase, in favor of getting classification and fetching solid first).

**Pros**: Kept the scope of an already-large feature addition manageable; matches the project's established pattern of solidifying one layer before adding the next (see the repeated "solidify Phase 1 first" pattern in `PROJECT_HISTORY.md`).

**Cons**: World 2/3 data currently has no automated downstream path beyond the FASTA file itself — a real, intentional gap, not an oversight.

**Reason for choosing**: Explicitly requested scoping decision: FASTA + species only, no Galaxy yet, with Phase 2 work for this deferred to later.

**Future implications**: This is a legitimate, scoped-out future task, not a bug — submitting World 2/3 sequence/protein FASTA output to Galaxy downstream workflows (today only World 1 runs go to Galaxy) remains a real, undone future idea. Gated the same way as the rest of Galaxy integration: see `PHASE2_BRIEF.md` Task 4, which only starts once beta feedback signals real demand.

---

## D-013 — SUPERSEDED: Custom lightweight Galaxy REST client (`GalaxyClient`) alongside continued references to `bioblend`

**Superseded 2026-07-07**: this decision's premise no longer holds — `galaxy_bridge.py` has been rewritten with no `GalaxyClient` class at all; every Galaxy call now goes through `bioblend.galaxy.GalaxyInstance` directly (see the "Update, 2026-07-05" note below, and `KNOWN_ISSUES.md` K-005/K-028). Kept here as a historical record rather than deleted, since it documents real reasoning that shaped the project at the time — read it as "what we decided and why, before the bioblend rewrite," not as the current architecture.

**Decision**: `galaxy_bridge.py` implements its own minimal Galaxy API client directly using `requests`, rather than relying exclusively on the `bioblend` library, even though `bioblend` is still referenced in the main script's docstring and install instructions.

**Context**: Needing fine-grained control over specific Galaxy operations (history creation, URL-based dataset upload, workflow invocation with specific input mapping) while building and testing the Galaxy integration.

**Alternatives considered**: Using `bioblend` exclusively (this was the original plan in the very first version of the script, and is still mentioned in installation instructions and an earlier connector module).

**Pros of the custom client**: Direct control over exact request shape and error handling; no dependency on `bioblend` tracking every Galaxy API feature needed; easier to debug exactly what request is being sent when something goes wrong.

**Cons**: Means two different approaches to talking to Galaxy currently coexist in the project (the custom client in `galaxy_bridge.py`, and `bioblend` usage referenced elsewhere) — a real, currently-unresolved inconsistency, not a deliberate hybrid design.

**Reason for choosing custom client for new work**: Finer control during active development and debugging of a still-unstable integration.

**Future implications**: This inconsistency should be resolved — either standardize fully on the custom client and remove `bioblend` from install instructions, or migrate the custom client's functionality onto `bioblend` if it turns out to cover everything needed. **Update, 2026-07-05**: resolved, but via the second option, not the first — `galaxy_bridge.py` has since been rewritten with no `GalaxyClient` class at all; every Galaxy call now goes through `bioblend` directly. This decision record's premise (a custom REST client is primary) is now out of date. See `docs/KNOWN_ISSUES.md` K-005 for full detail, including a new gap this surfaced (`bioblend` missing from `requirements.txt`) and a flag that `CLAUDE.md`'s Galaxy-architecture guidance is now stale too — neither fixed here, since it's a substantive rewrite of standing guidance, not a mechanical correction.

---

## D-014: Solo development, with source code kept private during early-stage validation

**Decision**: Do not open-source or share the pipeline's source code during early development and validation; instead, when testing with early reviewers, either run the tool on their behalf or expose it only through a web interface, never handing over the code itself.

**Context**: An explicit stated intent to potentially monetize the tool eventually, combined with going solo without a technical co-founder for the time being.

**Alternatives considered**: Open-sourcing early to build community/credibility (explicitly rejected); bringing in outside collaborators immediately (deferred — no reliable collaborator available yet, preference to go solo for now with help brought in later once the backend is proven).

**Pros**: Preserves optionality around future monetization and intellectual property; avoids a sufficiently skilled outside party trivially replicating the core logic before any real validation or product traction exists.

**Cons**: Slower initial validation feedback loop, since testers cannot inspect or modify the code themselves; places the full engineering burden on one person for longer.

**Reason for choosing**: Directly stated business reasoning: build a basic working model first, validate it, and only later decide on disclosure/licensing/IP strategy from a position of having something proven, rather than giving that away for free upfront.

**Future implications**: Any future testing or demo process must continue to use the "run it on their behalf" or "web interface only" patterns described in `PROJECT_HISTORY.md`, not direct code sharing, unless a deliberate new decision is made to change this.

---

## D-015: Transition to Web App (FastAPI Backend + SQLite) called NUCLEVA

**Decision**: Re-architect the pipeline into a modular web application backend under the name **NUCLEVA**, featuring a multi-user database (SQLite for development) and authentication.

**Context**: Moving the standalone scripts to a production-grade multi-user web application backend to prepare for commercialization.

**Alternatives considered**: Building a simple desktop GUI using Streamlit (Streamlit dashboard was built but rejected for final deployment due to lack of standard multi-user security, user accounts, and granular API rate-limiting control).

**Pros**: Provides standard REST API, structured JWT user sessions, user data isolation, and a central server codebase that can run on a cloud provider.

**Cons**: Greater architectural complexity, requiring schema definitions, routing, and Pydantic request/response validation.

**Reason for choosing**: Robust, industry-standard choice for scalable web applications that allows setting account tiers, restricting usage limits, and safely protecting API keys.

---

## D-016: Explicit Disclaimer of Sequence Data Ownership in Terms of Service

**Decision**: Draft a clear Terms of Service (ToS) policy that explicitly states NUCLEVA does not own, claim copyright over, or license the underlying biological sequence data retrieved from public databases (NCBI/ENA/DDBJ/UniProt), while asserting copyright over NUCLEVA's software code.

**Context**: Clarifying copyright scope to prevent any legal confusion between NUCLEVA's proprietary software code (protected by copyright: *© 2026 Eesha Joshi. All rights reserved.*) and the retrieved scientific sequence data (which belongs to the public domain or is distributed under source-specific open licenses like CC BY 4.0).

**Alternatives considered**: Silent reliance on general copyright law (rejected — too ambiguous for bioinformatic tools where proprietary code and open data are deeply interwoven; explicit terms are necessary before commercial launch).

**Pros**: Protects NUCLEVA from IP liability; ensures users understand their own compliance duties when reusing retrieved sequence data (e.g., attribution requirements for UniProt).

**Cons**: Adds legal compliance overhead.

**Reason for choosing**: Best practice for commercial biotech SaaS systems operating on top of public datasets.

---

## D-017: Job fetch execution via FastAPI `BackgroundTasks` + `ThreadPoolExecutor`, not a dedicated task queue

**Decision**: Execute a submitted job's real database-fetch step (Task 1 Stage 3) using FastAPI's built-in `BackgroundTasks`, calling a plain synchronous function (`run_job()`) that internally uses a `ThreadPoolExecutor` — the exact same 15-worker concurrency pattern `ena_pipeline.py`'s own `fetch_all()` already uses for the CLI — rather than introducing a dedicated task-queue system like Celery or RQ.

**Context**: `PHASE0_BRIEF.md` Task 1 requirement #2 explicitly named `BackgroundTasks` for MVP as "simplest, adequate for beta-scale concurrency," with `run_in_executor` as an alternative, and asked for the choice to be justified. The reused fetch logic (`requests` + `ThreadPoolExecutor`) is synchronous, blocking I/O, which cannot run directly inside an `async def` FastAPI route without blocking the event loop for every other request.

**Alternatives considered**: A dedicated task queue (Celery with a Redis/RabbitMQ broker, or RQ) — the standard production pattern for background job processing. Rejected for this stage: it requires standing up and operating an entirely separate broker service and worker process, adds a real deployment dependency before Task 3's hosting platform is even chosen, and the project is explicitly at beta/MVP scale (a handful of simultaneous testers, per `PHASE0_BRIEF.md`'s beta acceptance criteria — "survives at least 2 simultaneous test submissions"), not production scale where a queue's durability/retry/multi-worker guarantees would earn their operational cost. `asyncio`-native async HTTP (e.g. `httpx` in async mode) was also considered and rejected for the same reason already established in D-001 and reaffirmed in `CLAUDE.md`: added complexity the non-CS-background project owner cannot debug themselves, without a clear corresponding benefit at this scale.

**Pros**: Zero new infrastructure — no broker, no separate worker process to deploy, monitor, or keep alive; reuses `ena_pipeline.py`'s already-tested `ThreadPoolExecutor` fetch pattern verbatim instead of inventing new concurrency logic for the web app; the whole job-execution path lives in one Python process, which is straightforward to reason about and debug for a non-CS-background owner.

**Cons**: `BackgroundTasks` has no built-in retry, persistence across server restarts, or multi-process work distribution — if the server process dies mid-job, that job is simply stuck (though it would show as `"running"` indefinitely, which is at least visibly wrong rather than silently wrong). Does not horizontally scale beyond one process without further work (see D-018's single-process constraint, which compounds with this same limitation).

**Reason for choosing**: Directly matches the brief's own explicit MVP guidance, avoids taking on new infrastructure before Task 3 (deployment) even exists, and reuses proven, already-tested code rather than introducing a second concurrency model into the codebase.

**Future implications**: If usage grows past beta scale — many simultaneous large jobs, need for job retry after a crash, or horizontal scaling across multiple server processes — this should be revisited in favor of a real task queue. Do not treat `BackgroundTasks` as a permanent architecture; it's an explicit, scale-appropriate choice for this stage, not an oversight.

**Related decision — why DB writes are single-threaded despite concurrent fetching**: within `run_job()`, worker threads (the `ThreadPoolExecutor`) only perform the network fetch itself and return a plain result; every database write happens back on the one background-task thread that owns the SQLAlchemy session, processed one at a time via `as_completed()` as each future finishes. This is not a stylistic preference — SQLAlchemy `Session` objects are documented as unsafe for concurrent use from multiple threads, so this split (concurrent I/O, serial persistence) is a correctness requirement, not an optimization choice.

---

## D-018: Sliding-window rate limiter over a semaphore, with an explicit single-process assumption

**Decision**: Enforce NCBI's Entrez rate limit using a custom sliding-window rate limiter (`SlidingWindowRateLimiter` in `rate_limiter.py`) that tracks actual call timestamps and blocks until sending one more call would stay within N calls per trailing 1-second window — replacing the prior `threading.Semaphore(MAX_WORKERS_ENTREZ)`, which only capped concurrency, not an actual rate.

**Context**: `PHASE0_BRIEF.md` Task 1 requirement #7 required a rate limiter that concurrent jobs from multiple users "can't collectively exceed," built proactively rather than "as a retrofit after a block happens in production." A semaphore of size 3 (or 10) only approximates "N requests/sec" if every request happens to take roughly one second — it does not literally enforce a rate, and NCBI's own documented limit is phrased as a rate (requests per second), not a concurrency cap.

**Alternatives considered**: Keeping the existing `threading.Semaphore` approach and just increasing its limit to 10 when an API key is present (rejected — fixes the hardcoded-3 bug alone but still doesn't literally enforce "N per second," only "N concurrently in flight," which under-throttles if individual requests happen to return faster than one second apiece). A token-bucket algorithm (allows short bursts up to a capacity, then throttles to a steady rate) was also considered — a common, well-established rate-limiting pattern — but rejected in favor of the sliding-window approach because it more literally and directly matches how NCBI's own documentation phrases the limit ("no more than N requests per second"), with no burst allowance to reason about or misconfigure.

**Pros**: Directly and provably enforces "no more than N calls in any trailing 1-second window" — verified with a standalone test (12 calls at a configured 5/sec limit took ~2.0 seconds wall-clock, not instant). Simple, dependency-free implementation (a lock and a deque of timestamps, no external service). Because it lives inside `ena_pipeline.py`'s `fetch_one_world2()` — the single function both the CLI and, via `fetch_one_routed()`, the Nucleva web app call — one shared instance is automatically global across every accession, job, and user within one running process, with no additional wiring required in the web app.

**Cons**: A plain in-memory Python object provides no coordination across separate OS processes — see `docs/KNOWN_ISSUES.md` K-015 for the two concrete cases this affects (the CLI's own `ProcessPoolExecutor` multi-file mode, and any future multi-worker web app deployment). This is an accepted, explicitly documented limitation, not an oversight.

**Reason for choosing**: The web app currently runs, and is expected to continue running for the beta, as exactly one `uvicorn` process — no deployment configuration exists yet (Task 3 hasn't started), and nothing in the current architecture requires more than one process at beta scale (a handful of simultaneous testers). A single in-memory limiter is the simplest correct solution for that reality; building cross-process coordination (e.g. a Redis-backed limiter) now would be solving a scaling problem that doesn't exist yet, at the cost of a new infrastructure dependency before one is needed.

**Future implications**: This creates a **hard, explicit constraint on Task 3's deployment step**: the hosted app's start command must run exactly one worker process (no `--workers N>1`), or this rate limiter silently stops being global and NCBI's real rate limit could be exceeded again exactly as before this fix. If horizontal scaling is ever needed, `entrez_rate_limiter` must move to shared external state (e.g. Redis) — do not assume the current in-memory implementation is safe to keep unmodified if a multi-worker or multi-instance deployment is ever introduced.

---

## D-019: Trial-run accounting via atomic reserve-then-refund, not a simple gate

**Decision**: A trial run is reserved atomically (one conditional `UPDATE users SET trial_runs_used = trial_runs_used + 1 WHERE id = :id AND trial_runs_used < trial_run_limit`) immediately before a job's fetch step starts. If the fetch step then crashes due to an internal error, the reservation is refunded (a symmetric conditional decrement). If the fetch step genuinely completes — `completed`, `partial`, or `failed`-because-nothing-was-found — the reservation stays consumed, even though the outcome is disappointing for the user. If fetching succeeds but a *later* step (output generation) crashes, the reservation also stays consumed.

**Context**: Two requirements in tension: PHASE0_BRIEF Task 1 requirement #4 (the limit must be enforced against the real fetch step and can't be bypassed via retries), and an explicit product requirement raised during Stage 4 planning — a crash caused by the project's own bug should not cost the user one of their limited trial runs. A naive design satisfies one at the expense of the other: checking-and-incrementing only *after* a job finishes can't prevent two near-simultaneous submissions from both slipping through while the count is still low (violates requirement #4); checking-and-incrementing only *before* fetching starts, as a permanent gate, cannot later distinguish "genuinely completed" from "crashed" (violates the fairness requirement), because by the time that distinction is known, a simple gate has no mechanism to undo itself.

**Alternatives considered**: Increment only on successful completion, checked via a plain read beforehand (rejected — the read-then-write gap allows two concurrent submissions to both pass the check before either increments, exceeding the limit). Increment before fetching and never refund, accepting that crashes cost the user a trial run (rejected — explicitly ruled out during Stage 4 planning as unfair to the user for a bug on the project's own side). A separate "reserved but not yet confirmed" status column instead of directly mutating `trial_runs_used` twice (considered — functionally equivalent but adds a third state to track for no added correctness benefit over a straightforward increment/decrement pair).

**Pros**: Satisfies both requirements simultaneously. The atomicity (a single conditional `UPDATE`, not a Python-side read-then-write) is enforced by the database itself, so it's correct even under concurrent job submissions from the same user, without needing an explicit application-level lock. The refund-on-crash-only-during-fetch rule is a single, simple line to reason about: "was real external API cost already incurred by the time this failed?"

**Cons**: Two separate SQL statements per job in the worst case (reserve, then possibly refund) instead of one; a job that fails during output generation after a successful fetch still "costs" the user a trial run despite them never receiving usable output — an edge case explicitly discussed and accepted (see Context) rather than silently decided.

**Reason for choosing**: The only design that correctly satisfies "can't be bypassed by concurrent submissions" and "a bug on our side shouldn't cost the user a trial run" at the same time, using only primitives already available (SQLite's own transactional guarantees), with no new infrastructure.

**Future implications**: Any future step added to the job pipeline between "fetch succeeds" and "user can download results" inherits the same non-refundable treatment as output generation does today — real external cost was already spent by that point. If a future change moves real external API calls to happen *after* some other step currently considered "free," this reservation point must move with it.

---

## D-020: Per-user `trial_run_limit`, snapshotted at signup, instead of a single global constant

**Decision**: `User.trial_run_limit` is a column on each user's own row, set once at signup time from `config.TRIAL_RUN_LIMIT` (the default for *new* signups), rather than every trial-limit check reading a single global constant live.

**Context**: An explicit, planned product decision: the project owner intends to lower the trial limit for the general public once beta feedback comes in (e.g. from 5 to 3), but wants their first 5-10 invited beta testers permanently grandfathered at the original higher limit (5), even after the default changes for everyone who signs up afterward.

**Alternatives considered**: A single global config constant read live on every check (rejected — this is exactly what can't support grandfathering: lowering it would retroactively affect every existing account, including already-invited beta testers). A separate allowlist/override table mapping specific user IDs to a custom limit (considered — more flexible, e.g. supports changing an individual user's limit after the fact without a new signup, but adds a second mechanism and a lookup join for a need that isn't there yet; per-row snapshotting alone fully satisfies the stated requirement with no extra moving parts).

**Pros**: Grandfathering falls out automatically from normal signup — no manual per-user admin action needed for testers who sign up while the config default is still the higher number. Simple to reason about: one column, one default, applied once.

**Cons**: Doesn't support retroactively changing an already-created user's limit without a direct database edit (no admin endpoint exists for this) — an accepted gap, not built since nothing has asked for it yet. Requires the project owner to remember to actually lower `config.json`'s `trial_run_limit` value *after* the last invited beta tester has signed up, before opening signups more broadly — the code has no notion of "who counts as a beta tester," so this one step is an operational responsibility, not something automatable from what's been asked for.

**Reason for choosing**: Directly and minimally satisfies the stated grandfathering requirement using a pattern already established elsewhere in this codebase (config-driven defaults, e.g. `ACCESS_TOKEN_EXPIRE_MINUTES`), without introducing a new admin/override subsystem for a need that hasn't materialized yet.

**Future implications**: If individual per-user overrides are ever needed (e.g. "give this one tester 10 runs as a thank-you," independent of when they signed up), that's a distinct, larger feature (an admin override mechanism) — not automatically covered by this decision, and would need its own design.

---

## D-021: RefSeq protein accessions get their own World 4 fetch path (`db=protein`), rather than being merged into World 2

**Decision**: `NP_`/`XP_`/`YP_`/`WP_`/`AP_` (RefSeq protein) accessions are classified as a new type, `'refseq_protein'`, routed through a new `fetch_one_refseq_protein()` querying NCBI Entrez `db=protein` — not folded into the existing `'refseq'` type (World 2, `db=nuccore`).

**Context**: Phase 1 Task 2 coverage testing found these 5 prefixes were previously lumped into `'refseq'` and always routed to `db=nuccore`, which cannot resolve a protein accession — every one silently came back `NOT_FOUND` regardless of validity, confirmed live for all 5 prefixes against the correct database. A fix was needed; the question was where the fixed logic should live.

**Alternatives considered**: Keep `record_type = 'refseq'` for both nucleotide and protein prefixes, and branch on prefix *inside* `fetch_one_world2()` to pick `db=nuccore` vs `db=protein` (rejected — this recreates the exact ambiguity that caused the bug: one type name silently meaning two different databases depending on hidden prefix logic, discoverable only by reading the function body). Merge these into World 3 (`uniprot_protein`) since both are "protein data" (rejected — `CLAUDE.md` and the existing codebase define World 3 specifically as UniProt; RefSeq protein is a different database with a different API shape (NCBI Entrez esummary/efetch vs UniProt REST), so merging would make `WORLD_3_TYPES`/`fetch_one_world3()` internally inconsistent the same way the original bug was).

**Pros**: `record_type` stays an unambiguous 1:1 mapping to "which fetch function, which database" — the property that was violated before. Follows an extensibility pattern this project had already pre-committed to in `CLAUDE.md` ("Per-world fetch functions follow the pattern `fetch_one_world2`, `fetch_one_world3`... If a World 4 is ever added, continue this naming pattern — `fetch_one_world4`"), so this isn't a new precedent, just the first use of one already anticipated. `query_entrez_protein()`/`fetch_one_refseq_protein()` mirror the existing nucleotide functions almost line-for-line, keeping the diff small and easy to review against the known-working original.

**Cons**: One more type name and fetch function to keep in sync across `WORLD_*_TYPES`, `fetch_one_routed()`, and `save_results()`'s `record_world_mask` — a fourth place classification changes must be threaded through instead of three. Slight naming asymmetry: "World 4" sits conceptually inside what a user would still think of as "RefSeq," so the 1/2/3/4 numbering doesn't map cleanly onto "which database" for a reader unfamiliar with the history.

**Reason for choosing**: The property that broke last time (one type name, one meaning) is worth protecting even at the cost of a slightly less intuitive "World 4" label, and the naming convention was already pre-approved for exactly this situation.

**Future implications**: If another NCBI Entrez sub-database needs its own routing in the future (e.g. `db=genome` for something not covered by nuccore/protein/assembly), the precedent here is: give it its own type and its own `fetch_one_worldN()`, don't overload an existing type's meaning.

---

## D-022: Genome assembly accessions (`GCA_`/`GCF_`) are metadata-only — never fetch sequence content

**Decision**: `fetch_one_assembly()` returns organism, species-match, assembly status, and the official NCBI FTP path for a `GCA_`/`GCF_` accession — and deliberately never attempts to fetch or download actual sequence/genome content.

**Context**: These accessions were also misrouted to `fetch_one_world2()`/`db=nuccore` (same bug class as D-021), but confirmed live that this isn't fixable the same way: NCBI's `efetch` explicitly rejects `rettype=fasta` for `db=assembly` ("Database: assembly - is not supported for rettype=fasta"). An assembly accession has no single fetchable sequence — it refers to a whole genome package (multi-hundred-MB to multi-GB, many files), not one record.

**Alternatives considered**: Download the full genome package from the FTP path and extract/embed sequence data the same way World 2/3/4 do (rejected outright — directly contradicts this project's own established rule, `CLAUDE.md` Performance Expectations: "Never attempt to download these to the user's local machine by default," a lesson already learned the hard way via repeated Ensembl FTP failures during Phase 2 development, see `PROJECT_HISTORY.md`). Mark assembly accessions as permanently unsupported / always `NOT_FOUND` with a clear error message instead of building any fetch path (considered — simpler, but throws away real, easily obtainable metadata and species-verification value for no benefit, when the FTP path alone is useful to a researcher).

**Pros**: Consistent with the project's one hard-won rule about large files. Still gives the user genuine value — confirmed species match and a direct FTP link — without the risk, cost, or latency of a multi-GB download inside a web request. `ftp_path` is close to free to add (one new column, one new field) and directly actionable for a researcher who wants the genome themselves or plans to feed it to Galaxy.

**Cons**: Assembly rows are shaped differently from every other World 2/3/4 row (no `fasta_preview` content, no `_fasta_full` key at all, one extra `ftp_path` field) — this heterogeneity was the direct cause of a real crash found and fixed during this same work (`format_fasta_record()` choking on a pandas `NaN` where a row simply lacks a key other rows have). Any future code that assumes every "Sequence Records" row has FASTA content needs to be aware assembly rows are the exception.

**Reason for choosing**: The no-bulk-download rule is a settled, hard-won project principle, not open for reconsideration on this pass — metadata-only is the only option consistent with it that still returns real, useful information.

**Future implications**: Any future accession type whose real data is "too large to fetch directly" (e.g. a hypothetical future WGS master record, or a future Ensembl/UCSC integration) should default to this same metadata-plus-FTP-path shape rather than attempting a direct download, and should explicitly set `_fasta_full` absent (not empty string) so it's excluded from FASTA output — and any code touching `ok_world2`/FASTA-writing should assume rows may not all have the same key set.

---

## D-023: Config-driven invite-code gate on signup, not a full email-verification service

**Decision**: Signup requires a valid `invite_code` only when `config.INVITE_CODES` (loaded from `nucleva/config.json`) is non-empty; an empty set (the default in a fresh checkout) leaves signup open exactly as before. A nullable, unique `invite_code` column on `User` enforces single-use — reusing a code raises an `IntegrityError`, returned to the client as `400`.

**Context**: `docs/KNOWN_ISSUES.md` K-022 found the trial-run limit was meaningless in practice: signup returned its own verification token in the response body (self-verify with no inbox needed), and email-format validation doesn't bound distinct real users — anyone could create unlimited 5-run accounts. The beta's actual pool is a handful of hand-invited testers (`PHASE1_BRIEF.md`, "Launching to real testers"), not the general public, so the fix needed for *this stage* of the project is narrower than standing up a production email service.

**Alternatives considered**: Wire a real SMTP/transactional-email sender and stop returning the token (rejected for now — solves the general-public case, which isn't the beta's actual shape; more infrastructure than the current problem requires; logged as a deliberate follow-up in K-022, not forgotten). Rate-limit signups by IP address (rejected — doesn't stop a determined user with rotating IPs or a residential proxy, and the actual bound needed is "did I invite this specific person," not "how fast are they signing up"). A single shared password/code for everyone with no per-signup tracking (rejected — gives no single-use accounting, so one leaked code still means unlimited accounts).

**Pros**: Closes the actual hole this pass targets (unbounded account creation) with a minimal, reviewable change. Config-driven and backward-compatible — a fresh checkout and the automated test suite never see the gate active by default, so no existing test needed to change. Single-use enforcement is a database constraint (the `UNIQUE` column), not application-level bookkeeping that could race under concurrent signups — the same "let the database enforce it" philosophy already used for trial-run reservation (D-019).

**Cons**: Does not, on its own, fix the token-in-response-body issue — the other half of K-022, still open. If the gate is ever left unconfigured (`invite_codes: []`) in a real deployment, the original unlimited-accounts bypass returns in full; the gate is a control you must remember to turn on, not a structural fix to the underlying leak. Requires hand-managing a list of codes in `config.json` rather than a self-service flow — doesn't scale past a hand-invited beta. Adding a column to an existing SQLAlchemy model requires deleting and recreating the local dev SQLite database (`Base.metadata.create_all` does not `ALTER` existing tables) — a one-time inconvenience for local development, no impact on a fresh Postgres deploy (Task 3).

**Reason for choosing**: Matches the project's actual current shape — a 5-10 person, hand-invited beta, not open public signup — with the least new infrastructure, while leaving a clear, already-documented path (K-022) to the fuller fix once/if signup ever opens beyond invited testers.

**Future implications**: Before signup is ever opened to the general public, K-022's remaining half must be completed first: stop returning the verification token in the signup response, and add a `DEV_MODE` config flag so the token-printing convenience is structurally impossible to leave active in a real deployment. The invite-code gate alone is not sufficient for open signup — it only holds as long as someone remembers to keep `invite_codes` populated.

**Update, 2026-07-08**: the remaining half described above is now done. `config.DEV_MODE` (default `False`) gates whether `SignupResponse.verification_link` is populated at all — a real deployment that never sets `dev_mode: true` gets no token in the response, full stop, regardless of whether `invite_codes` happens to be populated. The server-side `print()` of the token is deliberately left unconditional (not gated by `DEV_MODE`), since that's the only way a beta operator can currently relay a verification link to a real tester without a live SMTP integration — console/log access is operator-only, not the remote-client attack surface this fix closes. See `docs/KNOWN_ISSUES.md` K-022 for the full before/after and verification detail.

---

## OPEN — not yet decided: how should Study/BioProject accessions that expand to very large row counts be handled?

**Status**: Explicitly unresolved. Do not treat this as settled — flagging it so it isn't silently forgotten.

**The question**: Fix 1 (see `docs/KNOWN_ISSUES.md` K-017) made `SRP`/`ERP`/`DRP` (SRA Study) accessions classify correctly and route through the existing multi-row-expansion mechanism `fetch_one()` already uses for BioProject accessions. Live-verified during that fix: a single real Study accession (`SRP000032`) expanded to **3,273 real run rows** from one row in the input file. BioProject accessions can be larger still — the README's own example cites a real BioProject with 39,394 runs. Neither this project's UI/output design nor its trial-limit accounting has ever been evaluated against a single accession producing thousands of output rows:
- The per-job trial-run reservation (`DECISIONS.md` D-019) counts one reservation per `Job`, not per row produced — is that still the intended behavior when one accession in that job explodes into thousands of rows, effectively giving one trial run "for free" relative to a job with the same accession count but no Study/BioProject expansion?
- Is a 39,394-row single-sheet Excel output (the "All Results" sheet) actually usable, or does it need pagination/summarization/truncation with a clear "N more rows, see X" notice above some threshold?
- Should there be a warning to the user *before* submission when a file contains a Study/BioProject accession, similar to the planned multi-file-submission warning (`docs/KNOWN_ISSUES.md` K-016)?

**Why this isn't resolved yet**: Out of scope for the accession-classification coverage fixes (Fix 1/Fix 2) this session — those were about correctness (does the accession resolve at all, in the right database), not about output/UX design at scale. Nothing in `PHASE0_BRIEF.md` or `PHASE1_BRIEF.md` has asked for this to be addressed yet, and it hasn't come up in real usage (no real user has submitted a Study/BioProject accession through the web app yet — the 3,273-row test above was a one-off live verification, immediately cleaned up afterward).

**Possible directions, not yet chosen between**: cap/paginate large single-accession expansions in the output; surface a pre-submission warning; charge trial-run cost proportional to rows produced rather than per-job; or decide the current per-job behavior is fine as-is and this is a non-issue until real usage says otherwise.

---

## Cross-References
- [`PROJECT_HISTORY.md`](PROJECT_HISTORY.md) — full narrative context for every decision above
- [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md) — open issues stemming from some of these decisions (notably D-008, D-011, D-013, D-018, D-020, D-021, D-022, D-023)
- [`TERMS_OF_SERVICE.md`](TERMS_OF_SERVICE.md) — terms document embodying D-016
- [`COMPLIANCE_REVIEW.md`](COMPLIANCE_REVIEW.md) — terms of use analysis of underlying data sources

