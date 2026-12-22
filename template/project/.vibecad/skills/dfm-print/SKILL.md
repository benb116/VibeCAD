---
name: dfm-print
description: Design a part so the chosen print service or home printer can make it - wall and feature limits, orientation and supports, holes, snap fits, warping. Use when shaping or reviewing a printed part, or when `./vibecad check printability` fails. For milled or turned parts see dfm-machining; for fit offsets between parts see fits-and-tolerances; for screws and inserts see fasteners-and-joints.
---

# Design for 3D printing

The limits are data, not memory: `project.toml` `sourcing.print_service` (and `sourcing.print_process` to choose one) points to `.vibecad/capabilities/<service>.toml`, whose `[[process]]` entries give `min_wall_mm`, `min_feature_mm`, `hole_tolerance_mm` and `build_volume_mm` per process (`docs/vendors/capabilities.md` lists them). Read the chosen process first; if the profile says `verified = false`, say so when a design sits near a limit.

**What is checked.** `./vibecad check printability` compares every `*wall_mm` key in `src/system.toml` with `min_wall_mm`, and every built part's bounding box with `build_volume_mm`. So: **name every printed wall `<something>_wall_mm` in `src/system.toml`**; a wall hard-coded in a part file is invisible to the check. It also **measures the built geometry**: it samples each part's `build/mechanical/<part>.stl`, casts a ray inward from each sample and warns where a region of at least 1 mm² is thinner than `min_wall_mm`, with its position and the named feature it falls in (sampled, so it can miss a spot or flag a harmless one; tapering at sharp edges is ignored by the area rule). A known thin spot is accepted with a reason in `src/mechanical/checks.toml` (`[[printability.accepted]]` with `part`, optional `feature`, `reason`); `protrusion_features = ["lid.screw_boss"]` holds named features to the process's `min_protrusion_wall_mm`, when the capability file gives one. The check does not see holes or overhangs: those are on you, below.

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
