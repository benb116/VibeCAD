"""Fab profiles: one small TOML file per vendor package in .vibecad/profiles/.

A profile says which files to produce for one upload (Gerbers and drill for a board house,
a BOM in a distributor's columns, STL/STEP for a print service) as a list of steps, and
which of the output folders to zip. `vibecad.fab` runs them. Adding a vendor is adding a file.
"""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

PROFILE_DIR = Path(__file__).resolve().parent.parent / "profiles"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Column(_M):
    header: str
    field: str  # a KiCad field name ("Reference", "Value", "Footprint", "${QUANTITY}", or a custom one such as "LCSC")
    required: bool = False  # warn for rows where the field is empty


class Gerbers(_M):
    type: Literal["gerbers"]
    dir: str = "gerbers"
    layers: list[str] = ["F.Mask", "B.Mask", "F.SilkS", "B.SilkS", "Edge.Cuts"]  # copper layers come from the board
    paste: bool = False  # add F.Paste and B.Paste (stencil, assembly)
    protel_ext: bool = True


class Drill(_M):
    type: Literal["drill"]
    dir: str = "gerbers"
    separate_th: bool = True  # plated and non-plated holes in separate files
    oval: Literal["alternate", "route"] = "alternate"


class Pos(_M):
    """Component placement (CPL / pick-and-place) from the board."""
    type: Literal["pos"]
    dir: str = ""
    filename: str = "cpl.csv"
    columns: list[Column]  # field is one of: ref, value, package, x, y, rot, side
    side_labels: dict[str, str] = {"top": "top", "bottom": "bottom"}
    smd_only: bool = True
    exclude_dnp: bool = True
    bottom_negate_x: bool = False
    # Added to the rotation of footprints whose name matches the regex (vendors' part orientations differ from KiCad's).
    rotation_fixes: dict[str, float] = {}


class Bom(_M):
    type: Literal["bom"]
    dir: str = ""
    filename: str = "bom.csv"
    columns: list[Column]
    group_by: list[str] = ["Value", "Footprint"]
    exclude_dnp: bool = True


class Mechanical(_M):
    """Printable or machinable files from the mechanical build (one per part)."""
    type: Literal["mechanical"]
    dir: str = "parts"
    formats: list[Literal["step", "stl"]]


class Ibom(_M):
    """Interactive HTML BOM (InteractiveHtmlBom) for hand assembly: a self-contained page, no network needed."""
    type: Literal["ibom"]
    dir: str = ""
    filename: str = "ibom.html"


class Copy(_M):
    type: Literal["copy"]
    dir: str = ""
    src: str  # glob relative to the project root


Step = Annotated[Gerbers | Drill | Pos | Bom | Ibom | Mechanical | Copy, Field(discriminator="type")]


class Profile(_M):
    name: str = ""  # filled in from the file name
    title: str
    vendor: str
    kind: Literal["board", "assembly", "bom", "print", "machining"]
    upload: str  # one line: what to upload where
    steps: list[Step]
    zips: dict[str, list[str]] = {}  # archive name -> output dirs it contains


class ProfileError(Exception):
    pass


def names() -> list[str]:
    return sorted(p.stem for p in PROFILE_DIR.glob("*.toml"))


def load(name: str) -> Profile:
    f = PROFILE_DIR / f"{name}.toml"
    if not f.is_file():
        raise ProfileError(f"unknown fab profile {name!r}; known: {', '.join(names())}")
    try:
        p = Profile.model_validate(tomllib.loads(f.read_text()))
    except (tomllib.TOMLDecodeError, ValidationError) as e:
        raise ProfileError(f"{f}: {e}") from e
    p.name = name
    return p


def defaults(cfg, root: Path | None = None) -> list[str]:
    """Packages when none are listed: what the project's own choices imply."""
    e, s = cfg.electrical, cfg.sourcing
    out = []
    if e.tool != "none":
        out = [e.board_house] if e.assembly == "hand" else [e.assembly]
        if e.assembly == "hand":
            out.append("hand-assembly")
    out += [f"{d}-bom" for d in s.distributors]
    if root is None:
        out.append(s.print_service)
    else:
        from . import mechanical  # here: config imports this module, and mechanical need not load for that

        if not mechanical.none_printed(root):
            out.append(s.print_service)
        if s.machining_service and mechanical.files_made_by(root, *mechanical.MACHINED):
            out.append(s.machining_service)
    return out


def resolve(cfg, requested: list[str] | None, root: Path | None = None) -> list[str]:
    chosen = requested or cfg.fab.packages or defaults(cfg, root)
    for n in chosen:
        load(n)  # fail early with the list of known profiles
    return list(dict.fromkeys(chosen))
