"""A check with nothing to look at is not evidence; the board setting agrees with the files; stale budget lines fail."""
import shutil

from conftest import REPO
from vibecad.checks import budget, requirements
from vibecad import config
from vibecad.checks import registry

EX = REPO / "examples" / "widget"


def project(tmp_path, toml='[project]\nname="Widget"\n'):
    p = tmp_path / "p"
    shutil.copytree(EX, p)
    (p / "project.toml").write_text(toml)
    return p


def test_board_evidence_is_open_without_a_board(tmp_path):
    p = project(tmp_path, '[project]\nname="Widget"\n[electrical]\ntool="none"\n')
    shutil.rmtree(p / "src" / "electrical")
    (p / "docs" / "requirements.md").write_text("| R1 | board ok | erc, drc, board-rules, kicad-params |\n")
    ran = []
    res, _ = requirements.evaluate(p, config.load(p), lambda n: ran.append(n) or [], budgets={})
    assert res[0].status == "open" and ran == []
    assert "no board" in res[0].details[0]


def test_board_setting_must_match_the_files(tmp_path):
    p = project(tmp_path)
    assert registry.board_setting(p, config.load(p)) is None
    (p / "project.toml").write_text('[project]\nname="Widget"\n[electrical]\ntool="none"\n')
    assert "holds a KiCad project" in registry.board_setting(p, config.load(p))
    shutil.rmtree(p / "src" / "electrical")
    assert registry.board_setting(p, config.load(p)) is None
    (p / "project.toml").write_text('[project]\nname="Widget"\n')
    assert "has no KiCad project" in registry.board_setting(p, config.load(p))


def test_stale_budget_line_fails_and_unlisted_part_warns(tmp_path):
    p = project(tmp_path)
    cfg = config.load(p)
    (p / "docs" / "budget.toml").write_text('[mass]\ntarget_g = 50\n[[mass.part]]\npart = "gone"\n')
    volumes = {"base": 1000.0, "lid": 1000.0}
    fs = budget.check(p, cfg, volumes=volumes)
    assert any(f.severity == "error" and "'gone'" in f.message for f in fs)
    assert any(f.severity == "warning" and "leaves out base, lid" in f.message for f in fs)
    assert budget.evaluate(p, cfg, volumes)["mass"].status == "unknown"
    (p / "docs" / "budget.toml").write_text('[mass]\ntarget_g = 50\nexclude = ["base", "lid"]\n')
    assert budget.check(p, cfg, volumes=volumes) == []
