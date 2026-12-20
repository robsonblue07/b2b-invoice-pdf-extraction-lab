"""Allow `python -m invoice_lab` to invoke the CLI."""

from invoice_lab.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
