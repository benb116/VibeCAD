# Working with different coding agents

You choose the agents you use when the project is created (`agent_harnesses`), and the choice is kept in `project.toml`:

```toml
[agents]
harnesses = ["claude"]      # claude | codex | gemini | other
```

Only those agents' folders and files exist in the repo. There is one canonical copy of everything; the agent-specific files are thin and generated, so they cannot drift.

| What | Canonical | Generated per harness (never hand-edit) |
| --- | --- | --- |
| Project instructions | `AGENTS.md`: the template's guidance in a managed block, the rest yours (see below) | `claude`: `CLAUDE.md`, one line, `@AGENTS.md`, because Claude Code reads `CLAUDE.md` first. `gemini`: `.gemini/settings.json` makes Gemini CLI read `AGENTS.md`. Codex and `other` read `AGENTS.md` directly. |
| Skills (`SKILL.md`) | `.vibecad/skills/<name>/` (template-owned) | `claude`: `.claude/skills/`. `codex`, `gemini`, `other`: `.agents/skills/`. Copies, because the agents do not read `.vibecad/`. |
| Supplier MCP servers | `sourcing.mcp` in `project.toml` | `claude`: `.mcp.json`. `codex`: `.codex/config.toml`. `gemini`: `mcpServers` in `.gemini/settings.json`. |
| Session-start status | `./vibecad status --brief` | hook in `.claude/settings.json` (`claude`) and in `.codex/config.toml` (`codex`) |

| Harness | Instructions | Skills | MCP servers | Session-start status |
| --- | --- | --- | --- | --- |
| `claude` (Claude Code) | `CLAUDE.md` importing `AGENTS.md` | `.claude/skills/` | `.mcp.json` | hook |
| `codex` (Codex) | `AGENTS.md` | `.agents/skills/` | `.codex/config.toml` | hook (needs a trusted project) |
| `gemini` (Gemini CLI) | `AGENTS.md` through `.gemini/settings.json` | `.agents/skills/` (Gemini CLI reads it as the workspace alias of `.gemini/skills/`, and it wins when both exist) | `.gemini/settings.json` (`mcpServers`) | not wired up |
| `other` (Cursor, Copilot, OpenCode, ...) | `AGENTS.md` | `.agents/skills/` (most read it, or their own folder) | not wired up (Cursor reads `.cursor/mcp.json`) | none |

After changing `[agents]` or `sourcing.mcp`, or after `copier update` brings new skills, run `./vibecad agents`: it writes the files for the chosen harnesses and removes the generated files of any you dropped. `./vibecad check agents` (part of `./vibecad check` and CI) fails if a generated file is out of step. Copies and generated files, not symlinks: Copier does not preserve symlinks and Git on Windows often checks them out as plain text files.

Only the template's own skill folders are managed. A skill you add yourself (say `.claude/skills/my-skill/`) is left alone.

The session-start status is `./vibecad status --brief`, which runs on the standard library alone (git and a few file reads, no builds and no checks), so it is fast and works in a fresh clone or cloud session before `.vibecad/setup`; there it also prints "Tooling not installed: run `.vibecad/setup`". Whether the next release would pass is the full `./vibecad status`. The hooks no longer discard stderr, so a failure shows.

`.claude/settings.json` also allows the project's own commands without a prompt (`./vibecad`, `.vibecad/setup`, `.vibecad/doctor`, `python3 .vibecad/answers_diff.py`), so a session is not stopped to approve the commands `AGENTS.md` tells it to run. Everything else still asks. Codex has no project-level equivalent in `.codex/config.toml`; approve its commands in its own rules.

For `claude`, a `PreToolUse` hook runs `./vibecad guard` (standard library only) on every Edit and Write. It refuses `.vibecad/**`, `src/*/generated/**`, the copies of the template's skills in `.claude/skills/` and `.agents/skills/`, `CLAUDE.md` and `.mcp.json`, and the message names the file to edit instead (`AGENTS.md`, `project.toml`, the source of the output, or template feedback). Before, these rules were prose in `AGENTS.md` only. A skill of your own, in a folder the template has no skill of, is not guarded. Set `VIBECAD_ALLOW_PROTECTED=1` for an edit that is really meant. A `PostToolUse` hook (`./vibecad guard --after`) reminds the agent after it edits a `*.kicad_pcb`, a `*.kicad_sch` or `src/system.toml` to run `./vibecad check kicad-params`. Codex and the others have no such hooks and rely on `AGENTS.md`.

Gaps: an agent without a hook relies on the line in `AGENTS.md` telling it to run `./vibecad status --brief`. Codex only loads project `.codex/` files in a project you have marked trusted. Gemini CLI writes a streamable-HTTP server as `httpUrl` (its `url` means SSE) and expands `${VAR}` in `env` like Claude Code, so keys are exported in the shell that starts it. Codex has no `${VAR}` expansion, so keyed MCP servers forward the variable names (`env_vars`); export the keys in the shell that starts Codex. Agent conventions change quickly: if one stops picking something up, check its docs, and send template feedback.

To support another agent, add it to `HARNESSES` and `harness_files()` in `.vibecad/vibecad/agents/files.py` (and to `copier.yml`), generated from the same sources, rather than writing a second copy by hand.

## AGENTS.md: the managed block and your part

`AGENTS.md` has two owners. Between `<!-- vibecad:begin -->` and `<!-- vibecad:end -->` is the template's guidance (rules that are easy to break, what to run, the skills), generated by `./vibecad agents` from `.vibecad/agents-base.md` and your `project.toml`. Everything outside the markers is yours: the description of the project, constraints, decisions to remember. `copier update` never touches the file (`_skip_if_exists`); it replaces `.vibecad/agents-base.md`, and the `./vibecad agents` task it runs afterwards refreshes the block, so you get new guidance without merge conflicts.

- `./vibecad check agents` verifies only the block: it fails when the block was edited by hand or is behind `agents-base.md`. Fix with `./vibecad agents`, and move your text outside the markers.
- If a marker line is deleted or duplicated, `./vibecad agents` stops and says so; it never guesses where your text ends.
- A project made before v0.4.0 has the template's bullets spread through its `AGENTS.md`. The first `./vibecad agents` removes the bullets the template used to write, puts the block where the first one was, and leaves every other line alone. A bullet is recognised by how it starts, so one you extended is removed too: read the diff and move anything of yours that went into your part. A bullet whose first words you changed stays (it is now yours to keep or delete), and a duplicated project description may need a tidy.
