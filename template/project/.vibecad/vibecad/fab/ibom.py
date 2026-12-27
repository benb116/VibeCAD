"""Interactive HTML BOM for hand assembly, using InteractiveHtmlBom (MIT, pip: InteractiveHtmlBom).

iBOM reads the board through KiCad's `pcbnew` Python module, which is not on PyPI: it ships with
KiCad's own Python (the system Python in CI's KiCad image). So this runs iBOM's command line in an
interpreter that can `import pcbnew`, and points it at the iBOM package from the project's
venv (installed with --no-deps from .vibecad/requirements-nodeps.txt: its wxPython dependency is only for the KiCad GUI).
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

from ..report import Finding

NAME = "ibom"
FIELDS = "Value,Footprint,MPN,LCSC"  # shown as columns, when the footprint has them
GROUP = "Value,Footprint"
KICAD_PYTHONS = (  # where KiCad bundles its Python when the system one has no pcbnew
    "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3",
    "C:/Program Files/KiCad/10.0/bin/python.exe",
    "C:/Program Files/KiCad/9.0/bin/python.exe",
)


def _can_import(py: str, module: str) -> bool:
    return subprocess.run([py, "-c", f"import {module}"], capture_output=True).returncode == 0


def find_python() -> str | None:
    """An interpreter that can import pcbnew: $IBOM_PYTHON, then the usual suspects."""
    explicit = os.environ.get("IBOM_PYTHON")
    if explicit:   # an explicit choice is authoritative: no fallback to other interpreters
        return explicit if (Path(explicit).exists() or shutil.which(explicit)) and _can_import(explicit, "pcbnew") else None
    cands = [sys.executable, shutil.which("python3"), "/usr/bin/python3", *KICAD_PYTHONS]
    seen: set[str] = set()
    for c in cands:
        if c and c not in seen:
            seen.add(c)
            if Path(c).exists() or shutil.which(c):
                if _can_import(c, "pcbnew"):
                    return c
    return None


def package_dir() -> Path | None:
    """Directory that contains the InteractiveHtmlBom package (to put on PYTHONPATH)."""
    spec = importlib.util.find_spec("InteractiveHtmlBom")
    return Path(spec.origin).parent.parent if spec and spec.origin else None


def command(py: str, pcb: Path, out_dir: Path, name: str) -> list[str]:
    return [py, "-m", "InteractiveHtmlBom.generate_interactive_bom", str(pcb),
            "--no-browser", "--dest-dir", str(out_dir), "--name-format", name,
            "--include-tracks", "--include-nets",
            "--show-fields", FIELDS, "--group-fields", GROUP, "--checkboxes", "Sourced,Placed"]


def build(pcb: Path, out_dir: Path, name: str = "ibom") -> list[Finding]:
    """Write `<out_dir>/<name>.html`. A missing pcbnew or package is a warning, not a failure."""
    pkg = package_dir()
    if pkg is None:
        return [Finding(NAME, "InteractiveHtmlBom is not installed (pip install --no-deps -r .vibecad/requirements-nodeps.txt); "
                              "no interactive BOM written", "warning")]
    py = find_python()
    if py is None:
        return [Finding(NAME, "no Python with KiCad's pcbnew module found (installing KiCad with `.vibecad/setup --add kicad` gives one; or set IBOM_PYTHON); "
                              "no interactive BOM written", "warning")]
    out_dir.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "INTERACTIVE_HTML_BOM_NO_DISPLAY": "1",
           "PYTHONPATH": os.pathsep.join(filter(None, [str(pkg), os.environ.get("PYTHONPATH")]))}
    cmd = command(py, pcb, out_dir, name)
    print("+", " ".join(cmd))
    r = subprocess.run(cmd, env=env, cwd=out_dir)
    html = out_dir / f"{name}.html"
    if r.returncode or not html.is_file():
        return [Finding(NAME, f"InteractiveHtmlBom failed ({r.returncode}); see its output above")]
    return []
