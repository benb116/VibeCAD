---
name: template-update
description: Pull a newer VibeCAD template version into this project with `copier update` - read the changelog, run the update on a branch, resolve conflicts, regenerate outputs, verify CI, open the PR. Use when the engineer asks to update the template, or status shows the project is behind.
---

# Template update

Human version, with the reasoning: `.vibecad/docs/update.md`. This is the procedure.

**Before you start.** The `Template update` workflow may already have opened a PR on branch `template-update` (conflicts as markers, draft). If so, check that branch out and resolve it instead of starting a new one.
1. Working tree clean, on `main`, up to date. No other PR in flight that touches the same files if you can avoid it (finish or merge it first).
2. Read `.copier-answers.yml`: `_commit` is the template version the project is on, `_src_path` where it comes from. Find the newest tag (`git ls-remote --tags <_src_path>`, or `gh api repos/benb116/VibeCAD/tags` for a GitHub source). Propose it; the engineer may pin an older one.
3. Read `.vibecad/docs/changelog.md` from the new version (`gh api repos/<owner>/<repo>/contents/template/project/.vibecad/docs/changelog.md?ref=<tag>`; before v0.2.0 the file was `docs/template/changelog.md`, or after the update, the file itself) for every entry between `_commit` and the target. Tell the engineer in a few lines what changes and what needs a decision (a new answer, a renamed file, a bumped KiCad or tool version).

**Look for workarounds the new version replaces.** A project that was started on an older template often keeps a hand-made version of something the template can do now (DreideLED's mechanical checks "until the template can run them" in `src/mechanical/checks/`, when `[[checks.project]]` in `project.toml` runs them). For each new capability in the changelog entries you read (a new check, config key, command or hook), search the project for what it could replace: `docs/decisions/` and `docs/next-steps.md` for "until the template", "workaround", "for now" and the capability's name, plus scripts under `src/*/checks/` and `tools/`. List what you find in the PR body (what, where, which entry replaces it) and propose adopting it as a separate commit after the update; do not delete the project's script or change a decision without the engineer's yes, and use `decision-record` if a decision's wording changes.

**Project from before v0.2.0** (has top-level `electrical/`, `tools/build`, no `src/`): the update also moves the layout, which `copier update` cannot do for your files. Run the migration script first, as `.vibecad/docs/update.md` ("Updating a project made before v0.2.0") says, commit it, then continue below.

**Run it.**
1. `git switch -c template-update-<version>`.
2. `copier update --skip-answered --trust --defaults --vcs-ref <tag>`. `--skip-answered` (`-A`) keeps every saved answer in `.copier-answers.yml` that is still valid and does not ask it again; `--defaults` stops Copier from prompting (you have no terminal), so what it would still ask takes the template's default: a new question, or a saved answer the new template no longer accepts (a choice was removed or renamed; Copier drops it, it is not kept). Use `--pretend` first if the engineer wants a dry run.
3. `python3 .vibecad/answers_diff.py` lists exactly those: **changed** (a saved answer replaced), **added** (new question), **removed**. Show them to the engineer, with the template's default for each, and ask only about those. If one should be different, `git restore . && git clean -fd` (back to the clean branch) and run step 2 again with `-d question=value` for each (several `-d` are fine). Never answer them by editing `.copier-answers.yml`. If the engineer is at a terminal, `copier update --skip-answered --trust --vcs-ref <tag>` (no `--defaults`) asks the same questions, and only those, interactively. Nothing in the list: the update asked nothing.

**Resolve conflicts.** Conflicts are inline markers (`<<<<<<<` / `>>>>>>>`) in files both sides changed; `git status` shows them as `UU`. Find them with `grep -rln '^<<<<<<<' . --exclude-dir=.git`.
- Files the engineer owns (`project.toml`, `src/system.toml`, `docs/requirements.md`, `docs/architecture.md`, `docs/decisions/*`, `docs/waivers.toml`, the KiCad files, `src/mechanical/`, `src/firmware/`): keep their content, take only new keys, sections or headings from the template. Never drop their values.
- Files the template owns (`.vibecad/`, `vibecad`, `.github/`, `docs/vendors/`; `.claude/`, `.agents/skills/`, `CLAUDE.md`, `.mcp.json`, `.codex/`, `.gemini/` are generated, so take either side and run `./vibecad agents`): take the template's version, then re-apply a project change only if it was deliberate (look at `git log -p` for that file; if a comment, the commit message or a decision record explains it, keep it, otherwise ask).
- `AGENTS.md` and `.vibecad/docs/update.md`: take the template's wording, keep project-specific lines. `CLAUDE.md` must end up as just the `@AGENTS.md` import; if the project's old `CLAUDE.md` had its own lines (a conflict here), move them into `AGENTS.md`.
- Generated files (`src/*/generated/`): do not merge by hand. Take either side; the bot or `./vibecad docs` rewrites them.
- Deleted-by-template files that the project edited: keep the file and say so in the PR, or delete it if the changelog says it moved.
When unsure which side wins, ask the engineer one question with the two versions side by side. Do not guess on anything in a decision record or a requirement.

**Check locally.**
1. `grep -rn '^<<<<<<<\|^>>>>>>>' . --exclude-dir=.git` finds nothing.
2. `./vibecad agents` (regenerates the skill copies and agent files of the chosen harnesses), then `./vibecad check` (and `./vibecad docs` to regenerate `src/*/generated/` yourself if the tools it needs are installed, which `.vibecad/doctor` shows; otherwise CI's bot does it). If a check now fails because the template got stricter, fix the project or, for ERC/DRC findings only, accept in `src/electrical/checks.toml` with a reason. If it fails because of the template, say so; do not patch `.vibecad/` here (that is fixed upstream).
3. If `.vibecad/requirements*.txt` or the KiCad version in `.vibecad/vibecad/env.py` changed, a decision-less pin bump is fine; note it in the PR.

**Commit and PR.**
1. One commit: `Update template v<old> -> v<new>`; conflict resolutions explained in the body.
2. PR title the same. Body: the changelog entries, conflicts and how you resolved each, answers changed or added (the `answers_diff.py` output), anything the engineer must do by hand (new secrets, new branch-protection check names).
3. Do not hand-edit `src/*/generated/` in the PR.

**Verify CI.** The Build workflow's bot pushes a `Regenerate outputs for <sha>` commit to the PR branch. It is pushed with the workflow token, which starts no run, so the original run checks that tree and posts the `checks` status on the bot commit itself. So:
- Expect a bot commit after the first run and no further run for it. `checks` appears on it when the original run finishes.
- The PR is ready when `checks` is green on the **head** commit (the bot's). If it is absent or red, open the first run, read the log, fix the cause on the branch.
- Do not push empty commits or close and reopen the PR to retrigger.
- Pull the bot commit (`git pull --rebase`) before pushing anything else to the branch.
Then tell the engineer: result, what needs approval or a decision, link to the PR. Merging is theirs.

**Afterwards.** Delete the branch once merged. If the update showed a template bug or a confusing conflict, tell the engineer so it can go upstream; this skill and the guide may need a line.

## Done when

- No conflict markers are left (`grep -rn '^<<<<<<<' . --exclude-dir=.git` finds nothing).
- `./vibecad agents` and `./vibecad check` pass.
- The PR body has the changelog entries, the conflicts and how each was resolved, the `answers_diff.py` output and the workarounds the new version could replace; `checks` is green on the head commit.
