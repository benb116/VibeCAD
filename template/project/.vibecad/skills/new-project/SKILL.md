---
name: new-project
description: Kick off a VibeCAD project. Use right after `copier copy`, or when requirements.md is still the template stub. Elicits requirements, fills params and the architecture and discipline docs, and writes the first decisions.
---

# New project kickoff

1. Read `project.toml`, `docs/requirements.md`, `docs/next-steps.md`, `src/system.toml`, and `docs/concept.md` if it exists (written by the `concept-brainstorm` skill). Do not guess what the project is from the repository or project name. If there is no concept brief and the engineer cannot say in a sentence or two what to build, or is not sure it is worth building, suggest running `concept-brainstorm` first instead of asking the questions below.
2. **Ask three things first, in one message** (the engineer can answer in a sentence each):
   - **What do you want to design and build?** In their words, however rough. If `docs/concept.md` exists, offer its one-line concept and ask only whether it is still right. Save it as `[project] description` in `project.toml` and as the README's one-line description and the "About" paragraph.
   - **How self-directed or guided do you want this to be?** `guided` (you explain options and ask before each design decision), `balanced` (you decide the small things, ask on the big ones), or `autonomous` (you decide and report after). Save as `[workflow] autonomy`.
   - **When should I commit?** `ask` (never, unless told; the default), `checkpoints` (at milestones you agree on) or `auto`. Save as `[workflow] commits`. Whatever the setting, never push to `main` or merge without being asked.
3. **Ask what they have to work with.** Make the question concrete: 3D printer (FDM/SLA, bed size), soldering iron, hot air, hot plate or reflow oven, stencil, magnification, multimeter, bench supply, scope, calipers, CNC, laser cutter, lathe or mill, hand tools, anything else. Save it in `[workshop]` (`other` takes free text). What is missing shapes the design (no hot plate: hand-solderable packages; no printer: outsource prints or choose another process), so say so when it does.
4. **Confirm what the project needs.** From the description, propose which of mechanical parts, a custom circuit board and firmware it involves, and confirm. A new project has no board (`[electrical] tool = "none"`, no `src/electrical/`), as it has no parts or firmware until they are needed. If the design needs one, ask the board house if it matters, then run `./vibecad add-board [--house pcbway]` (adds the blank KiCad project and sets `tool = "kicad"`); do it when the design calls for it, not before, so there is no empty placeholder board, and a board can be added at any later point in the same way. Likewise skip firmware (`[firmware] toolchain = "none"`) when there is none.
5. **Then brainstorm briefly and elicit requirements.** Ask only what you cannot reasonably infer (and what `docs/concept.md` does not already answer; its *unknown* constraints are the questions): what it must do, size, power, how it is used, budget (`sourcing.cost_target_usd`), quantity. Prefer proposing a concrete list and asking what to change. Pace the questions to `autonomy`.
6. **Choices from `copier copy` are starting points.** That includes the coding agents (`[agents] harnesses`): if the engineer uses one that was not selected, add it and run `./vibecad agents`. Print service, distributors and firmware toolchain are single picks in the questionnaire (the board house is chosen when the board is added), but the engineer can change any of them in `project.toml` at any time (and list several in `[fab] packages`). Tell them so, and offer alternatives if their description or workshop suggests one.
7. Write `docs/requirements.md` as a table: `R1..Rn`, one testable sentence each, and a "Verified by" column naming a check (`fit`, `kicad-params`, `firmware host test`, ...) or `manual` with the bench note that will hold the evidence.
8. Write the first decisions for choices already made (architecture, main parts families, board form factor, enclosure approach, firmware platform). Follow the `decision-record` skill. Keep rejected options.
9. Fill `docs/architecture.md` (block diagram in text or mermaid, how subsystems meet, the frame of reference) and the short description at the top of each `src/<discipline>/README.md` you use (mechanical, electrical, firmware); delete the ones for disciplines the project does not have.
10. Put cross-domain values you now know (board size, mounting holes, connector positions, pins) in `src/system.toml` with units in the key names. Update the board outline to match: with `[board] outline_source = "mechanical"` (the default) run `./vibecad board-sync` and do not redraw it in KiCad; edit KiCad only if `outline_source = "kicad"`. Then run `./vibecad check`.
11. Update the README (About paragraph, status line, and the hero image: once an assembly render exists in `src/mechanical/generated/`, replace the placeholder comment with a markdown image line pointing at it; CI keeps that path current) and `docs/next-steps.md`. The README is for a human arriving at the repository: what the project is and how to start; rules for agents go in `AGENTS.md`, not here.
12. **Walk the engineer through the one-time GitHub setup** (repository maintainer; skip what they have done), since it is no longer in the README:
    1. Push the repo to GitHub (`git init`, commit, `gh repo create` or push to an empty repo).
    2. **Pages** (PR viewer and visual diff): Settings > Pages > deploy from branch `gh-pages` (the branch appears after the first Build run on `main`). Pages sites are public even for private repos unless the organisation has private Pages.
    3. **Actions permissions:** Settings > Actions > General > Workflow permissions: read and write, and allow Actions to create pull requests. Releases, the bot's "Regenerate outputs" commit and the weekly Template update PR need it (the "create pull requests" box is required for that PR).
    4. **Secrets** (only if they use distributors): `DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET`, `MOUSER_API_KEY`, `NEXAR_CLIENT_ID`, `NEXAR_CLIENT_SECRET` (Octopart), as repository secrets. Without them the release stock rule fails because parts cannot be checked. See `docs/vendors/sourcing.md`.
    5. **Optional, `BOT_TOKEN`:** a fine-grained PAT (Contents: read/write on this repo) saved as the secret `BOT_TOKEN`, or a GitHub App (`BOT_APP_ID` variable, `BOT_APP_PRIVATE_KEY` secret), so the weekly **Template update** PR starts CI. Required if an update changes `.github/workflows/`; without it everything else still works. See `.vibecad/docs/update.md`.
    6. **Branch protection** (optional): require the `checks` status on `main`.
13. Run `./vibecad decisions` and `./vibecad check`, and summarise what you wrote and what is still open. Commit only as `[workflow] commits` allows (by default, offer and wait).

Do not pick vendors that contradict `project.toml`. If a choice there is wrong, propose changing it with a decision record.

## Done when

- `./vibecad decisions` and `./vibecad check` pass.
- `docs/requirements.md`, `docs/architecture.md`, the discipline READMEs and `docs/next-steps.md` are filled in, not stubs.
- You summarised what is written and what is still open.
