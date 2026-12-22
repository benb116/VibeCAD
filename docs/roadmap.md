# Roadmap

What is **not built yet**. Nothing here is dated or ordered by a schedule; an item leaves this file when it ships (and gets a line in the template changelog). How the template got to where it is: [history.md](history.md). The current design: [template-structure.md](template-structure.md).

## Planned, not built

These are described in the docs as planned and have no code behind them. Setting an option for one of them is rejected or ignored, not silently accepted (see the changelog).

- **FreeCAD bridge and the hybrid workflow** ([cad-comparison.md](cad-comparison.md)). Waits for the first part that needs it. Today `[mechanical] backend` is build123d only. A FreeCAD parameter macro belongs here too.
- **Submodule dependencies** under `vendor/`, pinned to release tags, with a check that refuses an untagged pin. Waits for a second project.
- **A guide per vendor option** under `docs/vendors/` (what to upload, tolerances, lead times, gotchas). Today the template ships `README.md`, `sourcing.md` and the generated `capabilities.md`.
- **`src/software/`** (host software next to the firmware) has no layout, build or check.
- **Caches in CI** for Python environments, the mechanical part cache and 3D models. Only the `firmware` job caches (PlatformIO projects).
- **`vibecad` as a package**, reusable Actions and a Claude Code plugin, so projects get fixes without `copier update`. Waits for a second project.

## Not finished

- **Vendor numbers** in `.vibecad/capabilities/*.toml` are marked `verified = false`; compare them with the vendors' pages.
- **Not seen against the live service:** the distributor and Octopart (Nexar) lookups, the weekly `bom-refresh`, the vendor upload formats of the `*-bom` fab packages, and `.kicad_dru` rules run through the real `kicad-cli`.
- **Machined metal parts:** process per part, three machine shops and `check machinability` exist. Not built: drawings (threads, tolerances, finish), sheet metal, home machining guidance and toolpaths; the shop limits are not yet compared with the vendors' pages.
- **Workshop checks:** `check solderability` exists. Not built: feeding it to the interactive BOM, a workshop-aware printability check (printers, build volume), checks of the other `[workshop]` equipment.
- **Visual review:** anchored comments in the viewer submitted as GitHub reviews; per-layer board diffs and an opacity overlay of two board versions; shaded renders instead of the orthographic software renders.
- **Requirements:** linking requirements to the decisions that mention them, per-requirement history across releases, mass and cost of firmware or purchased STEP hardware read from files.
- **Interactive BOM:** attaching it to releases; WireViz and step-by-step assembly views.
- **Quotes:** datasheet digests; McMaster and Misumi price lookups.

## Later

- Drawings, assembly instructions and wire harnesses.
- Hardware-in-the-loop: flashing, serial and instrument capture from the bench.
- Simulation hooks and tolerance stack-ups.
- Project restart or migration to a new major version (`copier recopy` plus a skill).
- Release dashboard, then the workbench app.

## Open questions

- KiBot as the electrical engine, or `kicad-cli` directly? It calls `kicad-cli` directly (few dependencies, easy to test). Revisit when a project needs outputs `kicad-cli` lacks.
- Which KiCad editing route agents should use (raw S-expression edits, `kiutils`, KiCad's IPC API, an MCP server).
- Where the viewer is hosted: GitHub Pages per repo, or one shared viewer that loads glTF from a project's artifacts.
