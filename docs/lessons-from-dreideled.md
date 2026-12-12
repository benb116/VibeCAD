# Lessons from DreideLED

[DreideLED](https://github.com/benb116/DreideLED) (a 2 cm LED dreidel: ATtiny1616 + LSM303AGR on a 16 mm board, build123d shell, plain-C firmware) was the first project run this way. Ben's note: an early learning experience, not the target. This lists what to keep and what to change.

## Keep

- **Decision log with rejected options** (D1–D39). Each entry names the choice, the reason and what was rejected, so neither a person nor Claude re-proposes something already ruled out. (The format changes: see below.)
- **Docs describe the current plan only**, updated in place. A README status table and `next-steps.md` say where things stand.
- **Requirements with IDs** (R1–R9), referenced from decisions.
- **Source vs generated, written down per domain:** KiCad files are the source for the board; build123d scripts are the source for the shell. Never hand-edit an export.
- **Hand-written records checked against source:** `check_bom.py` fails CI when `bom.md` disagrees with the schematic's MPNs; `distributor_boms.py --check` keeps DigiKey/Mouser uploads in sync. The reasons stay human-written, the facts can't drift.
- **ERC/DRC with an explicit accepted-findings list**, so new violations fail CI and known ones are documented.
- **Mechanical checks in code:** fit against the real board STEP, minimum wall thickness, "falls onto a face".
- **Board STEP from KiCad feeds the mechanical build:** the clearest example of cross-domain linking.
- **Revision tags and releases** (D28): `revA` new PCB, `revA.1` same PCB; the release workflow refuses to publish if the board text, schematic title block, mechanical `REV` and firmware version disagree. The release notes list decisions since the last tag.
- **Firmware embeds `git describe`**, readable from a board on the bench.
- **Host-testable firmware core** with hardware-specific code kept out of the portable modules.
- **Before/after images in PRs** that change a physical object.

## Change

- **One-shot KiCad generators** (`gen_sch.py`, `build_pcb.py`) became traps once the files were edited by hand. Treat the KiCad files as source from the start.
- **Bot commits of generated files** (D25 → D38 → D39) took three decisions and a noise filter (`only_noise.py`) to get right. The final design works; package it as one reusable, tested action, and limit it to documentation outputs.
- **Every PR rebuilt the fab outputs** (Gerbers, drill, print files) even though they only matter when ordering. Build them locally, on demand or at release instead.
- **One long decisions list plus an archive** made it hard to follow how a single decision changed over time. Use one file per decision with a status and history.
- **Revision letters were tied to the PCB** and had no notion of stage. See [release-versioning.md](release-versioning.md).
- **Hard-coded names and paths in CI** (`dreidel.kicad_pcb`, `rev A` text, fab profile for JLC) make the workflows hard to reuse. Drive them from project config.
- **Parameters lived in `mechanical/params.py`**, so only Python could read them and the board dimensions were duplicated there by hand. Move cross-domain values to a neutral file and check KiCad against it.
- **CLAUDE.md (now AGENTS.md) grew long** and mixed setup, constraints and history. Keep it short and point to overview docs.
- **Before/after PR images were made by hand** (committed, linked by SHA, then deleted). Automate with a diff bot.
- **Machine-specific setup** (KiCad paths on macOS, a Homebrew Python venv symlink) belongs in a dev container or a setup script, not in the docs.
- **Requirements weren't linked to checks.** Add a "verified by" column and a traceability report.
- **Sourcing was snapshotted by hand** (stock notes in `bom.md`). Refresh stock and price from distributor APIs in CI and at release time.
