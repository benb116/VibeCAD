# VibeCAD

GitHub-native hardware development, with Claude Code as the engineer's hands.

A template and tooling for mechatronic projects (mechanical, electronics, firmware) that brings the software loop to hardware: one repo, source files in and build artifacts out, shared parameters linking the domains, requirements checked on every PR, visual diffs, supplier integrations, and tagged hardware releases. The engineer chooses the CAD backend, board house, print service and distributors; the template supports several of each.

Status: the first nine tooling steps are built ([tooling-plan.md](docs/tooling-plan.md)); the first dogfood project is a Magic 8 ball. To start a project: install [Copier](https://copier.readthedocs.io/) (9.4 or newer: `pipx install copier` or `pip install copier`), run `copier copy gh:benb116/VibeCAD my-project`, then open Claude Code and run `/new-project`. Then do the one-time GitHub setup in the new project's README ("After generating"). To work on the template: `pip install -r requirements-dev.txt && pytest tests`.

Start here:

- [docs/vision.md](docs/vision.md): the problem, principles, building blocks and release model
- [docs/cad-comparison.md](docs/cad-comparison.md): build123d vs FreeCAD, options and a recommendation
- [docs/template-structure.md](docs/template-structure.md): what a project made from the template looks like, and how to create, restart or update one
- [docs/release-versioning.md](docs/release-versioning.md): options for naming builds and releases, prototypes through production
- [docs/change-and-release.md](docs/change-and-release.md): what the template enforces for changes and releases (and what it leaves to the engineer)
- [docs/tooling-plan.md](docs/tooling-plan.md): the tooling to build, ordered into now (to start a dogfood project), next and later
- [docs/lessons-from-dreideled.md](docs/lessons-from-dreideled.md): what the first project taught
