# Working with different coding agents

The project works with Claude Code, Codex, and other agents that read `AGENTS.md` or Agent Skills. There is one canonical copy of everything; the agent-specific files are thin and generated, so they cannot drift.

| What | Canonical (edit this) | Agent-specific (generated, never hand-edit) |
| --- | --- | --- |
| Project instructions | `AGENTS.md` | `CLAUDE.md` is one line, `@AGENTS.md`, because Claude Code reads `CLAUDE.md` first. `.gemini/settings.json` makes Gemini CLI read `AGENTS.md`. |
| Skills (`SKILL.md`) | `.agents/skills/<name>/` | `.claude/skills/` is a copy, because Claude Code does not read `.agents/skills/`. |
| Supplier MCP servers | `sourcing.mcp` in `project.toml` | `.mcp.json` (Claude Code, Cursor) and `.codex/config.toml` (Codex) |
| Session-start status | `tools/status --brief` | hook in `.claude/settings.json` and in `.codex/config.toml` |

After changing `AGENTS.md` nothing else is needed. After changing a skill or `sourcing.mcp`, run `tools/build agents`; `tools/build check agents` (part of `tools/build check` and CI) fails if a generated file is out of step. Copies and generated files, not symlinks: Copier does not preserve symlinks and Git on Windows often checks them out as plain text files.

## What each agent picks up

| Agent | Instructions | Skills | MCP servers | Session-start status |
| --- | --- | --- | --- | --- |
| Claude Code | `CLAUDE.md` importing `AGENTS.md` | `.claude/skills/` | `.mcp.json` | hook |
| Codex | `AGENTS.md` | `.agents/skills/` | `.codex/config.toml` | hook (needs a trusted project) |
| Gemini CLI | `AGENTS.md` through `.gemini/settings.json` | not wired up | not wired up | not wired up |
| Cursor, Copilot, OpenCode, others | `AGENTS.md` | most read `.agents/skills/` or `.claude/skills/` | Cursor reads `.mcp.json`; others need their own file | none |

Gaps: an agent without a hook relies on the line in `AGENTS.md` telling it to run `tools/status --brief`. Codex only loads project `.codex/` files in a project you have marked trusted. Codex has no `${VAR}` expansion, so keyed MCP servers forward the variable names (`env_vars`); export the keys in the shell that starts Codex. Agent conventions change quickly: if one stops picking something up, check its docs, and send template feedback.

To support another agent, add its file to `vibecad/agents.py` (generate it from the same sources and add it to the check) rather than writing a second copy by hand.
