"""A small software renderer: z-buffered flat-shaded triangles with feature edges, in numpy.

Deterministic and headless (no GPU, no OpenGL), so renders are stable enough to diff, and it
handles hidden surfaces and transparent ghosts correctly, which matplotlib's 3D axes do not.
Orthographic cameras from named views; light and palette are fixed.
"""
from __future__ import annotations

import numpy as np

from ..render_common import LIGHT, VIEWS, mesh, view_dir  # noqa: F401

EDGE_ANGLE_DEG = 28.0
BACKGROUND = np.array([255, 255, 255], dtype=float)


def camera(view: str):
    d = view_dir(view)
    up = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.99 else np.array([0.0, 1.0, 0.0])
    right = np.cross(up, d)
    right /= np.linalg.norm(right)
    return d, right, np.cross(d, right)


def frame_of(meshes) -> tuple[np.ndarray, float]:
    pts = [v for v, t in meshes if len(t)]
    pts = np.vstack(pts) if pts else np.zeros((1, 3))
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    return (lo + hi) / 2, float(np.linalg.norm(hi - lo)) / 2 or 1.0


def _feature_edges(v: np.ndarray, t: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """Edges (Kx2x3) that are on a boundary or where adjacent faces turn by more than EDGE_ANGLE_DEG."""
    key = {}
    q = np.round(v, 4)
    idx = {}
    ids = np.array([idx.setdefault(tuple(p), len(idx)) for p in q])
    cosmin = np.cos(np.radians(EDGE_ANGLE_DEG))
    out = []
    for f, tri in enumerate(t):
        for a, b in ((0, 1), (1, 2), (2, 0)):
            i, j = ids[tri[a]], ids[tri[b]]
            key.setdefault((min(i, j), max(i, j)), []).append((f, tri[a], tri[b]))
    for faces in key.values():
        if len(faces) == 1 or (len(faces) == 2 and float(normals[faces[0][0]] @ normals[faces[1][0]]) < cosmin):
            _, a, b = faces[0]
            out.append((v[a], v[b]))
    return np.array(out) if out else np.zeros((0, 2, 3))


def render(layers: list[dict], view: str = "iso", size: int = 700, frame=None, ss: int = 2) -> np.ndarray:
    """layers: dicts with ``shape`` (build123d), ``color`` ('#rrggbb'), optional ``alpha`` (<1: a
    see-through ghost that never hides anything). Returns an RGB uint8 array (size x size)."""
    from matplotlib.colors import to_rgb

    n = size * ss
    meshes = [mesh(L["shape"]) for L in layers]
    centre, radius = frame or frame_of(meshes)
    d, right, up = camera(view)
    scale = n / (1.9 * radius)

    def proj(p: np.ndarray):
        q = p - centre
        return np.stack([q @ right * scale + n / 2, n / 2 - q @ up * scale, q @ d], axis=1)

    color = np.tile(BACKGROUND, (n, n, 1))
    zbuf = np.full((n, n), -np.inf)

    def fill(tris_px, depth_shade, rgb, alpha, write_depth):
        for (p0, p1, p2), shade in zip(tris_px, depth_shade):
            x0, x1 = int(max(min(p0[0], p1[0], p2[0]), 0)), int(min(max(p0[0], p1[0], p2[0]) + 1, n))
            y0, y1 = int(max(min(p0[1], p1[1], p2[1]), 0)), int(min(max(p0[1], p1[1], p2[1]) + 1, n))
            if x1 <= x0 or y1 <= y0:
                continue
            den = (p1[1] - p2[1]) * (p0[0] - p2[0]) + (p2[0] - p1[0]) * (p0[1] - p2[1])
            if abs(den) < 1e-9:
                continue
            xs, ys = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            w0 = ((p1[1] - p2[1]) * (xs - p2[0]) + (p2[0] - p1[0]) * (ys - p2[1])) / den
            w1 = ((p2[1] - p0[1]) * (xs - p2[0]) + (p0[0] - p2[0]) * (ys - p2[1])) / den
            w2 = 1 - w0 - w1
            inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
            if not inside.any():
                continue
            z = w0 * p0[2] + w1 * p1[2] + w2 * p2[2]
            zb = zbuf[y0:y1, x0:x1]
            cb = color[y0:y1, x0:x1]
            ok = inside & (z > zb - 1e-9)
            if alpha < 1.0:
                ok = inside & (z > zb - 1e-9)
                cb[ok] = cb[ok] * (1 - alpha) + rgb * shade * alpha
            else:
                cb[ok] = rgb * shade
                if write_depth:
                    zb[ok] = z[ok]

    prepared = []
    for L, (v, t) in zip(layers, meshes):
        if not len(t):
            continue
        f = v[t]
        nrm = np.cross(f[:, 1] - f[:, 0], f[:, 2] - f[:, 0])
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
        shade = 0.5 + 0.5 * np.abs(nrm @ LIGHT)
        px = proj(v)
        prepared.append((L, v, t, nrm, shade, px))

    # Opaque first (depth tested and written), then edges, then ghosts back to front.
    for L, v, t, nrm, shade, px in prepared:
        if L.get("alpha", 1.0) >= 1.0:
            fill(px[t], shade, np.array(to_rgb(L["color"])) * 255, 1.0, True)
    for L, v, t, nrm, shade, px in prepared:
        if L.get("alpha", 1.0) >= 1.0:
            ink = np.array(to_rgb(L["color"])) * 255 * 0.35
            for a, b in _feature_edges(v, t, nrm):
                pa, pb = proj(a[None])[0], proj(b[None])[0]
                k = int(max(abs(pb[0] - pa[0]), abs(pb[1] - pa[1]))) + 1
                s = np.linspace(0, 1, k)[:, None]
                pts = pa + (pb - pa) * s
                xi, yi = pts[:, 0].astype(int), pts[:, 1].astype(int)
                ok = (xi >= 0) & (xi < n) & (yi >= 0) & (yi < n)
                xi, yi, zi = xi[ok], yi[ok], pts[ok, 2]
                vis = zi >= zbuf[yi, xi] - 0.002 * radius
                for dx in range(ss):
                    for dy in range(ss):
                        xx, yy = np.clip(xi[vis] + dx, 0, n - 1), np.clip(yi[vis] + dy, 0, n - 1)
                        color[yy, xx] = ink
    ghosts = [(L, px, shade, t) for L, v, t, nrm, shade, px in prepared if L.get("alpha", 1.0) < 1.0]
    for L, px, shade, t in ghosts:
        order = np.argsort(px[t][:, :, 2].mean(axis=1))  # far to near
        fill(px[t][order], shade[order], np.array(to_rgb(L["color"])) * 255, L["alpha"], False)

    img = color.reshape(size, ss, size, ss, 3).mean(axis=(1, 3))
    return np.clip(img, 0, 255).astype(np.uint8)
