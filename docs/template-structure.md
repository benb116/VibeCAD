# Project template: structure

What a new mechatronic project looks like when it's created from the VibeCAD template, and how a project is started, restarted or updated from it. 

## Creating, restarting and updating a project

Use [Copier](https://copier.readthedocs.io/) rather than a plain GitHub template repository:

- `copier copy gh:benb116/VibeCAD my-project` asks a few questions (name, which coding agents you use, distributors, print service, firmware toolchain; CAD backend and workshop tools default in `project.toml` and are edited there) and writes a project with only the pieces those answers need.
- The answers are saved in `.copier-answers.yml`, so `copier update --skip-answered --trust` (keeps your answers, asks only what is new; see `update.md`) later pulls template improvements (new checks, better workflows, new skills) into an existing project as a reviewable diff. A GitHub template repo is a one-time copy with no way back.
- **Restart** a project (a new major revision, or a fresh start after a learning project) by running `copier copy` into a new repo and carrying over only the source you want, or by `copier recopy` in place.
- Changing a choice later (switching print service, adding FreeCAD) is `copier update --skip-answered --trust -d question=value` with a new answer or an edit to `project.toml`, plus a decision record saying why.

A Claude skill (`/new-project`) wraps this: it runs the kickoff conversation, answers the questions, and writes the first requirements and decisions. Only a project name is needed to start; for a vague idea, run `/concept-brainstorm` first (it questions the engineer and writes `docs/concept.md`, which `/new-project` reads).

The template is in [`template/project/`](../template/project) (selected by `_subdirectory` in the root [`copier.yml`](../copier.yml)). Template files use `[[ ]]` for Jinja variables, so GitHub Actions `${{ }}` expressions in workflows pass through untouched. Tooling lives in the project's `.vibecad/` (the `.vibecad/vibecad/` Python package, grouped into folders that its `__init__.py` lists, with every built-in check declared in `checks/registry.py`; `.vibecad/params.py` for `import params`), is run through `./vibecad`, and is pinned by `.vibecad/requirements.txt` (Python) and by `KICAD_SUPPORTED_MAJOR` / `KICAD_IMAGE` in `.vibecad/vibecad/env.py` (KiCad).

## Tool and vendor choices

The engineer picks; the template supplies working integrations and guidance for each option. Choices are recorded in one file, `project.toml`, which CI and the skills read:

```toml
[project]
name = "my-widget"

[mechanical]
backend = "build123d"           # the only backend built today (FreeCAD is planned, not built)

[electrical]
tool = "kicad"                  # kicad (only option to start)
board_house = "jlcpcb"          # jlcpcb | pcbway | oshpark | ...
assembly = "hand"               # hand | jlcpcb-pcba | pcbway-assembly

[firmware]
toolchain = "platformio"        # platformio | avr-gcc | make | custom | none

[sourcing]
distributors = ["digikey", "lcsc"]   # digikey | mouser | octopart | lcsc | adafruit | amazon | mcmaster | misumi (the last four are link-only: order lists, no lookups)
print_service = "jlc3dp"             # jlc3dp | craftcloud | home-fdm | ...
cost_target_usd = 25

[fab]
# Packages built by `./vibecad fab` and attached to releases. Override per run:
#   ./vibecad fab --for pcbway --for mouser-bom
packages = ["jlcpcb-pcba", "digikey-bom", "jlc3dp"]

[workshop]
# What the engineer has on the bench, for hand assembly and home prototyping.
soldering = ["iron"]            # iron | hot-air | hot-plate | reflow-oven
stencil = false
magnification = "none"          # none | loupe | microscope
printers = ["fdm"]              # fdm | sla | none
```

No `stage` here: the stage (proto, EVT, DVT, PVT) belongs to each tagged build, and several can be live at once ([release-versioning.md](release-versioning.md)).

Each option will have a guide under `docs/vendors/` (planned: today the template ships only `README.md` and `sourcing.md` there; what to upload, tolerances and design rules, lead times, gotchas) and has an export profile for the fab packages. Design rules feed checks: minimum wall for the chosen print process, trace and drill limits for the board house's class.

**The workshop feeds checks and part choices too.** With only an iron, the part-selection skill avoids QFN, LGA and BGA packages and passives below 0603, and a check flags any footprint on the board that can't be hand-soldered with the listed tools (or suggests factory assembly). A hot plate or reflow oven with a stencil opens up leadless packages. A home FDM printer sets the print checks' minimum wall and hole tolerances.

## Layout

Three kinds of folder, so it is always clear what to edit: **`src/` is the design** (yours), **`.vibecad/` is the template** (never edited by hand, replaced by `copier update`), and **`src/<discipline>/generated/` and `build/` are tool output**. Docs about the project are in `docs/`, with a README next to each discipline's source.

```
my-widget/
  README.md                 what it is, status table, where things are, links
  AGENTS.md                 managed block (from .vibecad/agents-base.md: easy-to-break rules, what to run, skills) + the project's own rules (any agent)
  project.toml              tool, vendor, workshop and agent choices (above)
  vibecad                   the one command: ./vibecad {check|ci|status|mechanical|electrical|firmware|docs|fab|release|...}

  src/                      the design
    system.toml             shared cross-domain parameters (board outline, holes, connectors, pins, clearances)
    mechanical/
      README.md             how the mechanical design works and meets the others
      parts/                one file per part: *.py (build123d; *.FCStd for FreeCAD is planned), each with a design-intent note
      assemblies/           top-level and sub-assemblies
      purchased/            vendor STEP files (screws, connectors, motors), with source URLs
      checks/               fit, clearance, interference, min wall, mass budget (and any scripts of your own, see below)
      generated/            committed renders of each part and assembly (tool output, rebuilt by CI's bot)
    electrical/             absent until the design needs a custom board: `./vibecad add-board [--house H]` creates it from the scaffold
      README.md             how the electronics work and meet the others
      <name>.kicad_pro/.kicad_sch/.kicad_pcb    source of truth
      <name>.kicad_dru      design rules of the chosen board house's class (generated from .vibecad/capabilities)
      lib/                  project symbols, footprints, 3D models
      checks.toml           accepted DRC findings, each with a reason
      datasheets/README.md  links (PDFs git-ignored)
      generated/            committed schematic.pdf, bom.csv, board.step, board_top.png, board_bottom.png (tool output, rebuilt by CI's bot)
    firmware/               README.md, platformio.ini (platformio) or Makefile (avr-gcc), src/, test/ (host tests); board config generated from params
    software/               (planned, not built: no layout or checks yet) host app, test fixtures, scripts

  docs/
    architecture.md         block diagram, how the subsystems meet, the frame of reference
    requirements.md         R1..Rn, each with the checks that verify it
    decisions/              one file per decision (id, status, supersedes, requirements), plus a generated README index
    studies/                trade studies in full (options, criteria, scores); decisions link to them
    patents/                only once the patent-review skill makes a report: one .toml per patent, a person's changes to it, an index
    vendors/                guides for the chosen board house, print service, distributors
    bench/                  physical test results as reference: YYYY-MM-DD-topic.md + photos/data
    next-steps.md           open questions and to-do
    budget.toml
    orders/                 index.csv (one row per order) and each order's own file

  build/                    fab outputs and everything else generated, git-ignored (build/mechanical, build/firmware, build/fab, ...)
  vendor/                   (planned, not built) optional: other repos as git submodules, pinned to release tags

  .vibecad/                 template-owned: not edited by hand
    vibecad/                the Python package behind ./vibecad (checks, builds, release rules, visual diff, viewer)
    params.py               makes `import params` work in build123d parts
    profiles/               fab export profiles per vendor, one TOML each (jlcpcb-pcba, pcbway, digikey-bom, jlc3dp, octopart-bom, ...); `./vibecad fab --list`
    capabilities/           what each board house, print service and machine shop can make (classes, minimums, source and date);
                            feeds `src/electrical/<name>.kicad_dru`, `docs/vendors/capabilities.md` and the board, printability and machinability checks (the workshop-side `solderability` check uses `[workshop]` in `project.toml` and `.vibecad/vibecad/checks/solderability.py`)
    scaffold/               the blank KiCad project that `./vibecad add-board` copies into src/electrical/
    skills/                 the template's skills (Agent Skills): concept-brainstorm, new-project, trade-study, part-selection, schematic-layout, mechanical-design,
                            firmware, design-review, release, bench-results, status, ...
    docs/                   about the template: update.md, changelog.md, agents.md
    requirements.txt        pinned Python dependencies; setup-cloud.sh installs the tools in a cloud session

  .github/
    release-rules.toml      optional release rules per stage, ships with defaults (waivable in docs/waivers.toml)
    review.toml             the PR's picked views and walkthrough for the visual diff comment (pr-walkthrough skill)
    outputs.toml            every generated file: kind (docs | fab), inputs, command
    workflows/              build, fab, bom-refresh, track, preview-cleanup, release, template-update: each calls ./vibecad for building and checking (see CI shape)
    pull_request_template.md   what changed physically, requirements touched, decisions added

  # only for the coding agents chosen at setup (project.toml [agents]); all generated by `./vibecad agents`
  CLAUDE.md, .claude/       claude: one-line @AGENTS.md import; skills copy and the session-start hook
  .mcp.json                 claude: supplier MCP servers
  .agents/skills/           codex, gemini, other: skills copy
  .codex/config.toml        codex: MCP servers and hook
  .gemini/settings.json     gemini: makes Gemini CLI read AGENTS.md
                            (what each agent picks up and the gaps: .vibecad/docs/agents.md in the project)
```

Why `src/` and `.vibecad/`: an engineer opening the repo sees their design (`src/`), their reasoning (`docs/`) and one command (`./vibecad`), not the tooling. Everything that the template replaces on `copier update` lives in `.vibecad/`, so an update diff is one folder (marked `linguist-vendored` so GitHub collapses it) and a project that has not touched it never conflicts. `src/<discipline>/README.md` replaces a separate overview folder: the explanation of a subsystem sits next to its source.

Paths are not hardcoded across the tooling: `vibecad/layout.py` is the one module that knows them, and it still resolves a project in the old layout (disciplines at the top level), which lets `./vibecad diff` compare against a base from before the move.

## Project checks

Checks the template cannot know about (a stability test, a balance calculation) are scripts in the project plus `[[checks.project]]` entries in `project.toml`: `name` (the id), `run` (a shell command, run from the project root), and optionally `inputs` (path globs) and `description`. They run with the tooling's Python (build123d, `import params`, `src/mechanical/` importable) and `VIBECAD_ROOT` set; exit code 0 passes, and the output is shown in the report. `./vibecad check` (and `ci`, `all`) runs them after the built-ins, `./vibecad check <name>` runs one, and `docs/requirements.md` cites `<name>` in "Verified by" like a built-in. Project checks run at the same time, up to `[checks] jobs` (default one per CPU, at most 4; `jobs = 1` if one writes a file another reads), and a script gets a built part from `vibecad.mechanical.built_part(name)`, which rebuilds it only when it is out of date. In CI's final job `./vibecad requirements` reuses the results of the `./vibecad check` before it (`checks/results.py`). A name that clashes with a built-in check is refused. In `./vibecad ci --base REF` a check with `inputs` runs only if a changed file matches (or the tooling or `project.toml` changed); without `inputs` it always runs. Extra Python packages the checks import go in `src/requirements.txt` (optional); `.vibecad/setup` installs it into the project `.venv` after `.vibecad/requirements.txt`, and skips it when absent.

## Agents

At `copier copy` the engineer picks the coding agents they use (`claude`, `codex`, `gemini`, `other`), saved as `agent_harnesses` and in `project.toml` `[agents] harnesses`. `./vibecad agents` writes only those agents' files from the one canonical copy (`AGENTS.md`, `.vibecad/skills/`, `sourcing.mcp`), removes the generated files of an agent that is dropped, and `./vibecad check agents` fails when anything is out of step. Adding an agent later is a one-line change in `project.toml` and one command.

## Generated files

Two kinds, declared in `.github/outputs.toml`:

```toml
[[output]]
path = "src/mechanical/generated/enclosure_exploded.png"
kind = "docs"                     # committed; rebuilt on PRs when inputs change
inputs = ["src/mechanical/**", "src/system.toml", "src/electrical/*.kicad_pcb"]
run = "./vibecad mechanical --render exploded"

[[output]]
path = "build/fab/jlcpcb-pcba/"
kind = "fab"                      # never committed; built locally, on a `fab` label, a manual run, or a release
inputs = ["src/electrical/*.kicad_pcb", "src/electrical/*.kicad_sch"]
run = "./vibecad fab --for jlcpcb-pcba"
```

**Documentation outputs** by default: renders and screenshots used in the docs, the schematic PDF, the BOM CSV, the board STEP (the mechanical build needs it), and the decisions index. Adding a screenshot to the documented set is one entry here.

**Quote preparation**: `./vibecad quote` builds or reuses those packages and writes per vendor `build/quote/<profile>/QUOTE.md` (order form values, files, indicative price, upload checklist) plus distributor BOMs scaled to the quantity; no vendor is called and nothing is ordered.

**Fabrication outputs** can always be built locally with `./vibecad fab`, the same command CI runs, to view the Gerbers, upload for a test quote or slice a part, without waiting for a release.

### The bot that commits documentation outputs

This takes the prototype project's final design (its D39, reached after D25 and D38) and packages it as one reusable action:

- On a PR from the same repo, CI builds the documentation outputs from the PR's head commit (the build job checks out `pull_request.head.sha`, not the merge commit) and pushes one "Regenerate outputs for <sha>" commit to the PR's branch. So the PR shows everything it will land, and a squash merge of it gives a commit on `main` that is complete and can be tagged directly.
- **Noise is dropped:** export timestamps, STEP files that differ only in entity numbering, and renders where only a tiny fraction of pixels move (anti-aliasing). Without this, every run commits churn.
- **No churn loop:** it commits only if a generator input changed since the branch's last bot commit.
- **The required check:** GitHub holds the run that a bot push starts, so the workflow sets the `checks` status on the bot's commit itself, with the result of the run that built it.
- **No `[skip ci]`** in bot commits or PR titles: it ends up in the squash commit on `main` and silently stops the release workflow when that commit is tagged.
- Pushes to `main`, tags, forks and manual runs are dry runs that list what differs, never commit.
- Engineers pull after CI before pushing again.

## Shared parameters, in practice

`src/system.toml` holds only values that cross a domain boundary, with units in the key names:

```toml
[board]
outline_source = "mechanical"   # or "kicad"
width_mm = 40.0
height_mm = 30.0
thickness_mm = 1.6
mount_holes_mm = [[3.5, 3.5], [36.5, 3.5], [3.5, 26.5], [36.5, 26.5]]
mount_hole_d_mm = 3.2

[connectors.usb]
x_mm = 20.0
edge = "bottom"

[pins]
led_data = "GPIO5"
motor_pwm = "GPIO12"
```

- build123d parts `import params`; a FreeCAD macro that loads it into a spreadsheet is planned, not built.
- `params.h` for firmware is generated at build time.
- A check reads the `.kicad_pcb` and fails if the outline, holes or connector positions disagree. The KiCad file stays the source for everything else about the board.
- By default (`outline_source = "mechanical"`) the outline, mounting holes and thickness go the other way: the mechanical side defines them (the `[board]` rectangle, or `outline()` in `src/mechanical/board_outline.py` for any other shape, in build123d) and `./vibecad board-sync` writes them into the `.kicad_pcb`, touching only those items. The outline depends only on params and that file, never on assemblies or `board.step`, so the order is params and outline, then the board, then `board.step`, then the mechanical assemblies and fit checks; CI only runs the check and never writes sources. `outline_source = "kicad"` keeps the board as the source. Connector positions are checked, not moved.
- The mechanical checks load the board STEP from the electrical build, so a board change re-checks the enclosure.

## Dependencies between repos

A monorepo by default. **Planned, not built** (roadmap: submodule dependencies): when a team does split out a subsystem (a motor driver board reused across products, a parts library), the dependency is a **git submodule under `vendor/`, pinned to one of that repo's release tags**:

- A check (planned) fails if a submodule points at a commit that isn't a release tag, so a project only ever depends on something that was released.
- Updating is a PR that moves the pin from one tag to another; CI re-runs every check against the new version, and the diff bot shows what changed in it.
- The dependency's shared parameters (its board outline and connector positions) are read from `vendor/<dep>/src/system.toml` like the project's own.

Alternative: fetch the dependency's release assets (STEP, BOM, KiCad library) by version instead of the whole repo. Lighter, but loses the ability to read its source. Submodules first; revisit if they get painful.

## CI shape

- **One entry point** (`./vibecad`), the same commands locally and in CI. Workflow steps call it for every build and check, and never call the tools underneath directly (`kicad-cli`, build123d, PlatformIO; a test bans those names), so nothing CI builds or checks is out of reach on your machine. Some GitHub plumbing is still inline shell or Python in the workflows: the template update, the fab PR comment and the release publish step. `./vibecad ci [--base origin/main]` runs the Build workflow's steps in order, for what changed. Only the bot commit, the Pages preview and the PR comment need GitHub. `.vibecad/setup [--add kicad|firmware|avr]` installs the tools and `.vibecad/doctor` says what is missing (`.vibecad/docs/dev-environment.md` in a project lists what each command needs).
- **Path filters** so a firmware-only PR doesn't rebuild the board; a board change always re-runs the mechanical checks.
- **One required status check** that summarises every job, so branch protection doesn't need updating as jobs are added.
- **Containers pinned by version** (KiCad's official image, a FreeCAD image if used), with caches for Python environments and 3D models (planned: today only the `firmware` job caches, for PlatformIO projects).

## Where this diverges from the prototype project

The prototype project was the learning project, so the template keeps what worked and changes what didn't. Details in [lessons-from-prototype.md](lessons-from-prototype.md). The main changes:

- **Config over copy-paste:** the prototype project's workflows hard-code its file names, tools and vendor. The template's are driven by `project.toml` and `outputs.toml`.
- **No one-shot generator scripts for KiCad.** Here the KiCad files are source from day one, and Claude edits them directly.
- **Documentation outputs and fabrication outputs are separate.** the prototype project rebuilt Gerbers on every PR. Here PRs rebuild and commit only the documentation outputs that changed, each in its discipline's `generated/` folder.
- **One file per decision** with status and history, instead of one long list plus an archive.
- **A review path for people:** a 3D viewer link and at most 2–3 images on each PR, design-intent notes per part, named features, and comments submitted as a GitHub review.
- **Shorter AGENTS.md**, with domain detail in `src/<discipline>/README.md` and `docs/architecture.md`.
- **Parameters in a neutral file** (`src/system.toml`) rather than inside the mechanical code.
- **Versions rather than revision letters** (proposed, [release-versioning.md](release-versioning.md)).
