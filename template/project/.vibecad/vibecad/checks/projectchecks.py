"""Project-specific checks: `[[checks.project]]` in project.toml names a command; exit code 0 passes.

    [[checks.project]]
    name = "topple"
    run = "python src/mechanical/checks/topple.py"
    inputs = ["src/mechanical/**", "src/system.toml"]   # optional; `./vibecad ci --base` skips the check when none changed
    description = "Lands on a face, never on the point"

The command runs through the shell from the project root, with the tooling's Python first on PATH (so `python` is
the one ./vibecad runs in, with build123d), `.vibecad/` and `src/mechanical/` on PYTHONPATH (so `import params`
and the project's parts import), and VIBECAD_ROOT (project root), VIBECAD_PYTHON (that interpreter).

Checks run at the same time, up to `[checks] jobs` (default: one per CPU, at most 4), so a check must not write a file
that another one reads; `jobs = 1` runs them one after another. Output is printed whole, in the order they are listed.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import changes, layout
from ..config import Config, ConfigError, ProjectCheck, load
from ..report import Finding


def names(root: Path) -> list[str]:
    """The project's own check names (empty if project.toml is missing or invalid: `./vibecad` reports that itself)."""
    try:
        return [c.name for c in load(root).checks.project]
    except (ConfigError, OSError):
        return []


def _glob(pattern: str) -> re.Pattern:
    """`**` crosses folders, `*` and `?` stay inside one; the pattern must match the whole repo-relative path."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def affected(check: ProjectCheck, files: list[str] | None) -> bool:
    """Whether CI should run it for these changed files (None: no usable base, so yes)."""
    if files is None or not check.inputs or any(re.search(changes.ALL, f) for f in files):  # the tooling or project.toml changed
        return True
    pats = [_glob(p) for p in check.inputs]
    return any(p.match(f) for f in files for p in pats)


MAX_JOBS = 4  # each may hold a CAD kernel and its meshes in memory


def jobs(cfg: Config) -> int:
    return cfg.checks.jobs or min(os.cpu_count() or 1, MAX_JOBS)


def run_many(root: Path, cfg: Config, names: list[str]) -> dict[str, list[Finding]]:
    """{name: findings} of these checks, run up to jobs(cfg) at a time and reported in the order given."""
    names = list(dict.fromkeys(names))
    with ThreadPoolExecutor(jobs(cfg)) as pool:  # threads: each only waits for its subprocess
        ran = pool.map(lambda n: _execute(root, cfg, n), names)
        return {n: _report(*r) for n, r in zip(names, ran)}


def _execute(root: Path, cfg: Config, name: str) -> tuple[ProjectCheck, subprocess.CompletedProcess]:
    check = next(c for c in cfg.checks.project if c.name == name)
    py = Path(sys.executable)
    env = {**os.environ, "VIBECAD_ROOT": str(root), "VIBECAD_PYTHON": str(py),
           "PATH": os.pathsep.join([str(py.parent), os.environ.get("PATH", "")]),
           "PYTHONPATH": os.pathsep.join(filter(None, [str(layout.HOME), str(layout.mechanical(root)), os.environ.get("PYTHONPATH")]))}
    return check, subprocess.run(check.run, shell=True, cwd=root, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def _report(check: ProjectCheck, r: subprocess.CompletedProcess) -> list[Finding]:
    out = r.stdout.strip()
    print(f"check {check.name}: `{check.run}` -> {'pass' if r.returncode == 0 else f'exit {r.returncode}'}")
    if out:
        print("\n".join(f"  {line}" for line in out.splitlines()))
    if r.returncode == 0:
        return []
    last = out.splitlines()[-1].strip() if out else "no output"
    return [Finding(check.name, f"`{check.run}` exited {r.returncode}: {last}")]
