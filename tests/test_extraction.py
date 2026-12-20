"""Extraction, quarantine, export, and idempotency tests for the invoice lab."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

from invoice_lab.pipeline import process_batch
from invoice_lab.schemas import QuarantineReason

OUTPUT_FILES = (
    "validated_invoices.json",
    "validated_invoices.csv",
    "validated_line_items.csv",
    "quarantine_report.json",
    "batch_summary.json",
)

LAYOUT_A_LINE_ITEMS = (
    {
        "description": "Industrial Sensor Module",
        "quantity": Decimal("2"),
        "unit_price": Decimal("125.00"),
        "line_total": Decimal("250.00"),
    },
    {
        "description": "Calibration Service",
        "quantity": Decimal("1"),
        "unit_price": Decimal("80.50"),
        "line_total": Decimal("80.50"),
    },
)

LAYOUT_B_LINE_ITEMS = (
    {
        "description": "Precision Gear Set",
        "quantity": Decimal("3"),
        "unit_price": Decimal("42.50"),
        "line_total": Decimal("127.50"),
    },
    {
        "description": "Bearing Housing",
        "quantity": Decimal("2"),
        "unit_price": Decimal("18.00"),
        "line_total": Decimal("36.00"),
    },
    {
        "description": "Lubricant Pack",
        "quantity": Decimal("5"),
        "unit_price": Decimal("6.40"),
        "line_total": Decimal("32.00"),
    },
)


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _as_decimal(value: str) -> Decimal:
    return Decimal(value)


def _assert_money_string(value: str) -> None:
    parsed = Decimal(value)
    assert value == format(parsed.quantize(Decimal("0.01")), "f")
    assert parsed == parsed.quantize(Decimal("0.01"))


def _assert_line_item_math(item: dict[str, object]) -> None:
    quantity = _as_decimal(str(item["quantity"]))
    unit_price = _as_decimal(str(item["unit_price"]))
    line_total = _as_decimal(str(item["line_total"]))
    assert quantity > 0
    assert unit_price >= 0
    assert abs(quantity * unit_price - line_total) <= Decimal("0.01")


def _assert_invoice_math(invoice: dict[str, object]) -> None:
    line_items = invoice["line_items"]
    assert isinstance(line_items, list)
    for item in line_items:
        assert isinstance(item, dict)
        _assert_line_item_math(item)
    subtotal = _as_decimal(str(invoice["subtotal"]))
    discount = _as_decimal(str(invoice["discount_amount"]))
    tax = _as_decimal(str(invoice["tax_amount"]))
    total = _as_decimal(str(invoice["total_amount"]))
    line_sum = sum((_as_decimal(str(item["line_total"])) for item in line_items), Decimal("0"))
    assert abs(line_sum - subtotal) <= Decimal("0.01")
    assert abs((subtotal - discount + tax) - total) <= Decimal("0.01")


def test_valid_invoices_and_line_items_exported_cleanly(
    synthetic_invoice_dir: Path, tmp_path: Path
) -> None:
    output_dir = tmp_path / "output"
    summary = process_batch(synthetic_invoice_dir, output_dir)

    invoices = _load_json(output_dir / "validated_invoices.json")
    invoice_rows = _read_csv(output_dir / "validated_invoices.csv")
    line_item_rows = _read_csv(output_dir / "validated_line_items.csv")

    assert isinstance(invoices, list)
    assert summary.validated_count == 2
    assert len(invoices) == 2
    assert len(invoice_rows) == 2
    assert len(line_item_rows) == 5

    by_number = {invoice["invoice_number"]: invoice for invoice in invoices}
    layout_a = by_number["INV-2026-0001"]
    layout_b = by_number["EU-88421"]

    assert layout_a["vendor_name"] == "Schubert Core Supplies LLC"
    assert layout_a["currency"] == "USD"
    assert layout_a["issue_date"] == "2026-03-15"
    assert layout_a["due_date"] == "2026-04-14"
    assert layout_a["source_file"] == "01_valid_standard_layout_a.pdf"
    assert layout_a["subtotal"] == "330.50"
    assert layout_a["discount_amount"] == "0.00"
    assert layout_a["tax_amount"] == "26.44"
    assert layout_a["total_amount"] == "356.94"
    assert len(layout_a["line_items"]) == 2
    for actual, expected in zip(layout_a["line_items"], LAYOUT_A_LINE_ITEMS, strict=True):
        assert actual["description"] == expected["description"]
        assert _as_decimal(actual["quantity"]) == expected["quantity"]
        assert _as_decimal(actual["unit_price"]) == expected["unit_price"]
        assert _as_decimal(actual["line_total"]) == expected["line_total"]
        _assert_money_string(actual["unit_price"])
        _assert_money_string(actual["line_total"])
    _assert_invoice_math(layout_a)

    assert layout_b["vendor_name"] == "Alpine Precision GmbH"
    assert layout_b["currency"] == "EUR"
    assert layout_b["issue_date"] == "2026-03-15"
    assert layout_b["due_date"] == "2026-04-14"
    assert layout_b["source_file"] == "02_valid_multiline_layout_b.pdf"
    assert layout_b["subtotal"] == "195.50"
    assert layout_b["discount_amount"] == "10.00"
    assert layout_b["tax_amount"] == "35.25"
    assert layout_b["total_amount"] == "220.75"
    assert len(layout_b["line_items"]) == 3
    for actual, expected in zip(layout_b["line_items"], LAYOUT_B_LINE_ITEMS, strict=True):
        assert actual["description"] == expected["description"]
        assert _as_decimal(actual["quantity"]) == expected["quantity"]
        assert _as_decimal(actual["unit_price"]) == expected["unit_price"]
        assert _as_decimal(actual["line_total"]) == expected["line_total"]
        _assert_money_string(actual["unit_price"])
        _assert_money_string(actual["line_total"])
    _assert_invoice_math(layout_b)

    csv_by_number = {row["invoice_number"]: row for row in invoice_rows}
    assert csv_by_number["INV-2026-0001"]["currency"] == "USD"
    assert csv_by_number["INV-2026-0001"]["total_amount"] == "356.94"
    assert csv_by_number["INV-2026-0001"]["line_item_count"] == "2"
    assert csv_by_number["EU-88421"]["currency"] == "EUR"
    assert csv_by_number["EU-88421"]["discount_amount"] == "10.00"
    assert csv_by_number["EU-88421"]["total_amount"] == "220.75"
    assert csv_by_number["EU-88421"]["line_item_count"] == "3"
    for row in invoice_rows:
        for field in ("subtotal", "tax_amount", "discount_amount", "total_amount"):
            _assert_money_string(row[field])

    layout_a_items = [row for row in line_item_rows if row["invoice_number"] == "INV-2026-0001"]
    layout_b_items = [row for row in line_item_rows if row["invoice_number"] == "EU-88421"]
    assert [row["line_number"] for row in layout_a_items] == ["1", "2"]
    assert [row["description"] for row in layout_a_items] == [
        "Industrial Sensor Module",
        "Calibration Service",
    ]
    assert [row["line_total"] for row in layout_a_items] == ["250.00", "80.50"]
    assert [row["line_number"] for row in layout_b_items] == ["1", "2", "3"]
    assert [row["description"] for row in layout_b_items] == [
        "Precision Gear Set",
        "Bearing Housing",
        "Lubricant Pack",
    ]
    assert [row["line_total"] for row in layout_b_items] == ["127.50", "36.00", "32.00"]
    for row in line_item_rows:
        _assert_money_string(row["unit_price"])
        _assert_money_string(row["line_total"])
        _assert_line_item_math(row)


def test_duplicate_invoice_skipped_idempotently(
    synthetic_invoice_dir: Path, tmp_path: Path
) -> None:
    output_dir = tmp_path / "output"
    summary = process_batch(synthetic_invoice_dir, output_dir)
    batch_summary = _load_json(output_dir / "batch_summary.json")
    invoices = _load_json(output_dir / "validated_invoices.json")
    invoice_rows = _read_csv(output_dir / "validated_invoices.csv")
    line_item_rows = _read_csv(output_dir / "validated_line_items.csv")

    assert summary.duplicates_skipped == 1
    assert summary.duplicate_files == ["03_duplicate_of_01.pdf"]
    assert isinstance(batch_summary, dict)
    assert batch_summary["duplicates_skipped"] == 1
    assert batch_summary["duplicate_files"] == ["03_duplicate_of_01.pdf"]

    assert isinstance(invoices, list)
    source_files = [invoice["source_file"] for invoice in invoices]
    invoice_numbers = [invoice["invoice_number"] for invoice in invoices]
    assert "03_duplicate_of_01.pdf" not in source_files
    assert source_files.count("01_valid_standard_layout_a.pdf") == 1
    assert invoice_numbers.count("INV-2026-0001") == 1
    assert [row["source_file"] for row in invoice_rows].count("01_valid_standard_layout_a.pdf") == 1
    assert "03_duplicate_of_01.pdf" not in {row["source_file"] for row in invoice_rows}
    assert "03_duplicate_of_01.pdf" not in {row["source_file"] for row in line_item_rows}
    assert [row["invoice_number"] for row in invoice_rows].count("INV-2026-0001") == 1


def test_missing_fields_fail_closed_quarantine(
    synthetic_invoice_dir: Path, tmp_path: Path
) -> None:
    output_dir = tmp_path / "output"
    process_batch(synthetic_invoice_dir, output_dir)

    invoices = _load_json(output_dir / "validated_invoices.json")
    invoice_rows = _read_csv(output_dir / "validated_invoices.csv")
    line_item_rows = _read_csv(output_dir / "validated_line_items.csv")
    quarantine = _load_json(output_dir / "quarantine_report.json")

    assert isinstance(invoices, list)
    assert isinstance(quarantine, list)
    assert "04_malformed_missing_fields.pdf" not in {
        invoice["source_file"] for invoice in invoices
    }
    assert "04_malformed_missing_fields.pdf" not in {row["source_file"] for row in invoice_rows}
    assert "04_malformed_missing_fields.pdf" not in {row["source_file"] for row in line_item_rows}

    quarantined = next(
        item for item in quarantine if item["source_file"] == "04_malformed_missing_fields.pdf"
    )
    codes = {issue["code"] for issue in quarantined["issues"]}
    fields = {issue["field"] for issue in quarantined["issues"]}
    assert quarantined["status"] == "quarantined"
    assert QuarantineReason.MISSING_REQUIRED_FIELD.value in codes
    assert "invoice_number" in fields
    assert "issue_date" in fields


def test_arithmetic_mismatch_fail_closed_quarantine(
    synthetic_invoice_dir: Path, tmp_path: Path
) -> None:
    output_dir = tmp_path / "output"
    process_batch(synthetic_invoice_dir, output_dir)

    invoices = _load_json(output_dir / "validated_invoices.json")
    invoice_rows = _read_csv(output_dir / "validated_invoices.csv")
    quarantine = _load_json(output_dir / "quarantine_report.json")

    assert isinstance(invoices, list)
    assert isinstance(quarantine, list)
    assert "05_corrupted_math_mismatch.pdf" not in {invoice["source_file"] for invoice in invoices}
    assert "INV-2026-0099" not in {invoice["invoice_number"] for invoice in invoices}
    assert "05_corrupted_math_mismatch.pdf" not in {row["source_file"] for row in invoice_rows}

    quarantined = next(
        item for item in quarantine if item["source_file"] == "05_corrupted_math_mismatch.pdf"
    )
    codes = {issue["code"] for issue in quarantined["issues"]}
    assert quarantined["status"] == "quarantined"
    assert QuarantineReason.ARITHMETIC_MISMATCH.value in codes


def test_corrupted_binary_pdf_does_not_crash_batch(
    synthetic_invoice_dir: Path, tmp_path: Path
) -> None:
    output_dir = tmp_path / "output"
    summary = process_batch(synthetic_invoice_dir, output_dir)

    invoices = _load_json(output_dir / "validated_invoices.json")
    quarantine = _load_json(output_dir / "quarantine_report.json")

    assert summary.validated_count == 2
    assert summary.quarantined_count == 3
    assert isinstance(invoices, list)
    assert isinstance(quarantine, list)
    assert {invoice["source_file"] for invoice in invoices} == {
        "01_valid_standard_layout_a.pdf",
        "02_valid_multiline_layout_b.pdf",
    }

    quarantined = next(
        item for item in quarantine if item["source_file"] == "06_corrupted_binary_file.pdf"
    )
    codes = {issue["code"] for issue in quarantined["issues"]}
    assert quarantined["status"] == "quarantined"
    assert QuarantineReason.PDF_PARSE_ERROR.value in codes


def test_idempotent_reruns_byte_identical_outputs(
    synthetic_invoice_dir: Path, tmp_path: Path
) -> None:
    first = tmp_path / "run_one"
    second = tmp_path / "run_two"
    process_batch(synthetic_invoice_dir, first)
    process_batch(synthetic_invoice_dir, second)

    for name in OUTPUT_FILES:
        first_bytes = (first / name).read_bytes()
        second_bytes = (second / name).read_bytes()
        assert first_bytes == second_bytes
        assert first_bytes


def test_empty_input_directory_handled_cleanly(tmp_path: Path) -> None:
    input_dir = tmp_path / "empty_invoices"
    output_dir = tmp_path / "empty_output"
    input_dir.mkdir()

    summary = process_batch(input_dir, output_dir)

    assert summary.total_files_scanned == 0
    assert summary.validated_count == 0
    assert summary.duplicates_skipped == 0
    assert summary.quarantined_count == 0
    assert summary.duplicate_files == []

    for name in OUTPUT_FILES:
        assert (output_dir / name).is_file()

    assert _load_json(output_dir / "validated_invoices.json") == []
    assert _load_json(output_dir / "quarantine_report.json") == []
    assert _load_json(output_dir / "batch_summary.json") == {
        "duplicate_files": [],
        "duplicates_skipped": 0,
        "quarantined_count": 0,
        "total_files_scanned": 0,
        "validated_count": 0,
    }
    assert _read_csv(output_dir / "validated_invoices.csv") == []
    assert _read_csv(output_dir / "validated_line_items.csv") == []
