"""Semantic diff of the KiCad board and schematic sheets, base revision against the working tree.

Pure Python, no kicad-cli: the .kicad_pcb / .kicad_sch files are S-expressions, read here into the few
facts a reviewer wants ("R5 value 10k -> 22k", "U2 moved 1.2 mm", "pad 3 of U1 moved to net VLED").
`./vibecad diff` shows the list in the PR comment and in the viewer's Changes mode, next to the
pixel diff of the committed renders (visualdiff.py).

Each change is a dict: {"domain": "board"|"schematic", "file", "ref", "kind", "text", "x", "y"}; x and y
(mm, the new position, else the old one) let the viewer point at it.
"""
from __future__ import annotations

import math
import re
import subprocess
from pathlib import Path

MOVE_TOL_MM = 0.01
ROT_TOL_DEG = 0.01

_TOKEN = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')


def parse(text: str) -> list:
    """S-expression -> nested lists; quoted strings and bare atoms both become str (numbers stay str)."""
    stack: list[list] = [[]]
    for m in _TOKEN.finditer(text):
        op, cl, q, atom = m.groups()
        if op:
            stack.append([])
        elif cl:
            if len(stack) > 1:
                done = stack.pop()
                stack[-1].append(done)
        else:
            stack[-1].append(q.replace('\\"', '"') if q is not None else atom)
    return stack[0][0] if stack[0] else []


def _kids(node: list, name: str) -> list[list]:
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == name]


def _kid(node: list, name: str):
    k = _kids(node, name)
    return k[0] if k else None


def _num(s, default=0.0) -> float:
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def _at(node: list) -> tuple[float, float, float]:
    a = _kid(node, "at")
    if not a:
        return 0.0, 0.0, 0.0
    v = [_num(x) for x in a[1:4]] + [0.0, 0.0, 0.0]
    return v[0], v[1], v[2]


def _props(node: list) -> dict[str, str]:
    return {p[1]: p[2] for p in _kids(node, "property") if len(p) >= 3}


def _netname(node: list, names: dict[str, str]) -> str:
    n = _kid(node, "net")
    if not n or len(n) < 2:
        return ""
    last = n[-1] if isinstance(n[-1], str) else ""
    return names.get(last, last) if len(n) == 2 else last


# ---------------------------------------------------------------- board

def board_facts(text: str | None) -> dict:
    """{'parts': {ref: {...}}, 'nets': {net: {'segments': n, 'vias': n}}} of a .kicad_pcb."""
    out = {"parts": {}, "nets": {}}
    if not text:
        return out
    root = parse(text)
    names = {n[1]: n[2] for n in _kids(root, "net") if len(n) >= 3}
    for fp in _kids(root, "footprint"):
        props = _props(fp)
        ref = props.get("Reference", "")
        if not ref:
            continue
        x, y, rot = _at(fp)
        layer = (_kid(fp, "layer") or ["", ""])[1]
        pads = {}
        for p in _kids(fp, "pad"):
            if len(p) > 1:
                pads[p[1]] = _netname(p, names)
        out["parts"][ref] = {"lib": fp[1] if len(fp) > 1 else "", "value": props.get("Value", ""),
                             "x": x, "y": y, "rot": rot, "layer": layer, "pads": pads}
    for kind, key in (("segment", "segments"), ("arc", "segments"), ("via", "vias")):
        for t in _kids(root, kind):
            n = _netname(t, names) or "(no net)"
            out["nets"].setdefault(n, {"segments": 0, "vias": 0})[key] += 1
    return out


def _dist(a: dict, b: dict) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def _ch(domain, file, ref, kind, text, x=None, y=None) -> dict:
    return {"domain": domain, "file": file, "ref": ref, "kind": kind, "text": text,
            "x": None if x is None else round(x, 3), "y": None if y is None else round(y, 3)}


def board_changes(old: str | None, new: str | None, file: str = "") -> list[dict]:
    a, b = board_facts(old), board_facts(new)
    out = []
    for ref in sorted(set(a["parts"]) | set(b["parts"]), key=_natural):
        p, q = a["parts"].get(ref), b["parts"].get(ref)
        if p is None:
            out.append(_ch("board", file, ref, "added", f"{ref} added ({q['value'] or q['lib']}) on {q['layer']}", q["x"], q["y"]))
        elif q is None:
            out.append(_ch("board", file, ref, "removed", f"{ref} removed ({p['value'] or p['lib']})", p["x"], p["y"]))
        else:
            if p["value"] != q["value"]:
                out.append(_ch("board", file, ref, "value", f"{ref} value {p['value'] or '-'} -> {q['value'] or '-'}", q["x"], q["y"]))
            if p["lib"] != q["lib"]:
                out.append(_ch("board", file, ref, "footprint", f"{ref} footprint {p['lib']} -> {q['lib']}", q["x"], q["y"]))
            if p["layer"] != q["layer"]:
                out.append(_ch("board", file, ref, "layer", f"{ref} moved from {p['layer']} to {q['layer']}", q["x"], q["y"]))
            d, dr = _dist(p, q), abs((q["rot"] - p["rot"] + 180) % 360 - 180)
            if d > MOVE_TOL_MM or dr > ROT_TOL_DEG:
                bits = ([f"moved {d:.2f} mm"] if d > MOVE_TOL_MM else []) + ([f"rotated {dr:g}°"] if dr > ROT_TOL_DEG else [])
                out.append(_ch("board", file, ref, "moved", f"{ref} {' and '.join(bits)}", q["x"], q["y"]))
            for pad in sorted(set(p["pads"]) | set(q["pads"]), key=_natural):
                n0, n1 = p["pads"].get(pad), q["pads"].get(pad)
                if n0 is not None and n1 is not None and n0 != n1:
                    out.append(_ch("board", file, ref, "net", f"{ref} pad {pad}: net {n0 or '-'} -> {n1 or '-'}", q["x"], q["y"]))
    for n in sorted(set(a["nets"]) | set(b["nets"])):
        s0, s1 = a["nets"].get(n, {"segments": 0, "vias": 0}), b["nets"].get(n, {"segments": 0, "vias": 0})
        if s0 != s1:
            out.append(_ch("board", file, n, "routing",
                           f"net {n}: tracks {s0['segments']} -> {s1['segments']}, vias {s0['vias']} -> {s1['vias']}"))
    return out


# ---------------------------------------------------------------- schematic

def sheet_facts(text: str | None) -> dict:
    out = {"parts": {}, "labels": set(), "wires": set()}
    if not text:
        return out
    root = parse(text)
    for s in _kids(root, "symbol"):                   # top-level symbols only: lib_symbols holds the library copies
        props = _props(s)
        ref = props.get("Reference", "")
        if not ref or ref.startswith("#"):
            continue
        x, y, rot = _at(s)
        out["parts"][ref] = {"lib": (_kid(s, "lib_id") or ["", ""])[1], "value": props.get("Value", ""),
                             "footprint": props.get("Footprint", ""), "x": x, "y": y, "rot": rot}
    for kind in ("label", "global_label", "hierarchical_label"):
        for lb in _kids(root, kind):
            if len(lb) > 1:
                out["labels"].add(lb[1])
    for w in _kids(root, "wire"):
        pts = _kid(w, "pts")
        if pts:
            xy = tuple(sorted((round(_num(p[1]), 2), round(_num(p[2]), 2)) for p in pts[1:] if isinstance(p, list) and len(p) >= 3))
            out["wires"].add(xy)
    return out


def schematic_changes(old: str | None, new: str | None, file: str = "") -> list[dict]:
    a, b = sheet_facts(old), sheet_facts(new)
    out = []
    for ref in sorted(set(a["parts"]) | set(b["parts"]), key=_natural):
        p, q = a["parts"].get(ref), b["parts"].get(ref)
        if p is None:
            out.append(_ch("schematic", file, ref, "added", f"{ref} added ({q['value'] or q['lib']})", q["x"], q["y"]))
        elif q is None:
            out.append(_ch("schematic", file, ref, "removed", f"{ref} removed ({p['value'] or p['lib']})", p["x"], p["y"]))
        else:
            if p["value"] != q["value"]:
                out.append(_ch("schematic", file, ref, "value", f"{ref} value {p['value'] or '-'} -> {q['value'] or '-'}", q["x"], q["y"]))
            if p["footprint"] != q["footprint"]:
                out.append(_ch("schematic", file, ref, "footprint", f"{ref} footprint {p['footprint'] or '-'} -> {q['footprint'] or '-'}", q["x"], q["y"]))
            if p["lib"] != q["lib"]:
                out.append(_ch("schematic", file, ref, "symbol", f"{ref} symbol {p['lib']} -> {q['lib']}", q["x"], q["y"]))
            if _dist(p, q) > MOVE_TOL_MM or abs(p["rot"] - q["rot"]) > ROT_TOL_DEG:
                out.append(_ch("schematic", file, ref, "moved", f"{ref} moved on the sheet", q["x"], q["y"]))
    for lb in sorted(b["labels"] - a["labels"]):
        out.append(_ch("schematic", file, lb, "label", f"net label {lb} added"))
    for lb in sorted(a["labels"] - b["labels"]):
        out.append(_ch("schematic", file, lb, "label", f"net label {lb} removed"))
    added, removed = len(b["wires"] - a["wires"]), len(a["wires"] - b["wires"])
    if added or removed:
        out.append(_ch("schematic", file, "wires", "wires", f"wires: {added} added, {removed} removed"))
    return out


def _natural(s: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


# ---------------------------------------------------------------- git

def _git_bytes(root: Path, *args: str) -> bytes | None:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True)
    return r.stdout if r.returncode == 0 else None


def base_files(root: Path, base_ref: str) -> dict[str, bytes]:
    """The base's .kicad_pcb and .kicad_sch files, by file name (src/electrical/, or the older electrical/)."""
    for d in ("src/electrical", "electrical"):
        listing = _git_bytes(root, "ls-tree", "--name-only", base_ref, f"{d}/")
        if listing is None:
            continue
        out = {}
        for p in listing.decode().split("\n"):
            if p.endswith((".kicad_pcb", ".kicad_sch")):
                data = _git_bytes(root, "show", f"{base_ref}:{p}")
                if data is not None:
                    out[Path(p).name] = data
        if out:
            return out
    return {}


def compute(root: Path, base_ref: str, head_dir: Path) -> tuple[list[dict], dict[str, bytes]]:
    """(changes, the base's KiCad files by name). A file only on one side is all added or all removed."""
    base = base_files(root, base_ref)
    head = {f.name: f.read_bytes() for f in sorted(head_dir.glob("*.kicad_*")) if f.suffix in (".kicad_pcb", ".kicad_sch")}
    changes: list[dict] = []
    for name in sorted(set(base) | set(head)):
        if base.get(name) == head.get(name):
            continue
        old = base[name].decode("utf-8", "replace") if name in base else None
        new = head[name].decode("utf-8", "replace") if name in head else None
        fn = board_changes if name.endswith(".kicad_pcb") else schematic_changes
        changes += fn(old, new, name)
    return changes, base
