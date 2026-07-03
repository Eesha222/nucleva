# KNOWN_ISSUES.md — NUCLEVA
> © 2026 Eesha Joshi. All rights reserved.

This document tracks every known bug, limitation, open question, and potential risk currently present in the project, based on direct inspection of the latest working script and the full project history. See `PROJECT_HISTORY.md` for narrative context and `DECISIONS.md` for the reasoning behind designs that produced some of these issues.

---


## K-001: Stage-ordering bug in Galaxy reference-genome resolution

**Status**: Confirmed, unresolved.

**Description**: `resolve_reference_genome()` in `galaxy_bridge.py` is designed to first check whether Galaxy's own server already has a needed reference genome built in — this requires an already-connected `GalaxyClient` instance. However, in the pipeline's current stage order, reference-genome resolution (Stage 6) runs **before** the stage that actually establishes the Galaxy connection (Stage 8). The function call was updated to expect a connected client, but the underlying stage ordering was not corrected.

**Impact**: Strategy 1 of the genome-resolution cascade (Galaxy built-in genome check) cannot currently function as designed, since no connected client exists at the point it would need one. The function would either error or silently skip to its external fallbacks (Ensembl, then NCBI RefSeq, then manual prompt) every time, defeating the main purpose of D-011.

**Possible solution**: Reorder the stages so the Galaxy connection (currently part of Stage 8) is established first, then pass the connected client into the reference-genome-resolution step, then proceed with sample-table generation and final data submission. See `TODO.md` High Priority.

---

## K-002: Hardcoded NCBI API key in `ena_pipeline.py`

**Status**: Confirmed via direct inspection of the latest script, unresolved.

**Description**: The script's configuration section contains a constant holding a real-looking NCBI API key value directly in plain text in the file. This directly contradicts the project's own established security pattern for the Galaxy API key, which is deliberately kept out of the shareable script and stored only in a separate, non-shared `config.json` file (see D-008).

**Impact**: Anyone who receives a copy of `ena_pipeline.py` — including for the explicitly-planned future possibility of selling or sharing it — would also receive this API key. Depending on what that key is tied to, this could allow unauthorized use under the key owner's NCBI account/quota.

**Possible solution**: Move the NCBI key into `config.json` alongside the Galaxy key, following the exact same pattern already established for Galaxy. **Additionally, rotate the currently-exposed key** on the relevant NCBI account, since simply removing it from the file does not undo prior exposure (including exposure within this conversation history itself). See `docs/SECURITY.md` for full detail.

---

## K-003: Galaxy API key shared directly in conversation

**Status**: Confirmed, unresolved (rotation not yet confirmed performed).

**Description**: During development, a real Galaxy API key was provided directly as a chat message to enable testing.

**Impact**: Any key shared in a conversation should be treated as potentially exposed/compromised going forward, regardless of the platform's own data handling practices, simply as a matter of standard key-hygiene practice.

**Possible solution**: Rotate this key in the Galaxy account's API key management settings, and update the local `config.json` with the new value.

---

## K-004: Two coexisting Galaxy-integration modules with overlapping responsibility

**Status**: Confirmed via direct inspection, unresolved.

**Description**: The project folder contains both `galaxy_connector.py` (an earlier implementation) and `galaxy_bridge.py` (a newer, more complete implementation covering workflow detection, reference resolution, sample-table generation, and submission). The main script's `submit_to_galaxy()` function currently calls into `galaxy_bridge.py`, but `galaxy_connector.py` still exists in the project folder and is still referenced conceptually in some earlier documentation/discussion.

**Impact**: Ambiguity about which module is authoritative going forward; risk of accidentally editing or relying on the wrong one in future work; unclear whether `galaxy_connector.py` is safe to delete or still serves some purpose not yet identified.

**Possible solution**: Explicitly confirm `galaxy_bridge.py` fully supersedes `galaxy_connector.py`, then either delete the older file or clearly mark it as archived/deprecated with a comment explaining why it's retained, if at all.

---

## K-005: `bioblend` referenced in documentation but not consistently used in implementation

**Status**: Confirmed via direct inspection, unresolved.

**Description**: The main script's docstring and installation instructions list `bioblend` as a dependency for Galaxy integration. However, `galaxy_bridge.py`'s actual `GalaxyClient` implementation talks to the Galaxy REST API directly via `requests`, not via `bioblend`.

**Impact**: A new user following the documented install instructions installs a library that the current primary Galaxy-integration code path doesn't actually depend on (though it may still be used by the older `galaxy_connector.py` — see K-004), creating confusion about what's actually required.

**Possible solution**: Audit exactly which Galaxy-integration code path is authoritative (resolve K-004 first), then update either the documentation (if `bioblend` truly isn't needed) or the implementation (if standardizing on `bioblend` is preferred) so the two are consistent.

---

## K-006: World 2 (NCBI Entrez) and World 3 (UniProt) live network behavior not yet verified

**Status**: Partially Resolved (World 3 verified live, World 2 pending).

**Description**: The classification logic routing accessions to World 2 and World 3 has been verified correct. During the Session 12 multi-file run, World 3 (UniProt) queries were successfully run against real, live API calls, fetching metadata and FASTA sequences. However, World 2 (NCBI Entrez) query functions (`query_entrez_nucleotide()`) have not yet been confirmed working against live network calls.

**Impact**: World 3 is confirmed fully functional. It remains unconfirmed whether World 2 NCBI Entrez REST API calls behave exactly as coded (correct JSON fields, handling not-found cases, and correct FASTA retrieval) when run against the live NCBI server.

**Possible solution**: Run the pipeline against an input file containing genuine World 2 accessions (e.g., RefSeq `NC_000913` or GenBank `AY123456.1`) on a machine with live internet access, and confirm the output rows, FASTA file contents, and error pathways work correctly.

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

**Possible solution (future)**: Add OCR (optical character recognition) support as a fallback when no text is found — explicitly noted as a "future idea," not currently planned work. See `TODO.md`.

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

## Cross-References
- [`../DECISIONS.md`](../DECISIONS.md) — decisions that produced several of these issues (D-008, D-011, D-013, D-014)
- [`../PROJECT_HISTORY.md`](../PROJECT_HISTORY.md) — full narrative context
- [`../TODO.md`](../TODO.md) — prioritized action items addressing these issues
- [`SECURITY.md`](SECURITY.md) — full detail on the security-related issues above (K-002, K-003, K-010)
