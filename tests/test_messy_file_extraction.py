"""
Regression tests for Task 2 stress-testing — real messy supplementary-style
files that broke the Excel accession extractor (see TASK2_STRESS_TEST_REPORT.md).

Root cause under test: ena_pipeline.py::read_excel() extracted accessions with
    accessions = [a for a in all_vals if ACCESSION_PATTERN.match(a)]
which is anchored at the START of each cell and keeps the WHOLE cell string —
it never splits multi-accession cells and never finds accessions embedded in
prose. Two silent failures resulted:

  * messy1: cells holding several accessions (comma / semicolon / slash / space
    delimited) were each kept as ONE string, so every accession after the first
    was silently dropped (21 real accessions -> 10 mangled strings).
  * messy3: accessions embedded in prose ("Raw reads deposited as SRR...") do
    not start with an accession, so the whole row was dropped (8 real
    accessions across 4 worlds -> 1 mangled string, job silently `failed`).

These tests assert the CORRECT post-fix extraction. Two of them
(messy1, messy3) are EXPECTED TO FAIL against today's code — that is the point:
they pin the silent-failure behavior before the read_excel() findall() fix, so
it cannot silently reappear. The other two (messy2, messy4) already pass today
and are regression guards: the fix must not break clean/multi-column files or
non-English-header files.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ena_pipeline import read_input_file  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"

# ─────────────────────────────────────────────────────────────────────────────
# Ground truth — established by reading each file's cells directly (openpyxl),
# recorded in TASK2_STRESS_TEST_REPORT.md.
# ─────────────────────────────────────────────────────────────────────────────

# messy1: 10 rows, 2–3 accessions per cell, 5 delimiter styles -> 21 total.
MESSY1 = FIXTURES / "messy1_common_names_multi_accession.xlsx"
MESSY1_ACCESSIONS = {
    "ERR018599", "ERR032964",                 # Bonobo   (comma)
    "SRR490082", "SRR490117",                 # Chimp    (comma)
    "SRR445602", "SRR445694",                 # Crab Macaque (semicolon)
    "ERR225700", "ERR223709",                 # Gorilla  (slash)
    "SRR032888", "ERR247212",                 # Orangutan (comma, mixed ENA/SRA)
    "ERR247210", "SRR392234",                 # Rhesus Macaque (space, no delim)
    "SRR360815", "SRR360820",                 # Aardvark (comma)
    "SRR494766", "SRR494775", "SRR309130",    # Armadillo (three in one cell)
    "SRR585693", "SRR593622",                 # Colugo   (comma)
    "ERR315616", "SRR361433",                 # Cow      (mixed ENA/SRA)
}
# Each row's common species name must attach to EVERY accession in that row.
MESSY1_SPECIES = {
    "ERR018599": "Bonobo", "ERR032964": "Bonobo",
    "SRR490082": "Chimp", "SRR490117": "Chimp",
    "SRR445602": "Crab Macaque", "SRR445694": "Crab Macaque",
    "ERR225700": "Gorilla", "ERR223709": "Gorilla",
    "SRR032888": "Orangutan", "ERR247212": "Orangutan",
    "ERR247210": "Rhesus Macaque", "SRR392234": "Rhesus Macaque",
    "SRR360815": "Aardvark", "SRR360820": "Aardvark",
    "SRR494766": "Armadillo", "SRR494775": "Armadillo", "SRR309130": "Armadillo",
    "SRR585693": "Colugo", "SRR593622": "Colugo",
    "ERR315616": "Cow", "SRR361433": "Cow",
}

# messy2: col F is the accession column amid 4 numeric/noise columns + bad-date
# strings; 6 real accessions, 2 rows blank (correctly nothing to fetch).
MESSY2 = FIXTURES / "messy2_blank_accessions_bad_dates.xlsx"
MESSY2_ACCESSIONS = {
    "SRR1502236", "SRR1502237", "SRR1502239",
    "SRR1502241", "SRR1502242", "SRR1502243",
}

# messy3: 8 accessions across 4 worlds, embedded in prose; 1 row has none.
MESSY3 = FIXTURES / "messy3_mixed_worlds_prose_embedded.xlsx"
MESSY3_ACCESSIONS = {
    "SRR12496221", "NC_045512.2",     # S1
    "PRJNA730495", "P68871",          # S2
    "GCF_000001405.40", "NM_000546.6",  # S3
    "Q9Y261", "SRX017289",            # S4
}
MESSY3_SPECIES = {
    "SRR12496221": "Severe acute respiratory syndrome coronavirus 2",
    "NC_045512.2": "Severe acute respiratory syndrome coronavirus 2",
    "PRJNA730495": "Homo sapiens",
    "P68871": "Homo sapiens",
    "GCF_000001405.40": "Homo sapiens",
    "NM_000546.6": "Homo sapiens",
    "Q9Y261": "Homo sapiens",
    "SRX017289": "Homo sapiens",
}

# messy4: Spanish headers, common names, 5 clean accessions across 3 worlds.
MESSY4 = FIXTURES / "messy4_spanish_headers_common_names.xlsx"
MESSY4_ACCESSIONS = {
    "SRR445602", "ERR018599", "NC_045512.2", "P68871", "SRR360815",
}


# ─────────────────────────────────────────────────────────────────────────────
# EXPECTED TO FAIL against today's code — the two silent failures.
# ─────────────────────────────────────────────────────────────────────────────

def test_messy1_extracts_all_21_multi_accession_cells():
    """Every accession in a multi-accession cell must be extracted, regardless
    of delimiter (comma / semicolon / slash / space / mixed). FAILS today: the
    extractor keeps each cell whole, yielding 10 mangled strings."""
    accessions, _ = read_input_file(str(MESSY1))
    assert set(accessions) == MESSY1_ACCESSIONS
    assert len(accessions) == 21


def test_messy1_species_attaches_to_each_accession_in_row():
    """A row's species must map to every accession extracted from that row.
    FAILS today: expected_species is keyed by the whole-cell string."""
    _, expected_species = read_input_file(str(MESSY1))
    assert expected_species == MESSY1_SPECIES


def test_messy3_extracts_all_8_prose_embedded_accessions():
    """Accessions embedded in prose, across 4 worlds, must all be extracted.
    FAILS today: only S3's cell starts with an accession, so 7 of 8 are
    silently dropped and the survivor is a mangled string."""
    accessions, _ = read_input_file(str(MESSY3))
    assert set(accessions) == MESSY3_ACCESSIONS
    assert len(accessions) == 8


def test_messy3_species_attaches_to_each_prose_accession():
    """Each prose-extracted accession must inherit its row's Organism value.
    FAILS today: prose cells never match, so only the mangled S3 string maps."""
    _, expected_species = read_input_file(str(MESSY3))
    assert expected_species == MESSY3_SPECIES


# ─────────────────────────────────────────────────────────────────────────────
# Regression guards — already pass today; the fix must keep them passing.
# ─────────────────────────────────────────────────────────────────────────────

def test_messy2_extracts_six_and_skips_blank_rows():
    """Correct accession column chosen among numeric/noise columns; the 6 real
    accessions extracted and the 2 blank rows harmlessly skipped."""
    accessions, _ = read_input_file(str(MESSY2))
    assert set(accessions) == MESSY2_ACCESSIONS
    assert len(accessions) == 6


def test_messy4_spanish_headers_do_not_block_extraction():
    """Non-English headers must not break content-based accession detection;
    all 5 accessions across 3 worlds extracted."""
    accessions, _ = read_input_file(str(MESSY4))
    assert set(accessions) == MESSY4_ACCESSIONS
    assert len(accessions) == 5
