"""Base: tray that holds the board on four standoffs.

Intent: board drops in from the top, seats on the standoffs, and the lid closes the tray.
Features: base.standoff (x4, positions from board.mount_holes_mm), base.cavity.
Driven by: board.*, enclosure.*.
"""
import params
from build123d import Box, Cylinder, Pos, Align

MIN = (Align.MIN, Align.MIN, Align.MIN)


def build():
    e, b = params.enclosure, params.board
    inner_w, inner_h = b.width_mm + 2 * e.clearance_mm, b.height_mm + 2 * e.clearance_mm
    outer_w, outer_h = inner_w + 2 * e.wall_mm, inner_h + 2 * e.wall_mm
    body = Box(outer_w, outer_h, e.cavity_height_mm, align=MIN)
    body -= Pos(e.wall_mm, e.wall_mm, e.wall_mm) * Box(inner_w, inner_h, e.cavity_height_mm, align=MIN)
    off = e.wall_mm + e.clearance_mm
    for hx, hy in b.mount_holes_mm:
        body += Pos(off + hx, off + hy, e.wall_mm) * Cylinder(
            e.standoff_d_mm / 2, e.standoff_height_mm - e.wall_mm, align=(Align.CENTER, Align.CENTER, Align.MIN))
    body.label = "base"
    return body


def features():
    """Geometry the named features stand for, in the part's frame (the viewer highlights them)."""
    e, b = params.enclosure, params.board
    inner_w, inner_h = b.width_mm + 2 * e.clearance_mm, b.height_mm + 2 * e.clearance_mm
    off = e.wall_mm + e.clearance_mm
    standoffs = [Pos(off + hx, off + hy, e.wall_mm) * Cylinder(
        e.standoff_d_mm / 2, e.standoff_height_mm - e.wall_mm, align=(Align.CENTER, Align.CENTER, Align.MIN))
        for hx, hy in b.mount_holes_mm]
    from build123d import Compound

    return {
        "base.standoff": Compound(children=standoffs),
        "base.cavity": Pos(e.wall_mm, e.wall_mm, e.wall_mm) * Box(inner_w, inner_h, e.cavity_height_mm, align=MIN),
    }
