---
name: mechanical-design
description: Author or change a mechanical part or assembly in build123d, run the fit checks, render, and keep the design-intent note. Use for any change under src/mechanical/.
---

# Mechanical design (build123d)

**Layout.** One file per part in `src/mechanical/parts/<name>.py`, assemblies in `src/mechanical/assemblies/<name>.py`, fit rules in `src/mechanical/checks/fit.toml`, vendor STEP files in `src/mechanical/purchased/`. For a bought part with no CAD (often Amazon), model it from the listed dimensions and record the ASIN, seller and where the dimensions came from.

**A part file** has:
- a module docstring that is the **design-intent note**: what the part does, its key features, which parameters drive them;
- `import params` and uses `params.<section>.<key>` for anything that crosses into electrical or firmware (board size, holes, connector positions, clearances). Never copy a number from the board into a part. If a new shared value is needed, add it to `src/params/system.toml` (units in the key name) and make the KiCad board agree;
- `def build():` returning a build123d shape.

**Named features.** Give features stable names, `<part>.<feature>` (`lid.snap_rib`, `base.usb_cutout`), and name them on a `Features:` line of the intent note. Add a `features()` that returns `{name: shape}`: the geometry each name stands for, in the part's frame (the rib's solid, the cutout's volume; it may be a compound). The viewer lists them and highlights the one you click; the PR comment lists the ones a change touches; `./vibecad check features` warns when the note and `features()` disagree. Also label the part's shape (`shape.label = "lid"`).

**An assembly file** defines `build(ctx)` returning `{name: shape}` in one frame. `ctx.part("lid")` gives a built part; `ctx.board` is the board STEP from `src/electrical/generated/board.step`, normalised so its minimum corner is the origin and its bottom face is at z=0. Place it by its params-derived offset.

**Fit rules** (`fit.toml`): any two assembly members must not interfere. Add `[[pair]]` entries with `contact = true` (board seats on its standoffs) or `min_clearance_mm`.

**Loop:**
1. Edit the part.
2. `./vibecad mechanical --render` builds changed parts (cached on source and params), runs the fit checks and writes `src/mechanical/generated/*.png`.
3. Look at the renders. Fix failures rather than loosening `fit.toml`.
4. Update the intent note, any affected decision, and run `./vibecad check`.

Printability limits for the chosen print service are in `docs/vendors/`; follow them (minimum wall, hole tolerances).
