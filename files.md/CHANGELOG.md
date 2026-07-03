# CHANGELOG.md — NUCLEVA
> © 2026 Eesha Joshi. All rights reserved.

All notable changes to this project are documented here. Version numbers are assigned retroactively based on the project's actual development history (see `PROJECT_HISTORY.md` for full narrative detail) since no formal versioning was used during initial development.

This project follows the spirit of [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`.


## [Unreleased]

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
- World 2 (NCBI Entrez) live network path not yet verified against real API calls
- PDF reading verified only via syntax/logic checks, not against a real PDF file
- No final product name chosen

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
