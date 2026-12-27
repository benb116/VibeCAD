"""Requirements traceability and mass/cost budgets."""
import json
import sys
from pathlib import Path

import pytest
from conftest import ANSWER_SETS, overlay_example, render
from test_example import BUILD, sh  # noqa: F401

from vibecad.checks import budget, requirements
from vibecad import config
from vibecad.report import Finding


def write(root: Path, rel: str, text: str) -> None:
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)


REQS = """| ID | Requirement | Verified by |
| --- | --- | --- |
| R1 | Fits. | fit, `kicad-params` |
| R2 | Blinks. | firmware |
| R3 | Light. | budget:mass |
| R4 | Reaches. | bench:usb.md |
| R5 | Signed off. | manual |
| R6 | Nothing yet. | |
| R7 | Typo. | firmwre |
"""


def test_parse_and_lint(tmp_path):
    write(tmp_path, "docs/requirements.md", REQS)
    reqs = requirements.parse(tmp_path)
    assert [r.id for r in reqs] == [f"R{i}" for i in range(1, 8)]
    assert reqs[0].evidence == ["fit", "kicad-params"] and reqs[5].evidence == []
    msgs = [str(f) for f in requirements.lint(tmp_path)]
    assert any("R4" in m and "usb.md" in m for m in msgs)        # missing bench note
    assert any("R7" in m and "unknown evidence" in m for m in msgs)
    assert any("R6" in m and "[warning]" in m for m in msgs)
    write(tmp_path, "docs/bench/usb.md", "x")
    assert not any("R4" in str(f) for f in requirements.lint(tmp_path))


def test_duplicate_id(tmp_path):
    write(tmp_path, "docs/requirements.md", "| R1 | a | manual |\n| R1 | b | manual |\n")
    assert any("twice" in f.message for f in requirements.lint(tmp_path))


def cfg(tmp_path):
    write(tmp_path, "project.toml", '[project]\nname = "t"\n')
    return config.load(tmp_path)


def test_evaluate_statuses(tmp_path):
    write(tmp_path, "docs/requirements.md", REQS.replace("firmwre", "bom"))
    write(tmp_path, "docs/bench/usb.md", "x")
    # something for each cited check to look at: one with nothing to look at is open whatever it returns
    for rel in ("src/mechanical/assemblies/a.py", "src/electrical/a.kicad_pcb", "src/firmware/src/main.c"):
        write(tmp_path, rel, "")
    write(tmp_path, "src/electrical/generated/bom.csv", "Refs,MPN\nR1,X\n")
    write(tmp_path, "docs/budget.toml", "[mass]\ntarget_g = 10\n[[mass.item]]\nname='a'\nmass_g=4\n")

    def run(name):
        if name == "fit":
            return [Finding("fit", "board touches lid")]
        if name == "firmware":
            raise RuntimeError("no gcc")
        return []

    c = cfg(tmp_path)
    res, budgets = requirements.evaluate(tmp_path, c, run, budget.evaluate(tmp_path, c, volumes={}))
    st = {r.req.id: r.status for r in res}
    assert st == {"R1": "fail", "R2": "open", "R3": "pass", "R4": "manual", "R5": "manual", "R6": "open", "R7": "pass"}
    assert budgets["mass"].margin == pytest.approx(6.0)
    md = requirements.markdown(res, budgets)
    assert md.index("R1") < md.index("R4")                       # failures first
    assert "2 pass, 1 fail, 2 manual, 2 open" in md
    assert "| mass | 4.0 g | 10 g | +6.0 g | pass |" in md
    assert "<details open><summary>Requirement table" in md      # a failure keeps the table open


def test_budget_over_and_unknown(tmp_path):
    c = cfg(tmp_path)
    write(tmp_path, "docs/budget.toml",
          "[mass]\ntarget_g = 5\n[[mass.part]]\npart='p'\nmaterial='pla'\nfill=0.5\nqty=2\n"
          "[cost]\ntarget_usd = 10\n[[cost.item]]\nname='pcb'\nusd=4\nqty=2\n")
    fs = budget.check(tmp_path, c, volumes={"p": 5000.0})        # 5 cm3 x 1.24 x 0.5 x 2 = 6.2 g
    assert [f.severity for f in fs] == ["error", "warning"]
    assert "6.2 g, 1.2 g over" in fs[0].message and "not computed" in fs[1].message
    write(tmp_path, "build/sourcing/bom-status.json", json.dumps({"date": "2026-12-11", "builds": 1, "parts_cost_usd": 3.5}))
    b = budget.evaluate(tmp_path, c, volumes={"p": 1000.0})
    assert b["cost"].total == pytest.approx(11.5) and b["cost"].status == "fail"
    assert b["mass"].status == "pass"


def test_unknown_material(tmp_path):
    write(tmp_path, "docs/budget.toml", "[mass]\n[[mass.part]]\npart='p'\nmaterial='unobtainium'\n")
    assert "unknown material" in budget.check(tmp_path, cfg(tmp_path), volumes={"p": 1.0})[0].message


def test_no_budget_file_is_silent(tmp_path):
    assert budget.check(tmp_path, cfg(tmp_path), volumes={}) == []


@pytest.fixture()
def proj(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "firmware_toolchain": "none"})
    overlay_example(dst)
    from build123d import Box, Pos, export_step

    (dst / "src" / "electrical" / "generated").mkdir(parents=True, exist_ok=True)
    export_step(Pos(120, -115, 0.8) * Box(40, 30, 1.6), str(dst / "src" / "electrical" / "generated" / "board.step"))
    return dst


def test_example_end_to_end(proj):
    assert sh(proj, "mechanical").returncode == 0
    r = sh(proj, "check", "requirements", "budget")
    assert r.returncode == 0, r.stdout + r.stderr
    (proj / "build/sourcing").mkdir(parents=True)
    (proj / "build/sourcing/bom-status.json").write_text(json.dumps({"date": "2026-12-11", "builds": 1, "parts_cost_usd": 3.0}))
    out = proj / "build/req.md"
    r = sh(proj, "requirements", "--out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    md = out.read_text()
    for rid in ("R1", "R2", "R3", "R4", "R5"):
        assert f"| {rid} |" in md
    assert "| R1 | The board seats on its standoffs inside the enclosure. | pass |" in md
    assert "| R5 |" in md and "| manual |" in md
    assert "<summary>Budgets</summary>" in md and md.count("<details") == md.count("</details>")
    # a heavier part fails R3 and the command
    f = proj / "docs/budget.toml"
    f.write_text(f.read_text().replace("target_g = 25", "target_g = 5"))
    r = sh(proj, "requirements")
    assert r.returncode == 1 and "**FAIL**" in r.stdout
