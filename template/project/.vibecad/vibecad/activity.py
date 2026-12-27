"""Whether each check has anything to look at in this project, why, and what it reads.

A check with nothing to look at returns no findings. That is right for `./vibecad check`, but it is not evidence:
`./vibecad requirements` reports a requirement that cites an idle check as open, and `check --list` shows which are idle.
Keep each rule here in step with the early return of the check itself.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import env, firmware, layout, mechanical, params as params_mod
from .config import Config
from .sourcing import bom as bom_mod


@dataclass(frozen=True)
class State:
    active: bool
    why: str    # for an idle check: what is missing; for an active one: what switched it on
    reads: str


def _on(cond: object, yes: str, no: str, reads: str) -> State:
    return State(bool(cond), yes if cond else no, reads)


def state(root: Path, cfg: Config, name: str) -> State:
    """The state of a built-in check, build step (erc, drc, firmware), `fit` or project check."""
    el = layout.electrical(root)
    board = env.project_features(root)["kicad"]
    pcb = any(el.glob("*.kicad_pcb"))
    no_board = "no board in src/electrical/"
    if name in ("erc", "drc"):
        return _on(board, "the project has a board", no_board, "src/electrical/*.kicad_sch and .kicad_pcb, electrical/checks.toml")
    if name == "kicad-params":
        return _on(el.is_dir(), "src/electrical/ exists", no_board, "system.toml [board] and [connectors], the .kicad_pcb")
    if name == "board-rules":
        return _on(pcb, "there is a .kicad_pcb", no_board, "the .kicad_pcb, [electrical] board_house, .vibecad/capabilities/")
    if name == "board-setting":
        return State(True, "always", "[electrical] tool, the files in src/electrical/")
    if name == "solderability":
        if "none" in cfg.workshop.soldering:
            return State(False, '[workshop] soldering is "none"', "the board, [workshop]")
        return _on(pcb, "there is a .kicad_pcb", no_board, "the .kicad_pcb, the BOM, [workshop], electrical/checks.toml")
    if name == "bom":
        return _on(bom_mod.read_bom(root), "the BOM has lines", "no lines in src/electrical/generated/bom.csv",
                   "electrical/generated/bom.csv, [sourcing] require_mpn")
    if name == "pins":
        return _on(params_mod.load(root).to_dict().get("pins"), "system.toml has [pins]", "no [pins] in src/system.toml",
                   "system.toml [pins], the schematic netlist, src/firmware/src")
    if name == "firmware":
        fw, reads = layout.firmware(root), "[firmware] in project.toml, src/firmware/"
        if cfg.firmware.toolchain == "none":
            return State(False, '[firmware] toolchain is "none"', reads)
        where = fw / "src" if cfg.firmware.toolchain == "platformio" else fw
        sources = where.is_dir() and any(p.is_file() and p.name != "README.md" for p in where.rglob("*"))
        return _on(sources, "src/firmware has sources", "src/firmware has no sources", reads)
    if name == "features":
        return _on(mechanical.part_files(root), "there are parts", "no parts in src/mechanical/parts/", "the part files")
    if name == "fit":
        return _on(mechanical.assembly_files(root), "there are assemblies", "no assemblies in src/mechanical/assemblies/",
                   "the built assemblies, mechanical/checks/fit.toml")
    if name == "printability":
        return _on(mechanical.files_made_by(root, mechanical.PRINTED), "there are printed parts", "no printed parts",
                   "the built parts, *wall_mm in system.toml, [sourcing] print_service, mechanical/checks.toml")
    if name == "machinability":
        return _on(mechanical.files_made_by(root, *mechanical.MACHINED), "there are machined parts", "no machined parts",
                   "the built parts, [sourcing] machining_service, mechanical/checks.toml")
    if name == "budget":
        return _on((root / "docs" / "budget.toml").is_file() or cfg.sourcing.cost_target_usd is not None,
                   "there is a budget", "no docs/budget.toml or cost target", "docs/budget.toml, built parts, BOM prices")
    files = {
        "decisions": ("docs/decisions/0*.md",),
        "requirements": ("docs/requirements.md",),
        "orders": ("docs/orders/index.csv", "docs/orders.toml"),
        "review": (".github/review.toml",),
        "release-rules": (".github/release-rules.toml", "docs/waivers.toml"),
        "stale-outputs": (".github/outputs.toml",),
    }
    if name in files:
        found = [p for p in files[name] if any(root.glob(p))]
        return _on(found, f"{', '.join(found)} exists", f"no {' or '.join(files[name])}", ", ".join(files[name]))
    if name == "agents":
        return State(True, "always", "AGENTS.md, .vibecad/skills/, [agents], sourcing.mcp")
    if name == "template":
        return State(True, "always", ".vibecad/manifest.json")
    own = next((c for c in cfg.checks.project if c.name == name), None)
    if own:
        return State(True, "listed in [[checks.project]]", own.run)
    return State(True, "always", "")


def board_setting(root: Path, cfg: Config) -> str | None:
    """Why `[electrical] tool` and the files disagree, or None. Checks and CI go by the files, outputs and fab by the setting."""
    board = env.project_features(root)["kicad"]
    if cfg.electrical.tool == "none" and board:
        return ('[electrical] tool = "none" but src/electrical/ holds a KiCad project: delete the folder to remove the '
                'board, or set tool = "kicad"')
    if cfg.electrical.tool != "none" and not board:
        return ('[electrical] tool = "kicad" but src/electrical/ has no KiCad project: set tool = "none" to remove the '
                "board, or restore the files")
    return None
