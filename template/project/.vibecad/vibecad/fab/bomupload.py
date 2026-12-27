"""Checks on the BOM files built for distributors (digikey-bom, mouser-bom, lcsc-bom, jlcpcb-pcba, ...).

A distributor's BOM tool takes a CSV in its own columns. `./vibecad fab` builds one per profile
(see .vibecad/profiles/*-bom.toml); this checks what came out before anyone uploads it:
  * the header is the profile's, in order;
  * every quantity is a positive whole number;
  * no two lines are the same part (the tool would count it twice or reject the file);
  * columns marked `required` in the profile (the distributor's part number, the MPN) are filled;
  * the quantities add up to the schematic's BOM (src/electrical/generated/bom.csv), so nothing was dropped (a warning:
    do-not-populate parts are left out of the upload but are in src/electrical/generated/bom.csv).
Findings are warnings unless the problem makes the file unusable (header, quantity, duplicates), which are errors. The release workflow refuses a release on any error here.
"""
from __future__ import annotations

import csv
from pathlib import Path

from .. import layout
from .profiles import Bom
from ..report import Finding

NAME = "bom-upload"
QTY = "${QUANTITY}"


def _total_qty(path: Path) -> int | None:
    if not path.is_file():
        return None
    with path.open(newline="") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("Refs") or r.get("Reference"))]
    try:
        return sum(int(float(r.get("Qty") or 1)) for r in rows)
    except ValueError:
        return None


def check(root: Path, step: Bom, csv_path: Path, profile: str = "", extra_qty: int = 0) -> list[Finding]:
    name = f"{profile}/{csv_path.name}" if profile else csv_path.name
    want = [c.header for c in step.columns]
    with csv_path.open(newline="") as f:
        rd = csv.reader(f)
        header = next(rd, [])
        rows = [r for r in rd if any(x.strip() for x in r)]
    out: list[Finding] = []
    if header != want:
        return [Finding(NAME, f"{name}: columns are {header}, the profile says {want}")]
    idx = {h: i for i, h in enumerate(header)}
    qty_cols = [c.header for c in step.columns if c.field == QTY]
    if qty_cols:
        q = idx[qty_cols[0]]
        total = 0
        for n, r in enumerate(rows, 2):
            try:
                v = float(r[q])
                if v <= 0 or v != int(v):
                    raise ValueError
                total += int(v)
            except ValueError:
                out.append(Finding(NAME, f"{name} line {n}: quantity {r[q]!r} is not a positive whole number"))
        expected = _total_qty(layout.generated(root, "electrical") / "bom.csv")
        if expected is not None and total - extra_qty != expected and not any(f.severity == "error" for f in out):
            out.append(Finding(NAME, f"{name}: quantities add up to {total - extra_qty} (without bought hardware), the schematic BOM (src/electrical/generated/bom.csv) has {expected} "
                               "(expected when parts are marked do-not-populate; otherwise a line was lost)", "warning"))
    # a line's identity: the columns that name the part, not the quantity or designators
    ident = [i for h, i in idx.items() if h not in qty_cols and h not in {c.header for c in step.columns if c.field in ("Reference", "${REFERENCE}")}]
    seen: dict[tuple, int] = {}
    for n, r in enumerate(rows, 2):
        key = tuple(r[i].strip().lower() for i in ident)
        if key in seen:
            out.append(Finding(NAME, f"{name} line {n} repeats line {seen[key]} ({', '.join(x for x in key if x)}): merge the two"))
        seen.setdefault(key, n)
    for c in (c for c in step.columns if c.required):
        missing = [n for n, r in enumerate(rows, 2) if not r[idx[c.header]].strip()]
        if missing:
            out.append(Finding(NAME, f"{name}: {len(missing)} of {len(rows)} lines have no {c.header!r} "
                               f"(set the {c.field!r} field on the symbols): lines {', '.join(map(str, missing[:5]))}"
                               f"{'...' if len(missing) > 5 else ''}", "warning"))
    return out
