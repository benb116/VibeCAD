"""Where things live in a project: the one module that knows the folder layout.

    src/{mechanical,electrical,firmware}/, src/system.toml   source, edited by the engineer (and the agent)
    docs/                                          requirements, decisions, studies, bench notes, vendor guides
    src/<discipline>/generated/                    committed outputs of that discipline, rebuilt by CI's bot
    build/<discipline>/                            everything else generated (git-ignored)
    .vibecad/                                      the template's own files (tools, skills, profiles); not edited by hand

A project made before the `src/` layout (disciplines at the top level) still resolves: a source folder falls back
to its old place while the new one does not exist. That keeps `./vibecad diff` working across the move, when the
base revision is the old layout.
"""
from __future__ import annotations

from pathlib import Path

HOME = Path(__file__).resolve().parent.parent  # the .vibecad folder: this package, params.py, profiles/, capabilities/, scaffold/


def _source(root: Path, name: str) -> Path:
    new, old = root / "src" / name, root / name
    return old if not new.exists() and old.exists() else new


def mechanical(root: Path) -> Path:
    return _source(root, "mechanical")


def electrical(root: Path) -> Path:
    return _source(root, "electrical")


def firmware(root: Path) -> Path:
    return _source(root, "firmware")


def params_file(root: Path) -> Path:
    """src/system.toml (the shared parameters); older layouts: src/params/system.toml, params/system.toml."""
    new = root / "src" / "system.toml"
    for old in (root / "src" / "params" / "system.toml", root / "params" / "system.toml"):
        if not new.exists() and old.exists():
            return old
    return new


def generated(root: Path, discipline: str) -> Path:
    """Committed documentation outputs of one discipline: src/electrical/generated, src/mechanical/generated."""
    return _source(root, discipline) / "generated"


def build(root: Path, name: str = "") -> Path:
    return root / "build" / name if name else root / "build"
