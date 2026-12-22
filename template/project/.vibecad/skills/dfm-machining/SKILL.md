---
name: dfm-machining
description: Design a milled or turned part so a machine shop can make it - inside corners, pockets, holes, walls, threads, tolerances, finishes, materials. Use when a part is (or could be) metal or CNC plastic, or when `./vibecad check machinability` fails. For printed parts see dfm-print; for fit offsets see fits-and-tolerances.
---

# Design for milling and turning

**Say how the part is made, in its file.** The process decides which checks, fab package and quote it goes into; without `PROCESS` a part is printed.

```python
PROCESS = "cnc-milled"       # or "cnc-turned"
MATERIAL = "aluminum-6061"   # the family first: aluminum, stainless, steel, brass, copper, titanium, pom, nylon, abs, pc, peek, pmma
FINISH = "bead blast, clear anodize"   # optional; left out means as machined
```

`project.toml` `[sourcing] machining_service` picks the shop (`jlccnc`, `pcbway-cnc`, `xometry`); ask the engineer, do not choose for them. Its limits are data in `.vibecad/capabilities/<service>.toml`. They are `verified = false`: say so when a design sits near one, and compare with the vendor's page before the first order. `[sourcing.machining_limits]` overrides them.

**Decide before modelling**
- **Is machining needed?** Say what the print cannot do: stiffness, heat, wear, threads that survive, a sliding fit, mass, looks. Record the choice (`trade-study` if open, then `decision-record`).
- **Turned or milled?** Mostly round about one axis (pins, spacers, knobs, bushes, shafts) is turned and usually cheaper. Flats or cross holes on a turned part need a second operation: keep them few.
- **Which stock?** Size the outer envelope to sit just inside a standard bar or plate, so a face can be left as stock.

**Milled parts**
1. **Inside corners along the tool axis need a radius** at least `min_internal_radius_mm`: an end mill is round. Better, make it about 1/3 of the pocket depth or more, and slightly larger than a standard cutter radius so the tool does not stop in the corner. Floor-to-wall corners can stay sharp. Where a square part must seat in a pocket, add a dog-bone relief or round the mating part.
2. **Pocket depth** at most `max_pocket_depth_ratio` times the corner diameter. Deeper costs much more or cannot be done.
3. **Undercuts** and anything no straight tool can reach need special cutters or more setups. Every new direction the tool must come from is a setup: keep features on as few faces as possible.
4. **Walls** at least `min_wall_mm` (metal) or `min_wall_plastic_mm`, and tall thin walls chatter: keep height under about 4 to 10 times the thickness.

**Turned parts:** one axis for every round face; a relief groove where a thread or a bearing seat meets a shoulder; long slender parts deflect (keep length under about 4 diameters unless supported); leave the tool nose a small radius in inside corners.

**Holes and threads**
- Use standard drill sizes, depth at most `max_hole_depth_ratio` diameters; a flat-bottomed blind hole costs more than a drill point.
- **A STEP file carries no thread.** Model the hole at the tap drill size (or what the vendor asks: read its instructions), and write each thread (size, pitch, depth) in a drawing or the order notes. Leave unthreaded depth below a blind tapped hole. Engagement rules are in `fasteners-and-joints`; in aluminum plan for at least 1.5 to 2 diameters.

**Tolerances and finish**
- Everything not called out gets the shop's general tolerance. Call out only fits that matter (bearing seats, dowels, sliding faces), with a number from the mating part's drawing: each tight tolerance raises the price.
- Anodize, plating and powder coat add thickness and can close a fit: say which faces are masked. Anodize is not conductive, so a grounded metal part needs a bare spot.

**Electronics.** Metal shields radios and disturbs magnetometers, and conducts: check the board keepouts (`pcb-layout-rules`), clearance to solder joints, and whether the part must be earthed.

**Order.** `./vibecad fab --for <service>` puts STEP files and `parts.csv` (process, material, finish) in `build/fab/<service>/`; write threads, tolerances and masking in `docs/fab/<service>.md`, then follow `fab-handoff`.

**Loop.** Edit, `./vibecad mechanical --render`, `./vibecad check machinability` and `./vibecad check fit`. The check cannot judge tool access in general, threads or tolerances: look at the render and say what you checked. Record what the shop rejected or charged extra for with `bench-results`.

## Done when

- `./vibecad mechanical --render` builds.
- `./vibecad check machinability` and `./vibecad check fit` pass, with each accepted finding given a reason.
- Threads, tight tolerances and finish are written in `docs/fab/<service>.md`.
