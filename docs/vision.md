# VibeCAD: vision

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
6. **Docs are navigation, for people and for Claude.** Short markdown docs explain the system: requirements, a decision log, an overview per subsystem, next steps. Decisions are one file each, with a status and history, so a reversed or modified decision keeps its trail. Physical test results (bench measurements, photos, print fits) are added as reference material that informs the design and the virtual checks, not a separate system.
7. **The engineer chooses the tools and vendors.** CAD backend (build123d or FreeCAD), board house, 3D print service, parts distributors and assembly route are choices, not defaults baked into the platform. The template ships guidance and working integrations for several options per role, and a project records its own picks as decisions it can change later.
8. **Claude Code is the primary interface, not the only one.** Instructions are `AGENTS.md` and skills are Agent Skills (the template's copy is in `.vibecad/skills/`), so Codex and other agents work too: the engineer picks the agents they use when the project is created, and only those agents' thin generated files exist. Everything is plain files, scripts and CLIs, so Claude Code can drive it and so can a person. The native GUIs (KiCad, FreeCAD) stay usable for the work they are best at.

## Building blocks

### Repo layout and conventions

A standard layout (see [template-structure.md](template-structure.md)) with an `AGENTS.md` that tells the agent where things are, what is source and what is generated, and which constraints are easy to break.

### Shared parameters

One machine-readable parameter file (for example `src/system.toml`) holds the cross-domain values. Each domain uses it in the direction that suits its tool:

- **Code CAD (build123d):** imports it directly.
- **FreeCAD:** a small macro or script loads it into a spreadsheet that the model references.
- **Firmware:** a generated header (`params.h`) for pin maps, timing constants, geometry the firmware needs.
- **KiCad:** the `.kicad_pcb` stays the source of truth for the board (a lesson from the prototype project: scripts that rewrite a hand-edited board are dangerous). A check reads the board back and fails if outline, holes or connector positions disagree with the parameters. An optional helper can push a new outline or hole pattern into the board on request.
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
- **Local builds of anything, any time.** The same command CI uses builds any output on the engineer's machine (`./vibecad fab --for jlcpcb --for digikey`), so they can open the Gerbers in a viewer, upload them for a test quote, or slice a part long before a release.

**Formats are picked per vendor.** Each fab output comes from an export profile for one vendor: Gerbers, drill, BOM and placement files in the columns JLCPCB assembly expects; a BOM upload in DigiKey's or Mouser's format; STL or 3MF for a print service. A project lists the packages it wants in `project.toml` (for example `["jlcpcb-pcba", "digikey-bom", "jlc3dp"]`), and a single build or release can ask for others on the command line. The template ships profiles for common vendors; adding one is a small file.

Each output is declared once in a manifest with its kind, its inputs and the command that builds it, so CI knows what to rebuild for a given change and the engineer can add a screenshot or render to the documented set without touching the workflows.

### Human review and editing

Claude may drive most of the design, but the engineer has to be able to look at it, understand it and change it in ways they're used to. In the prototype project this was the weak spot: once a build123d design existed, reviewing it meant reading code. The platform treats review as a first-class path:

- **Look:** an interactive 3D view of every part and assembly at any commit or PR (a web viewer on STEP/glTF exports, linked from the PR), plus the live viewer while editing locally. Measure, section, hide parts, compare two versions overlaid.
- **Understand:** each part carries a short design-intent note (what it does, its key features and which parameters drive them), and Claude writes a walkthrough of what changed and why on every PR. Features have stable names (`lid.snap_rib`, `body.usb_cutout`) so people and Claude can refer to the same thing.
- **Comment:** the viewer is view and comment only. Comments pinned to a part, feature or point in the 3D view (or to a schematic or board location) are submitted together as a normal GitHub pull request review, each with a machine-readable anchor. Claude picks the review up like any other and makes the changes ("make this wall thicker" pointing at a face).
- **Change:** the default way to change a design is to ask Claude, in a review comment or a session. It's all code and text underneath, so the engineer can always edit a parameter, a script or the KiCad files directly, but the platform doesn't build special editing tools for it. If easy manual editing turns out to matter, that's a reason to revisit the CAD backend ([cad-comparison.md](cad-comparison.md)).

### Visual diffs on pull requests

The single biggest gap in existing tools, and one that takes taste: a PR with a hundred images is as unreadable as one with none. So each PR comment is short:

- **Two or three images at most,** the views that tell the story of the change: before and after side by side, with added and removed areas highlighted (for 3D, a geometric diff of the two STEP exports, added volume in green and removed in red, so it works for any CAD backend; for the board, the layer or sheet that changed). Claude picks the views; a PR with no visible change gets none.
- **A table** of changed parameters and added, removed or changed parts with cost.
- **A link to the full diff viewer** for everything else: every layer, sheet and part, before and after, overlaid, in the review viewer above. Anyone who wants more detail goes there instead of scrolling the PR.

### Requirements as tests

Requirements stay human-first: a markdown table with IDs (R1, R2, ...). Each row names the checks that verify it, or says `manual` and links to the bench procedure. A CI script parses the table, runs or collects those checks, and posts a traceability summary: which requirements pass, fail, or only have manual evidence.

### Supplier and fab integrations (MCP servers)

This is where the template will most earn its keep. Distributor and fab APIs exist but are awkward to use by hand; wrapped as MCP servers (one per vendor, so a project uses whichever it picked), they let Claude do the research an engineer would otherwise spend hours on in browser tabs. Where a vendor has no usable API, a skill teaches Claude the best manual route (the vendor's parametric search, its capabilities page, its design rules PDF) instead.

**Research, not purchasing.** Most vendors still need the engineer to upload files and go through their quote and checkout. So the integrations focus on the early stages: what's in stock, at what price and lead time, what each fab can make (layer counts, minimum trace and drill, materials, finishes, tolerances), and which parts have alternates. Claude can prepare the upload package and a cost estimate; the engineer always pulls the buy trigger.

Coverage to start:

- **Parts:** DigiKey, Mouser, LCSC/JLCPCB parts library, Octopart/Nexar as an aggregator. Search, parametric filtering, stock, price breaks, datasheets, lifecycle status.
- **Mechanical hardware:** McMaster-Carr (its API needs an approved account; otherwise part numbers and CAD downloads are handled manually), Misumi, and Amazon (link-only, no CAD: dimensions come from the listing).
- **Fabrication:** board houses (JLCPCB, PCBWay, OSH Park), print and machining services: capabilities and design rules (which feed the project's checks), indicative pricing, and the exact upload package each one expects.
- **BOM checks in CI:** every part has a manufacturer part number; stock and price are refreshed and flagged when a part goes out of stock, end-of-life, or over the cost target.

### Claude skills

Skills that encode the hardware workflow so Claude does it the same way every time:

- **Kickoff:** brainstorm, elicit requirements, write `requirements.md` and the first decisions.
- **Trade study:** options, criteria, a scored comparison; the result becomes a decision record that keeps the rejected options.
- **Part selection:** search distributors, compare parts against requirements, record MPNs and reasons.
- **Schematic and layout:** edit KiCad files, run ERC/DRC, explain findings.
- **Mechanical design:** author or change parts in the project's CAD backend, run the checks, render.
- **Firmware:** pin map from the schematic, drivers, host tests.
- **Design review:** walk a PR's diffs against requirements and decisions.
- **Release:** pre-release checklist, tag, verify the release package, write the order notes.
- **Bench results:** turn measurements and photos into a reference note and propose design or check updates.

### Decision records and system overviews

**One file per decision** (`docs/decisions/0012-board-mounted-face-down.md`), each with a small header:

```yaml
id: D12
title: Board mounted front side down
status: accepted        # proposed | accepted | superseded | reversed | deprecated
date: 2026-12-10
supersedes: [D7]
superseded_by: []
requirements: [R3, R9]
```

The body states the choice, the reason and what was rejected. When a decision is **modified**, the file is updated in place with a dated line under a `History` heading, and `git log` on the file shows every version. When it's **reversed or replaced**, its status changes and a new decision links back to it, so nothing is lost and nothing needs an archive folder. One file each also means parallel PRs don't conflict on a shared list.

An index (`docs/decisions/README.md`) lists current decisions first and superseded ones after, with their links. It's a documentation output, regenerated from the headers by CI.

Alongside them, from the prototype project: one overview doc per subsystem and `next-steps.md` as the to-do list. These are what let a new person, or a new Claude session, pick up the project quickly.

## Release management

Software releases continuously; hardware releases in a few expensive, gated steps. A project needs both, side by side.

### Track 1: continuous builds

Every merge to `main` builds and checks everything. The outputs are run artifacts: always available, never ordered from directly. This is "the design compiles and passes its checks", like a green main branch.

### Track 2: hardware builds and releases

Every build that gets ordered is a git tag that produces a GitHub Release: the permanent record of what was ordered, with the fab packages for the chosen vendors, BOMs, a stock and price snapshot, STEP and drawings, firmware, and notes listing the decisions since the last build. The version is printed on the board and embedded in the print file names and the firmware, and the release workflow refuses to publish if they disagree (from the prototype project).

Naming is decided: [release-versioning.md](release-versioning.md) compares the options: the prototype project's revision letters, a semver mapping, semver with stage pre-releases (`v1.0.0-proto.2`, `v1.0.0-evt.1`, `v1.0.0`), and separate build IDs and product versions. It also covers running several stages at once: `main` carries the next version's prototypes, a release branch per production line carries production fixes, and tags mark every ordered build. Builds use semver with stage pre-releases; cohesive prototypes are tagged, one-off part checks aren't.

Firmware is the part that does release like software: many times, onto boards already in the field. So it can have its own semver tags (`fw-v1.4.0`) that declare which hardware versions they support. A small project can ignore this and ship firmware with each hardware build.

### Change and release discipline

The engineer drives the project's path. The template only makes sure changes and releases are done right: every change through a reviewed PR with its decisions recorded, and every release rebuilt, checked for consistency (hardware markings match the tag, outputs current, parts buyable) and published complete. Details in [change-and-release.md](change-and-release.md).

### Changelog

Generated from the decision log and merged PR titles between tags, so it says *why* things changed, not just what.

## Template first, platform later

**Phase 1: a project template.** A repo template with the layout, `CLAUDE.md`, skills, CI workflows, check scripts and docs scaffolding, plus guidance for each tool and vendor choice. Useful on day one. Dogfooded on a real project. The build order is in [tooling-plan.md](tooling-plan.md).

**Phase 2: shared tooling.** Pull the parts that every project copies (diff bot, requirement traceability, BOM and sourcing checks, generated-file commit bot) out of the template into versioned GitHub Actions, a Python package and MCP servers, so projects get fixes by bumping a version instead of re-copying.

**Phase 3: a standalone workbench.** Only once the gaps are clear: an app with Claude Code inside, a 3D viewer, interactive diffs, a release dashboard. It builds on the same repo layout, so a project can move between the template and the app freely.

## Settled so far

- **CAD backend:** default to build123d for now; FreeCAD stays a supported option ([cad-comparison.md](cad-comparison.md)).
- **Review viewer:** view and comment only, submitted as a GitHub review. Changes go through Claude.
- **Purchasing:** vendor integrations are for research; the engineer uploads files, takes quotes and buys.
- **Decision records:** one file per decision with an index.
- **Release naming:** semver with stage pre-releases, stage order sorted by tooling, cohesive prototypes tagged ([release-versioning.md](release-versioning.md)).
- **Shared tooling:** starts in the template, moves to a `vibecad` package and reusable Actions once a second project uses it.

## Open questions

- Cross-repo dependencies when a team splits a subsystem out: proposed as git submodules pinned to the dependency's release tags ([template-structure.md](template-structure.md#dependencies-between-repos)).
