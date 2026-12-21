"""Shared by the renderers: named views, the fixed light and tessellation."""
from __future__ import annotations

import numpy as np

LIGHT = np.array([0.4, -0.5, 0.8])
LIGHT = LIGHT / np.linalg.norm(LIGHT)
# name -> (elevation, azimuth) in degrees; the camera looks at the scene from there
VIEWS = {"iso": (24, -58), "iso-back": (24, 122), "top": (90, -90), "front": (0, -90), "right": (0, 0)}
PALETTE = ["#8aa4c8", "#c88a8a", "#8ac89a", "#c8bd8a", "#a98ac8", "#8ac3c8"]


def _leaves(shape) -> list:
    """The shapes that carry colour: the shape itself, or what it was composed of."""
    if shape.color is None and shape.children:
        return [leaf for child in shape.children for leaf in _leaves(child)]
    return [shape]


def colored(shape) -> list[tuple]:
    """[(shape, (r, g, b) or None)]: the colours set on a build123d shape, one entry per solid for a
    compound of differently coloured children."""
    def rgb(s):
        return None if s.color is None else tuple(s.color)[:3]

    if shape.color is None and shape.children:
        # Moving a compound moves its geometry but not its `children`, so take the geometry from the
        # shape's own solids and only the colours (in the same order) from the children.
        colours = [rgb(leaf) for leaf in _leaves(shape) for _ in leaf.solids()]
        solids = shape.solids()
        if len(solids) == len(colours) and any(c is not None for c in colours):
            return list(zip(solids, colours))
    return [(shape, rgb(shape))]


def for_export(shape):
    """The shape to write to STEP. A moved multi-colour compound would lose its colours there, so it is
    composed again from its moved solids; everything else is returned as it is."""
    from build123d import Color, Compound

    pairs = colored(shape)
    if pairs[0][0] is shape:
        return shape
    for solid, colour in pairs:
        if colour is not None:
            solid.color = Color(*colour)
    return Compound(children=[solid for solid, _ in pairs], label=shape.label)


def view_dir(view: str) -> np.ndarray:
    """Unit vector from the scene towards the camera for a named view."""
    elev, azim = (np.radians(a) for a in VIEWS[view])
    return np.array([np.cos(elev) * np.cos(azim), np.cos(elev) * np.sin(azim), np.sin(elev)])


def mesh(shape) -> tuple[np.ndarray, np.ndarray]:
    """(vertices Nx3, triangles Mx3) of a build123d shape; empty arrays for an empty shape."""
    # One explicit tolerance whatever the shape's history: tessellate() reuses a finer mesh left by an STL
    # export on a fresh build, but a shape read back from the STEP cache has none and would get a coarse one.
    from OCP.BRepTools import BRepTools  # ty: ignore[missing-module-member]

    BRepTools.Clean_s(shape.wrapped)
    size = shape.bounding_box().diagonal
    verts, tris = shape.tessellate(min(0.1, max(0.005, size / 2000)), 0.1)
    if not len(tris):
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=int)
    return np.array([(p.X, p.Y, p.Z) for p in verts]), np.array(tris)
