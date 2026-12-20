"""Deterministic pdfplumber extraction for Layout A and Layout B B2B invoices."""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pdfplumber
from pydantic import ValidationError

from invoice_lab.schemas import (
    InvoiceRecord,
    LineItem,
    QuarantinedDocument,
    QuarantineIssue,
    QuarantineReason,
)

logger = logging.getLogger(__name__)

REQUIRED_HEADER_FIELDS = (
    "invoice_number",
    "vendor_name",
    "issue_date",
    "due_date",
    "currency",
    "total_amount",
)

LAYOUT_A_LABELS = {
    "invoice_number": ("Invoice Number",),
    "vendor_name": ("Vendor",),
    "issue_date": ("Issue Date",),
    "due_date": ("Due Date",),
    "currency": ("Currency",),
    "subtotal": ("Subtotal",),
    "discount_amount": ("Discount",),
    "tax_amount": ("Tax",),
    "total_amount": ("Total Amount",),
}

LAYOUT_B_LABELS = {
    "invoice_number": ("INVOICE NO",),
    "vendor_name": ("VENDOR",),
    "issue_date": ("ISSUED",),
    "due_date": ("DUE",),
    "currency": ("CCY",),
    "subtotal": ("NET",),
    "discount_amount": ("DISC",),
    "tax_amount": ("VAT",),
    "total_amount": ("GROSS",),
}

LAYOUT_A_DATE_FORMATS = ("%Y-%m-%d",)
LAYOUT_B_DATE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d")

LAYOUT_B_ITEM_RE = re.compile(
    r"^(?P<quantity>\d+(?:\.\d+)?)\s*[xX]\s*(?P<unit_price>\d+(?:\.\d+)?)\s*=\s*"
    r"(?P<line_total>\d+(?:\.\d+)?)$"
)
MONEY_TOKEN_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass
class ParsedInvoiceDraft:
    """Intermediate parse result before schema validation."""

    layout: str
    fields: dict[str, str] = field(default_factory=dict)
    line_items: list[dict[str, str]] = field(default_factory=list)
    issues: list[QuarantineIssue] = field(default_factory=list)


def compute_sha256(path: Path) -> str:
    """Return the SHA-256 hex digest of a file's raw bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_pdf_text(path: Path) -> str:
    """Extract concatenated page text from a PDF, raising on unreadable files."""
    with pdfplumber.open(path) as pdf:
        if not pdf.pages:
            raise ValueError("PDF contains no pages")
        pages: list[str] = []
        for page in pdf.pages:
            pages.append(page.extract_text() or "")
        return "\n".join(pages)


def detect_layout(text: str) -> str | None:
    """Identify Layout A or Layout B from distinctive labels."""
    upper = text.upper()
    if "INVOICE NUMBER:" in upper and "TOTAL AMOUNT:" in upper:
        return "A"
    if "INVOICE NO:" in upper and "GROSS:" in upper:
        return "B"
    if "INVOICE NUMBER:" in upper or "TOTAL AMOUNT:" in upper:
        return "A"
    if "INVOICE NO:" in upper or "GROSS:" in upper or "VENDOR:" in upper:
        return "B"
    return None


def _normalize_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _extract_labeled_value(lines: list[str], labels: tuple[str, ...]) -> str | None:
    for line in lines:
        for label in labels:
            prefix = f"{label}:"
            if line.lower().startswith(prefix.lower()):
                value = line[len(prefix) :].strip()
                return value or None
            # Layout B compact labels may omit the colon in extracted text.
            compact_prefix = f"{label} "
            if line.upper().startswith(label.upper() + ":") or line.upper().startswith(
                compact_prefix.upper()
            ):
                remainder = line[len(label) :].lstrip(" :")
                return remainder or None
    return None


def parse_decimal(raw: str) -> Decimal:
    """Parse a numeric token into Decimal without using float."""
    cleaned = raw.strip().replace(",", "")
    cleaned = cleaned.replace("$", "").replace("€", "").replace("£", "").replace("R$", "")
    cleaned = cleaned.strip()
    if not cleaned or not MONEY_TOKEN_RE.match(cleaned):
        raise InvalidOperation(f"unparseable decimal value: {raw!r}")
    return Decimal(cleaned)


def parse_date(raw: str, formats: tuple[str, ...]) -> date:
    """Parse a date string using the accepted layout formats."""
    candidate = raw.strip()
    for fmt in formats:
        try:
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unparseable date value: {raw!r}")


def _parse_layout_a_line_items(lines: list[str]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    in_table = False
    for line in lines:
        lowered = line.lower()
        if lowered.startswith("description") and "qty" in lowered:
            in_table = True
            continue
        if in_table and (
            lowered.startswith("subtotal:")
            or lowered.startswith("discount:")
            or lowered.startswith("tax:")
            or lowered.startswith("total amount:")
        ):
            break
        if not in_table:
            continue
        parts = line.rsplit(None, 3)
        if len(parts) != 4:
            continue
        description, quantity, unit_price, line_total = parts
        if not (
            MONEY_TOKEN_RE.match(quantity.replace(",", ""))
            and MONEY_TOKEN_RE.match(unit_price.replace(",", ""))
            and MONEY_TOKEN_RE.match(line_total.replace(",", ""))
        ):
            continue
        items.append(
            {
                "description": description.strip(),
                "quantity": quantity,
                "unit_price": unit_price,
                "line_total": line_total,
            }
        )
    return items


def _parse_layout_b_line_items(lines: list[str]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    in_table = False
    pending_description: str | None = None
    for line in lines:
        upper = line.upper()
        if upper.startswith("ITEM") and "QTY" in upper:
            in_table = True
            continue
        if in_table and (
            upper.startswith("NET:")
            or upper.startswith("DISC:")
            or upper.startswith("VAT:")
            or upper.startswith("GROSS:")
        ):
            break
        if not in_table:
            continue
        match = LAYOUT_B_ITEM_RE.match(line)
        if match:
            if not pending_description:
                continue
            items.append(
                {
                    "description": pending_description,
                    "quantity": match.group("quantity"),
                    "unit_price": match.group("unit_price"),
                    "line_total": match.group("line_total"),
                }
            )
            pending_description = None
            continue
        pending_description = line
    return items


def parse_invoice_text(text: str) -> ParsedInvoiceDraft:
    """Parse extracted PDF text into a draft invoice without fabricating fields."""
    layout = detect_layout(text)
    draft = ParsedInvoiceDraft(layout=layout or "unknown")
    if layout is None:
        draft.issues.append(
            QuarantineIssue(
                code=QuarantineReason.INVALID_FORMAT,
                field="layout",
                message="Unable to identify a supported B2B invoice layout",
            )
        )
        return draft

    lines = _normalize_lines(text)
    labels = LAYOUT_A_LABELS if layout == "A" else LAYOUT_B_LABELS
    for field_name, field_labels in labels.items():
        value = _extract_labeled_value(lines, field_labels)
        if value is not None:
            draft.fields[field_name] = value

    if layout == "A":
        draft.line_items = _parse_layout_a_line_items(lines)
    else:
        draft.line_items = _parse_layout_b_line_items(lines)

    for required in REQUIRED_HEADER_FIELDS:
        if required not in draft.fields:
            draft.issues.append(
                QuarantineIssue(
                    code=QuarantineReason.MISSING_REQUIRED_FIELD,
                    field=required,
                    message=f"Required field '{required}' is missing from the PDF",
                )
            )

    for optional_required in ("subtotal", "tax_amount", "discount_amount"):
        if optional_required not in draft.fields:
            draft.issues.append(
                QuarantineIssue(
                    code=QuarantineReason.MISSING_REQUIRED_FIELD,
                    field=optional_required,
                    message=f"Required field '{optional_required}' is missing from the PDF",
                )
            )

    if not draft.line_items:
        draft.issues.append(
            QuarantineIssue(
                code=QuarantineReason.MISSING_REQUIRED_FIELD,
                field="line_items",
                message="No parseable line items were found in the PDF",
            )
        )
    return draft


def _map_validation_error(exc: ValidationError) -> list[QuarantineIssue]:
    issues: list[QuarantineIssue] = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ())) or "invoice"
        message = str(error.get("msg", "Schema validation failed"))
        lowered = message.lower()
        if "reconcile" in lowered:
            code = QuarantineReason.ARITHMETIC_MISMATCH
        elif error.get("type") in {"date_from_datetime_parsing", "date_parsing", "decimal_parsing"}:
            code = QuarantineReason.INVALID_FORMAT
        else:
            code = QuarantineReason.SCHEMA_VALIDATION_ERROR
        issues.append(QuarantineIssue(code=code, field=location, message=message))
    return issues


def _build_line_items(
    raw_items: list[dict[str, str]],
) -> tuple[list[LineItem], list[QuarantineIssue]]:
    items: list[LineItem] = []
    issues: list[QuarantineIssue] = []
    for index, raw in enumerate(raw_items, start=1):
        prefix = f"line_items.{index}"
        try:
            quantity = parse_decimal(raw["quantity"])
            unit_price = parse_decimal(raw["unit_price"])
            line_total = parse_decimal(raw["line_total"])
        except (InvalidOperation, KeyError, ValueError) as exc:
            issues.append(
                QuarantineIssue(
                    code=QuarantineReason.INVALID_FORMAT,
                    field=prefix,
                    message=f"Line item {index} contains an unparseable numeric value: {exc}",
                )
            )
            continue
        try:
            items.append(
                LineItem(
                    description=raw.get("description", ""),
                    quantity=quantity,
                    unit_price=unit_price,
                    line_total=line_total,
                )
            )
        except ValidationError as exc:
            mapped = _map_validation_error(exc)
            for issue in mapped:
                issues.append(
                    QuarantineIssue(
                        code=issue.code,
                        field=f"{prefix}.{issue.field}" if issue.field != "invoice" else prefix,
                        message=issue.message,
                    )
                )
    return items, issues


def draft_to_record(
    draft: ParsedInvoiceDraft,
    *,
    source_file: str,
    content_sha256: str,
) -> InvoiceRecord | QuarantinedDocument:
    """Convert a parse draft into a validated invoice or a quarantine record."""
    issues = list(draft.issues)
    date_formats = LAYOUT_A_DATE_FORMATS if draft.layout == "A" else LAYOUT_B_DATE_FORMATS

    parsed_dates: dict[str, date] = {}
    for field_name in ("issue_date", "due_date"):
        raw = draft.fields.get(field_name)
        if raw is None:
            continue
        try:
            parsed_dates[field_name] = parse_date(raw, date_formats)
        except ValueError as exc:
            issues.append(
                QuarantineIssue(
                    code=QuarantineReason.INVALID_FORMAT,
                    field=field_name,
                    message=str(exc),
                )
            )

    parsed_money: dict[str, Decimal] = {}
    for field_name in ("subtotal", "tax_amount", "discount_amount", "total_amount"):
        raw = draft.fields.get(field_name)
        if raw is None:
            continue
        try:
            parsed_money[field_name] = parse_decimal(raw)
        except (InvalidOperation, ValueError) as exc:
            issues.append(
                QuarantineIssue(
                    code=QuarantineReason.INVALID_FORMAT,
                    field=field_name,
                    message=str(exc),
                )
            )

    currency = draft.fields.get("currency")
    if currency is not None:
        currency = currency.strip().upper()
        if currency not in {"USD", "EUR", "GBP", "BRL"}:
            issues.append(
                QuarantineIssue(
                    code=QuarantineReason.INVALID_FORMAT,
                    field="currency",
                    message=f"Unsupported currency value: {currency}",
                )
            )

    line_items, line_issues = _build_line_items(draft.line_items)
    issues.extend(line_issues)

    if issues:
        return QuarantinedDocument(
            source_file=source_file,
            content_sha256=content_sha256,
            issues=issues,
        )

    try:
        return InvoiceRecord(
            invoice_number=draft.fields["invoice_number"],
            vendor_name=draft.fields["vendor_name"],
            issue_date=parsed_dates["issue_date"],
            due_date=parsed_dates["due_date"],
            currency=currency,  # type: ignore[arg-type]
            line_items=line_items,
            subtotal=parsed_money["subtotal"],
            tax_amount=parsed_money["tax_amount"],
            discount_amount=parsed_money["discount_amount"],
            total_amount=parsed_money["total_amount"],
            source_file=source_file,
            content_sha256=content_sha256,
        )
    except ValidationError as exc:
        return QuarantinedDocument(
            source_file=source_file,
            content_sha256=content_sha256,
            issues=_map_validation_error(exc),
        )


def quarantine_parse_error(
    *,
    source_file: str,
    content_sha256: str,
    message: str,
) -> QuarantinedDocument:
    """Build a quarantine record for an unreadable or corrupted PDF."""
    digest = content_sha256 if SHA256_HEX_RE.match(content_sha256) else "0" * 64
    return QuarantinedDocument(
        source_file=source_file,
        content_sha256=digest,
        issues=[
            QuarantineIssue(
                code=QuarantineReason.PDF_PARSE_ERROR,
                field="pdf",
                message=message,
            )
        ],
    )


def extract_invoice(path: Path) -> InvoiceRecord | QuarantinedDocument:
    """Extract and validate a single PDF, failing closed into quarantine on error."""
    source_file = path.name
    try:
        content_sha256 = compute_sha256(path)
    except OSError as exc:
        logger.info("Unable to read %s: %s", source_file, exc)
        return quarantine_parse_error(
            source_file=source_file,
            content_sha256="0" * 64,
            message=f"Unable to read PDF bytes: {exc.__class__.__name__}",
        )

    try:
        text = extract_pdf_text(path)
    except Exception as exc:  # noqa: BLE001 - fail closed on any PDF parser failure
        logger.info("PDF parse error for %s: %s", source_file, exc.__class__.__name__)
        return quarantine_parse_error(
            source_file=source_file,
            content_sha256=content_sha256,
            message=f"Unable to parse PDF: {exc.__class__.__name__}",
        )

    if not text.strip():
        return QuarantinedDocument(
            source_file=source_file,
            content_sha256=content_sha256,
            issues=[
                QuarantineIssue(
                    code=QuarantineReason.INVALID_FORMAT,
                    field="pdf",
                    message="PDF text extraction produced no readable content",
                )
            ],
        )

    draft = parse_invoice_text(text)
    return draft_to_record(draft, source_file=source_file, content_sha256=content_sha256)
