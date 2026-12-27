"""`./vibecad status --brief`: the session-start summary, standard library only.

The hook runs this before anything is installed (a fresh clone, a cloud session), so it must not import pydantic,
YAML, numpy or build123d, and it must stay fast: git and a few file reads, no builds, no checks. Whether the next
release would pass is the full `./vibecad status` (it runs the checks).

If the tooling's Python packages are missing it says so, so the agent sees what to do instead of silence.
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
from pathlib import Path

ITEMS = 5
_PR = re.compile(r"\(#(\d+)\)\s*$")
_MERGE = re.compile(r"^Merge pull request #(\d+) from \S+")


def _git(root: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def tooling_installed(root: Path) -> bool:
    """The packages ./vibecad needs are in the project's .venv (made by .vibecad/setup) or in this interpreter."""
    if (root / ".venv").is_dir():
        return True
    return all(importlib.util.find_spec(m) is not None for m in ("pydantic", "yaml", "numpy"))


def _project_name(root: Path) -> str:
    try:
        import tomllib  # 3.11+: the session hook runs with the system python3, which may be older
    except ImportError:
        return root.name
    try:
        return tomllib.loads((root / "project.toml").read_text()).get("project", {}).get("name") or root.name
    except (OSError, tomllib.TOMLDecodeError):
        return root.name


def _merged(root: Path, rng: str) -> list[str]:
    out = _git(root, "log", "--first-parent", "--format=%s%x1f%b%x1e", rng)
    items = []
    for rec in out.split("\x1e"):
        if not rec.strip():
            continue
        subj, _, body = rec.strip("\n").partition("\x1f")
        if _MERGE.match(subj):
            subj = next((ln.strip() for ln in body.splitlines() if ln.strip()), subj)
        items.append(_PR.sub("", subj).strip())
    return items


def render(root: Path) -> str:
    head = _git(root, "rev-parse", "--short", "HEAD")
    if not head:
        return f"VibeCAD status for {_project_name(root)}: not a git repository (or no commits yet), so no release status.\n"
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD") or "?"
    out = [f"VibeCAD status for {_project_name(root)} (HEAD {head} on {branch})", ""]
    if not tooling_installed(root):
        out += ["Tooling not installed: run `.vibecad/setup` (it makes .venv, which ./vibecad uses) before any build or check.", ""]
    last = _git(root, "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*")
    rng = f"{last}..HEAD" if last else "HEAD"
    n = _git(root, "rev-list", "--count", rng)
    out.append(f"{branch}: last {last or 'no release yet'}; {n or 0} commit(s) since")
    merged = _merged(root, rng)
    if merged:
        out.append("  merged since:")
        out += [f"    - {m}" for m in merged[:ITEMS]]
        if len(merged) > ITEMS:
            out.append(f"    ... and {len(merged) - ITEMS} more")
    if last:
        names = sorted({Path(p).stem for p in _git(root, "diff", "--name-only", f"{last}..HEAD", "--", "docs/decisions").splitlines()})
        if names:
            out.append("  decisions touched since: " + ", ".join(names[:ITEMS]) + (f" ... and {len(names) - ITEMS} more" if len(names) > ITEMS else ""))
    out += ["", "Whether the next release would pass, and the open waivers: `./vibecad status` (runs the checks, takes a while)."]
    return "\n".join(out) + "\n"


def main(root: Path) -> int:
    print(render(root), end="")
    return 0
