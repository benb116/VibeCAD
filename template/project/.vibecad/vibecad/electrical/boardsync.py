"""board-sync: write the board outline, mounting holes and thickness from the mechanical side into the .kicad_pcb.

`[board] outline_source` in src/system.toml says who owns them:
  "mechanical"  src/system.toml [board] (a rectangle, optionally `corner_radius_mm`) or, for any other shape,
                `outline()` in src/mechanical/board_outline.py (build123d) is the source; `./vibecad board-sync` writes it.
  "kicad"       the board is the source and `check kicad-params` compares the params with it (also the default
                when the key is missing, so projects made before board-sync keep working).

The outline never depends on assemblies or on board.step, so the build stays acyclic:
    system.toml, board_outline.py -> .kicad_pcb -> board.step -> mechanical assemblies -> fit checks

The sync edits the file as text and only touches what it owns (Edge.Cuts items, the mounting-hole footprints, the
board thickness); tracks, zones and every other footprint stay as they are.
"""
from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from .. import layout
from .pcb import _kid, _kids, _xy, parse_sexpr, read_board
from ..report import Finding

NAME = "board-sync"
DEFAULT_ORIGIN = (100.0, 100.0)  # where the outline's top-left corner goes when the board has no outline yet
HOLE_KEY = "board.mount_holes"
SOURCES = ("mechanical", "kicad")
TOL = 0.01
_NS = uuid.UUID("5f0c1c6e-6d0b-4c1a-9a55-0b0a4f2b7e11")


@dataclass
class Seg:
    """One outline item, in mm from the outline's top-left corner (x right, y down).
    line: pts = (start, end); arc: pts = (start, mid, end); circle: pts = (center, point on the circle)."""
    kind: str
    pts: tuple


def source(board: dict) -> str:
    return board.get("outline_source", "kicad")


def outline_file(root: Path) -> Path:
    return layout.mechanical(root) / "board_outline.py"


# ---------------------------------------------------------------- the desired outline

def _rect(w: float, h: float, r: float) -> list[Seg]:
    if r <= 0:
        c = [(0, 0), (w, 0), (w, h), (0, h)]
        return [Seg("line", (c[i], c[(i + 1) % 4])) for i in range(4)]
    s = r * (1 - math.sqrt(0.5))
    return [
        Seg("line", ((r, 0), (w - r, 0))), Seg("arc", ((w - r, 0), (w - s, s), (w, r))),
        Seg("line", ((w, r), (w, h - r))), Seg("arc", ((w, h - r), (w - s, h - s), (w - r, h))),
        Seg("line", ((w - r, h), (r, h))), Seg("arc", ((r, h), (s, h - s), (0, h - r))),
        Seg("line", ((0, h - r), (0, r))), Seg("arc", ((0, r), (s, s), (r, 0))),
    ]


def _from_build123d(root: Path) -> tuple[list[Seg], float, float]:
    """Segments, width and height of outline() from src/mechanical/board_outline.py."""
    from .. import mechanical

    try:
        mechanical._sys_path(root)
        mod = mechanical._load_module(outline_file(root), "board_outline")
    except ModuleNotFoundError as ex:
        raise SystemExit(f"board_outline.py needs {ex.name} (run ./vibecad setup)") from ex
    if not hasattr(mod, "outline"):
        raise SystemExit("src/mechanical/board_outline.py has no outline()")
    shape = mod.outline()
    faces = list(shape.faces())
    if faces:
        face = max(faces, key=lambda f: f.area)
        wires = [face.outer_wire(), *face.inner_wires()]
        bb = face.bounding_box()
    else:
        wires = list(shape.wires())
        bb = shape.bounding_box()
    if not wires:
        raise SystemExit("outline() must return a face, a sketch or closed wires")
    x0, y1 = bb.min.X, bb.max.Y

    def tx(v):
        return (round(v.X - x0, 6) + 0.0, round(y1 - v.Y, 6) + 0.0)

    segs: list[Seg] = []
    for wire in wires:
        for e in wire.edges():
            gt = getattr(e.geom_type, "name", str(e.geom_type)).upper()
            if gt == "LINE":
                segs.append(Seg("line", (tx(e.position_at(0)), tx(e.position_at(1)))))
            elif gt == "CIRCLE" and e.is_closed:
                segs.append(Seg("circle", (tx((e.position_at(0) + e.position_at(0.5)) * 0.5), tx(e.position_at(0)))))
            elif gt == "CIRCLE":
                segs.append(Seg("arc", (tx(e.position_at(0)), tx(e.position_at(0.5)), tx(e.position_at(1)))))
            else:  # splines and the like: a fine polyline
                n = 32
                pts = [tx(e.position_at(i / n)) for i in range(n + 1)]
                segs += [Seg("line", (pts[i], pts[i + 1])) for i in range(n)]
    return segs, bb.max.X - bb.min.X, bb.max.Y - bb.min.Y


def desired_outline(root: Path, board: dict) -> tuple[list[Seg], float, float]:
    if outline_file(root).exists():
        return _from_build123d(root)
    w, h = board.get("width_mm"), board.get("height_mm")
    if w is None or h is None:
        raise SystemExit("src/system.toml [board] needs width_mm and height_mm (or add src/mechanical/board_outline.py)")
    r = float(board.get("corner_radius_mm", 0) or 0)
    if r < 0 or 2 * r > min(w, h):
        raise SystemExit(f"board.corner_radius_mm {r} does not fit a {w} x {h} mm board")
    return _rect(w, h, r), float(w), float(h)


# ---------------------------------------------------------------- reading the board

def _r(v: float) -> float:
    return round(v, 3) + 0.0


def _signature(nodes, origin: tuple[float, float]) -> set:
    """Edge.Cuts items of a parsed board as comparable tuples, relative to origin (rect and poly become lines)."""
    ox, oy = origin

    def p(xy):
        return (_r(xy[0] - ox), _r(xy[1] - oy))

    def line(a, b):
        return ("L", *sorted((a, b)))

    out: set = set()
    for node in nodes:
        layer = _kid(node, "layer")
        if not layer or layer[1] != "Edge.Cuts":
            continue
        k = node[0]
        if k == "gr_line":
            out.add(line(p(_xy(node, "start")), p(_xy(node, "end"))))
        elif k == "gr_rect":
            (x0, y0), (x1, y1) = p(_xy(node, "start")), p(_xy(node, "end"))
            c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            out |= {line(c[i], c[(i + 1) % 4]) for i in range(4)}
        elif k == "gr_arc":
            a, b = sorted((p(_xy(node, "start")), p(_xy(node, "end"))))
            out.add(("A", a, b, p(_xy(node, "mid"))))
        elif k == "gr_circle":
            c, e = _xy(node, "center"), _xy(node, "end")
            out.add(("C", p(c), _r(math.dist(c, e))))
        elif k == "gr_poly":
            pts = [p((float(q[1]), float(q[2]))) for q in _kids(_kid(node, "pts"), "xy")]
            out |= {line(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))}
    return out


def _desired_signature(segs: list[Seg]) -> set:
    out: set = set()
    for s in segs:
        q = [(_r(x), _r(y)) for x, y in s.pts]
        if s.kind == "line":
            out.add(("L", *sorted(q)))
        elif s.kind == "arc":
            a, b = sorted((q[0], q[2]))
            out.add(("A", a, b, q[1]))
        else:
            out.add(("C", q[0], _r(math.dist(s.pts[0], s.pts[1]))))
    return out


def _is_hole(fp) -> bool:
    name = fp[1] if len(fp) > 1 and isinstance(fp[1], str) else ""
    props = {p[1]: p[2] for p in _kids(fp, "property") if len(p) > 2}
    return ("MountingHole" in name or props.get("ParamsKey") == HOLE_KEY) and any(
        len(pad) > 2 and pad[2] == "np_thru_hole" for pad in _kids(fp, "pad"))


# ---------------------------------------------------------------- the file edit

def _children(text: str) -> tuple[list[tuple[int, int]], int]:
    """Spans of the top-level items inside the outermost parenthesis, and the index of that parenthesis's closer."""
    spans, depth, start, close, i, n = [], 0, 0, len(text), 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            i += 1
            while text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif c == "(":
            depth += 1
            if depth == 2:
                start = i
        elif c == ")":
            if depth == 2:
                spans.append((start, i + 1))
            if depth == 1:
                close = i
            depth -= 1
        i += 1
    return spans, close


def _uid(*parts) -> str:
    return str(uuid.uuid5(_NS, "|".join(str(p) for p in parts)))


def _n(v: float) -> str:
    return f"{v:.6f}".rstrip("0").rstrip(".") or "0"


def _outline_text(segs: list[Seg], origin: tuple[float, float]) -> str:
    ox, oy = origin
    stroke = "\t\t(stroke (width 0.05) (type default))\n\t\t(layer \"Edge.Cuts\")\n"

    def pt(name, xy):
        return f"\t\t({name} {_n(ox + xy[0])} {_n(oy + xy[1])})\n"

    out = []
    for i, s in enumerate(segs):
        uid = f'\t\t(uuid "{_uid("outline", i, s.kind, s.pts)}")\n\t)\n'
        if s.kind == "line":
            out.append("\t(gr_line\n" + pt("start", s.pts[0]) + pt("end", s.pts[1]) + stroke + uid)
        elif s.kind == "arc":
            out.append("\t(gr_arc\n" + pt("start", s.pts[0]) + pt("mid", s.pts[1]) + pt("end", s.pts[2]) + stroke + uid)
        else:
            out.append("\t(gr_circle\n" + pt("center", s.pts[0]) + pt("end", s.pts[1]) + stroke.replace(
                "(layer", "(fill no)\n\t\t(layer", 1) + uid)
    return "".join(out)


def _hole_text(i: int, xy: tuple[float, float], d: float, origin: tuple[float, float]) -> str:
    x, y = origin[0] + xy[0], origin[1] + xy[1]
    u = lambda *a: _uid("hole", i, *a)  # noqa: E731
    return (
        f'\t(footprint "MountingHole:MountingHole_{d:g}mm"\n\t\t(layer "F.Cu")\n\t\t(uuid "{u()}")\n'
        f"\t\t(at {_n(x)} {_n(y)})\n"
        f'\t\t(property "Reference" "H{i + 1}" (at 0 {_n(-(d / 2 + 1))} 0) (layer "F.SilkS") (uuid "{u("ref")}"))\n'
        f'\t\t(property "Value" "MountingHole" (at 0 {_n(d / 2 + 1)} 0) (layer "F.Fab") (uuid "{u("val")}"))\n'
        f'\t\t(property "ParamsKey" "{HOLE_KEY}" (at 0 0 0) (layer "F.Fab") (hide yes) (uuid "{u("key")}"))\n'
        "\t\t(attr board_only exclude_from_pos_files exclude_from_bom)\n"
        f'\t\t(pad "" np_thru_hole circle (at 0 0) (size {d:g} {d:g}) (drill {d:g}) (layers "*.Cu" "*.Mask") (uuid "{u("pad")}"))\n'
        "\t)\n")


def problems(root: Path, board: dict, pcb: Path) -> list[str]:
    """What differs between the board file and what the mechanical side says (empty: in sync)."""
    segs, w, h = desired_outline(root, board)
    out: list[str] = []
    if outline_file(root).exists():
        for key, got in (("width_mm", w), ("height_mm", h)):
            want = board.get(key)
            if want is not None and abs(want - got) > TOL:
                out.append(f"board.{key} is {want} mm but outline() in board_outline.py measures {got:.3f} mm")
    text = pcb.read_text()
    tree = parse_sexpr(text)
    try:
        info = read_board(pcb)
    except ValueError:
        return out + ["the board has no outline on Edge.Cuts"]
    edge_nodes = [n for n in tree if isinstance(n, list) and n and str(n[0]).startswith("gr_")]
    if _signature(edge_nodes, info.origin) != _desired_signature(segs):
        out.append("the Edge.Cuts outline differs from the mechanical outline")
    holes = board.get("mount_holes_mm")
    if holes is not None:
        d = board.get("mount_hole_d_mm")
        left = list(info.holes)
        for hx, hy in holes:
            best = min(left, key=lambda q: (q.x - hx) ** 2 + (q.y - hy) ** 2, default=None)
            if best is None or abs(best.x - hx) > TOL or abs(best.y - hy) > TOL or (d is not None and abs(best.d - d) > TOL):
                out.append(f"no mounting hole at ({hx}, {hy}) mm" + (f" with a {d} mm drill" if d is not None else ""))
            else:
                left.remove(best)
        if left:
            out.append(f"{len(left)} mounting hole(s) in the board are not in board.mount_holes_mm")
    t = board.get("thickness_mm")
    if t is not None and info.thickness is not None and abs(t - info.thickness) > TOL:
        out.append(f"board thickness is {info.thickness} mm, board.thickness_mm says {t} mm")
    return out


def render(root: Path, board: dict, text: str) -> str:
    """The board file text with the outline, mounting holes and thickness replaced."""
    segs, _, _ = desired_outline(root, board)
    try:
        origin = read_board_text_origin(text)
    except ValueError:
        origin = DEFAULT_ORIGIN
    holes = board.get("mount_holes_mm")
    d = board.get("mount_hole_d_mm")
    if holes is not None and d is None:
        raise SystemExit("src/system.toml [board] has mount_holes_mm but no mount_hole_d_mm")
    spans, close = _children(text)
    edits: list[tuple[int, int, str]] = []
    new_outline = _outline_text(segs, origin)
    new_holes = "".join(_hole_text(i, (xy[0], xy[1]), float(d or 0), origin) for i, xy in enumerate(holes or []))
    placed = {"outline": False, "holes": False}

    def drop(a: int, b: int, what: str, new: str):
        while a > 0 and text[a - 1] in " \t":
            a -= 1
        if b < len(text) and text[b] == "\n":
            b += 1
        edits.append((a, b, "" if placed[what] else new))
        placed[what] = True

    for a, b in spans:
        node = parse_sexpr(text[a:b])
        head = node[0]
        if head.startswith("gr_") and (_kid(node, "layer") or [0, ""])[1] == "Edge.Cuts":
            drop(a, b, "outline", new_outline)
        elif head == "footprint" and holes is not None and _is_hole(node):
            drop(a, b, "holes", new_holes)
        elif head == "general" and board.get("thickness_mm") is not None:
            seg = re.sub(r"\(thickness\s+[-\d.]+\)", f"(thickness {_n(board['thickness_mm'])})", text[a:b], count=1)
            edits.append((a, b, seg))
    tail = ""
    if not placed["outline"]:
        tail += new_outline
    if not placed["holes"] and holes is not None:
        tail += new_holes
    if tail:
        i = close
        while i > 0 and text[i - 1] in " \t":
            i -= 1
        edits.append((i, i, ("" if text[:i].endswith("\n") else "\n") + tail))
    for a, b, rep in sorted(edits, key=lambda e: e[0], reverse=True):
        text = text[:a] + rep + text[b:]
    return text


def read_board_text_origin(text: str) -> tuple[float, float]:
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".kicad_pcb", delete=False) as f:
        f.write(text)
    try:
        return read_board(Path(f.name)).origin
    finally:
        Path(f.name).unlink(missing_ok=True)


# ---------------------------------------------------------------- entry points

def _board_params(root: Path) -> dict:
    from .. import params as params_mod

    return params_mod.load(root).to_dict().get("board") or {}


def _pcb(root: Path) -> Path | None:
    pcbs = sorted(layout.electrical(root).glob("*.kicad_pcb"))
    return pcbs[0] if pcbs else None


def check(root: Path) -> list[Finding]:
    """Findings when outline_source is "mechanical" and the board file does not match."""
    board = _board_params(root)
    if board.get("outline_source", "kicad") not in SOURCES:
        return [Finding(NAME, f"board.outline_source is {board['outline_source']!r}; use one of {', '.join(SOURCES)}")]
    if source(board) != "mechanical" or not layout.electrical(root).is_dir():
        return []
    pcb = _pcb(root)
    if pcb is None:
        return [Finding(NAME, "no src/electrical/*.kicad_pcb to check")]
    try:
        found = problems(root, board, pcb)
    except SystemExit as ex:
        return [Finding(NAME, str(ex))]
    return [Finding(NAME, f"{pcb.name}: {p}; run ./vibecad board-sync") for p in found]


def sync(root: Path, check_only: bool = False, force: bool = False) -> tuple[list[str], list[Finding]]:
    """Write the board file. Returns (what it did, findings). With check_only nothing is written."""
    board = _board_params(root)
    if not layout.electrical(root).is_dir():
        return ["no src/electrical/ (project has no custom board): nothing to sync"], []
    if source(board) != "mechanical" and not force:
        return [], [Finding(NAME, 'board.outline_source is not "mechanical" in src/system.toml, so the board owns its outline. '
                            'Set it to "mechanical" to use board-sync')]
    pcb = _pcb(root)
    if pcb is None:
        return [], [Finding(NAME, "no src/electrical/*.kicad_pcb to sync")]
    if check_only:
        return [], check(root)
    found = problems(root, board, pcb)
    if not found:
        return [f"{pcb.relative_to(root)} is already in sync"], []
    pcb.write_text(render(root, board, pcb.read_text()))
    left = problems(root, board, pcb)
    if left:
        return [], [Finding(NAME, f"after the sync the board still differs: {p}") for p in left]
    return [f"{pcb.relative_to(root)}: {p}" for p in found] + [f"wrote {pcb.relative_to(root)}"], []
