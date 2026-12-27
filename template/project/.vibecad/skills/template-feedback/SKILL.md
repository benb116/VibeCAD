---
name: template-feedback
description: Send feedback about the VibeCAD template itself (a bug in .vibecad/, a confusing skill, a missing feature, a bad default) as a GitHub issue on benb116/VibeCAD. Use when the engineer says the template or its tooling is wrong or could be better, or asks to report or file feedback upstream. Not for problems in this project's own design.
---

# Template feedback

Turns "the template got in my way" into an issue on the template repo, `benb116/VibeCAD`. Nothing is filed without the engineer's explicit OK on the exact text.

**Is it a template issue?** Template-owned files are `.vibecad/`, `vibecad`, `.github/`, the generated agent files (`.claude/`, `.agents/skills/`, `CLAUDE.md`, `.mcp.json`, `.codex/`, `.gemini/`), `docs/vendors/` and the generated scaffolding. A problem in the engineer's own design (parts, board, firmware, decisions) is not feedback; fix it here. If unsure, ask once.

**Gather context.**
1. Template version: `_commit` and `_src_path` from `.copier-answers.yml`. If the project is behind the newest tag (`gh api repos/benb116/VibeCAD/tags --jq '.[0].name'`), say so; the bug may already be fixed, and `.vibecad/docs/changelog.md` upstream may show it.
2. What happened: the command or skill used, the exact error (trimmed to the relevant lines), what the engineer expected instead. Ask for anything missing; do not guess.
3. Environment only if relevant: KiCad version (`kicad-cli --version`), whether it ran in CI or locally.
4. Check for a duplicate: `gh issue list -R benb116/VibeCAD --search "<keywords>" --state all --limit 10`. If one matches, offer to add a comment instead.

**Keep it private.** Write the issue so it makes sense without this project. Do not include secrets, API keys, tokens, distributor or account details, repository secrets, personal data, or project specifics (project name, part numbers, requirements, design content, file contents) unless the engineer agrees to that specific item. Replace with placeholders (`<project>`, `<MPN>`) or a minimal reproduction. Logs often contain paths, usernames and keys: scan and redact them. The issue is public if the template repo is.

**Draft.** Use the repo's issue forms (`bug`, `feature`, `feedback`) as the shape:
- Title: one line, specific.
- Template version (`_commit`), what happened, expected behaviour, steps to reproduce, relevant output.
- Label: `bug`, `enhancement` or `feedback` (the first two are standard; add `template-feedback`).

**Show and confirm.** Print the full title, labels and body, and list anything redacted. Ask: "File this on benb116/VibeCAD?" Edit on request. Only an explicit yes files it; a yes to an earlier draft does not cover a changed one.

**File.**
1. Write the body to a temp file outside the repo, then:
   `gh issue create -R benb116/VibeCAD --title "<title>" --body-file <file> --label template-feedback --label <bug|enhancement|feedback>`
   If a label is refused (no triage rights or missing label), retry without it.
2. If `gh` is missing, not signed in, or the call fails: give the engineer a prefilled link instead and let them open it. Build it with URL-encoding (`python3 -c 'import urllib.parse,sys;print(urllib.parse.quote(sys.stdin.read()))'`):
   `https://github.com/benb116/VibeCAD/issues/new?title=<enc>&labels=template-feedback&body=<enc>`
   Keep it under about 6000 characters; if longer, trim the output and say it was trimmed, or offer the body for pasting.
3. Report the issue URL (or the link). Do not fix `.vibecad/` in the project to work around the bug without saying so; local patches are overwritten by the next `copier update`.

**Afterwards.** Offer a local workaround if one exists, and note it in the PR and in `docs/next-steps.md` (not a decision record) so it can be removed once the template fixes it.

## Done when

- The issue URL (or the prefilled link) is in front of the engineer.
- The local workaround, if any, is noted in the PR and `docs/next-steps.md` so it can be removed.
