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
            "from vibecad.release import brief; from pathlib import Path; brief.main(Path('.').resolve());"
            "bad = [m for m in ('pydantic', 'yaml', 'numpy', 'build123d') if m in sys.modules];"
            "print('IMPORTED', bad) if bad else print('STDLIB-ONLY')")
    r = subprocess.run([sys.executable, "-I", "-c", code], cwd=proj, capture_output=True, text=True)
    assert "STDLIB-ONLY" in r.stdout, r.stdout + r.stderr


def test_brief_says_when_the_tooling_is_missing(proj, monkeypatch):
    sys.path.insert(0, str(proj / ".vibecad"))
    try:
        from vibecad.release import brief
        monkeypatch.setattr(brief, "tooling_installed", lambda root: False)
        assert "Tooling not installed: run `.vibecad/setup`" in brief.render(proj)
        monkeypatch.setattr(brief, "tooling_installed", lambda root: True)
        assert "Tooling not installed" not in brief.render(proj)
    finally:
        sys.path.remove(str(proj / ".vibecad"))
        sys.modules.pop("vibecad.release.brief", None)


def test_session_hook_does_not_hide_errors(proj):
    cmd = json.loads((proj / ".claude/settings.json").read_text())["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    assert "2>/dev/null" not in cmd and cmd.endswith("|| true")


# ---------------------------------------------------------------- 4.2 permissions, guard, drift

def test_claude_settings_allow_the_project_commands(proj):
    allow = json.loads((proj / ".claude/settings.json").read_text())["permissions"]["allow"]
    for rule in ("Bash(./vibecad:*)", "Bash(.vibecad/setup:*)", "Bash(.vibecad/doctor:*)", "Bash(python3 .vibecad/answers_diff.py:*)"):
        assert rule in allow
    assert not any(r.startswith(("Bash(rm", "Bash(git push", "Bash(*")) for r in allow)


def guard(proj, tool, path, *extra, env=None):
    import os
    event = json.dumps({"tool_name": tool, "tool_input": {"file_path": str(path)}})
    return subprocess.run([*BUILD, "guard", *extra], cwd=proj, input=event, capture_output=True, text=True, env={**os.environ, **(env or {})})


@pytest.mark.parametrize("rel,names", [
    (".vibecad/vibecad/build.py", "template"),
    ("src/mechanical/generated/parts.md", "generated"),
    ("src/electrical/generated/bom.csv", "generated"),
    ("CLAUDE.md", "AGENTS.md"),
    (".mcp.json", "project.toml"),
    (".claude/skills/release/SKILL.md", "template-feedback"),
    (".agents/skills/release/SKILL.md", "template-feedback"),
])
def test_guard_refuses_protected_paths_and_names_what_to_edit(proj, rel, names):
    r = guard(proj, "Edit", proj / rel)
    assert r.returncode == 2 and names in r.stderr, r.stderr


@pytest.mark.parametrize("rel", ["src/system.toml", "docs/requirements.md", "AGENTS.md", "project.toml",
                                 ".claude/skills/my-own-skill/SKILL.md", "src/mechanical/parts/lid.py", "src/mechanical/generated_notes.md"])
def test_guard_lets_the_engineers_files_through(proj, rel):
    assert guard(proj, "Write", proj / rel).returncode == 0


def test_guard_ignores_other_tools_outside_paths_and_bad_input(proj, tmp_path):
    assert guard(proj, "Read", proj / "CLAUDE.md").returncode == 0
    assert guard(proj, "Edit", tmp_path / "elsewhere.py").returncode == 0
    assert guard(proj, "Edit", "CLAUDE.md").returncode == 2  # relative paths count from the project root
    assert subprocess.run([*BUILD, "guard"], cwd=proj, input="not json", capture_output=True, text=True).returncode == 0
    assert guard(proj, "Edit", proj / "CLAUDE.md", env={"VIBECAD_ALLOW_PROTECTED": "1"}).returncode == 0


def test_claude_settings_run_the_guard_before_edits(proj):
    pre = json.loads((proj / ".claude/settings.json").read_text())["hooks"]["PreToolUse"][0]
    assert {"Edit", "Write"} <= set(pre["matcher"].split("|")) and pre["hooks"][0]["command"].endswith('vibecad" guard')


@pytest.mark.parametrize("rel,says", [("src/system.toml", "kicad-params"), ("src/electrical/widget.kicad_pcb", "kicad-params"),
                                      ("src/electrical/widget.kicad_sch", "kicad-params")])
def test_guard_after_reminds_to_check_params(proj, rel, says):
    r = guard(proj, "Edit", proj / rel, "--after")
    out = json.loads(r.stdout)["hookSpecificOutput"]
    assert r.returncode == 0 and out["hookEventName"] == "PostToolUse" and says in out["additionalContext"]


def test_guard_after_is_silent_for_other_files(proj):
    r = guard(proj, "Edit", proj / "docs/requirements.md", "--after")
    assert r.returncode == 0 and r.stdout == ""
    post = json.loads((proj / ".claude/settings.json").read_text())["hooks"]["PostToolUse"][0]
    assert post["hooks"][0]["command"].endswith("guard --after")


def test_manifest_is_generated_not_committed():
    """The manifest comes from the Release workflow (tools/vibecad_manifest.py); a committed copy would conflict between PRs."""
    from conftest import REPO, TOOLS
    tracked = subprocess.run(["git", "ls-files", "--", str(TOOLS / "manifest.json")], cwd=REPO, capture_output=True, text=True).stdout
    assert tracked.strip() == "", "manifest.json must not be committed to main: the Release workflow generates it"


def test_check_template_warns_about_a_hand_patched_tooling(proj):
    r = sh(proj, "check", "template")
    assert r.returncode == 0 and r.stdout.strip() == "", r.stdout + r.stderr
    (proj / ".vibecad/vibecad/release/status.py").write_text("# patched\n")
    (proj / ".vibecad/stray.txt").write_text("x")
    (proj / ".vibecad/doctor").unlink()
    r = sh(proj, "check", "template")
    assert r.returncode == 0  # a warning, never a failure
    assert "[warning] template: .vibecad/vibecad/release/status.py was changed locally" in r.stdout
    assert ".vibecad/stray.txt is not part of the template" in r.stdout and ".vibecad/doctor is missing locally" in r.stdout


def test_check_template_ignores_line_endings(proj):
    f = proj / ".vibecad/vibecad/report.py"
    f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    assert sh(proj, "check", "template").stdout.strip() == ""


# ---------------------------------------------------------------- 4.3 discoverable CLI

def test_every_command_has_a_help_line_and_the_light_ones_are_listed():
    from vibecad import build
    ap = build.build_parser()
    sub = next(a for a in ap._actions if a.choices and a.dest == "cmd")
    helped = {a.dest: a.help for a in sub._choices_actions}
    assert set(helped) == set(sub.choices), f"no help= for {sorted(set(sub.choices) - set(helped))}"
    assert all(h and len(h) > 10 for h in helped.values())
    for light in ("setup", "ci-env", "release-next", "publish-preview", "cleanup-preview", "guard"):
        assert light in helped


def test_help_lists_the_light_commands(proj):
    r = sh(proj, "--help")
    assert r.returncode == 0 and "release-next" in r.stdout and "publish-preview" in r.stdout


def test_every_check_has_a_description_and_a_unique_name():
    from vibecad.checks import registry
    assert len(registry.BY_NAME) == len(registry.CHECKS)
    assert all(len(c.description) > 15 for c in registry.CHECKS)
    assert all((c.run is None) == (c.kind == "step") for c in registry.CHECKS)


def test_check_list_names_every_check_and_the_projects_own(proj):
    from vibecad import config
    toml = proj / "project.toml"
    toml.write_text(toml.read_text() + '\n[[checks.project]]\nname = "topple"\nrun = "true"\ndescription = "Lands on a face"\n')
    r = sh(proj, "check", "--list")
    assert r.returncode == 0, r.stderr
    for name in (*config.BUILTIN_CHECKS, "fit", "topple"):
        assert any(line.startswith(name + " ") for line in r.stdout.splitlines()), name
    assert "[opt-in] mating parts" in r.stdout and "[project] Lands on a face" in r.stdout


def test_check_json_has_file_and_line_and_keeps_the_exit_code(proj):
    f = proj / "docs/requirements.md"
    lines = f.read_text().splitlines()
    i = next(n for n, l in enumerate(lines) if l.lstrip().startswith("| R1 "))
    lines[i] = lines[i].rsplit("|", 2)[0] + "| nonsense-check |"
    f.write_text("\n".join(lines) + "\n")
    r = sh(proj, "check", "requirements", "--json")
    out = json.loads(r.stdout)  # stdout is the JSON alone
    assert r.returncode == 1 and out["ok"] is False
    bad = [x for x in out["findings"] if "nonsense-check" in x["message"]]
    assert bad and bad[0]["check"] == "requirements" and bad[0]["file"] == "docs/requirements.md" and bad[0]["line"] == i + 1
    assert set(bad[0]) == {"check", "severity", "message", "file", "line"}


def test_check_json_when_clean(proj):
    r = sh(proj, "check", "decisions", "agents", "template", "--json")
    assert r.returncode == 0 and json.loads(r.stdout) == {"ok": True, "findings": []}


def test_check_list_and_requirements_json(proj):
    names = [c["name"] for c in json.loads(sh(proj, "check", "--list", "--json").stdout)]
    assert "kicad-params" in names and "fit" in names
    out = json.loads(sh(proj, "requirements", "--json").stdout)
    assert set(out) == {"requirements", "budgets"}
    assert all({"id", "status", "evidence", "details", "file", "line"} <= set(r) for r in out["requirements"])


def test_agents_md_names_only_real_commands_and_flags(proj):
    """The commands AGENTS.md tells an agent to run exist, as `./vibecad --help` lists them."""
    import re
    from vibecad import build
    ap = build.build_parser()
    sub = next(a for a in ap._actions if a.choices and a.dest == "cmd")
    text = (proj / "AGENTS.md").read_text()
    named = set(re.findall(r"`\./vibecad ([a-z][a-z-]*)", text))
    assert named <= set(sub.choices), f"AGENTS.md names commands that do not exist: {sorted(named - set(sub.choices))}"
    for flag in ("--list", "--json"):
        assert flag in text
        assert any(flag in o.option_strings for a in sub.choices.values() for o in a._actions)
