# Project template: proposed structure

What a new mechatronic project looks like when it's created from the VibeCAD template, and how a project is started, restarted or updated from it. A proposal for review, not built yet.

## Creating, restarting and updating a project

Use [Copier](https://copier.readthedocs.io/) rather than a plain GitHub template repository:

- `copier copy gh:benb116/VibeCAD my-project` asks a few questions (name, board house, distributors, print service, firmware toolchain; CAD backend and workshop tools default in `project.toml` and are edited there) and writes a project with only the pieces those answers need.
- The answers are saved in `.copier-answers.yml`, so `copier update` later pulls template improvements (new checks, better workflows, new skills) into an existing project as a reviewable diff. A GitHub template repo is a one-time copy with no way back.
- **Restart** a project (a new major revision, or a fresh start after a learning project) by running `copier copy` into a new repo and carrying over only the source you want, or by `copier recopy` in place.
- Changing a choice later (switching board house, adding FreeCAD) is `copier update` with a new answer, plus a decision record saying why.

A Claude skill (`/new-project`) wraps this: it runs the kickoff conversation, answers the questions, and writes the first requirements and decisions.

The template is in [`template/project/`](../template/project) (selected by `_subdirectory` in the root [`copier.yml`](../copier.yml)). Template files use `[[ ]]` for Jinja variables, so GitHub Actions `${{ }}` expressions in workflows pass through untouched. Tooling lives in the project's `tools/` (`tools/build`, the `tools/vibecad/` Python package, `tools/params.py` for `import params`) and is pinned by `tools/requirements.txt` and the dev image ([`docker/dev/Dockerfile`](../docker/dev/Dockerfile)).

## Tool and vendor choices

The engineer picks; the template supplies working integrations and guidance for each option. Choices are recorded in one file, `project.toml`, which CI and the skills read:

```toml
[project]
name = "my-widget"

[mechanical]
backend = "build123d"           # build123d (default) | freecad | hybrid

[electrical]
tool = "kicad"                  # kicad (only option to start)
board_house = "jlcpcb"          # jlcpcb | pcbway | oshpark | ...
assembly = "hand"               # hand | jlcpcb-pcba | pcbway-assembly

[firmware]
toolchain = "platformio"        # platformio | zephyr | avr-gcc | esp-idf | none

[sourcing]
distributors = ["digikey", "lcsc"]   # digikey | mouser | lcsc | adafruit | amazon (the last two are link-only: order lists, no lookups)
print_service = "jlc3dp"             # jlc3dp | craftcloud | home-fdm | ...
cost_target_usd = 25

[fab]
# Packages built by `tools/build fab` and attached to releases. Override per run:
#   tools/build fab --for pcbway --for mouser-bom
packages = ["jlcpcb-pcba", "digikey-bom", "jlc3dp"]

[workshop]
# What the engineer has on the bench, for hand assembly and home prototyping.
soldering = ["iron"]            # iron | hot-air | hot-plate | reflow-oven
stencil = false
magnification = "loupe"         # none | loupe | microscope
printers = ["fdm"]              # fdm | sla | none
```

No `stage` here: the stage (proto, EVT, DVT, PVT) belongs to each tagged build, and several can be live at once ([release-versioning.md](release-versioning.md)).

Each option has a guide under `docs/vendors/` (what to upload, tolerances and design rules, lead times, gotchas) and an export profile for the fab packages. Design rules feed checks: minimum wall for the chosen print process, trace and drill limits for the board house's class.

**The workshop feeds checks and part choices too.** With only an iron, the part-selection skill avoids QFN, LGA and BGA packages and passives below 0603, and a check flags any footprint on the board that can't be hand-soldered with the listed tools (or suggests factory assembly). A hot plate or reflow oven with a stencil opens up leadless packages. A home FDM printer sets the print checks' minimum wall and hole tolerances.

## Layout

Top-level folders are source, grouped by domain. Generated files go in exactly two places, both owned by tools: `generated/` (committed documentation outputs) and `build/` (everything else, git-ignored). A separate `src/` folder would add a level to every path without adding clarity: the rule "never hand-edit `generated/` or `build/`" is enough.

```
my-widget/
  README.md                 what it is, status table, links
  AGENTS.md                 short: where things live, source vs generated, commands, easy-to-break constraints (any agent)
  CLAUDE.md                 one line, `@AGENTS.md`, because Claude Code reads CLAUDE.md first
  project.toml              tool, vendor and workshop choices (above)
  params/
    system.toml             shared cross-domain parameters (board outline, holes, connectors, pins, clearances)

  docs/
    requirements.md         R1..Rn, each with the checks that verify it
    decisions/
      README.md             index: current, then superseded (generated from the headers)
      0001-<slug>.md        one file per decision: header (id, status, supersedes, requirements), body, history
    overview/
      system.md             block diagram, how the subsystems meet, the frame of reference
      mechanical.md
      electrical.md
      firmware.md
    studies/                trade studies in full (options, criteria, scores); decisions link to them
    vendors/                guides for the chosen board house, print service, distributors
    bench/                  physical test results as reference: YYYY-MM-DD-topic.md + photos/data
    next-steps.md           open questions and to-do

  electrical/
    <name>.kicad_pro/.kicad_sch/.kicad_pcb    source of truth
    <name>.kicad_dru        design rules of the chosen board house's class (generated from tools/capabilities)
    lib/                    project symbols, footprints, 3D models
    checks.toml             accepted DRC findings, each with a reason
    datasheets/README.md    links (PDFs git-ignored)

  mechanical/
    parts/                  one file per part: *.py (build123d) and/or *.FCStd (FreeCAD), each with a design-intent note
    assemblies/             top-level and sub-assemblies
    purchased/              vendor STEP files (screws, connectors, motors), with source URLs
    checks/                 fit, clearance, interference, min wall, mass budget
  firmware/                 src/, test/ (host tests), board config generated from params
  software/                 optional: host app, test fixtures, scripts
  vendor/                   optional: other repos as git submodules, pinned to release tags

  tools/
    status                  release status: what's unreleased on each line, and whether the next release would pass
    build                   one entry point: `tools/build {electrical|mechanical|firmware|docs|viewer|diff|fab} [--for <profile>]`
    profiles/               fab export profiles per vendor, one TOML each (jlcpcb-pcba, pcbway, digikey-bom, jlc3dp, ...); `tools/build fab --list`
    capabilities/           what each board house and print service can make, one TOML each (classes, minimums, source and date);
                            feeds `electrical/<name>.kicad_dru`, `docs/vendors/capabilities.md` and the board and printability checks

  .agents/
    skills/                 canonical Agent Skills: new-project, trade-study, part-selection, schematic, mechanical,
                            firmware, design-review, release, bench-results, status, ...
  .claude/                  generated by `tools/build agents`: skills/ (copy of .agents/skills, Claude Code reads only
                            this path) and settings.json (session-start hook that prints `tools/status`)
  .mcp.json                 generated from `sourcing.mcp`: supplier MCP servers (Claude Code, Cursor)
  .codex/config.toml        generated: the same servers and hook for Codex
  .gemini/settings.json     generated: makes Gemini CLI read AGENTS.md
                            (what each agent picks up and the gaps: docs/template/agents.md in the project)
  .github/
    release-rules.toml      optional release rules per stage, ships with defaults (waivable by a decision)
    review.toml             the PR's picked views and walkthrough for the visual diff comment (pr-walkthrough skill)
    outputs.toml            every generated file: kind (docs | fab), inputs, command
    workflows/
      build.yml             checks + documentation outputs on every PR and push, only for what changed;
                            also the visual diff comment (2-3 images + link to the viewer) and the Pages preview
      fab.yml               fab packages on a `fab` label or a manual run
      bom-refresh.yml       weekly stock, price and lifecycle refresh; keeps a "BOM health" issue current
      preview-cleanup.yml   removes a closed PR's published preview
      release.yml           on a version tag: rebuild everything, verify, publish a GitHub Release
    pull_request_template.md   what changed physically, requirements touched, decisions added

  generated/                committed documentation outputs, rebuilt by CI on PRs: images/, schematic.pdf, bom.csv, board.step
  build/                    fab outputs and everything else generated, git-ignored
```

## Generated files

Two kinds, declared in `.github/outputs.toml`:

```toml
[[output]]
path = "generated/images/enclosure_exploded.png"
kind = "docs"                     # committed; rebuilt on PRs when inputs change
inputs = ["mechanical/**", "params/system.toml", "electrical/*.kicad_pcb"]
run = "tools/build mechanical --render exploded"

[[output]]
path = "build/fab/jlcpcb-pcba/"
kind = "fab"                      # never committed; built locally, on a `fab` label, a manual run, or a release
inputs = ["electrical/*.kicad_pcb", "electrical/*.kicad_sch"]
run = "tools/build fab --for jlcpcb-pcba"
```

**Documentation outputs** by default: renders and screenshots used in the docs, the schematic PDF, the BOM CSV, the board STEP (the mechanical build needs it), and the decisions index. Adding a screenshot to the documented set is one entry here.

**Fabrication outputs** can always be built locally with `tools/build fab`, the same command CI runs, to view the Gerbers, upload for a test quote or slice a part, without waiting for a release.

### The bot that commits documentation outputs

This takes DreideLED's final design (its D39, reached after D25 and D38) and packages it as one reusable action:

- On a PR from the same repo, CI builds the documentation outputs from the merge commit (what `main` will hold) and pushes one "Regenerate outputs for <sha>" commit to the PR's branch. So the PR shows everything it will land, and the merge commit on `main` is complete and can be tagged directly.
- **Noise is dropped:** export timestamps, STEP files that differ only in entity numbering, and renders where only a tiny fraction of pixels move (anti-aliasing). Without this, every run commits churn.
- **No churn loop:** it commits only if a generator input changed since the branch's last bot commit.
- **The required check:** GitHub holds the run that a bot push starts, so the workflow sets the `checks` status on the bot's commit itself, with the result of the run that built it.
- **No `[skip ci]`** in bot commits or PR titles: it ends up in the squash commit on `main` and silently stops the release workflow when that commit is tagged.
- Pushes to `main`, tags, forks and manual runs are dry runs that list what differs, never commit.
- Engineers pull after CI before pushing again.

## Shared parameters, in practice

`params/system.toml` holds only values that cross a domain boundary, with units in the key names:

```toml
[board]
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

- build123d parts `import params`; FreeCAD loads it into a spreadsheet with a template macro.
- `params.h` for firmware is generated at build time.
- A check reads the `.kicad_pcb` and fails if the outline, holes or connector positions disagree. The KiCad file stays the source for everything else about the board.
- The mechanical checks load the board STEP from the electrical build, so a board change re-checks the enclosure.

## Dependencies between repos

A monorepo by default. When a team does split out a subsystem (a motor driver board reused across products, a parts library), the dependency is a **git submodule under `vendor/`, pinned to one of that repo's release tags**:

- A check fails if a submodule points at a commit that isn't a release tag, so a project only ever depends on something that was released.
- Updating is a PR that moves the pin from one tag to another; CI re-runs every check against the new version, and the diff bot shows what changed in it.
- The dependency's shared parameters (its board outline and connector positions) are read from `vendor/<dep>/params/system.toml` like the project's own.

Alternative: fetch the dependency's release assets (STEP, BOM, KiCad library) by version instead of the whole repo. Lighter, but loses the ability to read its source. Submodules first; revisit if they get painful.

## CI shape

- **One build entry point** (`tools/build`), the same commands locally and in CI, so Claude and the engineer run exactly what CI runs.
- **Path filters** so a firmware-only PR doesn't rebuild the board; a board change always re-runs the mechanical checks.
- **One required status check** that summarises every job, so branch protection doesn't need updating as jobs are added.
- **Containers pinned by version** (KiCad's official image, a FreeCAD image if used), with caches for Python environments and 3D models.

## Where this diverges from DreideLED

DreideLED was the learning project, so the template keeps what worked and changes what didn't. Details in [lessons-from-dreideled.md](lessons-from-dreideled.md). The main changes:

- **Config over copy-paste:** DreideLED's workflows hard-code its file names, tools and vendor. The template's are driven by `project.toml` and `outputs.toml`.
- **No one-shot generator scripts for KiCad.** Here the KiCad files are source from day one, and Claude edits them directly.
- **Documentation outputs and fabrication outputs are separate.** DreideLED rebuilt Gerbers on every PR. Here PRs rebuild and commit only the documentation outputs that changed, all in `generated/`.
- **One file per decision** with status and history, instead of one long list plus an archive.
- **A review path for people:** a 3D viewer link and at most 2–3 images on each PR, design-intent notes per part, named features, and comments submitted as a GitHub review.
- **Shorter AGENTS.md**, with domain detail in the overview docs.
- **Parameters in a neutral file** (`params/system.toml`) rather than inside the mechanical code.
- **Versions rather than revision letters** (proposed, [release-versioning.md](release-versioning.md)).
