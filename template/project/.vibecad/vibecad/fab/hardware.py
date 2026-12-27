"""Bought mechanical hardware: `src/mechanical/purchased/hardware.toml`.

One `[[part]]` per bought line (screws, magnets, washers, a cable...), written by the `part-selection` skill:

    [[part]]
    distributor = "mcmaster"          # matches a distributor BOM profile (mcmaster, amazon, digikey, ...), case-insensitive
    part_number = "91290A115"         # the distributor's own number (McMaster number, ASIN, DigiKey number...)
    qty = 4                           # per build
    description = "M3 x 8 socket head screw"
    mpn = ""                          # optional
    price_usd = 0.12                  # optional, per piece; the cost budget adds price_usd x qty

The distributor BOM step (`./vibecad fab`, `./vibecad quote`) appends these lines to the schematic's, so one list per
distributor holds board parts and hardware, with or without a board.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

from ..report import Finding

NAME = "hardware"
FILE = "src/mechanical/purchased/hardware.toml"


def load(root: Path) -> tuple[list[dict], list[Finding]]:
    f = root / FILE
    if not f.is_file():
        return [], []
    try:
        data = tomllib.loads(f.read_text())
    except tomllib.TOMLDecodeError as e:
        return [], [Finding(NAME, f"{FILE}: {e}")]
    parts, findings = [], []
    for i, p in enumerate(data.get("part", []), 1):
        bad = [k for k in ("distributor", "part_number") if not str(p.get(k, "")).strip()]
        try:
            qty = int(p.get("qty", 1))
            if qty <= 0:
                raise ValueError
        except (TypeError, ValueError):
            findings.append(Finding(NAME, f"{FILE} part {i}: qty must be a positive whole number"))
            continue
        if bad:
            findings.append(Finding(NAME, f"{FILE} part {i}: missing {', '.join(bad)}"))
            continue
        parts.append({**p, "qty": qty})
    return parts, findings


def for_distributor(root: Path, names: set[str]) -> list[dict]:
    """Parts whose distributor is one of `names` (lower case)."""
    return [p for p in load(root)[0] if str(p["distributor"]).strip().lower() in names]


def cost_lines(root: Path) -> list[tuple[str, float, int]]:
    return [(p.get("description") or p["part_number"], float(p["price_usd"]), p["qty"])
            for p in load(root)[0] if p.get("price_usd") is not None]
