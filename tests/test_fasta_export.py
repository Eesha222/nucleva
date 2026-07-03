"""
Tests for the shared FASTA export (PHASE0_BRIEF Task 0).

The confirmed defect: the old writer did ``fh.write(seq + "\\n\\n")``, leaving
exactly one blank line between every record. These tests lock in the fix:
records written back-to-back, no blank lines, one trailing newline, consistent
70-column wrapping.
"""

import sys
from pathlib import Path

import pytest

# Import from the repo root regardless of where pytest is invoked from.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ena_pipeline import (  # noqa: E402
    FASTA_WRAP_WIDTH,
    format_fasta_record,
    write_fasta_file,
)

FIXTURE = Path(__file__).parent / "fixtures" / "pigs_trimmed_buggy.fasta"


def _split_buggy_fixture_into_records(text: str):
    """
    The fixture is a *buggy* output file (blank line after every record).
    Reconstruct the individual raw records — the input the writer receives —
    by splitting on blank lines.
    """
    records = []
    current = []
    for line in text.splitlines():
        if line.strip() == "":
            if current:
                records.append("\n".join(current))
                current = []
        else:
            current.append(line)
    if current:
        records.append("\n".join(current))
    return records


# ── format_fasta_record ─────────────────────────────────────────────────────

def test_format_single_record_wraps_at_width():
    seq = "A" * 155
    raw = f">acc1 test\n{seq}"
    out = format_fasta_record(raw, width=FASTA_WRAP_WIDTH)
    lines = out.split("\n")
    assert lines[0] == ">acc1 test"
    seq_lines = lines[1:]
    # 155 chars at width 70 -> 70, 70, 15
    assert [len(x) for x in seq_lines] == [70, 70, 15]
    # No blank lines, no trailing newline
    assert "" not in seq_lines
    assert not out.endswith("\n")


def test_format_rewraps_source_at_different_width():
    # UniProt-style 60-col input should be normalized to 70.
    seq = "M" * 130
    raw = ">sp|P12345|X test\n" + "\n".join(
        seq[i:i + 60] for i in range(0, len(seq), 60)
    )
    out = format_fasta_record(raw)
    seq_lines = out.split("\n")[1:]
    assert [len(x) for x in seq_lines] == [70, 60]
    assert "".join(seq_lines) == seq


def test_format_empty_and_na_return_blank():
    assert format_fasta_record("") == ""
    assert format_fasta_record("N/A") == ""
    assert format_fasta_record(None) == ""


def test_format_strips_blank_lines_inside_record():
    raw = ">acc\nAAAA\n\nCCCC\n"
    out = format_fasta_record(raw)
    assert out == ">acc\nAAAACCCC"


# ── write_fasta_file ─────────────────────────────────────────────────────────

def test_write_no_blank_lines_between_records(tmp_path):
    records = [f">acc{i}\n{'ACGT' * 30}" for i in range(3)]
    out = tmp_path / "out.fasta"
    n = write_fasta_file(records, out)
    assert n == 3
    text = out.read_text()

    # Acceptance: zero blank lines anywhere in the file.
    assert "\n\n" not in text
    lines = text.split("\n")
    assert "" not in lines[:-1]  # only the final trailing "" from split


def test_write_every_header_preceded_by_sequence(tmp_path):
    records = [f">acc{i}\n{'ACGT' * 30}" for i in range(4)]
    out = tmp_path / "out.fasta"
    write_fasta_file(records, out)
    lines = out.read_text().rstrip("\n").split("\n")

    # Acceptance: every ">" header (except the first) is immediately preceded
    # by a sequence line, never a blank line.
    for idx, line in enumerate(lines):
        if idx == 0:
            assert line.startswith(">")
            continue
        if line.startswith(">"):
            prev = lines[idx - 1]
            assert prev != ""
            assert not prev.startswith(">")


def test_write_exactly_one_trailing_newline(tmp_path):
    records = [">a\nACGTACGT", ">b\nTTTTGGGG"]
    out = tmp_path / "out.fasta"
    write_fasta_file(records, out)
    text = out.read_text()
    assert text.endswith("\n")
    assert not text.endswith("\n\n")


def test_write_skips_empty_and_na(tmp_path):
    records = [">a\nACGT", "", "N/A", ">b\nTTTT"]
    out = tmp_path / "out.fasta"
    n = write_fasta_file(records, out)
    assert n == 2
    assert out.read_text().count(">") == 2


def test_write_empty_input_produces_empty_file(tmp_path):
    out = tmp_path / "out.fasta"
    n = write_fasta_file([], out)
    assert n == 0
    assert out.read_text() == ""


# ── regression against the real bug file ─────────────────────────────────────

def test_fixture_documents_the_original_bug():
    """The trimmed fixture must still exhibit the 1-blank-line-per-record bug."""
    text = FIXTURE.read_text()
    header_count = sum(1 for ln in text.splitlines() if ln.startswith(">"))
    blank_count = sum(1 for ln in text.splitlines() if ln.strip() == "")
    assert header_count == 4
    assert blank_count == 4  # perfect 1-to-1, exactly as reported


def test_regression_fixed_output_has_zero_blank_lines(tmp_path):
    """
    Re-run the exact records that surfaced the bug through the fixed writer and
    confirm the output has 0 blank lines where the original had one per record.
    """
    records = _split_buggy_fixture_into_records(FIXTURE.read_text())
    assert len(records) == 4

    out = tmp_path / "fixed.fasta"
    n = write_fasta_file(records, out)
    assert n == 4

    text = out.read_text()
    blank_count = sum(1 for ln in text.splitlines() if ln.strip() == "")
    header_count = sum(1 for ln in text.splitlines() if ln.startswith(">"))
    assert blank_count == 0
    assert header_count == 4
    assert "\n\n" not in text


def test_regression_wrapping_consistent_across_records(tmp_path):
    """Spot-check: every non-final sequence line is exactly 70 chars across
    all records; only the last line of each record may be shorter."""
    records = _split_buggy_fixture_into_records(FIXTURE.read_text())
    out = tmp_path / "fixed.fasta"
    write_fasta_file(records, out)
    lines = out.read_text().rstrip("\n").split("\n")

    # Group into records and check each record's wrapping.
    record_seq_lines = []
    current = []
    for line in lines:
        if line.startswith(">"):
            if current:
                record_seq_lines.append(current)
            current = []
        else:
            current.append(line)
    if current:
        record_seq_lines.append(current)

    assert len(record_seq_lines) == 4
    for seq_lines in record_seq_lines:
        for body_line in seq_lines[:-1]:
            assert len(body_line) == FASTA_WRAP_WIDTH
        assert 0 < len(seq_lines[-1]) <= FASTA_WRAP_WIDTH


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
