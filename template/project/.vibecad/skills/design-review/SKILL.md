---
name: design-review
description: Review a pull request against the requirements and decisions - read the visual diff comment, check named features, decisions, params and BOM, and report what needs a human look. Use when asked to review a PR or a design change. Writing the PR story is pr-walkthrough, not this.
---

# Design review

Review the change as a design, not just as a diff. Start from what CI already produced.

1. **Read the PR comment** ("Visual diff", posted by CI): the walkthrough (the author's story), the 2-3 pictures, the part, parameter and BOM tables, the named features touched and the viewer link. If there is no comment yet, run `./vibecad diff --base origin/main` and read `build/site/summary.md` and `diff.json`. Open the viewer (`./vibecad serve`) for anything the pictures don't settle, using `#scene=<scene>&mode=diff&feature=<name>`.
2. **Decisions.** `./vibecad status` and `git diff origin/main -- docs/decisions` show what changed. Does the PR change *why* the design is the way it is without adding or superseding a decision? Is an accepted decision silently contradicted (check `docs/decisions/README.md`)? Do the decisions touched cite requirements that exist?
3. **Requirements.** Read the "Requirements" section of the PR comment (or run `./vibecad requirements`): each requirement is `pass` (every check and budget named in its "Verified by" cell passed), `fail`, `manual` (a bench note or sign-off, no automated evidence) or `open` (nothing covers it, or a check could not run). A `fail` blocks the merge. For each requirement the change could affect (named by the decisions, the parameters and the parts touched), say what its status is and whether the evidence still means anything: a `pass` from a check that the change loosened (`fit.toml`, `checks.toml`, a budget target) is not a pass. `manual` evidence is only as old as its bench note: if the change touches what the note measured, say it needs a new one. `open` is a finding, not a failure; propose the check, budget or bench note that would close it. Also read the budgets table (mass and cost estimates against `docs/budget.toml`): a thin margin or a "not computed" budget is worth a line.
4. **Physical sense.** Parameters that cross domains (`src/system.toml`): did board, mechanical and firmware all follow? Named features touched: do their intent notes still describe them? Fit rules and ERC/DRC accepted findings (`src/mechanical/checks/fit.toml`, `src/electrical/checks.toml`): was any loosened or added, and is the reason given?
5. **Parts.** BOM changes: every new line has an MPN, a sourcing row, stock (`./vibecad bom-refresh`), and is allowed by the workshop (soldering tools, magnification in `project.toml`; `./vibecad check solderability` warns when it is not, and any new `[[solderability.accepted]]` entry needs its reason read).
6. **Release impact.** `./vibecad status`: does this PR break anything the next release needs?

Report: the verdict first (ok to merge, merge after fixes, or needs discussion), then findings ordered by risk, each with the file or feature and the fix. Say what you did not check (anything needing a bench, a real distributor lookup, or a KiCad run that didn't happen). Don't post on the PR unless asked.

## Done when

- The report opens with a verdict, then findings by risk, each with the file or feature and the fix.
- Every requirement the change could affect has a status you read (`./vibecad requirements`), and `./vibecad status` was read for release impact.
- The report says what you did not check.
