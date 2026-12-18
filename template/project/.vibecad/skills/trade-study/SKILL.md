---
name: trade-study
description: Compare design options against weighted criteria, write the study in docs/studies/, and turn the result into a decision record that keeps the rejected options. Use when a choice has several credible options and the reasons should be kept. A small or obvious choice goes straight to decision-record.
---

# Trade study

A trade study is for a choice that is costly to reverse or has several credible options (a display, a compute module, a fastener scheme, a manufacturing process). A small or obvious choice goes straight into a decision record.

1. **Frame the question** in one sentence and link the requirements it serves (`R<n>` from `docs/requirements.md`) and the decisions it depends on. Ask the engineer for anything that isn't written down: budget, deadline, tools in `[workshop]` of `project.toml`, what they will not accept.
2. **Separate must-haves from preferences.** Must-haves come from requirements and are pass/fail: an option that fails one is out, with the reason, and is not scored. Preferences become **criteria** (cost, mass, power, size, availability, effort, risk, learning value), each with a weight and, where possible, a number measured the same way for every option.
3. **List the options** (3 to 6, plus "do nothing" or the current design when it applies). Find real ones: for bought parts, electronic or mechanical (hardware, bearings, stock, enclosures), use the `part-selection` skill and cite MPNs and the date of any stock or price; for mechanical options, name the parameters each would set. Every fact needs a source (datasheet, distributor page, vendor guide, bench note, calculation) linked in the study. Mark guesses as guesses.
4. **Score** each option on each criterion, from the facts, on a stated scale (for example 1 to 5 with what each end means). Show the weighted total, and also the spread: which criterion decides the result, and whether the ranking survives a different weighting. If it doesn't, say so; the engineer's priorities are what decide, not the arithmetic.
5. **Write `docs/studies/NNNN-kebab-slug.md`** (same number as the decision it feeds, from `docs/studies/TEMPLATE.md`): question, must-haves, options, criteria and weights, the scored table, sensitivity, recommendation, open risks and what to test first (a bench note, if it can be tried cheaply).
6. **Propose, then record.** Present the recommendation and the one or two things that would change it. When the engineer chooses, use the `decision-record` skill: the decision's Why summarises the result in a few lines and links the study; Rejected lists the other options with the reason each lost. Update parameters or requirements the choice implies. If the engineer picks against the recommendation, record their reason, not yours.

Keep the study short. Detail the options that came close, give the rest one line. Don't edit a study after its decision is accepted; if facts change, write a new study or supersede the decision.

Run `./vibecad decisions` and `./vibecad check decisions` after recording.

## Done when

- `docs/studies/NNNN-*.md` exists with the scored table, sensitivity and what to test first.
- `./vibecad decisions` and `./vibecad check decisions` pass after the decision is recorded.
- The engineer's choice, not your recommendation, is what the decision records.
