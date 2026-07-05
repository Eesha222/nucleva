"""
Regression test for the full accession-type reference table (Phase 1
Task 2 coverage-test finding, see docs/KNOWN_ISSUES.md / CHANGELOG.md).

The reference table originally used to build classify_accession() was pasted
into a chat during early development and was never saved verbatim anywhere in
this repo (see PROJECT_HISTORY.md:526). This file reconstructs the complete
set of categories classify_accession()'s own regex branches claim to support,
plus every real-world gap found during Phase 1 Task 2 coverage testing:

  Fix 1 (pattern gaps — a case invisible before classify_accession() ever
  runs, not just misclassified): SRP/ERP/DRP SRA Study accessions, and the
  AC_ RefSeq alternate-assembly prefix.

  Fix 2 (routing bugs — correctly recognized, but sent to the wrong fetch
  path/database): NP_/XP_/YP_/WP_/AP_ RefSeq PROTEIN accessions were lumped
  into plain 'refseq' (World 2, db=nuccore) instead of their own
  'refseq_protein' type (World 4, db=protein) -- confirmed live that all 5
  resolve correctly in db=protein and NOT in db=nuccore. (Assembly's
  GCA_/GCF_ routing bug was a fetch-function issue, not a classification
  one -- 'assembly' already classified correctly; see fetch_one_assembly()
  and CHANGELOG.md for that fix.)

Every case here must both (a) match ACCESSION_PATTERN (the file-scanning
regex — a case invisible here is silently dropped before classification ever
runs) and (b) classify_accession() to the expected type. Locks in both fixes
so none of these gaps can silently reappear.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ena_pipeline import ACCESSION_PATTERN, classify_accession  # noqa: E402

REFERENCE_TABLE = [
    # --- World 1: BioSample ---
    ("SAMN00001633",     "sra_sample"),
    ("SAMD00000001",     "sra_sample"),
    ("SAME00001172",     "sra_sample"),
    # --- World 1: SRA Sample ---
    ("SRS012942",        "sra_sample"),
    ("ERS000123",        "sra_sample"),
    ("DRS000001",        "sra_sample"),
    # --- World 1: SRA Experiment ---
    ("SRX017289",        "sra_experiment"),
    ("ERX000123",        "sra_experiment"),
    ("DRX000001",        "sra_experiment"),
    # --- World 1: SRA Run ---
    ("SRR390728",        "sra_run"),
    ("ERR000123",        "sra_run"),
    ("DRR000001",        "sra_run"),
    # --- World 1: BioProject ---
    ("PRJNA31257",       "bioproject"),
    ("PRJEB4595",        "bioproject"),
    ("PRJDB00001",       "bioproject"),
    # --- World 1: SRA Study (found missing in Phase 1 Task 2 coverage test) ---
    ("SRP000032",        "sra_study"),
    ("ERP000001",        "sra_study"),
    ("DRP000001",        "sra_study"),
    # --- World 2: Assembly ---
    ("GCA_000001405.29", "assembly"),
    ("GCF_000001405.40", "assembly"),
    # --- World 2: RefSeq (every prefix classify_accession() claims to support) ---
    ("NC_045512.2",      "refseq"),
    ("NG_017013.2",      "refseq"),
    ("NM_000546.6",      "refseq"),
    ("NR_003287.4",      "refseq"),
    ("NT_187580.1",      "refseq"),
    ("NW_026543210.1",   "refseq"),
    ("NZ_CP009273.1",    "refseq"),
    ("XM_017001.4",      "refseq"),
    ("XR_001737835.2",   "refseq"),
    # --- World 2: RefSeq prefix found missing in Phase 1 Task 2 coverage test ---
    ("AC_000001",        "refseq"),
    # --- World 2: GenBank nucleotide ---
    ("MN908947.3",       "genbank_nucleotide"),
    ("PP763918.1",       "genbank_nucleotide"),
    # --- World 2: WGS ---
    ("JAAAAA010000001",  "wgs"),
    # --- World 4: RefSeq PROTEIN (found misrouted to World 2/db=nuccore in
    # Phase 1 Task 2 coverage test -- these live in db=protein, not nuccore) ---
    ("NP_000537.3",      "refseq_protein"),
    ("XP_017172889.1",   "refseq_protein"),
    ("YP_009724390.1",   "refseq_protein"),
    ("WP_000000001.1",   "refseq_protein"),
    ("AP_000073.1",      "refseq_protein"),
    # --- World 3: UniProt ---
    ("P68871",           "uniprot_protein"),
    ("Q9Y261",           "uniprot_protein"),
    ("O14920",           "uniprot_protein"),
    ("A0A024R161",       "uniprot_protein"),
]


@pytest.mark.parametrize("accession,expected_type", REFERENCE_TABLE)
def test_accession_pattern_recognizes_every_category(accession, expected_type):
    assert ACCESSION_PATTERN.match(accession), (
        f"{accession!r} ({expected_type}) is not matched by ACCESSION_PATTERN — "
        "it would be silently dropped during file reading before "
        "classify_accession() ever sees it."
    )


@pytest.mark.parametrize("accession,expected_type", REFERENCE_TABLE)
def test_classify_accession_matches_reference_table(accession, expected_type):
    assert classify_accession(accession) == expected_type


def test_reference_table_covers_42_categories():
    # Guards against silently trimming the table itself over time.
    assert len(REFERENCE_TABLE) == 42
