"""outputs.toml manifest and staleness of committed documentation outputs."""
from __future__ import annotations

import glob
import hashlib
import json
import tomllib
from dataclasses import dataclass
from pathlib import Path

from ..report import Finding

NAME = "stale-outputs"
MANIFEST = ".github/outputs-manifest.json"


@dataclass
class Output:
    path: str
    kind: str
    inputs: list[str]
    run: str
    needs: str = ""
    exclude: tuple[str, ...] = ()  # patterns taken out of inputs


def manifest_file(root: Path) -> Path:
    return root / ".github" / "outputs.toml"


def load(root: Path) -> list[Output]:
    f = manifest_file(root)
    data = tomllib.loads(f.read_text())
    from .. import config
    board = not (root / "project.toml").exists() or config.load(root).electrical.tool != "none"
    outs = []
    for o in data.get("output", []):
        if o.get("kind") not in ("docs", "fab"):
            raise ValueError(f"{f}: output {o.get('path')!r} needs kind = \"docs\" or \"fab\"")
        if o.get("needs") == "electrical" and not board:
            continue
        outs.append(Output(o["path"], o["kind"], list(o["inputs"]), o["run"], o.get("needs", ""), tuple(o.get("exclude", ()))))
    return outs


def expand(root: Path, patterns: list[str]) -> list[Path]:
    files: set[Path] = set()
    for pat in patterns:
        for m in glob.glob(str(root / pat), recursive=True):
            p = Path(m)
            # untracked bytecode caches depend on mtime and Python version: never an input
            if "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo"):
                continue
            # outputs live in src/<discipline>/generated/: a `src/mechanical/**` input must not include them
            if p.is_file() and ("generated" in pat or "generated" not in p.relative_to(root).parts):
                files.add(p)
    return sorted(files)


def inputs_hash(root: Path, out: Output) -> str:
    h = hashlib.sha256()
    h.update(out.run.encode())
    for f in sorted(set(expand(root, out.inputs)) - set(expand(root, list(out.exclude)))):
        h.update(f.relative_to(root).as_posix().encode() + b"\0")
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def read_manifest(root: Path) -> dict[str, str]:
    f = root / MANIFEST
    return json.loads(f.read_text()) if f.exists() else {}


def write_manifest(root: Path, data: dict[str, str]) -> None:
    f = root / MANIFEST
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def status(root: Path, out: Output, manifest: dict[str, str]) -> str:
    """fresh | stale | missing"""
    if not expand(root, [out.path]) and not (manifest.get(out.path) == inputs_hash(root, out) and glob.has_magic(out.path)):
        return "missing"  # a pattern that matched nothing last time it was built (no parts yet) is not missing
    return "fresh" if manifest.get(out.path) == inputs_hash(root, out) else "stale"


def check(root: Path) -> list[Finding]:
    manifest = read_manifest(root)
    findings = []
    for o in load(root):
        if o.kind != "docs":
            continue
        s = status(root, o, manifest)
        if s != "fresh":
            findings.append(Finding(NAME, f"{o.path} is {s}: run `./vibecad docs` and commit the result", file=o.path))
    return findings


def refresh(root: Path, outs: list[Output]) -> None:
    m = read_manifest(root)
    for o in outs:
        m[o.path] = inputs_hash(root, o)
    write_manifest(root, m)


def domain(o: Output) -> str:
    """Which CI job builds this output: `electrical`, `mechanical`, or `other` (small, built where the commit is made)."""
    w = o.run.split()
    return w[1] if len(w) > 1 and w[0] == "./vibecad" and w[1] in ("electrical", "mechanical") else "other"


def merge_manifests(root: Path, fragments: list[Path]) -> list[str]:
    """Fold per-job manifests into the committed one: from each fragment take the entries it changed.

    Each CI job refreshes (`docs --domain D --adopt`) only its own outputs, so fragments never overlap.
    """
    base = read_manifest(root)
    merged = dict(base)
    for f in fragments:
        for k, v in json.loads(f.read_text()).items():
            if v != base.get(k):
                merged[k] = v
    write_manifest(root, merged)
    return sorted(k for k in merged if merged[k] != base.get(k))
