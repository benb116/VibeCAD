"""Fit and clearance of assembly parts against each other and the board STEP.

src/mechanical/checks/fit.toml:

    [defaults]
    max_interference_mm3 = 0.01

    [[pair]]
    a = "board"
    b = "enclosure"
    contact = true               # must touch, e.g. board seats on standoffs
    [[pair]]
    a = "board"
    b = "lid"
    min_clearance_mm = 0.3
    [[pair]]
    a = "latch"
    b = "base"
    contact = true
    configs = ["closed"]         # only in these configurations of an assembly with CONFIGS; default: all

Pairs not listed must not interfere. Assemblies get the board under the key "board" if they place it.
"""
from __future__ import annotations

import itertools
import tomllib
from pathlib import Path

from .. import layout
from ..report import Finding

NAME = "fit"


def overlap_volume(a, b) -> float:
    """Shared volume in mm3. build123d >= 0.14 returns a ShapeList (no .volume) from intersect()."""
    inter = a.intersect(b)
    if inter is None:
        return 0.0
    return float(sum(s.volume for s in inter.solids()))


def check(root: Path, assemblies: dict) -> list[Finding]:
    cfg_file = layout.mechanical(root) / "checks" / "fit.toml"
    cfg = tomllib.loads(cfg_file.read_text()) if cfg_file.exists() else {}
    max_int = cfg.get("defaults", {}).get("max_interference_mm3", 0.01)
    contact_tol = cfg.get("defaults", {}).get("contact_tolerance_mm", 0.01)
    all_pairs = cfg.get("pair", [])
    out: list[Finding] = []
    for asm, shapes in assemblies.items():
        config = getattr(shapes, "config", None)
        # A pair with `configs` applies only to those configurations; a pair without it applies to all of them.
        pairs = {frozenset((p["a"], p["b"])): p for p in all_pairs if "configs" not in p or config in p["configs"]}
        for k in pairs:
            for n in k:
                if n not in shapes:
                    out.append(Finding(NAME, f"{asm}: fit.toml names {n!r}, which the assembly does not contain", "warning"))
        for a, b in itertools.combinations(sorted(shapes), 2):
            spec = pairs.get(frozenset((a, b)), {})
            try:
                vol = overlap_volume(shapes[a], shapes[b])
            except Exception as e:  # a pair we cannot measure is a finding, never "no overlap"
                out.append(Finding(NAME, f"{asm}: could not measure the overlap of {a} and {b}: {type(e).__name__}: {e}"))
                continue
            if vol > max_int:
                out.append(Finding(NAME, f"{asm}: {a} and {b} interfere by {vol:.3f} mm3"))
                continue
            dist = shapes[a].distance_to(shapes[b])
            if spec.get("contact") and dist > contact_tol:
                out.append(Finding(NAME, f"{asm}: {a} should touch {b} but is {dist:.3f} mm away"))
            mc = spec.get("min_clearance_mm")
            if mc is not None and dist < mc - 1e-9:
                out.append(Finding(NAME, f"{asm}: clearance {a} to {b} is {dist:.3f} mm, need {mc} mm"))
    return out
