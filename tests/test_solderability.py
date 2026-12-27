"""Hand-solderability check: package classes from footprint names and pads, the workshop's needs, accepted findings."""
import subprocess
import sys

import pytest
from conftest import ANSWER_SETS, render

from vibecad import config
from vibecad.electrical import pcb
from vibecad.checks import solderability

BUILD = [sys.executable, "./vibecad"]


def pad(n, x, y, w=0.3, h=0.3, kind="smd"):
    return pcb.Pad(str(n), kind, x, y, w, h)


def row(n, pitch, y=0.0, x0=0.0):
    return [pad(i + 1, x0 + i * pitch, y) for i in range(n)]


def test_classify_passives_by_name():
    two = [pad(1, -0.5, 0), pad(2, 0.5, 0)]
    assert solderability.classify("R_0402_1005Metric", two)[0] == ["0402"]
    assert solderability.classify("C_0201_0603Metric", two)[0] == ["0201"]
    assert solderability.classify("C_01005_0402Metric", two)[0] == ["01005"]
    assert solderability.classify("R_0603_1608Metric", two)[0] == []
    assert solderability.classify("R_1210_3225Metric", two)[0] == []


def test_classify_packages():
    qfn = row(4, 0.5, -1.5) + row(4, 0.5, 1.5) + [pad("EP", 0.75, 0, 2.5, 2.5)]
    assert solderability.classify("QFN-16-1EP_3x3mm_P0.5mm", qfn)[0] == ["qfn", "pitch-0.5"]
    soic_ep = row(4, 1.27, -2.7) + row(4, 1.27, 2.7) + [pad(9, 1.9, 0, 2.4, 3.4)]
    assert solderability.classify("SOIC-8-1EP_3.9x4.9mm_P1.27mm", soic_ep)[0] == ["bottom-pad"]
    sot223 = [pad(1, -2.3, 3, 1, 1.5), pad(2, 0, 3, 1, 1.5), pad(3, 2.3, 3, 1, 1.5), pad(4, 0, -3, 3.4, 1.8)]
    assert solderability.classify("SOT-223-3_TabPin2", sot223)[0] == []
    bga = [pad(f"{c}{r}", i * 0.4, j * 0.4) for i, c in enumerate("ABC") for j, r in enumerate("123")]
    assert solderability.classify("Package_BGA:Foo_3x3", bga)[0] == ["bga", "pitch-0.4"]
    assert solderability.classify("TSSOP-20", row(10, 0.65) + row(10, 0.65, 6.4))[0] == []
    fine = row(10, 0.4) + row(10, 0.4, 6)
    assert solderability.classify("Connector_FFC:FFC_0.4mm", fine)[0] == ["pitch-0.4"]
    # through-hole parts have no SMD pitch
    th = [pad(i, i * 0.5, 0, kind="thru_hole") for i in range(8)]
    assert solderability.classify("PinHeader", th)[0] == []


def cfg_for(tmp_path, soldering, magnification, stencil=False):
    (tmp_path / "project.toml").write_text(
        f'[project]\nname = "x"\n[workshop]\nsoldering = {soldering!r}\nmagnification = "{magnification}"\nstencil = {str(stencil).lower()}\n'.replace("'", '"'))
    return config.load(tmp_path)


def test_magnification_defaults_to_none(tmp_path):
    (tmp_path / "project.toml").write_text('[project]\nname = "x"\n')
    assert config.load(tmp_path).workshop.magnification == "none"


def test_workshop_needs(tmp_path):
    iron = cfg_for(tmp_path, ["iron"], "loupe")
    r = solderability.RULES
    assert solderability.unmet(r["0402"], iron) == []
    assert solderability.unmet(r["0201"], iron) == ["one of hot-air/hot-plate/reflow-oven", "a microscope"]
    assert solderability.unmet(r["qfn"], iron) == ["one of hot-air/hot-plate/reflow-oven"]
    assert solderability.unmet(r["bga"], iron)
    assert solderability.unmet(r["pitch-0.5"], iron) == []
    assert solderability.unmet(r["pitch-0.4"], iron) == ["a microscope"]
    none = cfg_for(tmp_path, ["iron"], "none")
    assert solderability.unmet(r["0402"], none) == ["a loupe"]
    lab = cfg_for(tmp_path, ["iron", "reflow-oven"], "microscope", True)
    assert all(not solderability.unmet(x, lab) for x in r.values())


PCB = """(kicad_pcb (version 20240108)
  (general (thickness 1.6))
  (gr_rect (start 0 0) (end 20 20) (layer "Edge.Cuts"))
  (footprint "Resistor_SMD:R_0201_0603Metric" (layer "F.Cu") (at 5 5 0)
    (property "Reference" "R1" (at 0 0 0))
    (attr smd)
    (pad "1" smd roundrect (at -0.3 0) (size 0.3 0.3) (layers "F.Cu"))
    (pad "2" smd roundrect (at 0.3 0) (size 0.3 0.3) (layers "F.Cu")))
  (footprint "Resistor_SMD:R_0201_0603Metric" (layer "F.Cu") (at 8 5 0)
    (property "Reference" "R2" (at 0 0 0))
    (attr smd)
    (pad "1" smd roundrect (at -0.3 0) (size 0.3 0.3) (layers "F.Cu"))
    (pad "2" smd roundrect (at 0.3 0) (size 0.3 0.3) (layers "F.Cu")))
  (footprint "Resistor_SMD:R_0603_1608Metric" (layer "F.Cu") (at 10 5 0)
    (property "Reference" "R3" (at 0 0 0))
    (attr smd)
    (pad "1" smd roundrect (at -0.8 0) (size 0.8 0.9) (layers "F.Cu"))
    (pad "2" smd roundrect (at 0.8 0) (size 0.8 0.9) (layers "F.Cu")))
  (footprint "Package_DFN_QFN:QFN-8" (layer "F.Cu") (at 12 12 0)
    (property "Reference" "U1" (at 0 0 0))
    (attr smd)
    (pad "1" smd rect (at -1 -0.75) (size 0.5 0.3) (layers "F.Cu"))
    (pad "2" smd rect (at -1 -0.25) (size 0.5 0.3) (layers "F.Cu"))
    (pad "3" smd rect (at -1 0.25) (size 0.5 0.3) (layers "F.Cu"))
    (pad "4" smd rect (at -1 0.75) (size 0.5 0.3) (layers "F.Cu"))
    (pad "5" smd rect (at 1 -0.75) (size 0.5 0.3) (layers "F.Cu"))
    (pad "6" smd rect (at 1 -0.25) (size 0.5 0.3) (layers "F.Cu"))
    (pad "7" smd rect (at 1 0.25) (size 0.5 0.3) (layers "F.Cu"))
    (pad "8" smd rect (at 1 0.75) (size 0.5 0.3) (layers "F.Cu"))
    (pad "9" smd rect (at 0 0) (size 1.2 1.8) (layers "F.Cu")))
  (footprint "TestPoint:TP" (layer "F.Cu") (at 2 2 0)
    (property "Reference" "TP1" (at 0 0 0))
    (attr smd exclude_from_bom)
    (pad "1" smd circle (at 0 0) (size 1 1) (layers "F.Cu")))
)
"""


@pytest.fixture()
def proj(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["board"], "firmware_toolchain": "none"})
    for f in (dst / "src/electrical").glob("*.kicad_pcb"):
        f.write_text(PCB)
    return dst


def sh(cwd, *args):
    return subprocess.run([*BUILD, *args], cwd=cwd, capture_output=True, text=True)


def test_check_warns_and_accepts(proj):
    toml = proj / "project.toml"
    toml.write_text(toml.read_text().replace('magnification = "none" ', 'magnification = "loupe"'))
    r = sh(proj, "check", "solderability")
    assert r.returncode == 0  # warnings only
    out = r.stdout
    assert "R1, R2 (R_0201_0603Metric): 0201 passive; the workshop lacks one of hot-air/hot-plate/reflow-oven and a microscope" in out
    assert "U1 (QFN-8): leadless QFN" in out
    assert "R3" not in out and "TP1" not in out
    assert out.count("[warning]") == 2
    # accepting: one by reference, one by footprint regex
    (proj / "src/electrical/checks.toml").write_text(
        '[[solderability.accepted]]\nclass = "0201"\nrefs = ["R1"]\nreason = "paste and a microscope at the maker space"\n'
        '[[solderability.accepted]]\nclass = "qfn"\nfootprint = "QFN"\nreason = "fab assembles U1"\n'
        '[[solderability.accepted]]\nclass = "bga"\nreason = "stale"\n')
    out = sh(proj, "check", "solderability").stdout
    assert "R2 (R_0201_0603Metric)" in out and "R1," not in out and "U1" not in out
    assert "accepted finding 'bga' matched nothing" in out
    # a reasonless entry is an error
    (proj / "src/electrical/checks.toml").write_text('[[solderability.accepted]]\nclass = "qfn"\n')
    r = sh(proj, "check", "solderability")
    assert r.returncode != 0 and "has no reason" in r.stdout


def test_better_workshop_and_no_hand_soldering(proj):
    toml = (proj / "project.toml").read_text()
    import re
    better = re.sub(r'(?m)^soldering = .*$', 'soldering = ["iron", "hot-air"]', toml)
    better = re.sub(r'(?m)^magnification = .*$', 'magnification = "microscope"', better)
    (proj / "project.toml").write_text(better)
    assert "[warning]" not in sh(proj, "check", "solderability").stdout
    outsourced = re.sub(r'(?m)^soldering = .*$', 'soldering = ["none"]', toml)
    (proj / "project.toml").write_text(outsourced)
    assert "[warning]" not in sh(proj, "check", "solderability").stdout


def test_listed_in_the_default_check_run():
    assert "solderability" in config.BUILTIN_CHECKS
