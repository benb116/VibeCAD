"""`./vibecad check template`: is `.vibecad/` still what the template shipped?

Each template release carries `.vibecad/manifest.json`, a SHA-256 for every other file under `.vibecad/`
(made by `tools/vibecad_manifest.py` in the template repository). `.vibecad/` is template-owned and `copier update`
replaces it, so a local edit is lost or turns into a merge conflict. This warns about one while it is still cheap to
send upstream (skill `template-feedback`) or to undo. A warning only: it never fails a build.

The `scaffold/` folder is left out (Copier renders its file names). Standard library only; line endings are ignored, so a Windows checkout compares equal.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..report import Finding

NAME = "template"
MANIFEST = "manifest.json"


def _skipped(rel: Path) -> bool:
    # scaffold/ holds file names Copier renders ("[[ project_slug ]].kicad_pcb"), so they differ in every project
    return "__pycache__" in rel.parts or rel.parts[0] == "scaffold" or rel.suffix in (".pyc", ".pyo") or rel.as_posix() == MANIFEST


def compute(tooling: Path) -> dict[str, str]:
    """Relative path (to `.vibecad/`) -> SHA-256 of the content, line endings normalised."""
    out = {}
    for p in sorted(tooling.rglob("*")):
        rel = p.relative_to(tooling)
        if p.is_file() and not _skipped(rel):
            out[rel.as_posix()] = hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return out


def write(tooling: Path) -> Path:
    f = tooling / MANIFEST
    f.write_text(json.dumps({"files": compute(tooling)}, indent=1, sort_keys=True) + "\n", newline="\n")
    return f


def check(root: Path) -> list[Finding]:
    tooling = root / ".vibecad"
    f = tooling / MANIFEST
    if not f.exists():
        return [Finding(NAME, f".vibecad/{MANIFEST} is missing, so local changes to .vibecad/ cannot be detected (it ships with each tagged release; a project on an untagged template commit has none)", "warning", f".vibecad/{MANIFEST}")]
    shipped = json.loads(f.read_text())["files"]
    have = compute(tooling)
    fix = "`.vibecad/` is template-owned and `copier update` overwrites it: undo the change, or send it upstream (skill `template-feedback`)"
    out = [Finding(NAME, f".vibecad/{rel} was changed locally; {fix}", "warning", f".vibecad/{rel}") for rel in sorted(shipped) if rel in have and have[rel] != shipped[rel]]
    out += [Finding(NAME, f".vibecad/{rel} is missing locally; `copier update` would bring it back", "warning", f".vibecad/{rel}") for rel in sorted(shipped) if rel not in have]
    out += [Finding(NAME, f".vibecad/{rel} is not part of the template; `copier update` may remove it ({fix})", "warning", f".vibecad/{rel}") for rel in sorted(have) if rel not in shipped]
    return out
