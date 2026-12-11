"""Basic headless renders with matplotlib: fixed camera and lighting so diffs are stable."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # noqa: E402

PALETTE = ["#8aa4c8", "#c88a8a", "#8ac89a", "#c8bd8a", "#a98ac8", "#8ac3c8"]
LIGHT = np.array([0.4, -0.5, 0.8])
LIGHT = LIGHT / np.linalg.norm(LIGHT)
VIEWS = {"iso": (24, -58), "top": (90, -90), "front": (0, -90)}


def render(shapes: dict, path: Path, view: str = "iso", size_px: int = 700) -> None:
    """shapes: name -> build123d Shape. Writes a PNG."""
    elev, azim = VIEWS[view]
    fig = plt.figure(figsize=(size_px / 100, size_px / 100), dpi=100)
    ax = fig.add_subplot(111, projection="3d")
    allpts = []
    for i, (name, shape) in enumerate(sorted(shapes.items())):
        verts, tris = shape.tessellate(0.1, 0.3)
        v = np.array([(p.X, p.Y, p.Z) for p in verts])
        t = np.array(tris)
        if len(t) == 0:
            continue
        faces = v[t]
        n = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        shade = 0.55 + 0.45 * np.abs(n @ LIGHT)
        base = np.array(matplotlib.colors.to_rgb(PALETTE[i % len(PALETTE)]))
        colors = np.clip(base[None, :] * shade[:, None], 0, 1)
        ax.add_collection3d(Poly3DCollection(faces, facecolors=colors, edgecolors="none"))
        allpts.append(v)
    pts = np.vstack(allpts) if allpts else np.zeros((1, 3))
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    c, r = (lo + hi) / 2, float((hi - lo).max()) / 2 or 1.0
    ax.set_xlim(c[0] - r, c[0] + r)
    ax.set_ylim(c[1] - r, c[1] + r)
    ax.set_zlim(c[2] - r, c[2] + r)
    ax.set_box_aspect((1, 1, 1))
    ax.view_init(elev=elev, azim=azim)
    ax.set_axis_off()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=100, facecolor="white", metadata={"Software": None})
    plt.close(fig)
