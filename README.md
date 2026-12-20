# B2B Invoice & PDF Structured Extraction Pipeline (Reference Lab)

Built by 34 Core Schubert — Deterministic Python Data Engineering & Fail-Closed Validation

> **Reference architecture notice.** This repository is an open reference architecture and verification benchmark. Every PDF in `sample_data/invoices/` is synthetically generated. The lab contains no client data, no production invoices, and no personally identifiable information.

## Business problem

Accounts-payable teams receive B2B invoices as PDFs that rarely share one layout. A production extractor must survive:

- Multi-layout invoices (standard corporate tables and compact multi-line documents)
- Missing required fields such as invoice number or issue date
- Silent arithmetic drift between line items, tax, discount, and the stated total
- Duplicate files that would double-count the same vendor invoice
- Corrupted binary files with a `.pdf` extension

This lab extracts structured records locally, validates every monetary value with `decimal.Decimal`, and fails closed: incomplete, inconsistent, or unreadable documents are quarantined with machine-readable error codes while the rest of the batch continues.

## Architecture

```
Synthetic PDF Batch
        |
        v
 pdfplumber Parser
        |
        v
 Fail-Closed Pydantic v2 & Decimal Guard
        |
        v
 Duplicate Guard
        |
        +--> Validated JSON
        +--> Flat CSV
        +--> SQL Line-Items CSV
        +--> Quarantine Report
        |
        v
 16-Test Pytest Suite
```

Pipeline stages:

1. **Synthetic PDF Batch** — six deterministic fixtures covering valid layouts, a duplicate, missing fields, arithmetic mismatch, and a corrupted binary file.
2. **pdfplumber Parser** — layout-aware text extraction for Layout A and Layout B, plus SHA-256 content hashing.
3. **Fail-Closed Pydantic v2 & Decimal Guard** — required-field checks, format checks, and Decimal reconciliation with a `0.01` tolerance.
4. **Duplicate Guard** — skips a later valid PDF that repeats an already validated `(vendor_name, invoice_number)` pair or an identical `content_sha256`.
5. **Exports** — deterministic JSON and CSV artifacts with no wall-clock timestamps.
6. **16-Test Pytest Suite** — extraction, quarantine, CLI exit codes, empty-batch handling, and byte-for-byte idempotency.

## Quickstart

Python 3.11 or newer is required. Runtime execution is fully local and needs no API keys.

### Windows PowerShell

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe scripts\generate_synthetic_pdfs.py
.venv\Scripts\python.exe -m invoice_lab.cli --input sample_data\invoices --output examples\sample_output
.venv\Scripts\python.exe -m pytest -v
```

### macOS / Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python scripts/generate_synthetic_pdfs.py
.venv/bin/python -m invoice_lab.cli --input sample_data/invoices --output examples/sample_output
.venv/bin/python -m pytest -v
```

The console script `invoice-lab` is also available after editable installation.

Expected batch counts for the synthetic fixture set:

| Metric | Value |
| --- | --- |
| `total_files_scanned` | 6 |
| `validated_count` | 2 |
| `duplicates_skipped` | 1 |
| `quarantined_count` | 3 |

Pass `--strict-exit` to return exit code `2` when any document is quarantined. The default CLI mode returns `0` after a completed batch.

## Sample outputs

The files below are copied from `examples/sample_output/` after a verified run.

### `batch_summary.json`

```json
{
  "duplicate_files": [
    "03_duplicate_of_01.pdf"
  ],
  "duplicates_skipped": 1,
  "quarantined_count": 3,
  "total_files_scanned": 6,
  "validated_count": 2
}
```

### Validated invoice record (`validated_invoices.json`)

```json
{
  "content_sha256": "9b723d76bbaa4265e16c5ba8e59424010d772970bbdf7defde922500faaba1db",
  "currency": "USD",
  "discount_amount": "0.00",
  "due_date": "2026-04-14",
  "invoice_number": "INV-2026-0001",
  "issue_date": "2026-03-15",
  "line_items": [
    {
      "description": "Industrial Sensor Module",
      "line_total": "250.00",
      "quantity": "2",
      "unit_price": "125.00"
    },
    {
      "description": "Calibration Service",
      "line_total": "80.50",
      "quantity": "1",
      "unit_price": "80.50"
    }
  ],
  "source_file": "01_valid_standard_layout_a.pdf",
  "subtotal": "330.50",
  "tax_amount": "26.44",
  "total_amount": "356.94",
  "vendor_name": "Schubert Core Supplies LLC"
}
```

### Fail-closed quarantine entry (`quarantine_report.json`)

```json
{
  "content_sha256": "c7d3b692f4f0e0f6850bb17246050abb5b90c9d16c17612b9558aa9112ae468a",
  "issues": [
    {
      "code": "MISSING_REQUIRED_FIELD",
      "field": "invoice_number",
      "message": "Required field 'invoice_number' is missing from the PDF"
    },
    {
      "code": "MISSING_REQUIRED_FIELD",
      "field": "issue_date",
      "message": "Required field 'issue_date' is missing from the PDF"
    }
  ],
  "source_file": "04_malformed_missing_fields.pdf",
  "status": "quarantined"
}
```

Each run writes five deterministic artifacts:

- `validated_invoices.json`
- `validated_invoices.csv`
- `validated_line_items.csv`
- `quarantine_report.json`
- `batch_summary.json`

## Verified guarantees

- **Decimal precision.** All financial calculations and validations use `decimal.Decimal`. Monetary values are exported as two-decimal-place strings.
- **Fail-closed quarantine.** Missing fields, invalid formats, arithmetic mismatches, schema failures, and corrupted PDFs are recorded with machine-readable codes (`MISSING_REQUIRED_FIELD`, `INVALID_FORMAT`, `ARITHMETIC_MISMATCH`, `SCHEMA_VALIDATION_ERROR`, `PDF_PARSE_ERROR`). The batch does not guess, fabricate, or crash.
- **Duplicate protection.** A later valid PDF that repeats a validated vendor/invoice pair or content hash is skipped and listed in `duplicate_files`.
- **Zero external API keys.** Parsing, validation, fixture generation, and tests run entirely on the local machine.
- **Byte-for-byte idempotency.** Input files are processed in alphabetical filename order. Repeated runs on the same input directory produce identical JSON and CSV payloads.
- **16 passing Pytest tests.** The suite covers extraction, quarantine, CLI exit codes, empty directories, and deterministic reruns.
- **Ruff clean.** `ruff check src tests scripts` reports no findings.

## Repository tree

```
b2b-invoice-pdf-extraction-lab/
├── .gitattributes
├── .gitignore
├── pyproject.toml
├── README.md
├── requirements.txt
├── examples/
│   └── sample_output/
│       ├── batch_summary.json
│       ├── quarantine_report.json
│       ├── validated_invoices.csv
│       ├── validated_invoices.json
│       └── validated_line_items.csv
├── sample_data/
│   └── invoices/
│       ├── 01_valid_standard_layout_a.pdf
│       ├── 02_valid_multiline_layout_b.pdf
│       ├── 03_duplicate_of_01.pdf
│       ├── 04_malformed_missing_fields.pdf
│       ├── 05_corrupted_math_mismatch.pdf
│       └── 06_corrupted_binary_file.pdf
├── scripts/
│   └── generate_synthetic_pdfs.py
├── src/
│   └── invoice_lab/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── exporter.py
│       ├── extractor.py
│       ├── pipeline.py
│       └── schemas.py
└── tests/
    ├── conftest.py
    ├── test_cli.py
    ├── test_extraction.py
    ├── test_pipeline.py
    └── test_schemas.py
```

## Quality checks

```powershell
.venv\Scripts\python.exe -m ruff check src tests scripts
.venv\Scripts\python.exe -m pytest -v
```

On macOS or Linux, replace `.venv\Scripts\python.exe` with `.venv/bin/python`.
