# Project template: proposed structure

What a new mechatronic project looks like when it's created from the VibeCADing template, and how a project is started, restarted or updated from it. A proposal for review, not built yet.

## Creating, restarting and updating a project

Use [Copier](https://copier.readthedocs.io/) rather than a plain GitHub template repository:

- `copier copy gh:benb116/VibeCADing/template my-project` asks a few questions (name, CAD backend, board house, print service, distributors, firmware toolchain, release stages) and writes a project with only the pieces those answers need.
- The answers are saved in `.copier-answers.yml`, so `copier update` later pulls template improvements (new checks, better workflows, new skills) into an existing project as a reviewable diff. A GitHub template repo is a one-time copy with no way back.
- **Restart** a project (a new major revision, or a fresh start after a learning project) by running `copier copy` into a new repo and carrying over only the source you want, or by `copier recopy` in place.
- Changing a choice later (switching board house, adding FreeCAD) is `copier update` with a new answer, plus a decision record saying why.

A Claude skill (`/new-project`) wraps this: it runs the kickoff conversation, answers the questions, and writes the first requirements and decisions.

## Tool and vendor choices

The engineer picks; the template supplies working integrations and guidance for each option. Choices are recorded in one file, `project.toml`, which CI and the skills read:

```toml
[project]
name = "my-widget"
stage = "proto"                 # proto | EVT | DVT | PVT

[mechanical]
backend = "build123d"           # build123d | freecad | hybrid

[electrical]
tool = "kicad"                  # kicad (only option to start)
board_house = "jlcpcb"          # jlcpcb | pcbway | oshpark | ...
assembly = "hand"               # hand | jlcpcb-pcba | pcbway-assembly

[firmware]
toolchain = "platformio"        # platformio | zephyr | avr-gcc | esp-idf | none

[sourcing]
distributors = ["digikey", "lcsc"]   # digikey | mouser | lcsc | ...
print_service = "jlc3dp"             # jlc3dp | craftcloud | home-fdm | ...
cost_target_usd = 25
```

Each option has a guide under `docs/vendors/` (what to upload, typical tolerances and design rules, lead times, gotchas) and, where it exists, an export profile used by the release workflow (for example the Gerber and drill settings and BOM/CPL columns a given board house expects). The design rules feed checks: the minimum wall for the chosen print process, the trace and drill limits for the chosen board class.

## Layout

```
my-widget/
  README.md                 what it is, status table, links
  CLAUDE.md                 short: where things live, source vs generated, commands, easy-to-break constraints
  project.toml              tool and vendor choices (above)
  params/
    system.toml             shared cross-domain parameters (board outline, holes, connectors, pins, clearances)

  docs/
    requirements.md         R1..Rn, each with the checks that verify it
    decisions.md            D1..Dn: choice, reason, what was rejected
    next-steps.md           open questions and to-do
    overview/
      system.md             block diagram, how the subsystems meet, the frame of reference
      mechanical.md
      electrical.md
      firmware.md
    vendors/                guides for the chosen board house, print service, distributors
    bench/                  physical test results as reference: YYYY-MM-DD-topic.md + photos/data
    archive/                superseded plans and rejected options, dated

  electrical/
    <name>.kicad_pro/.kicad_sch/.kicad_pcb    source of truth
    lib/                    project symbols, footprints, 3D models
    checks.toml             accepted DRC findings, each with a reason
    datasheets/README.md    links (PDFs git-ignored)

  mechanical/
    parts/                  one file per part: *.py (build123d) and/or *.FCStd (FreeCAD)
    assemblies/             top-level and sub-assemblies
    purchased/              vendor STEP files (screws, connectors, motors), with source URLs
    checks/                 fit, clearance, interference, min wall, mass budget
  firmware/                 src/, test/ (host tests), board config generated from params
  software/                 optional: host app, test fixtures, scripts

  .claude/
    skills/                 kickoff, trade-study, part-selection, schematic, mechanical, firmware,
                            design-review, release, bench-results
    review/                 viewer config: which parts and views to show reviewers
  .github/
    outputs.toml            every generated file: kind (docs | fab), inputs, command
    workflows/
      build.yml             per-domain build + checks on every PR and push, only for what changed
      diff.yml              visual diff comment on PRs
      release.yml           on a rev tag: rebuild everything, verify, publish a GitHub Release
    pull_request_template.md   what changed physically, requirements touched, decisions added

  docs/images/, electrical/outputs/   documentation outputs, committed (rebuilt by CI on PRs)
  build/                    fabrication outputs and everything else generated, git-ignored
```

Generated files come in two kinds, declared in `.github/outputs.toml`:

```toml
[[output]]
path = "docs/images/enclosure_exploded.png"
kind = "docs"                     # committed; rebuilt on PRs when inputs change
inputs = ["mechanical/**", "params/system.toml", "electrical/*.kicad_pcb"]
run = "tools/build mechanical --render exploded"

[[output]]
path = "build/fab/gerbers.zip"
kind = "fab"                      # artifact only; built on demand, on release dry runs and on tags
inputs = ["electrical/*.kicad_pcb"]
run = "tools/build electrical --fab"
```

On a PR, CI runs every check, rebuilds only the `docs` outputs whose inputs changed, and a bot commits them to the PR branch (dropping timestamp-only and render-noise changes). `fab` outputs are built when the PR has a `fab` label, on a manual run, and by the release workflow. Adding a screenshot to the documented set is one entry in the manifest.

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

## CI shape

- **One build entry point per domain** (`tools/build electrical`, `... mechanical`, `... firmware`), the same commands locally and in CI, so Claude and the engineer run exactly what CI runs.
- **Path filters** so a firmware-only PR doesn't rebuild the board; a board change always re-runs the mechanical checks.
- **One required status check** that summarises every job, so branch protection doesn't need updating as jobs are added.
- **Containers pinned by version** (KiCad's official image, a FreeCAD image if used), with caches for Python environments and 3D models.

## Where this diverges from DreideLED

DreideLED was the learning project, so the template keeps what worked and changes what didn't. Details in [lessons-from-dreideled.md](lessons-from-dreideled.md). The main changes:

- **Config over copy-paste:** DreideLED's workflows hard-code its file names and tools. The template's are driven by `project.toml`.
- **No one-shot generator scripts for KiCad.** DreideLED generated its schematic and board by script and then switched to hand edits, which left scripts that must never be re-run. Here the KiCad files are source from day one, and Claude edits them directly.
- **Documentation outputs and fabrication outputs are separate.** DreideLED rebuilt everything, Gerbers included, on every PR. Here PRs rebuild and commit only the documentation outputs that changed; fab files wait for a label, a dry run or a release. The bot-commit logic (noise filtering, CI triggers) becomes one reusable, tested action.
- **A review path for people,** not just Claude: a 3D viewer link on every PR, design-intent notes per part, named features, and comments anchored to geometry.
- **Shorter CLAUDE.md**, with domain detail in the overview docs, so the always-loaded context stays small.
- **Parameters in a neutral file** (`params/system.toml`) rather than inside the mechanical code, so FreeCAD and firmware can read them too.

## Open questions

1. **Which outputs are documentation by default?** Proposed: renders and screenshots used in docs, schematic PDF, BOM CSV, and the board STEP (the mechanical build needs it). Everything else is fab.
2. **Decision log as one file or one file per decision?** One file reads best (DreideLED); one file per decision (`docs/decisions/0012-*.md`) avoids merge conflicts when parallel PRs each add a decision. Could keep one file and number decisions at merge time.
3. **How much tooling lives in the template vs. a versioned package?** Start in the template, move shared scripts into a `vibecading` Python package and reusable Actions once a second project uses them.
