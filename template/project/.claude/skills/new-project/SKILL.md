---
name: new-project
description: Kick off a VibeCAD project. Use right after `copier copy`, or when requirements.md is still the template stub. Elicits requirements, fills params and the overview docs, and writes the first decisions.
---

# New project kickoff

1. Read `project.toml`, `docs/requirements.md`, `docs/next-steps.md`, `params/system.toml`. Confirm the project name and what it is with the engineer in one or two sentences.
2. **Brainstorm briefly, then elicit requirements.** Ask only what you cannot reasonably infer: what it must do, size, power, how it is used, budget (`sourcing.cost_target_usd`), quantity, who builds it and with what tools (`[workshop]` in `project.toml`). Prefer proposing a concrete list and asking what to change.
3. Write `docs/requirements.md` as a table: `R1..Rn`, one testable sentence each, and a "Verified by" column naming a check (`fit`, `kicad-params`, `firmware host test`, ...) or `manual` with the bench note that will hold the evidence.
4. Write the first decisions for choices already made (architecture, main parts families, board form factor, enclosure approach, firmware platform). Follow the `decision-record` skill. Keep rejected options.
5. Fill `docs/overview/system.md` (block diagram in text or mermaid, how subsystems meet) and stub the other overview docs.
6. Put cross-domain values you now know (board size, mounting holes, connector positions, pins) in `params/system.toml` with units in the key names. Update the board outline in KiCad to match, then run `tools/build check`.
7. Update the README status table and `docs/next-steps.md`.
8. Run `tools/build decisions` and `tools/build check`, commit, and summarise what you wrote and what is still open.

Do not pick vendors that contradict `project.toml`. If a choice there is wrong, propose changing it with a decision record.
