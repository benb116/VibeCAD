"""One-off: turn the entries of an old `docs/orders.toml` into rows of docs/orders/index.csv.

Standard library only and loaded by file path, because the copier migration that calls it runs with the system Python,
before the project's packages (pydantic, ...) are installed.
"""
from __future__ import annotations

import csv
import tomllib
from pathlib import Path

COLUMNS = ("id", "vendor", "status", "description", "ordered", "expected", "delivered", "tracking", "order_ref",
           "release", "shipping_usd", "tax_usd", "total_usd", "file")


def migrate_legacy(legacy_toml: Path, root: Path) -> int:
    """Write the entries of the old log (a copy at `legacy_toml`) to docs/orders/index.csv; the old `what` becomes
    `description`. Returns how many were written; an existing index.csv is left alone."""
    f = root / "docs/orders/index.csv"
    try:
        entries = tomllib.loads(legacy_toml.read_text()).get("order", [])
    except (OSError, tomllib.TOMLDecodeError):
        return 0
    if not entries or f.exists():
        return 0
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for e in entries:
            row = dict(e)
            what, notes = e.get("what", ""), e.get("notes", "")
            row["description"] = f"{what} ({notes})" if what and notes else what or notes
            w.writerow(row)
    return len(entries)
