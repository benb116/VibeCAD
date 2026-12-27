"""Electrical build with kicad-cli (KiCad 10): ERC, DRC, schematic PDF, BOM, board STEP, renders."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .. import config, env, layout
from . import kicad_reports
from ..report import Finding

NAME = "electrical"
STEPS = ("erc", "drc", "netlist", "schematic-pdf", "bom", "board-step", "renders")
BOM_FIELDS = "Reference,Value,Footprint,${QUANTITY},MPN"
BOM_LABELS = "Refs,Value,Footprint,Qty,MPN"
BOM_GROUP = "Value,Footprint,MPN"


class KiCadMissing(Exception):
    pass


def kicad_cli() -> list[str]:
    """kicad-cli as an argv prefix: a local install if there is one ($KICAD_CLI, PATH, macOS app, Flatpak)."""
    exe = env.find_kicad_cli()
    if not exe:
        raise KiCadMissing("kicad-cli not found. Install KiCad or run `.vibecad/setup --add kicad` (set KICAD_CLI to use one in a custom place).")
    status, msg = env.kicad_status(exe)
    if status == "error":
        raise KiCadMissing(msg)
    if status == "warn":
        print(f"electrical: warning: {msg}")
    return exe


def _run(cmd: list[str], allow_fail=False) -> int:
    print("+", " ".join(cmd))
    r = subprocess.run(cmd)
    if r.returncode and not allow_fail:
        raise SystemExit(f"command failed ({r.returncode}): {cmd[0]} {cmd[1]} {cmd[2]}")
    return r.returncode


def project_files(root: Path) -> tuple[Path, Path]:
    pcb = next(iter(sorted((layout.electrical(root)).glob("*.kicad_pcb"))), None)
    sch = next(iter(sorted((layout.electrical(root)).glob("*.kicad_sch"))), None)
    if pcb is None or sch is None:
        raise SystemExit("src/electrical/ needs a .kicad_sch and a .kicad_pcb")
    return sch, pcb


def add_board(root: Path, house: str | None = None) -> list[str]:
    """Add the blank KiCad project (from .vibecad/scaffold/electrical) and switch `[electrical] tool` to kicad."""
    import re
    import shutil

    if house is not None and house not in config.BOARD_HOUSES:
        raise SystemExit(f"unknown board house {house!r}; one of: {', '.join(sorted(config.BOARD_HOUSES))}")
    src, dst = layout.HOME / "scaffold" / "electrical", layout.electrical(root)
    if dst.exists():
        raise SystemExit("src/electrical/ already exists; nothing to add")
    if not src.is_dir():
        raise SystemExit(".vibecad/scaffold/electrical is missing; run `copier update` or copy it from the template")
    shutil.copytree(src, dst)
    pt = root / "project.toml"
    text = pt.read_text()
    new = re.sub(r'(?m)^(tool\s*=\s*)"none"', r'\1"kicad"', text, count=1)
    if house:
        new = re.sub(r'(?m)^(board_house\s*=\s*)"[^"]*"', rf'\1"{house}"', new, count=1)
    pt.write_text(new)
    lines = [f"added {dst.relative_to(root)}/ and set [electrical] tool = \"kicad\" in project.toml"]
    from . import boardsync

    done, findings = boardsync.sync(root)  # the new board takes the outline and holes the mechanical side already assumes
    if findings:  # outline_source is "kicad": the scaffold's own rectangle stays
        lines.append("next: set board size in src/system.toml [board], then `./vibecad docs` and `./vibecad check`")
    else:
        lines += done + ["next: lay out the board, then `./vibecad docs` and `./vibecad check`"]
    return lines


def run(root: Path, only: list[str] | None = None) -> list[Finding]:
    only = only or list(STEPS)
    if not (layout.electrical(root)).is_dir():
        print("electrical: no src/electrical/ directory (project has no custom board), skipped")
        return []
    exe = kicad_cli()
    sch, pcb = project_files(root)
    gen = layout.generated(root, "electrical")
    rep = root / "build" / "electrical"
    gen.mkdir(parents=True, exist_ok=True)
    rep.mkdir(parents=True, exist_ok=True)
    findings: list[Finding] = []
    if "erc" in only:
        _run([*exe, "sch", "erc", "--format", "json", "--severity-all", "-o", str(rep / "erc.json"), str(sch)], True)
        findings += kicad_reports.check_file("erc", rep / "erc.json", root)
    if "drc" in only:
        _run([*exe, "pcb", "drc", "--format", "json", "--severity-all", "--schematic-parity",
              "-o", str(rep / "drc.json"), str(pcb)], True)
        findings += kicad_reports.check_file("drc", rep / "drc.json", root)
    if "netlist" in only:  # for the pin check in a job that has no KiCad (CI's final job)
        _run([*exe, "sch", "export", "netlist", "--format", "kicadxml", "-o", str(rep / "netlist.xml"), str(sch)])
    if "schematic-pdf" in only:
        _run([*exe, "sch", "export", "pdf", "-o", str(gen / "schematic.pdf"), str(sch)])
    if "bom" in only:
        _run([*exe, "sch", "export", "bom", "--fields", BOM_FIELDS, "--labels", BOM_LABELS,
              "--group-by", BOM_GROUP, "--sort-field", "Reference", "-o", str(gen / "bom.csv"), str(sch)])
    if "board-step" in only:
        _run([*exe, "pcb", "export", "step", "--force", "--subst-models", "-o", str(gen / "board.step"), str(pcb)])
    if "renders" in only:
        for side in ("top", "bottom"):
            _run([*exe, "pcb", "render", "--side", side, "--quality", "basic", "--width", "1000", "--height", "1000",
                  "-o", str(gen / f"board_{side}.png"), str(pcb)])
    return findings
