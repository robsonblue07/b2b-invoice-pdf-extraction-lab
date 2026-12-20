"""Generate deterministic synthetic B2B invoice PDFs for the extraction lab."""

from __future__ import annotations

import argparse
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

DEFAULT_OUTPUT_DIR = Path("sample_data") / "invoices"
PAGE_WIDTH, PAGE_HEIGHT = letter
LEFT_MARGIN = 54
TOP_MARGIN = 740
LINE_HEIGHT = 16


def _draw_lines(pdf: canvas.Canvas, lines: list[str], *, start_y: float = TOP_MARGIN) -> None:
    y = start_y
    for line in lines:
        pdf.drawString(LEFT_MARGIN, y, line)
        y -= LINE_HEIGHT


def _write_pdf(path: Path, lines: list[str], *, title: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(path), pagesize=letter, invariant=1)
    pdf.setTitle(title)
    pdf.setAuthor("34 Core Schubert")
    pdf.setFont("Courier", 11)
    _draw_lines(pdf, lines)
    pdf.showPage()
    pdf.save()


def layout_a_lines(
    *,
    invoice_number: str | None,
    vendor_name: str,
    issue_date: str | None,
    due_date: str,
    currency: str,
    items: list[tuple[str, str, str, str]],
    subtotal: str,
    discount: str,
    tax: str,
    total: str,
) -> list[str]:
    lines = [
        "34 CORE SCHUBERT",
        "B2B INVOICE",
        "Layout: A Standard Corporate",
        "",
    ]
    if invoice_number is not None:
        lines.append(f"Invoice Number: {invoice_number}")
    lines.append(f"Vendor: {vendor_name}")
    if issue_date is not None:
        lines.append(f"Issue Date: {issue_date}")
    lines.extend(
        [
            f"Due Date: {due_date}",
            f"Currency: {currency}",
            "",
            "Description                      Qty    Unit Price    Line Total",
        ]
    )
    for description, quantity, unit_price, line_total in items:
        lines.append(f"{description:<32} {quantity:>3}    {unit_price:>10}    {line_total:>10}")
    lines.extend(
        [
            "",
            f"Subtotal: {subtotal}",
            f"Discount: {discount}",
            f"Tax: {tax}",
            f"Total Amount: {total}",
        ]
    )
    return lines


def layout_b_lines() -> list[str]:
    return [
        "34 CORE SCHUBERT COMPACT INVOICE",
        "Layout: B Multi-line Discount Tax",
        "",
        "VENDOR: Alpine Precision GmbH",
        "INVOICE NO: EU-88421",
        "ISSUED: 15/03/2026",
        "DUE: 14/04/2026",
        "CCY: EUR",
        "",
        "ITEM | QTY | PRICE | AMOUNT",
        "Precision Gear Set",
        "3 x 42.50 = 127.50",
        "Bearing Housing",
        "2 x 18.00 = 36.00",
        "Lubricant Pack",
        "5 x 6.40 = 32.00",
        "",
        "NET: 195.50",
        "DISC: 10.00",
        "VAT: 35.25",
        "GROSS: 220.75",
    ]


def generate_synthetic_pdfs(output_dir: Path) -> list[Path]:
    """Write the six deterministic lab fixtures into the target directory."""
    output_dir.mkdir(parents=True, exist_ok=True)

    valid_a = output_dir / "01_valid_standard_layout_a.pdf"
    valid_b = output_dir / "02_valid_multiline_layout_b.pdf"
    duplicate = output_dir / "03_duplicate_of_01.pdf"
    missing = output_dir / "04_malformed_missing_fields.pdf"
    mismatch = output_dir / "05_corrupted_math_mismatch.pdf"
    corrupted = output_dir / "06_corrupted_binary_file.pdf"

    _write_pdf(
        valid_a,
        layout_a_lines(
            invoice_number="INV-2026-0001",
            vendor_name="Schubert Core Supplies LLC",
            issue_date="2026-03-15",
            due_date="2026-04-14",
            currency="USD",
            items=[
                ("Industrial Sensor Module", "2", "125.00", "250.00"),
                ("Calibration Service", "1", "80.50", "80.50"),
            ],
            subtotal="330.50",
            discount="0.00",
            tax="26.44",
            total="356.94",
        ),
        title="01_valid_standard_layout_a",
    )
    _write_pdf(valid_b, layout_b_lines(), title="02_valid_multiline_layout_b")
    duplicate.write_bytes(valid_a.read_bytes())

    _write_pdf(
        missing,
        layout_a_lines(
            invoice_number=None,
            vendor_name="Northwind Components Ltd",
            issue_date=None,
            due_date="2026-05-01",
            currency="GBP",
            items=[
                ("Control Board", "4", "55.00", "220.00"),
            ],
            subtotal="220.00",
            discount="0.00",
            tax="44.00",
            total="264.00",
        ),
        title="04_malformed_missing_fields",
    )
    _write_pdf(
        mismatch,
        layout_a_lines(
            invoice_number="INV-2026-0099",
            vendor_name="Harborline Industrial SA",
            issue_date="2026-03-20",
            due_date="2026-04-19",
            currency="BRL",
            items=[
                ("Hydraulic Valve", "2", "150.00", "300.00"),
                ("Seal Kit", "1", "40.00", "40.00"),
            ],
            subtotal="340.00",
            discount="0.00",
            tax="27.20",
            total="999.99",
        ),
        title="05_corrupted_math_mismatch",
    )
    corrupted.write_bytes(
        b"%PDF-1.4\n% corrupted fixture for fail-closed extraction\n"
        b"this is not a valid PDF object graph\x00\xff\xfe\xfd"
        b"trailer broken startxref 0 %%EOF\n"
    )

    return [valid_a, valid_b, duplicate, missing, mismatch, corrupted]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate deterministic synthetic B2B invoice PDF fixtures."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory that will receive the six synthetic PDF files.",
    )
    args = parser.parse_args(argv)
    written = generate_synthetic_pdfs(args.output)
    print(f"Wrote {len(written)} synthetic invoice files to {args.output}")
    for path in written:
        print(f"  {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
