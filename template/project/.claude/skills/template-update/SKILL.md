---
name: template-update
description: Pull a newer VibeCAD template version into this project with `copier update` - read the changelog, run the update on a branch, resolve conflicts, regenerate outputs, verify CI, open the PR. Use when the engineer asks to update the template, or status shows the project is behind.
---

# Template update

Human version, with the reasoning: `docs/template/update.md`. This is the procedure.

**Before you start.** The `Template update` workflow may already have opened a PR on branch `template-update` (conflicts as markers, draft). If so, check that branch out and resolve it instead of starting a new one.
1. Working tree clean, on `main`, up to date. No other PR in flight that touches the same files if you can avoid it (finish or merge it first).
2. Read `.copier-answers.yml`: `_commit` is the template version the project is on, `_src_path` where it comes from. Find the newest tag (`git ls-remote --tags <_src_path>`, or `gh api repos/benb116/VibeCAD/tags` for a GitHub source). Propose it; the engineer may pin an older one.
3. Read `docs/template/changelog.md` from the new version (`gh api repos/<owner>/<repo>/contents/template/project/docs/template/changelog.md?ref=<tag>`, or after the update, the file itself) for every entry between `_commit` and the target. Tell the engineer in a few lines what changes and what needs a decision (a new answer, a renamed file, a bumped dev image).

**Run it.**
1. `git switch -c template-update-<version>`.
2. `copier update --defaults --vcs-ref <tag>` (`--defaults` keeps every existing answer without asking). To change an answer at the same time: `-d dev_image=<new pin>` or answer the prompts by leaving off `--defaults`. Use `--pretend` first if the engineer wants a dry run.
3. Do not edit `.copier-answers.yml` by hand; Copier owns it.

**Resolve conflicts.** Conflicts are inline markers (`<<<<<<<` / `>>>>>>>`) in files both sides changed; `git status` shows them as `UU`. Find them with `grep -rln '^<<<<<<<' . --exclude-dir=.git`.
- Files the engineer owns (`project.toml`, `params/system.toml`, `docs/requirements.md`, `docs/overview/*`, `docs/decisions/*`, the KiCad files, `mechanical/`, `firmware/`): keep their content, take only new keys, sections or headings from the template. Never drop their values.
- Files the template owns (`tools/`, `.github/`, `.agents/skills/`, `docs/vendors/`; `.claude/skills/`, `.mcp.json`, `.codex/`, `.gemini/` are generated, so take either side and run `tools/build agents`): take the template's version, then re-apply a project change only if it was deliberate (look at `git log -p` for that file; if a decision record explains it, keep it, otherwise ask).
- `AGENTS.md` and `docs/template/update.md`: take the template's wording, keep project-specific lines. `CLAUDE.md` must end up as just the `@AGENTS.md` import; if the project's old `CLAUDE.md` had its own lines (a conflict here), move them into `AGENTS.md`.
- Generated files (`generated/`): do not merge by hand. Take either side; the bot or `tools/build docs` rewrites them.
- Deleted-by-template files that the project edited: keep the file and say so in the PR, or delete it if the changelog says it moved.
When unsure which side wins, ask the engineer one question with the two versions side by side. Do not guess on anything in a decision record or a requirement.

**Check locally.**
1. `grep -rn '^<<<<<<<\|^>>>>>>>' . --exclude-dir=.git` finds nothing.
2. `tools/build agents` (regenerates `.claude/skills/`, `.mcp.json` and the other agent files), then `tools/build check` (and `tools/build docs` to regenerate `generated/` yourself if the dev image is available; otherwise CI's bot does it). If a check now fails because the template got stricter, fix the project or, for ERC/DRC findings only, accept in `electrical/checks.toml` with a reason. If it fails because of the template, say so; do not patch `tools/` here (that is fixed upstream).
3. If `dev_image` changed, a decision-less pin bump is fine; note it in the PR.

**Commit and PR.**
1. One commit: `Update template v<old> -> v<new>`; conflict resolutions explained in the body.
2. PR title the same. Body: the changelog entries, conflicts and how you resolved each, answers changed, anything the engineer must do by hand (new secrets, new branch-protection check names).
3. Do not hand-edit `generated/` in the PR.

**Verify CI.** The Build workflow's bot pushes a `Regenerate outputs for <sha>` commit to the PR branch. Pushes made with the workflow token do not start a normal run: GitHub holds the run for approval, and the `checks` status on the bot commit is posted by the original run instead. So:
- Expect a bot commit after the first run, and a pending "approve and run" prompt on the Actions tab. That is normal; do not approve it just to make the status appear unless `checks` is missing from the bot commit.
- The PR is ready when `checks` is green on the **head** commit (the bot's). If it is absent or red, open the first run, read the log, fix the cause on the branch.
- Do not push empty commits or close and reopen the PR to retrigger.
- Pull the bot commit (`git pull --rebase`) before pushing anything else to the branch.
Then tell the engineer: result, what needs approval or a decision, link to the PR. Merging is theirs.

**Afterwards.** Delete the branch once merged. If the update showed a template bug or a confusing conflict, tell the engineer so it can go upstream; this skill and the guide may need a line.
