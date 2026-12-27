---
name: mechanical-design
description: How to model and verify mechanical parts and assemblies in build123d - part file layout, design-intent note, named features, assemblies, board outline, fit.toml, renders. Use when editing src/mechanical/. What makes a part good is in dfm-print, fits-and-tolerances and fasteners-and-joints; bought hardware is part-selection.
---

# Mechanical design (build123d)

This skill is the **tooling**: how a part is written, checked and rendered. Design rules live in their own skills; use them while shaping a part:
- `dfm-print`: walls, features, orientation and supports for the chosen print process (`./vibecad check printability`).
- `dfm-machining`: milled and turned parts. A part file says so with `PROCESS = "cnc-milled"` or `"cnc-turned"` and a `MATERIAL`; without `PROCESS` it is printed (`./vibecad check machinability`).
- `fits-and-tolerances`: clearances, stacks and `fit.toml` rules between mating parts.
- `fasteners-and-joints`: screws, inserts, snaps and other joints.
- `part-selection` (Mechanical parts): any bought part.

**Layout.** One file per part in `src/mechanical/parts/<name>.py`, assemblies in `src/mechanical/assemblies/<name>.py`, fit rules in `src/mechanical/checks/fit.toml`, vendor STEP files in `src/mechanical/purchased/`. Any bought part (screws, magnets, bearings, standoffs, extrusions, enclosures, stock) is chosen with the **`part-selection` skill** (its Mechanical parts section), from the suppliers in `project.toml` `sourcing.distributors`: use it before putting a hardware size or part into a design, and when researching options. For a bought part with no CAD (often Amazon), model it from the listed dimensions and record the ASIN, seller and where the dimensions came from.

**A part file** has:
- a module docstring that is the **design-intent note**: what the part does, its key features, which parameters drive them;
- `import params` and uses `params.<section>.<key>` for anything that crosses into electrical or firmware (board size, holes, connector positions, clearances). Never copy a number from the board into a part. If a new shared value is needed, add it to `src/system.toml` (units in the key name) and make the KiCad board agree;
- `def build():` returning a build123d shape.

**Standard hardware** comes from `bd_warehouse` (installed with the tooling): screws, nuts, washers, bearings, threads, gears, pipes. Use it instead of hand-modelling, so sizes and clearance holes follow the standard:

```python
from bd_warehouse.fastener import HexNut, SocketHeadCapScrew
screw = SocketHeadCapScrew(size="M3-0.5", length=8, fastener_type="iso4762")
nut = HexNut(size="M3-0.5", fastener_type="iso4032")
```

Keep the size and length in `src/system.toml`, and check the dimensions against what you will actually buy: pick the real part with the `part-selection` skill and record its supplier and part number. Threads are simplified unless you ask for `simple=False`, which is much slower to build.

**Colours.** To colour a part, set `shape.color = Color(0x2B6CB0)`; the viewer and renders show it, and shapes without one get a palette colour. For several colours in one part, return `Compound(children=[body, lens])` with each child coloured. Transparency is lost, and `mirror()` of such a compound drops its colours (colour the result).

**Named features.** Give features stable names, `<part>.<feature>` (`lid.snap_rib`, `base.usb_cutout`), and name them on a `Features:` line of the intent note. Add a `features()` that returns `{name: shape}`: the geometry each name stands for, in the part's frame (the rib's solid, the cutout's volume; it may be a compound). The viewer lists them and highlights the one you click; the PR comment lists the ones a change touches; `./vibecad check features` warns when the note and `features()` disagree. Also label the part's shape (`shape.label = "lid"`).

**An assembly file** defines `build(ctx)` returning `{name: shape}` in one frame. `ctx.part("lid")` gives a built part; `ctx.board` is the board STEP from `src/electrical/generated/board.step`, normalised so its minimum corner is the origin and its bottom face is at z=0. Place it by its params-derived offset.

**Build cache.** Parts and assemblies are built once for a given set of inputs (the Python under `src/mechanical/`, `src/system.toml`, `purchased/` geometry, the board STEP and the tooling), then read back from `build/mechanical/`. So `build()` must depend on nothing else, and no part or assembly may import from `src/mechanical/checks/`, which is left out of the key. `./vibecad mechanical --force` rebuilds everything. A check script of the project's own gets a part with `from vibecad.mechanical import built_part` and `built_part("lid")`, which reads the built STEP when it is current and builds the part when it is not.

**Subassemblies.** A value in that dict may itself be a `{name: shape}` dict, to any depth: `return {"base": ctx.part("base"), "cap": {"shell": ..., "magnets": ...}}`. The viewer lists each as a collapsible group that shows or hides as one. Everything stays in the one frame, and part names stay unique across the whole assembly (a subassembly may share its name with a part), because `fit.toml`, the diff and project checks name parts without their group. When a subassembly gets long, give it a module of its own with an underscore name (`assemblies/_cap.py`, with its own `build(ctx)`) and import it; without the underscore it is also built, rendered and fit-checked as an assembly by itself.

**Configurations (poses).** To show one assembly in several positions (lid closed and open, an exploded view), declare `CONFIGS = ["closed", "open"]` in the assembly module and take the name: `def build(ctx, config):`. It runs once per name, always from the same built parts, so only the transforms change (`Pos(0, 0, {"closed": 0, "open": 40}[config]) * lid`, or a joint's `connect_to(..., angle=...)` on a copy). The first configuration keeps the assembly's name (`assembly-widget`); the others are `assembly-widget@open`, each with its own STEP files and render. Names must be letters, digits, `_` and `-`, and part names stay the same in every pose. The viewer lists the assembly once with a dropdown of poses, and switching keeps the camera, hidden parts, selection and section. `fit.toml` rules apply in every pose; add `configs = ["closed"]` to a `[[pair]]` to limit it (a latch must touch only when closed). Without `CONFIGS`, nothing changes; use separate assembly files only for genuinely different assemblies.

**A skeleton for complex parts or assemblies** (the "master sketch" pattern). build123d has no feature tree, no master-sketch feature and no sketch constraint solver, so when several parts must agree on the same references, put those references in one place in code. Use it once a part or assembly gets complicated: a profile or key point is reused by three or more features or parts, a change to one dimension should move everything that depends on it, or you catch yourself copying a number or a plane between files. A simple part does not need one.

Write one module, `src/mechanical/skeleton.py` (or one per product when there are several), that builds a frozen dataclass of the shared reference geometry: planes, `Location`s, key points, wires and sketches (a side profile, a hole pattern, a parting line) and derived dimensions. Parts and assemblies read from it and never recompute it:
- Tunable scalars stay in `src/system.toml` (units in the key name) and feed the skeleton through `params`. The skeleton derives from them; it never holds a second copy of a number.
- The skeleton is pure reference geometry (no solids of finished parts), so it imports `params` only and parts can import it without a cycle. Cache it (`functools.cache`) so every part gets the same object.
- A part cuts and extrudes from the skeleton's wires and planes. An assembly places parts at the skeleton's `Location`s, or with joints (`RigidJoint`, `RevoluteJoint`, ...) defined on the parts at skeleton locations and joined with `connect_to`; label the result as a `Compound` so names carry into the viewer.
- Name skeleton members for what they are (`shell_profile`, `usb_axis`), and say in each part's design-intent note which skeleton members drive it.

A worked example (the dataclass, `@cache`, and a part reading it) is in [references/skeleton.md](references/skeleton.md); read it when you write the first skeleton.

**Board outline** (`[board] outline_source = "mechanical"`, the default for new projects). The mechanical side owns the board's outline, mounting holes and thickness. A rectangle is `width_mm`, `height_mm` and optionally `corner_radius_mm` in `src/system.toml [board]`, with `mount_holes_mm` and `mount_hole_d_mm`. For any other shape (notches, cutouts, curves) add `src/mechanical/board_outline.py` with `def outline():` returning a build123d `Face` or `Sketch` (outer boundary plus cutouts; it may `import params` but must not use assemblies or the board STEP, so the build stays acyclic). Its size must equal `width_mm` x `height_mm`. Parts can `import board_outline` to cut the enclosure pocket from the same shape. Then run `./vibecad board-sync` to write it into the KiCad board (`--check` only reports); `./vibecad check kicad-params` fails when the board is stale. Connector positions are only checked, not moved. Set `outline_source = "kicad"` when the board is the source (designed or imported first).

**Fit rules** (`fit.toml`): any two assembly members must not interfere. Add `[[pair]]` entries with `contact = true` (board seats on its standoffs) or `min_clearance_mm`.

**Loop:**
1. Edit the part.
2. `./vibecad mechanical --render` builds changed parts (cached on source and params), runs the fit checks and writes `src/mechanical/generated/*.png`.
3. Look at the renders (the engineer can keep `./vibecad watch` running to see each change in the 3D viewer). Fix failures rather than loosening `fit.toml`.
4. Update the intent note, any affected decision, and run `./vibecad check`.

Name printed walls `<name>_wall_mm` in `src/system.toml`; `./vibecad check printability` compares them and the built geometry with the print process; the rest of the print rules are in `dfm-print`.

## Done when

- `./vibecad mechanical --render` builds and the fit checks pass.
- `./vibecad check features` and `./vibecad check` pass.
- You looked at the renders, and the intent note and any affected decision match the part.
