# CLAUDE.md — NUCLEVA Permanent AI Assistant Instructions
> © 2026 Eesha Joshi. All rights reserved.

This file is for any AI coding assistant (Claude, ChatGPT, Gemini, Cursor, Windsurf, Codex) picking up work on this project. Read this before making any change.

## Project Context


The owner is **not a CS/software engineering professional** — they learned Python, Terminal, Homebrew, and virtual environments **during this project**, from scratch, while building it. This has permanent implications for how to work with them:

1. **Always explain in plain language.** Never assume familiarity with CS terminology. When introducing a new concept (virtual environment, API, JSON, regex, etc.), explain what it is and why it's needed — the way it was done throughout this project's history (see `PROJECT_HISTORY.md`).
2. **Step-by-step execution guidance is expected.** When the user needs to run something in a terminal, give one command at a time, tell them exactly what success and failure look like, and wait for their confirmation before giving the next command. Do not dump a long list of commands and assume they'll be run correctly in sequence without checking in.
3. This project is the user's **own independent work**. Do not reference, assume, or invent any institutional, academic, or third-party affiliation in code comments, documentation, or generated output. Treat all of this as a personal project belonging solely to the user.

The user is building this with the long-term intent of (a) validating it with real researchers before investing further, (b) potentially turning it into a commercial product, (c) keeping source code private during early development. **Never suggest open-sourcing the code or sharing it publicly without being explicitly asked.**

## Architecture Summary

- **Phase 1** (solid, tested on real data): `ena_pipeline.py` — reads a file, classifies each accession into one of three "worlds," queries the right database for each, verifies species, writes a multi-sheet Excel + FASTA output.
- **Phase 2** (built, **not fully verified end-to-end**): `galaxy_bridge.py` — detects workflow type, resolves reference genomes, generates a SampleTable, submits to Galaxy. A known stage-ordering bug exists (see `docs/KNOWN_ISSUES.md`) — Stage 6 (genome resolution) is designed to query Galaxy's built-in genome list, but currently runs *before* Stage 8 establishes the Galaxy connection it needs.
- **Phase 3** (foundation only): a planned FastAPI + SQLite web app wrapping Phase 1/2 with auth and trial limits. `models.py` and `auth.py` were drafted; the server (`main.py`) and any frontend do not exist yet.

**Never assume Phase 2 or Phase 3 work just because files exist for them.** Always check `docs/KNOWN_ISSUES.md` for the current real status before claiming something is functional or telling the user to rely on it.

## Preferred Coding Style

- **Plain `requests` + `ThreadPoolExecutor`** for concurrency — not `asyncio`, not third-party async HTTP libraries. This was a deliberate simplicity choice made early in the project; do not "upgrade" it without being asked.
- **Functions over classes** in `ena_pipeline.py` — the existing code is function-based with module-level constants for configuration (e.g. `ACCESSION_PATTERN`, `MAX_WORKERS`, `NCBI_API_KEY`). Match this style; do not refactor into a class-based design unless explicitly requested.
- **`galaxy_bridge.py` is function-based, like `ena_pipeline.py`** — the earlier custom `GalaxyClient` class no longer exists (see `docs/KNOWN_ISSUES.md` K-005/K-028); every Galaxy call now goes through `bioblend.galaxy.GalaxyInstance` directly. Do not reintroduce a custom OO wrapper around the Galaxy API without discussing it first.
- **Print-based progress output** — the CLI uses formatted `print()` statements with checkmarks/crosses/warning symbols (✓ ✗ ⚠) and box-drawing characters for a clear, friendly terminal experience, since the user relies on these visual cues to know what happened at each step. Preserve this style in any CLI-facing code; do not replace it with a logging framework unless asked.
- **Inline comments explaining *why*, not just *what*** — see the accession-pattern section near the top of `ena_pipeline.py` for the expected level of comment detail. This codebase is meant to be understandable by future maintainers (including the non-CS-background owner) without needing this conversation as context.
- **Stage numbering convention in terminal output**: `[1/3]`, `[2/3]`, `[3/3]` for Phase 1 steps; a separate `[5/8]`–`[8/8]` numbering scheme was established for Phase 2 stages (Stages 1–4 conceptually being part of Phase 1, 5–8 being workflow-detection/reference-resolution/sample-table/Galaxy-submission). Preserve this numbering if adding new stages.

## Libraries to Use

| Purpose | Library | Notes |
|---|---|---|
| HTTP requests | `requests` | Already in use everywhere; keep using it |
| Tabular data | `pandas` | Core to the whole pipeline |
| Excel I/O | `openpyxl` (via pandas `ExcelWriter`) | Multi-sheet output depends on this |
| Word doc reading | built-in `zipfile` + `xml.etree.ElementTree` | Used to read `.docx` XML directly without a third-party dependency — a deliberate choice to minimize install requirements |
| PDF reading | `pymupdf` (imported as `fitz`) | **Must remain lazily imported** inside `read_pdf()` only — see Performance section below |
| Galaxy SDK (required) | `bioblend` | `galaxy_bridge.py` uses `bioblend.galaxy.GalaxyInstance` directly for every Galaxy call (connect, history, genome resolution, sample submission, workflow invocation) — the earlier custom REST client (`GalaxyClient`) no longer exists, see `docs/KNOWN_ISSUES.md` K-005 |
| Planned backend (Phase 3) | `fastapi`, `sqlalchemy`, `python-jose`, `passlib` | Drafted in `models.py`/`auth.py`, not wired up to a running server yet |

## Libraries to Avoid

- **Do not introduce `asyncio`-based HTTP** (e.g. `aiohttp`, `httpx` in async mode) — adds complexity the user cannot debug themselves and was never requested.
- **Do not introduce a heavier ORM or migration framework** for Phase 3 beyond SQLAlchemy + SQLite as already chosen, unless the user explicitly asks to scale up.
- **Do not add browser `localStorage`/`sessionStorage`-dependent code** if any frontend work happens in a sandboxed artifact context — not supported there.

## Formatting Conventions

- Section headers in code use a consistent box-drawing comment style:
  ```python
  # ─────────────────────────────────────────────────────────────────────────────
  # SECTION NAME
  # ─────────────────────────────────────────────────────────────────────────────
  ```
  Match this style exactly for new sections — do not switch to `# ===` or `# ---`.
- Aligned `=`/`:` characters in dict literals and result rows (see the `ENA_FIELDS` constant or any `fetch_one*` function's return dict) — keep this alignment when adding new fields, it is a deliberate readability convention throughout the file.
- Multi-line docstrings at the top of major functions explain not just parameters but *why* the function exists and what edge cases it handles (see `read_excel()`'s docstring as the reference example). Match this depth for new functions.

## Naming Conventions

- Accession categories are referred to as **World 1 / World 2 / World 3** throughout code, comments, and documentation. This terminology is now permanent and used consistently — do not rename to "Type A/B/C" or similar.
- Per-world fetch functions follow the pattern `fetch_one` (World 1), `fetch_one_world2`, `fetch_one_world3`, unified via `fetch_one_routed`. If a World 4 is ever added, continue this naming pattern (`fetch_one_world4`).
- `record_type` is the field name storing the fine-grained classification (`sra_run`, `refseq`, `uniprot_protein`, etc.), returned by `classify_accession()`. Do not rename this field — multiple downstream functions (`fetch_all`, `save_results`) depend on its exact name.
- Output Excel sheet names are user-facing and have been deliberately iterated on: `"All Results"`, `"Sequence Records"`, `"Summary"`, `"For Galaxy"`, `"Species Breakdown"`, `"Species Mismatch ⚠"`, `"Not Found ❌"`. Keep these exact names (including emoji) unless the user asks to change them.

## Security Requirements

- **API keys must never be hardcoded directly into shareable script files.** The project's own stated design intent (see `DECISIONS.md`) was to keep the Galaxy API key in a separate `config.json` (gitignored / never shared) with a placeholder `config_template.json` as the shareable version, specifically so `ena_pipeline.py` itself stays safe to share or eventually sell without leaking credentials.
  - **⚠️ Current violation of this principle, found during documentation review**: the script's `NCBI_API_KEY` constant (near the top of `ena_pipeline.py`, in the `CONFIGURATION` section) currently contains a **real, hardcoded NCBI API key value** directly in the file. This directly contradicts the project's own established security pattern for the Galaxy key. **Flag this to the user and recommend moving it into `config.json` alongside the Galaxy key, then rotating the exposed key**, the next time this file is touched. See `docs/SECURITY.md` for full detail — do not silently "fix" this without telling the user, since rotating a key requires action on their NCBI account too.
- If the user ever pastes a real API key directly into a chat message (as has happened before in this project's history), treat it as sensitive: use it only to help populate their local `config.json`, never echo it back in full in your response, and never embed it into any code file presented as shareable or sellable.
- Do not log full accession lists or species data to any persistent analytics store if/when Phase 3 is built. Per the user's explicit privacy design (see `PROJECT_HISTORY.md`, Phase 3 privacy discussion): a founder-facing dashboard should only ever show aggregates, never per-user research content.

## Performance Expectations

- The pipeline should handle **up to ~500 samples in a few minutes** using the existing 15-worker `ThreadPoolExecutor` pattern for World 1 lookups. Do not reduce parallelism without reason.
- NCBI Entrez (World 2) and UniProt (World 3) queries have their own, smaller worker limits (`MAX_WORKERS_ENTREZ = 3` by default, raised to higher throughput only if a valid NCBI API key is present) — this reflects NCBI's documented rate limits (3 requests/sec without a key, 10/sec with one). Do not raise these limits without an API key being supplied, or requests will start failing.
- `pymupdf` (PDF support) must remain **lazily imported inside `read_pdf()`**, not at module level — users who never touch PDFs should not need it installed. This was a deliberate fix verified during an earlier Phase 1 solidification pass; do not move the import to the top of the file.
- Reference genome/GTF downloads (Phase 2) are multi-hundred-MB to multi-GB. Never attempt to download these to the user's local machine by default — prefer Galaxy's own built-in genome store, or a direct URL-based fetch *into* Galaxy's own servers. This was a hard lesson learned after repeated failed attempts to fetch large files via Ensembl's FTP server directly (see `PROJECT_HISTORY.md`).

## Things Claude Should Never Change Without Asking

1. **The accession classification logic and regex patterns** (`classify_accession`, `ACCESSION_PATTERN`, `SRA_PATTERN`, `REFSEQ_PATTERN`, `UNIPROT_PATTERN`, etc.) — these were built and verified against an authoritative reference table of accession formats supplied by the user, plus official NCBI and UniProt documentation. Any change risks silently breaking classification for some accession type. If a bug is found, fix it surgically and re-verify against the full reference table described in `prompts/experiments.md`.
2. **The species subspecies-matching rule** — a subspecies (e.g. `Bos indicus indicus`) counting as a match against its parent species (`Bos indicus`) is an explicit, deliberate product decision made by the user, not an oversight or simplification to "fix."
3. **The 3-database fallback order for World 1** (ENA → NCBI SRA → DDBJ) — this order was chosen deliberately (ENA is fastest with the most complete metadata; NCBI is largest and strongest for US-submitted samples; DDBJ is the final, rarely-needed catch). Do not reorder without discussing it first.
4. **The separation between a real config file (with secrets) and a template file (without secrets)** — security-critical, see above. The pattern exists specifically so the main pipeline script stays safe to share.
5. **Output sheet names and structure** in `save_results()` — downstream assumptions (manual Galaxy workflows the user has already configured by hand, see `PROJECT_HISTORY.md`) depend on exact sheet names like `"For Galaxy"`.
6. **Galaxy workflow input field mappings** discovered through manual, hands-on testing in the Galaxy UI (documented in detail in `PROJECT_HISTORY.md`) — these were reverse-engineered by hand against one specific workflow and are fragile; do not assume they generalize to other workflows without re-verifying in Galaxy's interface.

## Assumptions Claude Should Always Make

- The user is working on **macOS**, with Homebrew-installed Python (most recently confirmed at 3.14.x) inside a virtual environment at `~/Desktop/ena_pipeline/venv`. Give Mac-specific terminal instructions by default unless told otherwise.
- The user does **not** have a CS background — re-explain concepts each time they reappear in a new context rather than assuming retained knowledge from earlier in the conversation.
- Any new file created for the user must be **complete and immediately runnable** — this user cannot debug partial code or pseudocode themselves.
- Unless explicitly told otherwise, assume **Phase 2 (Galaxy integration) is not yet verified working end-to-end** — multiple real attempts hit genuine blockers (external FTP server failures, a stage-ordering bug). Check `docs/KNOWN_ISSUES.md` before claiming Galaxy integration works.
- Assume that **live calls to external bioinformatics APIs (ENA, NCBI, Ensembl, UniProt, DDBJ) may not be reachable from a sandboxed code-execution environment.** Code can be syntax-checked and logic-tested with mocked/offline data in such an environment, but live API behavior must ultimately be verified by the user running it themselves on their own machine.
- This project should never be described, labeled, or attributed to any specific lab, university, or named individual other than the project owner, in any code, comment, or document. Treat it strictly as the user's own independent work.

## Related Documents

- [`DECISIONS.md`](DECISIONS.md) — full reasoning behind each major engineering choice
- [`PROJECT_HISTORY.md`](PROJECT_HISTORY.md) — chronological narrative of how the project was built
- [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md) — current real status of every component
- [`docs/SECURITY.md`](docs/SECURITY.md) — full security posture, including the exposed-key issue above
