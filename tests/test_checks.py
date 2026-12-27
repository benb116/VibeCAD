import json
import shutil
from pathlib import Path

from conftest import REPO
from vibecad.records import decisions, outputs
from vibecad.electrical import kicad_reports
from vibecad import params as params_mod
from vibecad.checks import kicad_params

EX = REPO / "examples" / "widget"


def project(tmp_path):
    shutil.copytree(EX, tmp_path / "p", dirs_exist_ok=True)
    p = tmp_path / "p"
    (p / "project.toml").write_text('[project]\nname="Widget"\n')
    return p


def test_kicad_params_pass(tmp_path):
    p = project(tmp_path)
    assert kicad_params.check(p, params_mod.load(p)) == []


def edit_params(p, old, new):
    f = p / "src" / "system.toml"
    f.write_text(f.read_text().replace(old, new))


def test_width_mismatch(tmp_path):
    p = project(tmp_path)
    edit_params(p, "width_mm = 40.0", "width_mm = 41.0")
    msgs = [str(f) for f in kicad_params.check(p, params_mod.load(p))]
    assert len(msgs) == 1 and "board.width_mm" in msgs[0]


def test_hole_and_connector_mismatch(tmp_path):
    p = project(tmp_path)
    edit_params(p, "[3.5, 3.5]", "[4.5, 3.5]")
    edit_params(p, "x_mm = 20.0", "x_mm = 22.0")
    msgs = " ".join(str(f) for f in kicad_params.check(p, params_mod.load(p)))
    assert "(4.5, 3.5)" in msgs and "connectors.usb.x_mm" in msgs


def test_hole_diameter_and_count(tmp_path):
    p = project(tmp_path)
    edit_params(p, "mount_hole_d_mm = 3.2", "mount_hole_d_mm = 3.4")
    assert "drill" in str(kicad_params.check(p, params_mod.load(p))[0])
    edit_params(p, "[[3.5, 3.5], ", "[[3.5, 3.5], [10.0, 10.0], ")
    assert "lists 5 holes" in " ".join(str(f) for f in kicad_params.check(p, params_mod.load(p)))


def test_missing_connector_footprint(tmp_path):
    p = project(tmp_path)
    edit_params(p, "[pins]", '[connectors.hdmi]\nedge = "top"\nx_mm = 5.0\n\n[pins]')
    assert "ParamsKey" in str(kicad_params.check(p, params_mod.load(p))[0])


def dec(p, n, **h):
    base = dict(id=f"D{n}", title="t", status="accepted", date="2026-01-01", supersedes=[], superseded_by=[], requirements=[])
    base.update(h)
    body = "\n".join(f"{k}: {json.dumps(v)}" for k, v in base.items())
    d = p / "docs" / "decisions"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{n:04d}-x.md").write_text(f"---\n{body}\n---\nbody\n")


def test_decisions_clean(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "requirements.md").write_text("| R1 | x |\n")
    dec(tmp_path, 1, status="superseded", superseded_by=["D2"])
    dec(tmp_path, 2, supersedes=["D1"], requirements=["R1"])
    assert decisions.lint(tmp_path) == []
    idx = decisions.index_text(tmp_path)
    assert idx.index("## Current") < idx.index("D2") < idx.index("## Superseded") < idx.index("D1")


def test_decisions_problems(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "requirements.md").write_text("R1\n")
    dec(tmp_path, 1, supersedes=["D2"])            # D2 does not list D1
    dec(tmp_path, 2, requirements=["R9"], status="bogus")
    (tmp_path / "docs" / "decisions" / "0003-no-header.md").write_text("no front matter")
    dec(tmp_path, 4, id="D2")                       # duplicate id and file number mismatch
    msgs = "\n".join(str(f) for f in decisions.lint(tmp_path))
    assert "does not list D1" in msgs
    assert "R9" in msgs and "status 'bogus'" in msgs
    assert "front matter" in msgs
    assert "already used" in msgs and "does not match id" in msgs


def test_staleness(tmp_path):
    p = project(tmp_path)
    (p / ".github").mkdir()
    (p / ".github" / "outputs.toml").write_text(
        '[[output]]\npath = "generated/x.txt"\nkind = "docs"\ninputs = ["src/system.toml"]\nrun = "true"\n')
    out = outputs.load(p)[0]
    assert outputs.status(p, out, {}) == "missing"
    (p / "generated").mkdir()
    (p / "generated" / "x.txt").write_text("x")
    assert outputs.status(p, out, outputs.read_manifest(p)) == "stale"
    outputs.refresh(p, [out])
    assert outputs.check(p) == []
    edit_params(p, "width_mm = 40.0", "width_mm = 41.0")
    assert "stale" in str(outputs.check(p)[0])


def test_pattern_with_no_matches_is_fresh_once_built(tmp_path):
    """No parts yet: `docs` builds nothing for src/mechanical/generated/*.png, and that must not block a release."""
    p = project(tmp_path)
    (p / ".github").mkdir()
    (p / ".github" / "outputs.toml").write_text(
        '[[output]]\npath = "generated/parts/*.png"\nkind = "docs"\ninputs = ["src/system.toml"]\nrun = "true"\n')
    out = outputs.load(p)[0]
    assert outputs.status(p, out, {}) == "missing"
    outputs.refresh(p, [out])
    assert outputs.check(p) == []
    edit_params(p, "width_mm = 40.0", "width_mm = 41.0")
    assert "missing" in str(outputs.check(p)[0])


DRC = {"violations": [
    {"type": "silk_over_copper", "description": "Silkscreen overlaps copper", "severity": "warning",
     "items": [{"description": "Text 'R1'"}]},
    {"type": "clearance", "description": "Clearance violation", "severity": "error", "items": []},
    {"type": "x", "description": "excluded", "severity": "exclusion", "items": []},
], "unconnected_items": [], "schematic_parity": []}


def test_drc_accepted():
    acc = [{"type": "silk_over_copper", "match": "R1", "reason": "fine"}]
    f = kicad_reports.apply("drc", DRC, acc)
    assert len(f) == 1 and "clearance" in f[0].message


def test_accepted_needs_reason_and_flags_unused():
    f = kicad_reports.apply("drc", {"violations": []}, [{"type": "a"}, {"type": "b", "reason": "r"}])
    msgs = " ".join(str(x) for x in f)
    assert "no reason" in msgs and "matched nothing" in msgs


def test_erc_sheets():
    rep = {"sheets": [{"violations": [{"type": "pin_not_connected", "description": "Pin", "severity": "error", "items": []}]}]}
    assert len(kicad_reports.apply("erc", rep, [])) == 1


def test_hash_ignores_bytecode_caches(tmp_path):
    """#18: git-ignored __pycache__/*.pyc under a `src/mechanical/**` input must not change the staleness hash."""
    p = project(tmp_path)
    (p / "src" / "mechanical").mkdir(parents=True, exist_ok=True)
    (p / "src" / "mechanical" / "a.py").write_text("x = 1\n")
    (p / ".github").mkdir(exist_ok=True)
    (p / ".github" / "outputs.toml").write_text(
        '[[output]]\npath = "generated/x.txt"\nkind = "docs"\ninputs = ["src/mechanical/**"]\nrun = "true"\n')
    out = outputs.load(p)[0]
    before = outputs.inputs_hash(p, out)
    cache = p / "src" / "mechanical" / "__pycache__"
    cache.mkdir()
    (cache / "a.cpython-312.pyc").write_bytes(b"\0\1\2")
    assert outputs.inputs_hash(p, out) == before


def test_process_records_are_indexed_apart(tmp_path):
    d = tmp_path / "docs" / "decisions"
    d.mkdir(parents=True)
    head = "---\nid: D{n}\ntitle: {t}\nstatus: accepted\ndate: 2026-12-11\n{extra}---\n"
    (d / "0001-a.md").write_text(head.format(n=1, t="Board", extra=""))
    (d / "0002-b.md").write_text(head.format(n=2, t="CI bot", extra="scope: process\n"))
    idx = decisions.index_text(tmp_path)
    current, process = idx.split("## Process records")
    assert "Board" in current and "CI bot" not in current and "CI bot" in process
    (d / "0002-b.md").write_text(head.format(n=2, t="CI bot", extra="scope: tooling\n"))
    assert "scope 'tooling'" in "\n".join(str(f) for f in decisions.lint(tmp_path))
