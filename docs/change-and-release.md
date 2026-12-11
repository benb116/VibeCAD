# Change and release management

The engineer decides the project's path: what to design, when to build, what to test. The template's job is narrower: make sure every change is recorded and reviewable, and every build that gets ordered is complete, consistent and traceable. It stays out of the way otherwise.

## Changes

Every change to the design goes through a pull request to `main` (or to a `release/N.x` branch for a production fix).

- **PR template:** what changed physically, which build it's for (if any), and any decisions added or changed. Short, and skippable for trivial PRs.
- **CI on every PR:** all checks for what changed, documentation outputs regenerated and committed, and the 2–3 image diff with a link to the full viewer.
- **Record checks:** decision headers are valid and links between decisions resolve; every new part has an MPN and a sourcing row; a change to `params/system.toml` re-runs every domain that reads it.
- **Decisions:** when a PR changes *why* the design is the way it is, it adds or updates a decision file (one per decision, with status and history). Claude does this as part of the change; the engineer reviews it with the rest of the PR.

## Releases

A cohesive build (the whole system or a whole subsystem, ordered and assembled) is a tag; a one-off part check is a bench note naming its commit. Versions are semver with stage pre-releases ([release-versioning.md](release-versioning.md)).

### What the release workflow guarantees

Before a tag publishes, the release workflow rebuilds everything from that commit and refuses if:

- any check fails or a fab package can't be built;
- the version marked on the hardware (board silkscreen, print file names, firmware version string) doesn't match the tag;
- a committed documentation output (BOM, board STEP) is stale for that commit;
- a part has no MPN or isn't in stock at the chosen distributors;
- the tag isn't on `main` or a `release/` branch.

Stage-specific rules can be added in `.github/release-rules.toml` (for example, from `dvt` on: no parts marked NRND or end-of-life). The template ships only the checks above; a project adds more if it wants them. Any rule can be waived for one release by a decision record that says why, and the release notes list every waiver.

### What a release contains

A GitHub Release (a pre-release for `-proto`, `-evt`, `-dvt`, `-pvt` builds): the fab packages for the vendors in `project.toml` (or asked for on the command line), BOMs and distributor uploads, a stock and price snapshot, schematic PDF, STEP files, print files, firmware, and notes listing the decisions added or changed and the PRs merged since the previous release, sorted in stage order by the tooling.

### Release status

`tools/status` (and a `/status` skill) answers the change and release questions, nothing more:

- the last release on each line (`main`, `release/1.x`) and what's merged since it (PRs and decisions);
- whether the next release would pass, and what's blocking it;
- open waivers.

A Claude Code session-start hook prints it, so Claude knows what's unreleased before changing anything.

### Production fixes

A fix to something already in production goes on its `release/N.x` branch as a PR, gets a patch or minor version, and is copied to `main` if it still applies. The status report flags fixes on a release branch that haven't been carried to `main`.

## What the template doesn't do

It doesn't impose phases, require requirements before design, or decide when a project is ready to build. Requirements, trade studies and bench notes are there to use, and Claude's skills help with them when asked, but they don't gate anything unless a project adds a rule for it.
