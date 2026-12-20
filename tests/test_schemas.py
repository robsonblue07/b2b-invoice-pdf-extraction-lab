"""Schema validation tests for Decimal reconciliation rules."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from invoice_lab.schemas import InvoiceRecord, LineItem


def _valid_line_item() -> LineItem:
    return LineItem(
        description="Industrial Sensor Module",
        quantity=Decimal("2"),
        unit_price=Decimal("125.00"),
        line_total=Decimal("250.00"),
    )


def test_line_item_rejects_non_positive_quantity() -> None:
    with pytest.raises(ValidationError):
        LineItem(
            description="Sensor",
            quantity=Decimal("0"),
            unit_price=Decimal("10.00"),
            line_total=Decimal("0.00"),
        )


def test_line_item_rejects_arithmetic_mismatch() -> None:
    with pytest.raises(ValidationError):
        LineItem(
            description="Sensor",
            quantity=Decimal("2"),
            unit_price=Decimal("10.00"),
            line_total=Decimal("25.00"),
        )


def test_invoice_rejects_due_date_before_issue_date() -> None:
    with pytest.raises(ValidationError):
        InvoiceRecord(
            invoice_number="INV-1",
            vendor_name="Vendor",
            issue_date=date(2026, 4, 1),
            due_date=date(2026, 3, 1),
            currency="USD",
            line_items=[_valid_line_item()],
            subtotal=Decimal("250.00"),
            tax_amount=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("250.00"),
            source_file="sample.pdf",
            content_sha256="a" * 64,
        )


def test_invoice_json_serializes_money_to_two_decimal_places() -> None:
    record = InvoiceRecord(
        invoice_number="INV-1",
        vendor_name="Vendor",
        issue_date=date(2026, 3, 15),
        due_date=date(2026, 4, 14),
        currency="USD",
        line_items=[_valid_line_item()],
        subtotal=Decimal("250.00"),
        tax_amount=Decimal("20.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("270.00"),
        source_file="sample.pdf",
        content_sha256="b" * 64,
    )
    payload = record.model_dump(mode="json")
    assert payload["subtotal"] == "250.00"
    assert payload["tax_amount"] == "20.00"
    assert payload["total_amount"] == "270.00"
    assert payload["line_items"][0]["unit_price"] == "125.00"
