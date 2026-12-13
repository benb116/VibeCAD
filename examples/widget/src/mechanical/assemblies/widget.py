"""Widget assembly: base, board on its standoffs, lid. ctx.board has its min corner at the origin."""
import params
from build123d import Pos


def build(ctx):
    e = params.enclosure
    off = e.wall_mm + e.clearance_mm
    shapes = {"base": ctx.part("base"), "lid": Pos(0, 0, e.cavity_height_mm) * ctx.part("lid")}
    if ctx.board is not None:
        shapes["board"] = Pos(off, off, e.standoff_height_mm) * ctx.board
    return shapes
