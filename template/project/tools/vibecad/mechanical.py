"""Mechanical build: every part in mechanical/parts/*.py and assembly in mechanical/assemblies/*.py.

A part module defines ``build()`` returning a build123d shape. An assembly module defines
``build(ctx)`` returning ``{name: shape}`` in one shared frame; ``ctx.part(name)`` gives a
built part and ``ctx.board`` the board STEP from the electrical build (or None).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

from .report import Finding

NAME = "mechanical"
BOARD_STEP = "generated/board.step"


def _sys_path(root: Path):
    for p in (root / "tools", root / "mechanical"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))


def _load_module(path: Path, prefix: str):
    spec = importlib.util.spec_from_file_location(f"{prefix}_{path.stem}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _key(root: Path, src: Path, extra: list[Path]) -> str:
    h = hashlib.sha256()
    for f in [src, root / "params" / "system.toml", *extra]:
        if f.exists():
            h.update(f.read_bytes())
    return h.hexdigest()


class Context:
    def __init__(self, root: Path, parts: dict):
        self.root, self._parts = root, parts
        b = root / BOARD_STEP
        self.board = None
        if b.exists():
            from build123d import import_step

            board = import_step(str(b))
            bb = board.bounding_box()
            # Normalised frame: board's min corner at the origin, bottom face at z = 0.
            from build123d import Pos

            self.board = Pos(-bb.min.X, -bb.min.Y, -bb.min.Z) * board

    def part(self, name: str):
        return self._parts[name]


def part_files(root: Path) -> list[Path]:
    return sorted(p for p in (root / "mechanical" / "parts").glob("*.py") if not p.name.startswith("_"))


def assembly_files(root: Path) -> list[Path]:
    return sorted(p for p in (root / "mechanical" / "assemblies").glob("*.py") if not p.name.startswith("_"))


def build_all(root: Path, force: bool = False, log=print) -> tuple[dict, dict, list[Finding]]:
    """Returns (parts, assemblies, findings). Parts are exported to build/mechanical/ and cached."""
    from build123d import export_step, export_stl

    _sys_path(root)
    out = root / "build" / "mechanical"
    cache = root / "build" / ".cache" / "mechanical"
    out.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    parts: dict = {}
    findings: list[Finding] = []
    for f in part_files(root):
        name = f.stem
        key = _key(root, f, [])
        stamp = cache / f"{name}.json"
        step, stl = out / f"{name}.step", out / f"{name}.stl"
        mod = _load_module(f, "part")
        if not hasattr(mod, "build"):
            findings.append(Finding(NAME, f"{f.relative_to(root)} has no build()"))
            continue
        cached = (not force and step.exists() and stl.exists() and stamp.exists()
                  and json.loads(stamp.read_text()).get("key") == key)
        if cached:
            from build123d import import_step

            parts[name] = import_step(str(step))
            log(f"mechanical: {name} (cached)")
            continue
        shape = mod.build()
        export_step(shape, str(step))
        export_stl(shape, str(stl))
        stamp.write_text(json.dumps({"key": key}))
        parts[name] = shape
        log(f"mechanical: {name} built")
    ctx = Context(root, parts)
    assemblies: dict = {}
    for f in assembly_files(root):
        mod = _load_module(f, "assembly")
        shapes = mod.build(ctx)
        assemblies[f.stem] = shapes
        from build123d import Compound

        export_step(Compound(children=[s for s in shapes.values()]), str(out / f"{f.stem}.step"))
        # One STEP per node, named by its key, so diffs and the viewer can match nodes across revisions.
        nodes = out / "assemblies" / f.stem
        shutil.rmtree(nodes, ignore_errors=True)
        nodes.mkdir(parents=True)
        for key, shape in shapes.items():
            export_step(shape, str(nodes / f"{key}.step"))
        log(f"mechanical: assembly {f.stem} built")
    return parts, assemblies, findings


def render_all(root: Path, parts: dict, assemblies: dict, log=print) -> None:
    from .render import render

    out = root / "generated" / "images" / "parts"
    for name, shape in parts.items():
        render({name: shape}, out / f"{name}.png")
        log(f"render: {name}")
    for name, shapes in assemblies.items():
        render(shapes, out / f"assembly-{name}.png")
        log(f"render: assembly {name}")
