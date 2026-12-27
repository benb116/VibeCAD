"""Mass and cost budgets: `docs/budget.toml` holds the targets and the model, this module checks them.

Mass: each printed or machined part's volume (from its built STEP) x the density of its material x
`fill` (the share of the bounding solid that is material: 1.0 solid, about 0.3 for FDM with sparse
infill), plus listed items (the board, screws, a battery). A part that is not listed is warned about unless
`[mass] exclude` names it (a jig, an alternate version); a line for a part that no longer exists is an error. Cost: the BOM refresh snapshot
(`./vibecad bom-refresh`, parts for `sourcing.build_quantity` builds) plus listed items (board fab,
prints). Both are estimates; the check compares them with the targets, nothing more.
"""
from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from ..config import Config
from ..report import Finding

NAME = "budget"
FILE = "docs/budget.toml"
SNAPSHOT = "build/sourcing/bom-status.json"

# g/cm3, typical values; override or add under [mass.density_g_cm3].
DENSITIES = {"pla": 1.24, "petg": 1.27, "abs": 1.04, "asa": 1.07, "nylon": 1.01, "tpu": 1.21, "resin": 1.10,
             "aluminium": 2.70, "aluminum": 2.70, "steel": 7.85, "stainless": 8.0, "brass": 8.5, "copper": 8.96,
             "titanium": 4.43, "pc": 1.20, "peek": 1.30, "pmma": 1.19, "pom": 1.41}


@dataclass
class Line:
    name: str
    value: float
    note: str = ""


@dataclass
class Budget:
    key: str                    # "mass" | "cost"
    unit: str                   # "g" | "USD"
    target: float | None
    total: float | None         # None: cannot be computed yet (see note)
    lines: list[Line] = field(default_factory=list)
    note: str = ""
    stale: list[str] = field(default_factory=list)      # mass lines naming a part that no longer exists
    unlisted: list[str] = field(default_factory=list)   # parts neither listed nor in [mass] exclude

    @property
    def status(self) -> str:    # pass | fail | unknown
        if self.total is None or self.target is None:
            return "unknown"
        return "pass" if self.total <= self.target + 1e-9 else "fail"

    @property
    def margin(self) -> float | None:
        return None if self.total is None or self.target is None else self.target - self.total


def load_file(root: Path) -> dict:
    f = root / FILE
    return tomllib.loads(f.read_text()) if f.exists() else {}


def part_volumes_mm3(root: Path) -> dict[str, float]:
    """Volumes of the built parts (build/mechanical/<part>.step)."""
    from build123d import import_step

    from .. import mechanical

    out = {}
    for f in mechanical.part_files(root):
        step = root / "build" / "mechanical" / f"{f.stem}.step"
        if step.exists():
            out[f.stem] = float(import_step(str(step)).volume)
    return out


def mass(root: Path, data: dict, volumes: dict[str, float] | None = None) -> Budget:
    sec = data.get("mass", {})
    target = sec.get("target_g")
    if not sec:
        return Budget("mass", "g", None, None, note=f"no [mass] model in {FILE}")
    dens = {**DENSITIES, **{k.lower(): v for k, v in sec.get("density_g_cm3", {}).items()}}
    volumes = part_volumes_mm3(root) if volumes is None else volumes
    from .. import mechanical

    specs = mechanical.part_specs(root)
    lines: list[Line] = []
    notes: list[str] = []
    incomplete = False
    parts = {f.stem for f in mechanical.part_files(root)} | set(volumes)
    stale: list[str] = []
    for p in sec.get("part", []):
        name = p["part"]
        if name not in parts:
            incomplete = True
            stale.append(name)
            notes.append(f"part `{name}` is listed but has no file in src/mechanical/parts/")
            continue
        spec = specs.get(name)
        # a part file's MATERIAL stands in when the budget line has none; "aluminum-6061" weighs as aluminum
        mat = str(p.get("material") or (spec.material if spec else "")).lower()
        if mat not in dens and mat.split("-")[0] in dens:
            mat = mat.split("-")[0]
        if mat not in dens:
            raise ValueError(f"{FILE}: part {name!r}: unknown material {mat!r} (known: {', '.join(sorted(dens))}; add one under [mass.density_g_cm3])")
        if name not in volumes:
            incomplete = True
            notes.append(f"part `{name}` has no built STEP (run `./vibecad mechanical`)")
            continue
        qty, fill = int(p.get("qty", 1)), float(p.get("fill", 1.0))
        g = volumes[name] / 1000.0 * dens[mat] * fill * qty
        lines.append(Line(name if qty == 1 else f"{name} x{qty}", g, f"{mat}, fill {fill:g}"))
    unlisted = sorted(parts - {p["part"] for p in sec.get("part", [])} - set(sec.get("exclude", [])))
    for name in unlisted:
        notes.append(f"part `{name}` is not in {FILE} (not counted)")
    for it in sec.get("item", []):
        qty = int(it.get("qty", 1))
        lines.append(Line(it["name"] if qty == 1 else f"{it['name']} x{qty}", float(it["mass_g"]) * qty, it.get("note", "")))
    return Budget("mass", "g", target, None if incomplete else sum(l.value for l in lines), lines, "; ".join(notes), stale, unlisted)


def cost(root: Path, cfg: Config, data: dict) -> Budget:
    sec = data.get("cost", {})
    target = sec.get("target_usd", cfg.sourcing.cost_target_usd)
    lines: list[Line] = []
    snap = root / SNAPSHOT
    note = ""
    total: float | None = 0.0
    if snap.exists():
        s = json.loads(snap.read_text())
        lines.append(Line(f"BOM parts ({s.get('builds', 1)} build(s))", float(s.get("parts_cost_usd", 0.0)),
                          f"cheapest in-stock offers, refreshed {s.get('date', '?')}"))
    else:
        total, note = None, "no BOM price snapshot (run `./vibecad bom-refresh`)"
    for it in sec.get("item", []):
        qty = int(it.get("qty", 1))
        lines.append(Line(it["name"] if qty == 1 else f"{it['name']} x{qty}", float(it["usd"]) * qty, it.get("note", "")))
    from ..fab import hardware
    for desc, price, qty in hardware.cost_lines(root):
        lines.append(Line(desc if qty == 1 else f"{desc} x{qty}", price * qty, "src/mechanical/purchased/hardware.toml"))
    if total is not None:
        total = sum(l.value for l in lines)
    if target is None and not sec and total is None:
        return Budget("cost", "USD", None, None, note="no cost target (set [cost] target_usd in docs/budget.toml)")
    return Budget("cost", "USD", target, total, lines, note)


def evaluate(root: Path, cfg: Config, volumes: dict[str, float] | None = None) -> dict[str, Budget]:
    data = load_file(root)
    return {"mass": mass(root, data, volumes), "cost": cost(root, cfg, data)}


def check(root: Path, cfg: Config, volumes: dict[str, float] | None = None) -> list[Finding]:
    """Over a target is an error. A budget with a target that cannot be computed yet is a warning."""
    try:
        budgets = evaluate(root, cfg, volumes)
    except ValueError as e:
        return [Finding(NAME, str(e))]
    out: list[Finding] = []
    for b in budgets.values():
        out += [Finding(NAME, f"{FILE} lists part {n!r}, which has no file in src/mechanical/parts/: remove or rename its [[mass.part]]")
                for n in b.stale]
        if b.target is not None and b.unlisted:
            out.append(Finding(NAME, f"{b.key} budget leaves out {', '.join(b.unlisted)}: add a [[mass.part]] for each in {FILE}, "
                               "or name it in [mass] exclude (a jig, an alternate)", "warning"))
        if b.target is None:
            continue
        if b.status == "fail":
            out.append(Finding(NAME, f"{b.key} is {b.total:.1f} {b.unit}, {-(b.margin or 0):.1f} {b.unit} over the {b.target:g} {b.unit} target"))
        elif b.status == "unknown":
            out.append(Finding(NAME, f"{b.key} budget not computed: {b.note}", "warning"))
    return out


def markdown(budgets: dict[str, Budget]) -> list[str]:
    rows = [(k, b) for k, b in budgets.items() if b.target is not None or b.total is not None]
    if not rows:
        return []
    out = [f"<details{' open' if any(b.status == 'fail' for _, b in rows) else ''}><summary>Budgets</summary>", "", "| Budget | Estimate | Target | Margin | |", "| --- | --- | --- | --- | --- |"]
    icon = {"pass": "pass", "fail": "FAIL", "unknown": "not computed"}
    for k, b in rows:
        est = "-" if b.total is None else f"{b.total:.1f} {b.unit}"
        tgt = "-" if b.target is None else f"{b.target:g} {b.unit}"
        mar = "-" if b.margin is None else f"{b.margin:+.1f} {b.unit}"
        out.append(f"| {k} | {est} | {tgt} | {mar} | {icon[b.status]} |")
    for k, b in rows:
        if b.note:
            out.append(f"\n<sub>{k}: {b.note}</sub>")
    out += ["", "</details>", ""]
    return out
