"""Static 3D viewer: STEP -> glTF for every part and assembly, plus the page that shows them.

    ./vibecad viewer --out build/site

The output is plain files (index.html, manifest.json, models/), so any static host serves it; CI
publishes it to GitHub Pages per PR (see .github/workflows/build.yml). With a base revision
(./vibecad diff) it also holds the "before" models and, for every changed scene, a model of the
geometric diff (added volume green, removed red), which the page shows in its Changes mode.

The viewer is view-only for now: orbit, hide and select parts (grouped by subassembly when the assembly is nested), section (with filled cut faces), measure, before/after, and highlight a named
feature (`features()` in a part file, see the mechanical-design skill). The Board and
Schematic tabs show the KiCad files with KiCanvas (vendored, MIT), so nothing is fetched from a
third party. Comments that
become a GitHub review are the next step (docs/roadmap.md, anchored comments).
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from .. import layout

ASSETS = Path(__file__).resolve().parent / "viewer_assets"
DEFLECTION_MM = 0.05  # linear deflection of the tessellation; angular below
ANGULAR = 0.2


def _glb(path: Path, name: str, shapes: dict) -> None:
    from build123d import Compound, export_gltf

    path.parent.mkdir(parents=True, exist_ok=True)
    children = []
    for k, s in shapes.items():
        s.label = k  # the node name the page lists
        children.append(s)
    export_gltf(Compound(children=children, label=name), str(path), binary=True,
                linear_deflection=DEFLECTION_MM, angular_deflection=ANGULAR)


def _merge(shapes: list):
    from build123d import Compound

    return Compound(children=list(shapes)) if shapes else None


def _copy_electrical(root: Path, out: Path) -> dict:
    """Copy the KiCad board and schematic sheets into the site for the KiCanvas tabs."""
    dest = out / "electrical"
    shutil.rmtree(dest, ignore_errors=True)
    src = layout.electrical(root)
    pcbs = sorted(src.glob("*.kicad_pcb"))
    schs = sorted(src.glob("*.kicad_sch"))
    if not (pcbs or schs):
        return {}
    dest.mkdir(parents=True)
    for f in pcbs[:1] + schs:
        shutil.copy2(f, dest / f.name)
    # The root sheet is the one named like the project file; KiCanvas finds sub-sheets among the sources.
    pro = next(iter(sorted(src.glob("*.kicad_pro"))), None)
    root_sch = (pro.stem + ".kicad_sch") if pro else None
    schs.sort(key=lambda f: f.name != root_sch)
    return {"board": f"electrical/{pcbs[0].name}" if pcbs else None,
            "schematic": [f"electrical/{f.name}" for f in schs]}


def _write_ecad_diff(out: Path, ecad: dict, base_label: str, head: dict) -> dict:
    """The Before side (the base's KiCad files), the pixel diffs and the semantic list, for the Changes mode."""
    dest = out / "electrical"
    base = ecad.get("base_files", {})
    for name, data in base.items():
        (dest / "base").mkdir(exist_ok=True)
        (dest / "base" / name).write_bytes(data)
    for name, data in ecad.get("images", {}).items():
        (dest / name).write_bytes(data)
    root_sch = head["schematic"][0].rsplit("/", 1)[-1] if head.get("schematic") else None   # the head's root sheet
    schs = sorted((n for n in base if n.endswith(".kicad_sch")), key=lambda n: n != root_sch)
    pcb = next((n for n in sorted(base) if n.endswith(".kicad_pcb")), None)
    return {"base": {"board": f"electrical/base/{pcb}" if pcb else None,
                     "schematic": [f"electrical/base/{n}" for n in schs]},
            "diff": {"label": base_label, "changes": ecad.get("changes", []),
                     "images": sorted(ecad.get("images", {}))}}


def _leaves(tree: list) -> set:
    return {leaf for n in tree for leaf in (_leaves(n["children"]) if isinstance(n, dict) else {n})}


def merge_trees(head: list, base: list) -> list:
    """The head's tree plus the parts only the base has, each in the subassembly it was in, because the page lists both."""
    have = _leaves(head)

    def add(out: list, extra: list) -> list:
        groups = {n["name"]: n for n in out if isinstance(n, dict)}
        for n in extra:
            if not isinstance(n, dict):
                if n not in have:
                    out.append(n)
            elif _leaves([n]) - have:
                if n["name"] not in groups:
                    groups[n["name"]] = {"name": n["name"], "children": []}
                    out.append(groups[n["name"]])
                add(groups[n["name"]]["children"], n["children"])
        return out

    return add(json.loads(json.dumps(head)), base)


def _models_hash(models: Path) -> str:
    """Short content hash of every model, so the page can cache-bust model URLs (Pages caches for minutes)."""
    h = hashlib.sha256()
    for f in sorted(models.rglob("*.glb")):
        h.update(f.relative_to(models).as_posix().encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:10]


def build_site(root: Path, out: Path, head_scenes: dict, base_scenes: dict | None = None,
               changes: list | None = None, base_label: str = "", features: dict | None = None,
               touched: dict | None = None, ecad: dict | None = None) -> dict:
    """Write the viewer page, manifest and models into out. Returns the manifest."""
    out.mkdir(parents=True, exist_ok=True)
    models = out / "models"
    shutil.rmtree(models, ignore_errors=True)
    changed = {c.name: c for c in (changes or [])}
    base_scenes = base_scenes or {}
    scenes = []
    for name in sorted(set(head_scenes) | set(base_scenes)):
        entry = {"name": name, "kind": "assembly" if name.startswith("assembly-") else "part",
                 "nodes": sorted(set(head_scenes.get(name, {})) | set(base_scenes.get(name, {})))}
        trees = [getattr(s.get(name), "tree", None) for s in (head_scenes, base_scenes)]
        if any(trees):  # a flat side's tree is its list of parts
            entry["tree"] = merge_trees(*(t or sorted(s.get(name, {})) for t, s in zip(trees, (head_scenes, base_scenes))))
        pose = next((p for p in (getattr(s.get(name), "pose", None) for s in (head_scenes, base_scenes)) if p), None)
        if pose:  # an assembly with CONFIGS: the page lists the stem once and switches between its poses
            from ..mechanical import scene_name
            stem = pose["stem"]
            entry["pose"] = pose["config"]
            entry["poses"] = [{"name": c, "scene": f"assembly-{scene_name(stem, c, i)}"} for i, c in enumerate(pose["configs"])]
            if name != entry["poses"][0]["scene"]:
                entry["pose_of"] = entry["poses"][0]["scene"]
        if name in head_scenes:
            _glb(models / "head" / f"{name}.glb", name, head_scenes[name])
            entry["head"] = True
        if name in base_scenes and (changes is not None):
            _glb(models / "base" / f"{name}.glb", name, base_scenes[name])
            entry["base"] = True
        feats = (features or {}).get(name)
        if feats and name in head_scenes:
            # Named features (`features()` in the part file): one glTF, node f<i> for the i-th name, because
            # glTF loaders strip dots from node names. The page highlights the chosen one over the part.
            names = list(feats)
            _glb(models / "head" / f"{name}.features.glb", name, {f"f{i}": feats[n] for i, n in enumerate(names)})
            entry["features"] = [{"name": n, "touched": n in (touched or {}).get(name, [])} for n in names]
        if name in changed:
            sc = changed[name]
            groups = {
                "context": _merge(list(head_scenes.get(name, {}).values()) or list(base_scenes.get(name, {}).values())),
                "added": _merge([n.added for n in sc.nodes if n.added is not None]),
                "removed": _merge([n.removed for n in sc.nodes if n.removed is not None]),
            }
            _glb(models / "diff" / f"{name}.glb", name, {k: v for k, v in groups.items() if v is not None})
            entry["diff"] = True
            entry["changes"] = [{"node": n.name, "kind": n.kind, "added_mm3": round(n.added_vol, 1),
                                 "removed_mm3": round(n.removed_vol, 1), "moved_mm": round(n.moved_mm, 3)}
                                for n in sc.nodes]
        scenes.append(entry)
    electrical = _copy_electrical(root, out)
    if ecad and electrical:
        electrical.update(_write_ecad_diff(out, ecad, base_label, electrical))
    manifest = {"base": base_label, "scenes": scenes, "electrical": electrical,
                "build": _models_hash(models)}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    for name in ("index.html", "viewer.css"):
        shutil.copy2(ASSETS / name, out / name)
    for name in ("js", "vendor"):
        shutil.rmtree(out / name, ignore_errors=True)
        shutil.copytree(ASSETS / name, out / name)
    return manifest


def run(root: Path, out: Path, log=print) -> dict:
    from .. import mechanical
    from . import visualdiff

    if not (layout.mechanical(root)).is_dir():
        raise SystemExit("no src/mechanical/ directory: nothing to show in the viewer")
    mechanical.build_all(root, log=lambda *_: None)
    manifest = build_site(root, out, visualdiff.load_scenes(root), features=mechanical.load_features(root, log=log))
    log(f"viewer: {len(manifest['scenes'])} scene(s) written to {out}")
    return manifest
