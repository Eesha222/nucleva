# Nucleva

> © 2026 Eesha Joshi. All rights reserved.

**Nucleva** is an automated accession resolution platform that turns a list of biological sample accession numbers from any research paper into verified, analysis-ready data — without any manual database lookups.

Give it one file. Get back everything you need to start your analysis.

---

## The Problem It Solves

Every bioinformatics project starts with the same painful manual step: a paper gives you 50, 200, or 500 sample accession numbers, and you have to open each one in a database browser, find the actual run accession or sequence, copy it, verify the species, and repeat — for every sample, every project, every researcher, worldwide.

For 200 samples this takes hours. Nucleva does it in minutes.

---

## What Nucleva Does — End to End

```
You give Nucleva one file (Excel, Word, PDF, or plain text)
containing accession numbers in any format, from any database.
                        ↓
Nucleva detects the file format automatically.
Nucleva finds the accession column automatically.
Nucleva finds the species column automatically (if present).
                        ↓
Every accession is classified into one of three worlds:

  WORLD 1 — Raw sequencing reads (SRA/BioSample)
  WORLD 2 — Assembled/annotated sequences (GenBank/RefSeq)
  WORLD 3 — Protein records (UniProt)
                        ↓
Each world is queried against the correct global database.
Species is fetched from the database and verified against your file.
                        ↓
You get back:
  • A multi-sheet Excel file with all results, species verification,
    and a clean "For Galaxy" sheet ready for downstream analysis.
  • A FASTA file (World 2/3) — alignment-ready sequences for MEGA,
    IQ-TREE, RAxML, or any phylogenetics tool.
  • (Optional) Direct submission to a Galaxy workflow.
```

---

## The Three Worlds — Explained

This is the core of Nucleva. Every biological accession number belongs to one of three worlds, each requiring a completely different database and API.

### World 1 — Raw Sequencing Reads

These are accession numbers for **raw, unprocessed sequencing data** — the actual instrument output from a sequencer.

| Prefix | Database | What it represents |
|---|---|---|
| `SAMN`, `SAME`, `SAMD` | NCBI BioSample | A biological sample |
| `ERS`, `SRS`, `DRS` | ENA/SRA/DDBJ Sample | Same, different submitter |
| `ERX`, `SRX`, `DRX` | Experiment | One sequencing experiment |
| `ERR`, `SRR`, `DRR` | **Run accession** | One sequencing run — the file you actually download |
| `PRJNA`, `PRJEB`, `PRJD` | BioProject | An entire study (may contain thousands of runs) |

**What Nucleva fetches:** Run accessions (SRR/ERR/DRR), FASTQ download links, library strategy (RNA-seq/WGS/ChIP-seq etc.), library layout (paired/single), instrument platform, species from database.

**Database query chain:** ENA Portal API → NCBI SRA (fallback) → DDBJ (final fallback). A sample is only marked NOT_FOUND if all three fail.

**Output:** Excel "For Galaxy" sheet with verified run accessions, ready to submit to Galaxy's fasterq-dump tool for FASTQ retrieval.

**Example use case:** You have 177 Bos indicus sample accessions from a population genomics paper. Nucleva resolves them to 177 SRR run accessions in ~2 seconds, verifies all are Bos indicus (not a related species), and outputs a clean table for Galaxy.

---

### World 2 — Assembled/Annotated Sequences

These are accession numbers for **finished, curated biological sequences** — DNA or RNA that has already been assembled, annotated, and deposited directly into a sequence database.

| Prefix pattern | Database | What it represents |
|---|---|---|
| `NC_`, `NM_`, `NR_`, `NP_`, `XM_`, `XP_`, `XR_`, `NZ_`, `NW_`, `NT_`, `WP_`, `YP_`, `AP_` | NCBI RefSeq | Curated reference sequences |
| `GCF_`, `GCA_` + 9 digits | NCBI Assembly | Complete genome assemblies |
| `ON804887.1`, `AF347015.1` (1-2 letters + 5-8 digits + `.N`) | NCBI GenBank Nucleotide | Submitted DNA/RNA sequences |
| `ABCD010000001` (4-6 letters + 8+ digits) | NCBI WGS/TSA/TLS | Whole-genome shotgun contigs |

**Critical rule:** GenBank nucleotide accessions **always** carry a version dot suffix (`.1`, `.2`). UniProt accessions (World 3) never do. This single rule, checked in strict order, reliably separates the two.

**What Nucleva fetches:** Sequence metadata (organism, gene region, sequence length, geographic location), plus the **actual DNA/RNA sequence in FASTA format**.

**Database queried:** NCBI Entrez E-utilities (`esummary` + `efetch` on the `nuccore` database).

**Output:** Excel "Sequence Records" sheet with metadata, plus a `.fasta` file containing all retrieved sequences.

**FASTA output and MEGA:** The `.fasta` file Nucleva produces is directly compatible with MEGA, IQ-TREE, RAxML, and all standard phylogenetics tools. However, because different sequences may have different lengths (complete mitochondrial genomes vs. partial gene sequences), the sequences must be **aligned before tree-building**. In MEGA: open the `.fasta` file via `ALIGN → Edit/Build Alignment → Alignment → Align by MUSCLE`. Export the aligned file as FASTA, then open it for tree-building. This is standard bioinformatics practice — Nucleva delivers the sequences; MEGA aligns them.

**Example use case:** You have 233 pig mitochondrial genome accessions (ON804887, MK858179, etc.) from a phylogeography paper. Nucleva retrieves all 233 sequences from NCBI and outputs a `.fasta` file ready to load into MEGA for phylogenetic tree construction.

---

### World 3 — Protein Records

These are accession numbers for **protein sequences** deposited in UniProt.

| Pattern | Example | Length |
|---|---|---|
| Old 6-character format | `P04637`, `Q9Y6K9` | Always 6 characters |
| New 10-character format | `A0A022YWF9` | Always 10 characters |

UniProt accessions never contain a version dot — this is what separates them from GenBank nucleotide accessions at classification time.

**What Nucleva fetches:** Protein name, function, organism, reviewed/unreviewed status, plus the **protein sequence in FASTA format**.

**Database queried:** UniProt REST API (`rest.uniprot.org/uniprotkb`).

**Output:** Excel "Sequence Records" sheet with protein metadata, plus a `.fasta` file with amino acid sequences.

**Example use case:** You have 52 UniProt accessions for human cancer-related proteins. Nucleva retrieves all 52 with full annotation and a FASTA file for structural/functional analysis.

---

## Mixed Files

A single input file can contain all three world types mixed together. Nucleva detects and routes each accession independently:

```
samplefile2.xlsx (21 rows):
  PRJNA1043666   → World 1 → 39,394 runs (BioProject with thousands of samples)
  AF347015       → World 2 → mitochondrial sequence FASTA
  P04637         → World 3 → TP53 protein sequence FASTA
```

Each accession gets the right treatment. One file in, all outputs out.

---

## Phase 2 — Galaxy Integration

Phase 2 connects Nucleva's Phase 1 output directly to Galaxy, turning verified run accessions into a fully running analysis — with zero manual steps inside Galaxy.

### What it does — 5 deliverables

**Deliverable 1 — Auto-detect analysis type**
Reads the `library_strategy` field fetched in Phase 1 for every sample and automatically determines which type of Galaxy workflow is appropriate:

| library_strategy value | Auto-detected workflow type |
|---|---|
| `RNA-SEQ` | RNA-seq expression analysis (Salmon → limma-voom) |
| `WGS` | Whole genome / variant calling (BWA-MEM → GATK) |
| `ChIP-Seq` | ChIP-seq peak calling (Bowtie2 → MACS2) |
| `ATAC-SEQ` | ATAC-seq (Bowtie2 → MACS2 ATAC mode) |
| `AMPLICON` | Amplicon / metagenomics (QIIME2 / DADA2) |
| Other | Flagged for manual selection |

No user input needed — the workflow type is derived entirely from metadata already fetched in Phase 1.

**Deliverable 2 — Auto-match reference genome**
Instead of the researcher manually finding, downloading (often 3+ GB), and uploading a reference genome, Nucleva:
1. Reads the species name fetched in Phase 1
2. Queries the Galaxy server to check what genomes are already installed
3. Maps the species to the correct genome build identifier (`dbkey`)

Species covered include: Homo sapiens (hg38), Mus musculus (mm10), Bos taurus (bosTau9), Sus scrofa (susScr11), Drosophila melanogaster (dm6), Danio rerio (danRer11), and more. Falls back to Ensembl REST API if not pre-installed on Galaxy.

**Deliverable 3 — Auto-generate SampleTable**
Galaxy workflows require a structured metadata table mapping each run accession to its sample name and experimental group. Nucleva builds this automatically from Phase 1 output:

```
sample_name    run_accession    species
SampleA        SRR12496221      Bos taurus
SampleB        SRR12496273      Bos taurus
```

The file format (CSV vs TSV/tabular) is auto-detected by querying the target workflow's input step definition — so it always matches exactly what the workflow expects, eliminating the most common source of Galaxy submission errors.

**Deliverable 4 — Cloud data fetching (zero download to your Mac)**
Galaxy's own servers download the FASTQ files directly from ENA/NCBI using the run accessions. Nothing touches your computer. This saves local storage and bandwidth — for 200 samples of typical depth this would be 50-200 GB of data that never has to pass through your Mac.

Implemented via Galaxy's built-in `Faster Download and Extract Reads in FASTQ` tool (fasterq-dump), invoked programmatically via the Galaxy API.

**Deliverable 5 — Auto-invoke saved workflow (optional)**
If you specify a workflow name with `--workflow "My Workflow Name"`, Nucleva:
1. Finds that workflow in your Galaxy account by name
2. Auto-detects whether its input expects a dataset or a text parameter
3. Maps the SampleTable and run accessions to the correct input steps
4. Invokes the workflow — analysis starts immediately in Galaxy

### What World types go to Galaxy

| World | Goes to Galaxy? | Why |
|---|---|---|
| World 1 (SRR/ERR/DRR) | ✅ Yes | Galaxy fetches FASTQ from run accessions |
| World 2 (GenBank/RefSeq) | ❌ No | Already-assembled sequences → FASTA for MEGA/IQ-TREE |
| World 3 (UniProt proteins) | ❌ No | Protein sequences → FASTA for structural tools |

Only World 1 run accessions are sent to Galaxy. World 2/3 placeholders (`"N/A (sequence record, not a run)"` etc.) are automatically filtered out before any Galaxy submission — a two-layer filter ensures nothing invalid ever reaches Galaxy.

### Architecture — `galaxy_bridge.py`

```
galaxy_bridge.py::get_results_dataframe()   ← reads Phase 1's Excel output directly
        ↓
galaxy_bridge.py            ← Galaxy-specific translation layer
  Stage A: Connect to Galaxy (API key from config.json)
  Stage B: Detect workflow type from library_strategy
  Stage C: Resolve reference genome (query Galaxy + Ensembl)
  Stage D: Generate + upload SampleTable (correct format auto-detected)
  Stage E: Submit run accessions via fasterq-dump tool
  Stage F: (Optional) Find and invoke saved workflow by name
        ↓
Galaxy history created, data fetching running in background
Direct link to Galaxy history printed to terminal
```

Today, `galaxy_bridge.py` reads Phase 1's output itself — `get_results_dataframe()` reads the "All Results" sheet directly from the saved Excel file (or, on the integrated `--galaxy` path, receives the in-memory DataFrame straight from `ena_pipeline.py`). There is no separate universal-reader module.

**Not yet built**: a standalone `pipeline_export.py` that reads Phase 1's output once and produces standard exports (e.g. `sample_summary`, `fastq_manifest`, `species_breakdown`) any downstream tool could consume, so a new bridge (MEGA, Nextflow, etc.) would only need a thin translation layer rather than its own reader. This was the original design intent for Phase 2's architecture but was never implemented — see `KNOWN_ISSUES.md` K-028.

### How to use Phase 2

**Setup (once):**
```bash
cp config_template.json config.json
# Edit config.json — add your Galaxy API key
# Get it from: usegalaxy.org → User → Preferences → Manage API Key
pip install bioblend
```

**Run with Galaxy submission:**
```bash
# Fetch + submit to Galaxy (creates new history automatically)
python3 ena_pipeline.py --input your_file.xlsx --galaxy

# Fetch + submit + auto-invoke a saved workflow
python3 ena_pipeline.py --input your_file.xlsx --galaxy --workflow "wf_ricvi_gcid"

# Submit results from a previous run (without re-fetching)
python3 galaxy_bridge.py --results run_accessions_output.xlsx
python3 galaxy_bridge.py --results run_accessions_output.xlsx --workflow "My Workflow"
```

**What you see in Galaxy:**
A new history named `ENA_Pipeline_2026-07-03_14-30` appears in your Galaxy account containing:
- Your run accessions being fetched as FASTQ datasets
- The SampleTable uploaded and ready
- (If `--workflow` specified) Your workflow already running on the data

### Current status of Phase 2

| Feature | Status | Notes |
|---|---|---|
| Workflow type auto-detection | ✅ Built | Reads `library_strategy` from Phase 1 output |
| Reference genome resolution | ✅ Built | Queries Galaxy + Ensembl fallback |
| SampleTable generation | ✅ Built | Format auto-matched to workflow input type |
| Galaxy connection + history creation | ✅ Built | Uses `config.json` API key |
| fasterq-dump submission | ✅ Built | Cloud-side FASTQ fetching |
| World 2/3 filter (no invalid accessions to Galaxy) | ✅ Built and tested | Two-layer filter confirmed working |
| Workflow auto-invocation | ✅ Built | Tested with `wf_ricvi_gcid` |
| End-to-end live test (real Galaxy account) | ⚠️ Partial | SampleTable + column detection confirmed; FASTA reference upload hit Ensembl FTP issues |
| Stage ordering fix (genome resolution after connect) | ✅ Fixed | Stage A (connect) now runs before Stage C (genome resolution) |

### Known limitation

Ensembl's FTP server has been intermittently unreliable when accessed from Galaxy's servers (two repeated failures observed). Workaround: upload the reference genome manually from your Mac, or use a reference genome already pre-installed on your Galaxy server instance. This is an Ensembl/Galaxy infrastructure issue, not a Nucleva bug.

---

---

## Current Status

*Last updated 2026-07-24 — see `CHANGELOG.md`. Earlier dated notes below are from prior Phase 1 engineering work; see `PHASE1_BRIEF.md`.*

| Phase | Component | Status |
|---|---|---|
| Phase 1 | Accession resolver (`ena_pipeline.py`) | ✅ Built and tested on real data |
| Phase 1 | Multi-file parallel processing (up to 10 files) | ✅ Built and tested |
| Phase 1 | Species verification (World 1/2/3) | ✅ Built and tested |
| Phase 1 | FASTA output (World 2/3) | ✅ Built and tested — blank-line-between-records bug fixed 2026-07-03 (Task 0), see `CHANGELOG.md` |
| Phase 1 | Global NCBI Entrez rate limiter (`rate_limiter.py`) | ✅ Built 2026-07-04 (Task 1, Stage 3) — also fixes a pre-existing bug where the CLI never used its full 10/sec allowance even with an API key configured |
| Phase 1 | Fetch reliability — transient failures (rate-limit / timeout / 5xx) no longer mislabeled as `NOT_FOUND`; NCBI Entrez rate limiter now counted per outbound request (with API key) across World 1/2/4 + Assembly | ✅ Fixed and verified 2026-07-24 — job #10 re-run **196 → 0** false not-found (now 2000/2000); live at-scale before/after on protein & assembly. See `CHANGELOG.md` and `docs/KNOWN_ISSUES.md` K-032 |
| Phase 1 | Accession classification coverage fixes — SRA Study (SRP/ERP/DRP) + `AC_` prefix pattern gaps (Fix 1); RefSeq protein World 4 + Assembly metadata-only routing (Fix 2) | ✅ Fixed and verified 2026-07-05, see `CHANGELOG.md` and `docs/KNOWN_ISSUES.md` K-017/K-018 |
| Phase 1 | Task 2 — stress-test classification against real, messy files sourced from published papers | ⚠️ **Mostly done (2026-07-14); PDF coverage still untested.** 4 real supplementary-style `.xlsx` files run through the live web app found **two silent `read_excel()` failures** — multi-accession cells (kept only the first accession) and prose-embedded accessions (whole row dropped) — both now fixed. The earlier 2026-07-05 27-accession *synthetic coverage fixture* was groundwork (it found Fix 1/Fix 2 above), not Task 2 itself. **Still not run:** scanned-image PDFs (K-008) and text PDFs (K-007) — all 4 stress-test files were `.xlsx`; and non-English species headers / common names remain unverified (K-031). See the 2026-07-14 note below, `TASK2_STRESS_TEST_REPORT.md`, and `docs/KNOWN_ISSUES.md` K-029/K-030/K-031. |
| Phase 2 | Galaxy bridge (`galaxy_bridge.py`) | ⚠️ Built, not fully verified end-to-end — deliberately excluded from beta (Task 3) |
| Phase 3 | Web app — Foundation (FastAPI, DB, config) | ✅ Built 2026-07-03 (Task 1, Stage 1) |
| Phase 3 | Web app — Authentication (signup, verify, login, JWT) | ✅ Built 2026-07-03 (Task 1, Stage 1) |
| Phase 3 | Web app — Pipeline integration (classify, file read, job tracking) | ✅ Built 2026-07-04 (Task 1, Stage 2) |
| Phase 3 | Web app — Real database fetch (ENA/NCBI/DDBJ/Entrez/UniProt calls) | ✅ Built and verified 2026-07-04 (Task 1, Stage 3) |
| Phase 3 | Web app — Output files, download endpoint, trial limit | ✅ Built and verified 2026-07-04 (Task 1, Stage 4) — **Task 1 complete** |
| Phase 3 | Web app — Galaxy integration as API endpoint | 🔲 Deferred — Task 4, after beta |
| Phase 3 | Web app — Frontend UI | ✅ Built 2026-07-24 (demo frontend) — single-page signup → verify → login → upload → live job status → Excel/FASTA download, served at `/` alongside `/docs`; full flow verified end-to-end in a real browser |

> **Correction (2026-07-03):** the rows above previously read "✅ Day 1/2/3 complete" for all of Phase 3, including pipeline integration and job tracking. That was inaccurate — as of the start of Phase 0 work, no FastAPI app, database, auth, or job tracking existed anywhere in this project; only a Streamlit dashboard (`app.py`) with hardcoded placeholder data. `CLAUDE.md` already carried a more accurate note ("Phase 3 (foundation only)... the server (main.py) and any frontend do not exist yet"). The Foundation and Authentication rows above are now genuinely built, verified with automated tests and a live running server — see `CHANGELOG.md`. Task 1 is being completed in 4 stages; see `PHASE0_BRIEF.md` for the breakdown.
>
> **What "built and verified" means for Task 1 Stage 3 (2026-07-04):** two distinct kinds of verification, not just one. (1) **35 automated tests passing** project-wide (6 of them new for Stage 3), all deterministic — the fetch step itself is monkeypatched with a fake in the automated suite specifically so tests don't depend on live network availability or NCBI/ENA/DDBJ/UniProt actually being reachable at test-run time. (2) **A real, live end-to-end run against the actual external APIs** — not mocked — submitted through a running `uvicorn` server: a genuine mixed-world file (a real SRA run accession, a real RefSeq accession, a real UniProt accession, and one fabricated invalid accession) came back with job status correctly `partial` (3 found, 1 correctly `not_found`), and the species-verification logic correctly caught a genuine mismatch on real data (the RefSeq accession used, `NC_045512.2`, is the SARS-CoV-2 reference genome — its real organism did not match the "Homo sapiens" declared in the test file). Both kinds of verification are recorded in full detail in `CHANGELOG.md`.
>
> **Task 1 Stage 4 status (2026-07-04): built AND verified — Task 1 as a whole is now done.** Output generation (Excel + FASTA, reusing Task 0's fix), the authenticated download endpoint, and trial-limit enforcement (an atomic reserve-then-refund design — see `DECISIONS.md` D-019 — plus a per-user `trial_run_limit` column for grandfathering beta testers, D-020) are all built, with 47 automated tests passing project-wide. The same second kind of verification Stage 3 required was carried out and passed: a real live run against a running `uvicorn` server, a genuine mixed-world file (real SRA/RefSeq/UniProt accessions plus one fabricated one) came back `partial` as expected, the real downloaded Excel file was opened and its 6 sheets checked (including the correctly-flagged species mismatch on `NC_045512.2`), the real downloaded FASTA file was checked against every one of Task 0's acceptance criteria (zero blank lines, every header preceded by a sequence line, consistent 70-column wrapping), cross-user download access was confirmed blocked (`404`), and the full 5-run trial limit was exercised against 5 genuinely completed jobs followed by a real 6th rejection (`403`), with `trial_runs_used` never moving past 5. Full detail in `CHANGELOG.md`. Multi-file submission (mirroring the CLI's up-to-10-files-at-once capability) remains an explicit, confirmed deferral, not a gap in Task 1 — see `docs/KNOWN_ISSUES.md` K-016.
>
> **Accession classification coverage fixes (2026-07-05), ahead of Task 2 proper.** Before sourcing real messy files for Task 2, a 27-accession *synthetic coverage fixture* — one clean, hand-built example per documented category, not a real-world messy file — was submitted through the actual running web app to sanity-check classification/routing coverage first. It found four bugs, fixed in two sequential passes: **Fix 1** — `SRP`/`ERP`/`DRP` (SRA Study accessions) and `AC_` (a RefSeq genomic prefix) were invisible to `ACCESSION_PATTERN` entirely, silently dropped before classification ever ran, not just misclassified. **Fix 2** — `NP_`/`XP_`/`YP_`/`WP_`/`AP_` (RefSeq protein accessions) were misrouted to the nucleotide Entrez database (`db=nuccore`) instead of the protein one (`db=protein`), always returning `NOT_FOUND` regardless of validity; fixed via a new World 4 fetch path. `GCA_`/`GCF_` (genome assembly accessions) were also misrouted the same way, but assembly accessions have no single fetchable sequence at all (confirmed live — NCBI's own `efetch` rejects `rettype=fasta` for `db=assembly`), so the fix is deliberately metadata-only: organism, species-match, and the official FTP path, never sequence content — consistent with this project's existing rule against ever bulk-downloading full genomes to the user's machine. All four fixes are verified: a 42-case reference-table regression test (`tests/test_accession_classification.py`), the full 97+35 automated test suite, and live end-to-end runs through the actual running web app with real downloaded Excel/FASTA output. Full detail in `CHANGELOG.md` and `docs/KNOWN_ISSUES.md` K-017/K-018; design reasoning in `DECISIONS.md`.
>
> **Important distinction**: the coverage-fixture testing above is groundwork that happened to find real bugs — it is **not** Task 2 itself. Task 2 (per `PHASE1_BRIEF.md`) requires sourcing 5-10 real, messy supplementary-data files from actual published papers (merged Excel headers, accessions embedded in prose, scanned-image PDFs, non-English headers, mixed-world columns, etc.) and running them through the app as a real user would. That real-file work was carried out on 2026-07-14 — see the 2026-07-14 note below.
>
> **Independent repo audit and fixes (2026-07-06)** — an independent, read-only audit of the full repository (`Fable Suggested.md`) found and this pass fixed four issues ahead of Task 3's deploy: root `requirements.txt` was missing `requests`/`openpyxl` (a fresh CLI install failed immediately); the trial-run limit was bypassable via unlimited self-serve accounts (signup returned its own verification token in the response, and email-format validation doesn't bound real distinct users) — mitigated for the beta via a config-driven invite-code gate on signup, though the underlying token-in-response-body issue remains a separate, still-open follow-up; an upload filename path-traversal vulnerability in `POST /jobs/submit` that let an authenticated user write a file outside `uploads/`; and a Galaxy-submission bug where World 2/3/4 placeholder "run accessions" survived `get_run_accessions()`'s exact-string filter and would have been submitted to Galaxy's `fasterq-dump` tool. All four are fixed and covered by new regression tests. Full detail in `docs/KNOWN_ISSUES.md` K-020 through K-023, `DECISIONS.md` D-023 (invite-code gate), and `CHANGELOG.md`.
>
> **Audit follow-up (2026-07-07)** — two more `Fable Suggested.md` findings closed: (1) `POST /jobs/submit` had no upload size limit and no cap on how many distinct accessions a file could list, so one request could read an arbitrarily large file into memory and drive an unbounded number of outbound API calls under a single trial reservation — fixed with a 5 MB upload ceiling and a cap of 2,000 listed accessions per file. **This cap does not address Study/BioProject accessions that expand to many thousands of rows once fetched** (see `docs/KNOWN_ISSUES.md` K-019) — that remains a separate, open problem; a specific design for it (an ENA count-only pre-check, then either a dedicated output file per large accession or a size-limited flag file) was scoped during this pass but deliberately not built yet. (2) Several stale doc claims were corrected to match the actual code: the non-existent `pipeline_export.py` module, the file-structure listing (now `classify.py`/`fetchers.py`/`outputs.py`), the missing download endpoint in the API table, `CLAUDE.md`'s description of the removed `GalaxyClient` class, and `DECISIONS.md` D-013 (now marked superseded). Full detail in `docs/KNOWN_ISSUES.md` K-024 through K-028 and `CHANGELOG.md`.
>
> **P5 fixed (2026-07-07)**: the web app's NCBI API key load was CWD-relative (`Path("config.json")`, resolved against wherever the process happened to be started from) rather than deploy-safe — harmless today by accident of how the app is launched, but silently fragile on a hosting platform with a different working directory. Now an `NCBI_API_KEY` environment variable takes priority (process-wide, immune to CWD), with the `config.json` fallback resolved via an absolute path next to `ena_pipeline.py` itself; a startup warning now prints if no key resolves at all, so a misconfigured deploy is visible immediately instead of only showing up later as slower Entrez fetches. See `docs/KNOWN_ISSUES.md` K-025.
>
> **P1 fully fixed (2026-07-08)**: the 2026-07-06 invite-code gate closed the unlimited-accounts angle of the trial-limit bypass, but `POST /auth/signup` still returned the real verification token in its response body — any client could self-verify with zero inbox access, and the original bypass would return in full if the invite gate were ever left unconfigured. A `config.DEV_MODE` flag (default off) now gates that: the token is only ever included in the HTTP response when `DEV_MODE` is explicitly true (local dev/tests only). The token is still printed server-side unconditionally, since that's currently the only way a beta operator can relay a verification link to a hand-invited tester without a live email service — server logs are operator-only access, not the remote-client surface this fix closes. See `docs/KNOWN_ISSUES.md` K-022 (now fully Fixed) and `DECISIONS.md` D-023.
>
> **Task 2 real-messy-file stress test done (2026-07-14)**: 4 real supplementary-style files were run through the actual running web app (multipart upload, real auth, live ENA/NCBI/UniProt fetches) — the Task 2 work `PHASE1_BRIEF.md` requires, distinct from the 2026-07-05 synthetic-coverage groundwork above. It found **two silent failures** in the Excel reader (`ena_pipeline.py::read_excel()`), both from extracting accessions with an anchored, whole-cell `ACCESSION_PATTERN.match()`: multi-accession cells silently kept only the first accession, and accessions embedded in prose were dropped entirely (a mixed-world file's 8 accessions collapsed to 1, then the job ended a bare `failed`). Both are now **fixed** — extraction uses `ACCESSION_PATTERN.findall()` per cell with `expected_species` re-keyed per accession, and job `status_detail` now surfaces the outcome so a failed job is never silent. Verified with a regression suite written red-first (`tests/test_messy_file_extraction.py`) — 180 tests total passing — and live re-submission (messy1 10→21, messy3 1→8, both `completed`). One low-severity limitation deferred: non-English species headers / common names are silently not verified (accession extraction is unaffected). Scanned-image PDFs (K-008) and text PDFs (K-007) remain **untested**, not passed — all 4 files are `.xlsx`. Full detail in `TASK2_STRESS_TEST_REPORT.md`, `CHANGELOG.md`, and `docs/KNOWN_ISSUES.md` K-029/K-030/K-031.

---

## Running the Script (Phase 1 — Available Now)

```bash
# Setup (once)
cd ~/Desktop/ena_pipeline
python3 -m venv venv
source venv/bin/activate
pip install requests pandas openpyxl pymupdf

# Single file
python3 ena_pipeline.py --input your_file.xlsx

# Multiple files in parallel (up to 10)
python3 ena_pipeline.py --input file1.xlsx file2.docx file3.pdf

# With Galaxy submission
python3 ena_pipeline.py --input file.xlsx --galaxy --workflow "My Workflow"

# Resume interrupted run
python3 ena_pipeline.py --input file.xlsx --resume
```

---

## Running the Web App (Phase 3 — Local Development)

```bash
# Setup (once)
cd /path/to/nucleva
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp config_template.json config.json
# Edit config.json — add your secret key

# Start the server
uvicorn app.main:app --reload --port 8089

# API docs (auto-generated)
open http://127.0.0.1:8089/docs
```

---

## API Endpoints (Day 3)

### Authentication
| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/auth/signup` | No | Register. Returns verification link (printed to console in dev mode) |
| GET | `/auth/verify?token=...` | No | Activate account via email token |
| POST | `/auth/login` | No | Returns signed JWT |
| GET | `/auth/me` | Bearer JWT | Current user profile + trial status |

### Jobs
| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/jobs/submit` | Bearer JWT | Upload file → parse → classify → create job. Enforces 5-run trial limit |
| GET | `/jobs/{job_id}` | Bearer JWT | Status + metadata for one job |
| GET | `/jobs/` | Bearer JWT | All jobs for current user |
| GET | `/jobs/{job_id}/download/{filetype}` | Bearer JWT | Download the job's `excel` or `fasta` output file |

### System
| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | No | `{"status": "healthy"}` |

---

## Technology Stack

| Layer | Choice |
|---|---|
| Core pipeline | Python 3.10+ |
| HTTP / concurrency | `requests` + `ThreadPoolExecutor` |
| Data | `pandas`, `openpyxl` |
| Document parsing | `zipfile` + `xml.etree` (.docx), `pymupdf` (.pdf) |
| Web framework | FastAPI + Uvicorn |
| Database | SQLite via SQLAlchemy (development) |
| Auth | JWT (`python-jose`) + bcrypt |
| Galaxy integration | Custom REST client + optional `bioblend` |

---

## File Structure

```
ena_pipeline/               ← Phase 1 script (standalone)
├── ena_pipeline.py
├── galaxy_bridge.py
├── config.json             ← NEVER share
└── config_template.json

nucleva/                    ← Phase 3 web app
├── config.json             ← NEVER share
├── config_template.json
├── requirements.txt
├── nucleva.db              ← Auto-created
├── uploads/                ← Per-user uploaded files
└── app/
    ├── main.py
    ├── config.py
    ├── database.py
    ├── models.py
    ├── auth.py
    ├── schemas.py
    ├── routers/
    │   ├── auth.py
    │   └── jobs.py
    └── pipeline/
        ├── classify.py     ← World 1/2/3 classification (reuses ena_pipeline.py)
        ├── fetchers.py     ← Fetch bridge (reuses ena_pipeline.py's fetch dispatch)
        ├── outputs.py      ← Excel/FASTA output generation per job
        └── runner.py       ← Job orchestration (BackgroundTasks, trial accounting)
```

---

## Security

- Passwords hashed with bcrypt (never stored in plain text)
- JWT sessions signed with HS256, configurable expiry
- Email verification required before login
- Trial limits enforced server-side (cannot be bypassed by client)
- File uploads: extension whitelist + filename sanitization
- All secrets in `config.json` (gitignored) — never in code
- All job queries filter by `user_id` — users can only see their own data

---

## Terms & Data Ownership

**NUCLEVA is a pipeline tool that retrieves sequence data from public repositories. NUCLEVA does not own, claim copyright over, or license the retrieved biological sequence data.**

- **Software ownership:** The NUCLEVA software application, code, interface designs, and pipeline logic are owned by **Eesha Joshi** (© 2026 Eesha Joshi. All rights reserved).
- **Sequence data ownership:** All genomic, transcriptomic, proteomic, and scientific data retrieved through NUCLEVA originates from third-party public repositories (NCBI, ENA, DDBJ, UniProt) and belongs to the public domain or is distributed under their respective source licenses (e.g. CC BY 4.0).
- Users of NUCLEVA are solely responsible for complying with the licensing terms, attribution guidelines, and copyright notices of the respective source databases.
- For more details, see the full [TERMS_OF_SERVICE.md](TERMS_OF_SERVICE.md).

---

## Cross-References

- [`PROJECT_HISTORY.md`](PROJECT_HISTORY.md) — full development narrative
- [`DECISIONS.md`](DECISIONS.md) — reasoning behind every major choice
- [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md) — active bugs and gaps
- [`docs/SECURITY.md`](docs/SECURITY.md) — credential and key management
- [`TERMS_OF_SERVICE.md`](TERMS_OF_SERVICE.md) — software license and sequence data disclaimer

