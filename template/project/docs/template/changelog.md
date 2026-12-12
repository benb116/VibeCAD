# Template changelog

What changed in the VibeCAD template, newest first. A project reads the entries between its `_commit` (in `.copier-answers.yml`) and the version it updates to. **Action needed** marks anything the update cannot do for you. How to update: [template-update.md](template-update.md).

## Unreleased

- Workflow `template-update.yml` can read a private template repo: with `BOT_TOKEN` (or the App) set, git uses it for the tag lookup and `copier update`. Without a token, a private template gave `403` / "No release tags". The token needs read access to the template repo. `copier update` picks the workflow up (it touches `.github/workflows/`, so the update PR itself needs `BOT_TOKEN`).

## v0.1.2

- **Action needed** for existing projects: dev image `vibecad-dev:0.1.1` adds `g++` and the C/C++ headers (`build-essential`; 0.1.0 had only `gcc`), which the firmware host tests need to compile in CI. A recorded `dev_image` answer wins over the new default, so run `copier update --defaults -d dev_image=ghcr.io/benb116/vibecad-dev:0.1.1`. Do not patch `build.yml` with an apt install step.

## v0.1.1

- **Action needed** for existing projects: the template now works with any coding agent, not only Claude Code ([agents.md](agents.md)). `CLAUDE.md` became `AGENTS.md` (the canonical project instructions, read by Codex, Cursor, Copilot, Gemini CLI and others), and `CLAUDE.md` is now one line, `@AGENTS.md`. Skills moved to `.agents/skills/` (the shared Agent Skills location); `.claude/skills/`, `.mcp.json`, `.codex/config.toml` and `.gemini/settings.json` are generated from them by `tools/build agents`, and `tools/build check agents` (in `tools/build check` and CI) fails when they drift. `copier update` will conflict in `CLAUDE.md`: take the template's one-line version and move any lines of your own into `AGENTS.md`. Then run `tools/build agents`. Skills you added yourself under `.claude/skills/` should move to `.agents/skills/`, or the sync deletes them. The `tools/build mcp` command still works and does the same as `tools/build agents`. Codex needs the project marked trusted to read `.codex/config.toml`; Gemini CLI gets instructions only (no skills, MCP or hook wired up yet).
- Workflow `template-update.yml`: weekly (and manual) check for a newer VibeCAD tag; runs `copier update` and opens or refreshes one PR with the changelog entries, conflicts left as markers in a draft PR. **Action needed** to use it: enable Settings > Actions > General > "Allow GitHub Actions to create pull requests"; set `BOT_TOKEN` (with workflow-file write) if you want CI on that PR or an update touches `.github/workflows/`. See `docs/template/update.md`.
- **Action needed** for existing projects: `docs/template-update.md` and `docs/template-changelog.md` moved to `docs/template/update.md` and `docs/template/changelog.md`, so `docs/` is about the project and `docs/template/` about the template. `copier update` moves them; fix any links of your own.
- New question `has_pcb` ("create a blank KiCad board now?"), default **no** for a new project, so no empty board is made before the design needs one. Without it `electrical/` is absent, `project.toml` has `[electrical] tool = "none"`, and the build, checks, fab defaults and outputs skip KiCad. `tools/build add-board` (also offered by `/new-project`) adds the blank board later. `copier update` on an existing project keeps its board (the default is yes there).
- The questionnaire says that every choice (board house, print service, distributors, firmware toolchain) is a starting point and can be changed later in `project.toml`; several can be listed under `[fab] packages`.
- `project.toml` gains `[project] description`, `[workflow] autonomy` (guided | balanced | autonomous) and `commits` (ask | checkpoints | auto), and `[workshop] equipment` / `other`. `/new-project` now asks what you want to build, how guided you want to be, when it may commit and what tools you have, instead of guessing from the repo name. The default is that Claude does not commit unless told.
- Orders and shipments: `docs/orders.toml`, `tools/build orders` (status table and spend against the cost target) and `tools/build check orders`.
- `docs/next-steps.md` has Open and Completed sections; finished items move to the bottom.
- The project README has an "After generating" GitHub setup list (Pages, Actions permissions, distributor secrets, optional `BOT_TOKEN`); the VibeCAD README says Copier must be installed first.
- Skill `template-feedback`: drafts a GitHub issue on `benb116/VibeCAD` about the template (template version from `.copier-answers.yml`, what happened, expected), shows it, and files it with `gh issue create` only after your OK; falls back to a prefilled issue URL. `copier update` picks it up.
- Suppliers `adafruit` and `amazon` for `sourcing.distributors`: link-only, with fab profiles `adafruit-bom` and `amazon-bom` (order lists from the `Adafruit` product ID and `Amazon` ASIN symbol fields) and no stock lookup. `copier update` picks them up; list them in `project.toml` to use them. Amazon is also documented as a mechanical hardware source (model from listed dimensions, record ASIN and seller). See `docs/vendors/sourcing.md` for what the vendors offer.
- Viewer: a project with no mechanical parts yet no longer hangs on "Loading…"; it opens the Board tab (or says there are no models).
- Preview site: the gh-pages root now redirects to `latest/` (it used to 404). A closed PR's `pr/<n>/` preview is removed by design, so open previews of closed PRs 404; use `latest/`.

## v0.1.0

First tagged version: everything built so far. A project made before this tag updates from a commit, not a version.

- Visual PR diff, 3D viewer with Board and Schematic tabs, picked views and PR walkthrough (`.github/review.toml`).
- Release workflow (`release.yml`), `tools/build release`, release waivers, `tools/status`, session-start hook; skills `release`, `status`, `design-review`, `pr-walkthrough`.
- Fab profiles and `fab.yml`; fab rules from `tools/capabilities/*.toml` (`.kicad_dru`, `docs/vendors/capabilities.md`). Vendor numbers are marked `verified = false`.
- Sourcing: `.mcp.json`, `tools/build bom-refresh`, `check bom`, `part-import`, weekly `bom-refresh.yml`.
- Fixes: `fab.yml` input description quoted (the workflow did not parse); blank board has no footprints; firmware build skips PlatformIO with a warning while `firmware/src` is empty.
- **Action needed** if you want it: set `dev_image` to the current pin with `copier update -d dev_image=<pin>`. Recorded answers are kept otherwise.
- **Action needed:** new workflows may need repository secrets (`bom-refresh.yml`: distributor keys, see `docs/vendors/sourcing.md`).
- Bot push token: the `Regenerate outputs` commit can be pushed with a GitHub App (`BOT_APP_ID` variable + `BOT_APP_PRIVATE_KEY` secret) or a PAT (`BOT_TOKEN` secret) so follow-up runs start without approval; falls back to the workflow token. Without a token the Build workflow now runs `tools/build check` on the bot commit in the same job, and the `checks` status covers it. **Action needed** if you want it: see [template-update.md](template-update.md).
- Fix: the Build workflow's `generated` artifact now includes `docs/vendors/capabilities.md` and `electrical/*.kicad_dru`, so the bot commits them (before, the manifest recorded them but the files were never committed, and the release `stale-outputs` check refused). **Action needed** after `copier update`: the next PR run commits the two files.
- Fix: when the bot drops export noise (e.g. `generated/board.step`), it re-hashes the manifest against the committed files, so `generated/images/parts/*.png` and others no longer read as missing in a project with no parts.
- Build workflow: one `build` job in the dev container does what changed, the builds, the preview, the bot commit and its check (the image is several GB, so it is pulled once per run, not four times). `checks` and `publish-preview` run on plain runners. The `changes`, `commit` and `preview` jobs are gone: if branch protection requires only `checks`, nothing to do.
- Skill `template-update` and this guide.
- Skills `trade-study` and `bench-results`, with `docs/studies/TEMPLATE.md` and `docs/bench/TEMPLATE.md`.
- Interactive BOM for hand assembly: fab profile `hand-assembly` (`tools/build fab --for hand-assembly`, in the defaults when `assembly = "hand"`), via InteractiveHtmlBom. **Action needed** outside the dev image: `pip install --no-deps -r tools/requirements-nodeps.txt` and a Python that can `import pcbnew` (KiCad's), or the step warns and skips.
