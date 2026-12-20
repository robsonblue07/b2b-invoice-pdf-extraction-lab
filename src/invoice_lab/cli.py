"""Command-line interface for the 34 Core Schubert invoice extraction lab."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from invoice_lab.pipeline import process_batch
from invoice_lab.schemas import BatchSummary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="invoice-lab",
        description="Extract, validate, and export B2B invoice PDFs using fail-closed rules.",
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Directory containing invoice PDF files.",
    )
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Directory where deterministic JSON and CSV artifacts will be written.",
    )
    parser.add_argument(
        "--strict-exit",
        action="store_true",
        help="Return exit code 2 when one or more documents are quarantined.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable informational logging on stderr.",
    )
    return parser


def render_summary_table(summary: BatchSummary, output_dir: Path) -> str:
    """Return a concise execution summary table for stdout."""
    rows = [
        ("Scanned", str(summary.total_files_scanned)),
        ("Validated", str(summary.validated_count)),
        ("Duplicates skipped", str(summary.duplicates_skipped)),
        ("Quarantined", str(summary.quarantined_count)),
        ("Output directory", str(output_dir)),
    ]
    label_width = max(len(label) for label, _ in rows)
    lines = [
        "34 Core Schubert B2B Invoice PDF Extraction Lab",
        "-" * 52,
    ]
    for label, value in rows:
        lines.append(f"{label:<{label_width}}  {value}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.ERROR,
        format="%(levelname)s %(name)s: %(message)s",
    )

    input_dir: Path = args.input
    output_dir: Path = args.output

    if not input_dir.exists() or not input_dir.is_dir():
        print(f"Input directory does not exist: {input_dir}", file=sys.stderr)
        return 1

    try:
        summary = process_batch(input_dir, output_dir)
    except OSError as exc:
        print(f"Batch processing failed: {exc}", file=sys.stderr)
        return 1

    print(render_summary_table(summary, output_dir))

    if args.strict_exit and summary.quarantined_count > 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
