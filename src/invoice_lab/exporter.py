"""Deterministic JSON and CSV exporters for validated invoices and quarantine reports."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from invoice_lab.schemas import (
    BatchSummary,
    InvoiceRecord,
    QuarantinedDocument,
    format_money,
    format_quantity,
)

VALIDATED_INVOICE_CSV_FIELDS = [
    "invoice_number",
    "vendor_name",
    "issue_date",
    "due_date",
    "currency",
    "subtotal",
    "tax_amount",
    "discount_amount",
    "total_amount",
    "line_item_count",
    "source_file",
    "content_sha256",
]

VALIDATED_LINE_ITEM_CSV_FIELDS = [
    "invoice_number",
    "line_number",
    "description",
    "quantity",
    "unit_price",
    "line_total",
    "currency",
    "source_file",
]


def _write_json(path: Path, payload: object) -> None:
    serialized = json.dumps(payload, indent=2, ensure_ascii=True, sort_keys=True)
    path.write_text(serialized + "\n", encoding="utf-8")


def _invoice_payload(record: InvoiceRecord) -> dict[str, object]:
    return record.model_dump(mode="json")


def export_batch(
    output_dir: Path,
    *,
    validated: list[InvoiceRecord],
    quarantined: list[QuarantinedDocument],
    summary: BatchSummary,
) -> dict[str, Path]:
    """Write the five deterministic batch artifacts into the output directory."""
    output_dir.mkdir(parents=True, exist_ok=True)

    validated_sorted = sorted(validated, key=lambda item: (item.source_file, item.invoice_number))
    quarantined_sorted = sorted(quarantined, key=lambda item: item.source_file)

    invoices_json_path = output_dir / "validated_invoices.json"
    invoices_csv_path = output_dir / "validated_invoices.csv"
    line_items_csv_path = output_dir / "validated_line_items.csv"
    quarantine_json_path = output_dir / "quarantine_report.json"
    summary_json_path = output_dir / "batch_summary.json"

    _write_json(invoices_json_path, [_invoice_payload(record) for record in validated_sorted])
    _write_json(
        quarantine_json_path,
        [document.model_dump(mode="json") for document in quarantined_sorted],
    )
    _write_json(summary_json_path, summary.model_dump(mode="json"))

    with invoices_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=VALIDATED_INVOICE_CSV_FIELDS)
        writer.writeheader()
        for record in validated_sorted:
            writer.writerow(
                {
                    "invoice_number": record.invoice_number,
                    "vendor_name": record.vendor_name,
                    "issue_date": record.issue_date.isoformat(),
                    "due_date": record.due_date.isoformat(),
                    "currency": record.currency,
                    "subtotal": format_money(record.subtotal),
                    "tax_amount": format_money(record.tax_amount),
                    "discount_amount": format_money(record.discount_amount),
                    "total_amount": format_money(record.total_amount),
                    "line_item_count": str(len(record.line_items)),
                    "source_file": record.source_file,
                    "content_sha256": record.content_sha256,
                }
            )

    with line_items_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=VALIDATED_LINE_ITEM_CSV_FIELDS)
        writer.writeheader()
        for record in validated_sorted:
            for index, item in enumerate(record.line_items, start=1):
                writer.writerow(
                    {
                        "invoice_number": record.invoice_number,
                        "line_number": str(index),
                        "description": item.description,
                        "quantity": format_quantity(item.quantity),
                        "unit_price": format_money(item.unit_price),
                        "line_total": format_money(item.line_total),
                        "currency": record.currency,
                        "source_file": record.source_file,
                    }
                )

    return {
        "validated_invoices.json": invoices_json_path,
        "validated_invoices.csv": invoices_csv_path,
        "validated_line_items.csv": line_items_csv_path,
        "quarantine_report.json": quarantine_json_path,
        "batch_summary.json": summary_json_path,
    }
