# PROJECT_HISTORY.md — Chronological Development Diary

This is the complete narrative history of the project, reconstructed from the full development conversation. It is organized into sessions based on natural breaks in the work. Each session covers the problem being solved, the thought process, alternatives considered, the decision made, and the outcome. This document is intentionally detailed and repetitive where repetition preserves the reasoning behind a decision.

This is an independent personal project belonging solely to its owner. No institutional or third-party affiliation is recorded or implied anywhere in this history.

---

## Session 1 — Origin and First Working Script

### Problem
The project owner's workflow, before this tool existed: select a research paper → extract sample accession numbers from its datasets → manually look each one up in a browser-based database (ENA) to find its Run Accession Number → feed that into a pre-built workflow in the Galaxy bioinformatics platform for analysis. This was being done **manually, one accession at a time**, against a real dataset of roughly 178 samples.

### Thought Process
General pipeline-building options were discussed first (karyotype/image analysis pipelines, frameworks like Snakemake/Nextflow/Galaxy/CWL), but the actual need was narrower and more concrete once clarified: automate the ENA lookup step specifically, not build an image-analysis pipeline.

### Decision
Build a Python script that:
1. Reads an Excel file of sample accession numbers.
2. Queries the ENA Portal API for each one.
3. Outputs run accessions and metadata to a new Excel file with multiple sheets.
4. Optionally submits results to Galaxy via the `bioblend` library.

### Implementation
First version of `ena_pipeline.py` created. The ENA Portal API endpoint pattern used (`https://www.ebi.ac.uk/ena/portal/api/filereport?accession=...`) was confirmed to be the same underlying data source as the manual browser URL previously being used, just accessed programmatically. Initial output: 3 sheets (Run Accessions, Summary, For Galaxy).

### Outcome
An early miscount bug occurred — only 97 accessions were reported when the file actually had ~177–178. Root cause: only the first portion of the file's output had been read, not the complete file. Fixed by re-reading the file fully; the script's own logic was unaffected since it reads dynamically regardless of row count.

### Lessons Learned
- Always verify row counts against the full file output, not a partial read.
- The user reliably caught output-correctness issues themselves and reported them precisely — their corrections should be treated as accurate ground truth.

---

## Session 1 (continued) — Accession Format Generalization

### Problem
It was pointed out that accession numbers will not always start with `SAMN` — different databases issue different prefixes for conceptually equivalent data.

### Decision
Expanded the accession-matching pattern to cover all known INSDC BioSample/SRA prefixes available at the time: `SAMN`, `SAME`, `SAMD` (BioSample); `ERS`, `SRS`, `DRS` (Sample); `ERX`, `SRX`, `DRX` (Experiment); `ERR`, `SRR`, `DRR` (Run); `PRJNA`, `PRJEB`, `PRJD` (Project/Study).

### Outcome
The script was updated to detect any of these generically, printing a warning for skipped/non-matching rows instead of silently dropping them.

---

## Session 1 (continued) — Step-by-Step Execution Guidance

### Problem
The project owner stated plainly: not a CS student, never done anything like this before, needs guidance from absolute beginning to end.

### Decision
A permanent mode of operation for this project was adopted from this point forward: one terminal command at a time, explain what each command does and why, describe what success and failure look like, and wait for confirmation before giving the next step. (This is now codified as a standing instruction in `CLAUDE.md`.)

### Implementation
A full Windows-based guide was written first (Python installation with the "Add to PATH" checkbox, Command Prompt navigation, `pip install`, running the script). It then became clear the user was on **macOS**, requiring a full rewrite: Terminal instead of Command Prompt, `python3`/`pip3` instead of `python`/`pip`, `~/Desktop/ena_pipeline`-style paths, and Mac-specific troubleshooting guidance.

### Lessons Learned
- Confirm the operating system **before** writing detailed terminal instructions, to avoid a wasted full rewrite.

---

## Session 1 (continued) — Parallelization (18 Hours Down to 2–4 Minutes)

### Problem
The original sequential script estimated roughly **18 hours** to finish processing all samples — one request at a time, with a fixed delay between requests, compounded by inherently slow API response times at that volume.

### Alternatives Considered
No serious alternative to threaded concurrency was discussed — since the task is I/O-bound (waiting on network responses, not CPU work), parallel HTTP requests via `ThreadPoolExecutor` was the immediately obvious and correct fix.

### Decision
Rewrite the fetch logic with:
- 15 parallel workers (`ThreadPoolExecutor`)
- Up to 3 retries per accession with a short delay between attempts
- A resume-from-checkpoint capability
- A live progress bar with an estimated time remaining

### Outcome
Runtime dropped from an estimated ~18 hours to a real, observed **2–4 minutes** for ~178 samples. This concurrency model became permanent for the rest of the project.

### Performance Numbers (confirmed later in real runs)
- 177 of 177 samples resolved in 2 seconds on a clean Excel file.
- 493 of 493 samples processed in a few minutes on a large, messy file, with the NCBI SRA fallback successfully catching 60 of them that ENA alone did not have.

---

## Session 1 (continued) — macOS Python Environment Setup

### Problem
The user's Mac had Python 3.6.9 pre-installed — far too old for the script (later features require Python 3.9+ for certain syntax, and 3.10+ for some type-hint forms used subsequently).

### Process (preserved in detail because this exact sequence recurs as the standing setup procedure)
1. Installed Homebrew.
2. `brew install python3` → installed a modern Python (3.14 at the time).
3. Terminal still reported the old 3.6.9 — the system `PATH` had not been updated to prefer the new install. Fixed by appending the correct Homebrew Python path to the shell profile and re-sourcing it.
4. Confirmed `python3 --version` then correctly reported the new version.
5. A direct `pip3 install` attempt failed due to macOS's "externally managed environment" protection on newer Python installs.
6. **Resolution: use a virtual environment.** `python3 -m venv venv` followed by `source venv/bin/activate` inside the project folder, then `pip install` (without the `3` suffix, since it's now running inside the activated venv) for all dependencies.

### Outcome — Standing Operating Procedure
From this point on, every future session only requires:
```
cd ~/Desktop/ena_pipeline
source venv/bin/activate
python3 ena_pipeline.py --input <file>
```
Homebrew installation, Python installation, virtual-environment creation, and first-time library installation are all one-time-only steps. This procedure is documented permanently in `README.md`.

---

## Session 2 — Species Verification Feature

### Problem
The working dataset was assumed to be entirely one species (*Bos indicus*), but there was no way to actually verify that every sample in a file matched the expected species — a real risk if working with mixed-species datasets pulled from multiple papers.

### Thought Process and Clarification
An initial design proposed a `--species "Bos indicus"` command-line flag. This was redirected: the expected species should be **read from the input file itself** (a column), not typed manually on every run, since real datasets may mix species within a single file. The exact desired logic was clarified precisely:
- Always fetch and display the species from the database, regardless of anything else.
- If the file provides an expected species (via a column), compare it against the database's answer and flag mismatches.
- If the file provides no species information, just show what was found — no verification needed in that case.
- **A subspecies must count as a match** — e.g. a database answer of `Bos indicus indicus` should count as matching an expected `Bos indicus`, not be flagged as a mismatch.

### Decision
Implement a `species_match()` function using case-insensitive, "starts-with"-based comparison in both directions, so a subspecies relationship matches correctly regardless of which side is more specific. Add `species_in_db`, `expected_species`, and `species_match` fields to every result row. New output sheets added: Species Breakdown, Species Mismatch.

### Outcome
Verified later on a real 493-sample file: **341 mismatches were caught** — samples the source file had labeled as one species, but which the database actually reported as a different species. This single test validated the entire feature's real-world purpose.

### Lessons Learned
- This feature later became a core part of the tool's value proposition: catching species contamination/mislabeling before it corrupts downstream analysis.

---

## Session 2 (continued) — Multi-Database Support (Toward Full INSDC Coverage)

### Problem
A question arose about extending lookups beyond ENA to other geographic database mirrors, since some samples might not be present in ENA depending on where they were originally submitted.

### Decision
Implement and explain the full INSDC fallback chain:
```
Try ENA (Europe) first
   → if not found, try NCBI SRA (USA)
      → if not found, try DDBJ (Japan)
         → if not found anywhere, mark NOT_FOUND
```
This specific order was chosen deliberately: ENA first because its API is fastest and its metadata most complete for international datasets; NCBI second because it is the largest database and strongest for USA-submitted samples; DDBJ third because it is the rarest case, catching only samples submitted directly through Japan.

### Outcome
This 3-database fallback chain (`query_ena`, `query_ncbi`, `query_ddbj`, tried strictly in that order inside `fetch_one`) became permanent. It was later verified live: in the 493-sample test file, the NCBI fallback successfully resolved 60 samples that ENA alone did not have.

---

## Session 2 (continued) — The Product/Business Pivot Discussion

### Problem
A direct question was raised: can this be turned into an interface that could be sold?

### Thought Process
It was reflected back that the tool solves a genuinely broad problem — population genetics, cancer genomics, microbiology, plant biology, agriculture and livestock research, and more all rely on exactly this kind of public sequencing data lookup. Clarifying questions were asked about target users, pricing model, and whether any third party should be involved.

### Decisions Made
1. **Not a niche tool** — broad bioinformatics applications, not limited to any one specific subfield.
2. **No privacy concern about the input data itself** — accession numbers are already public information.
3. **Time savings alone justifies adoption** — installing a tool that saves days of manual work is an easy sell on its own merits.
4. **The idea would not be disclosed publicly yet.** Plan: build a basic working model first, consider intellectual-property protection, then validate with selected early reviewers for credibility — without revealing the full product vision prematurely.
5. **Solo development for now** (no reliable technical co-founder available at the time); plan to bring in frontend/collaborator help later, once the backend logic is proven solid.

### Honest Counsel Given (preserved because it directly shaped later decisions)
- Software patents are weak and difficult to obtain in many jurisdictions; copyright (automatic upon creation) and trade secrecy are the practical, available protections — not patents.
- The realistic competitive moat is being first to market, having a genuinely seamless Galaxy integration, and an ongoing feedback loop with real users — not the source code itself, which a sufficiently skilled bioinformatician could approximately reverse-engineer given enough time.

### Outcome
This conversation directly shaped the later security decision to separate API keys into a gitignored config file (Session 5) and the privacy architecture discussed in Session 4.

---

## Session 2 (continued) — Per-File Species Plus Triple-Database, Combined

### Problem
Following both the species-verification and multi-database decisions, the next step was to combine them: read expected species from the file itself (not a CLI flag) **and** query all three databases in sequence.

### Decision
Build the most complete version of the script to date, combining: automatic species-column detection, subspecies-aware match logic, and the ENA → NCBI → DDBJ fallback chain, in one coherent script.

### Outcome
This became the baseline "complete" Phase 1 script that all subsequent work in the project builds on top of.

---

## Session 3 — Mac Setup Execution and First Successful Real Run

### Process
The full setup sequence was executed step by step (folder creation, virtual environment, dependency installation). The very first real run against the actual 177-sample dataset produced:
```
✓ 177/177 found, completed in roughly 2 seconds
✓ All confirmed Bos indicus (verified once a species column was added in a later step)
✓ Output file generated with all expected sheets
```

### Outcome — First Confirmed End-to-End Success
This was the first fully verified, real, end-to-end success of Phase 1 against real research data, rather than only against test/synthetic input.

---

## Session 3 (continued) — Real-World File Variety Testing

### Problem
It needed to be confirmed that the pipeline generalizes beyond the first clean test file. Two additional real files were tested:
1. A 493-sample file with **mixed species**, not exclusively *Bos indicus*.
2. A file **directly exported from a source database without any manual editing** — containing a messy header structure: a title/description occupying row 0, with the real column headers buried in row 1, BioSample IDs sitting under an auto-generated column label like `Unnamed: 7`, and species information under `Unnamed: 3`.

### Decision
The second file exposed a genuine gap: the original column-detection logic only checked column **names**, not headers that had been shifted or buried by an irregular file structure. The explicit principle adopted going forward: **not everyone will follow the same pattern when producing a sample-set file — some will export directly from a source without editing anything at all**, and the pipeline must handle that gracefully.

### Implementation
The Excel reader was rewritten to:
1. Attempt a standard load first (headers assumed to be in row 0).
2. If no accession column is found that way, scan the file row by row (loaded with no assumed header) to locate the row whose content looks like real column headers (containing words like "biosample," "accession," or "sample id"), and reload using that row as the header.
3. Detect the species column the same dual way: by exact column name first, then by **content pattern** — if more than half the values in a column match a "Capitalized word, lowercase word" shape (i.e., looks like "Genus species"), treat that column as the species column even if its name is an auto-generated placeholder.
4. **Prefer BioSample-style IDs over run accessions** when a file happens to contain both, since BioSample IDs are the more useful primary identifier to carry through the rest of the pipeline.

### Outcome
Both files were processed successfully: 493 of 493 samples handled, 492 found (only 1 genuinely missing from all three databases), 341 species mismatches correctly flagged, and the messy directly-exported file was parsed correctly with zero manual configuration required from the user.

### Lessons Learned
- Real-world files will violate almost every formatting assumption that seems reasonable in theory. Detection logic must always have a content-based fallback, never rely purely on structural assumptions like "headers are in row 0."

---

## Session 4 — File Type Expansion (Word, PDF, Plain Text)

### Problem
It was pointed out that accession lists will not always arrive as Excel files — sometimes a Word document or PDF, and not always organized as a table.

### Implementation
Added dedicated readers for `.docx`, `.pdf`, and `.txt`, unified behind a single router function that dispatches based on file extension. The Word and PDF readers scan the document's full text for accession patterns and for nearby species mentions (text like `"Organism: Homo sapiens"`).

### Bug Found and Fixed
The first real Word-document test extracted a species value of `"Homo sapiens Accession"` instead of the correct `"Homo sapiens"` — the word "Accession" from an adjacent line had bled into the regex match. Fixed by tightening the species-text pattern's boundary handling so it stops cleanly at the end of the actual species name.

### Outcome — Verified
- Word document test: 80 of 80 accessions extracted correctly, species correctly identified as `"Homo sapiens"` after the fix, all successfully resolved via ENA.
- PDF support was added using the same underlying text-scanning logic but had only been **syntax-verified, not yet tested against a real PDF file**, at this point in the project (see `docs/KNOWN_ISSUES.md` for current status).
- The PDF library dependency was deliberately kept **lazily imported only inside the PDF-reading function**, so that users who never work with PDF files are not required to install that library at all. This remained true through later edits and was explicitly re-verified during the Session 4 solidification pass below.

---

## Session 4 (continued) — "Solidify Phase 1" Checkpoint

### Problem
New feature work was deliberately paused with the explicit reasoning: the first phase of the pipeline is already useful enough on its own — it should be fully solidified before any further features (specifically Galaxy integration, referred to from here on as "Phase 2") are added.

### Process
A full review pass confirmed: Excel reading (177/177 on the clean file), Word-document reading (80/80, with the species-extraction bug fix confirmed), PDF lazy-import behavior, all three databases working with retry logic, species verification with correct subspecies matching, resume/checkpoint capability, a 6-sheet output structure, and a clean function set with no leftover dead code from earlier iterations.

### Outcome
This checkpoint became the reference point described from then on as "Phase 1 — Solidified." All later Phase 1 work (the mixed accession-type system, World 2/World 3 support) builds directly on top of this baseline rather than rewriting it.

---

## Session 4 (continued) — Web App vs. Desktop App Decision

### Problem
A direct strategic question was asked: should this eventually become a web interface, or a desktop application similar to established bioinformatics desktop tools (e.g. phylogenetics software like MEGA)?

### Alternatives Considered

| Factor | Desktop app | Web app |
|---|---|---|
| Installation friction | High — user must download, install, and trust an executable | Low — visit a URL |
| Updates | Manual reinstall required for every version | Instant for every user simultaneously |
| Cross-platform support | Separate builds needed per OS | Automatic |
| Fit with the tool's actual nature | Poor — the tool is fundamentally "internet in, internet out" (API calls to multiple external databases) | Strong |
| Ecosystem precedent | Desktop tools tend to do heavy local computation on large local files | The comparable existing tools in this space (database browsers, workflow platforms) are themselves all web-based |

### Decision
**Web app**, starting deliberately small: a minimal version with just an upload form that runs the script and returns the output Excel, with no user accounts at all initially. The reasoning: the tool inherently depends on network access to external databases, produces a small output file, and the entire surrounding ecosystem for this kind of task is web-based — a desktop app would feel out of place to the people most likely to use it.

### Caveat Explicitly Raised
Choosing a web app means taking on hosting costs, uptime responsibility, and direct responsibility for user data privacy — this tradeoff was flagged clearly before proceeding rather than glossed over.

---

## Session 4 (continued) — Privacy Architecture Decision

### Problem
A specific privacy requirement was stated: no other user should be able to see what kind of data anyone else is analyzing (so they cannot reverse-engineer the underlying approach by observing usage patterns), but as the founder, full access to everything should still be available — while still maintaining genuine user privacy.

### Tension Identified
These two requirements are in direct, explicit tension: founder access to everything cannot coexist with an absolute claim that "no one else can ever see it." This tension was named directly rather than glossed over.

### Decision (How the Tension Was Resolved)
- The underlying data itself (accession numbers, species names) is **already public** information — published openly on the source databases. The actually sensitive thing is not the data, but the **association between a specific user account and which particular combination of public data points they are investigating** — that combination reveals their research direction.
- Architecture: standard row-level access control. Separate `users`, `jobs`, and `results` records, every record keyed by a `user_id`. The application only ever queries records belonging to the currently logged-in user.
- A founder-facing dashboard should only ever surface **aggregate** statistics (total users, total jobs run, geographic distribution of usage, error/crash logs) and should **never** surface any individual user's actual research content. This protects users, and also protects the founder from both liability and the temptation to look.
- Location tracking, if implemented, should use **IP-derived country/city only**, never precise device GPS — sufficient for the stated goal of understanding where the tool is being used geographically, without the trust cost of requesting device-location permissions for what otherwise feels like an offline lookup tool.
- Persistence: results should **always be saved**, not auto-deleted after each session — users reasonably expect to come back and find their past results later.

### Outcome
This produced the subsequent decision (Session 5) to build email-and-password authentication with a small number of free trial runs per account, persistent per-account history, and an admin dashboard intentionally limited to aggregate statistics only.

---

## Session 5 — Web App Build Begins

### Decision — Technology Stack

| Layer | Choice | Reasoning |
|---|---|---|
| Backend | Python + FastAPI | Reuses the existing Python pipeline logic directly; automatically generates API documentation; free |
| Database | SQLite, for now | Zero setup, file-based; can migrate to a hosted Postgres database later once scale requires it |
| Authentication | FastAPI plus JWT tokens | Industry-standard approach, free, secure |
| Email verification | SMTP (e.g. via a free email provider tier) | Sufficient volume for an early beta |
| Frontend | Plain HTML/CSS/JS first | Faster to build initially; a richer framework can be introduced later if needed |
| File storage | Local folder structure organized by user ID | Free, simple, can migrate to cloud storage later |
| Hosting | Explicitly deferred | Stated priority: finish and test the model locally first, defer all hosting decisions until ready to launch a beta, since there is no budget for hosting yet |

### Build Plan (Staged)
1. Project structure and database models.
2. Authentication system (signup, email verification, login).
3. A core API wrapper around the existing pipeline logic.
4. Trial-limit logic (a fixed number of free runs per account).
5. A simple frontend.
6. Full local end-to-end testing.
7. Per-user Galaxy connector integration.

### Implementation Progress in This Session
- Database models were created: a `User` record (covering id, email, hashed password, verification status and token, trial runs used, trial limit defaulting to 5, active status, creation timestamp, last login, and country) and a `Job` record (covering id, user id, filename, status, sample count, found/not-found/mismatch counts, output path, error message, duration, and timestamps), using SQLAlchemy with SQLite.
- An authentication module was created: password hashing, JWT token creation and decoding, email-verification-token generation, a development-mode fallback that prints the verification link to the console when no real email service is configured, plus the supporting create/verify/authenticate/check-trial/increment-trial functions.

### Status at End of Session
**This session was interrupted before the actual web server was built.** No server entry point exists. No frontend exists. This is exactly the point that was later revisited when work resumed on the web app — see Session 6.

---

## Session 6 — Resuming the Web App, and a Strategic Redirect

### Problem
An attempt to open a URL for the (non-existent) web app produced a "page not found" result, followed by a request to resume from wherever the previous session had left off.

### Clarification Given
Nothing was broken — there was simply no running server yet, because the server entry point had never been built in the previous session. The database models and authentication module existed; the server and frontend did not.

### Redirect
Rather than continuing the web app build blindly, priorities were explicitly redirected: **first revisit and properly test the Galaxy workflow integration**, since two real Galaxy workflow files had been provided and needed deep analysis before any further web-app work made sense. The web app build was paused at this point and was effectively superseded by the strategic re-evaluation that followed in Session 8.

---

## Session 7 — Galaxy Workflow Analysis

### Problem
Two real Galaxy workflow files (in Galaxy's `.ga` JSON-based export format) were provided, with a request to determine exactly what inputs each one needs so the pipeline's output could eventually be matched to them automatically.

### Process
Both workflow files were parsed directly as JSON. The first workflow was identified as an **RNA-seq differential expression workflow**: raw accession numbers flow through a download step, then trimming, then quality control, then quantification, then a differential-expression statistics step at the end. Its input requirements were mapped out field by field:

| Step | Label | Type | Meaning |
|---|---|---|---|
| 0 | SRR column | Text | Which column of the sample table contains run accessions |
| 1 | Factorization/sampling column | Text | Which column contains sample names or experimental groups |
| 2 | File delimiter | Text | The separator character used in the sample table file |
| 3 | SampleTable | Tabular file | The actual sample table — must be plain text (`.tsv`/`.tabular`/`.csv`), explicitly **not** `.xlsx` |
| 4 | "Acc numbers and sample names columns" | Text | Initially assumed (incorrectly) to want a combined two-number string; later confirmed by live testing to actually just want the accession column number again |
| 5 | "GDF" (gene definition file) | `.gtf` file | Gene annotation — confirmed by inspecting the workflow's underlying format requirement directly, which specifies `gtf` format despite the unusual on-screen label |
| 6 | Reference genome | `.fasta` file | The reference genome sequence |

The second workflow (an influenza-focused quality/assembly/alignment/variant-calling workflow) was identified as needing **actual FASTQ files** directly (paired-end R1/R2), rather than accepting plain accession numbers as text input.

### Key Realization
Both workflows' input requirements were things the pipeline already produces or can produce: the first workflow needs accession numbers as text plus a derivable sample table; the second needs FASTQ files, which the pipeline's database lookups already provide direct download links for.

### Outcome
A deliberate choice was made to validate everything **by hand, inside Galaxy's actual web interface**, before writing any automated connector code — explicitly stated as: no terminal commands for Galaxy submission yet, test step by step first.

---

## Session 7 (continued) — Manual Galaxy Test Run

### Problem
Confirm, by direct hands-on testing, that the first workflow actually accepts pipeline-style output in practice.

### Process (preserved in detail — every step revealed a real, useful constraint)
1. **Format constraint discovered firsthand**: Galaxy's "tabular" data type requires genuinely plain text (tab- or comma-separated). An `.xlsx` file is a compressed/binary format internally and **cannot** be used directly even though it visually resembles a table — it had to be exported as a comma-separated CSV first.
2. A small 9-sample test file was built directly from real pipeline output (the "For Galaxy" sheet of an actual results file).
3. **A data-quality issue was caught on review**: one row had a run accession but no sample name, which risked breaking the workflow's internal sample-renaming step. Resolved by either naming the row or removing it; the test set was ultimately trimmed down to just 4 samples for faster iteration and easier debugging.
4. The trimmed file uploaded successfully to Galaxy and was automatically recognized as valid tabular data.
5. The workflow's text fields were filled in with direct guidance, field by field, confirming column numbers and the delimiter character — and in the process, discovering that the "Acc numbers and sample names columns" field only accepted a single number, correcting the earlier assumption about its format. **This correction was only discoverable through live testing in Galaxy's actual interface, not from reading the workflow's JSON definition alone.**

### Reference Genome Acquisition Attempt and Failure
A small reference genome (FASTA) and gene annotation (GTF) file were needed for the cattle samples being tested, since a full genome (multi-gigabyte) is impractical for a quick test run.
1. A single small chromosome was identified as a practical-sized subset for testing (tens of megabytes rather than gigabytes).
2. An attempt was made to fetch both files directly into Galaxy via its own "fetch from URL" upload mechanism (so nothing needs to be downloaded to the local machine at all).
3. The GTF file uploaded successfully. **The FASTA file failed to download twice in a row**, using two different URL path variants on the same external source — both failures reported as a generic "failed to fetch URL" error from Galaxy's side.
4. An alternative source was investigated, but its equivalent file was a single multi-hundred-megabyte combined genome file with no convenient per-chromosome split, making it a worse fit for a quick test than the original source would have been if it had worked.
5. **Decision: pause the reference-file search for this session.** Real, useful progress had already been captured — the sample-table format was confirmed working, the workflow's parameter mappings were confirmed, and the GTF upload path was confirmed working. Continuing to chase a third download URL had diminishing returns for the time being. A specific, low-effort next step was identified for later: simply try downloading the same failed URL in an ordinary browser tab, to determine whether the failure was on the external source's side or specific to Galaxy's own server-side fetch mechanism.

### Lessons Learned
- **Live, hands-on testing inside Galaxy's actual interface reveals ground truth that static analysis of a workflow's exported definition file cannot** — the true behavior of at least one input field was only discoverable this way.
- **External bioinformatics file servers are not always reliably fetchable from a third-party server's own infrastructure (in this case, Galaxy's servers attempting an outbound fetch)** — this was treated as a real, recurring infrastructure risk worth designing around, not a one-off fluke. This directly motivated a later architectural pivot (see Session 10).
- Deliberately trimming a test dataset down to a handful of samples for faster iteration was the right call, and should be the default approach for any future workflow-validation work.

---

## Session 8 — Strategic Reset: An Honest Assessment

### Problem
A direct request was made for a brutally honest assessment of whether the project, specifically as a web app, was actually a good idea as currently conceived.

### Honest Assessment Given (preserved because it changed the project's direction)
- The **underlying tool** is genuinely strong: solid core logic, a smart multi-database fallback strategy, and a well-thought-out output structure.
- The **web app**, as conceived at that point, was not yet clearly justified: the source databases already have their own search interfaces, and a researcher who already knows what an accession number is also already knows how to use those interfaces directly. The tool's real differentiated value — bulk processing, species verification, and Galaxy integration — serves a narrower audience than "every bioinformatician everywhere."
- The "limited free trial, then pay" model had real unanswered questions: how much would anyone actually pay, why would they pay rather than simply running an equivalent script themselves if one were ever made available to them, and what would bring users back repeatedly rather than using it once and leaving.
- **The genuinely differentiated and defensible part of the idea is the Galaxy integration** — a fully seamless chain from raw accession numbers, through verification, directly into a triggered Galaxy workflow, with no manual steps in between, does not appear to exist anywhere else. That is the real opportunity, not the web wrapper around it.
- The time currently being saved (on the order of 30–60 minutes of manual lookup work) is meaningful but likely not yet "worth paying for" territory for most under-funded academic users. The version that would become genuinely compelling: upload one file, get back verified accessions, have a Galaxy workflow auto-trigger, and receive a downloadable final report — completely end to end, with zero manual steps anywhere in the chain.

### Follow-Up — "What Would Be the Absolute Best Thing to Do Right Now?"
The honest recommendation given: **stop building new features, start validating with real people.** Concretely:
1. Find a small number of real bioinformatics researchers.
2. Let them actually use the existing tool and observe how they use it, rather than just describing it to them.
3. Ask one open, honest question — what is the single most painful part of their current data-retrieval workflow — and listen rather than pitch a solution.
4. Let their actual answers determine whether a web app, a desktop tool, or a Galaxy-first integration is the right next investment, rather than continuing to build further on unvalidated assumptions.

### Code-Exposure Question, Resolved
A direct question was asked: would giving the tool to test users require giving away the source code? The answer given: **no**, with three concrete options laid out:
1. **Run it manually on their behalf** — they send a file, the pipeline is run by the owner, results are sent back. Zero code exposure, and the simplest path for early validation.
2. **A web interface only** — the code runs entirely server-side and is never visible to end users.
3. **A compiled/packaged executable** — harder to inspect or reverse-engineer, though not impossible.
Running it manually on users' behalf was recommended as the immediate next step.

### Multi-Tool Platform Ambition, Reality-Checked
A bigger idea was raised: connecting not just to Galaxy, but to other widely-used bioinformatics tools directly (a phylogenetics tool for tree-building, sequence-similarity search tools, quality-control and trimming tools, alignment tools), described as "the most used ones."

An honest mapping of feasibility was given:

| Tool category | What it does | Integration difficulty |
|---|---|---|
| Galaxy | Workflow execution, alignment, variant calling | Has a usable API; partially built already |
| Phylogenetic tree-building desktop software | Builds evolutionary trees from sequence data | No API exists at all — desktop-only, cannot be connected to programmatically under any circumstance |
| Sequence-similarity search | Compares sequences against large databases | A usable API exists |
| Quality-control/trimming tools (it was specifically noted that one particular trimming tool is what's actually used in practice, more than its more commonly-cited alternative) | Cleans and filters raw sequencing reads | Needs server-side execution to integrate directly |
| Alignment tools | Maps reads onto a reference genome | Heavy compute requirement, not trivial to host |

**Key reframing**: Galaxy already runs most of these tools internally as installable tool steps. Building a deep, seamless connection to Galaxy gives equivalent results for most of these needs **through Galaxy itself**, without needing to separately integrate each tool one by one. The practical principle adopted: connect deeply and well to Galaxy, which in turn connects to nearly everything else needed — rather than trying to connect to every tool individually. This framing was confirmed as matching the actual intent behind the original idea.

### Downstream-Analysis Fork, Acknowledged
It was pointed out that what happens *after* alignment differs completely depending on the research type — variant calling, RNA-seq expression analysis, metagenomics, and epigenomics each use entirely different downstream tools and statistical approaches. A direct question was raised about which one to prioritize first. **This question was effectively answered later by building broad, format-driven workflow-type auto-detection (see Session 10) rather than committing upfront to supporting only one analysis type.**

### Funding Realism Discussion
A direct statement was made: there is ambition to build this at a much larger scale eventually, but that would require outside funding, so the immediate priority should be realistic and grounded. The concrete funding-readiness narrative discussed: *"Researchers upload one file and get a complete, verified, Galaxy-ready dataset in minutes instead of hours, used by real researchers across multiple locations."* A staged plan was agreed: first connect the pipeline cleanly to Galaxy and validate it with a handful of real researchers; second, build only the simple web wrapper (explicitly **not** the larger multi-tool platform yet); third, use that real, validated usage as the actual demonstration material in any future funding conversation.

---

## Session 9 — Resuming Galaxy Testing and Naming the Project

### Note on Continuity
This session resumed with prior context re-shared and a request to continue from where things had left off. Naming the project itself was also briefly discussed — several directional name candidates were proposed, but **no final name was settled on**; this remains an open item (see `TODO.md`).

### Status Audit Performed
A full, honest stage-by-stage status check was carried out at this point (this became the basis for the later `docs/KNOWN_ISSUES.md` content): Phase 1 (file reading, database querying, species verification, output generation) was confirmed solid and tested. Galaxy submission itself had been built but never actually run against a real Galaxy account. Workflow-type auto-detection, reference-genome auto-fetching, and sample-table auto-generation had **not been built at all yet** at this point in time.

---

## Session 10 — Building Workflow Detection, Reference Resolution, Sample Table Generation, and Galaxy Submission Together

### Problem
A request was made to build workflow-type auto-detection, reference-genome auto-fetching, sample-table generation, and Galaxy submission as one connected unit, since each depends on the others.

### Pre-Build Clarifications
- **If a species' reference genome cannot be found on the primary source (Ensembl)**: fall back to NCBI RefSeq first; only if that also fails, prompt for manual input as a last resort. This specific fallback ordering was an explicit preference stated upfront.
- **A real Galaxy API key was provided directly in conversation** to enable testing. **This key must now be treated as compromised and should be rotated** — see `docs/SECURITY.md` for full detail on why a key shared in a chat session should never be trusted as still-secret afterward.

### Implementation — A New Galaxy Integration Module
A dedicated module was built implementing four connected stages:

- **Workflow-type detection**: maps each sample's library-strategy field (already collected during Phase 1 lookups) to a workflow category — for example, an RNA-seq strategy maps to an RNA-seq-style workflow, a whole-genome-sequencing strategy maps to a variant-calling-style workflow, and so on — and separately tracks whether that workflow category even needs a reference genome/annotation at all.
- **Reference-genome resolution** (first version): queries the Ensembl REST API for genome and assembly information, builds download URLs for the genome sequence and gene-annotation files, falls back to the NCBI datasets API if Ensembl has nothing, and finally falls back to an interactive manual prompt if neither source has anything.
- **Sample-table generation**: builds a plain-text sample table directly from the pipeline's already-verified results (run accession, sample name, experimental condition, species, sequencing layout, library strategy).
- **A lightweight custom Galaxy API client plus an orchestration function** tying all four stages together: checking the connection, creating a new history, uploading text/URL/file-based datasets, submitting accessions to Galaxy's built-in read-download tool, listing and finding saved workflows by name, and invoking a workflow.

### Integration
The main pipeline's Galaxy-submission entry point was rewritten to call into this new module instead of an earlier, separate Galaxy-connector implementation. **Both the earlier and newer Galaxy-connector implementations currently coexist in the project folder** — see `docs/KNOWN_ISSUES.md` for the resulting ambiguity this creates.

### Outcome of the First Real Test
Running the pipeline with Galaxy submission enabled, against the real 177-sample dataset:
- Workflow-type detection correctly identified the samples' library strategy and mapped it to the appropriate workflow category.
- Reference-genome resolution **failed**: the specific species in the dataset (a zebu/indicine cattle subspecies) has no separate entry of its own in Ensembl's database, and the NCBI fallback also returned nothing for that exact species name. The system correctly fell through to its manual-prompt fallback — technically correct behavior, but not the desired fully-automatic outcome.

### Root Cause and First-Pass Fix
The specific cattle subspecies in question is conventionally mapped against the standard cattle reference genome used for the parent species, rather than having its own dedicated genome entry. This was fixed with a hardcoded mapping table translating that subspecies name (and a few similarly-related subspecies) to the parent species' Ensembl identifier, plus a correction to how the download filename itself was being constructed.

### Critical Pushback Received (This Shaped All Later Architecture)
After this subspecies-specific fix, the hardcoded-mapping approach was explicitly rejected as insufficiently general: this cannot just be built around this one particular species — real-world data is far more varied than that, and the tool needs to work generally, for any species, not just the ones used in the current test data.

### Honest Re-Diagnosis
The hardcoded-mapping approach was tested conceptually against a much broader set of species — humans, mice, pigs, chickens, zebrafish, a model plant species, rice, a bacterial pathogen species, fruit flies, dogs, horses, sheep, goats, salmon, honeybees, a malaria parasite species, yeast, and a common laboratory bacterium — revealing a deeper structural problem:
- **Ensembl's main database only covers a few hundred vertebrate and model-organism species.** Bacteria, plants, fungi, and many invertebrates live in **entirely separate Ensembl sub-databases** (covering bacteria, plants, fungi, invertebrate animals, and protists respectively) that were not being queried at all by the first-pass implementation.
- A species-by-species hardcoded mapping table would always be perpetually behind the true diversity of real-world data — it fundamentally does not scale to "any species."

### Architectural Pivot Decided
Two compounding changes, both directly motivated by the explicit demand for true generality:
1. **Query Galaxy's own built-in genome database first**, before attempting any external download at all. A Galaxy server typically has a few dozen of the most common reference genomes already pre-loaded locally. Using one of these means **zero download and zero upload are needed** — Galaxy simply uses its own existing local copy, identified by a short genome key (for example, a standard short identifier for the human genome or the mouse genome). This is both faster and far more reliable than depending on an external file server's availability.
2. If a genome is not built into Galaxy, fall through a **list of multiple Ensembl endpoints covering every relevant taxonomic kingdom** (the main vertebrate database, plus the separate bacteria, plants, fungi, invertebrate-animal, and protist databases) rather than only ever checking the single main vertebrate endpoint — then fall back further to NCBI RefSeq, and only as an absolute last resort, a manual prompt.

### Implementation
The original Ensembl-only reference-resolution function was replaced entirely with a new function implementing this five-strategy cascade, including a small built-in lookup table mapping roughly twenty common species to their respective Galaxy genome keys, and a list of all six kingdom-specific Ensembl API endpoints to try in sequence.

### Outstanding Issue Identified But Not Yet Fixed
The new reference-resolution function's first strategy needs an already-connected Galaxy client object in order to query Galaxy's own built-in genome list — but in the code as it stood at the time, **the reference-resolution stage runs before the stage that actually establishes the Galaxy connection.** The function call itself was updated to expect a connected client, but **the underlying ordering of the stages was not yet corrected** by the point this thread of work was paused.

### Decision to Defer
Work on this ordering fix was explicitly deferred, with attention redirected back to fully solidifying Phase 1 first. This reflects a deliberate, repeated project pattern: whenever a Phase 1 gap is discovered while working on Phase 2, pause Phase 2 polish, fix the Phase 1 gap completely first, and only then return to Phase 2. This is a standing process decision for this project, not an oversight, and should be respected by any future contributor.

---

## Session 11 — Phase 1 Generalization: Mixed Accession-Type Support

### Problem
A Word document was provided containing a completely different accession format than anything previously handled: GenBank-style nucleotide accessions (short letter-plus-digit codes with a version suffix), described as mitochondrial/gene sequences intended for phylogenetic analysis — not sequencing-run data at all.

### Process
1. It was confirmed directly, by testing, that the existing accession-matching pattern matched **zero** of these new accessions — the format was genuinely unrecognized by the pipeline as it stood.
2. It was clarified that these GenBank-style accessions are, broadly speaking, still "part of NCBI," but live in a **conceptually different database** within NCBI (the general Nucleotide/GenBank collection, queried via NCBI's Entrez system) than the sequencing-run data already being handled (queried via the existing ENA/NCBI/DDBJ portal APIs). This distinction was confirmed explicitly as real and important, not a meaningless technicality.
3. The scope was then deliberately escalated much further: a request was made to explore NCBI, ENA, and DDBJ in real depth and make the pipeline compatible with every kind of dataset these databases provide — accompanied by a detailed reference table covering genome assemblies, chromosomes, scaffolds, contigs, plain nucleotide sequences, messenger RNA, predicted transcripts, non-coding RNA, proteins, predicted proteins, UniProt proteins, viral genomes, and mitochondrial genomes.

### Research Conducted
It was confirmed, directly from official NCBI documentation, that there is one single, highly reliable structural rule distinguishing the two broad families of accessions: **RefSeq accessions always contain an underscore between their two-letter prefix and the following digits; INSDC/GenBank accessions never do.** This became the primary, most trustworthy signal used to separate the newly-needed accession family from the one already being handled. The complete table of RefSeq prefixes was confirmed (covering reference chromosomes, genomic regions, curated and predicted messenger RNA, curated and predicted non-coding RNA, curated and predicted proteins, and whole-genome shotgun sequences), along with the genome-assembly prefixes (one for RefSeq-curated assemblies, a different one for GenBank-submitted assemblies) and the general shape of whole-genome-shotgun contig accessions (a longer string of letters followed by a long run of digits).

### Decision — A "Worlds" Architecture
Rather than trying to stretch the existing single accession-matching system to cover everything at once, the system was deliberately split into separate conceptual "worlds," each with its own dedicated query path and its own output type:

- **World 1 — Sequencing run data** (the existing, already-working system): queried via the existing ENA/NCBI/DDBJ portal APIs, producing **FASTQ-style** output (raw sequencing reads and their metadata).
- **World 2 — Sequence record data**: RefSeq, GenBank nucleotide, genome assembly, and whole-genome-shotgun accessions, queried via NCBI's **Entrez** system instead, producing **FASTA-style** output (the actual assembled or curated sequence itself, plus its metadata).

### Scope Confirmed Before Building
Before writing any code, two scoping questions were explicitly asked and answered:
- For World 2 output: **FASTA sequence plus species/metadata only — no Galaxy integration for this yet.** Galaxy integration for this new data type was explicitly deferred to a later phase.
- Mixed-file support: **explicitly required.** A single file may contain any combination of World 1 and (later) World 2/World 3 accessions together, and the pipeline must classify and route each individual row on its own merits, rather than assuming an entire file is only ever one type.

### Implementation
- A single classification function was added that inspects an individual accession string and returns its specific fine-grained type (for example, distinguishing a BioSample accession from a run accession from a RefSeq record from a genome assembly from a plain GenBank nucleotide record), checked in a deliberate order from the most distinctive, least-ambiguous patterns down to the most general ones.
- The overall accession-detection pattern used for scanning whole files was expanded into one single combined pattern covering every known type at once.
- A new Entrez-based query function and corresponding per-accession fetch function were added for the new sequence-record world, deliberately built to return results in the same shape as the existing sequencing-run results, so that both worlds' results can coexist naturally in the same overall results table.
- A single routing function was introduced as the one and only dispatch point: it classifies an incoming accession, then calls the appropriate world-specific fetch function.
- The batch-level fetch orchestration was updated to classify the entire incoming batch up front and print a clear breakdown of how many accessions of each detected type were found, before starting any actual network requests.
- The results-saving logic was updated to split its output: sequencing-run results continue to go into the original main results sheet, while the new sequence-record results go into a dedicated new sheet; the summary sheet was updated to show separate counts per world; and a new step was added to write out an accompanying plain-text file containing every retrieved sequence-record's actual sequence data, since this output type did not exist before this point.

### Verification
A comprehensive test was run against every single example accession provided in the original reference table — one of each type, covering every RefSeq sub-type, a genome assembly, a plain GenBank nucleotide record, and a whole-genome-shotgun example — with **every single one classified correctly**, including when all of them were concatenated together into one mixed block of text and scanned as a single batch.

---

## Session 11 (continued) — UniProt Added as a Third World

### Problem
A refined version of the reference table was provided, explicitly calling out UniProt-style protein accessions as a distinct case not yet covered by anything built so far.

### Research Conducted
It was confirmed, directly from UniProt's own official documentation, the precise grammar of a valid UniProt accession: either six or ten alphanumeric characters, following one of two specific letter-and-digit patterns depending on length, and — critically — **UniProt accessions never include a version-number suffix**, whereas GenBank/INSDC nucleotide accessions **always** do. This distinction was identified as the single key fact needed to reliably tell the two formats apart, since on the surface they otherwise look deceptively similar (both being short combinations of letters and digits).

### Implementation
- A dedicated UniProt-matching pattern was added and folded into the single combined accession-detection pattern used for whole-file scanning.
- The classification function's internal ordering was adjusted so that a GenBank-style nucleotide record is only ever matched when a version-number suffix is actually present, and a UniProt-style record is only matched afterward, requiring the **absence** of any such suffix together with the correct UniProt length-and-pattern shape. This precise ordering is what makes the disambiguation between the two formats reliable in practice.
- A dedicated UniProt query function was added, using UniProt's own REST API — a completely separate host and API from anything used elsewhere in the pipeline — together with a corresponding per-accession fetch function returning organism, protein name, sequence length, and the protein's FASTA sequence.
- The single routing function was extended with a third branch for this new protein-record world.
- The results-saving logic was updated to fold this third world into the same sequence-record output sheet and accompanying sequence file used for the second world, since both represent non-run, non-FASTQ sequence data conceptually, with a dedicated UniProt-specific count line added to the summary sheet.

### Verification
The full classification test suite was re-run with UniProt examples added, plus an explicit **disambiguation check** deliberately pairing easily-confusable examples from each format against each other. Every case was classified correctly, confirming that the presence-or-absence of a version-number suffix reliably separates the two formats in every test case tried.

### Outcome
By the end of this thread of work, the core pipeline correctly classifies and handles every accession type explicitly listed across both versions of the reference table that had been provided, with verified-correct classification logic for every example given — though **live network behavior for the newer two worlds (the Entrez-based and UniProt-based lookups) had not yet been exercised against real, live network calls** at this point, only logic-tested. See `docs/KNOWN_ISSUES.md`.

---

## Session 12 — Multi-File Concurrency & Verification of World 3 (UniProt)

### Problem
The user wanted to process multiple datasets at the same time and verify the script changes against a batch of 6 real datasets containing sequencing run accessions and protein accessions.

### Implementation
- **Multi-File CLI Support**: The CLI arguments parser was updated to let `--input` accept multiple files at once.
- **ProcessPoolExecutor Integration**: The runner script was modularized to support running up to 10 files concurrently using Python's `ProcessPoolExecutor` in `run_many_files()`. This spawns separate OS processes to avoid Python Global Interpreter Lock (GIL) bottlenecks.
- **Independent Logging & Checkpoint Isolation**: Each parallel dataset process outputs logged lines prepended with its filename and maintains its own checkpoint file (`ena_pipeline_checkpoint_<safe_name>.json`) to prevent progress collisions.
- **Successful Concurrency & Live Network Testing**: Executed the pipeline concurrently on 6 Excel datasets (`samplefile1.xlsx` through `samplefile6.xlsx`) containing mixed datasets.
- **UniProt (World 3) Live Verification**: Verified that the live REST API client for UniProt works end-to-end, successfully querying the UniProt database, downloading organism metadata and FASTA sequences, and storing them in sequence sheet/FASTA files.

---

---

## Session 13 — Nucleva Web App: Day 1 Foundation

### Context
After completing the standalone `ena_pipeline.py` script (Sessions 1–12), the project pivoted to wrapping the pipeline's logic inside a proper multi-user web API. The project was given its final name: **Nucleva**. The motto: "© 2026 Eesha Joshi. All rights reserved. Day 1 starts now."

### Goal
Build the complete Day 1 Foundation in a new, clean project directory at `/scratch/nucleva/`. Deliverables: copyright notices in all files, project folder structure, database models, FastAPI skeleton, config management, and a health check endpoint.

### Implementation
- **Project structure created**: `nucleva/app/`, `nucleva/app/routers/`, `nucleva/venv/`
- **`config.json`**: Runtime secrets file (gitignored) loaded by Pydantic Settings at startup. Stores `secret_key`, `access_token_expire_minutes`, `ncbi.api_key`, `galaxy.url`, `galaxy.api_key`.
- **`config_template.json`**: Safe copy-and-fill version with placeholders; safe to commit to source control.
- **`requirements.txt`**: FastAPI, Uvicorn, SQLAlchemy, passlib[bcrypt], python-jose, Pydantic, python-multipart.
- **`app/config.py`**: Reads `config.json` via a custom Pydantic `Settings` class. Falls back gracefully if keys are missing.
- **`app/database.py`**: SQLAlchemy engine (`nucleva.db`, SQLite), declarative Base, `get_db()` dependency generator for FastAPI dependency injection.
- **`app/models.py`**: Two ORM models:
  - `User`: email (unique), hashed_password, is_verified, verification_token, trial_runs_used, trial_limit (default 5), is_active, created_at, last_login, country.
  - `Job`: user_id (FK), filename, status (pending/running/completed/failed), sample_count, found_count, not_found_count, mismatch_count, output_path, error_message, duration_seconds, created_at, updated_at.
- **`app/auth.py`**: bcrypt password hashing/verification (direct bcrypt, not passlib), JWT signing/decoding (HS256), `generate_verification_token()`, `check_trial_runs()`, `increment_trial_runs()`.
- **`app/main.py`**: FastAPI app with lifespan hook (creates all tables on startup), health check endpoint at `/health`, welcome endpoint at `/`.

### Verification
- Python virtual environment created and all dependencies installed successfully.
- Server started with `uvicorn app.main:app --reload`.
- `nucleva.db` SQLite file created automatically on first startup.
- `GET /health` returned `{"status": "healthy", "project": "Nucleva", "copyright": "© 2026 Eesha Joshi. All rights reserved."}` ✅

---

## Session 14 — Nucleva Web App: Day 2 Authentication System

### Goal
Build the complete user authentication flow as API endpoints: sign up, email verification, login, and viewing your own profile.

### Implementation
- **`app/schemas.py`**: Pydantic v2 validation models for:
  - `SignupRequest` (email, password with min-length 8 enforcement)
  - `LoginRequest` (email, password)
  - `TokenResponse` (access_token, token_type)
  - `UserResponse` (id, email, is_verified, trial_runs_used, trial_limit, created_at)
- **`app/routers/auth.py`**: Four endpoints:
  - `POST /auth/signup`: Validates email not already used → hashes password → generates UUID verification token → creates User record → prints verification URL to console (real email sending deferred to Day 5).
  - `GET /auth/verify?token=...`: Looks up token in DB → sets `is_verified=True` → clears token.
  - `POST /auth/login`: Checks email exists, is verified, and password matches → returns signed JWT.
  - `GET /auth/me`: Dependency-injected `get_current_user()` reads Bearer token from Authorization header → decodes JWT → looks up user → returns `UserResponse`.
- **`app/main.py`**: Auth router registered at `/auth` prefix.

### Key Design Decisions
- Email verification is required before login is permitted. Unverified accounts receive a clear 403 error on login.
- `get_current_user()` is a FastAPI dependency function defined in `routers/auth.py`, reusable by any other router that needs authentication.
- JWT payload contains only `{"sub": user_email}` — minimal, stateless.
- Verification token is cleared (set to `None`) after successful verification to prevent replay attacks.

### Verification
- Signup returned a working verification link in the console ✅
- Visiting the verification link activated the account ✅
- Login returned a valid JWT ✅
- `/auth/me` with the JWT in the Authorization header returned the user profile ✅

---

## Session 15 — Nucleva Web App: Day 3 Core Pipeline Integration

### Goal
Port the core accession classification and file reading logic from `ena_pipeline.py` into the Nucleva API as a proper, modular Python package. Wire it to API endpoints with trial-limit enforcement.

### Implementation
- **`app/pipeline/classifier.py`**: Exact port of the three-world accession classification system from `ena_pipeline.py`. All regex patterns, check order, and disambiguation rules preserved verbatim. The critical rule — GenBank nucleotide requires a version dot, UniProt never has one — is preserved with a comment warning not to change check order. Exposes `classify_accession(acc) -> str` and `get_world(record_type) -> int | None`.

- **`app/pipeline/file_reader.py`**: Reads uploaded files and extracts accessions + optional species mapping:
  - `.xlsx/.xls/.csv/.tsv/.ods`: auto-detects accession column (prefers BioSample IDs), tries header at row 0, scans rows 1–10 for buried headers (handles messy NCBI/ENA exports). Detects species column by name (case-insensitive match against 10 known variant names).
  - `.docx`: reads raw XML from the .docx zip archive without requiring python-docx; extracts all text nodes; regex-scans for accessions and "Organism: Species name" patterns.
  - `.txt`: reads full content; regex-scans for accessions and species patterns.
  - Returns: `(accessions: list[str], expected_species: dict[str, str])`

- **`app/pipeline/runner.py`**: Orchestrates a Job lifecycle:
  1. Sets job status → `running`.
  2. Calls `read_input_file()` to parse the uploaded file.
  3. Calls `classify_accession()` on each accession.
  4. Groups results into `world_1`, `world_2`, `world_3`, `unknown`.
  5. Sets job status → `completed` (or `failed` on exception) with duration, sample count, error message.
  Note: actual ENA/NCBI/DDBJ/UniProt network calls are NOT in this module — those are Day 4 async workers.

- **`app/routers/jobs.py`**: Three endpoints, all requiring JWT authentication:
  - `POST /jobs/submit`: Validates trial limit → validates file extension → sanitizes filename → saves file to `uploads/<user_id>/<timestamp>_<name>` → creates Job in DB → calls `process_job()` → increments `trial_runs_used` on success → returns full job summary including world breakdown and accessions found.
  - `GET /jobs/{job_id}`: Returns status + metadata for one job (user can only access their own jobs).
  - `GET /jobs/`: Lists all jobs by current user, newest first.

### Accession World Breakdown (verified in smoke test)
| Input | Classified as | World |
|---|---|---|
| `SAMN12345678` | sra_sample | 1 |
| `SRR1234567` | sra_run | 1 |
| `NC_000001.11` | refseq | 2 |
| `P04637` | uniprot_protein | 3 |

All four cases passed the smoke test ✅

### Key Design Decisions
- **File reading is synchronous in Day 3**: `process_job()` runs inline in the request. This is acceptable for parse-only operations (no network calls). Day 4 will move network fetches to background workers so the submit endpoint returns immediately.
- **Trial limit is checked server-side before every submit** and cannot be bypassed by the client.
- **File upload sanitization**: only alphanumeric + `._-` characters retained; timestamp prepended to prevent collisions.
- **The `uploads/` directory** is created automatically if missing; user-specific subdirectories prevent filename collisions between users.
- **Job ownership enforcement**: all job lookups filter by `user_id = current_user.id` — users can only see their own jobs.

### Next Steps (Day 4)
1. Implement real ENA/NCBI SRA/DDBJ/UniProt network fetch for each world.
2. Move fetch into background tasks (FastAPI `BackgroundTasks` or asyncio).
3. Generate 6-sheet Excel output file.
4. Store `found_count`, `not_found_count`, `mismatch_count`, `output_path` in Job record.
