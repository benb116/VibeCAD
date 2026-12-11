# CLAUDE.md

VibeCADing is a platform for GitHub-native, Claude Code-driven mechatronic design. It is in the planning stage: the repo holds design docs only.

- Read [docs/vision.md](docs/vision.md) first, then [docs/template-structure.md](docs/template-structure.md) and [docs/release-versioning.md](docs/release-versioning.md). What to build, and in what order, is in [docs/tooling-plan.md](docs/tooling-plan.md).
- [benb116/DreideLED](https://github.com/benb116/DreideLED) is the first project built this way. Treat it as lessons learned, not a blueprint ([docs/lessons-from-dreideled.md](docs/lessons-from-dreideled.md)).
- Tool and vendor choices (CAD backend, board house, print service, distributors) belong to the engineer. Don't bake one in; support several behind a common interface (STEP for mechanical, standard fab packages for boards).
- Keep docs describing the current plan. What's settled and what's open is at the end of [docs/vision.md](docs/vision.md).
