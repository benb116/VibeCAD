---
name: fasteners-and-joints
description: Choose how parts are joined - screws, heat-set inserts, nuts, snap fits, press fits, adhesive, magnets - and size the holes, bosses and engagement. Use when a design needs a joint or a repeatable assembly and disassembly. Buying the hardware is part-selection; clearances are fits-and-tolerances.
---

# Fasteners and joints

**1. Decide the joint from how it is used**, and write the answer in the part's design-intent note:
- Opened more than a few times (battery, service): screw into an insert or nut, or a designed snap that survives cycles. Not a bare screw in plastic.
- Opened rarely or never: snap fit, press fit, adhesive, or ultrasonic-style melt.
- Needs to look or sound a particular way, hold a seal, or avoid metal near a sensor: say so, because it removes options (for example screws or magnets near a magnetometer; use the requirement text).
- Compare options with `trade-study` when more than one is credible and the choice is costly to reverse; record it with `decision-record`.

**2. Take sizes from standards, not memory.** `bd_warehouse` (see `mechanical-design`) generates ISO screws, nuts and washers with the right clearance and head dimensions: use it for the model, and keep the size and length in `src/system.toml`. For the printed hole or boss, take the dimension from the **insert or screw supplier's drawing** (hole diameter, depth, minimum wall around it) and apply the print process offset from `fits-and-tolerances`. Choose the real part with `part-selection` (Mechanical parts) and record its supplier number next to the STEP file in `src/mechanical/purchased/`.

**3. Rules that apply in plastic**
- **Heat-set inserts:** hole slightly undersized per the insert's datasheet, extra depth for displaced material, a wall around the boss of at least the insert's stated minimum, and the printer's accuracy in mind (`dfm-print`). Needs a soldering iron or insert tip: check `[workshop]`.
- **Self-tapping screws into plastic:** one-time or low-cycle only; follow the screw maker's pilot hole table.
- **Through-bolts:** the nut pocket (hex or square) must hold the nut against turning, with clearance for tool or finger.
- **Engagement:** thread engagement of at least about 1x the screw diameter in metal, more in plastic or inserts; the screw must not bottom out or break through a visible face.
- **Snap fits:** a cantilever's strain is set by its length, thickness and deflection; keep it within the material's limit and test a print. A lead-in angle eases assembly and a lock angle sets how hard it is to release.
- **Press fits:** only with a bench-measured process; otherwise use location features plus a screw or snap.
- **Magnets:** pockets must keep poles consistent and leave a wall thin enough to hold; mind the sensors and the "looks ordinary when off" requirements.
- **Adhesive:** leave a bond area and a place for squeeze-out; say which adhesive suits the material.
- **Symmetry and balance:** a spinning, held or balanced part needs fasteners placed symmetrically; add the fastener mass to `docs/budget.toml`.

**4. Check it.** Place the hardware in the assembly with `ctx.part` or `bd_warehouse` and add `[[pair]]` entries in `src/mechanical/checks/fit.toml` so a screw does not collide with the board or a pocket wall. Run `./vibecad mechanical --render`, look for access to the screw head and the tool, then `./vibecad check`.

## Done when

- `./vibecad mechanical --render` builds and the fit rules for the hardware pass.
- `./vibecad check` passes.
- The hardware is recorded (`part-selection`) and its mass is in `docs/budget.toml`.
