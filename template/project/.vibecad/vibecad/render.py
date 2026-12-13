"""Part and assembly renders (PNG): fixed camera, light and palette so images diff cleanly.

A thin layer over raster.py, a numpy z-buffer renderer: no GPU or display needed.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from . import raster
from .render_common import PALETTE, VIEWS, mesh, view_dir  # noqa: F401


def layers(shapes: dict, colors: dict | None = None, alpha: dict | None = None) -> list[dict]:
    return [{"shape": s, "color": (colors or {}).get(name) or PALETTE[i % len(PALETTE)],
             "alpha": (alpha or {}).get(name, 1.0)} for i, (name, s) in enumerate(sorted(shapes.items()))]


def frame(shapes: dict):
    """(centre, radius) of a sphere that holds all the shapes, to share one view across images."""
    return raster.frame_of([mesh(s) for s in shapes.values()])


def render_array(shapes: dict, view: str = "iso", size_px: int = 700, colors: dict | None = None,
                 alpha: dict | None = None, bounds=None):
    return raster.render(layers(shapes, colors, alpha), view, size_px, bounds)


def render(shapes: dict, path: Path, view: str = "iso", size_px: int = 700, colors: dict | None = None) -> None:
    """shapes: name -> build123d Shape. Writes a PNG."""
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(render_array(shapes, view, size_px, colors)).save(path, optimize=True)
