# SECURITY.md — NUCLEVA
> © 2026 Eesha Joshi. All rights reserved.

This document summarizes every security and privacy discussion that has shaped this project, the project's current actual security posture (based on direct inspection of the latest script), and recommended future hardening. See `DECISIONS.md` for the full reasoning behind each design choice referenced here, and `PROJECT_HISTORY.md` for narrative context.

---


## Threat Model

This project, in its current form (a locally-run command-line tool), has a narrow threat surface:

- **Credential exposure**: API keys (Galaxy, NCBI) could be exposed if embedded in shared/sold code, or if shared directly in any communication channel.
- **Third-party API abuse**: if a key is exposed, someone else could make requests against the key owner's account/quota.
- **Future web-app threat surface** (not yet built, but designed for): user account compromise, cross-user data leakage, and founder-side overreach into individual users' research data are all explicitly anticipated risks for Phase 3, even though no running server exists yet.

This project does **not** currently process any data that is inherently private or sensitive at the content level — accession numbers and species names are, by their nature, already public information published on the source databases (ENA, NCBI, DDBJ, UniProt, Ensembl). The actual sensitive surface, if/when a multi-user product exists, is the **association** between a specific user and which combination of that public data they are investigating — not the data itself. This distinction is the foundation of the project's entire privacy architecture (see D-005).

---

## Secrets Management

### Current design intent
The project's established pattern — applied deliberately to the Galaxy API key — is:
- A real `config.json` file holds actual secrets (Galaxy server URL + API key) and is **never** intended to be shared, sold, or included in any distributed version of the tool.
- A `config_template.json` file holds the same structure with a placeholder value, and is the version safe to share alongside the main script.
- The main pipeline script (`ena_pipeline.py`) reads from `config.json` at runtime but never contains a real secret value directly inside it.

This pattern exists specifically because of the explicit, stated intent to potentially share or sell the pipeline script eventually (see D-008) — a credential embedded directly in the script would travel with every copy of that script.

### ⚠️ Current violation of this pattern — action required

**Direct inspection of the latest working script confirms a real NCBI API key value is currently hardcoded in plain text directly inside `ena_pipeline.py`**, in its configuration section near the top of the file. This is a direct, current contradiction of the project's own established secrets-management pattern.

**Required remediation**:
1. Move the NCBI API key into `config.json` (extending its structure to hold both the Galaxy and NCBI sections), following the exact same pattern already used for the Galaxy key.
2. Update `ena_pipeline.py` to read the NCBI key from `config.json` at runtime instead of from a hardcoded constant.
3. **Rotate the currently-exposed key** on the relevant NCBI account. Moving it out of the file does not undo the fact that it has already been exposed — both within the script file itself and within this conversation's history, both of which should be treated as having potentially compromised this specific key value.

### Other secrets exposure noted in project history

**A real Galaxy API key was shared directly in a chat message** during development, to enable testing of the Galaxy integration. Per standard key-hygiene practice, **any key that has been typed into a conversation should be treated as potentially compromised**, regardless of the specific platform's data-handling practices. **This key should be rotated** in the Galaxy account's API key management settings, with the new value placed only in the local, non-shared `config.json`.

---

## Authentication

**Current status**: No authentication system is currently running — Phase 1 and Phase 2 are local command-line tools with no concept of user accounts at all.

**Designed (not yet built) for Phase 3**:
- Email + password signup, with a verification email required before the account becomes active.
- Passwords hashed using `passlib` with bcrypt — never stored or compared in plain text.
- JWT tokens (via `python-jose`) used for session authentication after login, with a defined expiry.
- A development-mode fallback that prints the email-verification link to the console when no real email-sending service (SMTP) is configured — useful for local testing, but this fallback **must never be enabled in any real deployment**, since it would let anyone with console/log access bypass email verification entirely.

**Open question**: No production email-sending service has been chosen or configured yet — this needs to be decided before any real deployment, not left on the development-mode console-printing fallback.

**2026-07-06 finding, fixed 2026-07-08**: an independent repo audit (`Fable Suggested.md`, finding P1) confirmed the dev-mode fallback described above was, in practice, always active — `POST /auth/signup` returned the verification token directly in its JSON response body, not just to the console, so any client could self-verify with no inbox access at all. Combined with email-format-only validation (no real-inbox check), this meant the 5-run trial limit was actually unlimited: create an account, self-verify with the token in the same response, use 5 runs, repeat with a new address. Fixed in two passes: (1) 2026-07-06 — a config-driven invite-code gate on signup (`config.INVITE_CODES`, off by default, single-use enforced via a unique `User.invite_code` column), bounding account creation to hand-invited testers; (2) 2026-07-08 — the actual dev-mode fallback described above now genuinely only fires when `config.DEV_MODE` is explicitly true (default `False`). `POST /auth/signup` no longer includes the token in its response at all unless `DEV_MODE` is on. The token is still printed to the server console regardless of `DEV_MODE` — console/log access is operator-only, not the remote attack surface this fix closes, and it's what lets a beta operator manually relay the link to a hand-invited tester until a real email service exists. See `KNOWN_ISSUES.md` K-022 and `DECISIONS.md` D-023.

---

## API Security

- **Outbound APIs only, currently.** The pipeline only ever makes outbound requests to external databases (ENA, NCBI, DDBJ, UniProt, Ensembl) and to a user's own Galaxy server — it does not expose any inbound API surface of its own yet, since no server exists.
- **NCBI rate-limit handling**: the pipeline respects NCBI's documented rate limits (a small worker pool for Entrez requests, with a higher limit available only when a valid API key is supplied) — this is a basic form of good API citizenship, not a security control per se, but worth noting since exceeding documented rate limits can result in temporary IP-level blocking.
- **No inbound authentication exists yet** for any future Phase 3 API endpoints, since `main.py` (the actual server) has not been built. When it is built, every endpoint that touches user-specific data (job history, results, account details) must enforce that the authenticated user can only access their own records — this is the row-level access control described in D-005 and must be enforced at the database-query level, not just hidden in the UI.
- **2026-07-06 finding and fix — upload filename path traversal**: an independent repo audit (`Fable Suggested.md`, finding P2) found and reproduced that `POST /jobs/submit` built the stored upload path directly from the client-supplied `file.filename`, which Starlette does not sanitize. A filename like `../../../../tmp/evil.txt` escaped the intended `uploads/` directory while still passing the extension whitelist, letting an authenticated user write an arbitrary file to any directory the server process can write to. Fixed by reducing the filename to a bare basename before it touches the filesystem, plus a defense-in-depth check that the resolved path stays under `UPLOADS_DIR`. See `KNOWN_ISSUES.md` K-023.

---

## Infrastructure Security

**Current status**: No infrastructure exists — the tool runs entirely on the project owner's local machine inside a Python virtual environment. There is no server, no hosting, and no deployed infrastructure of any kind at this time.

**Planned for Phase 3 (not yet built)**: Free-tier-friendly hosting platforms supporting the chosen stack (FastAPI + SQLite, migrating to Postgres later) were identified as the target direction, but nothing has been provisioned, configured, or deployed. Infrastructure security planning (firewall rules, HTTPS/TLS, database access controls, backup strategy) has not yet begun and should be treated as a full task once hosting is actually being set up, not assumed to be "mostly handled" by the choice of hosting platform alone.

---

## Local Development Security

- The project relies on a Python virtual environment (`venv`) isolated to the project folder — this is a basic but appropriate level of isolation for local dependency management, preventing the project's dependencies from affecting or being affected by other Python projects on the same machine.
- **No `.gitignore` or equivalent exists yet** to automatically prevent `config.json` (or the not-yet-relocated NCBI key) from being accidentally included if the project is ever placed under version control or shared as a folder/zip. This currently relies entirely on the project owner's manual discipline. See K-010 in `docs/KNOWN_ISSUES.md`.
- The checkpoint file used for resume capability (a JSON file written during long-running fetch operations) contains accession numbers and fetched metadata — not itself a secret, but worth being aware it exists on disk between runs and is cleaned up automatically once a run completes successfully.

---

## Deployment Security

**Not applicable yet** — no deployment exists. This section is a placeholder for when Phase 3 hosting actually begins, at which point it should be expanded to cover: TLS/HTTPS enforcement, environment-variable-based secrets management (rather than any config file shipped with deployed code), database backup and access policy, and a real (non-console-printing) email-verification service.

---

## Privacy Considerations

The project's privacy architecture (see D-005 and D-006 in `DECISIONS.md` for full reasoning) is built around a small number of explicit, deliberate principles:

1. **The underlying scientific data (accession numbers, species names) is already public** — it is published openly by the source databases regardless of this tool's existence. Privacy protection therefore focuses on **usage association**, not data content.
2. **A founder/admin view, if built, must be limited to aggregate statistics only** (total users, total jobs, geographic distribution at country/city level, error logs) — and must **never** provide a query path that returns any individual user's specific job history, uploaded file contents, or research direction. This protects users, and also protects the project owner from both liability and the temptation to look at individual users' data.
3. **Location tracking, if implemented, must be IP-derived (country/city level) only** — never precise device GPS. Requesting device-location permission for what otherwise feels like an offline accession-lookup tool was explicitly judged to be a disproportionate, trust-eroding overreach relative to the actual stated goal of understanding broad geographic usage patterns.
4. **User results must persist by default**, not auto-delete after each session — this was an explicit user-experience decision (people reasonably expect to revisit past results), not a security/privacy tradeoff, but is recorded here because it directly shapes what data exists in storage over time and therefore what must be protected by the access-control model above.

---

## Future Hardening Ideas

- ~~Implement the NCBI-key relocation described above~~ — **Done**, confirmed 2026-07-05: `NCBI_API_KEY` now loads from `config.json` (gitignored, never committed) rather than being hardcoded in `ena_pipeline.py`. See `docs/KNOWN_ISSUES.md` K-002. **Still outstanding**: confirming the originally-exposed key value was actually rotated on the NCBI account itself — moving it out of the file doesn't undo prior exposure, and that's a human account action, not something visible from the code.
- Rotate the previously-shared Galaxy API key.
- Add a `.gitignore` (or equivalent) the moment any version-control system is introduced for this project, covering `config.json` and any other future secret-bearing file.
- Before any real Phase 3 deployment: replace the development-mode console-printed verification-link fallback with a real, properly-configured email-sending service. **Addressed** via a config-driven invite-code gate on signup (2026-07-06, bounds the beta's actual exposure) plus a `DEV_MODE` flag (2026-07-08, default off) that stops the token from ever reaching the HTTP response outside explicit local dev use — the console print itself is deliberately left unconditional as the beta's only current verification path, since real SMTP is still not built (see F4/DECISIONS.md). See `docs/KNOWN_ISSUES.md` K-022, `DECISIONS.md` D-023.
- Before any real Phase 3 deployment: formally design and test the row-level access control described in D-005 (every database query for user-specific data must be scoped to the authenticated user's own ID) rather than relying on it being "obviously correct" by inspection alone.
- Consider environment-variable-based secrets management (rather than a checked-in config file of any kind, even a gitignored one) once real hosting infrastructure is introduced, as a stronger long-term pattern than the current file-based approach.
- ~~Sanitize uploaded filenames before using them to build a filesystem path~~ — **Done** 2026-07-06: fixed a real, reproduced path-traversal vulnerability in `POST /jobs/submit`. See `docs/KNOWN_ISSUES.md` K-023.

## Cross-References
- [`../DECISIONS.md`](../DECISIONS.md) — D-005 (privacy architecture), D-006 (geolocation), D-007 (auth model), D-008 (secrets separation), D-023 (invite-code gate)
- [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) — K-002, K-003, K-010, K-022, K-023 for the specific current security gaps referenced above
- [`../PROJECT_HISTORY.md`](../PROJECT_HISTORY.md) — full narrative context for the privacy architecture discussion
- [`../Fable Suggested.md`](../Fable%20Suggested.md) — the independent repo audit that found the 2026-07-06 issues above (P1, P2)
