"""Can the printed parts be made: the geometry half of `./vibecad check printability`.

`capabilities.check_printability` compares the parameters and part sizes with the print process; this looks at what each
printed part (PROCESS "print") came out as, from build/mechanical/<part>.step and .stl. Rules, by name:

    wall     material is at least `min_wall_mm` thick (sampled, see wallthickness.py; tapers are ignored)
    gap      slots and gaps are at least `min_feature_mm` wide, or they may print closed (warning)
    hole     holes are at least `min_hole_mm`, where the process gives one
    cavity   no sealed cavity, on processes that trap uncured resin or loose powder inside it
    mesh     the STL of a one-piece part is watertight
    solids   the part is one solid (warning)

`wall`, `hole`, `cavity` and `mesh` fail the check. `src/mechanical/checks.toml` (optional):

    [printability]
    severity = "error"                              # "warning": report without failing
    min_wall_mm = 1.2                               # the project's own limit for measured walls (default: the process's)
    sample_spacing_mm = 0.2                         # about one wall sample per spacing^2
    min_area_mm2 = 0.2                              # a smaller thin region is ignored
    protrusion_features = ["lid.screw_boss"]        # named features held to the process's min_protrusion_wall_mm

    [[printability.accepted]]
    part = "lid"                                    # required
    reason = "the rib is a snap hook"               # required
    rule = "wall"                                   # one of the names above; default "wall"
    feature = "snap_rib"                            # optional: only inside this named feature
    box = [[0, 0, 0], [5, 5, 2]]                    # optional: only inside this box (part frame, mm)
    min_mm = 0.5                                    # optional: only down to this thickness, width or diameter

An accepted entry covers only the samples it matches, so a second thin spot elsewhere is still reported.
"""
from __future__ import annotations

import functools
import json
import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import env, layout, mechanical
from . import machinability, wallthickness
from ..report import Finding

NAME = "printability"
RULES = ("wall", "gap", "hole", "cavity", "mesh", "solids")
WARNINGS = ("gap", "solids")
SHOWN = 3  # findings per part and rule; the rest are counted
BOX_PAD = 0.05
SETTINGS = ("severity", "min_wall_mm", "sample_spacing_mm", "min_area_mm2", "protrusion_features", "accepted")
ENTRY = ("part", "reason", "rule", "feature", "box", "min_mm")


@dataclass
class Issue:
    rule: str
    detail: str  # completes "part <name> ..."
    at: tuple[float, float, float] | None = None
    size: float | None = None  # thickness, width or diameter, mm
    feature: str | None = None
    extent: tuple[tuple, tuple] | None = None  # the region's bounding box


@dataclass
class Accept:
    index: int
    part: str
    reason: str
    rule: str
    feature: str | None
    box: tuple[np.ndarray, np.ndarray] | None
    min_mm: float | None
    used: float | None = None  # the smallest size it covered; set (to anything) once it has matched

    def covers(self, size: float | None, feature: str | None, at) -> bool:
        if self.feature and self.feature != feature:
            return False
        if self.box is not None and (at is None or np.any(np.asarray(at) < self.box[0] - BOX_PAD)
                                     or np.any(np.asarray(at) > self.box[1] + BOX_PAD)):
            return False
        return self.min_mm is None or (size is not None and size >= self.min_mm - wallthickness.TOL_MM)

    def mask(self, pts: np.ndarray, sizes: np.ndarray, features: np.ndarray) -> np.ndarray:
        m = np.ones(len(pts), dtype=bool)
        if self.feature:
            m &= features == self.feature
        if self.box is not None:
            m &= np.all((pts >= self.box[0] - BOX_PAD) & (pts <= self.box[1] + BOX_PAD), axis=1)
        if self.min_mm is not None:
            m &= sizes >= self.min_mm - wallthickness.TOL_MM
        return m


def _warn(message: str, file: str | None = None) -> Finding:
    return Finding(NAME, message, "warning", file)


def settings(root: Path) -> tuple[dict, list[Accept], list[Finding]]:
    f = layout.mechanical(root) / "checks.toml"
    rel = "src/mechanical/checks.toml"
    if not f.exists():
        return {}, [], []
    try:
        cfg = tomllib.loads(f.read_text()).get(NAME, {})
    except tomllib.TOMLDecodeError as e:
        return {}, [], [Finding(NAME, f"{rel}: {e}", file=rel)]
    out: list[Finding] = []
    for k in cfg.keys() - set(SETTINGS):
        out.append(_warn(f"{rel}: unknown [printability] key {k!r} (known: {', '.join(SETTINGS)})", rel))
    if cfg.get("severity", "error") not in ("error", "warning"):
        out.append(Finding(NAME, f'{rel}: [printability] severity must be "error" or "warning"', file=rel))
    for k in ("min_wall_mm", "sample_spacing_mm", "min_area_mm2"):
        v = cfg.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0):
            out.append(Finding(NAME, f"{rel}: [printability] {k} must be a number above 0", file=rel))
            cfg.pop(k)
    accepted: list[Accept] = []
    for i, a in enumerate(cfg.get("accepted", [])):
        who = f"accepted entry #{i + 1}" + (f" ({a['part']})" if a.get("part") else "")
        rule = a.get("rule", "wall")
        unknown = a.keys() - set(ENTRY)
        if not a.get("part"):
            out.append(_warn(f"{rel}: {who} has no part", rel))
        elif not a.get("reason"):
            out.append(_warn(f"{rel}: {who} has no reason", rel))
        elif rule not in RULES or unknown:
            out.append(_warn(f"{rel}: {who} has an unknown {'rule ' + repr(rule) if rule not in RULES else 'key ' + repr(min(unknown))}", rel))
        else:
            box = None
            if "box" in a:
                try:
                    corners = np.array(a["box"], dtype=float).reshape(2, 3)
                    box = (corners.min(axis=0), corners.max(axis=0))
                except (ValueError, TypeError):
                    out.append(_warn(f"{rel}: {who}: box must be [[x0, y0, z0], [x1, y1, z1]]", rel))
                    continue
            feature = str(a["feature"]).removeprefix(f"{a['part']}.") if a.get("feature") else None
            accepted.append(Accept(i, a["part"], " ".join(a["reason"].split()), rule, feature, box, a.get("min_mm")))
    return cfg, accepted, out


def _features_of(pts: np.ndarray, boxes: dict) -> np.ndarray:
    """Each point's feature: the smallest feature box that holds it (object array, None outside all)."""
    out = np.full(len(pts), None, dtype=object)
    by_volume = sorted(boxes.items(), key=lambda kv: -float(np.prod(kv[1][1] - kv[1][0] + 2 * BOX_PAD)))
    for name, (lo, hi) in by_volume:  # largest first, so a smaller box wins
        out[np.all((pts >= lo - BOX_PAD) & (pts <= hi + BOX_PAD), axis=1)] = name
    return out


def _small_holes(shape, proc) -> list:
    """The holes under the process's minimum (none where it gives no minimum, or the part is not one piece)."""
    if not proc.min_hole_mm or len(shape.solids()) != 1:
        return []
    return [h for h in machinability.round_features(machinability.Solid(shape)) if h.hole and 2 * h.radius < proc.min_hole_mm - 1e-6]


def _outside_holes(samples, holes: list):
    """The samples that are not on the wall of one of these holes: a small hole is one finding, not also a narrow gap."""
    keep = np.ones(len(samples.pts), dtype=bool)
    for h in holes:
        for face in h.faces:
            rel = samples.pts - np.array(tuple(face.origin))
            axis = np.array(tuple(face.axis))
            along = rel @ axis
            radial = np.linalg.norm(rel - along[:, None] * axis, axis=1)
            keep &= ~((radial <= h.radius + BOX_PAD) & (along >= face.lo - BOX_PAD) & (along <= face.hi + BOX_PAD))
    return wallthickness.Samples(samples.pts[keep], samples.normals[keep], samples.area, samples.spacing)


def _sampled(rule: str, tris, samples, limits: np.ndarray, features_of, accepted: list[Accept], min_area: float) -> list[Issue]:
    """Thin walls (inward) or narrow gaps (outward): accepted samples drop out before they are grouped into regions."""
    t = wallthickness.distances(tris, samples, float(limits.max()) + 0.5, outward=rule == "gap")
    low = np.nonzero(t < limits - wallthickness.TOL_MM)[0]
    if not len(low):
        return []
    boxes = features_of()
    features = _features_of(samples.pts[low], boxes)
    keep = np.ones(len(low), dtype=bool)
    for a in accepted:
        m = a.mask(samples.pts[low], t[low], features) & keep
        if m.any():
            a.used = float(t[low][m].min())
            keep &= ~m
    pts, sizes = samples.pts[low][keep], t[low][keep]
    out = []
    for r in wallthickness.regions(pts, sizes, limits[low][keep], samples.area, min_area):
        what = f"is {r.thickness:.2f} mm thick" if rule == "wall" else f"has a {r.thickness:.2f} mm gap"
        limit = f"below {r.limit:g} mm" if rule == "wall" else f"narrower than {r.limit:g} mm: it may print closed"
        out.append(Issue(rule, f"{what} over {r.area:.1f} mm2, {limit}", r.at, r.thickness, wallthickness.inside(boxes, r.at),
                         (r.lo, r.hi)))
    return out


def _solid_issues(shape, tris: np.ndarray, proc, holes: list) -> list[Issue]:
    """What the exact geometry says: pieces, sealed cavities, small holes."""
    out: list[Issue] = []
    solids = shape.solids()
    if len(solids) != 1:
        out.append(Issue("solids", f"is {len(solids)} separate solids; it prints as that many pieces unless they are fused"))
    elif n := wallthickness.open_edges(tris):
        out.append(Issue("mesh", f"has a mesh that is not watertight ({n} open or shared edges): the bureau's slicer may reject or "
                         "misread it"))
    sealed = [sh for s in solids for sh in s.shells()[1:]] if proc.traps_material else []
    for shell in sealed:
        c = shell.bounding_box().center()
        hole = f" of at least {proc.escape_hole_mm:g} mm" if proc.escape_hole_mm else ""
        out.append(Issue("cavity", f"encloses a sealed cavity that traps resin or powder: add escape holes{hole}", (c.X, c.Y, c.Z)))
    for h in holes:
        out.append(Issue("hole", f"has a {2 * h.radius:.2f} mm hole, smaller than {proc.min_hole_mm:g} mm", h.at, 2 * h.radius))
    return out


def _stale(root: Path, part: Path) -> bool:
    """The built files are from other sources than the ones here now (no stamp: cannot tell, so not stale)."""
    stamp = root / "build" / ".cache" / "mechanical" / f"{part.stem}.json"
    if not stamp.exists():
        return False
    try:
        return json.loads(stamp.read_text()).get("key") != mechanical._key(root, part)
    except (OSError, ValueError):
        return False


def check(root: Path, proc, vendor: str, part_files: list[Path]) -> list[Finding]:
    """The geometry of every printed part against the process's limits."""
    cfg, accepted, out = settings(root)
    severity = "warning" if cfg.get("severity") == "warning" else "error"
    min_wall = float(cfg.get("min_wall_mm", proc.min_wall_mm))
    spacing = float(cfg.get("sample_spacing_mm", wallthickness.SPACING_MM))
    min_area = float(cfg.get("min_area_mm2", wallthickness.MIN_AREA_MM2))
    checked: set[str] = set()
    for f in part_files:
        name, rel = f.stem, f.relative_to(root).as_posix()
        stl, step = (root / "build" / "mechanical" / f"{name}.{ext}" for ext in ("stl", "step"))
        if not stl.exists() and not step.exists():
            if env.reuse_build():  # CI's final job with no mechanical change: the parts were checked when they last changed
                continue
            out.append(_warn(f"part {name} is not built, so its geometry was not checked: run ./vibecad mechanical", rel))
            continue
        if _stale(root, f):
            out.append(_warn(f"part {name} has changed since it was built: run ./vibecad mechanical, this checked the old geometry", rel))
        # built on first use: a part with nothing to report does not pay for its features()
        named = functools.cache(functools.partial(wallthickness.feature_boxes, root, name))
        mine = [a for a in accepted if a.part == name]
        checked.add(name)
        issues: list[Issue] = []
        tris = wallthickness.read_stl(stl) if stl.exists() else np.zeros((0, 3, 3))
        shape = wallthickness.load_step(step) if step.exists() else None
        holes = _small_holes(shape, proc) if shape is not None else []
        if len(tris):
            samples = wallthickness.sample_surface(tris, np.random.default_rng(0), spacing)
            if samples.spacing > spacing * 1.01:
                out.append(_warn(f"part {name} is too large to sample every {spacing:g} mm; sampled every {samples.spacing:.2f} mm", rel))
            limits = np.full(len(samples.pts), min_wall)
            protrusion = proc.min_protrusion_wall_mm
            for feature in (n.split(".", 1)[1] for n in cfg.get("protrusion_features", []) if n.startswith(f"{name}.")):
                if protrusion and feature in named():
                    lo, hi = named()[feature]
                    limits[np.all((samples.pts >= lo - BOX_PAD) & (samples.pts <= hi + BOX_PAD), axis=1)] = max(min_wall, protrusion)
            issues += _sampled("wall", tris, samples, limits, named, [a for a in mine if a.rule == "wall"], min_area)
            open_air = _outside_holes(samples, holes)
            issues += _sampled("gap", tris, open_air, np.full(len(open_air.pts), float(proc.min_feature_mm)), named,
                               [a for a in mine if a.rule == "gap"], min_area)
        if shape is not None:
            for issue in _solid_issues(shape, tris, proc, holes):
                issue.feature = wallthickness.inside(named(), issue.at) if issue.at else None
                hit = next((a for a in mine if a.rule == issue.rule and a.covers(issue.size, issue.feature, issue.at)), None)
                if hit:
                    hit.used = issue.size or 0.0
                else:
                    issues.append(issue)
        for rule in RULES:
            found = [i for i in issues if i.rule == rule]
            level = "warning" if rule in WARNINGS else severity
            for n, issue in enumerate(found[:SHOWN]):
                where = f" at ({', '.join(f'{v:.1f}' for v in issue.at)}) mm" if issue.at else ""
                where += f" in feature {name}.{issue.feature}" if issue.feature else ""
                if issue.extent:
                    lo, hi = issue.extent
                    where += f", box [[{', '.join(f'{v:.1f}' for v in lo)}], [{', '.join(f'{v:.1f}' for v in hi)}]]"
                more = f"; {len(found) - SHOWN} more like it" if n == SHOWN - 1 and len(found) > SHOWN else ""
                out.append(Finding(NAME, f"part {name} {issue.detail}{where}{more} [rule {rule}; {vendor} {proc.name}]", level, rel))
    for a in accepted:
        what = f"{a.part}{'.' + a.feature if a.feature else ''}"
        if a.used is not None:
            down_to = f", down to {a.used:.2f} mm" if a.rule in ("wall", "gap", "hole") else ""
            print(f"printability: accepted {a.rule} in {what}{down_to}: {a.reason}")
        elif a.part in checked or not any(f.stem == a.part for f in part_files):
            out.append(_warn(f"src/mechanical/checks.toml: accepted {a.rule} spot in {what} matched nothing; remove it"))
    return out
