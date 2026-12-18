---
name: pcb-layout-rules
description: Lay out a board that the chosen fab can build and that works - stackup, trace and via limits from the board house, placement, decoupling, return paths, keepouts, silkscreen, outline. Use when placing parts, routing, or when DRC or `./vibecad check board-rules` complains. Editing the KiCad files safely and running ERC/DRC is schematic-layout.
---

# PCB layout rules

`schematic-layout` is how to edit and verify KiCad files; this skill is what a good layout is. The limits come from the board house, not memory.

**Fab limits.** `[electrical] board_house` and `house_class` in `project.toml` select a `[[class]]` in `.vibecad/capabilities/<house>.toml` (layers, `min_trace_mm`, `min_space_mm`, drill, annular ring, copper-to-edge, silk, board size, thickness, finishes). `./vibecad rules` writes them into `src/electrical/<project>.kicad_dru` (KiCad's DRC enforces them) and into `docs/vendors/capabilities.md`. `./vibecad check board-rules` checks layers, board size and thickness against the class offline. Re-run `./vibecad rules` after changing house or class, and never edit the `.kicad_dru` by hand. If the profile says `verified = false`, compare with the vendor's live page before an order. Staying well above the minimum (about 1.5x on traces, spaces and drills) costs little and raises yield.

**Placement (before routing)**
1. Fix the outline, mounting holes and connector positions first: they come from `src/system.toml` (`schematic-layout`, board-sync).
2. Place by function and signal flow: connectors and mechanically constrained parts, then the main IC, then its support parts. Keep symmetric what the mechanical design needs symmetric (balance, light paths).
3. Keep the hand-assembly reality in view: `./vibecad check solderability` against `[workshop]`; leave space for an iron or tweezers and for the fab's pick-and-place edge clearances if assembled by a house.

**Power and ground**
- Decoupling capacitor as close as the pad allows to the pin it serves, with the shortest loop through the cap, the pin and its return via. A 100 nF per supply pin is a start; the datasheet's layout section overrides it.
- A solid ground plane under signal layers on a 4-layer stack (signal, ground, power, signal) is the default; do not cut it with slots under fast or analog traces. On 2 layers, route ground as a plane or a tight grid, not a daisy chain.
- Power traces sized for the current, not the minimum width; check with the load numbers from `power-design`.
- Pulsed loads (LEDs, radios, motors) get their own local bulk capacitance close to the load (see `power-design`).

**Signals**
- Keep sensitive nodes (analog inputs, magnetometer or sensor lines, high-impedance feedback) short and away from switching nodes and pulsed currents.
- Bus lines (I2C, SPI) short, length-matched only where the datasheet asks. Series resistors near the driver where edges ring.
- Give each fast signal a ground return directly under it; change layers only with a ground via beside the via.
- Antennas and sensors: follow the module's keepout (no copper, no metal parts) exactly; note it in the board README.

**Vias, copper, edges**
- Vias at or above the house minimum, away from pads (or tented) so solder does not wick; avoid via-in-pad unless the house offers filled vias.
- Pour with sensible clearance, thermal reliefs on hand-soldered pads, no acute-angle copper slivers, copper keeps `min_copper_to_edge_mm` from routed edges.
- Mouse bites, tabs and fiducials only where the assembly route needs them.

**Silkscreen and marks.** Text at or above `min_silk_height_mm` and `min_silk_width_mm`, off pads, polarity and pin 1 marked, and the version text the `release` skill requires (`marking` rule).

**Thermal.** Know the power each part dissipates (datasheet, from `power-design`); give hot parts copper area and vias to a plane, and check the result against the part's limits rather than adding copper by habit.


## Done when

- `./vibecad rules`, `./vibecad electrical` (DRC), `./vibecad check board-rules` and `./vibecad check solderability` show no new findings (accept one only in `src/electrical/checks.toml` with a reason).
- You read `board_top.png` and `board_bottom.png` as a person would.
