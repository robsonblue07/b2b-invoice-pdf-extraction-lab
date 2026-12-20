"""End-to-end batch tests for extraction, quarantine, and deterministic export."""

from __future__ import annotations

import json
from pathlib import Path

from invoice_lab.cli import main
from invoice_lab.pipeline import process_batch
from invoice_lab.schemas import QuarantineReason


def test_synthetic_batch_counts_and_quarantine_codes(
    synthetic_invoice_dir: Path, tmp_path: Path
) -> None:
    output_dir = tmp_path / "output"
    summary = process_batch(synthetic_invoice_dir, output_dir)

    assert summary.total_files_scanned == 6
    assert summary.validated_count == 2
    assert summary.duplicates_skipped == 1
    assert summary.quarantined_count == 3
    assert summary.duplicate_files == ["03_duplicate_of_01.pdf"]

    quarantine = json.loads((output_dir / "quarantine_report.json").read_text(encoding="utf-8"))
    codes_by_file = {
        item["source_file"]: {issue["code"] for issue in item["issues"]} for item in quarantine
    }
    assert QuarantineReason.MISSING_REQUIRED_FIELD.value in codes_by_file[
        "04_malformed_missing_fields.pdf"
    ]
    assert QuarantineReason.ARITHMETIC_MISMATCH.value in codes_by_file[
        "05_corrupted_math_mismatch.pdf"
    ]
    assert QuarantineReason.PDF_PARSE_ERROR.value in codes_by_file["06_corrupted_binary_file.pdf"]


def test_repeated_runs_are_byte_identical(synthetic_invoice_dir: Path, tmp_path: Path) -> None:
    first = tmp_path / "run1"
    second = tmp_path / "run2"
    process_batch(synthetic_invoice_dir, first)
    process_batch(synthetic_invoice_dir, second)

    for name in (
        "validated_invoices.json",
        "validated_invoices.csv",
        "validated_line_items.csv",
        "quarantine_report.json",
        "batch_summary.json",
    ):
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_cli_missing_input_directory_returns_nonzero(tmp_path: Path) -> None:
    exit_code = main(["--input", str(tmp_path / "missing"), "--output", str(tmp_path / "out")])
    assert exit_code != 0


def test_cli_strict_exit_returns_two_when_quarantine_present(
    synthetic_invoice_dir: Path, tmp_path: Path
) -> None:
    exit_code = main(
        [
            "--input",
            str(synthetic_invoice_dir),
            "--output",
            str(tmp_path / "out"),
            "--strict-exit",
        ]
    )
    assert exit_code == 2
