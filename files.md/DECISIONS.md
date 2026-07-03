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

**Future implications**: The stage-ordering fix (connect to Galaxy before attempting genome resolution, not after) is required before this strategy can actually function as designed — this is the single most important open technical task. See `TODO.md`.

---

## D-012: World 2/3 output is FASTA + metadata only, with Galaxy integration explicitly deferred

**Decision**: For sequence-record (World 2) and protein-record (World 3) accessions, the pipeline currently only produces a FASTA file and metadata — it does not attempt to feed these into Galaxy at all, unlike World 1 (sequencing-run) data.

**Context**: When generalizing the pipeline to support GenBank/RefSeq/UniProt accessions, an explicit scoping question was asked and answered before any code was written.

**Alternatives considered**: Building full Galaxy integration for World 2/3 data simultaneously with the classification/fetching logic (explicitly rejected for this phase, in favor of getting classification and fetching solid first).

**Pros**: Kept the scope of an already-large feature addition manageable; matches the project's established pattern of solidifying one layer before adding the next (see the repeated "solidify Phase 1 first" pattern in `PROJECT_HISTORY.md`).

**Cons**: World 2/3 data currently has no automated downstream path beyond the FASTA file itself — a real, intentional gap, not an oversight.

**Reason for choosing**: Explicitly requested scoping decision: FASTA + species only, no Galaxy yet, with Phase 2 work for this deferred to later.

**Future implications**: This is a legitimate, scoped-out future task, not a bug — see `TODO.md` for "World 2/3 → Galaxy integration" as a future idea.

---

## D-013: Custom lightweight Galaxy REST client (`GalaxyClient`) alongside continued references to `bioblend`

**Decision**: `galaxy_bridge.py` implements its own minimal Galaxy API client directly using `requests`, rather than relying exclusively on the `bioblend` library, even though `bioblend` is still referenced in the main script's docstring and install instructions.

**Context**: Needing fine-grained control over specific Galaxy operations (history creation, URL-based dataset upload, workflow invocation with specific input mapping) while building and testing the Galaxy integration.

**Alternatives considered**: Using `bioblend` exclusively (this was the original plan in the very first version of the script, and is still mentioned in installation instructions and an earlier connector module).

**Pros of the custom client**: Direct control over exact request shape and error handling; no dependency on `bioblend` tracking every Galaxy API feature needed; easier to debug exactly what request is being sent when something goes wrong.

**Cons**: Means two different approaches to talking to Galaxy currently coexist in the project (the custom client in `galaxy_bridge.py`, and `bioblend` usage referenced elsewhere) — a real, currently-unresolved inconsistency, not a deliberate hybrid design.

**Reason for choosing custom client for new work**: Finer control during active development and debugging of a still-unstable integration.

**Future implications**: This inconsistency should be resolved — either standardize fully on the custom client and remove `bioblend` from install instructions, or migrate the custom client's functionality onto `bioblend` if it turns out to cover everything needed. See `docs/KNOWN_ISSUES.md` and `TODO.md`.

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

## Cross-References
- [`PROJECT_HISTORY.md`](PROJECT_HISTORY.md) — full narrative context for every decision above
- [`ARCHITECTURE.md`](ARCHITECTURE.md) — how these decisions manifest in the current system design
- [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md) — open issues stemming from some of these decisions (notably D-008, D-011, D-013)
- [`TODO.md`](TODO.md) — future work items referenced above
- [`TERMS_OF_SERVICE.md`](TERMS_OF_SERVICE.md) — terms document embodying D-016
- [`COMPLIANCE_REVIEW.md`](COMPLIANCE_REVIEW.md) — terms of use analysis of underlying data sources

