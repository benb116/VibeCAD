"""KiCad board vs src/system.toml: outline, thickness, mounting holes, connector positions."""
from __future__ import annotations

from pathlib import Path

from ..electrical import boardsync
from .. import layout
from ..params import Table
from ..electrical.pcb import read_board
from ..report import Finding

NAME = "kicad-params"
TOL_MM = 0.05


def find_pcb(root: Path) -> Path | None:
    pcbs = sorted((layout.electrical(root)).glob("*.kicad_pcb"))
    return pcbs[0] if pcbs else None


def check(root: Path, params: Table, tol: float = TOL_MM) -> list[Finding]:
    if not (layout.electrical(root)).is_dir():
        return []  # no custom board in this project
    p = params.to_dict()
    board = p.get("board")
    if not board:
        return [Finding(NAME, "src/system.toml has no [board] table", "warning")]
    pcb = find_pcb(root)
    if pcb is None:
        return [Finding(NAME, "no src/electrical/*.kicad_pcb to check")]
    info = read_board(pcb)
    rel = pcb.relative_to(root).as_posix()
    out: list[Finding] = []
    mech = boardsync.source(board) == "mechanical"
    # with "mechanical" the sync owns outline, holes and thickness: compare the whole outline, not just its size
    out += boardsync.check(root)

    def cmp(what, want, got):
        if want is not None and abs(want - got) > tol:
            out.append(Finding(NAME, f"{what}: params say {want} mm, {pcb.name} has {got:.3f} mm", file=rel))

    if not mech:
        cmp("board.width_mm", board.get("width_mm"), info.width)
        cmp("board.height_mm", board.get("height_mm"), info.height)
        if board.get("thickness_mm") is not None and info.thickness is not None:
            cmp("board.thickness_mm", board["thickness_mm"], info.thickness)

    want_holes = None if mech else board.get("mount_holes_mm")
    if want_holes is not None:
        if len(want_holes) != len(info.holes):
            out.append(Finding(NAME, f"board.mount_holes_mm lists {len(want_holes)} holes, board has {len(info.holes)}", file=rel))
        else:
            left = list(info.holes)
            for hx, hy in want_holes:
                best = min(left, key=lambda h: (h.x - hx) ** 2 + (h.y - hy) ** 2, default=None)
                if best is None or abs(best.x - hx) > tol or abs(best.y - hy) > tol:
                    out.append(Finding(NAME, f"no mounting hole at ({hx}, {hy}) mm in {pcb.name}", file=rel))
                else:
                    left.remove(best)
                    d = board.get("mount_hole_d_mm")
                    if d is not None and abs(best.d - d) > tol:
                        out.append(Finding(NAME, f"mounting hole at ({hx}, {hy}): params say {d} mm drill, board has {best.d} mm", file=rel))

    tagged = {t.key: t for t in info.tagged}
    for name, conn in (p.get("connectors") or {}).items():
        key = f"connectors.{name}"
        fp = tagged.get(key)
        if fp is None:
            out.append(Finding(NAME, f"{key}: no footprint with property ParamsKey = \"{key}\" in {pcb.name}", file=rel))
            continue
        edge = conn.get("edge")
        if edge in ("top", "bottom") and "x_mm" in conn:
            cmp(f"{key}.x_mm", conn["x_mm"], fp.x)
        elif edge in ("left", "right") and "y_mm" in conn:
            cmp(f"{key}.y_mm", conn["y_mm"], fp.y)
        for k in ("x_mm", "y_mm"):
            if edge in ("top", "bottom") and k == "y_mm" or edge in ("left", "right") and k == "x_mm":
                continue
            if edge is None and k in conn:
                cmp(f"{key}.{k}", conn[k], fp.x if k == "x_mm" else fp.y)
    return out
