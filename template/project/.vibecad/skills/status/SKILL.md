---
name: status
description: Report where the project stands on change and release management - last release per line, what's merged since, whether the next release would pass, open waivers. Read-only: acting on it (tagging) is the release skill. Use at the start of a session, before cutting a release, or when asked "what's unreleased" or "can we tag".
---

# Status

Run `./vibecad status` (add `--for v1.0.0-evt.2` to check against a specific tag, `--json` to parse it). Where the agent has a session-start hook (claude and codex, see `.vibecad/docs/agents.md`) it already prints the brief form; otherwise run `./vibecad status --brief` first. Run the full one when the question is about a release.

It answers only these questions:

1. **Last release on each line** (`main`, `release/N.x`) and what has been merged since: PRs, direct commits, decisions added or changed.
2. **Would the next release pass?** It runs the checks that need no build and no network: stale outputs, decisions, KiCad vs params, board and printability rules, MPNs, the version mark on the board, the branch. It says what it did not check (ERC/DRC, fit, firmware build, fab packages, stock): `./vibecad release check <tag>` or the release workflow's dry run does all of them.
3. **Open waivers**: decisions that waive a release rule for a tag that doesn't exist yet.
4. **Fixes on a release branch that main does not have.**

Report the output in plain words: what is unreleased, what blocks the next tag, and the one next step that clears the biggest blocker. Do not turn status into a plan for the project: what to design or when to build is the engineer's call.

## Done when

- You ran `./vibecad status` and reported what is unreleased, what blocks the next tag and the one step that clears the biggest blocker.
- Nothing was changed.
