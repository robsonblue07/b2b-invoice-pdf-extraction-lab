"""Batch orchestration: scan, extract, deduplicate, quarantine, and export."""

from __future__ import annotations

import logging
from pathlib import Path

from invoice_lab.exporter import export_batch
from invoice_lab.extractor import extract_invoice
from invoice_lab.schemas import BatchSummary, InvoiceRecord, QuarantinedDocument

logger = logging.getLogger(__name__)


def list_pdf_files(input_dir: Path) -> list[Path]:
    """Return PDF files in deterministic alphabetical filename order."""
    files = [
        path
        for path in input_dir.iterdir()
        if path.is_file() and path.suffix.lower() == ".pdf"
    ]
    return sorted(files, key=lambda path: path.name)


def process_batch(input_dir: Path, output_dir: Path) -> BatchSummary:
    """Process every PDF in the input directory and write deterministic artifacts."""
    pdf_files = list_pdf_files(input_dir)
    validated: list[InvoiceRecord] = []
    quarantined: list[QuarantinedDocument] = []
    duplicate_files: list[str] = []
    seen_hashes: set[str] = set()
    seen_business_keys: set[tuple[str, str]] = set()

    for path in pdf_files:
        logger.info("Processing %s", path.name)
        result = extract_invoice(path)
        if isinstance(result, QuarantinedDocument):
            quarantined.append(result)
            continue

        business_key = (result.vendor_name, result.invoice_number)
        if result.content_sha256 in seen_hashes or business_key in seen_business_keys:
            duplicate_files.append(path.name)
            logger.info("Skipping duplicate invoice file %s", path.name)
            continue

        seen_hashes.add(result.content_sha256)
        seen_business_keys.add(business_key)
        validated.append(result)

    duplicate_files_sorted = sorted(duplicate_files)
    summary = BatchSummary(
        total_files_scanned=len(pdf_files),
        validated_count=len(validated),
        duplicates_skipped=len(duplicate_files_sorted),
        quarantined_count=len(quarantined),
        duplicate_files=duplicate_files_sorted,
    )
    export_batch(
        output_dir,
        validated=validated,
        quarantined=quarantined,
        summary=summary,
    )
    return summary
