# VibeCAD

**A template for building hardware the way software is built: one Git repo, pull requests with visual diffs, checks on every change, tagged releases, and an AI coding agent as the engineer's hands.**

VibeCAD is a [Copier](https://copier.readthedocs.io/) template plus tooling for mechatronic projects: mechanical parts, a PCB and firmware that live together and are checked against each other. You write the source (code CAD, KiCad files, firmware, markdown docs). CI builds everything else, comments on every pull request with what changed, and turns a tag into a hardware release with everything needed to order it. An agent such as Claude Code reads and edits the design files, researches parts, and keeps the docs in step, guided by the skills and `AGENTS.md` the template ships.

It is aimed at hobbyist makers first and small hardware teams later, and covers the early and middle of a project: requirements, trade studies, subsystem design, prototype orders and first validation builds.

> **Status: early.** The template is versioned (see the [tags](https://github.com/benb116/VibeCAD/tags)) and exercised by its own test suite, but it is young and the interfaces still change. Updates ship with a changelog that says when you need to act.

## What you get in a generated project

- **Mechanical in code.** Parts are [build123d](https://github.com/gumyr/build123d) scripts with design-intent notes and named features, built to STEP and STL/3MF, with fit, clearance, wall-thickness and mass checks. A FreeCAD option is documented in [docs/cad-comparison.md](docs/cad-comparison.md).
- **Electronics in KiCad.** The `.kicad_*` files stay the source of truth. CI runs ERC and DRC (new findings fail; accepted ones are listed with a reason), and produces the BOM, schematic PDF, renders, fab outputs and a board STEP that the mechanical checks use.
- **Firmware.** PlatformIO, plain avr-gcc, make or your own toolchain, with host unit tests and a pin map checked against the schematic.
- **Shared parameters.** One `src/system.toml` holds the values that cross domains (outline, holes, pins, clearances). CAD imports it, firmware gets a generated header, and a check compares the KiCad board with it.
- **Requirements that are checked.** `docs/requirements.md` lists requirements, each tied to its evidence (a check, a mass or cost budget, a bench note). `./vibecad requirements` reports pass, fail, manual or open.
- **Pull requests you can review.** Each PR gets a short comment with before/after pictures, a 3D viewer (parts, board, schematic) and a walkthrough of the change.
- **Sourcing and fabrication.** Supplier integrations for stock, price and lifecycle, BOMs in the format each distributor wants, fab packages for several board houses, print services and machine shops, and `./vibecad quote` for indicative prices. It never places an order for you.
- **Releases.** A version tag (`v1.0.0-proto.2`, stages proto, evt, dvt, pvt, release) runs the release checks and publishes a GitHub Release with the fab files, BOM and order notes.
- **Agent skills.** About twenty [Agent Skills](https://agentskills.io) for the recurring jobs (new project kickoff, part selection, trade studies, schematic and layout, mechanical design, firmware, bench results, release, design review). Claude Code is the primary target; Codex, Gemini CLI and any agent that reads `AGENTS.md` also work.
- **Decision records.** One file per decision with a status and history, so a reversed choice keeps its trail and rejected options are not re-litigated.

## Quickstart

Prerequisites: Git, Python 3.11 or newer, and [Copier](https://copier.readthedocs.io/) 9.4 or newer (`pipx install copier`). A coding agent such as [Claude Code](https://claude.com/claude-code) is recommended but not required. KiCad 10 is needed only once your project has a board (the setup script uses an existing install or installs one), and the firmware toolchain you pick is installed on demand. On Windows use WSL2.

```sh
copier copy gh:benb116/VibeCAD my-project     # a few questions: name, agents, distributors, print service, firmware toolchain
cd my-project
git init && git add -A && git commit -m "Start from the VibeCAD template"
.vibecad/setup                                 # installs the tools into .venv
./vibecad check                                # the checks
./vibecad all                                  # build everything
```

Then push the repo to GitHub, open your agent in it and run `/new-project`. (If your idea is still vague, run `/concept-brainstorm` first: it talks it through with you and writes a short brief.) It interviews you, then writes the first requirements, parameters, architecture notes and decisions. The skill also walks you through the one-time GitHub setup (Pages for the viewer, Actions permissions, optional secrets for distributor lookups).

Every choice (CAD backend, board house, print service, distributors, firmware toolchain, your workshop tools) is a starting point you can change later in `project.toml`.

## Keeping a project up to date

Your answers are saved in `.copier-answers.yml`, so improvements to the template (new checks, better workflows, new skills) arrive as a reviewable diff:

```sh
copier update --skip-answered --trust
```

A generated project also gets a weekly update PR from a workflow, and a `template-update` skill walks an agent through the steps. The changelog in the generated project (`.vibecad/docs/changelog.md`) says for each change whether you need to do anything. Details: [docs/template-structure.md](docs/template-structure.md).

## Documentation

- [docs/vision.md](docs/vision.md): the problem, principles, building blocks and release model
- [docs/template-structure.md](docs/template-structure.md): what a generated project looks like, and how to create, restart or update one
- [docs/change-and-release.md](docs/change-and-release.md): what the template enforces for changes and releases
- [docs/release-versioning.md](docs/release-versioning.md): how builds and releases are named, prototype to production
- [docs/cad-comparison.md](docs/cad-comparison.md): build123d vs FreeCAD
- [docs/roadmap.md](docs/roadmap.md): what is planned and not built yet; [docs/history.md](docs/history.md): how the template was built
- [docs/lessons-from-prototype.md](docs/lessons-from-prototype.md): what the first project taught

## Repository layout

| Path | What it is |
| --- | --- |
| `copier.yml` | Template questions and migrations |
| `template/project/` | The files a generated project is made from (Jinja, with `[[ ]]` delimiters so GitHub Actions `${{ }}` passes through) |
| `template/project/.vibecad/` | Tooling, skills, vendor profiles and fab capabilities that ship into every project |
| `examples/widget/` | Source files for a small example project, used by the tests |
| `tests/` | The template's test suite: renders a project, builds it, runs the checks and updates from older tags |
| `docs/` | Design documents for the template itself |

## Contributing

Issues and pull requests are welcome. Use the issue forms for bugs, feature ideas and feedback on the template. To work on the template:

```sh
pip install -r requirements-dev.txt
pytest -n auto
```

Read [AGENTS.md](AGENTS.md) first; it describes the conventions, and it is the file coding agents follow here too. Changes to template behaviour need a changelog fragment (`changelog.d/<short-name>.md`, compiled into `template/project/.vibecad/docs/changelog.md` at release) saying whether users must act.

## License

[MIT](LICENSE).
