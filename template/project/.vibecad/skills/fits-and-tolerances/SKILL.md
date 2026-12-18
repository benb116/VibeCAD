---
name: fits-and-tolerances
description: Choose clearances, interference and tolerance stacks between mating parts and write them as parameters and fit.toml rules. Use when two parts must slide, press, snap or seat together, when a fit is tight or loose on the bench, or when adding a `[[pair]]` to fit.toml. Not for printer limits (dfm-print) or screw sizes (fasteners-and-joints).
---

# Fits and tolerances

A fit is a number with a source. Every clearance in the design is a named parameter in `src/system.toml` (units in the key, for example `lid_clearance_mm`) with a comment saying where it came from: the process profile, a bench note, or a stated assumption. Parts use `params.<section>.<key>`; they never hold the number themselves.

**Where the numbers come from**
1. **Process accuracy:** `hole_tolerance_mm` in the chosen print profile (`.vibecad/capabilities/<service>.toml`) is the baseline error of a printed hole; shafts and outside faces typically err the other way, so a mating pair can be off by about twice that. Machined and bought parts: use the supplier's drawing, not the nominal.
2. **Bench evidence:** a measured gap from a real print beats any rule. Use the `bench-results` skill and change the parameter with a comment naming the note.
3. **Assumption:** if you must guess, write "assumed, not yet measured" next to the parameter so the review sees it.

**Choose the fit type**
- **Clearance (slides or rotates):** nominal gap about the process error plus a margin; state the target as a gap, not a pair of sizes.
- **Location (seats without play):** a smaller gap, and a lead-in chamfer so it still starts.
- **Interference (press or heat-set):** only with a measured process; otherwise use a snap or a screw (`fasteners-and-joints`).
- **Seam or lid:** the gap is visible; decide it from looks and light leak, then check by render.

**Stack up the worst case.** For a chain of parts (board in pocket, pocket in shell, shell to lid) add the tolerances along the chain and compare the total with the clearance you have. Write the stack as a short table in the part's design-intent note: link, nominal, plus or minus, source. If the worst case does not close, change the design (a datum, a compliant feature) before tightening numbers.

**Encode it so the check can fail**
- Add a `[[pair]]` to `src/mechanical/checks/fit.toml` with `contact = true` for seated parts or `min_clearance_mm = <the parameter's value>` for gaps. Do not loosen an entry to get a pass; change the geometry or the parameter and say why.
- The board has its own tolerances: board outline and holes come from `src/system.toml [board]`, and connector positions are compared by `./vibecad check kicad-params`. Do not add extra slop in the part for a board dimension that is already a parameter.
- Run `./vibecad mechanical` (fit checks) and `./vibecad check`.

**When it does not fit on the bench:** measure the gap, record it (`bench-results`), change the parameter, rebuild. If the same fit failed twice, write a decision or a study instead of a third tweak.

## Done when

- Each fit is a parameter in `src/system.toml` and a `[[pair]]` in `fit.toml`, not a number in a part.
- `./vibecad mechanical` (fit checks) and `./vibecad check` pass.
