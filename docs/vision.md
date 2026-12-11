# VibeCADing: vision

**GitHub-native hardware development, with Claude Code as the engineer's hands.**

A mechatronic project (mechanical parts, a PCB, firmware, and the software around them) lives in one Git repository. Source files go in; CI builds everything else. Every change is a pull request with visual diffs and checks. Hardware revisions are tagged releases with everything needed to order them. Claude Code reads and writes the design files directly, researches parts and suppliers, and keeps the docs in step with the design.

Who it's for: hobbyist makers first, small hardware startups later. What it covers: the early and middle of a project, from brainstorming and requirements through trade studies, design of each subsystem, prototype orders and the first validation builds.

## The problem

Software has a mature loop: source in a repo, builds and tests in CI, diffs on every change, review before merge, releases with changelogs, dependencies by reference. Hardware tools each do their own job well, but the loop between them is manual:

- **Integration.** A PCB's outline, mounting holes and connector positions have to match the enclosure; the pin map has to match the firmware. Each tool holds its own copy, and they drift.
- **Diffs.** Git shows a KiCad board or a STEP file as a wall of text or a binary blob. Nobody can see what a change did without opening the tool on both versions.
- **Source vs build.** Gerbers, BOMs, STEP, STL and renders get exported by hand, from whatever state the files happened to be in.
- **Requirements.** They live in a document that nothing checks. A change can quietly break one.
- **Sourcing.** Stock, price and lead time live on distributor websites, copied by hand into spreadsheets that go stale.
- **Release.** "What exactly did we order for Proto 2?" is often hard to answer.

## Principles

1. **Git and GitHub are the backbone.** Pull requests, reviews, Actions, Releases, Issues. Build only what GitHub and existing tools don't already do well.
2. **Source in, artifacts out.** Hand-authored files (KiCad schematic and board, CAD scripts or models, firmware, docs) are source. Everything derived (Gerbers, drill, pick-and-place, BOM exports, STEP, STL, drawings, renders, firmware binaries) is built by CI, never edited by hand.
3. **One system, one repo.** Mechanical, electrical and firmware change together, and the interesting failures are between them. A project is a monorepo by default so every check sees the whole system. Teams that want separate repos for big subsystems can still split them and pull them in as dependencies.
4. **Linked by shared parameters.** Values that cross domains (board outline, hole positions, connector locations, pin assignments, clearances) are defined once, and every domain reads them or is checked against them. Change a value, and CI rebuilds and re-checks everything downstream.
5. **Requirements are continuously checked.** Each requirement has an ID and, where possible, an automated check (fit, clearance, mass budget, BOM cost, stock, ERC/DRC, firmware tests). CI shows which requirements are verified, by what, on every PR.
6. **Docs are navigation, for people and for Claude.** Short markdown docs explain the system: requirements, a decision log, an overview per subsystem, next steps. They describe the *current* plan; superseded reasoning moves to an archive. Physical test results (bench measurements, photos, print fits) are added as reference material that informs the design and the virtual checks, not a separate system.
7. **The engineer chooses the tools and vendors.** CAD backend (build123d or FreeCAD), board house, 3D print service, parts distributors and assembly route are choices, not defaults baked into the platform. The template ships guidance and working integrations for several options per role, and a project records its own picks as decisions it can change later.
8. **Claude Code is the primary interface, not the only one.** Everything is plain files, scripts and CLIs, so Claude Code can drive it and so can a person. The native GUIs (KiCad, FreeCAD) stay usable for the work they are best at.

## Building blocks

### Repo layout and conventions

A standard layout (see [template-structure.md](template-structure.md)) with a `CLAUDE.md` that tells Claude where things are, what is source and what is generated, and which constraints are easy to break.

### Shared parameters

One machine-readable parameter file (for example `params/system.toml`) holds the cross-domain values. Each domain uses it in the direction that suits its tool:

- **Code CAD (build123d):** imports it directly.
- **FreeCAD:** a small macro or script loads it into a spreadsheet that the model references.
- **Firmware:** a generated header (`params.h`) for pin maps, timing constants, geometry the firmware needs.
- **KiCad:** the `.kicad_pcb` stays the source of truth for the board (a lesson from DreideLED: scripts that rewrite a hand-edited board are dangerous). A check reads the board back and fails if outline, holes or connector positions disagree with the parameters. An optional helper can push a new outline or hole pattern into the board on request.
- **Board → mechanical:** CI exports the board STEP and the mechanical build checks fit and clearance against it.

### CI builds and checks

GitHub Actions workflows per domain that run only for what changed:

- **Electrical:** ERC, DRC with an explicit list of accepted findings, schematic PDF, BOM, fab outputs for the chosen board house, board STEP, renders.
- **Mechanical:** build every part, run fit, clearance, interference, minimum-wall and mass checks, export STEP/STL/3MF for the chosen print service, renders.
- **Firmware:** host unit tests, target build, size report, version string from `git describe`.
- **Docs and records:** hand-written docs checked against source where they overlap (BOM page vs schematic, pin map doc vs firmware header, requirements traceability).

### Two kinds of outputs: documentation and fabrication

Not every generated file is treated the same:

- **Documentation outputs** (renders, screenshots, schematic PDF, BOM CSV, board STEP for the mechanical checks) help people understand the design, so they're committed to the repo and embedded in the docs. On a pull request, CI rebuilds only the documentation outputs whose inputs changed and a bot commits them to the PR branch, so the PR shows exactly what will land on `main`. Exports that differ only by timestamps or render noise are dropped.
- **Fabrication outputs** (Gerbers, drill, pick-and-place, print and machining files, firmware binaries) only matter when ordering. They aren't rebuilt on every PR. They're built on demand (a PR label or a manual run), on a release dry run, and on a release tag, and attached to the GitHub Release. Checks that need them (DRC, fit against the board STEP) still run on every PR.

Each output is declared once in a manifest with its kind, its inputs and the command that builds it, so CI knows what to rebuild for a given change and the engineer can add a screenshot or render to the documented set without touching the workflows.

### Human review and editing

Claude may drive most of the design, but the engineer has to be able to look at it, understand it and change it in ways they're used to. In DreideLED this was the weak spot: once a build123d design existed, reviewing it meant reading code. The platform treats review as a first-class path:

- **Look:** an interactive 3D view of every part and assembly at any commit or PR (a web viewer on STEP/glTF exports, linked from the PR), plus the live viewer while editing locally. Measure, section, hide parts, compare two versions overlaid.
- **Understand:** each part carries a short design-intent note (what it does, its key features and which parameters drive them), and Claude writes a walkthrough of what changed and why on every PR. Features have stable names (`lid.snap_rib`, `body.usb_cutout`) so people and Claude can refer to the same thing.
- **Comment:** comments pinned to a part, feature or point in the 3D view (and to a schematic or board location) are stored as PR review comments with a machine-readable anchor, so Claude can act on "make this wall thicker" pointing at a face.
- **Edit:** the engineer can change any value in the parameter file directly; edit KiCad in KiCad; and, for mechanical, edit in a GUI where the project's backend allows it (FreeCAD, or FreeCAD on imported STEP for reference and measurement). See [cad-comparison.md](cad-comparison.md) for how this weighs on the backend choice.

### Visual diffs on pull requests

The single biggest gap in existing tools. On every PR, a bot comment shows what physically changed:

- **Schematic and PCB:** per-sheet and per-layer before/after images with changes highlighted.
- **3D:** before/after renders, plus a geometric diff (added volume in green, removed in red) computed from the two STEP exports, so it works for any CAD backend.
- **BOM and parameters:** a table of added, removed and changed parts, costs and parameter values.

Later, an interactive 3D viewer for the same diffs.

### Requirements as tests

Requirements stay human-first: a markdown table with IDs (R1, R2, ...). Each row names the checks that verify it, or says `manual` and links to the bench procedure. A CI script parses the table, runs or collects those checks, and posts a traceability summary: which requirements pass, fail, or only have manual evidence.

### Supplier and fab integrations (MCP servers)

MCP servers give Claude live access to catalogues and quoting, one per vendor, so a project can use whichever it picked:

- **Parts:** DigiKey, Mouser, LCSC/JLCPCB parts library, Octopart/Nexar as an aggregator. Search, parametric filtering, stock, price breaks, datasheets, lifecycle status.
- **Mechanical hardware:** McMaster-Carr (its API needs an approved account; otherwise part numbers and CAD downloads are handled manually), Misumi.
- **Fabrication:** board houses (JLCPCB, PCBWay, OSH Park), print and machining services. Where a vendor has a quoting API, Claude can get a quote; otherwise the release workflow produces the exact upload package that vendor expects.
- **BOM checks in CI:** every part has a manufacturer part number; stock and price are refreshed and flagged when a part goes out of stock, end-of-life, or over the cost target.

### Claude skills

Skills that encode the hardware workflow so Claude does it the same way every time:

- **Kickoff:** brainstorm, elicit requirements, write `requirements.md` and the first decisions.
- **Trade study:** options, criteria, a scored comparison; the chosen option becomes a decision, the rest go to the archive.
- **Part selection:** search distributors, compare parts against requirements, record MPNs and reasons.
- **Schematic and layout:** edit KiCad files, run ERC/DRC, explain findings.
- **Mechanical design:** author or change parts in the project's CAD backend, run the checks, render.
- **Firmware:** pin map from the schematic, drivers, host tests.
- **Design review:** walk a PR's diffs against requirements and decisions.
- **Release:** pre-release checklist, tag, verify the release package, write the order notes.
- **Bench results:** turn measurements and photos into a reference note and propose design or check updates.

### Decision records and system overviews

From DreideLED: a numbered decision log (`D1`, `D2`, ...) where each entry states the choice, the reason and what was rejected; one overview doc per subsystem; `next-steps.md` as the to-do list; an `archive/` for superseded reasoning. These are what let a new person, or a new Claude session, pick up the project quickly.

## Release management

Software releases continuously; hardware releases in a few expensive, gated steps. A project needs both, side by side.

### Track 1: continuous builds

Every merge to `main` builds and checks everything. The outputs are run artifacts: always available, never ordered from directly. This is "the design compiles and passes its checks", like a green main branch.

### Track 2: hardware revisions

A hardware revision is a git tag on `main` that produces a GitHub Release: the permanent record of what was ordered.

- **Naming (from DreideLED D28):** `revA`, `revB`, ... is a new PCB (copper, outline or drills changed). `revA.1`, `revA.2`, ... is the same PCB with anything else changed (BOM part, enclosure, shipped firmware). The revision letter is printed on the board and embedded in the print file names and the firmware version, and the release workflow refuses to publish if they disagree.
- **Interchangeability:** the same logic as a part number change in classic hardware practice. If a change breaks form, fit or function (an old part no longer fits the new assembly), it gets a new letter.
- **Contents:** fab package for the chosen board house, assembly files, BOM with MPNs and distributor upload files, a quote and stock snapshot, schematic PDF, STEP of every part and the assembly, print/machining files, firmware binaries, and notes listing the decisions since the last revision.
- **Stage:** each revision carries a stage label in its notes, so a project can grow into a formal process without renaming anything. For hobbyists: `proto`. For startups: `EVT` (does the design work), `DVT` (does it pass validation and certification), `PVT` (can the factory build it at rate). A gate is a checklist in the release notes: which requirements were verified, by what checks and which bench results.

### Where they differ, and where firmware fits

Firmware is the part of a hardware project that does release like software: many times, onto boards already in the field. So inside the monorepo, firmware can have its own semver tags (`fw-v1.4.0`) that declare which board revisions they support, checked against the pin-map parameters. Mechanical and electrical stay on revision letters. A small project can ignore this and ship firmware with the hardware revision, as DreideLED does.

### Changelog

Generated from the decision log and merged PR titles between tags, so it says *why* things changed, not just what.

## Template first, platform later

**Phase 1: a project template.** A repo template with the layout, `CLAUDE.md`, skills, CI workflows, check scripts and docs scaffolding, plus guidance for each tool and vendor choice. Useful on day one. Dogfooded on a real project.

**Phase 2: shared tooling.** Pull the parts that every project copies (diff bot, requirement traceability, BOM and sourcing checks, generated-file commit bot) out of the template into versioned GitHub Actions, a Python package and MCP servers, so projects get fixes by bumping a version instead of re-copying.

**Phase 3: a standalone workbench.** Only once the gaps are clear: an app with Claude Code inside, a 3D viewer, interactive diffs, a parameter editor, a release dashboard. It builds on the same repo layout, so a project can move between the template and the app freely.

## Open questions

- How should the bot that commits documentation outputs be packaged so each project doesn't re-learn DreideLED's lessons (render noise, CI triggers on bot commits, D38, D39)?
- How far should the review viewer go: view and comment only, or also light edits (moving a hole, changing a parameter) that write back to source?
- Which CAD backend should the template default to, and how much should it support mixing? See [cad-comparison.md](cad-comparison.md).
- How should cross-repo dependencies work when a team does split a subsystem out: git submodules, a package registry for parts libraries, or release assets fetched by version?
- How much of the vendor guidance can be automated (quotes, orders) without crossing into the engineer making purchases blind?
