"""Minimal .kicad_pcb reader: outline, mounting holes, tagged connector footprints.

Coordinates are KiCad's (x right, y down), reported relative to the outline's
top-left corner, which is the convention src/system.toml uses.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

_TOK = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


def parse_sexpr(text: str):
    stack: list[list] = [[]]
    for t in _TOK.findall(text):
        if t == "(":
            stack.append([])
        elif t == ")":
            done = stack.pop()
            stack[-1].append(done)
        elif t.startswith('"'):
            stack[-1].append(t[1:-1].replace('\\"', '"').replace("\\\\", "\\"))
        else:
            stack[-1].append(t)
    return stack[0][0]


def _kids(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def _kid(node, name):
    k = _kids(node, name)
    return k[0] if k else None


def _xy(node, name):
    k = _kid(node, name)
    return (float(k[1]), float(k[2])) if k else None


@dataclass
class Hole:
    x: float
    y: float
    d: float


@dataclass
class TaggedFootprint:
    key: str
    ref: str
    x: float
    y: float


@dataclass
class BoardInfo:
    origin: tuple[float, float]
    width: float
    height: float
    thickness: float | None
    holes: list[Hole] = field(default_factory=list)
    tagged: list[TaggedFootprint] = field(default_factory=list)


def arc_extent_points(start, mid, end) -> list[tuple[float, float]]:
    """Start, end and the axis-extreme points the arc through start, mid, end passes (its true bounding box)."""
    (ax, ay), (bx, by), (cx, cy) = start, mid, end
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return [start, mid, end]
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    tau = 2 * math.pi
    a_s, a_m, a_e = (math.atan2(y - uy, x - ux) for x, y in (start, mid, end))
    ccw = (a_m - a_s) % tau < (a_e - a_s) % tau
    pts = [start, end]
    for k in range(4):
        t = k * math.pi / 2
        inside = (t - a_s) % tau <= (a_e - a_s) % tau if ccw else (a_s - t) % tau <= (a_s - a_e) % tau
        if inside:
            pts.append((ux + r * math.cos(t), uy + r * math.sin(t)))
    return pts


def _edge_points(root) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for node in root:
        if not (isinstance(node, list) and node and node[0] in
                ("gr_rect", "gr_line", "gr_arc", "gr_circle", "gr_poly")):
            continue
        layer = _kid(node, "layer")
        if not layer or layer[1] != "Edge.Cuts":
            continue
        kind = node[0]
        if kind in ("gr_rect", "gr_line"):
            pts += [_xy(node, "start"), _xy(node, "end")]
        elif kind == "gr_arc":
            a, m, b = _xy(node, "start"), _xy(node, "mid"), _xy(node, "end")
            pts += arc_extent_points(a, m, b) if a and m and b else [p for p in (a, m, b) if p]
        elif kind == "gr_circle":
            c, e = _xy(node, "center"), _xy(node, "end")
            r = math.dist(c, e)
            pts += [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
        elif kind == "gr_poly":
            pts += [(float(p[1]), float(p[2])) for p in _kids(_kid(node, "pts"), "xy")]
    return [p for p in pts if p]  # ty: ignore[redundant-condition]


def read_board(path: Path) -> BoardInfo:
    root = parse_sexpr(Path(path).read_text())
    pts = _edge_points(root)
    if not pts:
        raise ValueError(f"{path}: no outline on Edge.Cuts")
    x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
    x1, y1 = max(p[0] for p in pts), max(p[1] for p in pts)
    general = _kid(root, "general")
    thick = _kid(general, "thickness") if general else None
    info = BoardInfo((x0, y0), x1 - x0, y1 - y0, float(thick[1]) if thick else None)

    for fp in _kids(root, "footprint"):
        name = fp[1] if len(fp) > 1 and isinstance(fp[1], str) else ""
        at = _kid(fp, "at")
        fx, fy = float(at[1]), float(at[2])
        rot = math.radians(float(at[3])) if len(at) > 3 else 0.0
        props = {p[1]: p[2] for p in _kids(fp, "property") if len(p) > 2}
        ref = props.get("Reference", "?")
        key = props.get("ParamsKey")
        if key:
            info.tagged.append(TaggedFootprint(key, ref, fx - x0, fy - y0))
        if "MountingHole" in name or key == "board.mount_holes":
            for pad in _kids(fp, "pad"):
                if len(pad) > 2 and pad[2] == "np_thru_hole":
                    pat = _xy(pad, "at") or (0.0, 0.0)
                    # KiCad rotates footprint-local coordinates counter-clockwise on screen (y down)
                    px = fx + pat[0] * math.cos(rot) + pat[1] * math.sin(rot)
                    py = fy - pat[0] * math.sin(rot) + pat[1] * math.cos(rot)
                    drill = _kid(pad, "drill")
                    d = float(drill[1]) if drill else 0.0
                    info.holes.append(Hole(px - x0, py - y0, d))
    return info


@dataclass
class Pad:
    number: str
    kind: str  # smd | thru_hole | np_thru_hole | connect
    x: float  # footprint-local, mm
    y: float
    w: float
    h: float


@dataclass
class FootprintPads:
    ref: str
    name: str  # library nickname stripped: "R_0402_1005Metric"
    side: str  # F.Cu | B.Cu
    attrs: set[str]  # the footprint's (attr ...) flags: smd, through_hole, dnp, board_only, exclude_from_bom, ...
    pads: list[Pad]


def read_footprint_pads(path: Path) -> list[FootprintPads]:
    """Every footprint with its pads in footprint-local coordinates (enough for pitch and pad counts)."""
    out: list[FootprintPads] = []
    for fp in _kids(parse_sexpr(Path(path).read_text()), "footprint"):
        name = fp[1] if len(fp) > 1 and isinstance(fp[1], str) else ""
        props = {p[1]: p[2] for p in _kids(fp, "property") if len(p) > 2}
        layer = _kid(fp, "layer")
        attr = _kid(fp, "attr")
        pads = []
        for p in _kids(fp, "pad"):
            if len(p) < 3:
                continue
            at, size = _xy(p, "at") or (0.0, 0.0), _xy(p, "size") or (0.0, 0.0)
            pads.append(Pad(str(p[1]), str(p[2]), at[0], at[1], size[0], size[1]))
        out.append(FootprintPads(props.get("Reference", "?"), name.split(":", 1)[-1], layer[1] if layer and len(layer) > 1 else "F.Cu",
                                 {a for a in (attr[1:] if attr else []) if isinstance(a, str)}, pads))
    return out
