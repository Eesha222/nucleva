# experiments.md — NUCLEVA
> © 2026 Eesha Joshi. All rights reserved.

Every concrete experiment run during the project's development, with objective, method, result, and lessons learned. See `PROJECT_HISTORY.md` for full narrative context.

---


## Experiment 1: Sequential vs. parallel fetching performance

**Objective**: Determine whether parallel processing could make the pipeline practically usable at real sample volumes.

**Method**: Measured/estimated runtime of the original sequential fetch loop (one request at a time, fixed delay) against ~178 samples, then rebuilt the fetch logic using a 15-worker `ThreadPoolExecutor` with retry logic and re-ran against the same data.

**Result**: Sequential approach projected at ~18 hours. Parallel approach completed in 2–4 minutes for similar sample counts; later confirmed live at 2 seconds for 177 samples and a few minutes for 493 samples.

**Lessons**: I/O-bound tasks like this benefit enormously from simple thread-based concurrency; the fix was high-value and low-complexity, making it the correct first optimization to pursue.

---

## Experiment 2: Excel column detection — clean file vs. messy directly-exported file

**Objective**: Confirm whether the accession/species column auto-detection logic generalizes beyond a single well-formatted test file.

**Method**: Ran the pipeline against (a) a clean, well-structured 177-sample file with conventional column headers, and (b) a 493-sample file plus a separately-tested file that had been directly exported from a source database without any manual editing — featuring a title row in row 0, real headers buried in row 1, and accession/species data sitting under auto-generated column labels.

**Result**: 
- Clean file: 177/177 accessions correctly detected, correct column identified by name.
- Messy file: initial detection logic failed completely (no accession column found) until the reader was rewritten to scan for buried headers and detect species columns by content pattern rather than name alone. After the fix: 493/493 samples processed correctly, species column correctly identified despite its auto-generated placeholder name.

**Lessons**: Structural assumptions about file layout (e.g. "headers are always in row 0") will be violated by real-world directly-exported files. Content-based fallback detection is essential, not optional.

---

## Experiment 3: Word document accession and species extraction

**Objective**: Verify that accession and species extraction works on unstructured text, not just tabular data.

**Method**: Ran the new `read_docx()` reader against a real Word document containing accession numbers scattered through free text rather than organized in a table, with organism information present as inline text mentions.

**Result**: First run extracted 80/80 accessions correctly, but the species field was incorrectly captured as "Homo sapiens Accession" (an adjacent word had bled into the match). After tightening the species-text regex boundary handling, re-running produced the corrected, clean "Homo sapiens" value, with all 80 samples still correctly matched.

**Lessons**: Free-text extraction is more fragile than tabular extraction and needs careful regex boundary design; a single real test file surfaced a bug that synthetic/assumed test cases likely would not have caught.

---

## Experiment 4: Full Phase 1 solidification pass

**Objective**: Confirm, in one comprehensive pass, that every Phase 1 capability built so far actually works correctly together, with no regressions from earlier individual feature additions.

**Method**: Re-ran Excel reading against the real 177-sample file, re-ran Word-document reading against the real test document, inspected the PDF-reading code path to confirm its PDF library dependency remains lazily imported (so non-PDF users aren't forced to install it), and did a full structural review of the script for leftover/dead code from earlier iterations.

**Result**: All previously-working features confirmed still working (177/177 Excel, 80/80 Word with the corrected species value), PDF library confirmed still lazily imported, and the codebase confirmed clean with no duplicated or orphaned logic from earlier rewrites.

**Lessons**: Periodic full-solidification passes, rather than only testing the most recently added feature, are valuable for catching regressions and accumulated cruft before building further on top.

---

## Experiment 5: Manual Galaxy workflow test (SampleTable format and parameter mapping)

**Objective**: Determine, by direct hands-on testing inside Galaxy's own interface, exactly what input format and parameter values one specific real Galaxy workflow actually requires — since static analysis of the workflow's exported definition file alone had already proven insufficient for at least one field.

**Method**: Built a small (eventually trimmed to 4 samples) sample table directly from real pipeline output, exported as comma-separated plain text (since `.xlsx` cannot be used directly as Galaxy "tabular" input), uploaded it to Galaxy, and filled in the workflow's text-parameter fields one at a time based on direct observation of the workflow's behavior in Galaxy's UI.

**Result**: The sample table uploaded successfully and was automatically recognized as valid tabular data. Column-number and delimiter parameters were confirmed correct. One field ("Acc numbers and sample names columns") was discovered, through direct testing, to behave differently than originally assumed from reading the workflow's JSON definition alone — it accepted only a single number, not the combined two-number string initially hypothesized.

**Lessons**: Live, hands-on testing inside the actual target system can reveal ground truth that static analysis of an exported configuration file cannot. This should be the standard validation approach for any future workflow-integration work, not a one-off step.

---

## Experiment 6: Reference genome file acquisition for a Galaxy test run

**Objective**: Acquire a small, practical-sized reference genome (FASTA) and gene annotation (GTF) file for a quick Galaxy workflow test run, without downloading a full multi-gigabyte genome.

**Method**: Identified a single small chromosome as a practical-sized subset, attempted to fetch both the FASTA and GTF files directly into Galaxy via its own URL-based "fetch from URL" upload feature (avoiding any download to the local machine), trying two different URL path variants for the FASTA file specifically when the first attempt failed.

**Result**: The GTF file uploaded successfully on the first attempt. The FASTA file **failed twice in a row**, using two different URL paths on the same external source, both failing with a generic "failed to fetch URL" error reported by Galaxy. An alternative source was investigated but found to only offer a single combined multi-hundred-megabyte file with no convenient per-chromosome split, making it a worse fit than the original source would have been if it had worked.

**Lessons**: External bioinformatics file servers cannot always be reliably fetched into a third-party platform's own server-side infrastructure, even when the file itself is reasonably small. This was treated as a real, recurring infrastructure risk worth designing around — directly motivating the later architectural decision (D-011) to check a target platform's own built-in/local resources before attempting any external fetch at all.

---

## Experiment 7: Hardcoded species-remapping for reference genome resolution

**Objective**: Fix a specific failure where one particular cattle subspecies had no dedicated entry in the primary reference-genome source being queried.

**Method**: Added a hardcoded lookup table mapping that specific subspecies (and a few related ones) to its parent species' identifier in the reference-genome source, and corrected the associated filename-construction logic.

**Result**: The specific test case (the one subspecies in question) was successfully resolved after this fix. However, this approach was immediately and explicitly challenged as insufficiently general for real-world data diversity beyond this one test case.

**Lessons**: A fix that resolves the immediate test case is not automatically a correct general solution. This experiment's main value was in being explicitly recognized as too narrow, which directly triggered Experiment 8 below — a genuinely valuable outcome despite the fix itself ultimately being superseded.

---

## Experiment 8: Broad species-coverage test of the reference-genome-resolution approach

**Objective**: Determine how well the existing reference-genome-resolution approach (at that point, a single primary source plus the hardcoded remapping from Experiment 7) would actually generalize across a wide variety of real species, in response to explicit pushback that the narrow fix was not good enough.

**Method**: Conceptually tested the existing approach against a deliberately broad set of species spanning very different taxonomic groups — common laboratory/agricultural vertebrates, a model plant species, a crop plant, a bacterial pathogen, a common laboratory bacterium, an insect model organism, a parasite, and a yeast species — to see how many would actually be found.

**Result**: Confirmed that the primary reference-genome source being queried only meaningfully covers a few hundred vertebrate and model-organism species in its main database, with bacteria, plants, fungi, and many invertebrates living in entirely separate sub-databases that were not being queried at all by the existing implementation.

**Lessons**: A species-by-species hardcoded mapping table fundamentally cannot scale to cover "any species" — the actual fix needed to be architectural (querying multiple separate kingdom-specific databases, plus checking a target platform's own built-in resources first) rather than another incremental list of special cases. This directly produced the D-011 architectural decision.

---

## Experiment 9: Classification test against the full accession-type reference table (Worlds 1 and 2)

**Objective**: Verify that the newly-built `classify_accession()` function correctly classifies every accession type listed in a provided reference table covering genome assemblies, chromosomes, scaffolds, contigs, nucleotide sequences, messenger RNA (curated and predicted), non-coding RNA, proteins (curated and predicted), and viral/mitochondrial genome examples.

**Method**: Constructed one representative example accession for every type in the reference table, ran each one through `classify_accession()`, and compared the result against the expected classification for that type. Also concatenated all examples together into a single block of mixed text and confirmed the combined file-scanning pattern correctly detected every one of them even when mixed together.

**Result**: 100% correct classification for every example in the reference table, individually and when mixed together in one block of text.

**Lessons**: Building the classification logic around an explicit, complete reference table (rather than a handful of ad hoc examples) made exhaustive verification straightforward and gave high confidence in the result. This approach — get a complete reference table first, then test against every single entry — should be the standard pattern for verifying any future classification or pattern-matching logic added to this project.

---

## Experiment 10: Disambiguation test — GenBank nucleotide vs. UniProt protein accessions

**Objective**: Verify that the newly-added UniProt (World 3) classification logic does not get confused with the structurally similar GenBank nucleotide (World 2) format, after both were identified as easy to mistake for each other on the surface.

**Method**: Re-ran the full classification test suite from Experiment 9 with UniProt examples added (covering both the 6-character and 10-character UniProt accession formats), plus an explicit additional test specifically pairing easily-confusable examples from each format directly against each other.

**Result**: 100% correct classification across all examples, including every explicitly-paired confusable example, confirming that the presence or absence of a version-number suffix reliably distinguishes the two formats in every case tested.

**Lessons**: When adding a new classification category that structurally resembles an existing one, an explicit, deliberate disambiguation test (not just a general correctness test) is necessary to have real confidence the two won't be confused with each other in practice.

## Experiment 11: Multi-file parallel processing and live network verification of World 3 (UniProt)

**Objective**: Verify that the new `ProcessPoolExecutor`-based multi-file parallel processing capability correctly processes multiple datasets concurrently without race conditions, and verify that World 3 (UniProt) lookups work correctly against the live UniProt API.

**Method**: Ran the script concurrently on 6 Excel datasets (`samplefile1.xlsx` through `samplefile6.xlsx`) containing UniProt protein accessions. Checked progress logs, execution times, output Excel sheets, and generated FASTA files.

**Result**: Concurrency succeeded with all 6 output files generated independently in ~1 minute. UniProt query functions successfully connected to the live API, fetched protein names, sequences, metadata, and wrote valid FASTA sequence files.

**Lessons**: Designing file-specific checkpoint paths (`ena_pipeline_checkpoint_<safe_name>.json`) is critical when scaling from thread-level parallelism to process-level parallel dataset jobs. The live UniProt REST API integrated seamlessly and operates reliably under real-world lookups.

## Cross-References
- [`prompt_history.md`](prompt_history.md) — the prompts that triggered each experiment above
- [`../PROJECT_HISTORY.md`](../PROJECT_HISTORY.md) — full narrative context
- [`../DECISIONS.md`](../DECISIONS.md) — decisions produced by these experiments, especially D-009, D-010, D-011
- [`../docs/KNOWN_ISSUES.md`](../docs/KNOWN_ISSUES.md) — experiments/tests still outstanding (e.g. live World 2 network testing, real PDF testing)
