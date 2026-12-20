"""Shared pytest fixtures for the invoice extraction lab."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from generate_synthetic_pdfs import generate_synthetic_pdfs  # noqa: E402


@pytest.fixture
def synthetic_invoice_dir(tmp_path: Path) -> Path:
    invoice_dir = tmp_path / "invoices"
    generate_synthetic_pdfs(invoice_dir)
    return invoice_dir
