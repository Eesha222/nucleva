# Task 2 — Stress-Test Report: Classification Engine vs. Real Messy Files
> © 2026 Eesha Joshi. All rights reserved.
> Run date: 2026-07-14. Method: each file uploaded via `POST /jobs/submit` through
> the actual running web app (uvicorn, single process, port 8089), as a real,
> verified, invite-flow user would — not the CLI. Jobs polled to a terminal state
> and every per-accession result recorded. **No bugs were fixed in this pass — run
> and report only.**

---

## How the run was performed

- Server: `uvicorn nucleva.app.main:app` — **single process** (no `--workers`), per
  K-015. NCBI key loaded (no startup warning → Entrez at 10/sec).
- Auth: real flow — `POST /auth/signup` → verification token read from the **server
  log** (not the HTTP body; `DEV_MODE` off, so `verification_link` was `null` in the
  response — K-022 fix confirmed live) → `GET /auth/verify` → `POST /auth/login`.
- One account, `trial_run_limit = 5`; 4 files = 4 jobs = 4 trial runs consumed.
- Live external calls (ENA / NCBI SRA / NCBI Entrez / UniProt) were real, not mocked.
- The 4 test files now live in `tests/fixtures/` (moved there after this run) for the
  Task 2 regression-fixture requirement (#4): `messy1_common_names_multi_accession.xlsx`,
  `messy2_blank_accessions_bad_dates.xlsx`, `messy3_mixed_worlds_prose_embedded.xlsx`,
  `messy4_spanish_headers_common_names.xlsx`.

## Ground truth vs. what the app extracted (headline table)

| File | Real accessions in file | App extracted | Job status | Verdict |
|---|---|---|---|---|
| messy1 | **21** (2–3 per cell, 5 delimiter styles) | 10 whole-cell strings | `partial` | 🔴 **SILENT** |
| messy2 | 6 (+2 blank rows) | 6 | `completed` | 🟢 **PASS** (minor note) |
| messy3 | **8** (embedded in prose, mixed worlds) | 1 mangled string | `failed` | 🔴 **SILENT** (most dangerous) |
| messy4 | 5 (Spanish headers, common names) | 5 | `completed` | 🟢 **PASS** (species-col note) |

---

## Root cause shared by both silent failures

`ena_pipeline.py::read_excel()` line **378**:

```python
accessions = [a for a in all_vals if ACCESSION_PATTERN.match(a)]
```

`ACCESSION_PATTERN.match(a)` is **anchored at the start** of each cell and keeps the
**entire cell string** — it never calls `.findall()` and never splits on delimiters.
Two consequences, both silent:

1. A cell containing several accessions (`"ERR018599, ERR032964"`) *starts* with a
   valid accession, so `.match()` passes and the **whole string** is stored as one
   "accession." Every accession after the first is silently discarded.
2. A cell where the accession is *embedded in prose* (`"Raw reads deposited as
   SRR12496221; ..."`) does **not** start with an accession, so `.match()` fails and
   the entire row is dropped. `read_excel()` has no free-text/`findall` path — that
   exists only in `read_docx()`/`read_pdf()`/`read_txt()`, never for spreadsheet cells.

Compounding this: `read_excel()`'s diagnostics (`✓ Accessions found: N`,
`⚠ Skipped N non-accession rows`, `✗ No accession column`) are `print()`ed to the
**server console only**. None of them reach the API user. `JobOut.status_detail` was
`None` for all four jobs. So the user has **zero visibility** into how many accessions
were found, which column was chosen, or what was dropped.

---

# Findings, triaged silent → crash → missed (per PHASE1_BRIEF.md)

## 🔴 SILENT FAILURES (highest priority — wrong/lost data, no warning)

### Finding 1 — messy3_mixed_worlds_prose_embedded.xlsx  *(most dangerous)*
- **What happened:** File contains **8 accessions across 4 worlds**, embedded in prose
  in the `All_Accessions` column:
  - S1: `SRR12496221` (SRA run) + `NC_045512.2` (RefSeq)
  - S2: `PRJNA730495` (BioProject) + `P68871` (UniProt)
  - S3: `GCF_000001405.40` (assembly) + `NM_000546.6` (RefSeq mRNA)
  - S4: `Q9Y261` (UniProt) + `SRX017289` (SRA experiment)
  - S5: no accession
  - The app extracted **exactly 1** "accession": the literal string
    `"GCF_000001405.40 (assembly), NM_000546.6 (mRNA)"` (only S3's cell starts with an
    accession), classified it `assembly`, fetched it → `NOT_FOUND` → **job `failed`**.
  - **7 of 8 accessions were never extracted.** The `failed` status has no detail; the
    user is given no hint the file *had* 7 other accessions.
- **Class:** **SILENT** — catastrophic data loss (7/8 lost, the 1 kept is mangled),
  masked behind a bare `failed` status with `status_detail: null`.
- **Disposition:** **FIXED 2026-07-14.** `read_excel()` now `findall()`s every
  accession per cell; `status_detail` now surfaces the outcome. Post-fix live re-run:
  8/8 accessions extracted and fetched, job `completed` (was 1 mangled string →
  silent `failed`). See "Post-fix re-verification" below; K-029/K-030.

### Finding 2 — messy1_common_names_multi_accession.xlsx
- **What happened:** 10 rows, **21 real accessions**, 2–3 per cell across 5 delimiter
  styles (`,`  `;`  ` / `  space, and mixed ENA/SRA in one cell). The app kept each
  cell as **one** accession string (10 total), so 11 accessions were never extracted.
  On fetch:
  - `"SRR490082, SRR490117"` → **`found`**, but `run_accession = "SRR490082"` only —
    **SRR490117 silently ignored**, while the row's `sample_accession` still shows the
    full two-accession string.
  - `"SRR585693, SRR593622"` → **`found`**, `run_accession = "SRR585693"` only —
    SRR593622 silently ignored.
  - The other 8 cell-strings → `NOT_FOUND` (the comma/slash/space strings didn't
    resolve). Net: **2 of 21 real accessions returned data; 19 effectively lost**, and
    the 2 "successes" are silently partial. Job status `partial` — looks like a normal
    "some found, some not" result, hiding that every "found" row is truncated and 11
    accessions never existed to the app.
- **Class:** **SILENT** — partial data returned under a `found` status; 11 accessions
  never extracted; no warning.
- **Secondary (lower severity, *flagged* not silent):** both `found` rows were flagged
  `✗ MISMATCH` (`Chimp` vs *Pan troglodytes*; `Colugo` vs *Galeopterus variegatus*) —
  **false mismatches**, because the file's common names can't be matched against the
  DB's Latin binomials. Over-warning (safe direction), but noisy.
- **Disposition:** **FIXED 2026-07-14.** Same `findall()` fix. Post-fix live re-run:
  21/21 accessions extracted and fetched, job `completed` (was 10 mangled strings,
  2 partial `found`). See "Post-fix re-verification" below; K-029.

## 🟠 CRASHES / HANGS (second priority)
- **None observed.** No file crashed the server, hung, or killed the worker process.
  `read_input_file()`'s `sys.exit(1)` path (which *would* kill the process) was
  correctly caught by `classify_file()` and converted to an HTTP error — not triggered
  by any of these 4 files, but the guard is in place. All 4 jobs reached a terminal
  state within seconds.

## 🟡 MISSED-BUT-FLAGGED / ACCEPTABLE (lowest priority)

### Finding 3 — messy2_blank_accessions_bad_dates.xlsx  *(PASS, with a note)*
- **What happened:** Correctly identified column F (`SRA accession`) as the accession
  column despite 4 competing numeric-looking columns (Lat., depth, chr-num) and noisy
  bad-date strings (`"7/2008 & 7/2010"`, `"N.A."`). Extracted all **6** real
  accessions, all fetched `found` (real *soil metagenome* SRA runs). The 2 rows with a
  blank accession (Georgia, North Carolina) were dropped by `dropna()`.
- **Class:** Effectively **PASS.** The 2 blank rows are correctly nothing-to-fetch, so
  this is acceptable — *except* the drop is silent to the user (no "2 rows had no
  accession" notice; the `⚠ Skipped` print is server-side only).
- **Disposition:** **Acceptable** for v1. Optional future nicety: surface skipped-row
  count to the user.

### Finding 4 — messy4_spanish_headers_common_names.xlsx  *(PASS, with a note)*
- **What happened:** **Spanish headers** (`N° de acceso`, `Especie (nombre común)`,
  `Tipo de dato`) did **not** break accession extraction — column detection is
  content-based (`ACCESSION_PATTERN`), not header-name based, so all **5** accessions
  across 3 worlds were extracted and correctly classified (`sra_run` ×3, `refseq`,
  `uniprot_protein`) and all fetched `found` with correct organisms (*Macaca
  fascicularis*, *Pan paniscus*, SARS-CoV-2, *Homo sapiens*, *Orycteropus afer afer*).
- **Note (silent, low impact):** the Spanish species column was **not detected**
  (`species_match: "Not verified (no expected species)"` for all rows). Species-column
  detection matches English header keywords (`SPECIES_COL_NAMES`) or a Latin-binomial
  content pattern (`^[A-Z][a-z]+ [a-z]+`); a Spanish header of lowercase common names
  (`mono cangrejero`, `bonobo`) matches neither. Harmless here — common names couldn't
  be verified against Latin DB names anyway — but the column is silently skipped rather
  than acknowledged.
- **Disposition:** **Acceptable** for v1 (accession extraction, the core function,
  passed). Species-column-language gap noted as a known limitation.

---

## Explicitly UNTESTED cases (not passed — simply not exercised by this file set)

- **Scanned/image-based PDF (K-008):** **UNTESTED.** None of the 4 files is a
  scanned-image PDF. The specific silent-failure mode K-008 flags — a PDF table
  rendered as an image extracting as blank with no warning — was **not** exercised and
  must **not** be read as passed.
- **Text-based PDF extraction (K-007):** **UNTESTED.** All 4 files are `.xlsx`; no PDF
  of any kind was submitted, so the real-PDF extraction path remains as unverified as
  K-007 already states.
- **Other messiness dimensions not covered by this set** (flagged for honesty, not as
  failures): merged header cells, multiple sheets per workbook, `.docx` Word tables
  with shuffled column order. Each of the 4 files is a single flat sheet with no merged
  cells, so these remain untested here too.

---

## Summary for the log

| # | File | Class | Disposition |
|---|------|-------|-------------|
| 1 | messy3 (prose, mixed worlds) | SILENT — 7/8 accessions lost, masked as `failed` | **FIXED (K-029/K-030)** |
| 2 | messy1 (multi-accession cells) | SILENT — 11 lost + partial `found` rows | **FIXED (K-029)** |
| — | (any) | CRASH/HANG | None observed |
| 3 | messy2 (blank rows, bad dates) | PASS (silent blank-row drop) | Acceptable |
| 4 | messy4 (Spanish headers) | PASS (species col silently not detected) | Acceptable (K-031) |
| — | Scanned PDF (K-008) | — | **UNTESTED, not passed** |
| — | Text PDF (K-007) | — | **UNTESTED, not passed** |

**Zero-tolerance gate (PHASE1_BRIEF Task 2):** the 2 silent-failure cases (Findings 1 &
2) are now **closed** — fixed at the extraction layer and surfaced at the API layer. No
unresolved silent-failure case remains among the 4 tested files. (Untested cases K-007 /
K-008 are not covered by this file set and are not claimed as passed.)

---

## Post-fix re-verification (2026-07-14)

**Fix applied** (two surgical edits in `ena_pipeline.py::read_excel()` only —
`ACCESSION_PATTERN` / `classify_accession()` untouched):
1. Extraction now iterates `ACCESSION_PATTERN.findall(cell)` over every cell in the
   detected accession column (order-preserving, duplicates collapsed) — handles both
   multi-accession delimiters and prose.
2. `expected_species` re-keyed per extracted accession (findall per row).

Plus `nucleva/app/pipeline/runner.py` now sets `status_detail` on every terminal state
(completed/partial/failed) with the fetch breakdown (K-030).

**Test verification:** `tests/test_messy_file_extraction.py` (6 tests) was written first
and shown **failing** against the unfixed code for the two silent cases, then passing
after the fix. The 42-case reference table plus the full root (135) + nucleva (45)
suites stay green — **180 tests total**.

**Live re-verification** (re-submitted through the running web app, real auth, live APIs):

| File | Pre-fix | Post-fix | Status | `status_detail` |
|------|---------|----------|--------|-----------------|
| messy1 | 10 (2 found) | **21 extracted, 21 found** | `completed` | "All 21 accession(s) returned data." |
| messy2 | 6 | 6 | `completed` | "All 6 accession(s) returned data." |
| messy3 | 1 (silent `failed`) | **8 extracted, 8 found** (all 4 worlds) | `completed` | "All 8 accession(s) returned data." |
| messy4 | 5 | 5 | `completed` | "All 5 accession(s) returned data." |

**Still deferred (unchanged):** the non-English-header / common-name species-verification
gap (Finding 4 / K-031, acceptable v1 limitation) and the untested PDF cases (K-007/K-008).
