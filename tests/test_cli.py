"""CLI exit-code and artifact tests executed through subprocess."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

OUTPUT_FILES = (
    "validated_invoices.json",
    "validated_invoices.csv",
    "validated_line_items.csv",
    "quarantine_report.json",
    "batch_summary.json",
)


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "invoice_lab.cli", *args],
        check=False,
        capture_output=True,
        text=True,
    )


def test_cli_exit_codes_and_outputs(synthetic_invoice_dir: Path, tmp_path: Path) -> None:
    default_output = tmp_path / "cli_default"
    default_result = _run_cli(
        "--input",
        str(synthetic_invoice_dir),
        "--output",
        str(default_output),
    )
    assert default_result.returncode == 0
    for name in OUTPUT_FILES:
        assert (default_output / name).is_file()
    assert "Scanned" in default_result.stdout
    assert "Validated" in default_result.stdout
    assert "Quarantined" in default_result.stdout

    strict_output = tmp_path / "cli_strict"
    strict_result = _run_cli(
        "--input",
        str(synthetic_invoice_dir),
        "--output",
        str(strict_output),
        "--strict-exit",
    )
    assert strict_result.returncode == 2
    for name in OUTPUT_FILES:
        assert (strict_output / name).is_file()

    missing_result = _run_cli(
        "--input",
        str(tmp_path / "does_not_exist"),
        "--output",
        str(tmp_path / "cli_missing"),
    )
    assert missing_result.returncode != 0
