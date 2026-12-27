"""What each check does, in one line: `./vibecad check --list`. Standard library only.

Every name in config.BUILTIN_CHECKS needs a line here (a test fails otherwise), so a new check is never undocumented.
"""
from __future__ import annotations

INFO: dict[str, str] = {
    "kicad-params": "the KiCad board matches src/system.toml (outline, thickness, mounting holes)",
    "pins": "the firmware pin map matches [pins] in src/system.toml",
    "decisions": "decision records in docs/decisions/: header, status, history, superseded links",
    "stale-outputs": "committed documentation outputs are rebuilt from their current inputs (fix: ./vibecad docs)",
    "bom": "every part has a manufacturer part number ([sourcing] require_mpn)",
    "board-setting": "[electrical] tool agrees with whether src/electrical/ holds a board",
    "board-rules": "the board stays inside the chosen board house's limits (trace, drill, annular ring, clearance)",
    "printability": "printed parts stay inside the print service's limits (walls, gaps, holes, sealed cavities, mesh, size)",
    "machinability": "milled and turned parts can be made by the machine shop (corners, radii, depths, holes, walls, size)",
    "solderability": "footprints the [workshop] in project.toml cannot assemble (0201, QFN, BGA, bottom pads, fine pitch)",
    "features": "every part has a design-intent note, and the features it names match features() (so the viewer can highlight them)",
    "review": ".github/review.toml (the PR walkthrough) parses and its views are well formed",
    "release-rules": ".github/release-rules.toml (stage-specific release rules) and docs/waivers.toml are well formed",
    "requirements": "docs/requirements.md is well formed and the evidence it cites exists",
    "budget": "mass and cost against the targets in docs/budget.toml",
    "orders": "docs/orders/index.csv and the order files",
    "agents": "the generated agent files and skill copies are in step with AGENTS.md, .vibecad/skills and project.toml (fix: ./vibecad agents)",
    "template": ".vibecad/ is what the template shipped (hashes in .vibecad/manifest.json); warnings only",
}
STEPS: dict[str, str] = {
    "erc": "KiCad electrical rules on the schematic (./vibecad electrical)",
    "drc": "KiCad design rules on the board (./vibecad electrical)",
    "firmware": "firmware host tests and target build (./vibecad firmware)",
}
EXTRA: dict[str, str] = {
    "fit": "mating parts in the assemblies against fit.toml; not in the default set (it builds every assembly: ./vibecad mechanical runs it)",
}
