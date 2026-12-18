---
name: schematic-layout
description: How to edit the KiCad schematic and board files safely, keep them in step with src/system.toml, run ERC/DRC and explain findings. Use when changing anything under src/electrical/. Good layout practice is pcb-layout-rules, supply and budget design is power-design, part choice is part-selection.
---

# Schematic and layout (KiCad 10)

A project has no `src/electrical/` until the design decides it needs a custom board. If it is missing and the design calls for one, confirm with the engineer, then run `./vibecad add-board [--house H]` before editing anything.

The `.kicad_sch` and `.kicad_pcb` files are the **source of truth** for the board. Edit them directly (or with a KiCad MCP server, `kiutils`, or KiCad's IPC API if the project has chosen one; see `docs/next-steps.md`). A wrong edit to these verbose S-expression files is easy to miss, so every edit is verified.

Design guidance is in other skills: `power-design` before changing supply, rails or loads, `pcb-layout-rules` when placing or routing (fab limits, decoupling, return paths, silkscreen), `part-selection` for every part.

**Rules**
- Keep UUIDs unique, keep existing structure and formatting, and make the smallest edit that does the job.
- Board outline, mounting holes and connector positions must match `src/system.toml`. With `[board] outline_source = "mechanical"` (the default for new projects) the outline, mounting holes and thickness are owned by the mechanical side: do not move or redraw them in KiCad, change `src/system.toml` (or `src/mechanical/board_outline.py`) and run `./vibecad board-sync`, which rewrites only those items and leaves tracks, zones and other footprints alone. With `"kicad"` the board is the source and the check compares params with it. Tag a connector footprint with the property `ParamsKey` = `connectors.<name>` so `./vibecad check kicad-params` can compare it. If you move one, change params and the mechanical parts in the same change.
- Every part has a real MPN field (`MPN` property). Do not invent part numbers; use the `part-selection` skill.
- Do not add generator scripts that rewrite the KiCad files. Hand-edited files and regenerators drift.

**Verify after every edit**
1. `./vibecad check kicad-params`
2. `./vibecad electrical` (needs KiCad: `.vibecad/doctor` says whether it is found, `.vibecad/setup --add kicad` installs it; CI has it). It runs ERC and DRC, and writes the schematic PDF, BOM, board STEP and renders to `generated/`.
3. New ERC/DRC findings fail CI. Fix them. Accept one only in `src/electrical/checks.toml` with a `reason` that says why it is fine.
4. Look at `src/electrical/generated/board_top.png` and `board_bottom.png`.
5. Re-run `./vibecad mechanical` when the board changed: the fit checks use the new board STEP.

Explain findings in plain words: what the rule is, where on the board, and the fix.

## Done when

- `./vibecad electrical` shows no new ERC/DRC findings (accept one only in `src/electrical/checks.toml` with a reason).
- `./vibecad check kicad-params` and `./vibecad check` pass.
- You looked at `board_top.png` and `board_bottom.png`, and re-ran `./vibecad mechanical` if the board changed.
