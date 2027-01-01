# Tooling history

> **This is a log of how the template was built, not a plan, and it is not kept up to date.** Its statuses and "as of" dates, its tool names and its step numbers are from the time it was written (December 2026). For what is open now, read [roadmap.md](roadmap.md); for what changed since, the template changelog (`template/project/.vibecad/docs/changelog.md`).

> Paths in this plan (`tools/build`, `electrical/`, `docs/overview/`) are from before the `src/` layout: today the tooling is `./vibecad` and `.vibecad/`, and the design is in `src/`. See [template-structure.md](template-structure.md).

What has to be built to make the vision real, and in what order. The goal of the first stretch is narrow: **start a new dogfood project from the template and carry it to its first tagged prototype.** Everything else waits until that project shows it's needed.

The plan has two parts: the full map of tooling we could build (thinking big), then one ordered list split into **Now**, **Next** and **Later**.

## How we build it

- **Reuse before build.** A lot exists already: KiCad's `kicad-cli` (ERC, DRC, plots, BOM, STEP, renders), [KiBot](https://github.com/INTI-CMNB/KiBot) for KiCad CI outputs, [KiRI](https://github.com/leoheck/kiri) and [KiCad-Diff](https://github.com/Gasman2014/KiCad-Diff) for board and schematic diffs, [InteractiveHtmlBom](https://github.com/openscopeproject/InteractiveHtmlBom) for hand assembly, `easyeda2kicad` for LCSC symbols and footprints, OCP CAD Viewer for build123d, and community MCP servers for [KiCad](https://github.com/lamaalrajih/kicad-mcp), [DigiKey](https://mcpservers.org/servers/bengineer19/digikey_mcp), [Mouser](https://mcpservers.org/servers/cmaurer/mouser-search-mcp) and [Nexar/Octopart](https://cdn.jsdelivr.net/gh/LukeL99/octopart-mcp@main/readme.md). Each item below starts with a short evaluation of what exists; we wrap or fork before writing from scratch, and only build what's missing.
- **Skill first, script second, service third.** If Claude can do a job well by following written steps (search a distributor's site, write a decision file), start with a skill. Automate it when the dogfood project does it often enough to hurt, or when CI has to enforce it.
- **Everything in the template to start.** Tooling lives in `template/` in this repo (Copier) and is copied into projects, as [vision.md](vision.md#settled-so-far) settles. It moves into a `vibecad` Python package, reusable Actions and a Claude Code plugin once a second project uses it.
- **Tested here, not in the dogfood project.** This repo gets a small example project (a board, two printed parts, a firmware stub) under `examples/`, and CI renders the template with a few answer sets and runs every build and check against them. A template change that breaks a generated project fails here first.
- **Port the prototype project where it worked.** Its bot-commit design (D39), noise filter, BOM and distributor-upload checks, DRC accepted-findings list, fit checks and release marking check are proven. Port them, generalise the hard-coded names, and add tests.

## The full map

Grouped by area. Each is tagged with when it lands: **Now**, **Next** or **Later** (the ordered list follows).

### 1. Project scaffolding

| Tool | What it does | When |
| --- | --- | --- |
| Copier template | `copier copy` asks the questions, writes the layout in [template-structure.md](template-structure.md), records answers for `copier update`. | Now |
| `project.toml` schema + loader | One validated schema (pydantic or JSON Schema) for tool, vendor and workshop choices, read by `tools/build`, CI and skills. Clear errors for unknown vendors. | Now |
| Docs scaffolding | `requirements.md`, `docs/decisions/` with a template file, overview stubs, `next-steps.md`, README status table, a short `AGENTS.md` (with a `CLAUDE.md` that imports it). | Now |
| Dev environment | A setup script (`.vibecad/setup`, with `.vibecad/doctor`) that installs the pinned tools locally, in CI and in Claude Code cloud sessions (CI uses KiCad's official image for the board) so Claude can run the same builds remotely. Replaces the prototype project's machine-specific setup notes. | Now |
| Template self-test | Render the template with several answer sets and run the full build in CI. | Now |
| `copier update` guide | How to pull template changes into a project and resolve conflicts, plus a skill that does it and explains the diff. Built: `template-update` skill, `docs/template/update.md`, `docs/template/changelog.md`. | Built |
| Project restart / migrate | `copier recopy` flow and a skill that carries chosen source into a new major version. | Later |

### 2. Shared parameters

| Tool | What it does | When |
| --- | --- | --- |
| `params` loader | Reads `params/system.toml` (and `vendor/*/params/system.toml`), validates units-in-key-names, exposes it to build123d as `import params`. | Now |
| KiCad ↔ params check | Reads the `.kicad_pcb` (outline, mounting holes, connector footprint positions) and fails on disagreement with tolerance. | Now |
| Firmware header generator | `params.h` (pins, timing, geometry) from `params/system.toml` at build time. | Now (if the dogfood project has firmware) |
| Pin map consistency | Schematic net and pin names ↔ `[pins]` ↔ firmware header and sources, one check (`check pins`). **Built.** | Next |
| KiCad push helper | On request, writes a new outline or hole pattern into the board (never on every build). | Later |
| FreeCAD bridge | Macro that loads params into a spreadsheet; headless recompute and STEP export. | Later (when a part needs FreeCAD) |

### 3. Build system

| Tool | What it does | When |
| --- | --- | --- |
| `tools/build` | One entry point, same locally and in CI: `electrical`, `mechanical`, `firmware`, `docs`, `fab --for <profile>`. | Now |
| `outputs.toml` manifest | Each output's kind (docs or fab), inputs and command. `tools/build` uses it to decide what's stale; CI uses it for path filters. | Now |
| Electrical build | `kicad-cli`: ERC, DRC with `checks.toml` accepted findings, schematic PDF, BOM CSV, board STEP, top/bottom renders. Evaluate KiBot as the engine. | Now |
| Mechanical build | Build every build123d part and assembly to STEP/STL/3MF, with per-part caching keyed on source and params hash. | Now |
| Renders | Headless renders of parts and assemblies from named views (OCP/VTK or Blender), consistent lighting and camera so diffs are stable. | Now (basic), Next (named views, exploded) |
| Firmware build | PlatformIO or the chosen toolchain: host tests, target build, size report, `git describe` version string. | Now (stub), Next (full) |
| Decisions index | Generates `docs/decisions/README.md` from headers. | Now |
| Fab profiles | `tools/profiles/<vendor>.toml`, one small file per package, run by `tools/build fab [--for ...] [--list]` into `build/fab/<name>/` with a hash manifest and upload zips. Shipped: `jlcpcb`, `jlcpcb-pcba`, `pcbway`, `pcbway-assembly`, `oshpark`, `digikey-bom`, `mouser-bom`, `lcsc-bom`, `jlc3dp`, `craftcloud`, `home-fdm`. Built on `kicad-cli` (Gerbers, drill, placement, BOM). Known gap: no JLCPCB rotation-database corrections beyond per-profile `rotation_fixes`. | Now |
| Drawings | 2D drawings with dimensions for machined parts (build123d's drawing export or FreeCAD TechDraw). | Later |
| Assembly instructions | Step-by-step exploded views and an interactive BOM for hand assembly. **iBOM built** (`hand-assembly` fab profile, wraps [InteractiveHtmlBom](https://github.com/openscopeproject/InteractiveHtmlBom): it needs KiCad's `pcbnew` Python module, so it runs in the dev image and not in a bare venv). | Next (iBOM), Later (steps) |
| Wire harnesses | WireViz diagrams and cable BOMs from YAML. | Later |

### 4. Checks

| Tool | What it does | When |
| --- | --- | --- |
| ERC/DRC with accepted findings | Port from the prototype project; each accepted finding has a reason. | Now |
| Fit and clearance | Mechanical parts against the board STEP: interference, minimum clearance, board seats on its standoffs. | Now |
| Decision lint | Headers valid, ids unique, `supersedes`/`superseded_by` symmetric, requirement ids exist. | Now |
| Generated-output staleness | Fails if a committed documentation output doesn't match its inputs. | Now |
| Minimum wall / printability | Per print process from the vendor guide or the workshop's printer. **Built** (`*wall_mm` params and part sizes against the process; `check printability`). | Next |
| Board house design rules | A `.kicad_dru` per board house class, so DRC checks what the chosen fab can make. **Built** (`tools/build rules`); the DRU syntax has not run through `kicad-cli` yet. | Next |
| BOM completeness | Every part has an MPN and a sourcing row; BOM doc matches the schematic (port `check_bom.py`). | Next |
| Requirements traceability | Parses `requirements.md`, maps each requirement to checks or manual evidence, posts a pass/fail/manual/open summary in the PR comment. **Built** (`tools/build requirements`, `check requirements`). | Next |
| Mass and cost budgets | Mass from material densities, cost from the BOM refresh; checked against targets in `docs/budget.toml`. **Built** (`check budget`). | Next |
| Hand-solderability | Flags footprints the listed workshop tools can't handle. | Later |
| Tolerance stack-up | Simple 1D stacks for critical fits (snap fits, board-to-wall). | Later |
| Simulation hooks | SPICE via KiCad/ngspice, basic FEA, thermal and power budget, motion range checks. Each a check that can be named in a requirement. | Later |

### 5. CI and GitHub integration

| Tool | What it does | When |
| --- | --- | --- |
| `build.yml` | Checks and documentation outputs for what changed, one summarising required check. | Now |
| Doc-output bot | Port of the prototype project D39 as one reusable action: builds from the merge commit, drops noise, no churn loop, sets the check status on its own commit. | Now |
| PR template | What changed physically, build it's for, decisions touched. | Now |
| `release.yml` | On a version tag: rebuild everything, run the release guarantees from [change-and-release.md](change-and-release.md), publish a GitHub Release (pre-release for stage builds) with fab packages and notes. **Built.** | Next (before the first order) |
| `fab.yml`, `bom-refresh.yml` | Fab packages on a `fab` label or manual run, as a run artifact; weekly BOM stock/price/lifecycle refresh with a "BOM health" issue. **Built.** | Next |
| Changelog and release notes | Decisions and PR titles between tags, sorted in stage order. **Built** (`tools/build release notes|changelog`). | Next |
| `tools/status` + session hook | Last release per line, what's merged since, whether the next release would pass, open waivers. **Built.** | Next |
| Release rules and waivers | Waivers (`docs/waivers.toml`) and their listing in the notes are **built**. `.github/release-rules.toml` (stage-specific rules such as no NRND parts from `dvt`, scoping of built-in rules, waivable like the rest) is **built**. | Next |
| Submodule dependency check | `vendor/` submodules must point at release tags. | Later |
| Reusable Actions | Move `build`, bot, diff and release into versioned actions. | Later (phase 2) |

### 6. Visual diffs and review

The highest-value area, and the one with the least existing tooling for mechanical work.

| Tool | What it does | When |
| --- | --- | --- |
| Basic PR diff | Before and after renders of changed parts, and KiCad layer/sheet diffs (wrap KiRI or KiCad-Diff), capped at 2–3 images, plus a table of changed parameters and parts. | Next (first thing after Now) |
| Claude-picked views | Claude chooses which 2–3 views tell the story, and writes the change walkthrough (`.github/review.toml`, `pr-walkthrough` skill). **Built.** | Next |
| Geometric 3D diff | Boolean diff of two STEP exports, added volume green and removed red, rendered from the best view. Works for any CAD backend. | Next |
| Static web viewer | STEP → glTF in CI, a three.js viewer on GitHub Pages per commit/PR: orbit, measure, section, hide parts, overlay two versions. Linked from the PR. | Next |
| Design-intent notes and named features | Convention plus a lint: every part file has an intent note and named features (`lid.snap_rib`) that map to geometry the viewer can highlight. | Now (convention). **Lint and viewer highlighting built** (`features()` in the part file, `tools/build check features`) |
| Anchored comments → GitHub review | Viewer comments pinned to a face, feature or board location, submitted as one GitHub review with machine-readable anchors that Claude resolves. | Later |
| Full diff viewer | Every layer, sheet and part, before and after, overlaid, in the same viewer. | Later |

### 7. Supplier and fab research (MCP servers and skills)

Research, not purchasing ([vision.md](vision.md#supplier-and-fab-integrations-mcp-servers)).

| Tool | What it does | When |
| --- | --- | --- |
| Part-selection skill (web) | Claude uses distributor parametric search pages and datasheets by hand, records MPNs and reasons. No API keys needed. | Now |
| Distributor MCP servers | DigiKey, Mouser, LCSC/JLC parts, Nexar/Octopart: search, parametric filter, stock, price breaks, lifecycle, datasheets, alternates. Evaluate and wrap existing community servers first. | Next |
| BOM refresh in CI | Stock, price and lifecycle refreshed on a schedule and at release; flags out-of-stock, EOL and over-budget parts; snapshot attached to the release. **Built** (`bom-refresh.yml`, the `stock` release rule). | Next |
| Quote prep | `./vibecad quote`: order details, upload files, scaled distributor BOMs, indicative price, checklist per vendor. **Built**; instant-quote APIs and ordering are out of scope. | Next |
| Distributor BOM uploads | DigiKey/Mouser/LCSC upload formats generated and checked (port `distributor_boms.py`). **Built** (profiles build them; `bomupload.py` checks them). | Next |
| Library import | Given an MPN: symbol, footprint and 3D model into `electrical/lib/` (easyeda2kicad for LCSC, vendor/SnapEDA downloads otherwise), with a check that the footprint matches the datasheet's land pattern. | Next |
| Fab capability data | Structured design rules per board house and print/machining service (layers, min trace and drill, materials, tolerances) as data files that feed checks and the vendor guides. **Built** (`tools/capabilities/*.toml`). | Next |
| Quote prep | Builds the exact upload package and an indicative cost estimate; the engineer uploads and buys. | Later |
| Mechanical hardware | McMaster-Carr (API needs an approved account) and Misumi: part numbers, CAD downloads into `mechanical/purchased/`. Skill first. | Later |
| Datasheet digests | Downloads a datasheet, writes a short part note (pinout, absolute max, recommended layout, gotchas) next to the part. | Later |

### 8. Claude skills

| Skill | When |
| --- | --- |
| `/new-project` (kickoff): run Copier, elicit requirements, write first decisions | Now |
| Decision record: create, modify with history, supersede | Now |
| Mechanical design in build123d: author, run checks, render, intent note | Now |
| Schematic and layout: edit KiCad files, run ERC/DRC, explain findings | Now |
| Part selection (web, later MCP) | Now |
| Trade study | Built (`trade-study`, with `docs/studies/TEMPLATE.md`) |
| Patent review: search, claim charts, ways around a claim | Built (`patent-review` and `./vibecad patents`) |
| Design review: walk a PR against requirements and decisions | Built (`design-review`) |
| Release: checklist, tag, verify the package, order notes | Built (`release`) |
| Status | Built (`status`); `pr-walkthrough` too |
| Firmware: pin map from schematic, drivers, host tests, Linux SBCs. **Built** (`firmware`) | Next |
| Bench results: measurements and photos into a note, propose check updates | Built (`bench-results`, with `docs/bench/TEMPLATE.md`; reference material, nothing in CI parses it) |
| Template update | Next |

KiCad editing is the biggest risk: schematic files are verbose S-expressions and a wrong edit is easy to miss. Evaluate the KiCad MCP servers, KiCad's IPC API and libraries like `kiutils` early, and back every edit with ERC/DRC and a rendered diff.

### 9. Bench and hardware-in-the-loop

| Tool | What it does | When |
| --- | --- | --- |
| Bench notes | `docs/bench/` convention, note template and the bench-results skill. **Built.** | Now (convention) |
| Flash and serial from the bench | Claude flashes firmware and reads serial on the engineer's machine (Remote Control or a local MCP), records results in a bench note. | Later |
| Measurement capture | Scripts for common instruments (scope, supply, scale, calipers via USB) writing CSV to bench notes. | Later |

### 10. Platform (phase 2 and 3)

| Tool | What it does | When |
| --- | --- | --- |
| `vibecad` package | The shared Python code (params, build, checks, bot, diff) as a versioned package. | Later (second project) |
| Claude Code plugin | Skills and MCP config shipped as a plugin so projects get updates without `copier update`. | Later |
| Release dashboard | Per-project view of lines, builds, waivers, BOM health. | Later |
| Workbench app | Claude Code, viewer, diffs and releases in one app on the same repo layout. | Later (phase 3) |

## Status at a glance

Status values: **done** (built and on main), **in progress** (someone is working on it now), **waiting** (blocked on the maintainer or on another step), **ready** (can start now). As of 12 Dec 2026.

| Step | What | Status | Note |
| --- | --- | --- | --- |
| 1 | Pick the dogfood project | done | The Magic 8 ball (the dogfood project). |
| 2 | Dev environment and CI image | done | |
| 3 | Copier template skeleton | done | |
| 4 | Template self-test and example project | done | |
| 5 | `params` loader and firmware header generator | done | |
| 6 | `tools/build` and `outputs.toml` | done | |
| 7 | Core checks | done | |
| 8 | `build.yml` and the doc-output bot | done | The bot runs checks in the same job, so no token is needed. |
| 9 | Starter skills | done | |
| 10 | Basic PR visual diff | done | |
| 11 | Static web viewer | done | |
| 12 | Library import, BOM completeness | done | |
| 13 | Distributor MCP servers, BOM refresh | done | Not verified against the live APIs. |
| 14 | Fab capability data, design rules | done | Checking the vendor limits against the vendor pages is waiting on the maintainer (see below). |
| 15 | Fab profiles, `fab.yml` | done | |
| 16 | `release.yml`, release checks, stage release rules | done | The rehearsal is below. |
| 17 | `tools/status` and session hook | done | |
| 18 | Claude-picked views, geometric 3D diff | done | |
| 19 | Requirements traceability, budgets | done | |
| 20 | Remaining skills | done | Includes template update, firmware and pin map check, bench, trade study and iBOM. |
| 21 | Anchored comments, full diff viewer | ready | |
| 22 | `vibecad` package, Actions, plugin | waiting | Waits for a second project. |
| 23 | Hand-solderability and workshop-aware checks | partly done | `check solderability` is built (package classes against `[workshop]`; waived in `checks.toml`). Not built: feeding it to the iBOM, a workshop-aware printability check (printers, build volume), `[workshop]` equipment checks. Release rules and waivers are already built. |
| 24 | FreeCAD bridge | waiting | Waits for the first part that needs it. |
| 25 | Quote prep, McMaster/Misumi, datasheet digests | waiting | Waits for the dogfood project to need them. |
| 26 | Drawings, assembly instructions, harnesses | waiting | Same. |
| 27 | Hardware-in-the-loop | waiting | Waits for a board on the bench. |
| 28 | Simulation hooks, tolerance stack-ups | waiting | Waits for the dogfood project to need them. |
| 29 | Submodule dependencies | waiting | Waits for a second project. |
| 30 | Release dashboard, workbench app | waiting | Waits for steps 22 and later. |

Open work outside the numbered steps:

| Item | Status | Note |
| --- | --- | --- |
| Release rehearsal on the dogfood project | in progress | The proto tag was refused, a template fix is pending, and silkscreen revision text is being added. |
| Tag the template `v0.1.0` | waiting | Waiting on the maintainer. |
| Compare vendor limits in `tools/capabilities` with the vendor pages | waiting | Waiting on the maintainer. |
| Magic 8 ball design kickoff | ready | |

## The ordered list

### Now: enough to start the dogfood project

**Status: steps 1 to 9 are built in `template/`, `examples/`, `docker/` and `tests/`.** What is not verified yet: the `kicad-cli` steps (ERC, DRC, PDF, BOM, STEP, renders) were written against KiCad 9's CLI but only their parsing and accepted-findings logic is tested here; the first real run is the `kicad` job in `.github/workflows/template-test.yml`, in the pinned dev image. The dev image is built by `.github/workflows/dev-image.yml` and must be published to GHCR (and made public) once. PlatformIO builds are wired but untested; the example firmware is host-tested with gcc.

The bar: The engineer runs one command, gets a repo, and in the first sessions Claude can write requirements and decisions, model parts, edit the board, and every PR builds and checks the whole system with committed documentation outputs.

1. **Pick the dogfood project.** Decided: a Magic 8 ball with a round screen, microphone and a single-board computer that sends the question to a hosted or local model and shows a witty answer in an old-fashioned style. Original criteria: something small that touches all three domains (a board, two or three printed parts that must fit it, a little firmware) and that the maintainer actually wants built. Its choices set the first vendor profiles.
2. **Dev environment.** Setup script (`.vibecad/setup`) for KiCad 10 CLI, build123d, PlatformIO or avr-gcc, also for Claude Code cloud sessions. Everything else depends on it.
3. **Copier template skeleton.** Layout, `copier.yml` with a deliberately short question list (name, board house, distributors, print service, firmware toolchain), `project.toml` schema and loader, short `CLAUDE.md`, docs scaffolding, PR template.
4. **Template self-test and example project** in this repo, so every later item is tested as it lands.
5. **`params` loader** and the firmware header generator.
6. **`tools/build` and `outputs.toml`** with the mechanical build (STEP/STL, cached), electrical build (ERC, DRC with accepted findings, schematic PDF, BOM CSV, board STEP, renders), basic part renders and the decisions index.
7. **Core checks:** KiCad ↔ params, fit and clearance against the board STEP, decision lint, generated-output staleness.
8. **`build.yml` and the doc-output bot,** ported from the prototype project as one action with its noise filter and tests, plus the single required check.
9. **Starter skills:** `/new-project`, decision record, mechanical (build123d, with the intent-note and named-feature convention), schematic and layout, part selection via the web.

### Next: by the first tagged prototype

**Status (11 Dec 2026).** Everything in steps 10 to 18 is built in `template/` with tests in `tests/`. The `kicad` job of the template tests (real `kicad-cli` in the dev image) is green on main, and the preview job and its PR comment have run once on a real PR (the dogfood project #1, which came from `copier update`). Not yet seen on GitHub: `release.yml`, `fab.yml`, `bom-refresh.yml`, and the `.kicad_dru` rules in a real DRC.

| Step | State |
| --- | --- |
| 10 PR visual diff, 11 static viewer | Built, including the KiCanvas Board and Schematic tabs. `preview` and `publish-preview` ran on the dogfood project #1 (a PR with no visible change, so the picture path is untested on GitHub). See [Visual review](#visual-review-built). |
| 12 library import, BOM completeness | Built: `part-import`, `check bom`. |
| 13 distributor MCP servers, BOM refresh | Built, plus the weekly `bom-refresh.yml` and distributor BOM upload checks. Unverified against the live APIs. |
| 14 fab capability data, design rules | Built: `tools/capabilities/*.toml`, `.kicad_dru`, board and printability checks. Vendor numbers are from memory and marked `verified = false`. |
| 15 fab profiles, `fab.yml` | Built. `fab.yml` not run on GitHub yet. |
| 16 release | Built: `release.yml`, `tools/build release`, waivers, release skill. Not run on GitHub yet; the rebuild guarantees need KiCad. |
| 17 status | Built: `tools/status`, session-start hook, `status` skill. |
| 18 picked views, walkthrough, named-feature highlighting | Built (the boolean 3D diff shipped with step 10). |
| 19 traceability and budgets | Built: `tools/build requirements` (the "Verified by" column of `requirements.md` names checks, `budget:mass|cost` and `bench:<note>`; pass/fail/manual/open per requirement, added to the PR comment by the `preview` job), `docs/budget.toml`, `check requirements` and `check budget`. Reuse decision below. |
| 20 remaining skills | `design-review`, `release`, `status`, `pr-walkthrough`, `template-update`, `firmware`, `trade-study` and `bench-results` built. |

**Proposed next tasks,** in order. A separate thread is running `copier update` and full testing on the dogfood project, so shaking out the CI jobs is not listed here.

1. **Rehearse a release on the dogfood project** once its tests are done: a dry run of `release.yml` by hand (publish off), then `-proto.1`. Fix what the real `kicad-cli` and the stock lookup (needs distributor secrets) turn up, and compare the vendor numbers in `tools/capabilities` with the live pages.
2. **Requirements traceability and mass/cost budgets (19).** Parse `docs/requirements.md`, map each requirement to the checks or bench notes that cover it, and post pass/fail/manual in the PR comment; this is what `design-review` needs most.
3. ~~Template update skill and the `copier update` guide.~~ Built (skill `template-update`, guide and changelog in the template). Still to do: tag the template (`v0.1.0`) so projects update by version, and run the skill on a real project.
4. ~~**Firmware skill and pin map consistency**~~ Built (`firmware` skill, `check pins`; not yet run on a real schematic netlist).
5. ~~**Bench results skill, trade study skill, interactive BOM for hand assembly.**~~ Built: see the next section. The iBOM run itself (real `pcbnew`) has not been seen yet; the tests use a stand-in interpreter.

**Built so far from this list (step 12 and the first half of 13):** `.mcp.json` with supplier MCP servers chosen by `sourcing.mcp` (default the keyless hosted `pcbparts`; `partuno` and `nexar` for your own keys), `tools/build bom-refresh` (DigiKey, Mouser and LCSC stock, price, lifecycle and cost target, snapshot in `build/sourcing/`), `tools/build check bom` (MPN completeness), and `tools/build part-import C<n>` (easyeda2kicad into `electrical/lib/`). Setup and keys: `docs/vendors/sourcing.md` in the template. Not verified against the live APIs yet (the build environment could not reach them); unit tests use recorded response shapes. Since built: the scheduled refresh (`bom-refresh.yml`) and distributor BOM upload checks. Still open: McMaster.

Ordered by when the dogfood project will feel the gap.

10. **Basic PR visual diff:** before/after renders and board and schematic diffs, 2–3 images and a parameters/parts table. This is the first thing review will miss. **Built** (`tools/build diff`, `tools/vibecad/visualdiff.py`); see [Visual review](#visual-review-built).
11. **Static web viewer** on GitHub Pages, linked from each PR. With named features, it's the minimum review layer that the [CAD decision](cad-comparison.md) depends on. **Built** (`tools/build viewer`, `viewer.py`); named-feature highlighting is still to do.
12. **Library import** (symbol, footprint, 3D model by MPN) and **BOM completeness** checks, as soon as real parts go on the board.
13. **Distributor MCP servers** (start with the two the dogfood project uses, wrapping existing servers) and the **BOM refresh** with stock and price flags.
14. **Fab capability data and design-rule checks** for the chosen board house and print service (`.kicad_dru`, minimum wall).
15. **Fab profiles and `fab.yml`,** so the engineer can build and upload a test quote long before ordering.
16. **`release.yml`,** release guarantees, changelog and notes, and the release skill. Must work before the first order.
17. **`tools/status`** and the session-start hook.
18. **Geometric 3D diff** and Claude-picked views in the PR comment.
19. **Requirements traceability** and mass/cost budget checks.
20. **Remaining skills:** trade study, design review, firmware, bench results, template update. Interactive BOM for hand assembly.

### Release, fab rules and status (built)

Steps 14 to 18 and the `design-review` skill landed together (in the template; tests in `tests/test_release.py`, `test_capabilities.py` and `test_visualdiff.py`).

- **Reuse decisions.** Releases use `gh release` (preinstalled on runners) rather than a release action, git tags and the repo's own history for notes (no changelog generator: GitHub's generated notes can't sort by stage or list decisions and waivers), and the existing `tools/build fab` packages as the assets. Semver libraries sort pre-release labels alphabetically, so `versions.py` orders the stages itself. For the board rules, KiCad's own custom-rules file (`.kicad_dru`) is the mechanism, generated from data files, so `kicad-cli` DRC enforces it with no extra tool; the numbers per vendor are data (`tools/capabilities/*.toml`), with their source and date, and `verified = false` until somebody has compared them with the vendor's page. For BOM uploads, the existing profiles build the files and `bomupload.py` checks them. For distributor lookups the existing `bom-refresh` is reused; the schedule is a workflow.
- **Release.** Rules and waivers in [change-and-release.md](change-and-release.md#what-the-release-workflow-guarantees). `tools/build release {check|notes|package|changelog} <tag>`; `release.yml` runs `package` on a tag push and `gh release create` (`--prerelease` for stage builds, `--verify-tag`).
- **Fab rules.** `tools/build rules` writes `electrical/<name>.kicad_dru` and `docs/vendors/capabilities.md` (both documentation outputs, so the bot keeps them fresh); `check board-rules` (layers, size, thickness against the class) and `check printability` (every `*wall_mm` parameter and each part's bounding box against the print process).
- **Views and walkthrough.** `.github/review.toml` (read only when the PR changed it) chooses up to three views (part or assembly with a named view, the board, or a schematic sheet) with captions, and a walkthrough shown above them. A view that can't be shown is reported in the comment and the automatic pick is used.
- **Named features.** A part's `features()` returns `{name: shape}`; the note's `Features:` line names them; `check features` keeps the two in step; the viewer lists them and highlights one over the faded part (`#scene=lid&feature=lid.snap_rib`), and the comment names the ones whose geometry overlaps what changed. Features are in the part's frame, so they show on part scenes, not assemblies.
- **Status.** `tools/status`, with the session-start hook printing the brief form.
- **Not verified.** None of the GitHub workflows has run on GitHub. The release guarantees that rebuild (`electrical`, `fab`) need `kicad-cli`, which the build environment here doesn't have: the tests cover the git, notes, marking, waiver and packaging logic with `--no-rebuild`. The `.kicad_dru` syntax is written from KiCad's documentation, not run through `kicad-cli`.
- **Not done.** `release-rules.toml` (stage-specific rules), a per-vendor guide beyond the generated capability table, vendor numbers checked against the live pages, McMaster.

### Bench, trade study and interactive BOM (built)

- **Skills.** `bench-results` writes `docs/bench/YYYY-MM-DD-topic.md` (what was tested and from which commit, method, results with units and spread, interpretation) and proposes follow-ups: a parameter, a check threshold, a requirement's evidence, or a decision to supersede. It stays reference material; no CI step parses bench notes. `trade-study` writes `docs/studies/NNNN-slug.md` (must-haves, weighted criteria with sources, scores, sensitivity, recommendation) and hands off to `decision-record`, whose Rejected section keeps the losing options. Both come with a `TEMPLATE.md`.
- **Interactive BOM.** Evaluated [InteractiveHtmlBom](https://github.com/openscopeproject/InteractiveHtmlBom) (MIT, on PyPI, v2.12.0): it produces one self-contained HTML page (board view, grouped parts, click a row to highlight placements, Placed/Sourced checkboxes), which is what hand assembly needs, so we wrap it rather than build one. Two catches: it reads the board through KiCad's `pcbnew` Python module, which is not on PyPI (it is in the dev image's system Python; `tools/vibecad/ibom.py` finds an interpreter that can import it, or `IBOM_PYTHON`), and its package metadata requires wxPython for the KiCad GUI, so it is installed with `--no-deps` from `tools/requirements-nodeps.txt`. Output: `tools/build fab --for hand-assembly` writes `build/fab/hand-assembly/ibom.html`; it is in the default packages when `electrical.assembly = "hand"`. If `pcbnew` or the package is missing, the step warns and skips. Not committed (it embeds the generation time), so it is a fab package and not a documentation output.
- **Not verified.** A real run against the example board in the dev image, and how the page looks with the board's `MPN` and `LCSC` fields. Later: attach it to releases, WireViz and step-by-step assembly views.

### Requirements and budgets (built)

- **Reuse decision.** [StrictDoc](https://github.com/strictdoc-project/strictdoc), [Doorstop](https://github.com/doorstop-dev/doorstop) and [sphinx-needs](https://github.com/useblocks/sphinx-needs) are full requirements-management tools: they keep each requirement in its own file or directive and give links, baselines and HTML. None of them reads test results, which is the part we need (pass/fail from the checks CI already runs, in a PR comment), and each would replace the one-table `requirements.md` that decisions, the lint and Claude already read. `requirements.md` stays the source; `vibecad/requirements.py` parses its table. Their per-requirement files are the upgrade path if a project outgrows one table.
- **Evidence.** The third column lists checks by name (including `erc`, `drc` and `firmware` host tests), `budget:mass|cost`, `bench:<file>` and `manual`. Status: `fail` if any evidence fails, `open` if nothing covers it or a check could not run, `manual` if only people vouch for it, else `pass`. Unknown evidence and missing bench notes fail `check requirements`.
- **Budgets.** `docs/budget.toml`: mass is built-part volume x material density x fill plus listed items; cost is the `bom-refresh` snapshot plus listed items. Over a target fails `check budget`; a budget that cannot be computed yet is a warning and leaves its requirement `open`.
- **Not done.** Linking requirements to the decisions that mention them in the report, per-requirement history across releases, mass/cost of firmware or purchased STEP hardware read from files (list those as items).

### Visual review (built)

Steps 10 and 11 landed together, in `template/project/.vibecad/vibecad/` (`visualdiff.py`, `viewer.py`, `raster.py`) and the `preview` and `publish-preview` jobs of `build.yml`.

- **Reuse decisions.** [KiRI](https://github.com/leoheck/kiri) and [KiCad-Diff](https://github.com/Gasman2014/KiCad-Diff) are wrappers around `kicad-cli` SVG plots with a per-layer slider UI, built for a local browser rather than a PR comment; wrapping them would add a Python/JS stack for something the committed outputs already give us. The board and schematic images are therefore a pixel diff of the committed `generated/images/board_top.png` and `generated/schematic.pdf` (rendered with PyMuPDF) at the base and now: no KiCad needed in the diff job, and the bot's commits keep them current. KiRI-style per-layer diffs are the upgrade path when a board change needs them. For 3D, OCP CAD Viewer is an in-editor tool (VS Code), not a static page, and online3dviewer is a general STEP viewer that would not know about our before/after/changes models; the viewer is a small three.js page (three.js r170 vendored, MIT) on glTF exported with build123d, so it is a self-contained static folder.
- **PR comment.** At most three images, each a before | after | changes triptych: the best mechanical change first, then the board, then the schematic, then further mechanical changes. Mechanical changes are a boolean diff of the base and head STEP shapes (added green, removed red, unchanged shown faded), from the view in which the changed volume projects largest. A part table, parameter table (`params/system.toml`) and BOM table follow, then a link to the viewer. A change nobody can see gets no image.
- **Viewer.** After, Before and Changes modes per part or assembly, part visibility, section planes, two-point measure, deep links (`#scene=lid&mode=diff`). It is view-only; comments as a GitHub review are step 21.
- **Board and schematic tabs.** The viewer also has Board and Schematic tabs that embed [KiCanvas](https://github.com/theacodes/kicanvas) (MIT) on the `.kicad_pcb` and `.kicad_sch` files copied into the site. KiCanvas's single `kicanvas.js` and its two Google Fonts are vendored (like three.js), so the site stays a self-contained static folder with no third-party requests. Hosting stays GitHub Pages per project repo; anyone who doesn't want it public serves the folder locally (`tools/build viewer`, then `./vibecad serve`).
- **Not done yet.** Per-layer board diffs, overlaying two versions with an opacity slider, the PR comment for KiCad-only PRs in the viewer. The renders are orthographic software renders (`raster.py`), not shaded to CAD-viewer quality.

### Later: once the loop works

In rough order, but re-ranked by what the dogfood project teaches:

21. Anchored comments in the viewer submitted as GitHub reviews, then the full diff viewer.
22. `vibecad` package, reusable Actions and a Claude Code plugin (when a second project starts).
23. Hand-solderability and other workshop-aware checks; release rules and waivers.
24. FreeCAD bridge and the hybrid workflow, on the first part that needs it.
25. Quote prep, McMaster/Misumi, datasheet digests.
26. Drawings, assembly instructions, wire harnesses.
27. Hardware-in-the-loop: flashing, serial and instrument capture from the bench.
28. Simulation hooks, tolerance stack-ups.
29. Cross-repo submodule dependencies.
30. Release dashboard, then the workbench app.

## Open questions

- Dogfood vendors: the board house, distributors and print service for the Magic 8 ball are still to be chosen; the template defaults (jlcpcb, digikey and lcsc, home FDM) stand until then.
- KiBot as the electrical engine, or `kicad-cli` directly? The first version calls `kicad-cli` directly (few dependencies, easy to test). Revisit KiBot when the project needs outputs `kicad-cli` lacks (interactive BOM, diffs).
- Which KiCad editing route Claude should use (raw S-expression edits, `kiutils`, KiCad's IPC API, an MCP server). Needs a short bake-off on the dogfood board.
- Where the viewer is hosted: GitHub Pages per repo, or one shared viewer that loads glTF from a project's artifacts.
