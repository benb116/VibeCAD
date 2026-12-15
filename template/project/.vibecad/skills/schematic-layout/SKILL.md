---
name: schematic-layout
description: Edit the KiCad schematic or board, run ERC/DRC and explain findings. Use for any change under src/electrical/.
---

# Schematic and layout (KiCad 10)

A project has no `src/electrical/` until the design decides it needs a custom board. If it is missing and the design calls for one, confirm with the engineer, then run `./vibecad add-board [--house H]` before editing anything.

The `.kicad_sch` and `.kicad_pcb` files are the **source of truth** for the board. Edit them directly (or with a KiCad MCP server, `kiutils`, or KiCad's IPC API if the project has chosen one; see `docs/next-steps.md`). A wrong edit to these verbose S-expression files is easy to miss, so every edit is verified.

**Rules**
- Keep UUIDs unique, keep existing structure and formatting, and make the smallest edit that does the job.
- Board outline, mounting holes and connector positions must match `src/system.toml`. With `[board] outline_source = "mechanical"` (the default for new projects) the outline, mounting holes and thickness are owned by the mechanical side: do not move or redraw them in KiCad, change `src/system.toml` (or `src/mechanical/board_outline.py`) and run `./vibecad board-sync`, which rewrites only those items and leaves tracks, zones and other footprints alone. With `"kicad"` the board is the source and the check compares params with it. Tag a connector footprint with the property `ParamsKey` = `connectors.<name>` so `./vibecad check kicad-params` can compare it. If you move one, change params and the mechanical parts in the same change.
- Every part has a real MPN field (`MPN` property). Do not invent part numbers; use the `part-selection` skill.
- Do not add generator scripts that rewrite the KiCad files. Hand-edited files and regenerators drift.

**Verify after every edit**
1. `./vibecad check kicad-params`
2. `./vibecad electrical` (needs KiCad; in the dev container). It runs ERC and DRC, and writes the schematic PDF, BOM, board STEP and renders to `generated/`.
3. New ERC/DRC findings fail CI. Fix them. Accept one only in `src/electrical/checks.toml` with a `reason` that says why it is fine.
4. Look at `src/electrical/generated/board_top.png` and `board_bottom.png`.
5. Re-run `./vibecad mechanical` when the board changed: the fit checks use the new board STEP.

Explain findings in plain words: what the rule is, where on the board, and the fix.
