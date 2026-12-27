"""Fab capability data: what each board house and print service can make, as data files.

`.vibecad/capabilities/<vendor>.toml` holds the design rules per service class (board houses) or per
process (print services). They feed three things:
  * `./vibecad rules` writes `src/electrical/<project>.kicad_dru`, so KiCad's DRC checks what the chosen
    fab can make, and `docs/vendors/capabilities.md`, the human-readable table;
  * `./vibecad check board-rules` compares the board (copper layers, size, thickness) with the class;
  * `./vibecad check printability` compares walls in src/system.toml, the measured thinnest walls of the built parts and part sizes with the process.
Each file says where its numbers came from (`source`, `as_of`) and whether anyone has compared them
with the vendor's page (`verified`). Treat `verified = false` numbers as a starting point.
"""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .. import layout
from ..electrical import pcb
from ..config import Config
from ..report import Finding

DIR = Path(__file__).resolve().parents[2] / "capabilities"
NAME = "board-rules"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class BoardClass(_M):
    name: str
    layers: list[int]
    copper_oz: list[float]
    min_trace_mm: float
    min_space_mm: float
    min_via_drill_mm: float
    min_via_diameter_mm: float
    min_pth_drill_mm: float
    min_annular_ring_mm: float
    min_hole_to_hole_mm: float
    min_copper_to_edge_mm: float
    min_silk_width_mm: float
    min_silk_height_mm: float
    min_board_mm: tuple[float, float]
    max_board_mm: tuple[float, float]
    thickness_mm: list[float]
    finishes: list[str]
    # Indicative price, for `./vibecad quote` only (never a quote): bare board, per board, in USD, shipping and tax excluded.
    price_per_cm2_usd: float | None = None
    price_min_order_usd: float = 0.0
    min_qty: int = 1
    qty_step: int = 1


class Assembly(_M):
    """What the board house charges to place parts (indicative; `./vibecad quote`)."""
    setup_usd: float = 0.0
    stencil_usd: float = 0.0
    per_placement_usd: float = 0.0
    per_unique_part_usd: float = 0.0  # e.g. an "extended part" fee, applied to every unique part as an upper bound


class Process(_M):
    name: str
    description: str = ""
    price_per_cm3_usd: float | None = None  # indicative, `./vibecad quote`: material volume of the part
    price_min_order_usd: float = 0.0
    min_wall_mm: float
    min_feature_mm: float
    min_protrusion_wall_mm: float | None = None  # stricter wall for bosses and fastener features, when the service says so
    hole_tolerance_mm: float
    build_volume_mm: tuple[float, float, float]
    # Vendor guideline numbers: `check printability` enforces min_hole_mm; the rest are kept as data
    min_hole_mm: float | None = None
    assembly_clearance_mm: float | None = None
    moving_clearance_mm: float | None = None
    escape_hole_mm: float | None = None
    traps_material: bool = False  # resin or powder stays in a sealed cavity (SLA, SLS, MJF): `check printability` fails one
    general_tolerance_mm: float | None = None
    notes: str = ""


class Machining(_M):
    """What a machine shop can make with one process. `name` is the PROCESS a part file declares."""
    name: Literal["cnc-milled", "cnc-turned"]
    description: str = ""
    min_wall_mm: float  # metals
    min_wall_plastic_mm: float
    min_internal_radius_mm: float  # the smallest cutter: inside corners along the tool axis need at least this
    min_hole_mm: float
    max_hole_depth_ratio: float  # depth / diameter
    max_pocket_depth_ratio: float  # corner depth / corner diameter (twice the corner radius)
    max_size_mm: tuple[float, float, float] | None = None  # milled
    max_diameter_mm: float | None = None  # turned
    max_length_mm: float | None = None  # turned
    general_tolerance_mm: float | None = None


class Capability(_M):
    name: str = ""
    title: str
    vendor: str
    kind: Literal["board", "print", "machining"]
    source: str
    as_of: str
    verified: bool = False
    classes: list[BoardClass] = Field(default=[], alias="class")
    assembly: Assembly | None = None
    process: list[Process] = []
    machining: list[Machining] = []


class CapabilityError(Exception):
    pass


def names() -> list[str]:
    return sorted(p.stem for p in DIR.glob("*.toml"))


def load(name: str) -> Capability:
    f = DIR / f"{name}.toml"
    if not f.is_file():
        raise CapabilityError(f"no capability data for {name!r} (.vibecad/capabilities/{name}.toml); known: {', '.join(names())}")
    try:
        c = Capability.model_validate(tomllib.loads(f.read_text()))
    except (tomllib.TOMLDecodeError, ValidationError) as e:
        raise CapabilityError(f"{f}: {e}") from e
    if c.kind == "board" and not c.classes:
        raise CapabilityError(f"{f}: a board house needs at least one [[class]]")
    if c.kind == "print" and not c.process:
        raise CapabilityError(f"{f}: a print service needs at least one [[process]]")
    if c.kind == "machining" and not c.machining:
        raise CapabilityError(f"{f}: a machining service needs at least one [[machining]]")
    c.name = name
    return c


# ---------------------------------------------------------------- selecting a class or process

def copper_layers(pcb_file: Path) -> int:
    from .packages import board_layers

    return sum(1 for n in board_layers(pcb_file) if n.endswith(".Cu"))


def board_class(cap: Capability, layers: int, wanted: str | None = None) -> BoardClass:
    if wanted:
        for c in cap.classes:
            if c.name == wanted:
                return c
        raise CapabilityError(f"{cap.vendor} has no class {wanted!r}; known: {', '.join(c.name for c in cap.classes)}")
    for c in cap.classes:
        if layers in c.layers:
            return c
    have = sorted({n for c in cap.classes for n in c.layers})
    raise CapabilityError(f"{cap.vendor} makes {', '.join(map(str, have))}-layer boards in these classes, not {layers} layers")


def print_process(cap: Capability, wanted: str | None = None) -> Process:
    if wanted:
        for p in cap.process:
            if p.name == wanted:
                return p
        raise CapabilityError(f"{cap.vendor} has no process {wanted!r}; known: {', '.join(p.name for p in cap.process)}")
    return cap.process[0]


def machining(cfg: Config) -> tuple[Capability, dict[str, Machining]]:
    """The chosen machining service and its limits by PROCESS, with the project's overrides applied."""
    name = cfg.sourcing.machining_service
    if not name:
        raise CapabilityError('a part is machined but [sourcing] machining_service is not set in project.toml; '
                              'set it to one of jlccnc, pcbway-cnc, xometry')
    cap = load(name)
    over = cfg.sourcing.machining_limits.model_dump(exclude_none=True)
    return cap, {m.name: m.model_copy(update=over) for m in cap.machining}


# ---------------------------------------------------------------- KiCad design rules

def _mm(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".") + "mm"


def kicad_dru(cap: Capability, c: BoardClass) -> str:
    """Custom design rules for KiCad (`<project>.kicad_dru`): the class's minimums as DRC constraints."""
    tag = f"{cap.vendor} {c.name}"
    rules = [
        (f"{tag}: track width", None, f"track_width (min {_mm(c.min_trace_mm)})"),
        (f"{tag}: clearance", None, f"clearance (min {_mm(c.min_space_mm)})"),
        (f"{tag}: via diameter", "A.Type == 'Via'", f"via_diameter (min {_mm(c.min_via_diameter_mm)})"),
        (f"{tag}: via drill", "A.Type == 'Via'", f"hole_size (min {_mm(c.min_via_drill_mm)})"),
        (f"{tag}: plated hole drill", "A.Type == 'Pad' && A.Pad_Type == 'Through-hole'", f"hole_size (min {_mm(c.min_pth_drill_mm)})"),
        (f"{tag}: annular ring", None, f"annular_width (min {_mm(c.min_annular_ring_mm)})"),
        (f"{tag}: hole to hole", None, f"hole_to_hole (min {_mm(c.min_hole_to_hole_mm)})"),
        (f"{tag}: copper to board edge", None, f"edge_clearance (min {_mm(c.min_copper_to_edge_mm)})"),
    ]
    out = ["(version 1)",
           f"# Generated by `./vibecad rules` from .vibecad/capabilities/{cap.name}.toml, class {c.name}. Do not edit.",
           f"# {cap.source} (as of {cap.as_of}{'' if cap.verified else ', not yet verified against the vendor page'})."]
    for name, cond, constraint in rules:
        body = f'(rule "{name}"' + (f'\n  (condition "{cond}")' if cond else "") + f"\n  (constraint {constraint}))"
        out.append(body)
    out.append(f'(rule "{tag}: silkscreen text"\n  (layer "?.Silkscreen")\n'
               f'  (constraint text_thickness (min {_mm(c.min_silk_width_mm)}))\n  (constraint text_height (min {_mm(c.min_silk_height_mm)})))')
    return "\n".join(out) + "\n"


def dru_path(root: Path) -> Path:
    pcbs = sorted((layout.electrical(root)).glob("*.kicad_pcb"))
    stem = pcbs[0].stem if pcbs else "board"
    return layout.electrical(root) / f"{stem}.kicad_dru"


def selected_class(root: Path, cfg: Config) -> tuple[Capability, BoardClass]:
    cap = load(cfg.electrical.board_house)
    pcbs = sorted((layout.electrical(root)).glob("*.kicad_pcb"))
    n = copper_layers(pcbs[0]) if pcbs else 2
    return cap, board_class(cap, n, cfg.electrical.house_class)


# ---------------------------------------------------------------- the human-readable table

def guide(root: Path, cfg: Config) -> str:
    out = ["# Fab capabilities", "",
           "<!-- Generated by `./vibecad rules` from .vibecad/capabilities/*.toml. Do not edit. -->", "",
           "What the services you chose can make. The same numbers drive the KiCad design rules "
           "(`src/electrical/*.kicad_dru`) and the board and printability checks. Numbers marked *unverified* have "
           "not been compared with the vendor's page yet: do that before the first order, then set `verified = true`.", ""]
    try:
        cap, c = selected_class(root, cfg)
    except CapabilityError as e:
        out += [f"**{e}**", ""]
    else:
        out += _board_table(cap, [c], f"Board house: {cap.title} (class used by this board: `{c.name}`)")
    service = load(cfg.sourcing.print_service)
    proc = print_process(service, cfg.sourcing.print_process)
    out += _print_table(service, service.process, f"Print service: {service.title} (process checked: `{proc.name}`)")
    if cfg.sourcing.machining_service:
        shop, limits = machining(cfg)
        out += _machining_table(shop, list(limits.values()), f"Machining service: {shop.title}")
    other_boards = [n for n in names() if load(n).kind == "board" and n != cfg.electrical.board_house]
    if other_boards:
        out += ["## Other board houses", ""]
        for n in other_boards:
            o = load(n)
            out += _board_table(o, o.classes, o.title, level=3)
    return "\n".join(out).rstrip() + "\n"


def _src(cap: Capability) -> str:
    return f"Source: <{cap.source}>, as of {cap.as_of}, {'verified' if cap.verified else '*unverified*'}."


def _board_table(cap: Capability, classes: list[BoardClass], title: str, level: int = 2) -> list[str]:
    rows = [
        ("Layers", lambda c: ", ".join(map(str, c.layers))),
        ("Min trace / space", lambda c: f"{c.min_trace_mm:g} / {c.min_space_mm:g} mm"),
        ("Min via drill / diameter", lambda c: f"{c.min_via_drill_mm:g} / {c.min_via_diameter_mm:g} mm"),
        ("Min plated hole drill", lambda c: f"{c.min_pth_drill_mm:g} mm"),
        ("Min annular ring", lambda c: f"{c.min_annular_ring_mm:g} mm"),
        ("Min hole to hole", lambda c: f"{c.min_hole_to_hole_mm:g} mm"),
        ("Min copper to edge", lambda c: f"{c.min_copper_to_edge_mm:g} mm"),
        ("Silkscreen min width / height", lambda c: f"{c.min_silk_width_mm:g} / {c.min_silk_height_mm:g} mm"),
        ("Board size", lambda c: f"{c.min_board_mm[0]:g} x {c.min_board_mm[1]:g} to {c.max_board_mm[0]:g} x {c.max_board_mm[1]:g} mm"),
        ("Thickness", lambda c: ", ".join(f"{t:g}" for t in c.thickness_mm) + " mm"),
        ("Copper", lambda c: ", ".join(f"{t:g}" for t in c.copper_oz) + " oz"),
        ("Finish", lambda c: ", ".join(c.finishes)),
    ]
    out = [f"{'#' * level} {title}", "", "| | " + " | ".join(f"`{c.name}`" for c in classes) + " |",
           "| --- | " + " | ".join("---" for _ in classes) + " |"]
    out += [f"| {label} | " + " | ".join(fn(c) for c in classes) + " |" for label, fn in rows]
    return out + ["", _src(cap), ""]


def _print_table(cap: Capability, procs: list[Process], title: str) -> list[str]:
    out = [f"## {title}", "", "| Process | Min wall | Min feature | Hole tolerance | Build volume | |",
           "| --- | --- | --- | --- | --- | --- |"]
    for p in procs:
        v = p.build_volume_mm
        out.append(f"| `{p.name}` | {p.min_wall_mm:g} mm | {p.min_feature_mm:g} mm | {p.hole_tolerance_mm:g} mm | "
                   f"{v[0]:g} x {v[1]:g} x {v[2]:g} mm | {p.description} |")
    return out + ["", _src(cap), ""]


def _machining_table(cap: Capability, procs: list[Machining], title: str) -> list[str]:
    def size(m: Machining) -> str:
        if m.max_size_mm:
            return " x ".join(f"{v:g}" for v in m.max_size_mm) + " mm"
        return f"diameter {m.max_diameter_mm:g}, length {m.max_length_mm:g} mm" if m.max_diameter_mm and m.max_length_mm else "not given"

    out = [f"## {title}", "",
           "| Process | Min wall metal / plastic | Min inside radius | Min hole | Max depth: hole / pocket | Max size | General tolerance |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    for m in procs:
        tol = f"+-{m.general_tolerance_mm:g} mm" if m.general_tolerance_mm else "not given"
        out.append(f"| `{m.name}` | {m.min_wall_mm:g} / {m.min_wall_plastic_mm:g} mm | {m.min_internal_radius_mm:g} mm | {m.min_hole_mm:g} mm | "
                   f"{m.max_hole_depth_ratio:g} x diameter / {m.max_pocket_depth_ratio:g} x corner diameter | {size(m)} | {tol} |")
    return out + ["", _src(cap), ""]


# ---------------------------------------------------------------- checks

def check_board(root: Path, cfg: Config) -> list[Finding]:
    """The board against the chosen house's class: copper layers, size, thickness. Offline."""
    pcbs = sorted((layout.electrical(root)).glob("*.kicad_pcb"))
    if not pcbs:
        return []
    try:
        cap = load(cfg.electrical.board_house)
        c = board_class(cap, copper_layers(pcbs[0]), cfg.electrical.house_class)
    except CapabilityError as e:
        return [Finding(NAME, str(e))]
    return check_board_against(pcbs[0], cap, c)


def check_board_against(pcb_file: Path, cap: Capability, c: BoardClass) -> list[Finding]:
    """Size and thickness of a board against one house's class (`./vibecad quote` uses it for any house)."""
    try:
        info = pcb.read_board(pcb_file)
    except ValueError as e:
        return [Finding(NAME, str(e))]
    out: list[Finding] = []
    w, h = sorted((info.width, info.height))
    lo = sorted(c.min_board_mm)
    hi = sorted(c.max_board_mm)
    if w < lo[0] or h < lo[1]:
        out.append(Finding(NAME, f"board is {info.width:g} x {info.height:g} mm, below {cap.vendor}'s minimum of "
                           f"{c.min_board_mm[0]:g} x {c.min_board_mm[1]:g} mm (class {c.name}); panelise or pick another house"))
    if w > hi[0] or h > hi[1]:
        out.append(Finding(NAME, f"board is {info.width:g} x {info.height:g} mm, above {cap.vendor}'s maximum of "
                           f"{c.max_board_mm[0]:g} x {c.max_board_mm[1]:g} mm (class {c.name})"))
    if info.thickness is not None and not any(abs(info.thickness - t) < 1e-6 for t in c.thickness_mm):
        out.append(Finding(NAME, f"board thickness {info.thickness:g} mm is not offered by {cap.vendor} "
                           f"({', '.join(f'{t:g}' for t in c.thickness_mm)} mm)"))
    return out


def check_printability(root: Path, cfg: Config, part_sizes: dict[str, tuple[float, float, float]] | None = None,
                       measure: bool = True) -> list[Finding]:
    """Walls and sizes against the print process. Every `*wall_mm` value in src/system.toml is a wall
    that will be printed (convention: name it so); the built parts' geometry is checked from build/mechanical/
    (printability.py: walls, gaps, holes, sealed cavities, mesh); part_sizes (bounding boxes, mm) are compared with the build volume."""
    from .. import params as params_mod

    from .. import mechanical

    if mechanical.none_printed(root):
        return []  # everything is machined: see `check machinability`
    try:
        cap = load(cfg.sourcing.print_service)
        proc = print_process(cap, cfg.sourcing.print_process)
    except CapabilityError as e:
        return [Finding("printability", str(e))]
    out: list[Finding] = []
    over = cfg.sourcing.print_limits.model_dump(exclude_none=True)
    if over:
        proc = proc.model_copy(update=over)
    if not cap.verified and not over:
        out.append(Finding("printability", f"{cap.vendor}'s {proc.name} limits are unverified (.vibecad/capabilities/{cap.name}.toml, as of "
                           f"{cap.as_of}): compare them with {cap.source} or override them in [sourcing.print_limits] in project.toml",
                           severity="warning"))

    def walk(d: dict, prefix: str = ""):
        for k, v in d.items():
            if isinstance(v, dict):
                yield from walk(v, f"{prefix}{k}.")
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and k.endswith("wall_mm") and not k.endswith("machined_wall_mm"):
                yield f"{prefix}{k}", float(v)

    for key, v in walk(params_mod.load(root).to_dict()):
        if v < proc.min_wall_mm:
            out.append(Finding("printability", f"params {key} = {v:g} mm is thinner than {cap.vendor}'s {proc.name} minimum wall "
                               f"of {proc.min_wall_mm:g} mm (.vibecad/capabilities/{cap.name}.toml)"))
    specs = mechanical.part_specs(root)
    vol = sorted(proc.build_volume_mm)
    for name, size in sorted((part_sizes or {}).items()):
        if name in specs and specs[name].process != mechanical.PRINTED:
            continue
        if any(a > b + 1e-6 for a, b in zip(sorted(size), vol)):
            out.append(Finding("printability", f"part {name} is {size[0]:.1f} x {size[1]:.1f} x {size[2]:.1f} mm and does not fit "
                               f"the {proc.name} build volume of {proc.build_volume_mm[0]:g} x {proc.build_volume_mm[1]:g} x "
                               f"{proc.build_volume_mm[2]:g} mm"))
    if measure:
        from ..checks import printability

        out += printability.check(root, proc, cap.vendor, mechanical.files_made_by(root, mechanical.PRINTED))
    return out


def part_sizes(root: Path) -> dict[str, tuple[float, float, float]]:
    """Bounding boxes of the built parts (build/mechanical/*.step), in mm."""
    from .. import mechanical
    from ..checks import wallthickness

    sizes = {}
    for f in mechanical.part_files(root):
        step = root / "build" / "mechanical" / f"{f.stem}.step"
        if step.exists():
            s = wallthickness.load_step(step).bounding_box().size
            sizes[f.stem] = (s.X, s.Y, s.Z)
    return sizes


# ---------------------------------------------------------------- writing the generated files

def write(root: Path, cfg: Config) -> list[Path]:
    cap, c = selected_class(root, cfg)
    dru = dru_path(root)
    dru.write_text(kicad_dru(cap, c))
    guide_file = root / "docs" / "vendors" / "capabilities.md"
    guide_file.parent.mkdir(parents=True, exist_ok=True)
    guide_file.write_text(guide(root, cfg))
    return [dru, guide_file]
