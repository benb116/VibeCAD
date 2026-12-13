"""Minimal .kicad_pcb reader: outline, mounting holes, tagged connector footprints.

Coordinates are KiCad's (x right, y down), reported relative to the outline's
top-left corner, which is the convention src/params/system.toml uses.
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
            pts += [p for p in (_xy(node, "start"), _xy(node, "mid"), _xy(node, "end")) if p]
        elif kind == "gr_circle":
            c, e = _xy(node, "center"), _xy(node, "end")
            r = math.dist(c, e)
            pts += [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
        elif kind == "gr_poly":
            pts += [(float(p[1]), float(p[2])) for p in _kids(_kid(node, "pts"), "xy")]
    return [p for p in pts if p]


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
