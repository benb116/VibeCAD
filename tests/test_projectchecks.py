"""Project-specific checks: [[checks.project]] in project.toml."""
import sys
from pathlib import Path

import pytest
from conftest import ANSWER_SETS, REPO, render

from vibecad import changes, config
from vibecad.checks import projectchecks, requirements
from vibecad.build import all_checks, run_checks

TOML = '[project]\nname="x"\n'


def entry(name, run, extra=""):
    return f'\n[[checks.project]]\nname = "{name}"\nrun = "{run}"\n{extra}'


def write(root: Path, rel: str, text: str) -> None:
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)


def test_config_parses(tmp_path):
    write(tmp_path, "project.toml", TOML + entry("topple", "python t.py", 'inputs = ["src/**"]\ndescription = "d"\n'))
    c = config.load(tmp_path).checks.project[0]
    assert (c.name, c.run, c.inputs, c.description) == ("topple", "python t.py", ["src/**"], "d")
    write(tmp_path, "project.toml", TOML)
    assert config.load(tmp_path).checks.project == []


@pytest.mark.parametrize("name", ["fit", "pins", "firmware", "erc", "manual"])
def test_name_clash_with_builtin(tmp_path, name):
    write(tmp_path, "project.toml", TOML + entry(name, "true"))
    with pytest.raises(config.ConfigError, match="built-in"):
        config.load(tmp_path)


def test_bad_and_duplicate_names(tmp_path):
    write(tmp_path, "project.toml", TOML + entry("Has Space", "true"))
    with pytest.raises(config.ConfigError, match="checks.project"):
        config.load(tmp_path)
    write(tmp_path, "project.toml", TOML + entry("a", "true") + entry("a", "true"))
    with pytest.raises(config.ConfigError, match="twice"):
        config.load(tmp_path)


def test_pass_and_fail_reporting(tmp_path, capsys):
    py = sys.executable.replace("\\", "/")
    write(tmp_path, "project.toml", TOML + entry("good", f"{py} -c \\\"print('fine')\\\"") +
          entry("bad", f"{py} -c \\\"import sys; print('tipped over'); sys.exit(3)\\\""))
    assert run_checks(tmp_path, ["good"]) == []
    out = capsys.readouterr().out
    assert "fine" in out and "pass" in out
    f = run_checks(tmp_path, ["bad"])
    assert len(f) == 1 and f[0].check == "bad" and "exited 3" in f[0].message and "tipped over" in f[0].message
    assert "tipped over" in capsys.readouterr().out
    assert [x.check for x in run_checks(tmp_path, ["good", "bad"])] == ["bad"]
    assert all_checks(tmp_path, config.load(tmp_path))[-2:] == ["good", "bad"]


def test_environment(tmp_path):
    write(tmp_path, "src/mechanical/mypart.py", "X = 7\n")
    script = "import os, mypart, params; assert os.environ['VIBECAD_ROOT'] == os.getcwd(); assert mypart.X == 7"
    write(tmp_path, "check.py", script + "\n")
    write(tmp_path, "project.toml", TOML + entry("env", "python check.py"))
    write(tmp_path, "src/system.toml", "")
    assert run_checks(tmp_path, ["env"]) == []


def test_unknown_check_lists_project_names(tmp_path):
    write(tmp_path, "project.toml", TOML + entry("topple", "true"))
    with pytest.raises(SystemExit, match="topple"):
        run_checks(tmp_path, ["nope"])


def test_inputs_filter(tmp_path):
    write(tmp_path, "project.toml", TOML + entry("a", "true", 'inputs = ["src/mechanical/**", "src/system.toml", "docs/*.md"]\n') + entry("b", "true"))
    cfg = config.load(tmp_path)
    names = lambda files: [n for n in all_checks(tmp_path, cfg, files) if n in ("a", "b")]
    assert names(None) == ["a", "b"]                                  # no base: everything
    assert names(["src/firmware/main.c"]) == ["b"]
    assert names(["src/mechanical/parts/x.py"]) == ["a", "b"]
    assert names(["src/system.toml"]) == ["a", "b"]
    assert names(["docs/x.md"]) == ["a", "b"] and names(["docs/sub/x.md"]) == ["b"]
    assert names([".vibecad/vibecad/build.py"]) == ["a", "b"]         # tooling or project.toml changed
    assert changes.ALL                                                # the pattern is the one CI path filters use


def test_requirements_accept_project_checks(tmp_path):
    write(tmp_path, "project.toml", TOML + entry("topple", "true"))
    write(tmp_path, "docs/requirements.md", "| ID | Requirement | Verified by |\n| --- | --- | --- |\n| R1 | Lands flat. | `topple` |\n| R2 | Typo. | topplee |\n")
    msgs = [str(f) for f in requirements.lint(tmp_path)]
    assert len(msgs) == 1 and "R2" in msgs[0] and "topple" in msgs[0]
    seen = []

    def run(n):
        seen.append(n)
        return [config_finding()] if n == "topple" else []

    def config_finding():
        from vibecad.report import Finding
        return Finding("topple", "tipped")

    res, _ = requirements.evaluate(tmp_path, config.load(tmp_path), run)
    st = {r.req.id: r.status for r in res}
    assert st == {"R1": "fail", "R2": "open"} and seen == ["topple"]


def test_in_rendered_project(tmp_path):
    p = render(tmp_path / "p", ANSWER_SETS["defaults"])
    f = p / "project.toml"
    f.write_text(f.read_text() + entry("hello", "python -c \\\"import params, os; print(os.environ['VIBECAD_ROOT'])\\\""))
    import subprocess
    r = subprocess.run([sys.executable, "./vibecad", "check", "hello"], cwd=p, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    f.write_text(f.read_text().replace('"python -c', '"false #'))
    r = subprocess.run([sys.executable, "./vibecad", "check", "hello"], cwd=p, capture_output=True, text=True)
    assert r.returncode == 1 and "hello" in r.stdout


def test_setup_installs_project_requirements():
    setup = (REPO / "template" / "project" / ".vibecad" / "setup").read_text()
    lines = [l for l in setup.splitlines() if "src/requirements.txt" in l and "uv pip install" in l]
    assert len(lines) == 1 and lines[0].startswith("[ -f src/requirements.txt ]")      # skipped when absent
    assert setup.index("requirements-nodeps.txt") < setup.index(lines[0])               # after the tooling's own
