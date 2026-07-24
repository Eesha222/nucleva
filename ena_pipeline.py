# © 2026 Eesha Joshi. All rights reserved.
"""
╔══════════════════════════════════════════════════════════════╗
║              NUCLEVA Automated Accession Pipeline            ║
╚══════════════════════════════════════════════════════════════╝

FEATURES:
  ✓ Accepts Excel (.xlsx/.xls/.csv/.ods), Word (.docx),
    PDF (.pdf), and Plain Text (.txt) input files
  ✓ Extracts accession numbers from ANY layout —
    tables, paragraphs, numbered lists, exported NCBI/ENA pages
  ✓ Reads species from your file automatically (any column name)
  ✓ If no species in file — fetches & displays species from database
  ✓ Subspecies counts as a match (e.g. "Bos indicus indicus" = "Bos indicus" ✓)
  ✓ Queries ALL 3 INSDC databases in order: ENA → NCBI SRA → DDBJ
  ✓ A sample is only marked NOT_FOUND if missing from all 3

  ✓ 15 parallel workers — processes 178 samples in ~2 minutes
  ✓ Auto-retry on failure (3 attempts per sample per database)
  ✓ Resume capability — picks up exactly where it left off if interrupted
  ✓ Live progress bar with ETA while running
  ✓ 6-sheet Excel output — ready for Galaxy, species breakdown, mismatches

SUPPORTED ACCESSION FORMATS:
  BioSample : SAMN, SAME, SAMD
  ENA Sample: ERS
  SRA Sample: SRS, DRS
  Experiment: ERX, SRX, DRX
  Run       : ERR, SRR, DRR
  Project   : PRJNA, PRJEB, PRJD

OUTPUT SHEETS:
  1. All Results       — every sample, full details
  2. Summary           — counts by database + species match
  3. For Galaxy        — clean run accessions (verified species only, or all if no verification)
  4. Species Breakdown — all unique species found in your dataset
  5. Species Mismatch  — samples where database species ≠ your file species (if applicable)
  6. Not Found         — samples missing from all 3 databases (if any)

INSTALL DEPENDENCIES (run once):
  pip install requests pandas openpyxl pymupdf

USAGE:
  python3 ena_pipeline.py --input sample_accession_number.xlsx
  python3 ena_pipeline.py --input sample_draft.docx
  python3 ena_pipeline.py --input paper_supplementary.pdf
  python3 ena_pipeline.py --input accessions.txt
  python3 ena_pipeline.py --input your_file.xlsx --output my_results.xlsx
  python3 ena_pipeline.py --input your_file.xlsx --resume   (if interrupted)

MULTIPLE DATASETS AT ONCE (up to 10, fully in parallel):
  python3 ena_pipeline.py --input file1.xlsx file2.docx file3.pdf
  python3 ena_pipeline.py --input set1.xlsx set2.xlsx set3.xlsx set4.xlsx --galaxy

  Each file is detected and processed completely independently — one can
  be World 1 (SRA), another World 2 (GenBank), another World 3 (UniProt),
  or a mix — and each gets its own output file: <name>_output.xlsx.
  One file failing or being NOT_FOUND never affects any other file.

GALAXY INTEGRATION (optional):
  Setup once:
    1. cp config_template.json config.json
    2. Edit config.json — paste your Galaxy API key
       (Get it from: usegalaxy.org -> User menu -> Preferences -> Manage API Key)

  Then run with:
    python3 ena_pipeline.py --input your_file.xlsx --galaxy
    python3 ena_pipeline.py --input your_file.xlsx --galaxy --workflow "My Workflow Name"

  This will:
    - Create a new auto-named history in your Galaxy account
    - Submit verified run accessions to Galaxy's SRA fetch tool (fasterq-dump)
    - Optionally auto-invoke a saved workflow by name
    - Print a link to view results in Galaxy
"""

import requests
import pandas as pd
import time
import argparse
import sys
import os
import re
import json
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed
from threading import Lock
from datetime import datetime

from rate_limiter import SlidingWindowRateLimiter

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION — edit these if needed
# ─────────────────────────────────────────────────────────────────────────────

MAX_WORKERS          = 15   # parallel workers for ENA/NCBI SRA/DDBJ
ENTREZ_RATE_NO_KEY   = 3    # NCBI Entrez requests/sec allowed without an API key
ENTREZ_RATE_WITH_KEY = 10   # NCBI Entrez requests/sec allowed with an API key
MAX_RETRIES          = 3    # retries per sample if a request fails
RETRY_DELAY          = 2    # seconds to wait between retries
REQUEST_TIMEOUT      = 30   # seconds before a request times out

# NCBI API key: an env var takes priority (required for a deployed web app,
# where the working directory a process starts from can't be relied on —
# see docs/KNOWN_ISSUES.md K-025), falling back to config.json next to this
# script itself (Path(__file__), not a CWD-relative Path("config.json"), so
# this resolves the same way no matter where the process was launched from).
# If neither is present, defaults to "" (unauthenticated Entrez rate limit).
def _load_ncbi_api_key() -> str:
    env_key = os.environ.get("NCBI_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        config_path = Path(__file__).resolve().parent / "config.json"
        if config_path.exists():
            with open(config_path) as f:
                cfg = json.load(f)
                return cfg.get("ncbi", {}).get("api_key", "")
    except Exception:
        pass
    return ""

NCBI_API_KEY = _load_ncbi_api_key()
CHECKPOINT_FILE = "ena_pipeline_checkpoint.json"

# INSDC API endpoints
ENA_PORTAL_URL   = "https://www.ebi.ac.uk/ena/portal/api/filereport"
NCBI_ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
NCBI_EFETCH_URL  = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

# Fields to fetch from ENA
ENA_FIELDS = (
    "run_accession,sample_accession,experiment_accession,"
    "fastq_ftp,library_strategy,library_layout,"
    "instrument_platform,instrument_model,"
    "scientific_name,tax_id,sample_alias"
)

# Galaxy connection settings now live in config.json (see config_template.json)
# This keeps your API key out of this script — safe to share ena_pipeline.py
# without exposing your credentials.

# ═════════════════════════════════════════════════════════════════════════════
# ACCESSION TYPE SYSTEM — covers all INSDC + RefSeq record types
# ═════════════════════════════════════════════════════════════════════════════
#
# Two fundamentally different "worlds" of accessions:
#
#   WORLD 1 — Sequencing run data (raw reads)
#     SAMN/SAME/SAMD, SRS/ERS/DRS, SRX/ERX/DRX, SRR/ERR/DRR, PRJNA/PRJEB/PRJD
#     → Queried via ENA/NCBI/DDBJ Portal APIs
#     → Output: FASTQ (raw reads) + run metadata
#
#   WORLD 2 — Sequence record data (assembled/annotated sequences)
#     RefSeq   (underscore always present): NC_, NM_, NR_, NP_, XM_, XP_, NG_, NZ_, NW_, NT_
#     GenBank nucleotide (no underscore):   1-2 letters + 5-8 digits, e.g. ON804887, AY123456
#     Genome assembly:                      GCF_ (RefSeq) / GCA_ (GenBank)
#     WGS/TSA/TLS master + contigs:         4-6 letters + digits, e.g. ABKACV010000077
#     UniProt protein:                      1 letter + 5 digits, or 2 letters + 8 digits (no underscore, distinct DB)
#     → Queried via NCBI Entrez E-utilities (efetch/esummary)
#     → Output: FASTA (assembled sequence) + record metadata
#
# A RefSeq accession ALWAYS has an underscore right after the prefix.
# GenBank/INSDC accessions NEVER have an underscore. This is the most
# reliable single signal for telling the two worlds apart.
# ─────────────────────────────────────────────────────────────────────────────

# WORLD 1 — SRA / BioSample / BioProject (existing — unchanged)
SRA_PATTERN = re.compile(
    r'(SAM[NED]\d+|ERS\d+|SRS\d+|DRS\d+|'
    r'ERX\d+|SRX\d+|DRX\d+|'
    r'ERR\d+|SRR\d+|DRR\d+|'
    r'PRJ[NED][AB]?\d+)',
    re.IGNORECASE
)

# WORLD 2a — RefSeq (always has underscore after 2-letter prefix)
REFSEQ_PATTERN = re.compile(
    r'\b((?:NC|NG|NM|NR|NP|XM|XP|XR|NZ|NW|NT|WP|YP|AP)_[A-Z0-9]+\.?\d*)\b'
)

# WORLD 2b — Genome assembly accessions
ASSEMBLY_PATTERN = re.compile(
    r'\b(GC[FA]_\d{9}\.?\d*)\b'
)

# WORLD 2c — GenBank nucleotide (no underscore: 1-2 letters + 5-8 digits + optional version)
# Must NOT match SRA-style prefixes already caught above, so we exclude those letter combos
GENBANK_NUCLEOTIDE_PATTERN = re.compile(
    r'\b([A-Z]{1,2}\d{5,8}\.\d+)\b'
)

# WORLD 2d — WGS/TSA/TLS master records and contigs (4-6 letters + digits)
WGS_PATTERN = re.compile(
    r'\b([A-Z]{4,6}\d{2}\d{6,}\.?\d*)\b'
)

# WORLD 3 — UniProt protein accessions (separate database, NOT INSDC/NCBI)
# Official UniProt regex: 6 or 10 alphanumeric chars, both start with letter, end with digit
#   Old style (6 char):  [OPQ][0-9][A-Z0-9]{3}[0-9]                e.g. P04637, Q9Y6K9
#   New style (10 char): [A-NR-Z][0-9]([A-Z][A-Z0-9]{2}[0-9]){1,2} e.g. A0A022YWF9
UNIPROT_PATTERN = re.compile(
    r'\b([OPQ][0-9][A-Z0-9]{3}[0-9](?:[A-Z][A-Z0-9]{2}[0-9])?|'
    r'[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})\b'
)

# Combined "any known accession" pattern — used for file scanning
# NOTE: UniProt is intentionally checked LAST and more narrowly during
# classification (not in this combined scan pattern) because its format
# heavily overlaps with GenBank nucleotide accessions (e.g. both are
# short alphanumeric strings). We rely on classify_accession()'s ordering
# and the presence of a 6-digit-no-dot pattern to disambiguate.
ACCESSION_PATTERN = re.compile(
    r'(SAM[NED]\d+|ERS\d+|SRS\d+|DRS\d+|'
    r'ERX\d+|SRX\d+|DRX\d+|'
    r'ERR\d+|SRR\d+|DRR\d+|'
    r'ERP\d+|SRP\d+|DRP\d+|'
    r'PRJ[NED][AB]?\d+|'
    r'(?:AC|NC|NG|NM|NR|NP|XM|XP|XR|NZ|NW|NT|WP|YP|AP)_[A-Z0-9]+\.?\d*|'
    r'GC[FA]_\d{9}\.?\d*|'
    r'[A-Z]{4,6}\d{8,}\.?\d*|'
    r'[A-Z]{1,2}\d{5,8}\.\d+|'
    r'[OPQ][0-9][A-Z0-9]{3}[0-9](?:[A-Z][A-Z0-9]{2}[0-9])?|'
    r'[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})',
    re.IGNORECASE
)

# Prefer BioSample IDs (SAMN/ERS/SRS) over run accessions (SRR/ERR) when both exist
BIOSAMPLE_PRIORITY = re.compile(
    r'^(SAM[NED]\d+|ERS\d+|SRS\d+|DRS\d+)',
    re.IGNORECASE
)


def classify_accession(accession: str) -> str:
    """
    Classifies any accession into its world/type.
    Returns one of:
      'sra_sample', 'sra_run', 'sra_experiment', 'sra_study', 'bioproject',  (World 1)
      'refseq', 'assembly', 'genbank_nucleotide', 'wgs',         (World 2)
      'uniprot_protein',                                         (World 3)
      'refseq_protein',                                          (World 4)
      'unknown'

    Order matters — checked from most specific/unambiguous to least,
    since some formats (GenBank nucleotide vs UniProt) can overlap.
    """
    acc = accession.strip().upper()

    # World 1 checks
    if re.match(r'^SAM[NED]\d+', acc):
        return 'sra_sample'
    if re.match(r'^(ERS|SRS|DRS)\d+', acc):
        return 'sra_sample'
    if re.match(r'^(ERX|SRX|DRX)\d+', acc):
        return 'sra_experiment'
    if re.match(r'^(ERR|SRR|DRR)\d+', acc):
        return 'sra_run'
    if re.match(r'^(ERP|SRP|DRP)\d+', acc):
        return 'sra_study'
    if re.match(r'^PRJ[NED][AB]?\d+', acc):
        return 'bioproject'

    # World 2 checks — order matters (most specific first)
    if re.match(r'^GC[FA]_\d{9}', acc):
        return 'assembly'
    # World 4 — RefSeq PROTEIN prefixes. These live in NCBI's db=protein, not
    # db=nuccore, and must be checked before the nucleotide RefSeq prefixes
    # below — previously lumped in with them as one 'refseq' type, silently
    # misrouting every one of these to the wrong Entrez database and always
    # returning NOT_FOUND regardless of whether the accession is real. See
    # docs/KNOWN_ISSUES.md.
    if re.match(r'^(NP|XP|YP|WP|AP)_', acc):
        return 'refseq_protein'
    if re.match(r'^(AC|NC|NG|NM|NR|NT|NW|NZ|XM|XR)_', acc):
        return 'refseq'
    if re.match(r'^[A-Z]{4,6}\d{8,}', acc):
        return 'wgs'
    # GenBank nucleotide REQUIRES a version suffix (.1, .2 etc) per INSDC spec —
    # this is what reliably separates it from UniProt, which never has a dot
    if re.match(r'^[A-Z]{1,2}\d{5,8}\.\d+$', acc):
        return 'genbank_nucleotide'

    # World 3 — UniProt (no version dot, fixed 6 or 10 char length)
    if re.match(r'^([OPQ][0-9][A-Z0-9]{3}[0-9]|'
                r'[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})$', acc):
        return 'uniprot_protein'

    return 'unknown'


# Which world does a classification belong to?
WORLD_1_TYPES = {'sra_sample', 'sra_run', 'sra_experiment', 'sra_study', 'bioproject'}
WORLD_2_TYPES = {'refseq', 'assembly', 'genbank_nucleotide', 'wgs'}
WORLD_3_TYPES = {'uniprot_protein'}
WORLD_4_TYPES = {'refseq_protein'}

# Species column name detection (case-insensitive)
SPECIES_COL_NAMES = {
    "species", "organism", "scientific_name", "taxon", "taxonomy",
    "species_name", "species name", "tax name", "scientific name",
    "organism name", "species name"
}

# Species mention in free text: "Organism: Homo sapiens"
SPECIES_TEXT_PATTERN = re.compile(
    r'(?:Organism|Species|Scientific.Name)[: ]+([A-Z][a-z]+ [a-z]+(?:\s[a-z]+)?)(?=[\s,;A-Z]|$)'
)

PROGRESS_LOCK = Lock()

# ─────────────────────────────────────────────────────────────────────────────
# STEP 1 — FILE READERS
# ─────────────────────────────────────────────────────────────────────────────

def read_excel(filepath: str):
    """
    Reads accessions + optional species from Excel.
    Handles both clean files and messy directly-exported files.
    Auto-detects accession column and species column.
    """
    print(f"    Format detected : Excel ({Path(filepath).suffix})")

    def _find_accession_col(df):
        # Priority 1: BioSample IDs (SAMN, ERS, SRS, DRS)
        for col in df.columns:
            vals = df[col].dropna().astype(str)
            if vals.str.match(BIOSAMPLE_PRIORITY).any():
                return col
        # Priority 2: any accession type
        for col in df.columns:
            vals = df[col].dropna().astype(str)
            if vals.str.match(ACCESSION_PATTERN).any():
                return col
        return None

    def _load(hdr):
        ext = Path(filepath).suffix.lower()
        if ext == '.csv':
            df = pd.read_csv(filepath, dtype=str, header=hdr)
        elif ext == '.tsv':
            df = pd.read_csv(filepath, dtype=str, sep='\t', header=hdr)
        elif ext == '.ods':
            df = pd.read_excel(filepath, dtype=str, header=hdr, engine='odf')
        elif ext in ('.xls',):
            df = pd.read_excel(filepath, dtype=str, header=hdr, engine='xlrd')
        else:
            df = pd.read_excel(filepath, dtype=str, header=hdr)
        return df.map(lambda x: x.strip() if isinstance(x, str) else x)

    # Attempt 1: standard load
    df = _load(0)
    accession_col = _find_accession_col(df)

    # Attempt 2: scan for real header row (messy exported files)
    if accession_col is None:
        raw = _load(None)
        header_row = None
        for i, row in raw.iterrows():
            row_lower = [str(v).lower() for v in row if pd.notna(v)]
            if any(kw in v for v in row_lower
                   for kw in ('biosample', 'accession', 'sample id', 'sample_id')):
                header_row = i
                break
        if header_row is not None:
            df = _load(header_row)
            accession_col = _find_accession_col(df)

    if accession_col is None:
        print("\n  ✗ ERROR: No accession column found in Excel file.")
        print(f"    Columns found: {list(df.columns)}")
        print(f"    Expected prefixes: SAMN, SAME, SAMD, ERS, SRS, ERR, SRR, DRR, PRJ*")
        sys.exit(1)

    all_vals   = df[accession_col].dropna().astype(str).tolist()
    # Extract EVERY accession from each cell, not just one per cell. A single
    # cell can hold several accessions under any delimiter ("A, B" / "A; B" /
    # "A / B" / "A B") or bury them in prose ("Raw reads deposited as SRR..."),
    # both of which occur in real supplementary tables. The previous
    # ACCESSION_PATTERN.match(a) approach was anchored at the start of the cell
    # and kept the whole cell string, so it silently dropped every accession
    # after the first and every prose-embedded one (see
    # TASK2_STRESS_TEST_REPORT.md / KNOWN_ISSUES.md K-029). findall() scans the
    # entire cell and returns each match individually, so nothing is lost. This
    # does not touch ACCESSION_PATTERN or classify_accession() — only how a cell
    # is scanned. Order is preserved and duplicates collapsed (dict.fromkeys).
    accessions = []
    seen = set()
    for cell in all_vals:
        for hit in ACCESSION_PATTERN.findall(cell):
            if hit not in seen:
                seen.add(hit)
                accessions.append(hit)
    blank_rows = sum(1 for cell in all_vals if not ACCESSION_PATTERN.findall(cell))

    print(f"    ✓ Accession column: '{accession_col}'")
    print(f"    ✓ Accessions found: {len(accessions)}")
    if blank_rows:
        print(f"    ⚠  {blank_rows} row(s) in this column held no accession (skipped)")

    # Find species column — by name first, then by content
    expected_species = {}
    species_col = None

    for col in df.columns:
        if str(col).strip().lower() in SPECIES_COL_NAMES:
            species_col = col
            break

    if species_col is None:
        acc_mask = df[accession_col].apply(
            lambda x: bool(ACCESSION_PATTERN.match(str(x))) if pd.notna(x) else False
        )
        for col in df.columns:
            if col == accession_col:
                continue
            col_vals = df.loc[acc_mask, col].dropna().astype(str)
            species_like = col_vals.str.match(r'^[A-Z][a-z]+ [a-z]+').sum()
            if len(col_vals) > 0 and (species_like / len(col_vals)) > 0.5:
                species_col = col
                break

    if species_col:
        print(f"    ✓ Species column  : '{species_col}' — verification enabled")
        for _, row in df.iterrows():
            cell = str(row[accession_col]).strip() if pd.notna(row[accession_col]) else ""
            sp   = str(row[species_col]).strip()   if pd.notna(row[species_col])  else ""
            if not sp or sp.lower() in ("nan", "n/a", ""):
                continue
            # A row's species attaches to EVERY accession extracted from that
            # row's cell, not just a whole-cell string — mirrors the findall()
            # extraction above so multi-accession and prose cells map correctly.
            for acc in ACCESSION_PATTERN.findall(cell):
                expected_species[acc] = sp
    else:
        print("    ℹ  No species column — species fetched from database (no verification)")

    return accessions, expected_species


def read_docx(filepath: str):
    """
    Reads accessions + species from a Word (.docx) file.
    Works with any layout — tables, paragraphs, numbered lists,
    directly exported NCBI/ENA sample pages.
    """
    print(f"    Format detected : Word Document (.docx)")

    full_text = ""
    try:
        with zipfile.ZipFile(filepath) as z:
            # Find main document XML (could be document.xml or document2.xml)
            doc_name = None
            for name in z.namelist():
                if re.match(r'word/document\d*\.xml', name):
                    doc_name = name
                    break
            if doc_name is None:
                print("  ✗ ERROR: Could not find document content inside the .docx file.")
                sys.exit(1)
            with z.open(doc_name) as f:
                tree = ET.parse(f)
                root = tree.getroot()
                texts = []
                for elem in root.iter(
                    '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'
                ):
                    if elem.text:
                        texts.append(elem.text)
                full_text = ' '.join(texts)
    except Exception as e:
        print(f"  ✗ ERROR reading Word file: {e}")
        sys.exit(1)

    # Extract accessions — prefer BioSample IDs over run accessions
    found         = ACCESSION_PATTERN.findall(full_text)
    biosample_ids = list(dict.fromkeys([a for a in found if BIOSAMPLE_PRIORITY.match(a)]))
    run_ids       = list(dict.fromkeys([a for a in found if not BIOSAMPLE_PRIORITY.match(a)]))
    accessions    = biosample_ids if biosample_ids else run_ids

    print(f"    ✓ Extracted {len(accessions)} unique accessions from document")

    # Extract species
    species_mentions = SPECIES_TEXT_PATTERN.findall(full_text)
    unique_species   = list(dict.fromkeys(species_mentions))
    expected_species = {}

    if unique_species:
        print(f"    ✓ Species found   : {', '.join(unique_species)}")
        if len(unique_species) == 1:
            for acc in accessions:
                expected_species[acc] = unique_species[0]
            print(f"    ✓ Single species — applied to all {len(accessions)} samples")
        else:
            # Multiple species — pair each accession with nearest mention
            for acc in accessions:
                pos = full_text.find(acc)
                if pos == -1:
                    continue
                window   = full_text[max(0, pos - 300):pos + 300]
                sp_match = SPECIES_TEXT_PATTERN.search(window)
                if sp_match:
                    expected_species[acc] = sp_match.group(1)
            print(f"    ✓ Multiple species — matched {len(expected_species)}/{len(accessions)} samples")
    else:
        print("    ℹ  No species info found — species fetched from database")

    return accessions, expected_species


def read_pdf(filepath: str):
    """
    Reads accessions + species from a PDF file.
    Works with text-based PDFs (journal papers, supplementary tables,
    exported NCBI/ENA pages). Does NOT work on scanned image PDFs.
    """
    print(f"    Format detected : PDF (.pdf)")

    try:
        import fitz  # PyMuPDF
    except ImportError:
        print("  ✗ PyMuPDF not installed.")
        print("    Run: pip install pymupdf")
        sys.exit(1)

    full_text = ""
    try:
        doc        = fitz.open(filepath)
        pages_text = [page.get_text() for page in doc]
        full_text  = '\n'.join(pages_text)
        doc.close()
        print(f"    ✓ Extracted text from {len(pages_text)} pages")
    except Exception as e:
        print(f"  ✗ ERROR reading PDF: {e}")
        sys.exit(1)

    if not full_text.strip():
        print("  ✗ No text found in PDF — this may be a scanned image PDF.")
        print("    The script only works with text-based PDFs (where you can select/copy text).")
        sys.exit(1)

    # Extract accessions
    found         = ACCESSION_PATTERN.findall(full_text)
    biosample_ids = list(dict.fromkeys([a for a in found if BIOSAMPLE_PRIORITY.match(a)]))
    run_ids       = list(dict.fromkeys([a for a in found if not BIOSAMPLE_PRIORITY.match(a)]))
    accessions    = biosample_ids if biosample_ids else run_ids

    print(f"    ✓ Extracted {len(accessions)} unique accessions from PDF")

    # Extract species
    species_mentions = SPECIES_TEXT_PATTERN.findall(full_text)
    unique_species   = list(dict.fromkeys(species_mentions))
    expected_species = {}

    if unique_species:
        print(f"    ✓ Species found   : {', '.join(unique_species[:5])}")
        if len(unique_species) == 1:
            for acc in accessions:
                expected_species[acc] = unique_species[0]
            print(f"    ✓ Single species — applied to all {len(accessions)} samples")
        else:
            for acc in accessions:
                pos = full_text.find(acc)
                if pos == -1:
                    continue
                window   = full_text[max(0, pos - 400):pos + 400]
                sp_match = SPECIES_TEXT_PATTERN.search(window)
                if sp_match:
                    expected_species[acc] = sp_match.group(1)
            print(f"    ✓ Multiple species — matched {len(expected_species)}/{len(accessions)} samples")
    else:
        print("    ℹ  No species info found — species fetched from database")

    return accessions, expected_species


def read_txt(filepath: str):
    """
    Reads accessions + species from a plain text file.
    """
    print(f"    Format detected : Plain Text (.txt)")
    text = Path(filepath).read_text(encoding='utf-8', errors='ignore')

    found         = ACCESSION_PATTERN.findall(text)
    biosample_ids = list(dict.fromkeys([a for a in found if BIOSAMPLE_PRIORITY.match(a)]))
    run_ids       = list(dict.fromkeys([a for a in found if not BIOSAMPLE_PRIORITY.match(a)]))
    accessions    = biosample_ids if biosample_ids else run_ids

    print(f"    ✓ Extracted {len(accessions)} unique accessions")

    species_mentions = SPECIES_TEXT_PATTERN.findall(text)
    unique_species   = list(dict.fromkeys(species_mentions))
    expected_species = {}

    if unique_species:
        print(f"    ✓ Species found: {', '.join(unique_species)}")
        if len(unique_species) == 1:
            for acc in accessions:
                expected_species[acc] = unique_species[0]
    else:
        print("    ℹ  No species info — species fetched from database")

    return accessions, expected_species


def read_input_file(filepath: str):
    """
    Master router — detects file type and calls the right reader.
    Supported: .xlsx, .xls, .csv, .tsv, .ods, .docx, .pdf, .txt
    """
    ext = Path(filepath).suffix.lower()
    if ext in ('.xlsx', '.xls', '.csv', '.tsv', '.ods'):
        return read_excel(filepath)
    elif ext == '.docx':
        return read_docx(filepath)
    elif ext == '.pdf':
        return read_pdf(filepath)
    elif ext == '.txt':
        return read_txt(filepath)
    else:
        print(f"  ✗ Unsupported file type: '{ext}'")
        print("    Supported: .xlsx  .xls  .csv  .tsv  .ods  .docx  .pdf  .txt")
        sys.exit(1)


# ─────────────────────────────────────────────────────────────────────────────
# SPECIES MATCHING
# ─────────────────────────────────────────────────────────────────────────────

def species_match(fetched: str, expected: str) -> bool:
    """
    Returns True if fetched species matches expected.
    Subspecies counts as a match:
      "Bos indicus indicus" vs "Bos indicus" → True ✓
    Case-insensitive.
    """
    if not fetched or not expected:
        return False
    f = fetched.lower().strip()
    e = expected.lower().strip()
    return f == e or f.startswith(e) or e.startswith(f)


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2 — DATABASE QUERIES
# ─────────────────────────────────────────────────────────────────────────────

# HTTP status codes that represent a genuine negative answer from a database
# ("this accession isn't here" / "not a valid id for this API"), as opposed to a
# transient failure worth retrying. A DDBJ lookup for an accession it doesn't
# hold returns 404 — that's a real "not in DDBJ", not an outage. Treating these
# as absence, and letting everything else (429, 5xx, timeouts, connection/JSON
# errors) propagate as exceptions, is what lets every fetch path tell NOT_FOUND
# apart from ERROR instead of silently collapsing both into NOT_FOUND. See
# docs/KNOWN_ISSUES.md (job #10 false-negative analysis).
_GENUINE_ABSENT_STATUS = {400, 404}


def query_ena(accession: str, session: requests.Session):
    """Query ENA Portal API. Returns a list of run records, or None if ENA
    genuinely has no run data for this accession.

    Does NOT swallow failures: a timeout / HTTP 429 / 5xx / malformed response
    propagates so fetch_one() can distinguish "not in ENA" from "ENA didn't
    answer" (the job #10 mislabel). ENA is a separate service from NCBI and is
    deliberately not gated by the NCBI Entrez rate limiter."""
    r = session.get(ENA_PORTAL_URL, params={
        "accession": accession,
        "result":    "read_run",
        "fields":    ENA_FIELDS,
        "format":    "json",
    }, timeout=REQUEST_TIMEOUT)
    if r.status_code in _GENUINE_ABSENT_STATUS:
        return None
    r.raise_for_status()
    if not r.text.strip():
        return None  # empty body = no match, not a transient error
    data = r.json()
    return data if data else None


def query_ncbi(accession: str, session: requests.Session):
    """Query NCBI SRA via E-utilities. Returns a list of run records, or None if
    SRA genuinely has none. Raises on transient failures rather than swallowing
    them.

    Makes TWO Entrez requests (esearch + efetch), each individually gated by the
    shared NCBI rate limiter and each carrying the API key — previously World 1's
    SRA calls acquired the limiter zero times and sent no key, so they ran at
    NCBI's 3/sec keyless ceiling while the limiter believed 10/sec was fine,
    drawing 429s that were then mislabeled NOT_FOUND."""
    entrez_rate_limiter.acquire()
    r = session.get(NCBI_ESEARCH_URL, params={
        "db": "sra", "term": accession,
        "retmode": "json", "retmax": "20",
        **( {"api_key": NCBI_API_KEY} if NCBI_API_KEY else {})
    }, timeout=REQUEST_TIMEOUT)
    if r.status_code in _GENUINE_ABSENT_STATUS:
        return None
    r.raise_for_status()
    ids = r.json().get("esearchresult", {}).get("idlist", [])
    if not ids:
        return None

    entrez_rate_limiter.acquire()
    r2 = session.get(NCBI_EFETCH_URL, params={
        "db": "sra", "id": ",".join(ids), "retmode": "xml",
        **( {"api_key": NCBI_API_KEY} if NCBI_API_KEY else {})
    }, timeout=REQUEST_TIMEOUT)
    if r2.status_code in _GENUINE_ABSENT_STATUS:
        return None
    r2.raise_for_status()
    text = r2.text

    run_accs   = re.findall(r'\b([SED]RR\d+)\b', text)
    exp_accs   = re.findall(r'\b([SED]RX\d+)\b', text)
    sci_names  = re.findall(r'<SCIENTIFIC_NAME>(.*?)</SCIENTIFIC_NAME>', text)
    tax_ids    = re.findall(r'<TAXON_ID>(\d+)</TAXON_ID>', text)
    lib_strats = re.findall(r'<LIBRARY_STRATEGY>(.*?)</LIBRARY_STRATEGY>', text)
    lib_layouts= re.findall(r'<LIBRARY_LAYOUT>\s*<(\w+)', text)
    platforms  = re.findall(r'<PLATFORM>\s*<(\w+)', text)
    models     = re.findall(r'<MODEL>(.*?)</MODEL>', text)

    if not run_accs:
        return None

    return [{
        "run_accession":        run_accs[i],
        "experiment_accession": exp_accs[i]    if i < len(exp_accs)    else "N/A",
        "scientific_name":      sci_names[0]   if sci_names            else "N/A",
        "tax_id":               tax_ids[0]      if tax_ids              else "N/A",
        "library_strategy":     lib_strats[i]  if i < len(lib_strats)  else "N/A",
        "library_layout":       lib_layouts[i] if i < len(lib_layouts)  else "N/A",
        "instrument_platform":  platforms[0]   if platforms            else "N/A",
        "instrument_model":     models[0]       if models               else "N/A",
        "fastq_ftp":            "N/A",
        "sample_alias":         accession,
    } for i in range(len(run_accs))]


def query_ddbj(accession: str, session: requests.Session):
    """Query DDBJ. Returns a list of run records, or None if DDBJ genuinely has
    no record for this accession — including an HTTP 404, which DDBJ returns for
    accessions it simply doesn't hold (a real negative answer, not an outage).
    Raises on transient failures. DDBJ is a separate service and is not gated by
    the NCBI Entrez rate limiter."""
    r = session.get(
        f"https://ddbj.nig.ac.jp/resource/biosample/{accession}",
        timeout=REQUEST_TIMEOUT,
        headers={"Accept": "application/json"}
    )
    if r.status_code in _GENUINE_ABSENT_STATUS:
        return None
    r.raise_for_status()
    data     = r.json()
    attrs    = data.get("attributes", {})
    runs     = data.get("sra", {}).get("runs", [])
    sci_name = attrs.get("organism", "N/A")

    if not runs:
        r2 = session.get(
            f"https://ddbj.nig.ac.jp/resource/sra-sample/{accession}/runs",
            timeout=REQUEST_TIMEOUT,
            headers={"Accept": "application/json"}
        )
        if r2.status_code in _GENUINE_ABSENT_STATUS:
            return None
        r2.raise_for_status()
        runs = r2.json() if isinstance(r2.json(), list) else []

    return [{
        "run_accession":        (run.get("accession", run)
                                 if isinstance(run, dict) else str(run)),
        "experiment_accession": "N/A",
        "scientific_name":      sci_name,
        "tax_id":               attrs.get("taxon_id", "N/A"),
        "library_strategy":     "N/A",
        "library_layout":       "N/A",
        "instrument_platform":  "N/A",
        "instrument_model":     "N/A",
        "fastq_ftp":            "N/A",
        "sample_alias":         accession,
    } for run in runs] if runs else None


# ─────────────────────────────────────────────────────────────────────────────
# WORLD 2 — NCBI ENTREZ QUERY (RefSeq / GenBank nucleotide / Assembly / WGS)
# ─────────────────────────────────────────────────────────────────────────────

ENTREZ_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"


def query_entrez_nucleotide(accession: str, session: requests.Session) -> dict | None:
    """
    Queries NCBI Entrez for a GenBank/RefSeq/WGS nucleotide accession.
    Returns sequence metadata + FASTA, or None ONLY when NCBI answered and the
    accession genuinely isn't in db=nuccore (esummary returns an empty idlist).

    Deliberately does NOT swallow transport/HTTP/parse failures. A timeout,
    an HTTP 429 (rate-limit), a 5xx, or a non-JSON error page propagates as an
    exception so the caller can retry it and, if it persists, record an ERROR
    rather than a false NOT_FOUND. Collapsing those into None (the old
    `except Exception: return None`) is exactly what mislabeled ~10% of job #10
    as "not found" when the records existed — see docs/KNOWN_ISSUES.md.

    Rate limiting is applied per outbound request, not per call: this function
    issues TWO requests (esummary + efetch), so acquiring once per request is
    what keeps the real outbound rate under NCBI's ceiling. Acquiring once per
    call (as fetch_one_world2 used to) undercounted by 2x and was the primary
    driver of the 429 throttling behind job #10's false negatives.
    """
    entrez_rate_limiter.acquire()
    r = session.get(
        f"{ENTREZ_BASE}/esummary.fcgi",
        params={"db": "nuccore", "id": accession, "retmode": "json",
                **( {"api_key": NCBI_API_KEY} if NCBI_API_KEY else {})},
        timeout=REQUEST_TIMEOUT
    )
    r.raise_for_status()
    data = r.json()
    result_block = data.get("result", {})
    uids = result_block.get("uids", [])
    if not uids:
        return None  # genuine "not in nuccore" — NCBI answered, record absent

    summary = result_block.get(uids[0], {})

    organism    = summary.get("organism", "N/A")
    title       = summary.get("title", "N/A")
    seq_length  = summary.get("slen", "N/A")
    mol_type    = summary.get("biomol", "N/A")
    create_date = summary.get("createdate", "N/A")
    tax_id      = summary.get("taxid", "N/A")

    entrez_rate_limiter.acquire()
    r2 = session.get(
        f"{ENTREZ_BASE}/efetch.fcgi",
        params={"db": "nuccore", "id": accession,
                "rettype": "fasta", "retmode": "text",
                **( {"api_key": NCBI_API_KEY} if NCBI_API_KEY else {})},
        timeout=REQUEST_TIMEOUT
    )
    r2.raise_for_status()
    fasta_text = r2.text.strip()

    return {
        "accession":        accession,
        "scientific_name":  organism,
        "tax_id":           tax_id,
        "title":            title,
        "sequence_length":  seq_length,
        "molecule_type":    mol_type,
        "submission_date":  create_date,
        "fasta_sequence":   fasta_text,
        "record_type":      classify_accession(accession),
    }


# Global rate limiter for outbound NCBI Entrez requests — enforces NCBI's
# documented rate limit (not just a concurrency cap) across every accession,
# job, and thread that calls query_entrez_nucleotide(), including every
# concurrent job from every user when this module is imported by the
# Nucleva web app (see PHASE0_BRIEF Task 1, requirement 7). See
# rate_limiter.py for why this is only a true global limiter within one
# running process.
entrez_rate_limiter = SlidingWindowRateLimiter(
    ENTREZ_RATE_WITH_KEY if NCBI_API_KEY else ENTREZ_RATE_NO_KEY
)


def fetch_one_world2(accession: str, expected_species: dict) -> dict:
    """
    Fetches a single World 2 (GenBank/RefSeq/Assembly/WGS) accession via Entrez.
    Returns a result row matching the same shape as World 1 results,
    so both can live in the same output table.
    """
    expected_sp = expected_species.get(accession, "")
    session = requests.Session()

    # Retry ONLY transient failures (exceptions). A None return means NCBI
    # answered and the record genuinely isn't there — retrying that is pointless
    # and just burns quota, so we break on it immediately. The rate limiter is
    # now acquired per-request inside query_entrez_nucleotide(), not here.
    record = None
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            record = query_entrez_nucleotide(accession, session)
            last_error = None
            break  # definitive verdict: a dict (found) or None (genuinely absent)
        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES - 1:
                wait = RETRY_DELAY * (attempt + 1)  # 2s, 4s, 6s
                time.sleep(wait)

    if record is None and last_error is not None:
        # Transient failure that survived every retry. Do NOT call this
        # NOT_FOUND — the accession may well exist; we simply never got a
        # verdict from NCBI. Mislabeling this as NOT_FOUND is precisely the
        # job #10 bug. Surface it as ERROR (counted separately, logged) so it's
        # visible and retryable instead of silently recorded as missing data.
        print(f"[ena] World 2 fetch ERROR for {accession}: "
              f"{type(last_error).__name__}: {last_error}")
        return {
            "sample_accession":     accession,
            "run_accession":        "ERROR",
            "experiment_accession": "N/A",
            "species_in_db":        "N/A",
            "tax_id":               "N/A",
            "expected_species":     expected_sp or "Not provided",
            "species_match":        "N/A",
            "source_database":      f"NCBI Nucleotide query failed ({type(last_error).__name__}) "
                                    f"— not confirmed absent",
            "library_strategy":     "N/A",
            "library_layout":       "N/A",
            "instrument_platform":  "N/A",
            "instrument_model":     "N/A",
            "fastq_ftp":            "N/A",
            "status":               "ERROR",
            "record_type":          classify_accession(accession),
            "sequence_length":      "N/A",
            "molecule_type":        "N/A",
            "fasta_preview":        "N/A",
        }

    if record is None:
        return {
            "sample_accession":     accession,
            "run_accession":        "NOT_FOUND",
            "experiment_accession": "N/A",
            "species_in_db":        "N/A",
            "tax_id":               "N/A",
            "expected_species":     expected_sp or "Not provided",
            "species_match":        "N/A",
            "source_database":      "Not found in NCBI Nucleotide",
            "library_strategy":     "N/A",
            "library_layout":       "N/A",
            "instrument_platform":  "N/A",
            "instrument_model":     "N/A",
            "fastq_ftp":            "N/A",
            "status":               "NOT_FOUND",
            "record_type":          classify_accession(accession),
            "sequence_length":      "N/A",
            "molecule_type":        "N/A",
            "fasta_preview":        "N/A",
        }

    fetched_sp = record.get("scientific_name", "N/A") or "N/A"
    if expected_sp:
        match = species_match(fetched_sp, expected_sp)
        match_label = "✓ Match" if match else "✗ MISMATCH"
    else:
        match_label = "Not verified (no expected species)"

    fasta_full = record.get("fasta_sequence", "")
    fasta_preview = (fasta_full[:200] + "...") if len(fasta_full) > 200 else fasta_full

    return {
        "sample_accession":     accession,
        "run_accession":        "N/A (sequence record, not a run)",
        "experiment_accession": "N/A",
        "species_in_db":        fetched_sp,
        "tax_id":               record.get("tax_id", "N/A"),
        "expected_species":     expected_sp or "Not provided",
        "species_match":        match_label,
        "source_database":      "NCBI Nucleotide (Entrez)",
        "library_strategy":     "N/A",
        "library_layout":       "N/A",
        "instrument_platform":  "N/A",
        "instrument_model":     "N/A",
        "fastq_ftp":            "N/A",
        "status":               "OK",
        "record_type":          record.get("record_type", "unknown"),
        "sequence_length":      record.get("sequence_length", "N/A"),
        "molecule_type":        record.get("molecule_type", "N/A"),
        "fasta_preview":        fasta_preview,
        "_fasta_full":          fasta_full,
    }


# ─────────────────────────────────────────────────────────────────────────────
# WORLD 4 — NCBI ENTREZ PROTEIN QUERY (RefSeq protein: NP_/XP_/YP_/WP_/AP_)
# ─────────────────────────────────────────────────────────────────────────────
# These accessions live in NCBI's db=protein, a completely separate Entrez
# database from World 2's db=nuccore. Previously misclassified as plain
# 'refseq' (World 2) and routed through fetch_one_world2(), which always
# queries db=nuccore — every one of these accessions silently came back
# NOT_FOUND regardless of whether the accession was real. See
# docs/KNOWN_ISSUES.md.

def query_entrez_protein(accession: str, session: requests.Session) -> dict | None:
    """
    Queries NCBI Entrez db=protein for a RefSeq PROTEIN accession. Same
    shape as query_entrez_nucleotide(), just a different Entrez database.

    Returns None only when NCBI answered and the accession genuinely isn't in
    db=protein (empty idlist). Transient failures propagate as exceptions; each
    of the two requests (esummary + efetch) acquires the shared NCBI rate
    limiter individually (per-request, not per-call — the same 2x undercount
    that drove job #10's throttling existed here too).
    """
    entrez_rate_limiter.acquire()
    r = session.get(
        f"{ENTREZ_BASE}/esummary.fcgi",
        params={"db": "protein", "id": accession, "retmode": "json",
                **( {"api_key": NCBI_API_KEY} if NCBI_API_KEY else {})},
        timeout=REQUEST_TIMEOUT
    )
    r.raise_for_status()
    data = r.json()
    result_block = data.get("result", {})
    uids = result_block.get("uids", [])
    if not uids:
        return None

    summary = result_block.get(uids[0], {})

    organism    = summary.get("organism", "N/A")
    title       = summary.get("title", "N/A")
    seq_length  = summary.get("slen", "N/A")
    mol_type    = summary.get("moltype", "N/A")
    create_date = summary.get("createdate", "N/A")
    tax_id      = summary.get("taxid", "N/A")

    entrez_rate_limiter.acquire()
    r2 = session.get(
        f"{ENTREZ_BASE}/efetch.fcgi",
        params={"db": "protein", "id": accession,
                "rettype": "fasta", "retmode": "text",
                **( {"api_key": NCBI_API_KEY} if NCBI_API_KEY else {})},
        timeout=REQUEST_TIMEOUT
    )
    r2.raise_for_status()
    fasta_text = r2.text.strip()

    return {
        "accession":        accession,
        "scientific_name":  organism,
        "tax_id":           tax_id,
        "title":            title,
        "sequence_length":  seq_length,
        "molecule_type":    mol_type,
        "submission_date":  create_date,
        "fasta_sequence":   fasta_text,
        "record_type":      classify_accession(accession),
    }


def fetch_one_refseq_protein(accession: str, expected_species: dict) -> dict:
    """
    Fetches a single World 4 (RefSeq protein) accession via NCBI Entrez
    db=protein. Returns a result row in the same shape as World 2/3 results,
    so all three can live in the same "Sequence Records" output.
    """
    expected_sp = expected_species.get(accession, "")
    session = requests.Session()

    # Retry only transient failures (exceptions); a None return is a definitive
    # "not in db=protein". Rate limiting now lives inside query_entrez_protein.
    record = None
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            record = query_entrez_protein(accession, session)
            last_error = None
            break
        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY * (attempt + 1))  # 2s, 4s, 6s

    if record is None and last_error is not None:
        print(f"[ena] World 4 protein fetch ERROR for {accession}: "
              f"{type(last_error).__name__}: {last_error}")
        return {
            "sample_accession":     accession,
            "run_accession":        "ERROR",
            "experiment_accession": "N/A",
            "species_in_db":        "N/A",
            "tax_id":               "N/A",
            "expected_species":     expected_sp or "Not provided",
            "species_match":        "N/A",
            "source_database":      f"NCBI Protein query failed "
                                    f"({type(last_error).__name__}) — not confirmed absent",
            "library_strategy":     "N/A",
            "library_layout":       "N/A",
            "instrument_platform":  "N/A",
            "instrument_model":     "N/A",
            "fastq_ftp":            "N/A",
            "status":               "ERROR",
            "record_type":          classify_accession(accession),
            "sequence_length":      "N/A",
            "molecule_type":        "N/A",
            "fasta_preview":        "N/A",
        }

    if record is None:
        return {
            "sample_accession":     accession,
            "run_accession":        "NOT_FOUND",
            "experiment_accession": "N/A",
            "species_in_db":        "N/A",
            "tax_id":               "N/A",
            "expected_species":     expected_sp or "Not provided",
            "species_match":        "N/A",
            "source_database":      "Not found in NCBI Protein",
            "library_strategy":     "N/A",
            "library_layout":       "N/A",
            "instrument_platform":  "N/A",
            "instrument_model":     "N/A",
            "fastq_ftp":            "N/A",
            "status":               "NOT_FOUND",
            "record_type":          classify_accession(accession),
            "sequence_length":      "N/A",
            "molecule_type":        "N/A",
            "fasta_preview":        "N/A",
        }

    fetched_sp = record.get("scientific_name", "N/A") or "N/A"
    if expected_sp:
        match = species_match(fetched_sp, expected_sp)
        match_label = "✓ Match" if match else "✗ MISMATCH"
    else:
        match_label = "Not verified (no expected species)"

    fasta_full = record.get("fasta_sequence", "")
    fasta_preview = (fasta_full[:200] + "...") if len(fasta_full) > 200 else fasta_full

    return {
        "sample_accession":     accession,
        "run_accession":        "N/A (sequence record, not a run)",
        "experiment_accession": "N/A",
        "species_in_db":        fetched_sp,
        "tax_id":               record.get("tax_id", "N/A"),
        "expected_species":     expected_sp or "Not provided",
        "species_match":        match_label,
        "source_database":      "NCBI Protein (Entrez)",
        "library_strategy":     "N/A",
        "library_layout":       "N/A",
        "instrument_platform":  "N/A",
        "instrument_model":     "N/A",
        "fastq_ftp":            "N/A",
        "status":               "OK",
        "record_type":          record.get("record_type", "unknown"),
        "sequence_length":      record.get("sequence_length", "N/A"),
        "molecule_type":        record.get("molecule_type", "N/A"),
        "fasta_preview":        fasta_preview,
        "_fasta_full":          fasta_full,
    }


# ─────────────────────────────────────────────────────────────────────────────
# ASSEMBLY — NCBI db=assembly QUERY (GCA_/GCF_) — metadata only, no download
# ─────────────────────────────────────────────────────────────────────────────
# Assembly accessions do NOT have a single fetchable FASTA sequence via
# Entrez — confirmed live: efetch explicitly rejects db=assembly with
# rettype=fasta ("Database: assembly - is not supported for rettype=fasta").
# A real assembly is a whole genome package (multi-hundred-MB to multi-GB),
# not one sequence record, and this project's own established rule (see
# CLAUDE.md Performance Expectations) is to never bulk-download full genomes
# to the user's local machine. So this deliberately returns metadata +
# species verification + the official FTP path only, never sequence content.
# Previously these accessions were misrouted through fetch_one_world2()
# (db=nuccore), which cannot resolve an assembly accession at all and always
# returned NOT_FOUND for even a genuinely valid assembly. See
# docs/KNOWN_ISSUES.md.

def query_entrez_assembly(accession: str, session: requests.Session) -> dict | None:
    """
    Queries NCBI Entrez db=assembly for genome assembly metadata (organism,
    assembly name/status, FTP path).

    Returns None only when NCBI answered and the accession genuinely isn't in
    db=assembly (empty idlist / empty summary). Transient failures propagate.
    Both requests (esearch + esummary) now acquire the shared NCBI rate limiter
    and carry the API key — this path previously acquired the limiter ZERO times
    and sent no key, so it ran completely uncounted against NCBI's ceiling.
    """
    entrez_rate_limiter.acquire()
    r = session.get(
        f"{ENTREZ_BASE}/esearch.fcgi",
        params={"db": "assembly", "term": accession, "retmode": "json",
                **( {"api_key": NCBI_API_KEY} if NCBI_API_KEY else {})},
        timeout=REQUEST_TIMEOUT
    )
    r.raise_for_status()
    ids = r.json().get("esearchresult", {}).get("idlist", [])
    if not ids:
        return None

    entrez_rate_limiter.acquire()
    r2 = session.get(
        f"{ENTREZ_BASE}/esummary.fcgi",
        params={"db": "assembly", "id": ids[0], "retmode": "json",
                **( {"api_key": NCBI_API_KEY} if NCBI_API_KEY else {})},
        timeout=REQUEST_TIMEOUT
    )
    r2.raise_for_status()
    result_block = r2.json().get("result", {})
    summary = result_block.get(ids[0], {})
    if not summary:
        return None

    return {
        "accession":        accession,
        "scientific_name":  summary.get("organism", "N/A"),
        "tax_id":           summary.get("speciestaxid", "N/A"),
        "assembly_name":    summary.get("assemblyname", "N/A"),
        "assembly_status":  summary.get("assemblystatus", "N/A"),
        "ftp_path":         (summary.get("ftppath_refseq")
                              or summary.get("ftppath_genbank") or "N/A"),
    }


def fetch_one_assembly(accession: str, expected_species: dict) -> dict:
    """
    Fetches metadata (not sequence content) for a genome ASSEMBLY accession
    via NCBI db=assembly. Returns a result row in the same shape as other
    World 2/3/4 results, minus "_fasta_full" — deliberately absent, not
    empty, so it's naturally excluded from FASTA output (see
    write_fasta_file()'s caller in save_results()).
    """
    expected_sp = expected_species.get(accession, "")
    session = requests.Session()

    # Retry only transient failures (exceptions); a None return is a definitive
    # "not in db=assembly". Rate limiting now lives inside query_entrez_assembly.
    record = None
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            record = query_entrez_assembly(accession, session)
            last_error = None
            break
        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY * (attempt + 1))

    if record is None and last_error is not None:
        print(f"[ena] Assembly fetch ERROR for {accession}: "
              f"{type(last_error).__name__}: {last_error}")
        return {
            "sample_accession":     accession,
            "run_accession":        "ERROR",
            "experiment_accession": "N/A",
            "species_in_db":        "N/A",
            "tax_id":               "N/A",
            "expected_species":     expected_sp or "Not provided",
            "species_match":        "N/A",
            "source_database":      f"NCBI Assembly query failed "
                                    f"({type(last_error).__name__}) — not confirmed absent",
            "library_strategy":     "N/A",
            "library_layout":       "N/A",
            "instrument_platform":  "N/A",
            "instrument_model":     "N/A",
            "fastq_ftp":            "N/A",
            "status":               "ERROR",
            "record_type":          classify_accession(accession),
            "sequence_length":      "N/A",
            "molecule_type":        "N/A",
            "fasta_preview":        "N/A",
            "ftp_path":             "N/A",
        }

    if record is None:
        return {
            "sample_accession":     accession,
            "run_accession":        "NOT_FOUND",
            "experiment_accession": "N/A",
            "species_in_db":        "N/A",
            "tax_id":               "N/A",
            "expected_species":     expected_sp or "Not provided",
            "species_match":        "N/A",
            "source_database":      "Not found in NCBI Assembly",
            "library_strategy":     "N/A",
            "library_layout":       "N/A",
            "instrument_platform":  "N/A",
            "instrument_model":     "N/A",
            "fastq_ftp":            "N/A",
            "status":               "NOT_FOUND",
            "record_type":          classify_accession(accession),
            "sequence_length":      "N/A",
            "molecule_type":        "N/A",
            "fasta_preview":        "N/A",
            "ftp_path":             "N/A",
        }

    fetched_sp = record.get("scientific_name", "N/A") or "N/A"
    if expected_sp:
        match = species_match(fetched_sp, expected_sp)
        match_label = "✓ Match" if match else "✗ MISMATCH"
    else:
        match_label = "Not verified (no expected species)"

    return {
        "sample_accession":     accession,
        "run_accession":        "N/A (genome assembly, not a run)",
        "experiment_accession": "N/A",
        "species_in_db":        fetched_sp,
        "tax_id":               record.get("tax_id", "N/A"),
        "expected_species":     expected_sp or "Not provided",
        "species_match":        match_label,
        "source_database":      "NCBI Assembly (Entrez)",
        "library_strategy":     "N/A",
        "library_layout":       "N/A",
        "instrument_platform":  "N/A",
        "instrument_model":     "N/A",
        "fastq_ftp":            "N/A",
        "status":               "OK",
        "record_type":          "assembly",
        "sequence_length":      "N/A (whole-genome assembly, not a single sequence)",
        "molecule_type":        record.get("assembly_status", "N/A"),
        "fasta_preview":        "N/A — genome assembly; see ftp_path",
        "ftp_path":             record.get("ftp_path", "N/A"),
        # No "_fasta_full" key — deliberately absent, not "": see docstring.
    }


# ─────────────────────────────────────────────────────────────────────────────
# WORLD 3 — UNIPROT QUERY (protein accessions — separate database, not NCBI)
# ─────────────────────────────────────────────────────────────────────────────

UNIPROT_BASE = "https://rest.uniprot.org/uniprotkb"


def query_uniprot(accession: str, session: requests.Session) -> dict | None:
    """
    Queries UniProt REST API for a protein accession.

    Returns None only when UniProt genuinely has no such entry (HTTP 404 / 400).
    Transient failures (timeout, HTTP 429/5xx, malformed JSON) propagate as
    exceptions so fetch_one_world3() can record ERROR instead of a false
    NOT_FOUND. UniProt is a separate service from NCBI, with its own rate limits;
    it is not gated by the NCBI Entrez rate limiter (and the codebase has no
    dedicated UniProt limiter today — noted in docs/KNOWN_ISSUES.md).
    """
    # Get structured metadata (organism, protein name, sequence length)
    r = session.get(
        f"{UNIPROT_BASE}/{accession}.json",
        timeout=REQUEST_TIMEOUT
    )
    if r.status_code in _GENUINE_ABSENT_STATUS:
        return None
    r.raise_for_status()
    data = r.json()

    organism   = data.get("organism", {}).get("scientificName", "N/A")
    tax_id     = data.get("organism", {}).get("taxonId", "N/A")
    seq_info   = data.get("sequence", {})
    seq_length = seq_info.get("length", "N/A")
    protein_desc = (
        data.get("proteinDescription", {})
            .get("recommendedName", {})
            .get("fullName", {})
            .get("value", "N/A")
    )

    # Get the FASTA sequence
    r2 = session.get(
        f"{UNIPROT_BASE}/{accession}.fasta",
        timeout=REQUEST_TIMEOUT
    )
    if r2.status_code in _GENUINE_ABSENT_STATUS:
        return None
    r2.raise_for_status()
    fasta_text = r2.text.strip()

    return {
        "accession":        accession,
        "scientific_name":  organism,
        "tax_id":           tax_id,
        "protein_name":     protein_desc,
        "sequence_length":  seq_length,
        "fasta_sequence":   fasta_text,
        "record_type":      "uniprot_protein",
    }


def fetch_one_world3(accession: str, expected_species: dict) -> dict:
    """
    Fetches a single World 3 (UniProt protein) accession.
    Returns a result row matching the same shape as World 1/2 results.
    """
    expected_sp = expected_species.get(accession, "")
    session = requests.Session()

    # Retry only transient failures (exceptions); a None return is a definitive
    # "not in UniProt" (a 404/400 from the REST API).
    record = None
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            record = query_uniprot(accession, session)
            last_error = None
            break
        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY * (attempt + 1))

    if record is None and last_error is not None:
        print(f"[ena] World 3 UniProt fetch ERROR for {accession}: "
              f"{type(last_error).__name__}: {last_error}")
        return {
            "sample_accession":     accession,
            "run_accession":        "ERROR",
            "experiment_accession": "N/A",
            "species_in_db":        "N/A",
            "tax_id":               "N/A",
            "expected_species":     expected_sp or "Not provided",
            "species_match":        "N/A",
            "source_database":      f"UniProt query failed "
                                    f"({type(last_error).__name__}) — not confirmed absent",
            "library_strategy":     "N/A",
            "library_layout":       "N/A",
            "instrument_platform":  "N/A",
            "instrument_model":     "N/A",
            "fastq_ftp":            "N/A",
            "status":               "ERROR",
            "record_type":          "uniprot_protein",
            "sequence_length":      "N/A",
            "molecule_type":        "protein",
            "fasta_preview":        "N/A",
        }

    if record is None:
        return {
            "sample_accession":     accession,
            "run_accession":        "NOT_FOUND",
            "experiment_accession": "N/A",
            "species_in_db":        "N/A",
            "tax_id":               "N/A",
            "expected_species":     expected_sp or "Not provided",
            "species_match":        "N/A",
            "source_database":      "Not found in UniProt",
            "library_strategy":     "N/A",
            "library_layout":       "N/A",
            "instrument_platform":  "N/A",
            "instrument_model":     "N/A",
            "fastq_ftp":            "N/A",
            "status":               "NOT_FOUND",
            "record_type":          "uniprot_protein",
            "sequence_length":      "N/A",
            "molecule_type":        "protein",
            "fasta_preview":        "N/A",
        }

    fetched_sp = record.get("scientific_name", "N/A") or "N/A"
    if expected_sp:
        match = species_match(fetched_sp, expected_sp)
        match_label = "✓ Match" if match else "✗ MISMATCH"
    else:
        match_label = "Not verified (no expected species)"

    fasta_full = record.get("fasta_sequence", "")
    fasta_preview = (fasta_full[:200] + "...") if len(fasta_full) > 200 else fasta_full

    return {
        "sample_accession":     accession,
        "run_accession":        "N/A (protein record, not a run)",
        "experiment_accession": "N/A",
        "species_in_db":        fetched_sp,
        "tax_id":               record.get("tax_id", "N/A"),
        "expected_species":     expected_sp or "Not provided",
        "species_match":        match_label,
        "source_database":      "UniProt",
        "library_strategy":     "N/A",
        "library_layout":       "N/A",
        "instrument_platform":  "N/A",
        "instrument_model":     "N/A",
        "fastq_ftp":            "N/A",
        "status":               "OK",
        "record_type":          "uniprot_protein",
        "sequence_length":      record.get("sequence_length", "N/A"),
        "molecule_type":        "protein",
        "fasta_preview":        fasta_preview,
        "_fasta_full":          fasta_full,
        "_protein_name":       record.get("protein_name", "N/A"),
    }


# ─────────────────────────────────────────────────────────────────────────────
# FETCH ONE SAMPLE — tries ENA → NCBI → DDBJ
# ─────────────────────────────────────────────────────────────────────────────

def fetch_one(accession: str, expected_species: dict,
              session: requests.Session) -> list:
    """
    Tries ENA → NCBI SRA → DDBJ in order.
    Only marks NOT_FOUND if all 3 fail after MAX_RETRIES attempts.
    Adds species verification result to every record.
    """
    expected_sp = expected_species.get(accession, "")
    raw_records = None
    source_db   = None
    confirmed_absent = False
    last_error  = None

    for attempt in range(MAX_RETRIES):
        attempt_had_error = False
        # Try ENA → NCBI SRA → DDBJ. A query returning None means that database
        # gave a clean "not here"; a query raising means it failed transiently.
        # We keep falling through to the next database either way, but track
        # whether anything errored so we don't mistake an unreachable database
        # for a confirmed absence.
        for query_fn, name in ((query_ena, "ENA"), (query_ncbi, "NCBI SRA"), (query_ddbj, "DDBJ")):
            try:
                raw_records = query_fn(accession, session)
            except Exception as e:
                attempt_had_error = True
                last_error = e
                print(f"[ena] World 1 {name} query error for {accession}: "
                      f"{type(e).__name__}: {e}")
                raw_records = None
            if raw_records:
                source_db = name
                break
        if raw_records:
            break
        if not attempt_had_error:
            # Every database answered cleanly and none had it — a retry can't
            # change that, so stop now and record a genuine NOT_FOUND.
            confirmed_absent = True
            break
        if attempt < MAX_RETRIES - 1:
            time.sleep(RETRY_DELAY)

    # Transient failures that never resolved — do NOT call this NOT_FOUND (the
    # job #10 mislabel). We never got a clean "not here" from every database.
    if not raw_records and not confirmed_absent:
        print(f"[ena] World 1 fetch ERROR for {accession}: "
              f"{type(last_error).__name__}: {last_error}")
        return [{
            "sample_accession":     accession,
            "run_accession":        "ERROR",
            "experiment_accession": "N/A",
            "species_in_db":        "N/A",
            "tax_id":               "N/A",
            "expected_species":     expected_sp or "Not provided",
            "species_match":        "N/A",
            "source_database":      f"ENA/NCBI/DDBJ query failed "
                                    f"({type(last_error).__name__}) — not confirmed absent",
            "library_strategy":     "N/A",
            "library_layout":       "N/A",
            "instrument_platform":  "N/A",
            "instrument_model":     "N/A",
            "fastq_ftp":            "N/A",
            "status":               "ERROR",
            "record_type":          classify_accession(accession),
        }]

    # Not found in any database (all gave a clean negative answer)
    if not raw_records:
        return [{
            "sample_accession":     accession,
            "run_accession":        "NOT_FOUND",
            "experiment_accession": "N/A",
            "species_in_db":        "N/A",
            "tax_id":               "N/A",
            "expected_species":     expected_sp or "Not provided",
            "species_match":        "N/A",
            "source_database":      "Not found in ENA / NCBI / DDBJ",
            "library_strategy":     "N/A",
            "library_layout":       "N/A",
            "instrument_platform":  "N/A",
            "instrument_model":     "N/A",
            "fastq_ftp":            "N/A",
            "status":               "NOT_FOUND",
            "record_type":          classify_accession(accession),
        }]

    # Build result rows with species verification
    results = []
    for rec in raw_records:
        fetched_sp = rec.get("scientific_name", "N/A") or "N/A"

        if expected_sp:
            match       = species_match(fetched_sp, expected_sp)
            match_label = "✓ Match" if match else "✗ MISMATCH"
        else:
            match_label = "Not verified (no expected species)"

        results.append({
            "sample_accession":     accession,
            "run_accession":        rec.get("run_accession",        "N/A"),
            "experiment_accession": rec.get("experiment_accession", "N/A"),
            "species_in_db":        fetched_sp,
            "tax_id":               rec.get("tax_id",               "N/A"),
            "expected_species":     expected_sp or "Not provided",
            "species_match":        match_label,
            "source_database":      source_db,
            "library_strategy":     rec.get("library_strategy",     "N/A"),
            "library_layout":       rec.get("library_layout",       "N/A"),
            "instrument_platform":  rec.get("instrument_platform",  "N/A"),
            "instrument_model":     rec.get("instrument_model",     "N/A"),
            "fastq_ftp":            rec.get("fastq_ftp",            "N/A"),
            "status":               "OK",
            "record_type":          classify_accession(accession),
        })
    return results


# ─────────────────────────────────────────────────────────────────────────────
# PARALLEL FETCH — 15 workers with checkpoint/resume
# ─────────────────────────────────────────────────────────────────────────────

def _checkpoint_path_for(input_file: str = "") -> str:
    """
    Each input file gets its OWN checkpoint file, named after it.
    This is essential for running multiple datasets in parallel — without
    this, every concurrently-running file would read and write the same
    ena_pipeline_checkpoint.json and corrupt each other's progress.
    """
    if not input_file:
        return CHECKPOINT_FILE
    safe_name = re.sub(r'[^A-Za-z0-9_.-]', '_', Path(input_file).stem)
    return f"ena_pipeline_checkpoint_{safe_name}.json"


def load_checkpoint(input_file: str = "") -> dict:
    path = _checkpoint_path_for(input_file)
    if Path(path).exists():
        with open(path) as f:
            return json.load(f)
    return {}


def save_checkpoint(done: dict, input_file: str = ""):
    path = _checkpoint_path_for(input_file)
    with open(path, "w") as f:
        json.dump(done, f)


def fetch_one_routed(accession: str, expected_species: dict, session: requests.Session):
    """
    Routes an accession to the correct pipeline based on its classification:
      World 1 (SRA/BioSample/BioProject/Study)   → fetch_one (ENA → NCBI → DDBJ)
      Assembly (GCA_/GCF_)                       → fetch_one_assembly (NCBI Entrez, metadata only)
      World 2 (RefSeq nucleotide/GenBank/WGS)     → fetch_one_world2 (NCBI Entrez, db=nuccore)
      World 3 (UniProt protein)                  → fetch_one_world3 (UniProt REST)
      World 4 (RefSeq protein)                   → fetch_one_refseq_protein (NCBI Entrez, db=protein)

    Assembly is checked ahead of the generic WORLD_2_TYPES branch even
    though 'assembly' is still a member of that set (kept there so it's
    still counted/grouped as a World 2 category everywhere else) — it needs
    a different fetch function, not just a different database parameter,
    since it has no single fetchable sequence (see fetch_one_assembly()).
    """
    record_type = classify_accession(accession)

    if record_type in WORLD_1_TYPES:
        return fetch_one(accession, expected_species, session)
    elif record_type == 'assembly':
        return [fetch_one_assembly(accession, expected_species)]
    elif record_type in WORLD_2_TYPES:
        return [fetch_one_world2(accession, expected_species)]
    elif record_type in WORLD_3_TYPES:
        return [fetch_one_world3(accession, expected_species)]
    elif record_type in WORLD_4_TYPES:
        return [fetch_one_refseq_protein(accession, expected_species)]
    else:
        # Unknown format — try World 1 first (most common), it will
        # mark as NOT_FOUND if it genuinely doesn't match anything
        return fetch_one(accession, expected_species, session)


def fetch_all(accessions: list, expected_species: dict,
              resume: bool, log_prefix: str = "",
              input_file: str = "") -> pd.DataFrame:

    def p(msg=""):
        print(f"{log_prefix}{msg}")

    # Classify all accessions up front so we can report the mix to the user
    classified = {acc: classify_accession(acc) for acc in accessions}
    world1_accs = [a for a, t in classified.items() if t in WORLD_1_TYPES]
    world2_accs = [a for a, t in classified.items() if t in WORLD_2_TYPES]
    world3_accs = [a for a, t in classified.items() if t in WORLD_3_TYPES]
    world4_accs = [a for a, t in classified.items() if t in WORLD_4_TYPES]
    unknown_accs = [a for a, t in classified.items() if t == 'unknown']

    p(f"\n[2/3] Fetching accessions — mixed-type detection active...")
    if world1_accs:
        p(f"      ✓ {len(world1_accs)} sequencing-run accessions "
          f"(SRA/BioSample) → ENA/NCBI/DDBJ → FASTQ")
    if world2_accs:
        type_counts = {}
        for a in world2_accs:
            t = classified[a]
            type_counts[t] = type_counts.get(t, 0) + 1
        breakdown = ", ".join(f"{v} {k}" for k, v in type_counts.items())
        p(f"      ✓ {len(world2_accs)} sequence-record accessions "
          f"({breakdown}) → NCBI Entrez → FASTA/metadata")
    if world3_accs:
        p(f"      ✓ {len(world3_accs)} protein accessions "
          f"(UniProt) → UniProt REST → FASTA")
    if world4_accs:
        p(f"      ✓ {len(world4_accs)} RefSeq protein accessions "
          f"(NP/XP/YP/WP/AP) → NCBI Entrez (protein) → FASTA")
    if unknown_accs:
        p(f"      ⚠  {len(unknown_accs)} accessions of unrecognised "
          f"format — will attempt SRA lookup as fallback")
    p(f"      {MAX_WORKERS} parallel workers | {len(accessions)} total samples\n")

    # Load checkpoint if resuming — unique to THIS input file
    completed = {}
    if resume:
        completed = load_checkpoint(input_file)
        if completed:
            p(f"      ✓ Resuming — {len(completed)} already done\n")

    remaining  = [a for a in accessions if a not in completed]
    all_results = [item for sublist in completed.values() for item in sublist]

    if not remaining:
        p("      ✓ All accessions already fetched from checkpoint.")
        return pd.DataFrame(all_results)

    done_count = [0]
    total      = len(remaining)
    start_time = time.time()

    # Shared session for connection pooling
    session = requests.Session()
    adapter = requests.adapters.HTTPAdapter(
        pool_connections=MAX_WORKERS,
        pool_maxsize=MAX_WORKERS,
        max_retries=0
    )
    session.mount("https://", adapter)
    session.mount("http://",  adapter)

    def progress(acc, db):
        with PROGRESS_LOCK:
            done_count[0] += 1
            i       = done_count[0]
            pct     = int((i / total) * 35)
            bar     = "█" * pct + "░" * (35 - pct)
            elapsed = time.time() - start_time
            rate    = i / elapsed if elapsed > 0 else 1
            eta     = int((total - i) / rate)
            eta_str = f"{eta // 60}m {eta % 60}s" if eta > 60 else f"{eta}s"
            tag     = f"[{db}]" if "Not found" not in str(db) else "[✗]"
            print(f"{log_prefix}[{bar}] {i}/{total}  {tag} {acc}  ETA: {eta_str}    ",
                  end="\r" if not log_prefix else "\n")

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_map = {
            executor.submit(fetch_one_routed, acc, expected_species, session): acc
            for acc in remaining
        }
        for future in as_completed(future_map):
            acc     = future_map[future]
            records = future.result()
            completed[acc] = records
            all_results.extend(records)
            save_checkpoint(completed, input_file)
            progress(acc, records[0].get("source_database", "NOT_FOUND"))

    session.close()

    ok_count = len([r for r in all_results if r["status"] == "OK"])
    elapsed  = time.time() - start_time
    p(f"\n\n  ✓ Done in {int(elapsed // 60)}m {int(elapsed % 60)}s — "
      f"{ok_count} records retrieved")

    # Clean up THIS file's checkpoint — never touches other files' checkpoints
    ckpt_path = _checkpoint_path_for(input_file)
    if Path(ckpt_path).exists():
        Path(ckpt_path).unlink()

    return pd.DataFrame(all_results)


# ─────────────────────────────────────────────────────────────────────────────
# SHARED FASTA EXPORT  (single source of truth — see PHASE0_BRIEF Task 0)
# ─────────────────────────────────────────────────────────────────────────────
#
# Both the CLI (World 2 GenBank/RefSeq) and, going forward, the web app
# (World 3 UniProt) write FASTA through these two functions so the formatting
# bug fixed here cannot reappear in a second, drifted implementation.
#
# Standard sequence line width. NCBI efetch already returns 70-col wrapping;
# UniProt returns 60. We re-wrap everything to this width so output is
# consistent regardless of source.
FASTA_WRAP_WIDTH = 70


def format_fasta_record(raw_fasta: str, width: int = FASTA_WRAP_WIDTH) -> str:
    """
    Normalize a raw FASTA string (as returned by NCBI efetch / UniProt REST)
    into canonical form:

      - a ``>`` header line, followed by
      - sequence lines hard-wrapped at ``width`` characters (the final,
        shorter line is emitted as-is — no padding, no truncation),
      - NO blank lines anywhere,
      - NO trailing newline (the writer joins records and adds the single
        terminating newline).

    Handles input containing one *or more* records. Returns "" for empty /
    "N/A" / missing input so the writer can skip it — including a pandas
    NaN float, which is what a row lacking the "_fasta_full" key becomes
    once merged into a DataFrame alongside rows that do have it (e.g. an
    assembly row next to a RefSeq protein row — see fetch_one_assembly()).
    """
    if not isinstance(raw_fasta, str) or not raw_fasta or raw_fasta == "N/A":
        return ""

    # Parse into (header, concatenated-sequence) pairs, discarding the source's
    # own line breaks and any stray blank lines.
    records = []
    header = None
    seq_parts = []
    for line in raw_fasta.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            if header is not None:
                records.append((header, "".join(seq_parts)))
            header = line
            seq_parts = []
        else:
            seq_parts.append(line)
    if header is not None:
        records.append((header, "".join(seq_parts)))

    out_lines = []
    for hdr, seq in records:
        out_lines.append(hdr)
        for i in range(0, len(seq), width):
            out_lines.append(seq[i:i + width])
    return "\n".join(out_lines)


def write_fasta_file(raw_records, path, width: int = FASTA_WRAP_WIDTH) -> int:
    """
    Write ``raw_records`` (an iterable of raw FASTA strings) to ``path`` as a
    single well-formed multi-record FASTA file:

      - records written back-to-back — the ``>`` header of record N+1 directly
        follows the last sequence line of record N, with ZERO blank lines,
      - the file ends with exactly one trailing newline,
      - every record re-wrapped to ``width`` columns.

    Returns the number of records actually written (empty / "N/A" skipped).
    """
    blocks = []
    for raw in raw_records:
        block = format_fasta_record(raw, width)
        if block:
            blocks.append(block)

    with open(path, "w") as fh:
        if blocks:
            fh.write("\n".join(blocks))
            fh.write("\n")

    return len(blocks)


# ─────────────────────────────────────────────────────────────────────────────
# STEP 3 — SAVE RESULTS TO EXCEL
# ─────────────────────────────────────────────────────────────────────────────

def save_results(df: pd.DataFrame, output_path: str, has_species: bool):

    print(f"\n[3/3] Saving results to: {output_path}")

    # Split into World 1 (sequencing runs) and World 2+3 (sequence/protein records)
    has_record_type = "record_type" in df.columns
    if has_record_type:
        record_world_mask = df["record_type"].isin(WORLD_2_TYPES | WORLD_3_TYPES | WORLD_4_TYPES)
        world1_df   = df[~record_world_mask].copy()
        world2_df   = df[record_world_mask].copy()
    else:
        world1_df = df.copy()
        world2_df = pd.DataFrame()

    ok_df     = world1_df[world1_df["status"] == "OK"].copy()
    notfound  = world1_df[world1_df["status"] == "NOT_FOUND"].copy()
    mismatch  = ok_df[ok_df["species_match"].str.startswith("✗", na=False)].copy() \
                if has_species else pd.DataFrame()

    ok_world2 = world2_df[world2_df["status"] == "OK"].copy() if not world2_df.empty else pd.DataFrame()
    notfound_world2 = world2_df[world2_df["status"] == "NOT_FOUND"].copy() if not world2_df.empty else pd.DataFrame()

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:

        # ── Sheet 1: All Results (World 1 — sequencing runs) ─────────────
        col_order = [
            "sample_accession", "species_in_db", "expected_species",
            "species_match", "tax_id", "run_accession",
            "experiment_accession", "source_database",
            "library_strategy", "library_layout",
            "instrument_platform", "instrument_model",
            "fastq_ftp", "status"
        ]
        col_order = [c for c in col_order if c in world1_df.columns]
        if not world1_df.empty:
            world1_df[col_order].to_excel(writer, sheet_name="All Results", index=False)

        # ── Sheet 1b: Sequence Records (World 2/3/4 — GenBank/RefSeq/Assembly/UniProt) ─
        if not world2_df.empty:
            seq_col_order = [
                "sample_accession", "record_type", "species_in_db",
                "expected_species", "species_match", "tax_id",
                "sequence_length", "molecule_type", "source_database",
                "fasta_preview", "ftp_path", "status"
            ]
            seq_col_order = [c for c in seq_col_order if c in world2_df.columns]
            world2_df[seq_col_order].to_excel(
                writer, sheet_name="Sequence Records", index=False)

        # ── Sheet 2: Summary ─────────────────────────────────────────────
        db_counts = ok_df["source_database"].value_counts().to_dict() \
                    if not ok_df.empty else {}
        rows = [
            ("Total accessions queried",        df["sample_accession"].nunique()),
            ("── Sequencing runs (World 1) ──",  ""),
            ("Found in any database",           ok_df["sample_accession"].nunique()
                                                  if not ok_df.empty else 0),
            ("  ↳ via ENA (Europe)",             db_counts.get("ENA",      0)),
            ("  ↳ via NCBI SRA (USA)",           db_counts.get("NCBI SRA", 0)),
            ("  ↳ via DDBJ (Japan)",             db_counts.get("DDBJ",     0)),
            ("Not found in any database",        notfound["sample_accession"].nunique()
                                                  if not notfound.empty else 0),
            ("Total run accession records",      len(ok_df)),
        ]
        if not world2_df.empty:
            rt_counts = ok_world2["record_type"].value_counts().to_dict() \
                        if not ok_world2.empty else {}
            rows += [
                ("── Sequence records (World 2+3) ──", ""),
                ("Found in NCBI Nucleotide / UniProt", ok_world2["sample_accession"].nunique()
                                                      if not ok_world2.empty else 0),
                ("  ↳ RefSeq",                       rt_counts.get("refseq", 0)),
                ("  ↳ GenBank nucleotide",           rt_counts.get("genbank_nucleotide", 0)),
                ("  ↳ Genome assembly",              rt_counts.get("assembly", 0)),
                ("  ↳ WGS/contigs",                  rt_counts.get("wgs", 0)),
                ("  ↳ UniProt protein",               rt_counts.get("uniprot_protein", 0)),
                ("Not found",                        notfound_world2["sample_accession"].nunique()
                                                      if not notfound_world2.empty else 0),
            ]
        if has_species:
            matched    = ok_df[ok_df["species_match"].str.startswith("✓", na=False)] \
                         if not ok_df.empty else pd.DataFrame()
            mismatched = ok_df[ok_df["species_match"].str.startswith("✗", na=False)] \
                         if not ok_df.empty else pd.DataFrame()
            rows += [
                ("Species verified — ✓ Match",    matched["sample_accession"].nunique()
                                                    if not matched.empty else 0),
                ("Species verified — ✗ MISMATCH",  mismatched["sample_accession"].nunique()
                                                    if not mismatched.empty else 0),
            ]
        rows.append(("Run date", datetime.now().strftime("%Y-%m-%d %H:%M")))
        pd.DataFrame(rows, columns=["Metric", "Value"]).to_excel(
            writer, sheet_name="Summary", index=False)

        # ── Sheet 3: For Galaxy (World 1 only — Galaxy needs run accessions) ─
        if not ok_df.empty:
            if has_species:
                galaxy = ok_df[ok_df["species_match"].str.startswith("✓", na=False)]
            else:
                galaxy = ok_df
            galaxy[["sample_accession", "run_accession",
                    "species_in_db", "source_database"]]\
                .to_excel(writer, sheet_name="For Galaxy", index=False)

        # ── Sheet 4: Species Breakdown ───────────────────────────────────
        all_ok = pd.concat([ok_df, ok_world2], ignore_index=True) \
                 if not ok_world2.empty else ok_df
        if not all_ok.empty:
            breakdown = (
                all_ok.groupby("species_in_db")
                .agg(
                    sample_count=("sample_accession", "nunique"),
                    example_accession=("sample_accession", "first"),
                )
                .reset_index()
                .rename(columns={
                    "species_in_db":       "Species (from database)",
                    "sample_count":        "Sample Count",
                    "example_accession":   "Example Accession",
                })
                .sort_values("Sample Count", ascending=False)
            )
            breakdown.to_excel(writer, sheet_name="Species Breakdown", index=False)

        # ── Sheet 5: Species Mismatch ────────────────────────────────────
        if has_species and not mismatch.empty:
            mismatch[col_order].to_excel(
                writer, sheet_name="Species Mismatch ⚠", index=False)

        # ── Sheet 6: Not Found ───────────────────────────────────────────
        all_notfound = pd.concat([notfound, notfound_world2], ignore_index=True) \
                       if not notfound_world2.empty else notfound
        if not all_notfound.empty:
            keep_cols = [c for c in ["sample_accession", "expected_species",
                                      "source_database", "status"]
                         if c in all_notfound.columns]
            all_notfound[keep_cols].to_excel(
                writer, sheet_name="Not Found ❌", index=False)

    # ── Write FASTA file for World 2/3/4 sequence records ────────────────
    fasta_path = None
    fasta_written = 0
    if not ok_world2.empty and "_fasta_full" in ok_world2.columns:
        fasta_path = str(Path(output_path).with_suffix("")) + "_sequences.fasta"
        # Use the shared writer so records are back-to-back with no blank line
        # separators (previously wrote "seq + '\n\n'", producing exactly one
        # blank line per record — see PHASE0_BRIEF Task 0).
        fasta_written = write_fasta_file(
            (row.get("_fasta_full", "") for _, row in ok_world2.iterrows()),
            fasta_path,
        )

    # Terminal summary
    print(f"  ✓ Saved successfully!\n")
    print(f"  Output sheets:")
    if not world1_df.empty:
        print(f"    📋 All Results       — sequencing-run accessions, full details")
    if not world2_df.empty:
        print(f"    🧬 Sequence Records  — GenBank/RefSeq/RefSeq protein/Assembly/UniProt accessions")
    print(f"    📊 Summary           — counts by database, type & species match")
    if not ok_df.empty:
        print(f"    🚀 For Galaxy        — clean run accessions ready for Galaxy")
    print(f"    🔬 Species Breakdown — all unique species found in your dataset")
    if has_species and not mismatch.empty:
        print(f"    ⚠️  Species Mismatch  — {mismatch['sample_accession'].nunique()} "
              f"samples didn't match expected species")
    if not all_notfound.empty:
        print(f"    ❌ Not Found         — "
              f"{all_notfound['sample_accession'].nunique()} accessions not found")
    if fasta_path:
        print(f"  ✓ FASTA sequences saved to: {Path(fasta_path).name}")
        print(f"    ({fasta_written} sequences written)")




# ─────────────────────────────────────────────────────────────────────────────
# OPTIONAL — Galaxy Submission (uses galaxy_connector.py)
# ─────────────────────────────────────────────────────────────────────────────

def submit_to_galaxy(output_path: str, df, workflow_name: str = ""):
    """
    Stages 5 → 6 → 7 → 8:
      Stage 5: Detect workflow type from library_strategy
      Stage 6: Auto-fetch reference genome + GTF from Ensembl / NCBI RefSeq
      Stage 7: Generate SampleTable.tabular for Galaxy
      Stage 8: Connect to Galaxy, create history, submit data, invoke workflow
    """
    try:
        from galaxy_bridge import run_galaxy_bridge
    except ImportError:
        print("\n  ✗ ERROR: 'galaxy_bridge.py' not found.")
        print("    Make sure galaxy_bridge.py is in the same folder as this script.")
        return

    run_galaxy_bridge(output_path, df, workflow_name)


# ─────────────────────────────────────────────────────────────────────────────
# SINGLE-FILE PROCESSING — the complete pipeline for ONE input file
# ─────────────────────────────────────────────────────────────────────────────
# This is the exact same logic that used to live directly in main().
# It is now a standalone function so the multi-file runner below can launch
# several of these at once — one per dataset — without them interfering
# with each other in any way (each gets its own log prefix, its own output
# file, and its own checkpoint file).

def process_one_file(input_path: str, output_path: str = None,
                      resume: bool = False, galaxy: bool = False,
                      workflow: str = "", log_prefix: str = "") -> dict:
    """
    Runs the full pipeline — read, fetch, save, optional Galaxy submit —
    for a single input file. Returns a small summary dict so a multi-file
    runner can report on every dataset once all of them finish.

    log_prefix is prepended to every printed line so that when several of
    these run at the same time, you can still tell their output apart in
    a single terminal (e.g. "[sample_set_5.xlsx] " before every message).
    """
    def p(msg=""):
        print(f"{log_prefix}{msg}")

    if output_path is None:
        stem = Path(input_path).stem
        output_path = f"{stem}_output.xlsx"

    if not Path(input_path).exists():
        p(f"  ✗ File not found: '{input_path}'")
        return {"input": input_path, "status": "FILE_NOT_FOUND"}

    p(f"\n[1/3] Reading accession numbers from: {input_path}")
    try:
        accessions, expected_species = read_input_file(input_path)
    except SystemExit:
        # read_input_file calls sys.exit() on unrecoverable read errors —
        # in single-file mode that's fine, but inside a parallel batch one
        # bad file must not kill every other file's processing.
        p(f"  ✗ Could not read '{input_path}' — skipping this file")
        return {"input": input_path, "status": "READ_ERROR"}

    has_species = bool(expected_species)

    if not accessions:
        p("  ✗ No accession numbers found in the file.")
        return {"input": input_path, "status": "NO_ACCESSIONS"}

    results_df = fetch_all(accessions, expected_species, resume,
                            log_prefix=log_prefix, input_file=input_path)

    save_results(results_df, output_path, has_species)

    galaxy_status = None
    if galaxy:
        if has_species:
            ok_runs = results_df[
                (results_df["status"] == "OK") &
                (results_df["species_match"].str.startswith("✓", na=False))
            ]["run_accession"].tolist()
        else:
            ok_runs = results_df[results_df["status"] == "OK"]["run_accession"].tolist()

        if ok_runs:
            submit_to_galaxy(output_path, results_df, workflow)
            galaxy_status = "submitted"
        else:
            p("  No valid run accessions to submit to Galaxy.")
            galaxy_status = "no_runs_to_submit"

    found = len(results_df[results_df["status"] == "OK"])
    total = results_df["sample_accession"].nunique()

    p(f"\n  ✓ [{input_path}] DONE — {found} runs found across {total} samples")
    p(f"    Output: {output_path}")

    return {
        "input":  input_path,
        "output": output_path,
        "status": "DONE",
        "samples_total": total,
        "records_found": found,
        "galaxy": galaxy_status,
    }


# ─────────────────────────────────────────────────────────────────────────────
# MULTI-FILE RUNNER — up to 10 datasets processed concurrently
# ─────────────────────────────────────────────────────────────────────────────
# Each file gets its own OS process (not a thread) via ProcessPoolExecutor.
# This matters: every file's fetch_all() already opens its own 15 internal
# threads for ENA/NCBI/DDBJ calls. Running 10 files as threads-of-threads
# would mean up to 150 threads fighting over Python's single GIL and over
# each other's network connection pools. Separate processes give each
# dataset its own Python interpreter, its own GIL, and its own connection
# pool — so 10 files genuinely run at once rather than taking turns.

MAX_PARALLEL_FILES = 10

def _run_one_file_worker(job: dict) -> dict:
    """
    Thin wrapper so ProcessPoolExecutor has a plain top-level function to
    call (required on macOS/Windows — process pools can't pickle closures
    or methods, only module-level functions like this one).
    """
    return process_one_file(
        input_path=job["input"],
        output_path=job["output"],
        resume=job["resume"],
        galaxy=job["galaxy"],
        workflow=job["workflow"],
        log_prefix=job["log_prefix"],
    )


def run_many_files(input_paths: list, resume: bool = False,
                    galaxy: bool = False, workflow: str = "") -> list:
    """
    Processes up to MAX_PARALLEL_FILES datasets at the same time.
    Each file is completely independent: its own World 1/2/3 detection,
    its own output Excel, its own optional Galaxy submission. One file
    failing or being a different "world" never affects any other file.

    Returns a list of summary dicts (see process_one_file's return value),
    in the order the files were given — not the order they finished in.
    """
    if len(input_paths) > MAX_PARALLEL_FILES:
        print(f"\n  ⚠ {len(input_paths)} files given, but the limit is "
              f"{MAX_PARALLEL_FILES} at once.")
        print(f"    Processing the first {MAX_PARALLEL_FILES} now; "
              f"run the rest separately afterward.\n")
        input_paths = input_paths[:MAX_PARALLEL_FILES]

    jobs = []
    for path in input_paths:
        stem = Path(path).stem
        jobs.append({
            "input":      path,
            "output":     f"{stem}_output.xlsx",
            "resume":     resume,
            "galaxy":     galaxy,
            "workflow":   workflow,
            "log_prefix": f"[{Path(path).name}] ",
        })

    print("\n" + "═" * 62)
    print(f"  Running {len(jobs)} dataset(s) in parallel")
    for j in jobs:
        print(f"    • {j['input']}  →  {j['output']}")
    print("═" * 62)

    results = [None] * len(jobs)
    with ProcessPoolExecutor(max_workers=MAX_PARALLEL_FILES) as executor:
        future_to_index = {
            executor.submit(_run_one_file_worker, job): i
            for i, job in enumerate(jobs)
        }
        for future in as_completed(future_to_index):
            i = future_to_index[future]
            try:
                results[i] = future.result()
            except Exception as e:
                results[i] = {"input": jobs[i]["input"], "status": "ERROR",
                               "error": str(e)}

    # Final combined summary across every dataset
    print("\n" + "═" * 62)
    print("  ALL DATASETS COMPLETE — Summary")
    print("═" * 62)
    for r in results:
        if r["status"] == "DONE":
            print(f"  ✓ {r['input']:<30} → {r['records_found']} runs "
                  f"from {r['samples_total']} samples → {r['output']}")
        else:
            print(f"  ✗ {r['input']:<30} → {r['status']}")
    print("═" * 62 + "\n")

    return results


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

def parse_args():
    p = argparse.ArgumentParser(
        description="INSDC Accession → Run Accession Pipeline "
                    "(ENA + NCBI SRA + DDBJ | Excel / Word / PDF / TXT)"
    )
    p.add_argument("--input",  "-i", required=True, nargs="+",
                   help="One or more input files (up to 10), e.g. "
                        "--input file1.xlsx file2.docx file3.pdf")
    p.add_argument("--output", "-o", default=None,
                   help="Output Excel file. Only used with a SINGLE --input file; "
                        "ignored for multi-file runs (each gets its own "
                        "<filename>_output.xlsx automatically).")
    p.add_argument("--resume", "-r", action="store_true",
                   help="Resume from checkpoint if the script was interrupted")
    p.add_argument("--galaxy", "-g", action="store_true",
                   help="Submit matched run accessions to Galaxy after fetching "
                        "(applies to every file given)")
    p.add_argument("--workflow", "-w", default="",
                   help="Name of a saved Galaxy workflow to auto-invoke (requires --galaxy)")
    return p.parse_args()


def main():
    print("\n" + "═" * 62)
    print("  INSDC Accession → Run Accession Pipeline")
    print("  Databases : ENA (Europe) + NCBI SRA (USA) + DDBJ (Japan)")
    print("  Accepts   : Excel | Word | PDF | Text")
    print("  Run date  : " + datetime.now().strftime("%Y-%m-%d %H:%M"))
    print("═" * 62)

    args = parse_args()

    if len(args.input) == 1:
        # Single-file mode — identical behaviour to before this change
        output_path = args.output or "run_accessions_output.xlsx"
        result = process_one_file(
            input_path=args.input[0],
            output_path=output_path,
            resume=args.resume,
            galaxy=args.galaxy,
            workflow=args.workflow,
        )
        if result["status"] != "DONE":
            sys.exit(1)

        print("\n" + "═" * 62)
        print("  PIPELINE COMPLETE")
        print(f"  Output : {output_path}")
        print(f"  Open the 'For Galaxy' sheet for your run accessions.")
        print("═" * 62 + "\n")
    else:
        # Multi-file mode — up to MAX_PARALLEL_FILES datasets at once
        run_many_files(
            input_paths=args.input,
            resume=args.resume,
            galaxy=args.galaxy,
            workflow=args.workflow,
        )


if __name__ == "__main__":
    main()
