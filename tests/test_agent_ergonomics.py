"""Agent ergonomics: the session-start brief, the permission allowlist and guard, the discoverable CLI."""
import json
import subprocess
import sys

import pytest
from conftest import ANSWER_SETS, git_init, render

BUILD = [sys.executable, "./vibecad"]


def sh(cwd, *args, **kw):
    return subprocess.run([*BUILD, *args], cwd=cwd, capture_output=True, text=True, **kw)


@pytest.fixture()
def proj(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "firmware_toolchain": "none", "agent_harnesses": ["claude", "codex"]})
    git_init(dst)
    return dst


# ---------------------------------------------------------------- 4.1 session-start brief

def test_brief_is_stdlib_only(proj):
    """`status --brief` must run before the tooling is installed: it may import no third-party package."""
    code = ("import sys; sys.argv = ['vibecad', 'status', '--brief']; sys.path.insert(0, '.vibecad');"
            "from vibecad import brief; from pathlib import Path; brief.main(Path('.').resolve());"
            "bad = [m for m in ('pydantic', 'yaml', 'numpy', 'build123d') if m in sys.modules];"
            "print('IMPORTED', bad) if bad else print('STDLIB-ONLY')")
    r = subprocess.run([sys.executable, "-I", "-c", code], cwd=proj, capture_output=True, text=True)
    assert "STDLIB-ONLY" in r.stdout, r.stdout + r.stderr


def test_brief_says_when_the_tooling_is_missing(proj, monkeypatch):
    sys.path.insert(0, str(proj / ".vibecad"))
    try:
        from vibecad import brief
        monkeypatch.setattr(brief, "tooling_installed", lambda root: False)
        assert "Tooling not installed: run `.vibecad/setup`" in brief.render(proj)
        monkeypatch.setattr(brief, "tooling_installed", lambda root: True)
        assert "Tooling not installed" not in brief.render(proj)
    finally:
        sys.path.remove(str(proj / ".vibecad"))
        sys.modules.pop("vibecad.brief", None)


def test_session_hook_does_not_hide_errors(proj):
    cmd = json.loads((proj / ".claude/settings.json").read_text())["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    assert "2>/dev/null" not in cmd and cmd.endswith("|| true")


# ---------------------------------------------------------------- 4.2 permissions, guard, drift

def test_claude_settings_allow_the_project_commands(proj):
    allow = json.loads((proj / ".claude/settings.json").read_text())["permissions"]["allow"]
    for rule in ("Bash(./vibecad:*)", "Bash(.vibecad/setup:*)", "Bash(.vibecad/doctor:*)", "Bash(python3 .vibecad/answers_diff.py:*)"):
        assert rule in allow
    assert not any(r.startswith(("Bash(rm", "Bash(git push", "Bash(*")) for r in allow)
