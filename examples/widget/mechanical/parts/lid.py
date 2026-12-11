"""Lid: flat plate that closes the base.

Intent: sits on the base walls; a real design would add snap features here (lid.snap_rib).
Driven by: board.*, enclosure.*.
"""
import params
from build123d import Box, Align


def build():
    e, b = params.enclosure, params.board
    w = b.width_mm + 2 * e.clearance_mm + 2 * e.wall_mm
    h = b.height_mm + 2 * e.clearance_mm + 2 * e.wall_mm
    lid = Box(w, h, e.wall_mm, align=(Align.MIN, Align.MIN, Align.MIN))
    lid.label = "lid"
    return lid
