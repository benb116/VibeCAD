# Change and release management

The engineer decides the project's path: what to design, when to build, what to test. The template's job is narrower: make sure every change is recorded and reviewable, and every build that gets ordered is complete, consistent and traceable. It stays out of the way otherwise.

## Changes

Every change to the design goes through a pull request to `main` (or to a `release/N.x` branch for a production fix).

- **PR template:** what changed physically, which build it's for (if any), and any decisions added or changed. Short, and skippable for trivial PRs.
- **CI on every PR:** all checks for what changed, documentation outputs regenerated and committed, and the 2–3 image diff with a link to the full viewer. The author (usually Claude, with the `pr-walkthrough` skill) can pick the views and write a short walkthrough in `.github/review.toml`; the comment shows them above the pictures, with the named features the change touches. The `design-review` skill reads that comment to review the PR against requirements and decisions.
- **Fab packages on demand:** a `fab` label on a PR (or a manual run) builds the packages as a run artifact, so a quote can be prepared before any release. A weekly workflow refreshes stock, price and lifecycle of the BOM and keeps a "BOM health" issue current.
- **Record checks:** decision headers are valid and links between decisions resolve; every new part has an MPN and a sourcing row; a change to `src/system.toml` re-runs every domain that reads it.
- **Decisions:** (about the product only, not tooling, CI or GitHub settings) when a PR changes *why* the design is the way it is, it adds or updates a decision file (one per decision, with status and history). Claude does this as part of the change; the engineer reviews it with the rest of the PR.

## Releases

A cohesive build (the whole system or a whole subsystem, ordered and assembled) is a tag; a one-off part check is a bench note naming its commit. Versions are semver with stage pre-releases ([release-versioning.md](release-versioning.md)).

### What the release workflow guarantees

Before a tag publishes, the release workflow (`.github/workflows/release.yml`, which runs `./vibecad release package <tag>`) rebuilds everything from that commit and refuses if any of these rules fails. Each has an id, used when a rule is waived:

| Rule | Refuses when |
| --- | --- |
| `tag` | the tag isn't `vMAJOR.MINOR.PATCH` with an optional `-proto.N`, `-evt.N`, `-dvt.N` or `-pvt.N` |
| `branch` | the tagged commit isn't on `main` or a `release/N.x` branch |
| `checks` | any check fails: ERC, DRC (with the board house's design rules), firmware build, `fit`, and every built-in and project check (`./vibecad check`) |
| `requirements` | a requirement in `docs/requirements.md` fails, or a mass or cost budget is exceeded (from `evt`; open and manual requirements do not block) |
| `fab` | a fab package can't be built |
| `bom-upload` | a distributor BOM upload is malformed: wrong columns, a quantity that isn't a positive whole number, the same part on two lines |
| `marking` | the version on the hardware isn't the tag: a silkscreen text carrying the short form (`1.0 EVT2`, or `${REVISION}` with the title block revision set to it), or a firmware version string other than the tag |
| `stale-outputs` | a committed documentation output (BOM, board STEP, schematic PDF, design rules) is stale for that commit |
| `mpn` | a BOM line has no MPN |
| `stock` | a part isn't found or isn't in stock at the chosen distributors for the build quantity. A distributor that couldn't be asked (no API key) counts as not checked, so the rule fails: set the secrets of [sourcing.md](../template/project/docs/vendors/sourcing.md) or waive it |

`./vibecad release check <tag>` runs the same rules locally (it needs KiCad; see the project's `.vibecad/docs/dev-environment.md`), so a tag isn't the first time anyone finds out. Run by hand, the workflow's "publish" switch off does the same in CI.

**Running it by hand.** Actions > Release > Run workflow (on `main` or a `release/N.x` branch) asks for `stage` (auto, proto, evt, dvt, pvt or release), `bump` (auto, patch, minor or major), an optional exact `tag` and `publish`. A first job works the tag out with `./vibecad release-next`, the release skill's rules: with a stage build as the latest tag and bump auto it stays on that version (same stage: the next build; a later stage: `.1`; `release`: the plain version; going back is refused); otherwise it starts a new version from the newest release, minor on `main` and patch on a `release/N.x` branch (patch goes straight to a release, anything else starts at `proto`), or the bump you chose. The run summary shows the tag, why, the hardware marking to expect (`1.0 EVT2`), the commits and decisions since the last tag. With `publish` off nothing is created: that is the confirmation step. Run it again with `publish` on and the workflow creates the tag on the commit it built. A pushed tag still works as before.

**Waivers.** An entry in `docs/waivers.toml` waives rules for one release: `release = "v1.0.0-proto.2"`, `rules = ["stock"]` and a `reason`. Only that tag is affected, the `release-rules` check validates the rule names and the tag, and the release notes list every waiver. Decisions with `waives:` and `release:` headers, the older form, still apply. Nothing else can waive a rule.

**Stage-specific rules.** What each stage demands is the engineer's call, so it lives in `.github/release-rules.toml`, which the template ships with a few optional defaults. In it a project can:

- start a built-in rule at a later stage (`[builtin.stock] from = "evt"`): before that stage the finding is a warning, from it on the release is refused;
- add rules of its own, each with an `id`, a first stage (`from`, in the order `proto < evt < dvt < pvt < release`) and a kind: `lifecycle` (no part listed NRND, EOL or obsolete by a distributor; the default rule starts at `dvt`), `stock-margin` (at least N builds' worth of every part in stock; the default starts at `pvt`) or `bom-field` (a BOM column filled on every line).

A custom rule is waived like a built-in one, by its id in `docs/waivers.toml`. `./vibecad check release-rules` validates the file, and the rules that read the stock snapshot run only when the stock lookup does (not with `--offline`, not in `./vibecad status`). Delete the file to get the built-in rules only.

### What a release contains

A GitHub Release (a pre-release for `-proto`, `-evt`, `-dvt`, `-pvt` builds) whose assets are named `<project>-<tag>-*`: the fab packages for the vendors in `project.toml` (or the `[fab]` list), each with its `MANIFEST.json` (file hashes, commit, what to upload where), BOMs and distributor uploads, the stock and price snapshot, schematic PDF, board STEP, a zip of the mechanical STEP and STL files, a zip of the firmware (version and parameter headers, and PlatformIO binaries when built), a changelog and a `release.json` of every file's hash. The notes list the decisions added or changed and the PRs merged since the previous version in stage order (`proto < evt < dvt < pvt < release`, decided by the tooling, among the tags reachable from the commit), plus any waivers.

### Release status

`./vibecad status` (and a `/status` skill; `--brief` for the hook, `--json` for scripts) answers the change and release questions, nothing more:

- the last release on each line (`main`, `release/1.x`) and what's merged since it (PRs and decisions);
- whether the next release would pass, and what's blocking it (only the rules that need no build and no network: it says what it didn't check);
- open waivers.

A session-start hook (`.claude/settings.json` for Claude Code, `.codex/config.toml` for Codex) prints the brief form, so Claude knows what's unreleased before changing anything.

### Production fixes

A fix to something already in production goes on its `release/N.x` branch as a PR, gets a patch or minor version, and is copied to `main` if it still applies. The status report flags fixes on a release branch that haven't been carried to `main`.

## What the template doesn't do

It doesn't impose phases, require requirements before design, or decide when a project is ready to build. Requirements, trade studies and bench notes are there to use, and Claude's skills help with them when asked, but they don't gate anything unless a project adds a rule for it.
