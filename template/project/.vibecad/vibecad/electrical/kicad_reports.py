"""Parse kicad-cli ERC/DRC JSON reports and apply src/electrical/checks.toml accepted findings.

checks.toml:

    [[drc.accepted]]
    type = "silk_over_copper"
    match = "regex over the description and item descriptions"   # optional
    reason = "why this is fine"                                    # required
    [[erc.accepted]]
    ...
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from .. import layout
from ..report import Finding


def violations(report: dict) -> list[dict]:
    """All violation-like records, whatever the report layout (DRC top level, ERC per sheet)."""
    out: list[dict] = []
    for key in ("violations", "unconnected_items", "schematic_parity"):
        out += report.get(key, []) or []
    for sheet in report.get("sheets", []) or []:
        out += sheet.get("violations", []) or []
    return out


def _text(v: dict) -> str:
    return " | ".join([v.get("description", "")] + [i.get("description", "") for i in v.get("items", [])])


def load_accepted(root: Path, kind: str) -> list[dict]:
    f = layout.electrical(root) / "checks.toml"
    if not f.exists():
        return []
    return tomllib.loads(f.read_text()).get(kind, {}).get("accepted", [])


def apply(kind: str, report: dict, accepted: list[dict]) -> list[Finding]:
    name = f"{kind}"
    out: list[Finding] = []
    for i, a in enumerate(accepted):
        if not a.get("reason"):
            out.append(Finding(name, f"accepted finding #{i + 1} ({a.get('type')}) has no reason"))
        if not a.get("type"):
            out.append(Finding(name, f"accepted finding #{i + 1} has no type"))
    used = [0] * len(accepted)
    for v in violations(report):
        if v.get("severity") == "exclusion":
            continue
        hit = None
        for i, a in enumerate(accepted):
            if a.get("type") == v.get("type") and (not a.get("match") or re.search(a["match"], _text(v))):
                hit = i
                break
        if hit is not None:
            used[hit] += 1
            continue
        out.append(Finding(name, f"{v.get('type')}: {_text(v)}"))
    for i, n in enumerate(used):
        if n == 0 and accepted[i].get("type"):
            out.append(Finding(name, f"accepted finding {accepted[i]['type']!r} matched nothing; remove it", "warning"))
    return out


def check_file(kind: str, report_path: Path, root: Path) -> list[Finding]:
    return apply(kind, json.loads(report_path.read_text()), load_accepted(root, kind))
