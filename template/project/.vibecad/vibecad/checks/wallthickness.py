"""Distances through and between the faces of a built part, measured on its mesh (`build/mechanical/<part>.stl`).

Sample points spread evenly over the surface, cast a ray from each along the normal (inward: how thick the material
is; outward: how wide the gap is) and take the distance to the face it meets. The distance counts only where that face
is roughly parallel to the one the ray left: where the two meet at an angle (a chamfer, a countersink lip, the edge of a
rib) the material tapers to an edge and is not a thin wall. Places under the limit are grouped into regions, and a
region counts only when it covers at least `min_area_mm2`. Sampling can still miss a spot smaller than the spacing.

Rays are cast with Embree (the `embreex` package); where it has no build for the platform, a slower numpy ray cast
gives the same answers. `printability.py` and `machinability.py` turn regions into findings.
"""
from __future__ import annotations

import functools
import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

SPACING_MM = 0.2  # one sample per spacing^2 of surface
MIN_AREA_MM2 = 0.2
MAX_SAMPLES = 4_000_000  # a huge part is sampled more coarsely than asked rather than running out of memory
PARALLEL_COS = 0.9  # the far face within about 25 degrees of opposite the near one
TOL_MM = 0.02  # a wall drawn at exactly the limit, tessellated, must not read as under it
EPS = 1e-3  # rays start this far off the surface
CHUNK = 64


@dataclass
class Region:
    thickness: float  # smallest distance in the region, mm
    at: tuple[float, float, float]  # where, in the part's frame
    area: float  # mm2 of surface under the limit
    limit: float
    feature: str | None = None
    lo: tuple[float, float, float] = (0.0, 0.0, 0.0)  # bounding box of the region's samples
    hi: tuple[float, float, float] = (0.0, 0.0, 0.0)


@dataclass
class Samples:
    pts: np.ndarray  # (S, 3)
    normals: np.ndarray  # (S, 3), outward
    area: float  # mm2 of surface each stands for
    spacing: float  # mm, after the MAX_SAMPLES cap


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


def open_edges(tris: np.ndarray) -> int:
    """Edges not shared by exactly two triangles: 0 for a watertight, manifold mesh."""
    if not len(tris):
        return 0
    _, inv = np.unique(np.round(tris.reshape(-1, 3), 4), axis=0, return_inverse=True)
    f = inv.reshape(-1, 3)
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]  # slivers collapsed by the rounding
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    _, count = np.unique(e[:, 0].astype(np.int64) * (int(inv.max()) + 1) + e[:, 1], return_counts=True)
    return int((count != 2).sum())


def _normals(tris: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(unit normals from the winding, areas); zero-area triangles get a zero normal."""
    cross = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    length = np.linalg.norm(cross, axis=1)
    return cross / np.where(length > 0, length, 1.0)[:, None], length / 2


def sample_surface(tris: np.ndarray, rng: np.random.Generator, spacing: float = SPACING_MM,
                   max_samples: int = MAX_SAMPLES) -> Samples:
    """Points spread over the surface, about one per spacing^2: every part of it gets its share (not left to chance)."""
    normals, areas = _normals(tris)
    areas = np.where(areas > 1e-12, areas, 0.0)
    total = areas.sum()
    if total / spacing**2 > max_samples:
        spacing = float(np.sqrt(total / max_samples))
    # systematic sampling along the running area: a triangle smaller than spacing^2 is picked in proportion to its size
    per = spacing**2
    marks = np.arange(rng.random() * per, total, per)
    idx = np.searchsorted(np.cumsum(areas), marks, side="right").clip(max=len(tris) - 1)
    u, v = rng.random(len(idx)), rng.random(len(idx))
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    v0 = tris[idx, 0]
    pts = v0 + u[:, None] * (tris[idx, 1] - v0) + v[:, None] * (tris[idx, 2] - v0)
    return Samples(pts, normals[idx], per, spacing)


def _cast_numpy(tris: np.ndarray, origins: np.ndarray, dirs: np.ndarray, max_dist: float):
    """(distance, triangle) of each ray's first hit within max_dist; (inf, -1) where there is none.
    Chunks of nearby rays are tested only against the triangles near them."""
    v0 = tris[:, 0]
    e1, e2 = tris[:, 1] - v0, tris[:, 2] - v0
    lo_t, hi_t = tris.min(axis=1), tris.max(axis=1)
    dist = np.full(len(origins), np.inf)
    hit_id = np.full(len(origins), -1)
    cells = np.floor(origins / (max_dist * 4)).astype(np.int64)
    order = np.lexsort(cells.T[::-1])
    for s in range(0, len(origins), CHUNK):
        ix = order[s:s + CHUNK]
        o, d = origins[ix], dirs[ix]
        end = o + d * max_dist
        sel = np.nonzero(np.all((hi_t >= np.minimum(o, end).min(axis=0)) & (lo_t <= np.maximum(o, end).max(axis=0)), axis=1))[0]
        if not len(sel):
            continue
        # Moller-Trumbore, rays x triangles
        p = np.cross(d[:, None, :], e2[sel][None, :, :])
        det = np.einsum("tk,stk->st", e1[sel], p)
        with np.errstate(divide="ignore", invalid="ignore"):
            inv = 1.0 / det
            t_vec = o[:, None, :] - v0[sel][None, :, :]
            u = np.einsum("stk,stk->st", t_vec, p) * inv
            q = np.cross(t_vec, e1[sel][None, :, :])
            v = np.einsum("sk,stk->st", d, q) * inv
            t = np.einsum("tk,stk->st", e2[sel], q) * inv
            hit = (np.abs(det) > 1e-12) & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 0) & (t <= max_dist)
        t = np.where(hit, t, np.inf)
        best = t.argmin(axis=1)
        near = t[np.arange(len(ix)), best]
        dist[ix] = near
        hit_id[ix] = np.where(np.isfinite(near), sel[best], -1)
    return dist, hit_id


def cast(tris: np.ndarray, origins: np.ndarray, dirs: np.ndarray, max_dist: float):
    """(distance, triangle) of each ray's first hit within max_dist; (inf, -1) where there is none."""
    try:
        from embreex import mesh_construction, rtcore_scene
    except ImportError:
        return _cast_numpy(tris, origins, dirs, max_dist)
    # Embree works in single precision: centre the part so that its coordinates keep their digits
    centre = (tris.reshape(-1, 3).min(axis=0) + tris.reshape(-1, 3).max(axis=0)) / 2
    scene = rtcore_scene.EmbreeScene()
    mesh_construction.TriangleMesh(scene, np.ascontiguousarray(tris - centre, dtype=np.float32))
    res = scene.run(np.ascontiguousarray(origins - centre, dtype=np.float32), np.ascontiguousarray(dirs, dtype=np.float32),
                    dists=np.full(len(origins), max_dist, dtype=np.float32), output=1)
    hit = res["primID"] >= 0
    return np.where(hit, res["tfar"], np.inf), np.where(hit, res["primID"], -1)


def distances(tris: np.ndarray, samples: Samples, max_dist: float, outward: bool = False) -> np.ndarray:
    """Per sample, the distance through the material (`outward`: across the open space) to a roughly parallel face,
    inf where there is none within max_dist."""
    if not len(samples.pts):
        return np.zeros(0)
    d = samples.normals if outward else -samples.normals
    t, tri = cast(tris, samples.pts + d * EPS, d, max_dist)
    normals, _ = _normals(tris)
    # the face met must face the other way from the one left: its outward normal opposes it
    facing = np.einsum("ij,ij->i", normals[tri], samples.normals) < -PARALLEL_COS
    # a "wall" thinner than the tolerance is two bodies of a multi-part print touching, not material
    return np.where((tri >= 0) & facing & (t + EPS > TOL_MM), t + EPS, np.inf)


def regions(pts: np.ndarray, t: np.ndarray, limits: np.ndarray, sample_area: float, min_area: float) -> list[Region]:
    """Connected groups of points under their limit whose summed area reaches min_area, smallest distance first."""
    thin = np.nonzero(t < limits - TOL_MM)[0]
    if not len(thin):
        return []
    size = 3.0 * np.sqrt(sample_area)  # neighbours at about the sample spacing join one region
    cells, cell_of = np.unique(np.floor(pts[thin] / size).astype(np.int64), axis=0, return_inverse=True)
    cell_of = cell_of.reshape(-1)
    index = {tuple(c): i for i, c in enumerate(cells.tolist())}
    group = np.full(len(cells), -1)
    near = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
    n_groups = 0
    for start in index.values():
        if group[start] >= 0:
            continue
        group[start] = n_groups
        stack = [start]
        while stack:
            x, y, z = cells[stack.pop()].tolist()
            for dx, dy, dz in near:
                j = index.get((x + dx, y + dy, z + dz))
                if j is not None and group[j] < 0:
                    group[j] = n_groups
                    stack.append(j)
        n_groups += 1
    member = group[cell_of]
    order = np.argsort(member, kind="stable")
    out: list[Region] = []
    for part in np.split(order, np.cumsum(np.bincount(member, minlength=n_groups))[:-1]):
        ix = thin[part]
        area = len(ix) * sample_area
        if area < min_area - 1e-9:
            continue
        m = ix[t[ix].argmin()]
        out.append(Region(float(t[m]), _point(pts[m]), area, float(limits[m]), lo=_point(pts[ix].min(axis=0)),
                          hi=_point(pts[ix].max(axis=0))))
    return sorted(out, key=lambda r: r.thickness)


def _point(p) -> tuple[float, float, float]:
    return float(p[0]), float(p[1]), float(p[2])


def feature_boxes(root: Path, part: str) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Bounding boxes of one part's named features (empty when they cannot be built). Building them runs the part's
    features(), which can take seconds, so the boxes are kept in build/.cache until the part's inputs change."""
    try:
        from .. import mechanical

        source = next((f for f in mechanical.part_files(root) if f.stem == part), None)
        if source is None:
            return {}
        key = mechanical._key(root, source)
        cache = root / "build" / ".cache" / "mechanical" / "features" / f"{part}.json"
        saved: dict[str, Any] = json.loads(cache.read_text()) if cache.exists() else {}
        if saved.get("key") != key:
            named = mechanical.load_features(root, log=lambda *_: None, only=part).get(part, {})
            boxes = {}
            for k, shape in named.items():
                bb = shape.bounding_box()
                boxes[k.removeprefix(f"{part}.")] = [[bb.min.X, bb.min.Y, bb.min.Z], [bb.max.X, bb.max.Y, bb.max.Z]]
            saved = {"key": key, "boxes": boxes}
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(saved))
        return {k: (np.array(lo), np.array(hi)) for k, (lo, hi) in saved["boxes"].items()}
    except Exception:
        return {}


def inside(boxes: dict, point, pad: float = 0.05) -> str | None:
    """The smallest feature box holding the point."""
    best, vol = None, None
    p = np.asarray(point)
    for k, (lo, hi) in boxes.items():
        if np.all(p >= lo - pad) and np.all(p <= hi + pad):
            v = float(np.prod(hi - lo + 2 * pad))
            if vol is None or v < vol:
                best, vol = k, v
    return best


def load_step(path: Path):
    """A built part's exact geometry, read once per version of the file."""
    stat = path.stat()
    return _load_step(str(path), stat.st_mtime_ns, stat.st_size)


@functools.lru_cache(maxsize=None)
def _load_step(path: str, mtime_ns: int, size: int):
    from build123d import import_step

    return import_step(path)


def measure(tris: np.ndarray, min_wall: float, spacing: float = SPACING_MM, min_area: float = MIN_AREA_MM2) -> list[Region]:
    """The thin regions of one mesh against one wall limit, thinnest first."""
    if not len(tris):
        return []
    samples = sample_surface(tris, np.random.default_rng(0), spacing)
    t = distances(tris, samples, min_wall + 0.5)
    return regions(samples.pts, t, np.full(len(samples.pts), min_wall), samples.area, min_area)
