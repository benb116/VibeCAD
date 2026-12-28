---
name: verify-requirements
description: Back the requirements in docs/requirements.md with evidence in code - find existing tests and checks that already cover them, write project checks or host tests for the gaps, and say what stays on the bench or a person's judgement. Use when requirements are marked manual or open, after adding or changing one, or when asked how a requirement is verified. Recording a measurement is bench-results; reviewing a PR is design-review.
---

# Verify requirements

The aim is that every claim which can be tested by code is, and that what is left as `manual` is left there on purpose.

1. **Read the current state:** `./vibecad requirements` and `docs/requirements.md`. Then read what already tests the design: `./vibecad check --list`, `[[checks.project]]` in `project.toml`, the check scripts, the host tests under `src/firmware/test/`, `src/mechanical/checks/fit.toml`, `docs/budget.toml` and the notes in `docs/bench/`. Search the source for requirement ids (`R5`): tests and comments often name the one they serve.
2. **Split each requirement into claims.** One sentence often holds several ("answers in style, on topic, at most 45 characters" is three). Put each claim in one kind:

   | Kind | Evidence | Examples |
   | --- | --- | --- |
   | Computed from the design | a built-in check, a budget, or a project check | sizes, clearances, access, mass, cost, battery life from measured currents, pin and parameter agreement |
   | Logic | a firmware host test (`firmware`) | limits, timeouts, fallbacks, state machines, parsing |
   | Physical | a bench procedure and `bench:<note>` | current draw, timing on hardware, fit of a real print |
   | Judgement | `manual`, with who decides and how | looks, style, feel |

3. **Link what exists first.** It costs nothing. Cite a check only if reading it shows it would fail when the claim is broken: a passing suite that never touches the claim is not evidence, and neither is `fit` for a dimension that no rule measures.
4. **Propose the gaps** as a short table (requirement, claim, kind, the check or test, effort), cheapest and riskiest first. Follow `[workflow] autonomy` on whether to ask before writing them.
5. **Write the checks.**
   - A design check is a script in `src/<discipline>/checks/` with a `[[checks.project]]` entry (`name`, `run`, `inputs`, `description`). Name the requirement in its docstring.
   - **Measure the built thing, not the parameter that asked for it** (`built_part` or the assembly from `vibecad.mechanical`; the netlist or board for electrical). A parameter can say 2 mm while the shape has no such feature.
   - The limit comes from the requirement's own words. Keep it as a named constant with the id in a comment. If the requirement has no number ("about", "intelligible"), ask for one or leave the claim to a person: do not invent a limit.
   - Logic is tested where it runs: move it into a hardware-independent module if a host test cannot reach it.
6. **Show that each new or newly cited check can fail.** Break the design or the code for a moment (shrink the opening, raise the limit's input, invert the condition), run the check, see it fail, restore, and run it again. Confirm `git status` holds only what you meant to change. A check never seen to fail is not evidence.
7. **Update the table.** In "Verified by" list the checks and notes, and keep `manual` when any claim is left to a person: the status then reads `manual`, which is honest. Under the table, say for each requirement which test or check covers which claim and what is left (the table can only cite a whole check, and `firmware` means the whole host suite, so name the test functions here). Write these notes as a list, not a second table: any table row that starts with an id is read as a requirement.
8. **Bench claims** get a procedure the engineer can follow (setup, steps, pass limit), in `docs/bench/procedures/` or `docs/next-steps.md`. An existing bench note is cited only for what it measured, on the hardware it measured.

Never reword a requirement or loosen a check to make it pass. A failing check is a finding: report it.

Run `./vibecad check` and `./vibecad requirements` before committing.

## Done when

- Every requirement has evidence or says why it is left to a person.
- Each cited check was read or seen to fail for the claim it covers.
- `./vibecad check` and `./vibecad requirements` were run, and anything that could not run here (and why) is stated.
