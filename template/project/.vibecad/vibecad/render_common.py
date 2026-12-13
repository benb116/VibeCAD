"""Shared by the renderers: named views, the fixed light and tessellation."""
from __future__ import annotations

import numpy as np

LIGHT = np.array([0.4, -0.5, 0.8])
LIGHT = LIGHT / np.linalg.norm(LIGHT)
# name -> (elevation, azimuth) in degrees; the camera looks at the scene from there
VIEWS = {"iso": (24, -58), "iso-back": (24, 122), "top": (90, -90), "front": (0, -90), "right": (0, 0)}
PALETTE = ["#8aa4c8", "#c88a8a", "#8ac89a", "#c8bd8a", "#a98ac8", "#8ac3c8"]


def view_dir(view: str) -> np.ndarray:
    """Unit vector from the scene towards the camera for a named view."""
    elev, azim = (np.radians(a) for a in VIEWS[view])
    return np.array([np.cos(elev) * np.cos(azim), np.cos(elev) * np.sin(azim), np.sin(elev)])


def mesh(shape) -> tuple[np.ndarray, np.ndarray]:
    """(vertices Nx3, triangles Mx3) of a build123d shape; empty arrays for an empty shape."""
    verts, tris = shape.tessellate(0.1, 0.3)
    if not len(tris):
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=int)
    return np.array([(p.X, p.Y, p.Z) for p in verts]), np.array(tris)
