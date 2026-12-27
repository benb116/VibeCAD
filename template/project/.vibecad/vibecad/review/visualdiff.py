"""Visual diff of a change against a base revision: at most MAX_IMAGES images, tables, and the viewer site.

    ./vibecad diff --base <ref> --out build/site [--url-base https://.../pr/12/]

Writes into --out: ``summary.md`` (the PR comment body), ``diff-1.png`` .., ``diff.json`` and the
static 3D viewer with before/after/changes models (see viewer.py). Nothing here is committed.

What is compared:
- Mechanical: every part and assembly node, as STEP built from the base and from the working tree.
  The geometric diff is a boolean of the two shapes (added volume green, removed red), so it works
  for any CAD backend that exports STEP.
- Board: ``src/electrical/generated/board_top.png`` at the base and now (the bot commits these).
- Schematic: ``src/electrical/generated/schematic.pdf`` at the base and now, one page rendered per sheet.
- Parameters (``src/system.toml``) and the BOM (``src/electrical/generated/bom.csv``) as tables.

Images are chosen, not dumped: the best one per domain first (mechanical, board, schematic), then
the next largest mechanical changes, up to MAX_IMAGES. A change nobody can see gets no image.
"""
from __future__ import annotations

import csv
import io
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from . import ecaddiff
from .. import layout
from ..mechanical import CONFIG_FILE, TREE_FILE
from .. import render as rnd  # noqa: E402
from . import walkthrough as review_mod  # noqa: E402

MAX_IMAGES = 3
TOL_MM3 = 1e-3          # volume below which a boolean result is numerical noise
TOL_MM = 1e-4           # position change below which a node has not moved
GREEN, RED, GREY = "#2da44e", "#d1242f", "#c8ccd1"
BEFORE_AFTER = ("#8aa4c8", "#8aa4c8")
# (new path, path before the `src/` and src/<discipline>/generated/ layout): the base may be an older revision
PCB_IMAGE = ("src/electrical/generated/board_top.png", "generated/images/board_top.png")
SCHEMATIC_PDF = ("src/electrical/generated/schematic.pdf", "generated/schematic.pdf")
BOM = ("src/electrical/generated/bom.csv", "generated/bom.csv")
OUTPUTS = ("images", "report", "viewer")
PARAMS = ("src/system.toml", "src/params/system.toml", "params/system.toml")


# ---------------------------------------------------------------- git helpers

def git(root: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def show(root: Path, ref: str, path: str | tuple[str, ...]) -> bytes | None:
    """File content at a revision; given several paths, the first that exists there."""
    for p in ([path] if isinstance(path, str) else path):
        r = subprocess.run(["git", "show", f"{ref}:{p}"], cwd=root, capture_output=True)
        if r.returncode == 0:
            return r.stdout
    return None


def run_between(root: Path, base_ref: str, head_ref: str, out: Path, url_base: str = "", log=print,
                only: set[str] | None = None) -> Result:
    """Diff two commits, leaving the working tree alone: the head is checked out into build/diff-head."""
    # Resolve both here: inside the head's checkout, "HEAD" would name the head commit.
    base, head = (git(root, "rev-parse", "--short", "--verify", f"{r}^{{commit}}").strip() for r in (base_ref, head_ref))
    wt = root / "build" / "diff-head"
    remove_worktree(root, wt)
    wt.parent.mkdir(parents=True, exist_ok=True)
    git(root, "worktree", "add", "--detach", str(wt), head)
    try:
        return run(wt, base, out.resolve(), url_base, log, tool=root, only=only)
    finally:
        remove_worktree(root, wt)


def build_base(root: Path, ref: str, tool: Path) -> Path:
    """Check the base out into build/diff-base and build its mechanical STEP files with `tool`'s tooling."""
    wt = root / "build" / "diff-base"
    remove_worktree(root, wt)
    wt.parent.mkdir(parents=True, exist_ok=True)
    git(root, "worktree", "add", "--detach", str(wt), ref)
    if layout.mechanical(wt).is_dir():
        # this checkout's tooling builds the base's sources (layout.py also reads the old, pre-`src/` layout)
        r = subprocess.run([sys.executable, str(tool / "vibecad"), "--root", str(wt),
                            "mechanical", "--no-check"], capture_output=True, text=True, cwd=wt)
        if r.returncode:
            (wt / "failed").write_text("")
            print(f"diff: the base ({ref}) mechanical build failed; treating its parts as missing.\n{r.stdout}{r.stderr}")
    return wt


def base_scenes_of(root: Path, ref: str, tool: Path) -> dict[str, dict]:
    """The base's built scenes. A commit never changes, so its build is kept under build/.cache/diff-base/
    (keyed by commit and tooling version, the three most recent)."""
    h = hashlib.sha256(git(root, "rev-parse", f"{ref}^{{commit}}").strip().encode())
    for f in [*sorted((tool / ".vibecad" / "vibecad").rglob("*.py")), tool / ".vibecad" / "requirements.txt"]:
        if f.exists():
            h.update(f.read_bytes())
    cache = tool / "build" / ".cache" / "diff-base" / h.hexdigest()[:16]
    if (cache / "ok").exists():
        os.utime(cache / "ok")
        return load_scenes(cache)
    wt = build_base(root, ref, tool)
    try:
        scenes = load_scenes(wt)
        if (wt / "build" / "mechanical").is_dir() and scenes:
            shutil.rmtree(cache, ignore_errors=True)
            shutil.copytree(wt / "build" / "mechanical", cache / "build" / "mechanical")
            shutil.copytree(layout.mechanical(wt) / "parts", layout.mechanical(cache) / "parts")
            if not (wt / "failed").exists():
                (cache / "ok").write_text(ref)
            for old in sorted(cache.parent.glob("*/ok"), key=lambda p: p.stat().st_mtime, reverse=True)[3:]:
                shutil.rmtree(old.parent, ignore_errors=True)
        return scenes
    finally:
        remove_worktree(root, wt)


def remove_worktree(root: Path, wt: Path) -> None:
    if wt.exists():
        git(root, "worktree", "remove", "--force", str(wt), check=False)
        shutil.rmtree(wt, ignore_errors=True)
    git(root, "worktree", "prune", check=False)


# ---------------------------------------------------------------- mechanical scenes

class Scene(dict):
    """{node: Shape}, plus the subassembly tree of an assembly that has one (see mechanical.flatten)."""
    tree: list | None = None
    pose: dict | None = None   # {"stem", "config", "configs"} of an assembly with CONFIGS (see mechanical.CONFIG_FILE)


def load_scenes(root: Path) -> dict[str, dict]:
    """Scenes of a built tree: parts (one node each) and assemblies (a node per key), as STEP shapes.
    Returns {scene: {node: Shape}}; assemblies are named ``assembly-<name>`` like their renders."""
    from build123d import import_step

    out = root / "build" / "mechanical"
    scenes: dict[str, dict] = {}
    parts = layout.mechanical(root) / "parts"
    for f in sorted(parts.glob("*.py")) if parts.is_dir() else []:
        step = out / f"{f.stem}.step"
        if not f.name.startswith("_") and step.exists():
            scenes[f.stem] = {f.stem: _named(import_step(str(step)), f.stem)}
    for d in sorted((out / "assemblies").glob("*")) if (out / "assemblies").is_dir() else []:
        nodes = Scene({s.stem: _named(import_step(str(s)), s.stem) for s in sorted(d.glob("*.step"))})
        if nodes:
            if (d / TREE_FILE).exists():
                nodes.tree = json.loads((d / TREE_FILE).read_text())
            if (d / CONFIG_FILE).exists():
                nodes.pose = json.loads((d / CONFIG_FILE).read_text())
            scenes[f"assembly-{d.name}"] = nodes
    return scenes


def _named(shape, name: str):
    shape.label = name
    return shape


def _vol(shape) -> float:
    return float(shape.volume) if shape is not None else 0.0


def _centre(shape) -> np.ndarray:
    c = shape.bounding_box().center()
    return np.array([c.X, c.Y, c.Z])


def _size(shape) -> np.ndarray:
    s = shape.bounding_box().size
    return np.array([s.X, s.Y, s.Z])


@dataclass
class NodeChange:
    name: str
    kind: str                      # added | removed | modified | moved
    base_vol: float = 0.0
    head_vol: float = 0.0
    added_vol: float = 0.0
    removed_vol: float = 0.0
    moved_mm: float = 0.0
    added: Any = None           # build123d shapes of the boolean diff, when available
    removed: Any = None


@dataclass
class SceneChange:
    name: str
    kind: str                      # added | removed | modified
    nodes: list[NodeChange] = field(default_factory=list)
    base_vol: float = 0.0
    head_vol: float = 0.0

    @property
    def changed_vol(self) -> float:
        return sum(n.added_vol + n.removed_vol for n in self.nodes)

    @property
    def score(self) -> float:
        """Share of the scene's volume that changed, 0 to 1 (or 1 for a move: the whole node moved)."""
        total = max(self.base_vol, self.head_vol, 1e-9)
        moved = sum(max(n.head_vol, n.base_vol) for n in self.nodes if n.kind == "moved")
        return min(1.0, max(self.changed_vol, moved) / total)


def _fingerprint(shape) -> tuple:
    """Vertices, edges, faces and volume, rounded. Equal for two builds of the same geometry."""
    r = lambda v: (round(v.X, 4), round(v.Y, 4), round(v.Z, 4))
    return (round(shape.volume, 3), sorted(r(v.center()) for v in shape.vertices()),
            sorted((str(e.geom_type), round(e.length, 4), r(e.center())) for e in shape.edges()),
            sorted((str(f.geom_type), round(f.area, 3), r(f.center())) for f in shape.faces()))


def _same(base, head) -> bool:
    try:
        return _fingerprint(base) == _fingerprint(head)
    except Exception:  # odd geometry: let the booleans decide
        return False


def diff_node(name: str, base, head) -> NodeChange | None:
    if base is None:
        return NodeChange(name, "added", head_vol=_vol(head), added_vol=_vol(head), added=head)
    if head is None:
        return NodeChange(name, "removed", base_vol=_vol(base), removed_vol=_vol(base), removed=base)
    if _same(base, head):  # far cheaper than the booleans below, and most nodes are unchanged
        return None
    bv, hv = _vol(base), _vol(head)
    moved = float(np.linalg.norm(_centre(head) - _centre(base)))
    same_size = np.allclose(_size(head), _size(base), atol=1e-4)
    nc = NodeChange(name, "modified", base_vol=bv, head_vol=hv)
    try:
        added, removed = head - base, base - head
        nc.added_vol, nc.removed_vol = _vol(added), _vol(removed)
        if nc.added_vol >= TOL_MM3:
            nc.added = added
        if nc.removed_vol >= TOL_MM3:
            nc.removed = removed
    except Exception:  # boolean failures on odd geometry: fall back to the volume change
        nc.added_vol, nc.removed_vol = max(hv - bv, 0.0), max(bv - hv, 0.0)
    if nc.added_vol < TOL_MM3 and nc.removed_vol < TOL_MM3:
        if moved < TOL_MM:
            return None
    if abs(bv - hv) < TOL_MM3 and moved >= TOL_MM and same_size:
        nc.kind, nc.moved_mm = "moved", moved
    return nc


def diff_scenes(base: dict[str, dict], head: dict[str, dict]) -> list[SceneChange]:
    changes: list[SceneChange] = []
    for name in sorted(set(base) | set(head)):
        b, h = base.get(name, {}), head.get(name, {})
        nodes = [n for k in sorted(set(b) | set(h)) if (n := diff_node(k, b.get(k), h.get(k)))]
        if not nodes:
            continue
        kind = "added" if name not in base else "removed" if name not in head else "modified"
        changes.append(SceneChange(name, kind, nodes, sum(_vol(s) for s in b.values()),
                                   sum(_vol(s) for s in h.values())))
    return changes


# ---------------------------------------------------------------- figures

def _fig(title: str):
    fig = plt.figure(figsize=(12, 4.6), dpi=100)
    fig.suptitle(title, x=0.01, ha="left", fontsize=13, fontweight="bold")
    return fig


def _save(fig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=100, facecolor="white", bbox_inches="tight", pad_inches=0.15,
                metadata={"Software": None})
    plt.close(fig)


def best_view(sc: SceneChange) -> str:
    """The named view in which the changed volume shows the most: projected area of the diff meshes."""
    meshes = [rnd.mesh(s) for n in sc.nodes for s in (n.added, n.removed) if s is not None]
    meshes = [(v, t) for v, t in meshes if len(t)]
    if not meshes:
        return "iso"
    best, best_area = "iso", -1.0
    for view in rnd.VIEWS:
        d, area = rnd.view_dir(view), 0.0
        for v, t in meshes:
            f = v[t]
            n = np.cross(f[:, 1] - f[:, 0], f[:, 2] - f[:, 0])
            area += float(np.abs(n @ d).sum()) / 2
        # a bias towards the isometric views: they read best for people, and a face-on view hides depth
        area *= 1.5 if view.startswith("iso") else 1.0
        if area > best_area:
            best, best_area = view, area
    return best


def mech_image(sc: SceneChange, base: dict, head: dict, path: Path, view: str | None = None) -> str:
    """Before, after and changes in one picture; one frame and one camera for all three panels."""
    view = view or best_view(sc)
    names = sorted(set(base) | set(head))
    pal = {n: rnd.PALETTE[i % len(rnd.PALETTE)] for i, n in enumerate(names)}
    frame = rnd.frame({**base, **head})
    ghosts = {f"ghost-{k}": v for k, v in head.items()}
    colors = {k: GREY for k in ghosts}
    alpha = {k: 0.3 for k in ghosts}
    changed = {}
    for n in sc.nodes:
        if n.added is not None:
            changed[f"added-{n.name}"], colors[f"added-{n.name}"] = n.added, GREEN
        if n.removed is not None:
            changed[f"removed-{n.name}"], colors[f"removed-{n.name}"] = n.removed, RED
    panels = [("Before", rnd.render_array(base, view, 440, bounds=frame, fallback=pal)),
              ("After", rnd.render_array(head, view, 440, bounds=frame, fallback=pal)),
              ("Changes", rnd.render_array({**ghosts, **changed}, view, 440, colors, alpha, bounds=frame))]
    fig = _fig(f"{sc.name}: {_one_line(sc)}")
    for i, (label, img) in enumerate(panels, 1):
        ax = fig.add_subplot(1, 3, i)
        ax.imshow(img)
        ax.set_title(label, fontsize=11)
        ax.axis("off")
    _save(fig, path)
    return view


def _one_line(sc: SceneChange) -> str:
    parts = []
    for n in sc.nodes:
        if n.kind == "moved":
            parts.append(f"{n.name} moved {n.moved_mm:.2f} mm")
        else:
            bits = [f"+{n.added_vol:.0f} mm³" if n.added_vol >= 0.5 else "", f"-{n.removed_vol:.0f} mm³" if n.removed_vol >= 0.5 else ""]
            parts.append(f"{n.name} {n.kind} {' '.join(b for b in bits if b)}".strip())
    return "; ".join(parts[:3]) + (" ..." if len(parts) > 3 else "")


def _rgb(img) -> np.ndarray:
    from PIL import Image

    if not isinstance(img, Image.Image):
        img = Image.open(io.BytesIO(img))
    return np.asarray(img.convert("RGB"))


def _fit(a: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    """Pad (white) or crop an image to shape so two revisions can be compared pixel for pixel."""
    out = np.full((*shape, 3), 255, dtype=np.uint8)
    h, w = min(shape[0], a.shape[0]), min(shape[1], a.shape[1])
    out[:h, :w] = a[:h, :w]
    return out


def pixel_diff(before: np.ndarray, after: np.ndarray, mode: str) -> tuple[np.ndarray, float]:
    """Third panel and the changed share of pixels. 'ink': dark-on-white drawings, added green and
    removed red. 'render': colour renders, changed pixels red over a faded copy of the new one."""
    shape = (max(before.shape[0], after.shape[0]), max(before.shape[1], after.shape[1]))
    b, a = _fit(before, shape), _fit(after, shape)
    if mode == "ink":
        ib, ia = b.min(axis=2) < 170, a.min(axis=2) < 170
        out = np.full(a.shape, 255, dtype=np.uint8)
        out[ib & ia] = (190, 190, 190)
        out[ia & ~ib] = (45, 164, 78)
        out[ib & ~ia] = (209, 36, 47)
        changed = (ia ^ ib)
        return out, float(changed.mean())
    changed = np.abs(b.astype(int) - a.astype(int)).max(axis=2) > 48
    out = (255 - (255 - a.astype(float)) * 0.35).astype(np.uint8)
    out[changed] = (209, 36, 47)
    return out, float(changed.mean())


def raster_image(title: str, before: np.ndarray, after: np.ndarray, mode: str, path: Path) -> float:
    third, share = pixel_diff(before, after, mode)
    shape = third.shape[:2]
    fig = _fig(title)
    for i, (label, img) in enumerate((("Before", _fit(before, shape)), ("After", _fit(after, shape)), ("Changes", third)), 1):
        ax = fig.add_subplot(1, 3, i)
        ax.imshow(img)
        ax.set_title(label, fontsize=11)
        ax.axis("off")
    _save(fig, path)
    return share


def pdf_pages(data: bytes | None, zoom: float = 1.4) -> list[np.ndarray]:
    if not data:
        return []
    import pymupdf as fitz  # PyMuPDF

    doc = fitz.open(stream=data, filetype="pdf")
    pages = []
    for p in doc:
        pix = p.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        pages.append(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].copy())
    return pages


# ---------------------------------------------------------------- tables

def _flat(d: dict, prefix: str = "") -> dict[str, object]:
    out: dict[str, object] = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(_flat(v, key + "."))
        else:
            out[key] = v
    return out


def params_changes(root: Path, base_ref: str) -> list[tuple[str, object, object]]:
    old = show(root, base_ref, PARAMS)
    f = root / PARAMS[0]
    a = _flat(tomllib.loads(old.decode())) if old else {}
    b = _flat(tomllib.loads(f.read_text())) if f.exists() else {}
    return [(k, a.get(k), b.get(k)) for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]


def bom_changes(root: Path, base_ref: str) -> list[tuple[str, str, str]]:
    def rows(text: str | None) -> dict[str, tuple[str, str]]:
        if not text:
            return {}
        out = {}
        for r in csv.DictReader(io.StringIO(text)):
            key = " | ".join(r.get(k, "") for k in ("Value", "Footprint", "MPN"))
            out[key] = (r.get("Qty", ""), r.get("Refs", ""))
        return out

    old = show(root, base_ref, BOM)
    f = root / BOM[0]
    a = rows(old.decode() if old else None)
    b = rows(f.read_text() if f.exists() else None)
    res = []
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k):
            res.append((k, _bomcell(a.get(k)), _bomcell(b.get(k))))
    return res


def _bomcell(v) -> str:
    return "none" if v is None else f"{v[0]} ({v[1]})" if v[1] else v[0]


def _fmt(v) -> str:
    return "none" if v is None else f"`{v}`"


# ---------------------------------------------------------------- orchestration

@dataclass
class Result:
    images: list[dict] = field(default_factory=list)
    scenes: list[SceneChange] = field(default_factory=list)
    params: list = field(default_factory=list)
    bom: list = field(default_factory=list)
    board_changed: float = 0.0
    schematic_pages: list = field(default_factory=list)
    walkthrough: str = ""                 # from .github/review.toml
    notes: list[str] = field(default_factory=list)   # problems with that file
    picked: bool = False                  # the images are the author's picks, not the automatic ones
    touched: dict = field(default_factory=dict)      # scene -> named features whose geometry the change overlaps
    ecad: list = field(default_factory=list)         # semantic board/schematic changes (ecaddiff.py)


def run(root: Path, base_ref: str, out: Path, url_base: str = "", log=print, tool: Path | None = None,
        only: set[str] | None = None) -> Result:
    """`only` limits what is written to some of OUTPUTS; the others are neither computed nor touched."""
    from .. import mechanical
    from . import viewer

    want = set(only or OUTPUTS)
    steps = 4 + ("images" in want) + ("viewer" in want)
    n = 0

    def step(text: str) -> None:  # `./vibecad watch` shows the latest of these while it builds
        nonlocal n
        n += 1
        log(f"diff: [{n}/{steps}] {text}")

    step("Comparing parameters and BOM")
    base_sha = git(root, "rev-parse", "--short", base_ref).strip()
    out.mkdir(parents=True, exist_ok=True)
    if "images" in want:
        for old in list(out.glob("diff-*.png")):
            old.unlink()
    res = Result()
    res.params = params_changes(root, base_ref)
    res.bom = bom_changes(root, base_ref)
    ecad_base: dict[str, bytes] = {}
    if want & {"viewer", "report"} and layout.electrical(root).is_dir():
        res.ecad, ecad_base = ecaddiff.compute(root, base_ref, layout.electrical(root))

    # Mechanical: build now and at the base, compare scene by scene.
    head_scenes: dict[str, dict] = {}
    base_scenes: dict[str, dict] = {}
    if (layout.mechanical(root)).is_dir():
        step("Building the mechanical parts")
        _, _, findings = mechanical.build_all(root, log=log)
        head_scenes = load_scenes(root)
    else:
        n += 1
    step(f"Building the base ({base_sha}) parts, or loading them from the cache")
    base_scenes = base_scenes_of(root, base_ref, tool or root)
    step("Comparing the models")
    res.scenes = diff_scenes(base_scenes, head_scenes)
    picks: list = []
    if want & {"images", "report"}:
        candidates = _mechanical_candidates(res.scenes, head_scenes)
        mech = sorted(candidates, key=lambda s: -s.score)

        # Board and schematic images from the committed generated files.
        pcb = _pcb_candidate(root, base_ref)
        sch = _schematic_candidate(root, base_ref)
        res.board_changed = pcb[0] if pcb else 0.0

        loaded = review_mod.load(root, base_ref)
        res.notes = list(loaded.notes)
        res.walkthrough = loaded.review.walkthrough if loaded.review else ""
        picks = _picked(root, base_ref, loaded, res.scenes, pcb, res.notes) if loaded.review and loaded.review.view else []
        res.picked = bool(picks)
        if not picks:
            if mech:
                picks.append(("mech", mech[0], None, ""))
            if pcb and pcb[0] > 0.0005:
                picks.append(("pcb", pcb, None, ""))
            if sch:
                picks.append(("sch", sch, None, ""))
            for s in mech[1:]:
                if len(picks) >= MAX_IMAGES:
                    break
                picks.append(("mech", s, None, ""))
        picks = picks[:MAX_IMAGES]
    if "images" in want:
        step("Rendering the comparison images")
        for i, (kind, item, view_opt, why) in enumerate(picks, 1):
            name = f"diff-{i}.png"
            if kind == "mech":
                view = mech_image(item, base_scenes.get(item.name, {}), head_scenes.get(item.name, {}), out / name, view_opt)
                res.images.append({"file": name, "kind": "mechanical", "title": item.name, "view": view,
                                   "caption": why or f"{item.name}: {_one_line(item)}"})
            elif kind == "pcb":
                share, before, after = item
                raster_image("Board, top", before, after, "render", out / name)
                res.images.append({"file": name, "kind": "board", "title": "board top",
                                   "caption": why or f"Board top render: {share * 100:.1f}% of pixels changed (red)"})
            else:
                share, page, before, after, count = item
                raster_image(f"Schematic, sheet {page + 1}", before, after, "ink", out / name)
                res.images.append({"file": name, "kind": "schematic", "title": f"sheet {page + 1}",
                                   "caption": why or f"Schematic sheet {page + 1} of {count}: new ink green, removed ink red"})
    # Named features the change touches, then the viewer with before/after/changes models.
    features = mechanical.load_features(root, log=lambda *_: None)
    touched = touched_features(res.scenes, features)
    res.touched = touched
    if "viewer" in want:
        step("Writing the viewer")
        viewer.build_site(root, out, head_scenes=head_scenes, base_scenes=base_scenes,
                          changes=res.scenes, base_label=base_sha, features=features, touched=touched,
                          ecad=ecad_view(root, base_ref, res.ecad, ecad_base))

    if "report" in want:
        (out / "summary.md").write_text(summary(res, base_sha, url_base))
        (out / "diff.json").write_text(json.dumps({
            "base": base_sha,
            "images": res.images,
            "scenes": [{"name": s.name, "kind": s.kind, "score": s.score,
                        "nodes": [{"name": n.name, "kind": n.kind, "added_mm3": n.added_vol,
                                   "removed_mm3": n.removed_vol, "moved_mm": n.moved_mm} for n in s.nodes]}
                       for s in res.scenes],
            "walkthrough": res.walkthrough,
            "picked_views": res.picked,
            "touched_features": res.touched,
            "electrical": res.ecad,
            "params": [{"key": k, "before": a, "after": b} for k, a, b in res.params],
            "bom": [{"line": k, "before": a, "after": b} for k, a, b in res.bom],
        }, indent=2, default=str))
    log(f"diff: {len(res.images)} image(s), {len(res.scenes)} changed scene(s), "
        f"{len(res.params)} parameter(s), {len(res.bom)} BOM line(s)")
    return res


def _mechanical_candidates(scenes: list[SceneChange], head: dict[str, dict]) -> list[SceneChange]:
    """Part scenes first; an assembly only when it shows a change no part scene already shows
    (a node that moved, or a node that exists only there)."""
    part_names = {s.name for s in scenes if not s.name.startswith("assembly-")}
    out = []
    for s in scenes:
        if s.name.startswith("assembly-"):
            novel = [n for n in s.nodes if n.kind in ("moved", "added", "removed") or n.name not in part_names]
            if not novel:
                continue
        out.append(s)
    return out


def _pcb_candidate(root: Path, base_ref: str):
    old, f = show(root, base_ref, PCB_IMAGE), root / PCB_IMAGE[0]
    if not old or not f.exists():
        return None
    before, after = _rgb(old), _rgb(f.read_bytes())
    _, share = pixel_diff(before, after, "render")
    return (share, before, after) if share > 0 else None


def _schematic_candidate(root: Path, base_ref: str, only_page: int | None = None):
    f = root / SCHEMATIC_PDF[0]
    old = show(root, base_ref, SCHEMATIC_PDF)
    if not old or not f.exists():
        return None
    b, a = pdf_pages(old), pdf_pages(f.read_bytes())
    blank = np.full((10, 10, 3), 255, dtype=np.uint8)
    best = None
    for i in range(max(len(a), len(b))):
        if only_page is not None and i != only_page:
            continue
        before, after = (b[i] if i < len(b) else blank), (a[i] if i < len(a) else blank)
        _, share = pixel_diff(before, after, "ink")
        if share > 0.0002 and (best is None or share > best[0]):
            best = (share, i, before, after, max(len(a), len(b)))
    return best


def _png(img: np.ndarray) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "PNG")
    return buf.getvalue()


def live_renders(root: Path, log=print) -> tuple[bytes, bytes] | None:
    """(board top PNG, schematic PDF) rendered now from the working tree, when its KiCad files have uncommitted edits:
    the committed renders are the bot's and lag behind them (`./vibecad watch`). None when the files are
    committed (the committed renders are right and keep the base and head renders from the same KiCad) or when
    kicad-cli is missing or fails."""
    from ..electrical import build as electrical

    ed = layout.electrical(root)
    dirty = subprocess.run(["git", "status", "--porcelain", "--", str(ed.relative_to(root))], cwd=root,
                           capture_output=True, text=True).stdout
    if not any(line[3:].strip().strip('"').endswith((".kicad_pcb", ".kicad_sch")) for line in dirty.splitlines()):
        return None
    try:
        sch, pcb = electrical.project_files(root)
        exe = electrical.kicad_cli()
        tmp = root / "build" / "diff-live"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        run = lambda *a: subprocess.run([*exe, *a], capture_output=True, text=True, check=True)  # noqa: E731
        run("pcb", "render", "--side", "top", "--quality", "basic", "--width", "1000", "--height", "1000",
            "-o", str(tmp / "board_top.png"), str(pcb))
        run("sch", "export", "pdf", "-o", str(tmp / "schematic.pdf"), str(sch))
        return (tmp / "board_top.png").read_bytes(), (tmp / "schematic.pdf").read_bytes()
    except (Exception, SystemExit) as e:  # noqa: BLE001  a missing or failing kicad-cli must not break the diff
        log(f"diff: could not render the uncommitted KiCad files ({e}); using the committed renders")
        return None


def ecad_view(root: Path, base_ref: str, changes: list, base_files: dict[str, bytes]) -> dict | None:
    """What the viewer's Changes mode for Board and Schematic needs: the base's KiCad files (shown with KiCanvas
    as "Before"), the semantic changes, and the pixel diffs of the committed renders at full size (name -> PNG)."""
    images: dict[str, bytes] = {}
    live = live_renders(root) if changes else None
    old_png, old_pdf = show(root, base_ref, PCB_IMAGE), show(root, base_ref, SCHEMATIC_PDF)
    f_png, f_pdf = root / PCB_IMAGE[0], root / SCHEMATIC_PDF[0]
    new_png = live[0] if live else f_png.read_bytes() if f_png.exists() else None
    new_pdf = live[1] if live else f_pdf.read_bytes() if f_pdf.exists() else None
    if old_png and new_png:
        before, after = _rgb(old_png), _rgb(new_png)
        third, share = pixel_diff(before, after, "render")
        if share > 0:
            images["diff-board.png"] = _png(third)
    if old_pdf and new_pdf:
        b, a = pdf_pages(old_pdf, 2.0), pdf_pages(new_pdf, 2.0)
        blank = np.full((10, 10, 3), 255, dtype=np.uint8)
        for i in range(max(len(a), len(b))):
            before, after = (b[i] if i < len(b) else blank), (a[i] if i < len(a) else blank)
            third, share = pixel_diff(before, after, "ink")
            if share > 0.0002:
                images[f"diff-sheet-{i + 1}.png"] = _png(third)
    if not (changes or images):
        return None                      # nothing changed on the electrical side: no Before / Changes controls
    return {"changes": changes, "base_files": base_files, "images": images}


def _picked(root: Path, base_ref: str, loaded, scenes: list[SceneChange], pcb, notes: list[str]) -> list:
    """Picks from .github/review.toml, in the author's order. A view that cannot be shown is noted and skipped."""
    by_name = {s.name: s for s in scenes}
    picks: list = []
    for v in loaded.review.view[:review_mod.MAX_VIEWS]:
        if v.view and v.view not in rnd.VIEWS:
            v = v.model_copy(update={"view": None})
        if v.kind == "mechanical":
            sc = by_name.get(v.scene or "")
            if sc is None:
                notes.append(f"view of `{v.scene}`: no part or assembly of that name changed (changed: "
                             f"{', '.join(f'`{n}`' for n in by_name) or 'none'}); skipped")
                continue
            picks.append(("mech", sc, v.view, v.caption))
        elif v.kind == "board":
            if pcb is None:
                notes.append("board view: the board render did not change; skipped")
                continue
            picks.append(("pcb", pcb, None, v.caption))
        else:
            item = _schematic_candidate(root, base_ref, v.sheet - 1 if v.sheet else None)
            if item is None:
                notes.append(f"schematic view{f' of sheet {v.sheet}' if v.sheet else ''}: nothing changed there; skipped")
                continue
            picks.append(("sch", item, None, v.caption))
    return picks


def touched_features(scenes: list[SceneChange], features: dict[str, dict]) -> dict[str, list[str]]:
    """Named features whose bounding box overlaps added or removed volume of the same part (part scenes only:
    a feature is in the part's own frame)."""
    out: dict[str, list[str]] = {}
    for sc in scenes:
        feats = features.get(sc.name)
        if not feats:
            continue
        boxes = [s.bounding_box() for n in sc.nodes for s in (n.added, n.removed) if s is not None]
        moved = any(n.kind == "moved" for n in sc.nodes)
        hit = []
        for name, shape in feats.items():
            fb = shape.bounding_box()
            if moved or any(_overlap(fb, b) for b in boxes):
                hit.append(name)
        if hit:
            out[sc.name] = hit
    return out


def _overlap(a, b, tol: float = 1e-6) -> bool:
    return (a.min.X <= b.max.X + tol and b.min.X <= a.max.X + tol and a.min.Y <= b.max.Y + tol and b.min.Y <= a.max.Y + tol
            and a.min.Z <= b.max.Z + tol and b.min.Z <= a.max.Z + tol)


def collapsed(title: str, body: list[str], open_: bool = False) -> list[str]:
    """A <details> block for the PR comment; blank lines keep the markdown inside it rendering."""
    return [f"<details{' open' if open_ else ''}><summary>{title}</summary>", "", *body, "", "</details>", ""]


def summary(res: Result, base_sha: str, url_base: str) -> str:
    lines = ["### Visual diff", ""]
    if res.walkthrough:
        lines += ["**What changed and why**", "", res.walkthrough, ""]
    if res.notes:
        lines += ["> " + n for n in res.notes] + [""]
    if not (res.images or res.scenes or res.params or res.bom or res.ecad):
        return ("### Visual diff\n\nNo visible change to the parts, board, schematic, parameters or BOM "
                f"since `{base_sha}`.\n")
    # Large sections (pictures, tables, lists) are collapsed so the comment opens short; the viewer link
    # and the one-line counts in each summary stay visible.
    if res.images:
        body = []
        for im in res.images:
            body += [f"![{im['caption']}]({url_base}{im['file']})", f"<sub>{im['caption']}</sub>", ""]
        lines += collapsed(f"Pictures ({len(res.images)})", body[:-1])
    if res.scenes:
        body = ["| Part | Change | Added | Removed |", "| --- | --- | --- | --- |"]
        for s in res.scenes:
            for n in s.nodes:
                what = f"moved {n.moved_mm:.2f} mm" if n.kind == "moved" else n.kind
                body.append(f"| {s.name}{'' if s.name == n.name else ' / ' + n.name} | {what} | "
                            f"{n.added_vol:.0f} mm³ | {n.removed_vol:.0f} mm³ |")
        lines += collapsed(f"Parts ({len(body) - 2} changed)", body)
    if res.touched:
        body = [f"- `{scene}`: " + ", ".join(f"`{n}`" for n in names) for scene, names in sorted(res.touched.items())]
        lines += collapsed(f"Named features touched ({sum(len(v) for v in res.touched.values())})", body)
    if res.ecad:
        body = [f"- **{c['domain']}** `{c['file']}`: {c['text']}" for c in res.ecad]
        lines += collapsed(f"Board and schematic ({len(res.ecad)} changed)", body)
    if res.params:
        body = ["| Key | Before | After |", "| --- | --- | --- |"]
        body += [f"| `{k}` | {_fmt(a)} | {_fmt(b)} |" for k, a, b in res.params]
        lines += collapsed(f"Parameters ({len(res.params)} changed)", body)
    if res.bom:
        body = ["| Line (value, footprint, MPN) | Before | After |", "| --- | --- | --- |"]
        body += [f"| {k} | {a} | {b} |" for k, a, b in res.bom]
        lines += collapsed(f"BOM ({len(res.bom)} lines changed)", body)
    # Open on a scene where a named feature changed when there is one, else on the first changed scene.
    if res.ecad and not res.scenes:
        tab = "board" if any(c["domain"] == "board" for c in res.ecad) else "schematic"
        lines += [f"[Open the board and schematic viewer]({url_base}index.html#tab={tab}&emode=diff) to compare before and after "
                  f"(base `{base_sha}`).", ""]
        return "\n".join(lines)
    first = next((sc.name for sc in res.scenes if sc.name in res.touched), res.scenes[0].name if res.scenes else "")
    link = f"{url_base}index.html" + (f"#scene={first}&mode=diff" if first else "")
    if first in res.touched:
        link += f"&feature={res.touched[first][0]}"
    lines += [f"[Open the 3D viewer]({link}) to orbit, section, measure and compare before and after "
              f"(base `{base_sha}`).", ""]
    return "\n".join(lines)
