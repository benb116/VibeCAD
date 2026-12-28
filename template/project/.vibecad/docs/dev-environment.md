# Dev environment

One install path everywhere: `.vibecad/setup` (idempotent). It makes a `.venv` with the pinned Python tools (needs only
Python and `uv`; it installs uv if missing) and installs what the project needs, **detected from what exists** in `src/`:

- **Core** (mechanical, checks, docs): always.
- **KiCad**: only when `src/electrical/` has a board or schematic. An existing install is always used (`$KICAD_CLI`,
  `kicad-cli` on the PATH, the macOS app, Flatpak); otherwise setup installs one (PPA or Flatpak on Linux,
  `brew install --cask kicad` on macOS). Only the KiCad major version is enforced (10.x); other versions warn.
- **Firmware**: by the toolchain in `project.toml`. `platformio` installs PlatformIO (`.vibecad/requirements-firmware.txt`); `avr-gcc` installs
  no Python layer, only the system `gcc-avr`, `binutils-avr`, `avr-libc` and `make` (apt on Linux; on macOS and elsewhere setup says what to install);
  `make`, `custom` and `none` install nothing. None pulls in another. For anything else, `[firmware] install` in `project.toml` is a command
  setup runs (from `src/firmware/`) to fetch what the project's own build needs, such as a device pack. It is the project's code: review it like a workflow.

Needs change as the design grows: add a board or firmware later and run `.vibecad/setup` again, or force a layer with
`.vibecad/setup --add kicad` / `--add firmware` (PlatformIO) / `--add avr` (avr-gcc). `.vibecad/doctor` shows what is installed and what is missing.
`./vibecad` uses the `.venv` by itself.

- **Installing by hand:** every command is plain Python plus standard tools; the table says what each needs.

  | Command | Needs |
  | --- | --- |
  | `./vibecad check` (most checks), `decisions`, `status`, `orders`, `agents` | Python 3.11+ and `pip install -r .vibecad/requirements.txt` (the core packages are pydantic and PyYAML; the rest are used by the steps below) |
  | `./vibecad mechanical` | + build123d |
  | `./vibecad electrical`, `docs` (board outputs), `rules` | + KiCad 10 (`kicad-cli`) |
  | `./vibecad firmware` | `platformio`: + PlatformIO (`pip install -r .vibecad/requirements-firmware.txt`), gcc for host tests. `avr-gcc`: + `avr-gcc`, `avr-libc`, `make`, gcc for host tests (no PlatformIO). `make`/`custom`: whatever the project's `test` and `build` commands use |
  | `./vibecad fab`, `diff`, `viewer` | + the packages above, `pip install --no-deps -r .vibecad/requirements-nodeps.txt` for the interactive BOM |

  `./vibecad ci --base origin/main` runs what the Build workflow runs (checks, the builds that changed, outputs, all checks); the workflows contain no build logic of their own. Only the bot commit, the Pages preview and the PR comment need GitHub.
- **CI:** every workflow first runs a small `env` job (`./vibecad ci-env`) that looks at `src/electrical/`. A project with a
  board runs its electrical job in KiCad's own image (`kicad/kicad:10.0.9-full`, pulled from
  Docker Hub; nothing of ours to publish); everything else runs on plain runners. The Build workflow has one job per
  discipline: `electrical` (KiCad image), `mechanical` (after it, for the board STEP) and `firmware` (parallel, where its
  `[firmware] install` can use curl, unzip and sudo), each starting with `./vibecad setup --yes --domain <discipline>`, the
  same install as on your machine, so no job needs another's tools. They hand their generated files to
  artifacts to `build` (plain runner), which reads their ERC/DRC reports, netlist and firmware result instead of re-running KiCad or the firmware toolchain, regenerates the rest, makes the preview and does the bot commit.
- **No Docker needed locally:** `.vibecad/setup` installs everything on the machine. On Windows use WSL2 (then it is the Linux install), or run
  `docker run --rm -it -v "$PWD":/work -w /work kicad/kicad:10.0.9-full bash` and `./vibecad setup --yes --system-deps` inside.
- **Claude Code / Codex cloud:** put `.vibecad/setup-cloud.sh` (it runs `.vibecad/setup --yes`) in the environment's setup
  script and allow the hosts it needs (KiCad PPA at launchpad, PyPI). Without the PPA, the Python checks still run.
- **Review (visual diff and 3D viewer):** on every same-repo PR the `build` job runs `./vibecad diff` and
  `publish-preview` posts one comment (at most three before/after/changes images, a table of changed
  parts, parameters and BOM lines, and a link to the viewer) and publishes the viewer to the `gh-pages`
  branch under `pr/<number>/`; `latest/` follows main. One-time setup: Settings > Pages > deploy from branch
  `gh-pages`. Pages sites are public even for private repos unless the organisation has private Pages
  (GitHub Enterprise Cloud); without Pages, download the `site` artifact of the run and serve it with
  `./vibecad serve <folder>`. Locally: `./vibecad viewer` or `./vibecad diff --base origin/main`, then
  `./vibecad serve`.
- **Releases, fab packages and BOM health:** `release.yml` publishes a GitHub Release when a version tag is pushed
  (`git tag v1.0.0-proto.1 && git push origin v1.0.0-proto.1`; the `release` skill walks through it) and refuses
  unless the release guarantees hold (docs/change-and-release.md in the VibeCAD repo). `fab.yml` builds the fab
  packages when a PR gets the `fab` label (or by hand). `bom-refresh.yml` refreshes stock, price and lifecycle
  weekly and keeps one "BOM health" issue current (a project with no board has no BOM, so its run is skipped). Add the distributor keys as repository secrets
  (`DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET`, `MOUSER_API_KEY`, `NEXAR_CLIENT_ID`, `NEXAR_CLIENT_SECRET`; see `docs/vendors/sourcing.md`): without them the release's
  stock rule fails, since a part that could not be checked is not known to be in stock. Releases need the repository
  to allow Actions to create releases (Settings > Actions > General > Workflow permissions: read and write).
- **Session start:** a hook (`.claude/settings.json`, `.codex/config.toml`) runs `./vibecad status --brief`, so the agent sees what is unreleased and what
  would block the next tag before changing anything.
- **Updating a pin:** the Python pins are `.vibecad/requirements*.txt`; the supported KiCad version and CI image are
  `KICAD_SUPPORTED_MAJOR` and `KICAD_IMAGE` in `.vibecad/vibecad/env.py`. Both arrive with `copier update`.
