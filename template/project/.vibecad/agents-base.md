## How this project works (VibeCAD template)

This block is generated from `.vibecad/agents-base.md` by `./vibecad agents` and replaced on every template update: do not edit it, add your own rules below the end marker. `./vibecad check agents` fails when it is out of step.

A mechatronic project (board, printed/machined parts, firmware) in one repo, built by CI. Choices in `project.toml`: distributors {distributors}, print service {print_service}, firmware toolchain {firmware_toolchain}; agents set up for: {harnesses} (`[agents] harnesses`). Open work: `docs/next-steps.md`; how it fits together: `docs/architecture.md` and `src/<discipline>/README.md`.

### Rules that are easy to break

1. **Edit only source.** Source is `src/` (`system.toml`, `electrical/*.kicad_*` and `lib/`, `mechanical/parts|assemblies/*.py`, `firmware/`) and `docs/`. Never hand-edit `src/*/generated/` (committed outputs, rebuilt by CI's bot) or `build/` (git-ignored).
2. **`.vibecad/` is the template's.** Never edit it (`./vibecad check template` warns about a hand-patched copy); `copier update --skip-answered --trust` replaces it and `python3 .vibecad/answers_diff.py` lists any answer it had to change. The skills and agent files (`CLAUDE.md`, `.claude/`, `.codex/`, `.gemini/`, `.agents/skills/`, `.mcp.json`) are generated: run `./vibecad agents` after changing `[agents]` or `sourcing.mcp`.{guard_note}
3. **Shared numbers live in `src/system.toml`**, with units in the key names. Parts `import params`, firmware gets `params.h`, and `./vibecad check kicad-params` compares the KiCad board with it. The KiCad files stay the source for the board itself.
4. **Decisions are about the product, and append-only.** One file each in `docs/decisions/`, only for what would still matter if the project moved to another repo, CI system or template (the rest goes in the PR or commit message, `docs/next-steps.md` or a comment beside the setting); never silently change an accepted one, supersede it (skill `decision-record`). Requirements R1..Rn in `docs/requirements.md` each name their evidence (a check, `budget:mass|cost`, `bench:<note>`, `manual`); `./vibecad requirements` reports each.
5. **Parts** (`src/mechanical/parts/<name>.py`) have a docstring design-intent note, a `build()` returning a build123d shape, and named features (`lid.snap_rib`) named in the note and returned by `features()`.
6. **Never invent a part number.** Electronic and mechanical parts (screws, magnets, bearings, stock) come from `sourcing.distributors` through the `part-selection` skill; bought mechanical hardware is recorded next to its STEP file in `src/mechanical/purchased/`. Supplier MCP servers: {mcp_note} (see `docs/vendors/sourcing.md`).
7. **New ERC/DRC findings fail CI.** Accept one only in `src/electrical/checks.toml` with a reason (same file for `solderability.accepted`).
8. **Design to the `[workshop]`** in `project.toml` (its tools and what it can hand-solder) and to `[project] description` (what the engineer wants to build).
9. **Follow `[workflow]` in `project.toml`**: `autonomy` says how self-directed to be, `commits` when to commit (default `ask`: do not commit unless told, never push to `main` or merge unasked). Every change is a PR to `main`.
10. **Log purchases** in `docs/orders/index.csv` (one row per order plus its own file); estimates stay in `docs/budget.toml`. Finished items in `docs/next-steps.md` move to its "Completed" section with date and PR.

### What to run

{hook_note} (`python3 vibecad ...` on Windows). `./vibecad --help` lists every command and `./vibecad check --list` every check; `check --json`, `requirements --json` and `status --json` print machine-readable results. Run `./vibecad check` before committing; CI only calls `./vibecad` commands, so anything it does you can do locally.

| You changed or want | Run |
|---|---|
| a part or assembly | `./vibecad mechanical`, then `./vibecad check` |
| the schematic or board | `./vibecad electrical`, then `./vibecad check` (ERC/DRC, `kicad-params`) |
| firmware or `[pins]` | `./vibecad firmware` |
| docs, requirements or decisions | `./vibecad docs`, `./vibecad decisions`, `./vibecad requirements` |
| a patent report | `./vibecad patents` (index and lint of `docs/patents/`; `--new <number>`, `--stamp <number>`, `--view` to read them and change judgements, `--export <number>`) |
| everything, as CI runs it | `./vibecad ci [--base origin/main]` (or `./vibecad all`) |
| a PR's visual diff and 3D viewer | `./vibecad diff --base origin/main` (writes `build/site/`) |
| what is unreleased, what blocks a tag | `./vibecad status`; release with `./vibecad release check <tag>` |
| a project-specific check | a script plus a `checks.project` table in `project.toml` (`name`, `run`, optional `inputs`, `description`); it runs from the project root with the tooling's `python` and `VIBECAD_ROOT` set, exits non-zero to fail, and `docs/requirements.md` can cite its name |
| a stock, price or lifecycle check | `./vibecad bom-refresh`; `./vibecad part-import C<LCSC#>` brings in a symbol, footprint and 3D model |
| the latest carrier status of open orders | `./vibecad track [--update]` (needs `SHIP24_API_KEY`, see `docs/orders/README.md`) |
| an indicative quote | `./vibecad quote [--for <profile>] [--qty N]` (never orders anything); logging: `./vibecad orders` |
| a board, fab rules | `./vibecad add-board` (a project without a board), `./vibecad board-sync`, `./vibecad rules` (from `.vibecad/capabilities/*.toml`) |
| a part to buy | `./vibecad part-search`; `./vibecad fab` builds the order packages; `./vibecad release-next` suggests the next tag |
| a live preview | `./vibecad watch`, `./vibecad viewer`, `./vibecad serve` |

Packages beyond the tooling's go in `src/requirements.txt`; `./vibecad setup` (or `.vibecad/setup`) installs them. A release is a version tag (`v1.0.0-proto.2`, stages proto < evt < dvt < pvt < release).

### Skills (in `.vibecad/skills/`, copied for each chosen agent)

`concept-brainstorm`, `new-project`, `mechanical-design`, `dfm-print`, `dfm-machining`, `fits-and-tolerances`, `fasteners-and-joints`, `schematic-layout`, `pcb-layout-rules`, `power-design`, `firmware`, `part-selection`, `trade-study`, `patent-review`, `decision-record`, `bench-results`, `verify-requirements`, `design-review`, `pr-walkthrough`, `fab-handoff`, `status`, `release`, `template-update`, `template-feedback`. Each says which neighbouring skill to use instead. Template docs (updating, changelog, other agents) are in `.vibecad/docs/`; the rest of `docs/` is about this project.
