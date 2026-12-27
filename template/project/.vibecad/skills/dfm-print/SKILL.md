---
name: dfm-print
description: Design a part so the chosen print service or home printer can make it - wall and feature limits, orientation and supports, holes, snap fits, warping. Use when shaping or reviewing a printed part, or when `./vibecad check printability` fails. For milled or turned parts see dfm-machining; for fit offsets between parts see fits-and-tolerances; for screws and inserts see fasteners-and-joints.
---

# Design for 3D printing

The limits are data, not memory: `project.toml` `sourcing.print_service` (and `sourcing.print_process` to choose one) points to `.vibecad/capabilities/<service>.toml`, whose `[[process]]` entries give `min_wall_mm`, `min_feature_mm`, `hole_tolerance_mm` and `build_volume_mm` per process (`docs/vendors/capabilities.md` lists them). Read the chosen process first; if the profile says `verified = false`, say so when a design sits near a limit.

**What is checked.** `./vibecad check printability` compares every `*wall_mm` key in `src/system.toml` with `min_wall_mm`, and every built part's bounding box with `build_volume_mm`. So: **name every printed wall `<something>_wall_mm` in `src/system.toml`**. It also checks **the built geometry** of each printed part (build it first: `./vibecad mechanical`), and these fail the check, in CI and at release:

- `wall`: material thinner than `min_wall_mm`, sampled every 0.2 mm. Only places where the two faces are roughly parallel count, so chamfers, countersinks and sharp edges are not findings.
- `hole`: a hole below `min_hole_mm`, where the process gives one.
- `cavity`: a sealed void, on resin and powder processes (`traps_material`): add escape holes.
- `mesh`: the STL of a one-piece part is not watertight.

Two only warn: `gap` (a slot narrower than `min_feature_mm` may print closed) and `solids` (the part is several separate pieces). Each finding gives the rule, position, box and named feature. It cannot see overhangs or orientation: those are on you, below.

**Fix a finding in the geometry first.** Accept one only when it is meant and will print, with a reason, as narrowly as possible, in `src/mechanical/checks.toml`:

```toml
[[printability.accepted]]
part = "lid"
rule = "wall"          # default
feature = "snap_rib"   # optional
box = [[0, 0, 0], [5, 5, 2]]  # optional: the box the finding printed
min_mm = 0.5           # optional: fail again if it gets thinner than this
reason = "the rib is a snap hook; it flexes by design"
```

Don't set `severity = "warning"` to get CI green; that is the engineer's choice. `[printability]` also takes `min_wall_mm` (the project's own, stricter wall: use it instead of writing a wall script), `sample_spacing_mm`, `min_area_mm2` (default 0.2) and `protrusion_features = ["lid.screw_boss"]` (held to the process's `min_protrusion_wall_mm`).

**Decide the process before the geometry.** FDM, SLA and MJF/SLS differ in wall minimum, hole accuracy, supports and brittleness; compare them with the `trade-study` skill if the choice is open, and record it in a decision. Design for one process; a second one is a redesign.

**Rules to apply, each with the number from the profile**
1. **Walls** at least `min_wall_mm`; give load-bearing or snapping walls more (about 1.5x), and keep wall thickness uniform to limit warping and sink.
2. **Smallest feature** (rib, pin, text stroke, gap) at least `min_feature_mm`. Letters and light slots are features: check their stroke width.
3. **Orientation.** Pick the build direction per part and write it in the design-intent note ("prints lid-down, no supports"). Layers are weakest across the build direction: do not put a snap hook or thin pin so its load pulls layers apart. The face on the bed is the flattest and most accurate; the top is the roughest.
4. **Overhangs.** On FDM keep angles within about 45 degrees of vertical, or add a chamfer instead of a flat ceiling; bridges stay short. SLA and MJF need drain or powder-escape holes for any enclosed cavity (at least 2, in the part's lowest and highest spots).
5. **Holes** print undersized: add `hole_tolerance_mm` to the nominal (see `fits-and-tolerances`), and for screw holes use the clearance or insert size from `fasteners-and-joints`, not the thread size. Small holes along the build axis print better than horizontal ones on FDM.
6. **Snap fits and living hinges** need the material's strain limit, not a guess: PLA is brittle (avoid), PETG, nylon and TPU flex. Prefer cantilevers with a root fillet and a lead-in chamfer, and test one on the bench (`bench-results`) before repeating it.
7. **Flat bottoms and corners:** a chamfer or radius on the bed-side edge avoids "elephant foot"; round long thin parts' corners to limit warping.
8. **Mass and fill.** If the design has a mass budget (`docs/budget.toml`), set the part's `material` and `fill` there, since a real print is rarely solid.

**Loop.** Edit the part, run `./vibecad mechanical --render`, then `./vibecad check printability` and `./vibecad check fit`. For anything the checks cannot see (overhangs, thin letters), look at the render and say what you checked. When a real print differs from the model, record it with `bench-results` and change the parameter, not the part file.

## Done when

- `./vibecad mechanical --render` builds.
- `./vibecad check printability` and `./vibecad check fit` pass.
- You looked at the render for what the checks cannot see, and said what you checked.
