"""Mechanical build: every part in src/mechanical/parts/*.py and assembly in src/mechanical/assemblies/*.py.

A part module defines ``build()`` returning a build123d shape. An assembly module defines
``build(ctx)`` returning ``{name: shape}`` in one shared frame; ``ctx.part(name)`` gives a
built part and ``ctx.board`` the board STEP from the electrical build (or None). A value may
itself be such a dict: a subassembly, to any depth, which the viewer shows as a collapsible group.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from . import layout
from .records import noise
from .report import Finding

NAME = "mechanical"

# How a part is made: a module-level `PROCESS = "..."` in the part file. It decides which checks, fab packages and quotes
# the part goes into. Machined parts also name a `MATERIAL` (and optionally a `FINISH`).
PRINTED = "print"
MILLED, TURNED = "cnc-milled", "cnc-turned"
MACHINED = (MILLED, TURNED)
PROCESSES = (PRINTED, *MACHINED)
# Material families (the word before the first "-": "aluminum-6061" is aluminum), for wall limits and the mass budget.
METALS = ("aluminum", "aluminium", "brass", "copper", "steel", "stainless", "titanium")
PLASTICS = ("abs", "nylon", "pc", "peek", "pmma", "pom")


def _sys_path(root: Path):
    for p in (layout.HOME, layout.mechanical(root)):  # layout.HOME holds params.py (`import params`)
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))


def _load_module(path: Path, prefix: str):
    spec = importlib.util.spec_from_file_location(f"{prefix}_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tool_version() -> str:
    """The installed build123d (a new release can change geometry) and the tooling that builds and exports parts."""
    try:
        from importlib.metadata import version
        b123d = version("build123d")
    except Exception:  # not installed as a distribution: the build would fail anyway, the key just must not crash
        b123d = "unknown"
    h = hashlib.sha256(b123d.encode())
    for name in ("mechanical.py", "render_common.py"):
        h.update((Path(__file__).parent / name).read_bytes())
    return h.hexdigest()


GEOMETRY_SUFFIXES = (".step", ".stp", ".stl", ".brep", ".dxf", ".svg")  # keep in step with outputs.toml


def key_inputs(root: Path) -> list[Path]:
    """Everything a part's geometry can depend on besides its own file: `system.toml`, every helper module under
    src/mechanical/ (skeleton.py, _helpers.py, board_outline.py, other parts), the supplier geometry files in purchased/
    (not their notes, datasheets or hardware.toml: they cannot change a shape) and the electrical board STEP, which a
    part may import.
    Not generated/ (outputs), not checks/ (they only read what is built) and not assemblies/ (they are built after the
    parts and cannot change them)."""
    mech = layout.mechanical(root)
    skip = {"generated", "assemblies", "checks", "__pycache__"}
    files = [layout.params_file(root)]
    files += (p for p in mech.rglob("*.py") if not skip & set(p.relative_to(mech).parts))
    purchased = mech / "purchased"
    if purchased.is_dir():
        files += (p for p in purchased.rglob("*") if p.is_file() and p.suffix.lower() in GEOMETRY_SUFFIXES)
    files.append(board_step(root))
    return sorted(set(p for p in files if p.is_file()))


def _hash_files(root: Path, files) -> hashlib._Hash:
    h = hashlib.sha256(_tool_version().encode())
    board = board_step(root)
    for f in sorted(set(files)):
        h.update(str(f.relative_to(root) if f.is_relative_to(root) else f.name).encode() + b"\0")
        # KiCad stamps the export time into the board STEP: a re-export of the same board is not a change
        h.update("\n".join(noise.without_timestamps(f.read_bytes())).encode() if f == board else f.read_bytes())
    return h


def _key(root: Path, src: Path) -> str:
    """Cache key of one part: it changes when anything in key_inputs does, or the part file itself, or the tooling."""
    return _hash_files(root, [src, *key_inputs(root)]).hexdigest()


def assembly_key(root: Path) -> str:
    """Cache key of the assemblies: what parts are keyed on plus every module under assemblies/. Any part edit
    rebuilds every assembly: which parts one places is only known by running it."""
    asm = layout.mechanical(root) / "assemblies"
    return _hash_files(root, [*key_inputs(root), *(p for p in asm.rglob("*.py") if "__pycache__" not in p.parts)]).hexdigest()


def board_step(root: Path) -> Path:
    return layout.generated(root, "electrical") / "board.step"


@dataclass(frozen=True)
class Spec:
    """What a part file says about how it is made, read without running it."""
    process: str = PRINTED
    material: str = ""
    finish: str = ""

    @property
    def family(self) -> str:
        return self.material.lower().split("-")[0]


def read_spec(path: Path) -> Spec:
    """The part's PROCESS, MATERIAL and FINISH. A value that is not a plain string is kept as "?", which no process matches."""
    values: dict[str, str] = {}
    for node in ast.parse(path.read_text()).body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        for t in targets:
            if isinstance(t, ast.Name) and t.id in ("PROCESS", "MATERIAL", "FINISH"):
                v = getattr(node, "value", None)
                values[t.id.lower()] = v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "?"
    return Spec(**values)


def part_specs(root: Path) -> dict[str, Spec]:
    return {f.stem: read_spec(f) for f in part_files(root)}


def files_made_by(root: Path, *processes: str) -> list[Path]:
    return [f for f in part_files(root) if read_spec(f).process in processes]


def none_printed(root: Path) -> bool:
    """There are parts and none of them is printed (a project with no parts yet still counts as a printing one)."""
    specs = part_specs(root).values()
    return bool(specs) and not any(s.process == PRINTED for s in specs)


def check_specs(root: Path) -> list[Finding]:
    """A mistyped PROCESS would silently drop the part from every check and fab package, so it is an error."""
    out: list[Finding] = []
    for f in part_files(root):
        s, rel = read_spec(f), f.relative_to(root).as_posix()
        if s.process not in PROCESSES:
            out.append(Finding("features", f"{rel}: PROCESS must be one of {', '.join(PROCESSES)} (a plain string), not {s.process!r}", file=rel))
        elif s.process in MACHINED and not s.material:
            out.append(Finding("features", f'{rel}: a machined part needs MATERIAL, for example MATERIAL = "aluminum-6061"', file=rel))
        elif s.process in MACHINED and s.family not in METALS + PLASTICS:
            out.append(Finding("features", f"{rel}: unknown material {s.material!r}; start it with one of {', '.join(METALS + PLASTICS)} "
                               "(until then it is checked as a metal)", "warning", rel))
    return out


class Context:
    def __init__(self, root: Path, parts: dict):
        self.root, self._parts = root, parts
        b = board_step(root)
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
    return sorted(p for p in (layout.mechanical(root) / "parts").glob("*.py") if not p.name.startswith("_"))


def assembly_files(root: Path) -> list[Path]:
    return sorted(p for p in (layout.mechanical(root) / "assemblies").glob("*.py") if not p.name.startswith("_"))


class Shapes(dict):
    """An assembly's {part: shape}; ``config`` is the configuration it was built for, None when the module has no CONFIGS."""
    config: str | None = None


def assembly_configs(mod) -> list[str]:
    """The configurations (poses) an assembly module declares with ``CONFIGS = ["closed", "open"]``; [] when it has none,
    and build(ctx) is then called as before. With CONFIGS, build(ctx, config) is called once per name."""
    configs = list(getattr(mod, "CONFIGS", None) or [])
    bad = [c for c in configs if not isinstance(c, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", c)]
    if bad or len(set(configs)) != len(configs):
        raise ValueError(f"{mod.__name__}: CONFIGS must be unique names of letters, digits, _ and -, got {configs!r}")
    return configs


def scene_name(stem: str, config: str | None, index: int = 0) -> str:
    """The first configuration keeps the assembly's own name, so its renders and diffs carry on; the others are ``<name>@<config>``."""
    return stem if config is None or index == 0 else f"{stem}@{config}"


CONFIG_FILE = "config.json"  # beside an assembly's STEP files, only when its module has CONFIGS: {"config": ..., "configs": [...]}
TREE_FILE = "tree.json"  # beside an assembly's STEP files, only when it has subassemblies


def flatten(built: dict) -> tuple[dict, list]:
    """What an assembly's build() returned, as ({part: shape}, tree). Fit rules, diffs and renders use the flat dict,
    so a part's name is unique in the whole assembly; a subassembly may share its name with a part.
    The tree lists part names, and {"name": ..., "children": [...]} for each subassembly, in the order given."""
    flat: dict = {}

    def walk(level: dict) -> list:
        out: list = []
        for name, value in level.items():
            if isinstance(value, dict):
                out.append({"name": name, "children": walk(value)})
            elif name in flat:
                raise ValueError(f"two parts are named {name!r}: part names must be unique in the whole assembly, subassemblies included")
            else:
                flat[name] = value
                out.append(name)
        return out

    tree = walk(built)
    return flat, tree


def build_all(root: Path, force: bool = False, log=print) -> tuple[dict, dict, list[Finding]]:
    """Returns (parts, assemblies, findings). Parts and assemblies are exported to build/mechanical/ and cached."""
    from build123d import export_step, export_stl

    from .render_common import for_export

    _sys_path(root)
    out = root / "build" / "mechanical"
    cache = root / "build" / ".cache" / "mechanical"
    out.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    parts: dict = {}
    findings: list[Finding] = []
    for f in part_files(root):
        name = f.stem
        key = _key(root, f)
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
        export_step(for_export(shape), str(step))
        export_stl(shape, str(stl))
        # `pieces`: a STEP file keeps the colours of a part's children but not their labels or grouping (see built_part)
        stamp.write_text(json.dumps({"key": key, "pieces": len(shape.children)}))
        parts[name] = shape
        log(f"mechanical: {name} built")
    ctx = None  # made on the first assembly that has to be built: it reads the board STEP
    assemblies: dict = {}
    asm_key = assembly_key(root)
    for f in assembly_files(root):
        mod = _load_module(f, "assembly")
        configs = assembly_configs(mod)
        for i, config in enumerate(configs or [None]):
            scene = scene_name(f.stem, config, i)
            stamp = cache / "assemblies" / f"{scene}.json"
            combined, nodes = out / f"{scene}.step", out / "assemblies" / scene
            shapes = None if force else _load_assembly(stamp, asm_key, combined, nodes)
            if shapes is not None:
                assemblies[scene] = shapes
                shapes.config = config
                log(f"mechanical: assembly {scene} (cached)")
                continue
            ctx = ctx or Context(root, parts)
            try:
                shapes, tree = flatten(mod.build(ctx, config) if config else mod.build(ctx))
            except ValueError as e:
                raise ValueError(f"{f.relative_to(root)}: {e}") from e
            assemblies[scene] = shapes = Shapes({k: for_export(s) for k, s in shapes.items()})
            shapes.config = config
            from build123d import Compound

            stamp.unlink(missing_ok=True)  # written last, so an interrupted export is never taken for a complete one
            export_step(Compound(children=[s for s in shapes.values()]), str(combined))
            # One STEP per node, named by its key, so diffs and the viewer can match nodes across revisions.
            shutil.rmtree(nodes, ignore_errors=True)
            nodes.mkdir(parents=True)
            for key, shape in shapes.items():
                export_step(shape, str(nodes / f"{key}.step"))
            if any(isinstance(n, dict) for n in tree):
                (nodes / TREE_FILE).write_text(json.dumps(tree))
            if config:
                (nodes / CONFIG_FILE).write_text(json.dumps({"stem": f.stem, "config": config, "configs": configs}))
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.write_text(json.dumps({"key": asm_key, "nodes": list(shapes)}))
            log(f"mechanical: assembly {scene} built")
    return parts, assemblies, findings


def built_part(name: str, root: Path | None = None):
    """The shape of parts/<name>.py for a project's own check script, without rebuilding it when that can be avoided: read
    back from build/mechanical/ if `./vibecad mechanical` built it from the inputs there are now, else built here (and not
    saved: checks run at the same time). `root` defaults to the project `./vibecad check` runs in.

        from vibecad.mechanical import built_part
        body = built_part("body")

    A part made of labelled children (a multi-material print) is always built: its STEP file would give back their
    solids without the labels. Attributes the part's code sets on the shape itself are not kept when it is read back."""
    root = root or Path(os.environ.get("VIBECAD_ROOT") or Path.cwd())
    src = layout.mechanical(root) / "parts" / f"{name}.py"
    if not src.is_file():
        raise FileNotFoundError(f"no part {name!r}: {src} does not exist")
    _sys_path(root)
    step = root / "build" / "mechanical" / f"{name}.step"
    stamp = root / "build" / ".cache" / "mechanical" / f"{name}.json"
    saved = json.loads(stamp.read_text()) if step.exists() and stamp.exists() else {}
    if saved.get("pieces") == 0 and saved.get("key") == _key(root, src):
        from build123d import import_step

        return import_step(str(step))
    return _load_module(src, "part").build()


def _load_assembly(stamp: Path, key: str, combined: Path, nodes: Path) -> Shapes | None:
    """The assembly read back from its per-node STEP files, in the order build() gave (renders colour by position);
    None when the stamp is for other inputs or a file is gone."""
    if not stamp.exists():
        return None
    saved = json.loads(stamp.read_text())
    if saved.get("key") != key:
        return None
    files = {name: nodes / f"{name}.step" for name in saved["nodes"]}
    if not all(f.exists() for f in (combined, *files.values())):
        return None
    from build123d import import_step

    return Shapes({name: import_step(str(f)) for name, f in files.items()})


def render_all(root: Path, parts: dict, assemblies: dict, log=print) -> None:
    from .render import render

    out = layout.generated(root, "mechanical")
    for name, shape in parts.items():
        render({name: shape}, out / f"{name}.png")
        log(f"render: {name}")
    for name, shapes in assemblies.items():
        render(shapes, out / f"assembly-{name}.png")
        log(f"render: assembly {name}")


# ---------------------------------------------------------------- named features

def declared_features(doc: str | None, part: str) -> list[str]:
    """Feature names in the design-intent note's `Features:` paragraph: tokens like `lid.snap_rib` that start with the part name."""
    if not doc:
        return []
    names: list[str] = []
    grab = False
    for line in doc.splitlines():
        s = line.strip()
        if s.startswith("Features:"):
            grab, s = True, s[len("Features:"):]
        elif not s or re.match(r"^[A-Z][\w ]*:", s):
            grab = False
        if grab:
            names += re.findall(rf"\b{re.escape(part)}\.[a-z][a-z0-9_]*\b", s)
    return list(dict.fromkeys(names))


def _features_keys(tree: ast.Module) -> list[str] | None:
    """String keys of the dict that `features()` returns, when it is a literal; None when it cannot be read statically."""
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "features":
            for r in ast.walk(node):
                if isinstance(r, ast.Return) and isinstance(r.value, ast.Dict):
                    keys = [k.value for k in r.value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
                    if len(keys) == len(r.value.keys):
                        return keys
            return None
    return []  # no features(): empty, but present


def has_features_function(tree: ast.Module) -> bool:
    return any(isinstance(n, ast.FunctionDef) and n.name == "features" for n in tree.body)


def check_features(root: Path) -> list[Finding]:
    """The design-intent convention, offline (no CAD kernel): every part has an intent note; the features it names
    (`Features: lid.snap_rib, ...`) exist in `features()` so the viewer can highlight them, and the other way round."""
    out: list[Finding] = check_specs(root)
    for f in part_files(root):
        rel = f.relative_to(root)
        at = rel.as_posix()
        tree = ast.parse(f.read_text())
        doc = ast.get_docstring(tree)
        if not doc:
            out.append(Finding("features", f"{rel} has no design-intent note (module docstring: what the part does, its features, what drives them)", "warning", at))
            continue
        declared = declared_features(doc, f.stem)
        keys = _features_keys(tree) if has_features_function(tree) else None
        if declared and not has_features_function(tree):
            out.append(Finding("features", f"{rel} names features ({', '.join(declared)}) but has no features(): "
                               "add `def features(): return {name: shape}` so the viewer can highlight them", "warning", at))
        elif keys is not None:
            for k in keys:
                if not k.startswith(f"{f.stem}."):
                    out.append(Finding("features", f"{rel}: feature {k!r} should be named {f.stem}.<feature>", "warning", at))
            for n in declared:
                if n not in keys:
                    out.append(Finding("features", f"{rel}: the note names {n} but features() does not return it", "warning", at))
            for k in keys:
                if k not in declared:
                    out.append(Finding("features", f"{rel}: features() returns {k} but the note's `Features:` line does not name it", "warning", at))
    return out


def load_features(root: Path, log=print, only: str | None = None) -> dict[str, dict]:
    """{part: {feature name: shape}} from each part's optional `features()`, in the part's own frame.
    A feature is the geometry the name stands for (the standoff solids, the rib's volume): the viewer highlights it."""
    _sys_path(root)
    out: dict[str, dict] = {}
    for f in part_files(root):
        if only and f.stem != only:
            continue
        mod = _load_module(f, "part")
        if not hasattr(mod, "features"):
            continue
        try:
            feats = {k: v for k, v in mod.features().items() if v is not None}
        except Exception as e:  # a broken features() must not break the viewer
            log(f"features: {f.stem}: features() failed: {e}")
            continue
        if feats:
            out[f.stem] = feats
    return out
