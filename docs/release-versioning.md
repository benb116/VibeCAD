# Releases and versioning: options

How a hardware project names, tracks and releases what it builds. **Decided (maintainer, 2026-12-11): option C**, semver with stage pre-releases, as set out in the [decision](#decision) at the end. The options are kept for the reasoning.

## What the scheme has to handle

- **Prototypes are frequent and cheap(ish); production releases are rare and expensive.** A hobbyist may only ever build prototypes. A startup will build a handful of prototypes, then EVT, DVT and PVT builds, then production, then production changes.
- **Several things are live at once.** Production of v1 continues (with small fixes) while v2 is in EVT, and a DVT build of v2 may be on the bench while its successor prototype is being designed.
- **Every physical object needs an identity** that traces back to one commit: printed on the board, in the print file names, in the firmware's version string.
- **Interchangeability matters.** Classic hardware practice: if a change breaks form, fit or function (an old part no longer fits, or the old firmware doesn't run on the new board), it's a new part number or major version, not a revision.
- **Firmware ships to boards already built**, so it releases more often and has to say which boards it supports.
- **Git tags are cheap and global; branches are expensive** to keep in sync, especially with CAD files that don't merge well.

## The stages, briefly

| Stage | Question it answers | Typical quantity | What changes after |
| --- | --- | --- | --- |
| Prototype (proto) | Does the idea work at all? | 1–10 | Anything |
| EVT (engineering validation) | Does the design meet its requirements? | 10–50 | Design fixes |
| DVT (design validation) | Does it pass validation, reliability and certification, built with production-intent parts and processes? | 50–500 | Small fixes only |
| PVT (production validation) | Can the factory build it at rate and yield? | Hundreds+ | Process, not design |
| Production (MP) | Ship it | Ongoing | Controlled changes (ECOs) |

For a hobbyist, "proto" and "release" are usually enough. The scheme should let a project use only the stages it needs.

## Option A: revision letters (the prototype project)

`revA`, `revB`, ... for a new PCB; `revA.1`, `revA.2`, ... for the same PCB with other changes.

- **For:** short, printable on a tiny board, familiar from hardware practice.
- **Against:** tied to the PCB, so a mechanical-only product doesn't fit; no notion of stage; no distinction between a prototype and a released build; doesn't say if a change is interchangeable.

## Option B: A semver mapping

`MAJOR.MINOR.PATCH` where major is a full new production release, minor is a change to part of production, and patch is a prototype revision.

- **For:** one familiar number; production versions stand out.
- **Against:** prototypes of the *next* major version have nowhere obvious to go. If v1.2.0 is in production and you're prototyping v2, is the prototype 1.2.1 (looks like a fix to v1) or 2.0.1 (sorts after v2.0.0, which doesn't exist yet)? Patch also usually means "the smallest compatible change", which a new prototype rarely is.

## Option C: semver with pre-release tags for stages

Released versions are plain semver; everything built before a release is a pre-release of the version it's heading towards:

```
v1.0.0-proto.1   v1.0.0-proto.2   v1.0.0-evt.1   v1.0.0-evt.2   v1.0.0-dvt.1   v1.0.0-pvt.1   v1.0.0
v1.1.0-proto.1   v1.1.0                                   (an interchangeable improvement)
v1.0.1                                                    (a production fix: alternate part, firmware, docs)
v2.0.0-proto.1 ...                                        (not interchangeable with v1)
```

- **Major:** form, fit or function changes; not interchangeable with the previous major.
- **Minor:** an improvement that stays interchangeable.
- **Patch:** a production fix with no visible change (alternate part, firmware fix, document change).
- **Pre-release suffix:** the stage and build number of everything built before that version is released. Hobbyists use only `-proto.N`.

- **For:** prototypes and releases are tracked separately but on one line; everything sorts by the version it's heading towards; tools that understand semver (GitHub releases, Dependabot, package managers) handle pre-releases already; the stage is in the name.
- **Against:** long for printing on a board (print a short form: `1.0 EVT2`); semver sorts pre-release labels alphabetically, so `dvt` < `evt` < `proto` < `pvt`. The release tooling has to order stages itself, or number them (`-1proto.2`, `-2evt.1`), which is ugly.

## Option D: two separate identifiers (build IDs and product versions)

Prototype and validation builds get their own sequence that never resets: `P1`, `P2`, `EVT1`, `EVT2`, `DVT1`, ... Product versions are semver and only exist for production releases. A production release points at the build it came from (`v1.0.0` = `PVT2`).

- **For:** matches how hardware teams talk ("the EVT2 boards"); short and printable; prototype history is separate from release history, which is what the maintainer asked about.
- **Against:** two names for one thing once in production; prototype IDs don't say which product version they're heading towards, which gets confusing when v1 production fixes and v2 prototypes run in parallel (`P7` could be either). Fixable with a prefix (`v2-P3`), at which point it's close to option C.

## Branches vs tags for stages

The maintainer's question: a branch per stage, with versions and tags following them?

A branch per *stage* (`proto`, `evt`, `dvt`) is awkward: the same design moves through the stages, so work would be merged from branch to branch, and CAD files merge badly. What usually works, in software and hardware alike:

- **`main` is the design moving forward** (the next version's prototypes).
- **A release branch per production line** (`release/1.x`), cut when a version is frozen for validation (at DVT, say). Production fixes go there (`v1.0.1`, `v1.1.0`) and are copied to `main` if they still apply. It's deleted or left alone once that line is end of life.
- **Tags mark every build that was ordered**, on whichever branch it came from. The stage is in the tag (option C) or the release notes.

So several stages run at once (v1 production on `release/1.x`, v2 EVT on `main`) with only one extra branch per production line, and a hobbyist never needs one.

Consequence for the template: `stage` doesn't belong in `project.toml`. It's a property of each tagged build.

## What gets released

Same for every build, whatever the scheme: a GitHub Release with the fab packages for the chosen vendors, BOMs, a stock and price snapshot, STEP and drawings, firmware, and notes listing the decisions since the last build. Prototype builds are GitHub pre-releases; production versions are full releases. What the release workflow checks before publishing is in [change-and-release.md](change-and-release.md).

## Firmware

Firmware has its own semver tags (`fw-v1.4.0`) in the same repo and declares which hardware versions it supports (`hardware = ">=1.0.0-evt.1, <2.0.0"`), checked in CI against the pin-map parameters. Firmware shipped in a hardware build is recorded in that build's release. Small projects can ignore this and ship firmware only with hardware builds.

## Decision

**Option C** (semver with stage pre-releases), with `main` plus one release branch per production line.

- **Major** = form, fit or function changes (not interchangeable); **minor** = interchangeable improvement; **patch** = production fix with no visible change. Builds before a release are pre-releases of the version they lead to: `-proto.N`, `-evt.N`, `-dvt.N`, `-pvt.N`.
- **Stage order is handled by tooling**, not by renaming labels: the release workflow, the changelog and the status report sort `proto < evt < dvt < pvt < release` themselves.
- **Cohesive prototypes get tags.** A build of the whole system (or a whole subsystem) that you'd order, assemble and test is tagged and released. A one-off check ("printed this bracket to test the fit") isn't: it gets a bench note in `docs/bench/` that names the commit it came from.
- The hardware carries a short form (`1.0 EVT2`); the release workflow checks it matches the tag.
