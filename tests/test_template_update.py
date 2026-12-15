"""`copier update --skip-answered`: saved answers are kept and not asked again; only new or no-longer-valid questions are asked.

There is no terminal under pytest, so a question that Copier would ask raises InteractiveSessionError. A run that succeeds without
`defaults=True` therefore proves nothing was asked, and a run that raises proves something was."""
import shutil
import subprocess
import sys

import pytest
from conftest import REPO, TOOLS
from copier import run_copy, run_update
from copier.errors import InteractiveSessionError

sys.path.insert(0, str(TOOLS))
import answers_diff  # noqa: E402


def git(*a, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)


COPIER_V1 = """_min_copier_version: "9.4.0"
name: {type: str, default: x}
color: {type: str, choices: [red, green, blue], default: red}
multi: {type: str, multiselect: true, choices: [a, b, c], default: [a]}
"""
COPIER_V2 = """_min_copier_version: "9.4.0"
name: {type: str, default: x}
color: {type: str, choices: [red, teal, blue], default: teal}
multi: {type: str, multiselect: true, choices: [a, c, d], default: [a]}
newq: {type: str, choices: [p, q], default: p}
"""


@pytest.fixture
def scratch(tmp_path):
    """A tiny template at v1 and v2 (v2 removes a choice from `color` and from `multi`, and adds `newq`), and a project from v1."""
    tpl = tmp_path / "tpl"
    tpl.mkdir()
    git("init", "-q", "-b", "main", cwd=tpl)
    (tpl / "{{ _copier_conf.answers_file }}.jinja").write_text("{{ _copier_answers|to_nice_yaml }}\n")
    (tpl / "f.txt.jinja").write_text("{{ color }} {{ multi|join(',') }}\n")
    (tpl / "copier.yml").write_text(COPIER_V1)
    git("add", "-A", cwd=tpl)
    git("commit", "-q", "-m", "v1", cwd=tpl)
    git("tag", "v1", cwd=tpl)
    (tpl / "copier.yml").write_text(COPIER_V2)
    git("add", "-A", cwd=tpl)
    git("commit", "-q", "-m", "v2", cwd=tpl)
    git("tag", "v2", cwd=tpl)

    def project(answers):
        proj = tmp_path / f"proj{len(list(tmp_path.glob('proj*')))}"
        run_copy(str(tpl), str(proj), data={"name": "p", **answers}, defaults=True, vcs_ref="v1", quiet=True, unsafe=True)
        git("init", "-q", "-b", "main", cwd=proj)
        git("add", "-A", cwd=proj)
        git("commit", "-q", "-m", "init", cwd=proj)
        return proj
    return project


def update(proj, **kw):
    run_update(str(proj), vcs_ref="v2", overwrite=True, quiet=True, unsafe=True, **kw)


def test_valid_answers_are_not_asked_again(scratch):
    proj = scratch({"color": "blue", "multi": ["a", "c"]})
    with pytest.raises(InteractiveSessionError):        # control: a plain update would ask everything (newq, and the rest)
        update(proj)
    proj2 = scratch({"color": "blue", "multi": ["a", "c"]})
    with pytest.raises(InteractiveSessionError):        # -A asks only the new question: with no terminal that is the one thing that stops it
        update(proj2, skip_answered=True)
    update(proj2, skip_answered=True, data={"newq": "q"})   # newq answered: nothing left to ask, and the run completes with no terminal
    ans = answers_diff.parse((proj2 / ".copier-answers.yml").read_text())
    assert (ans["color"], ans["multi"], ans["newq"], ans["name"], ans["_commit"]) == ("blue", ["a", "c"], "q", "p", "v2")


def test_an_answer_the_new_template_rejects_is_asked_again(scratch):
    proj = scratch({"color": "green", "multi": ["a", "b"]})   # green and b are not choices in v2
    with pytest.raises(InteractiveSessionError):
        update(proj, skip_answered=True, data={"newq": "q"})  # color and multi must be asked: the saved answers are not kept
    update(proj, skip_answered=True, data={"newq": "q", "color": "red", "multi": ["a"]})
    ans = answers_diff.parse((proj / ".copier-answers.yml").read_text())
    assert (ans["color"], ans["multi"]) == ("red", ["a"])


def test_unattended_update_replaces_rejected_answers_and_the_diff_says_so(scratch):
    proj = scratch({"color": "green", "multi": ["a", "b"]})
    before = (proj / ".copier-answers.yml").read_text()
    update(proj, skip_answered=True, defaults=True)
    d = answers_diff.compare(answers_diff.parse(before), answers_diff.parse((proj / ".copier-answers.yml").read_text()))
    assert d["changed"] == [("color", "green", "teal"), ("multi", ["a", "b"], ["a"])]
    assert d["added"] == [("newq", "p")] and d["kept"] == ["name"] and d["removed"] == []
    out = answers_diff.render(d, markdown=True)
    assert "`color`: `green` -> `teal`" in out and "`newq`" in out
    r = subprocess.run([sys.executable, str(TOOLS / "answers_diff.py"), "--root", str(proj)], capture_output=True, text=True)
    assert r.returncode == 0 and "green -> teal" in r.stdout      # HEAD still has the old answers file (nothing committed yet)


def test_answers_diff_with_nothing_to_report(scratch):
    proj = scratch({"color": "blue"})
    update(proj, skip_answered=True, defaults=True, data={"newq": "q"})
    git("add", "-A", cwd=proj)
    git("commit", "-q", "-m", "u", cwd=proj)
    r = subprocess.run([sys.executable, str(TOOLS / "answers_diff.py"), "--root", str(proj)], capture_output=True, text=True)
    assert r.stdout.startswith("All 4 saved answers kept")


def test_real_template_update_asks_nothing_with_skip_answered(tmp_path):
    """The shipped copier.yml: a project from an older tagged version updates to the next one with -A and no `defaults`,
    so none of project_name, agent_harnesses, distributors, print_service or firmware_toolchain is asked again."""
    tpl = tmp_path / "tpl"
    tpl.mkdir()
    git("init", "-q", "-b", "main", cwd=tpl)

    def load():
        for n in ("copier.yml", "template", "migrations"):
            s = REPO / n
            shutil.copytree(s, tpl / n, dirs_exist_ok=True) if s.is_dir() else shutil.copy(s, tpl / n)
        git("add", "-A", cwd=tpl)

    load()
    git("commit", "-q", "-m", "old", cwd=tpl)
    git("tag", "v0.9.0", cwd=tpl)
    proj = tmp_path / "proj"
    answers = {"project_name": "Widget", "agent_harnesses": ["claude", "codex"], "distributors": ["mouser"],
               "print_service": "jlc3dp", "firmware_toolchain": "none"}
    run_copy(str(tpl), str(proj), data=answers, defaults=True, unsafe=True, vcs_ref="v0.9.0", quiet=True)
    git("init", "-q", "-b", "main", cwd=proj)
    git("add", "-A", cwd=proj)
    git("commit", "-q", "-m", "init", cwd=proj)
    (tpl / "template/project/.vibecad/docs/changelog.md").write_text(
        (tpl / "template/project/.vibecad/docs/changelog.md").read_text() + "\n- a later template change\n")
    git("commit", "-aq", "-m", "new", cwd=tpl)
    git("tag", "v0.9.1", cwd=tpl)

    with pytest.raises(InteractiveSessionError):   # control: without -A the same update asks again
        run_update(str(proj), vcs_ref="v0.9.1", overwrite=True, quiet=True, unsafe=True)
    run_update(str(proj), vcs_ref="v0.9.1", overwrite=True, quiet=True, unsafe=True, skip_answered=True)
    new = answers_diff.parse((proj / ".copier-answers.yml").read_text())
    assert new["_commit"] == "v0.9.1"
    assert {k: new[k] for k in answers} == answers
    assert "a later template change" in (proj / ".vibecad/docs/changelog.md").read_text()
