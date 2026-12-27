"""Hand-solderability: can the engineer's workshop (`[workshop]` in project.toml) assemble every part on the board?

Each footprint on the board is classified from its name, its pad count and its pad pitch, geometry read from
the .kicad_pcb (`pcb.read_footprint_pads`), and the classes are looked up in RULES: what each needs (a heat source,
a magnification, a stencil). A need the workshop does not meet is a warning, one per footprint and class, listing the
references. Not a failure: the engineer may outsource those parts, so accept a finding in `src/electrical/checks.toml`
with a reason (it is then silent, and an entry that matches nothing is reported so it gets removed):

    [[solderability.accepted]]
    class = "qfn"                  # a rule id below (required)
    footprint = "QFN-24"           # optional: regex on the footprint name
    refs = ["U2"]                  # optional: only these references
    reason = "JLCPCB assembles U2"

With `soldering = ["none"]` nothing is soldered by hand and the check has nothing to say. The classes and their
needs are a starting point, not a fab rule: they are what a careful hobbyist can do, and `docs/vendors/` says where to look further.
"""
from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path

from ..electrical import kicad_reports, pcb
from .. import layout
from ..config import Config
from ..report import Finding
from ..sourcing import bom as bom_mod

NAME = "solderability"
HEAT = ("hot-air", "hot-plate", "reflow-oven")
MAGNIFICATION = {"none": 0, "loupe": 1, "microscope": 2}


@dataclass(frozen=True)
class Rule:
    id: str
    what: str  # shown in the finding
    heat: tuple[str, ...] = ()  # the workshop needs one of these in `soldering` (empty: none needed)
    magnification: str = "none"  # at least this
    stencil: bool = False  # paste through a stencil
    hint: str = ""  # what to do instead


RULES: dict[str, Rule] = {r.id: r for r in (
    Rule("01005", "01005 passive", HEAT, "microscope", True, "use 0402 or larger"),
    Rule("0201", "0201 passive", HEAT, "microscope", False, "use 0402 or larger"),
    Rule("0402", "0402 passive", (), "loupe", False, "use 0603 or larger"),
    Rule("bga", "BGA / CSP (balls under the body)", ("hot-plate", "reflow-oven", "hot-air"), "loupe", False, "use a leaded or QFN package, or have the fab assemble it"),
    Rule("qfn", "leadless QFN / DFN / LGA (pads under the body)", HEAT, "loupe", False, "use a leaded package (SOIC, TSSOP, LQFP), or have the fab assemble it"),
    Rule("bottom-pad", "exposed pad under the body", HEAT, "none", False, "use a package without an exposed pad, or have the fab assemble it"),
    Rule("pitch-0.4", "pitch below 0.5 mm", (), "microscope", False, "use a 0.5 mm or coarser package"),
    Rule("pitch-0.5", "pitch 0.5 to 0.65 mm", (), "loupe", False, "use a 0.8 mm or coarser package for hand soldering"),
)}

_PASSIVE = re.compile(r"(?<![0-9])(01005|0201|0402)(?![0-9])")
_LEADLESS = re.compile(r"(?<![A-Za-z])(V|W|U|T|X2)?(QFN|DFN|SON|LGA|MLF|MLP|UDFN|WDFN|UFQFPN)(?![A-Za-z])", re.I)
_BGA = re.compile(r"(?<![A-Za-z])(BGA|UFBGA|LFBGA|TFBGA|WLCSP|CSP|DSBGA|FCBGA)(?![A-Za-z])", re.I)
_BGA_PAD = re.compile(r"^[A-Z]{1,2}[0-9]{1,2}$")


@dataclass
class Part:
    ref: str
    name: str
    classes: list[str] = field(default_factory=list)
    pitch: float | None = None
    pads: int = 0


def pitch_of(pads: list[pcb.Pad]) -> float | None:
    """The smallest centre-to-centre distance between pads (None for fewer than four: a 2 or 3 pad part has no 'pitch')."""
    if len(pads) < 4:
        return None
    return min(math.dist((a.x, a.y), (b.x, b.y)) for i, a in enumerate(pads) for b in pads[i + 1:])


def exposed_pad(pads: list[pcb.Pad]) -> pcb.Pad | None:
    """A big SMD pad near the middle of the others, at least four times the median area (a QFN thermal pad; not an SOT-223 tab, which is at an edge)."""
    if len(pads) < 5:
        return None
    area = [p.w * p.h for p in pads]
    xs, ys = [p.x for p in pads], [p.y for p in pads]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    for p, a in zip(pads, area):
        others = [b for q, b in zip(pads, area) if q is not p]
        if a >= 4 * statistics.median(others) and math.dist((p.x, p.y), (cx, cy)) <= 0.2 * span:
            return p
    return None


def classify(name: str, pads: list[pcb.Pad]) -> tuple[list[str], float | None]:
    """The rule ids that apply to one footprint, and its pad pitch."""
    smd = [p for p in pads if p.kind == "smd"]
    classes: list[str] = []
    m = _PASSIVE.search(name)
    if m and len(pads) <= 3:
        classes.append(m.group(1))
    bga = bool(_BGA.search(name)) or (len(smd) >= 8 and all(_BGA_PAD.match(p.number) for p in smd))
    ep = exposed_pad(smd) if smd else None
    if bga:
        classes.append("bga")
    elif _LEADLESS.search(name):
        classes.append("qfn")
    elif ep is not None:
        classes.append("bottom-pad")
    signal = [p for p in smd if p is not ep]
    pitch = pitch_of(signal)
    if pitch is not None and not m:
        if pitch < 0.5 - 1e-6:
            classes.append("pitch-0.4")
        elif pitch < 0.65 - 1e-6:
            classes.append("pitch-0.5")
    return classes, pitch


def unmet(rule: Rule, cfg: Config) -> list[str]:
    """What the workshop lacks for this rule, in words (empty: it can do it)."""
    w = cfg.workshop
    out = []
    if rule.heat and not any(h in w.soldering for h in rule.heat):
        out.append("one of " + "/".join(rule.heat))
    if MAGNIFICATION[w.magnification] < MAGNIFICATION[rule.magnification]:
        out.append(f"a {rule.magnification}")
    if rule.stencil and not w.stencil:
        out.append("a stencil")
    return out


def _bom_refs(root: Path) -> set[str] | None:
    rows = bom_mod.read_bom(root)
    if not rows:
        return None
    refs: set[str] = set()
    for r in rows:
        refs |= {x.strip() for x in re.split(r"[,\s]+", r.get("Refs") or r.get("Reference") or "") if x.strip()}
    return refs


def parts(root: Path) -> list[Part]:
    """Every part on the board (only the BOM's references when a BOM exists) with the classes that apply."""
    pcbs = sorted(layout.electrical(root).glob("*.kicad_pcb"))
    if not pcbs:
        return []
    wanted = _bom_refs(root)
    out = []
    for fp in pcb.read_footprint_pads(pcbs[0]):
        if "exclude_from_bom" in fp.attrs or "board_only" in fp.attrs or "dnp" in fp.attrs:
            continue
        if wanted is not None and fp.ref not in wanted:
            continue
        classes, pitch = classify(fp.name, fp.pads)
        out.append(Part(fp.ref, fp.name, classes, pitch, len(fp.pads)))
    return out


def check(root: Path, cfg: Config) -> list[Finding]:
    """Warnings for parts the `[workshop]` cannot assemble; entries of `[[solderability.accepted]]` in checks.toml silence them."""
    if "none" in cfg.workshop.soldering:
        return []
    accepted = kicad_reports.load_accepted(root, NAME)
    out: list[Finding] = []
    for i, a in enumerate(accepted):
        if not a.get("reason"):
            out.append(Finding(NAME, f"accepted finding #{i + 1} ({a.get('class')}) has no reason"))
        if a.get("class") not in RULES:
            out.append(Finding(NAME, f"accepted finding #{i + 1} has class {a.get('class')!r}; use one of {', '.join(RULES)}"))
    used = [0] * len(accepted)
    groups: dict[tuple[str, str], list[str]] = {}
    for p in parts(root):
        for c in p.classes:
            if unmet(RULES[c], cfg):
                groups.setdefault((p.name, c), []).append(p.ref)
    for (name, c), refs in sorted(groups.items()):
        left = []
        for ref in refs:
            hit = next((i for i, a in enumerate(accepted) if a.get("class") == c and (not a.get("footprint") or re.search(a["footprint"], name))
                        and (not a.get("refs") or ref in a["refs"])), None)
            if hit is None:
                left.append(ref)
            else:
                used[hit] += 1
        if left:
            r = RULES[c]
            out.append(Finding(NAME, f"{', '.join(sorted(left))} ({name}): {r.what}; the workshop lacks {' and '.join(unmet(r, cfg))}. "
                               f"{r.hint.capitalize()}, extend `[workshop]` in project.toml, or accept it in src/electrical/checks.toml with a reason", "warning"))
    for i, n in enumerate(used):
        if n == 0 and accepted[i].get("class") in RULES:
            out.append(Finding(NAME, f"accepted finding {accepted[i]['class']!r} matched nothing; remove it", "warning"))
    return out
