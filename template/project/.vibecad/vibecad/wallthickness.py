"""Measured wall thickness of the built parts, for `./vibecad check printability`.

The `*wall_mm` parameters say what was asked for; this looks at what the geometry came out as. Per part
(`build/mechanical/<part>.stl`): sample points over the surface, cast a ray inward along the normal and take the
distance to the opposite face. Places thinner than the print process's `min_wall_mm` are grouped into regions, and a
region counts only when it covers at least `min_area_mm2` (default 1 mm2): material that tapers off at a sharp edge or a
chamfer is thin by definition and would otherwise flag every part. Sampling can miss a spot or flag a harmless one, so
findings are warnings.

`src/mechanical/checks.toml` (optional):

    [printability]
    min_area_mm2 = 1.0                              # a region smaller than this is a taper, not a wall
    protrusion_features = ["lid.screw_boss"]        # named features held to the process's min_protrusion_wall_mm

    [[printability.accepted]]
    part = "lid"                                    # required
    feature = "snap_rib"                            # optional; without it, any thin place of the part
    reason = "the rib is a snap hook; it flexes by design"
"""
from __future__ import annotations

import struct
import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import layout
from .report import Finding

NAME = "printability"
MAX_SAMPLES = 20000
CHUNK = 64


@dataclass
class Region:
    thickness: float  # thinnest distance in the region, mm
    at: tuple[float, float, float]  # where, in the part's frame
    area: float  # mm2 of surface under the limit
    limit: float
    feature: str | None = None


def read_stl(path: Path) -> np.ndarray:
    """Triangles (N, 3, 3) from a binary or ASCII STL."""
    data = path.read_bytes()
    if len(data) >= 84 and 84 + struct.unpack("<I", data[80:84])[0] * 50 == len(data):
        n = struct.unpack("<I", data[80:84])[0]
        rec = np.frombuffer(data[84:], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), count=n)
        return rec["v"].astype(float)
    verts = [[float(x) for x in line.split()[1:4]] for line in data.decode("ascii", "replace").splitlines()
             if line.strip().startswith("vertex")]
    return np.array(verts, dtype=float).reshape(-1, 3, 3)


def sample_surface(tris: np.ndarray, rng: np.random.Generator, max_samples: int = MAX_SAMPLES):
    """(points, outward unit normals, area per sample) spread over the surface, about one per 0.25 mm2."""
    e1, e2 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    cross = np.cross(e1, e2)
    areas = np.linalg.norm(cross, axis=1) / 2
    ok = areas > 1e-12
    tris, e1, e2, cross, areas = tris[ok], e1[ok], e2[ok], cross[ok], areas[ok]
    total = areas.sum()
    n = int(min(max_samples, max(2000, total / 0.25)))
    idx = rng.choice(len(areas), size=n, p=areas / total)
    u, v = rng.random(n), rng.random(n)
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    pts = tris[idx, 0] + u[:, None] * e1[idx] + v[:, None] * e2[idx]
    normals = cross[idx] / np.linalg.norm(cross[idx], axis=1)[:, None]
    return pts, normals, total / n


def thickness(tris: np.ndarray, pts: np.ndarray, normals: np.ndarray, eps: float = 1e-3,
              max_dist: float | None = None) -> np.ndarray:
    """Distance from each point, along the inward normal, to the next face (inf where nothing is hit).

    With `max_dist`, rays stop there (a farther hit reads as inf) and each chunk of samples is tested only against the
    triangles near it, so the cost no longer grows with samples x triangles of the whole part."""
    v0 = tris[:, 0]
    e1, e2 = tris[:, 1] - v0, tris[:, 2] - v0
    out = np.full(len(pts), np.inf)
    if max_dist is None:
        order, lo_t, hi_t = np.arange(len(pts)), None, None
    else:
        # chunks of nearby samples, so a chunk's box (grown by max_dist) holds few triangles
        cells = np.floor(pts / (max_dist * 4)).astype(np.int64)
        order = np.lexsort(cells.T[::-1])
        lo_t, hi_t = tris.min(axis=1), tris.max(axis=1)
    for s in range(0, len(pts), CHUNK):
        ix = order[s:s + CHUNK]
        sel = slice(None)
        if max_dist is not None:
            lo = pts[ix].min(axis=0) - max_dist - eps
            hi = pts[ix].max(axis=0) + max_dist + eps
            sel = np.all((hi_t >= lo) & (lo_t <= hi), axis=1)
            if not sel.any():
                continue
        o = pts[ix] - normals[ix] * eps  # start just inside the solid
        d = -normals[ix]
        # Moller-Trumbore, samples x triangles
        p = np.cross(d[:, None, :], e2[sel][None, :, :])
        det = np.einsum("tk,stk->st", e1[sel], p)
        with np.errstate(divide="ignore", invalid="ignore"):
            inv = 1.0 / det
            t_vec = o[:, None, :] - v0[sel][None, :, :]
            u = np.einsum("stk,stk->st", t_vec, p) * inv
            q = np.cross(t_vec, e1[sel][None, :, :])
            v = np.einsum("sk,stk->st", d, q) * inv
            t = np.einsum("tk,stk->st", e2[sel], q) * inv
            hit = (np.abs(det) > 1e-12) & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > eps)
            if max_dist is not None:
                hit &= t <= max_dist
        out[ix] = np.where(hit, t, np.inf).min(axis=1) + eps
    return out


def regions(pts: np.ndarray, t: np.ndarray, limits: np.ndarray, sample_area: float, min_area: float) -> list[Region]:
    """Connected groups of points thinner than their limit whose summed area reaches min_area, thinnest first."""
    thin = np.nonzero(t < limits)[0]
    if not len(thin):
        return []
    cell = 3.0 * np.sqrt(sample_area)  # neighbours at about the sample spacing join one region
    keys = {i: tuple(np.floor(pts[i] / cell).astype(int)) for i in thin}
    grid: dict[tuple, list[int]] = {}
    for i, k in keys.items():
        grid.setdefault(k, []).append(i)
    seen: set[tuple] = set()
    out: list[Region] = []
    for start in grid:
        if start in seen:
            continue
        stack, members = [start], []
        seen.add(start)
        while stack:
            k = stack.pop()
            members += grid[k]
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        nk = (k[0] + dx, k[1] + dy, k[2] + dz)
                        if nk in grid and nk not in seen:
                            seen.add(nk)
                            stack.append(nk)
        area = len(members) * sample_area
        if area >= min_area:
            m = min(members, key=lambda i: t[i])
            out.append(Region(float(t[m]), (float(pts[m][0]), float(pts[m][1]), float(pts[m][2])), area, float(limits[m])))
    return sorted(out, key=lambda r: r.thickness)


def _settings(root: Path) -> dict:
    f = layout.mechanical(root) / "checks.toml"
    return tomllib.loads(f.read_text()).get(NAME, {}) if f.exists() else {}


def _boxes(root: Path, part: str) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Bounding boxes of a part's named features (empty when they cannot be built)."""
    try:
        from . import mechanical

        feats = mechanical.load_features(root, log=lambda *_: None).get(part, {})
        out = {}
        for k, shape in feats.items():
            bb = shape.bounding_box()
            out[k.removeprefix(f"{part}.")] = (np.array([bb.min.X, bb.min.Y, bb.min.Z]), np.array([bb.max.X, bb.max.Y, bb.max.Z]))
        return out
    except Exception:
        return {}


def _inside(boxes: dict, point, pad: float = 0.05) -> str | None:
    """The smallest feature box holding the point."""
    best, vol = None, None
    p = np.asarray(point)
    for k, (lo, hi) in boxes.items():
        if np.all(p >= lo - pad) and np.all(p <= hi + pad):
            v = float(np.prod(hi - lo + 2 * pad))
            if vol is None or v < vol:
                best, vol = k, v
    return best


def measure(root: Path, part: str, stl: Path, min_wall: float, protrusion_wall: float | None, cfg: dict) -> list[Region]:
    tris = read_stl(stl)
    if not len(tris):
        return []
    rng = np.random.default_rng(0)
    pts, normals, sample_area = sample_surface(tris, rng)
    limits = np.full(len(pts), min_wall)
    boxes: dict = {}
    prot = {n.split(".", 1)[-1] for n in cfg.get("protrusion_features", []) if n.split(".", 1)[0] == part}
    if protrusion_wall and prot:
        boxes = _boxes(root, part)
        for name in prot & boxes.keys():
            lo, hi = boxes[name]
            limits[np.all((pts >= lo - 0.05) & (pts <= hi + 0.05), axis=1)] = max(min_wall, protrusion_wall)
    # only places thinner than their limit matter, so a ray need not travel farther than the largest limit
    t = thickness(tris, pts, normals, max_dist=float(limits.max()) + 0.5)
    found = regions(pts, t, limits, sample_area, float(cfg.get("min_area_mm2", 1.0)))
    if found and not boxes:
        boxes = _boxes(root, part)
    for r in found:
        r.feature = _inside(boxes, r.at)
    return found


def check(root: Path, proc, vendor: str, part_files: list[Path]) -> list[Finding]:
    """One warning per part with a thin region (the thinnest, naming how many others there are)."""
    cfg = _settings(root)
    accepted = cfg.get("accepted", [])
    out: list[Finding] = []
    for i, a in enumerate(accepted):
        if not a.get("part"):
            out.append(Finding(NAME, f"src/mechanical/checks.toml: accepted thin spot #{i + 1} has no part", "warning"))
        elif not a.get("reason"):
            out.append(Finding(NAME, f"src/mechanical/checks.toml: accepted thin spot #{i + 1} ({a['part']}) has no reason", "warning"))
    used = [0] * len(accepted)
    protrusion = getattr(proc, "min_protrusion_wall_mm", None)
    for f in part_files:
        stl = root / "build" / "mechanical" / f"{f.stem}.stl"
        if not stl.exists():
            continue
        rel = f.relative_to(root).as_posix()
        remaining = []
        for r in measure(root, f.stem, stl, proc.min_wall_mm, protrusion, cfg):
            hit = next((i for i, a in enumerate(accepted) if a.get("part") == f.stem and a.get("reason")
                        and (not a.get("feature") or a["feature"] == r.feature)), None)
            if hit is None:
                remaining.append(r)
            else:
                used[hit] += 1
        if remaining:
            r = remaining[0]
            where = f"({r.at[0]:.1f}, {r.at[1]:.1f}, {r.at[2]:.1f}) mm" + (f" in feature {f.stem}.{r.feature}" if r.feature else "")
            more = f"; {len(remaining) - 1} more thin region(s)" if len(remaining) > 1 else ""
            out.append(Finding(NAME, f"part {f.stem} is {r.thickness:.2f} mm thick at {where} over {r.area:.1f} mm2, below {vendor}'s "
                               f"{proc.name} limit of {r.limit:g} mm{more} (sampled; accept a known spot in src/mechanical/checks.toml)",
                               "warning", rel))
    for i, a in enumerate(accepted):
        if a.get("part") and not used[i] and a.get("reason"):
            out.append(Finding(NAME, f"src/mechanical/checks.toml: accepted thin spot in {a['part']}"
                               f"{'.' + a['feature'] if a.get('feature') else ''} matched nothing; remove it", "warning"))
    return out
