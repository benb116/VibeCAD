# CLAUDE.md

VibeCAD is a platform for GitHub-native, Claude Code-driven mechatronic design. The repo holds the design docs, the Copier template (`template/project/`, selected by `copier.yml`), an example project (`examples/widget/`, source files only), the dev image (`docker/dev/`) and tests (`tests/`, run with `pytest tests`; they render the template and run every build and check against it).

- Read [docs/vision.md](docs/vision.md) first, then [docs/template-structure.md](docs/template-structure.md) and [docs/release-versioning.md](docs/release-versioning.md). What to build, and in what order, is in [docs/tooling-plan.md](docs/tooling-plan.md).
- [benb116/DreideLED](https://github.com/benb116/DreideLED) is the first project built this way. Treat it as lessons learned, not a blueprint ([docs/lessons-from-dreideled.md](docs/lessons-from-dreideled.md)).
- Every template change that reaches projects gets a line in `template/project/docs/template/changelog.md` (mark **action needed** if `copier update` can't do it alone). Releases of the template are git tags `vX.Y.Z`; projects update with the `template-update` skill ([guide](template/project/docs/template/update.md)).
- Tool and vendor choices (CAD backend, board house, print service, distributors) belong to the engineer. Don't bake one in; support several behind a common interface (STEP for mechanical, standard fab packages for boards).
- Keep docs describing the current plan. What's settled and what's open is at the end of [docs/vision.md](docs/vision.md).
