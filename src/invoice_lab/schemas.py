"""Pydantic v2 schemas for validated invoices, quarantine records, and batch summaries."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

MONEY_QUANTUM = Decimal("0.01")
RECONCILIATION_TOLERANCE = Decimal("0.01")


def format_money(value: Decimal) -> str:
    """Return a Decimal monetary value as a two-decimal-place string."""
    return format(value.quantize(MONEY_QUANTUM), "f")


def format_quantity(value: Decimal) -> str:
    """Return a Decimal quantity as a stable, non-scientific string."""
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


class QuarantineReason(str, Enum):
    """Machine-readable reasons for routing a document to quarantine."""

    PDF_PARSE_ERROR = "PDF_PARSE_ERROR"
    MISSING_REQUIRED_FIELD = "MISSING_REQUIRED_FIELD"
    INVALID_FORMAT = "INVALID_FORMAT"
    ARITHMETIC_MISMATCH = "ARITHMETIC_MISMATCH"
    SCHEMA_VALIDATION_ERROR = "SCHEMA_VALIDATION_ERROR"


class LineItem(BaseModel):
    """A single invoice line item with Decimal arithmetic checks."""

    model_config = ConfigDict(extra="forbid")

    description: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal

    @field_validator("description")
    @classmethod
    def description_must_be_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("description must be a non-empty string")
        return cleaned

    @field_validator("quantity")
    @classmethod
    def quantity_must_be_positive(cls, value: Decimal) -> Decimal:
        if value <= 0:
            raise ValueError("quantity must be greater than 0")
        return value

    @field_validator("unit_price")
    @classmethod
    def unit_price_must_be_non_negative(cls, value: Decimal) -> Decimal:
        if value < 0:
            raise ValueError("unit_price must be greater than or equal to 0")
        return value

    @model_validator(mode="after")
    def line_total_must_reconcile(self) -> LineItem:
        expected = self.quantity * self.unit_price
        if abs(expected - self.line_total) > RECONCILIATION_TOLERANCE:
            raise ValueError(
                "line_total does not reconcile with quantity * unit_price "
                f"(quantity={self.quantity}, unit_price={self.unit_price}, "
                f"line_total={self.line_total})"
            )
        return self

    @field_serializer("quantity")
    def serialize_quantity(self, value: Decimal) -> str:
        return format_quantity(value)

    @field_serializer("unit_price", "line_total")
    def serialize_money(self, value: Decimal) -> str:
        return format_money(value)


class InvoiceRecord(BaseModel):
    """A fully validated B2B invoice ready for export."""

    model_config = ConfigDict(extra="forbid")

    invoice_number: str
    vendor_name: str
    issue_date: date
    due_date: date
    currency: Literal["USD", "EUR", "GBP", "BRL"]
    line_items: list[LineItem] = Field(min_length=1)
    subtotal: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    source_file: str
    content_sha256: str

    @field_validator("invoice_number", "vendor_name", "source_file")
    @classmethod
    def required_text_must_be_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("value must be a non-empty string")
        return cleaned

    @field_validator("content_sha256")
    @classmethod
    def content_sha256_must_be_hex_digest(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if len(cleaned) != 64 or any(char not in "0123456789abcdef" for char in cleaned):
            raise ValueError("content_sha256 must be a 64-character hexadecimal digest")
        return cleaned

    @field_validator("tax_amount", "discount_amount")
    @classmethod
    def tax_and_discount_must_be_non_negative(cls, value: Decimal) -> Decimal:
        if value < 0:
            raise ValueError("tax_amount and discount_amount must be greater than or equal to 0")
        return value

    @model_validator(mode="after")
    def invoice_must_reconcile(self) -> InvoiceRecord:
        if self.due_date < self.issue_date:
            raise ValueError("due_date must be greater than or equal to issue_date")

        line_total_sum = sum((item.line_total for item in self.line_items), Decimal("0"))
        if abs(line_total_sum - self.subtotal) > RECONCILIATION_TOLERANCE:
            raise ValueError(
                "subtotal does not reconcile with the sum of line totals "
                f"(sum={line_total_sum}, subtotal={self.subtotal})"
            )

        expected_total = self.subtotal - self.discount_amount + self.tax_amount
        if abs(expected_total - self.total_amount) > RECONCILIATION_TOLERANCE:
            raise ValueError(
                "total_amount does not reconcile with subtotal - discount_amount + tax_amount "
                f"(expected={expected_total}, total_amount={self.total_amount})"
            )
        return self

    @field_serializer("subtotal", "tax_amount", "discount_amount", "total_amount")
    def serialize_money(self, value: Decimal) -> str:
        return format_money(value)

    @field_serializer("issue_date", "due_date")
    def serialize_date(self, value: date) -> str:
        return value.isoformat()


class QuarantineIssue(BaseModel):
    """A single structured reason why a document was quarantined."""

    model_config = ConfigDict(extra="forbid")

    code: QuarantineReason
    field: str
    message: str


class QuarantinedDocument(BaseModel):
    """A source PDF that failed closed validation and was not exported as valid."""

    model_config = ConfigDict(extra="forbid")

    source_file: str
    content_sha256: str
    status: Literal["quarantined"] = "quarantined"
    issues: list[QuarantineIssue]


class BatchSummary(BaseModel):
    """Deterministic counts for a completed extraction batch."""

    model_config = ConfigDict(extra="forbid")

    total_files_scanned: int
    validated_count: int
    duplicates_skipped: int
    quarantined_count: int
    duplicate_files: list[str]
