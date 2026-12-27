---
name: release
description: Cut a release (a tagged build) - choose the version, run the release guarantees, fix or waive what blocks, tag, verify the package, write order notes. Use when the engineer wants to tag or publish a build; for what is unreleased use status, for building and sending the order files use fab-handoff.
---

# Release

A release is a tag on a cohesive build (the whole system or a whole subsystem you would order, assemble and test). A one-off check ("printed this bracket to test the fit") is not a release: write a bench note in `docs/bench/` that names the commit.

**Version.** Semver with stage suffixes: `v1.0.0-proto.2`, `-evt.N`, `-dvt.N`, `-pvt.N`, then `v1.0.0`. Major: form, fit or function changed (not interchangeable); minor: an interchangeable improvement; patch: a production fix with no visible change. Run `./vibecad status` for the last tag on this line. A production fix goes on `release/N.x` as a PR, then gets a patch or minor tag. The engineer picks the stage and number; propose the next one and say why. `./vibecad release-next [--stage proto|evt|dvt|pvt|release] [--bump patch|minor|major]` applies these rules to the existing tags (same stage: next build; later stage: `.1`; a new version after a release: minor on `main`, patch on `release/N.x`, `proto` first unless it is a patch) and lists what is unreleased; it needs no installed tools. The Release workflow's manual run asks the same questions.

**Steps.**
1. `./vibecad status --for <tag>`: what is unreleased and what blocks it. Decisions touched since the last tag should be accepted, not `proposed`.
2. The hardware must carry the version: a silkscreen text on `F.SilkS`/`B.SilkS` reading the short form (`1.0 EVT2`, `1.0 PROTO1`), or `${REVISION}` with the title block revision set to it. Change it in a PR, merge, then tag. The firmware version string is set from the tag by the release build.
3. `./vibecad release check <tag>` (needs KiCad: `.vibecad/doctor` says whether it is found, or run it in CI; `--offline` skips the stock lookup, never for a real release). It refuses when: the tag isn't valid or isn't on `main`/`release/N.x` (`tag`, `branch`); a check fails (`checks`, every built-in and project check); a requirement fails (`requirements`, from `evt`); a fab package can't be built (`fab`) or a distributor BOM upload is malformed (`bom-upload`); the version mark is wrong (`marking`); a committed output is stale (`stale-outputs`); a part has no MPN (`mpn`) or isn't in stock (`stock`); plus any rule of `.github/release-rules.toml` that applies from this stage.
4. Fix what it reports. Fix the cause (set the MPN, rebuild outputs, pick an in-stock part) rather than waive. If the engineer decides to release anyway, add an entry to `docs/waivers.toml` (`[[waiver]]` with `release = "<tag>"`, `rules = ["stock"]` and a `reason`); it applies to that tag only and the release notes list it. A waiver is not a decision record. Never waive for the engineer.
5. Tag the merged commit on `main` and push the tag (`git tag v1.0.0-proto.2 && git push origin v1.0.0-proto.2`). The Release workflow reruns the guarantees, builds the package and publishes a GitHub Release (a pre-release for stage builds). Or run the workflow by hand (Actions > Release > Run workflow): choose `stage` and `bump` (both default to auto), leave `publish` off first. That rehearsal prints the tag it would create and what is unreleased in the run summary and runs the guarantees; run it again with `publish` on to create the tag on that branch's head and publish. Type `tag` only to override the computed one.
6. Verify the release: assets are `<project>-<tag>-*` (fab zips, BOM uploads, stock snapshot, STEP and print files, firmware, changelog); the notes list the decisions and PRs since the previous tag in stage order, and any waivers. Open each fab package's `MANIFEST.json` and confirm the commit.
7. Order notes (the `fab-handoff` skill has the full procedure): `./vibecad quote --for <package> --qty <N>` prints the order details, files and checklist; for each fab package, what to upload where (`upload` line in its MANIFEST.json), the quantity and options the engineer chose, and any warnings the build printed. Claude does not buy: the engineer uploads and orders. When the engineer says they ordered, add a row to `docs/orders/index.csv` (with `release` set to the tag) and save what was ordered as its own file in `docs/orders/` (a fab package's BOM upload works as is).

The built-in rule ids, and what can be done with each (this table is the one place that says):

| Rule | Waivable (`docs/waivers.toml`) | Scopable (`[builtin.<id>] from = "<stage>"`) |
| --- | --- | --- |
| `tag`, `branch` | yes | no (a tag that is not a version has no stage) |
| `checks`, `fab`, `bom-upload`, `marking`, `stale-outputs`, `mpn`, `stock` | yes | yes |
| a project rule from `.github/release-rules.toml` | yes, by its `id` | its own `from` |

Stage-specific rules are the project's own, in `.github/release-rules.toml` (the template ships defaults: no NRND/EOL parts from `dvt`, stock margin from `pvt`). Read it before proposing a stage, since it says what that stage will refuse. Change it only when the engineer asks, in a PR whose description says why, with a comment beside the rule; `./vibecad check release-rules` validates it. A rule defined there is waived like a built-in one, by its id.

## Done when

- `./vibecad release check <tag>` passes, or each remaining failure is waived in `docs/waivers.toml`.
- The tag and the order notes are in front of the engineer; tagging and publishing are theirs to confirm.
