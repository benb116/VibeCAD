---
name: power-design
description: Build a power budget and choose the supply architecture - source and rails, regulator or none, average and peak load, storage capacitance, battery life, brownout and startup. Use when picking a battery or regulator, adding a load, or when runtime or standby current matters. Part choice is part-selection; layout of the power nets is pcb-layout-rules.
---

# Power design

Do the arithmetic first and keep it in the repo, so a later change can be checked against it.

1. **List the modes** the product has (off, standby or sleep, active, peak or transmit, charge) and for each: duration or duty, supply voltage range, and current. Take currents from datasheet tables at the real supply voltage and temperature, not the typical headline; add leakage for every part that stays powered (capacitors, protection diodes, pull resistors across a live line, LEDs' off current).
2. **Write the budget** as a small table in `docs/architecture.md` (or a `docs/bench/` note when measured): mode, load, current, share of the total, and the average current over a use cycle. Standby usually dominates battery life long before the active current does, so size that first.
3. **Source and rails.** State the source's real capability: nominal and end-of-life voltage, internal resistance, maximum pulse current, and temperature effect (coin cells sag under pulses and when cold, which is why reservoirs exist). Derive the lowest and highest supply the loads must tolerate and check each part's operating range at both ends, including the MCU's brownout level and any clock or flash limit at low voltage.
4. **Regulator or not.** A regulator adds its quiescent current and dropout; with no regulator every load must tolerate the whole source range. Compare options with `trade-study` and record the result with `decision-record` before committing to one; quiescent current counts in the standby row.
5. **Pulsed loads.** If a load's peak current exceeds what the source can give without sagging, size a local reservoir (series resistance plus capacitance, so the source sees an average current); compute the droop from the capacitance and pulse: dV = I x t / C, with the capacitor's DC-bias derating at the working voltage. Say which capacitor type was chosen and why (leakage matters in standby; tantalum and electrolytic leakage is usually too high for a micro-amp budget).
6. **Battery life** = usable capacity (derated for current, temperature and cut-off voltage) divided by the average current from the budget. State the assumptions and the result with its margin against the requirement.
7. **Startup, brownout, reverse polarity, short circuit:** say what happens in each and which part handles it (a series diode costs voltage, a FET costs a part; justify the choice, do not skip it).
8. **Unused pins and idle states** are part of the budget: record how every GPIO and peripheral is left before sleep (`firmware` skill, `src/firmware/`), since a floating or driven pin can cost more than the sleep current.

**Make it checkable**
- Put the supply limits and key currents in `src/system.toml` with units in the key names, so firmware and the board agree.
- Cite the budget row in `docs/requirements.md` and name its evidence: a project check that recomputes battery life from the table (see "Project checks" in `AGENTS.md` and the `[[checks.project]]` example in `project.toml`), or `bench:<note>` with a measured current.
- Measure on the bench before believing it (`bench-results`): supply current in each mode with a source meter, and the supply voltage during the peak pulse. Update the table with measured values and the requirement's evidence.
- Mass and cost of the cell and parts belong in `docs/budget.toml`.

## Done when

- The budget table is in the docs, its limits and key currents are in `src/system.toml`, and `./vibecad check` passes.
- The requirement that depends on it names its evidence (a project check or `bench:<note>`).
- Mass and cost of the supply parts are in `docs/budget.toml`.
