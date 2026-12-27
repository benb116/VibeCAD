"""VibeCAD project tooling, run through `./vibecad` (build.py).

Folders, by subject:
  checks/       `./vibecad check`: registry.py declares every check; most of the work is in the modules beside it
  electrical/   the board (kicad-cli, .kicad_pcb, board-sync)
  firmware/     firmware build and params.h
  fab/          fab packages, quotes, board house and print service limits, orders
  review/       visual diff, 3D viewer, PR walkthrough and previews
  records/      decision records, committed documentation outputs and the bot
  release/      versions, release guarantees, status
  agents/       generated agent files and the edit guard
  sourcing/     distributor lookups and part import

At the top level: the command line, what everything shares (config, layout, report, env, changes), and the modules a
project's own scripts and checks import (params, mechanical, render, render_common), whose paths must stay put.
"""
__version__ = "0.1.0"
