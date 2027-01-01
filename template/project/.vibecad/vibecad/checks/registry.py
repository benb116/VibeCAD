"""Every built-in check, build step and opt-in check, declared once: name, what it does, when it has anything to look at, how it runs.

`./vibecad check`, `check --list`, `requirements` and config.py (reserved names) all read this table, so adding a check
is one entry here plus its module. Standard library only at import time (config.py imports this); each function
imports what it needs when it runs.

A check with nothing to look at returns no findings. That is right for `./vibecad check`, but it is not evidence:
`./vibecad requirements` reports a requirement that cites an idle check as open, and `check --list` shows which are idle.
Keep each `state` function in step with the early return of its check.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..report import Finding

if TYPE_CHECKING:
    from ..config import Config


@dataclass(frozen=True)
class State:
    active: bool
    why: str    # for an idle check: what is missing; for an active one: what switched it on
    reads: str


@dataclass(frozen=True)
class Check:
    name: str
    description: str  # one line, for `./vibecad check --list`
    state: Callable[[Path, Config], State]
    run: Callable[[Path, dict | None], list[Finding]] | None = None  # (root, built assemblies or None); None: a build step
    kind: str = "default"  # default (runs in `./vibecad check`) | opt-in (only when named) | step (electrical, firmware and CI run it)


def _on(cond: object, yes: str, no: str, reads: str) -> State:
    return State(bool(cond), yes if cond else no, reads)


def _always(reads: str) -> Callable[[Path, Config], State]:
    return lambda root, cfg: State(True, "always", reads)


def _exists(*patterns: str) -> Callable[[Path, Config], State]:
    """Active when any of these project files exists."""
    def state(root: Path, cfg: Config) -> State:
        found = [p for p in patterns if any(root.glob(p))]
        return _on(found, f"{', '.join(found)} exists", f"no {' or '.join(patterns)}", ", ".join(patterns))
    return state


def _config(root: Path) -> Config:
    from .. import config

    return config.load(root)


# --- the board ---------------------------------------------------------------------------------------------------------

_NO_BOARD = "no board in src/electrical/"


def _has_board(root: Path) -> bool:
    from .. import env

    return env.project_features(root)["kicad"]


def _has_pcb(root: Path) -> bool:
    from .. import layout

    return any(layout.electrical(root).glob("*.kicad_pcb"))


def _kicad_step_state(root: Path, cfg: Config) -> State:
    return _on(_has_board(root), "the project has a board", _NO_BOARD, "src/electrical/*.kicad_sch and .kicad_pcb, electrical/checks.toml")


def _kicad_params_state(root: Path, cfg: Config) -> State:
    from .. import layout

    return _on(layout.electrical(root).is_dir(), "src/electrical/ exists", _NO_BOARD, "system.toml [board] and [connectors], the .kicad_pcb")


def _kicad_params(root: Path, assemblies: dict | None) -> list[Finding]:
    from .. import params
    from . import kicad_params

    return kicad_params.check(root, params.load(root))


def _pins_state(root: Path, cfg: Config) -> State:
    from .. import params

    return _on(params.load(root).to_dict().get("pins"), "system.toml has [pins]", "no [pins] in src/system.toml",
               "system.toml [pins], the schematic netlist, src/firmware/src")


def _pins(root: Path, assemblies: dict | None) -> list[Finding]:
    from .. import params
    from . import pinmap

    return pinmap.check(root, params.load(root))


def _bom_state(root: Path, cfg: Config) -> State:
    from ..sourcing import bom

    return _on(bom.read_bom(root), "the BOM has lines", "no lines in src/electrical/generated/bom.csv",
               "electrical/generated/bom.csv, [sourcing] require_mpn")


def _bom(root: Path, assemblies: dict | None) -> list[Finding]:
    from ..sourcing import bom

    return bom.check_mpns(root, _config(root).sourcing.require_mpn)


def board_setting(root: Path, cfg: Config) -> str | None:
    """Why `[electrical] tool` and the files disagree, or None. Checks and CI go by the files, outputs and fab by the setting."""
    board = _has_board(root)
    if cfg.electrical.tool == "none" and board:
        return ('[electrical] tool = "none" but src/electrical/ holds a KiCad project: delete the folder to remove the '
                'board, or set tool = "kicad"')
    if cfg.electrical.tool != "none" and not board:
        return ('[electrical] tool = "kicad" but src/electrical/ has no KiCad project: set tool = "none" to remove the '
                "board, or restore the files")
    return None


def _board_setting(root: Path, assemblies: dict | None) -> list[Finding]:
    why = board_setting(root, _config(root))
    return [Finding("board-setting", why, file="project.toml")] if why else []


def _board_rules_state(root: Path, cfg: Config) -> State:
    return _on(_has_pcb(root), "there is a .kicad_pcb", _NO_BOARD, "the .kicad_pcb, [electrical] board_house, .vibecad/capabilities/")


def _board_rules(root: Path, assemblies: dict | None) -> list[Finding]:
    from ..fab import capabilities

    return capabilities.check_board(root, _config(root))


def _solderability_state(root: Path, cfg: Config) -> State:
    if "none" in cfg.workshop.soldering:
        return State(False, '[workshop] soldering is "none"', "the board, [workshop]")
    return _on(_has_pcb(root), "there is a .kicad_pcb", _NO_BOARD, "the .kicad_pcb, the BOM, [workshop], electrical/checks.toml")


def _solderability(root: Path, assemblies: dict | None) -> list[Finding]:
    from . import solderability

    return solderability.check(root, _config(root))


# --- firmware ----------------------------------------------------------------------------------------------------------

def _firmware_state(root: Path, cfg: Config) -> State:
    from .. import layout

    fw, reads = layout.firmware(root), "[firmware] in project.toml, src/firmware/"
    if cfg.firmware.toolchain == "none":
        return State(False, '[firmware] toolchain is "none"', reads)
    where = fw / "src" if cfg.firmware.toolchain == "platformio" else fw
    sources = where.is_dir() and any(p.is_file() and p.name != "README.md" for p in where.rglob("*"))
    return _on(sources, "src/firmware has sources", "src/firmware has no sources", reads)


# --- mechanical --------------------------------------------------------------------------------------------------------

def _features_state(root: Path, cfg: Config) -> State:
    from .. import mechanical

    return _on(mechanical.part_files(root), "there are parts", "no parts in src/mechanical/parts/", "the part files")


def _features(root: Path, assemblies: dict | None) -> list[Finding]:
    from .. import mechanical

    return mechanical.check_features(root)


def _fit_state(root: Path, cfg: Config) -> State:
    from .. import mechanical

    return _on(mechanical.assembly_files(root), "there are assemblies", "no assemblies in src/mechanical/assemblies/",
               "the built assemblies, mechanical/checks/fit.toml")


def _fit(root: Path, assemblies: dict | None) -> list[Finding]:
    from .. import mechanical
    from . import fit

    findings: list[Finding] = []
    if assemblies is None:
        _, assemblies, findings = mechanical.build_all(root)
    return findings + fit.check(root, assemblies)


def _printability_state(root: Path, cfg: Config) -> State:
    from .. import mechanical

    return _on(mechanical.files_made_by(root, mechanical.PRINTED), "there are printed parts", "no printed parts",
               "the built parts, *wall_mm in system.toml, [sourcing] print_service, mechanical/checks.toml")


def _printability(root: Path, assemblies: dict | None) -> list[Finding]:
    from ..fab import capabilities

    return capabilities.check_printability(root, _config(root), capabilities.part_sizes(root))


def _machinability_state(root: Path, cfg: Config) -> State:
    from .. import mechanical

    return _on(mechanical.files_made_by(root, *mechanical.MACHINED), "there are machined parts", "no machined parts",
               "the built parts, [sourcing] machining_service, mechanical/checks.toml")


def _machinability(root: Path, assemblies: dict | None) -> list[Finding]:
    from . import machinability

    return machinability.check(root, _config(root))


# --- records and project upkeep ----------------------------------------------------------------------------------------

def _decisions(root: Path, assemblies: dict | None) -> list[Finding]:
    from ..records import decisions

    return decisions.lint(root)


def _patents(root: Path, assemblies: dict | None) -> list[Finding]:
    from ..records import patents

    return patents.lint(root)


def _requirements(root: Path, assemblies: dict | None) -> list[Finding]:
    from . import requirements

    return requirements.lint(root)


def _budget_state(root: Path, cfg: Config) -> State:
    return _on((root / "docs" / "budget.toml").is_file() or cfg.sourcing.cost_target_usd is not None,
               "there is a budget", "no docs/budget.toml or cost target", "docs/budget.toml, built parts, BOM prices")


def _budget(root: Path, assemblies: dict | None) -> list[Finding]:
    from . import budget

    return budget.check(root, _config(root))


def _orders(root: Path, assemblies: dict | None) -> list[Finding]:
    from ..fab import orders

    return orders.check(root)


def _stale_outputs(root: Path, assemblies: dict | None) -> list[Finding]:
    from ..records import outputs

    return outputs.check(root)


def _review(root: Path, assemblies: dict | None) -> list[Finding]:
    from ..review import walkthrough as review

    return review.check(root)


def _release_rules(root: Path, assemblies: dict | None) -> list[Finding]:
    from ..release import release_rules

    return release_rules.check(root)


def _agents(root: Path, assemblies: dict | None) -> list[Finding]:
    from ..agents import files as agents

    return agents.check(root, _config(root))


def _template(root: Path, assemblies: dict | None) -> list[Finding]:
    from . import templatecheck

    return templatecheck.check(root)


# The order is the order `./vibecad check` runs them in and `check --list` prints them.
CHECKS: tuple[Check, ...] = (
    Check("kicad-params", "the KiCad board matches src/system.toml (outline, thickness, mounting holes)", _kicad_params_state, _kicad_params),
    Check("pins", "the firmware pin map matches [pins] in src/system.toml", _pins_state, _pins),
    Check("decisions", "decision records in docs/decisions/: header, status, history, superseded links", _exists("docs/decisions/0*.md"), _decisions),
    Check("patents", "patent reports in docs/patents/: claims fully covered, evidence exists and is unchanged, index up to date",
          _exists("docs/patents/*.toml"), _patents),
    Check("stale-outputs", "committed documentation outputs are rebuilt from their current inputs (fix: ./vibecad docs)",
          _exists(".github/outputs.toml"), _stale_outputs),
    Check("bom", "every part has a manufacturer part number ([sourcing] require_mpn)", _bom_state, _bom),
    Check("board-setting", "[electrical] tool agrees with whether src/electrical/ holds a board",
          _always("[electrical] tool, the files in src/electrical/"), _board_setting),
    Check("board-rules", "the board stays inside the chosen board house's limits (trace, drill, annular ring, clearance)",
          _board_rules_state, _board_rules),
    Check("printability", "printed parts stay inside the print service's limits (walls, gaps, holes, sealed cavities, mesh, size)",
          _printability_state, _printability),
    Check("machinability", "milled and turned parts can be made by the machine shop (corners, radii, depths, holes, walls, size)",
          _machinability_state, _machinability),
    Check("solderability", "footprints the [workshop] in project.toml cannot assemble (0201, QFN, BGA, bottom pads, fine pitch)",
          _solderability_state, _solderability),
    Check("features", "every part has a design-intent note, and the features it names match features() (so the viewer can highlight them)",
          _features_state, _features),
    Check("review", ".github/review.toml (the PR walkthrough) parses and its views are well formed", _exists(".github/review.toml"), _review),
    Check("release-rules", ".github/release-rules.toml (stage-specific release rules) and docs/waivers.toml are well formed",
          _exists(".github/release-rules.toml", "docs/waivers.toml"), _release_rules),
    Check("requirements", "docs/requirements.md is well formed and the evidence it cites exists", _exists("docs/requirements.md"), _requirements),
    Check("budget", "mass and cost against the targets in docs/budget.toml", _budget_state, _budget),
    Check("orders", "docs/orders/index.csv and the order files", _exists("docs/orders/index.csv", "docs/orders.toml"), _orders),
    Check("agents", "the generated agent files and skill copies are in step with AGENTS.md, .vibecad/skills and project.toml (fix: ./vibecad agents)",
          _always("AGENTS.md, .vibecad/skills/, [agents], sourcing.mcp"), _agents),
    Check("template", ".vibecad/ is what the template shipped (hashes in .vibecad/manifest.json); warnings only",
          _always(".vibecad/manifest.json"), _template),
    Check("fit", "mating parts in the assemblies against fit.toml; not in the default set (it builds every assembly: ./vibecad mechanical runs it)",
          _fit_state, _fit, kind="opt-in"),
    Check("erc", "KiCad electrical rules on the schematic (./vibecad electrical)", _kicad_step_state, kind="step"),
    Check("drc", "KiCad design rules on the board (./vibecad electrical)", _kicad_step_state, kind="step"),
    Check("firmware", "firmware host tests and target build (./vibecad firmware)", _firmware_state, kind="step"),
)
BY_NAME: dict[str, Check] = {c.name: c for c in CHECKS}
BUILTIN_CHECKS: tuple[str, ...] = tuple(c.name for c in CHECKS if c.kind == "default")


def state(root: Path, cfg: Config, name: str) -> State:
    """The state of a built-in check, build step (erc, drc, firmware), `fit` or project check."""
    if name in BY_NAME:
        return BY_NAME[name].state(root, cfg)
    own = next((c for c in cfg.checks.project if c.name == name), None)
    if own:
        return State(True, "listed in [[checks.project]]", own.run)
    return State(True, "always", "")
