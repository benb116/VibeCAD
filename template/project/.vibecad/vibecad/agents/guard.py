"""`./vibecad guard`: the agent hooks that keep an agent out of files it must not edit by hand.

Standard library only (it runs before the tooling is installed, on every Edit and Write). Claude Code passes the
tool call as JSON on stdin; the answer is the exit code: 0 lets the call through, 2 refuses it and the message on
stderr goes back to the agent, naming the file to edit instead. These rules are also prose in AGENTS.md; this makes
them hold.

  ./vibecad guard            PreToolUse on Edit/Write: refuse protected paths
  ./vibecad guard --after    PostToolUse on Edit/Write: remind the agent which check to run (see REMINDERS)

Set VIBECAD_ALLOW_PROTECTED=1 for an edit that really is meant (template maintenance).
"""
from __future__ import annotations

import fnmatch
import json
import os
import sys
from pathlib import Path

# (glob on the path relative to the project root, why it is protected and what to edit instead). First match wins.
# `*` in fnmatch also matches `/`, so `.vibecad/*` covers the whole tree.
PROTECTED: list[tuple[str, str]] = [
    (".vibecad/*", "`.vibecad/` is owned by the template and `copier update` replaces it. Do not hand-patch it: change the project's own files "
                   "(src/, docs/, project.toml), or send the fix to the template (skill `template-feedback`)."),
    ("src/*/generated/*", "`src/<discipline>/generated/` is generated and rebuilt by CI's bot. Edit the source it comes from "
                          "(`src/mechanical/parts/*.py`, the KiCad files, `docs/`) and run `./vibecad <electrical|mechanical|docs>`."),
    ("docs/patents/*.html", "The pages in `docs/patents/` are generated. Edit the report (`docs/patents/<number>.toml`) and run `./vibecad patents`."),
    ("CLAUDE.md", "`CLAUDE.md` is generated. Edit `AGENTS.md` and run `./vibecad agents`."),
    (".mcp.json", "`.mcp.json` is generated from `[sourcing] mcp` in `project.toml`. Edit that and run `./vibecad agents`."),
]
SKILL_DIRS = (".claude/skills", ".agents/skills")
SKILL_WHY = ("`{path}` is a copy of the template's skill `{name}`. Skills are template-owned: do not edit the copy. "
             "To change what an agent should do, put it in `AGENTS.md`; to change the skill, use the `template-feedback` skill. "
             "A skill of your own goes in a folder with a different name.")
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")

REMINDERS: list[tuple[str, str]] = [
    ("*.kicad_pcb", "You changed the board: run `./vibecad check kicad-params` (and `./vibecad electrical` for ERC/DRC)."),
    ("*.kicad_sch", "You changed the schematic: run `./vibecad check kicad-params` (and `./vibecad electrical` for ERC/DRC)."),
    ("src/system.toml", "You changed the shared parameters: run `./vibecad check kicad-params` and rebuild `./vibecad mechanical`."),
]


def _relative(root: Path, file_path: str) -> str | None:
    """The path relative to the project root with forward slashes, or None when it is outside the project."""
    p = Path(file_path)
    p = (root / p) if not p.is_absolute() else p
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def refusal(root: Path, file_path: str) -> str | None:
    """Why this file must not be edited by hand (and what to edit instead), or None."""
    rel = _relative(root, file_path)
    if rel is None:
        return None
    for pat, why in PROTECTED:
        if fnmatch.fnmatchcase(rel, pat):
            return f"Refused: {rel}. {why}"
    for base in SKILL_DIRS:
        name = rel.removeprefix(base + "/").split("/")[0] if rel.startswith(base + "/") else ""
        if name and (root / ".vibecad" / "skills" / name).is_dir():
            return "Refused: " + SKILL_WHY.format(path=rel, name=name)
    return None


def reminder(root: Path, file_path: str) -> str | None:
    rel = _relative(root, file_path)
    for pat, text in REMINDERS:
        if rel is not None and (fnmatch.fnmatchcase(rel, pat) or fnmatch.fnmatchcase(Path(rel).name, pat)):
            return text
    return None


def _target(event: dict) -> str:
    ti = event.get("tool_input") or {}
    return str(ti.get("file_path") or ti.get("notebook_path") or "")


def main(root: Path, argv: list[str], stdin=None) -> int:
    try:
        event = json.load(stdin or sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0  # nothing parseable: never block on a hook problem
    path = _target(event)
    if not path or event.get("tool_name") not in EDIT_TOOLS:
        return 0
    if "--after" in argv:
        note = reminder(root, path)
        if note:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}))
        return 0
    if os.environ.get("VIBECAD_ALLOW_PROTECTED") == "1":
        return 0
    why = refusal(root, path)
    if why:
        print(why, file=sys.stderr)
        return 2
    return 0
