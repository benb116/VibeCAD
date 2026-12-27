"""`./vibecad check machinability`: what a shop cannot mill or turn, on small shapes with one thing wrong each."""
import pytest
from conftest import ANSWER_SETS, overlay_example, render
from test_process import add_part, set_service, sh

from vibecad.fab import capabilities
from vibecad.checks import machinability
from vibecad import mechanical

b = pytest.importorskip("build123d")

LIMITS = {m.name: m for m in capabilities.load("jlccnc").machining}


def rules(shape, process=mechanical.MILLED):
    return sorted({i.rule for i in machinability.part_issues(shape, process, LIMITS[process])})


def block():
    return b.Box(40, 40, 20)


def pocket(depth=8, radius=0.0, size=20):
    """A closed pocket cut into the top of the block, its four vertical corners rounded when radius > 0."""
    cut = b.Box(size, size, depth)
    if radius:
        cut = b.fillet(cut.edges().filter_by(b.Axis.Z), radius)
    return block() - b.Pos(0, 0, 10 - depth / 2) * cut


def test_plain_shapes_pass():
    assert rules(block()) == []
    assert rules(block() - b.Pos(0, 0, 0) * b.Cylinder(3, 20)) == []  # a through hole
    assert rules(block() - b.Pos(0, 0, 6) * b.Cylinder(3, 8)) == []  # a blind, flat-bottomed hole
    assert rules(block() + b.Pos(0, 0, 14) * b.Cylinder(5, 8)) == []  # a boss on a face


@pytest.mark.parametrize("cut", [
    b.Pos(10, 0, 10) * b.Box(20, 40, 10),  # a step
    b.Pos(0, 0, 10) * b.Box(10, 40, 10),  # a slot open at both ends
])
def test_floor_and_wall_corners_can_stay_sharp(cut):
    assert rules(block() - cut) == []


def test_sharp_pocket_corners_are_flagged():
    assert rules(pocket()) == ["corner"]
    assert rules(block() - b.Box(20, 20, 20)) == ["corner"]  # a square window right through
    # open on one side: each edge can be reached from somewhere, but not all three where they meet
    assert rules(block() - b.Pos(0, 15, 6) * b.Box(20, 10, 8)) == ["corner"]
    assert rules(block() - b.Pos(10, 10, 10) * b.Box(20, 20, 10)) == ["corner"]  # the same at a notch out of a corner


def test_rounded_pocket_passes_until_too_deep_or_too_tight():
    assert rules(pocket(radius=2)) == []
    assert rules(pocket(radius=0.3)) == ["pocket-depth", "radius"]
    assert rules(pocket(depth=15, radius=1.5)) == ["pocket-depth"]  # 15 mm deep with a 3 mm cutter


def test_long_open_groove_is_not_a_deep_pocket():
    assert rules(block() - b.Pos(0, 0, 10) * b.Rotation(90, 0, 0) * b.Cylinder(3, 40)) == []


def test_holes():
    assert rules(block() - b.Pos(0, 0, 7) * b.Cylinder(0.3, 6)) == ["hole-size"]
    assert rules(block() - b.Cylinder(0.9, 20)) == ["hole-depth"]  # 20 mm deep, 1.8 mm across


def test_size_and_solids():
    assert rules(b.Box(500, 40, 10)) == ["size"]
    assert rules(b.Compound(children=[b.Box(5, 5, 5), b.Pos(20, 0, 0) * b.Box(5, 5, 5)])) == ["solid"]


def test_turned_parts():
    pin = b.Cylinder(5, 30) + b.Pos(0, 0, 17) * b.Cylinder(3, 4)
    assert rules(pin, mechanical.TURNED) == []
    assert rules(pin - b.Cylinder(2, 40), mechanical.TURNED) == []  # bored through
    assert rules(b.Pos(10, 20, 0) * b.Rotation(0, 90, 0) * pin, mechanical.TURNED) == []  # any axis, anywhere
    cross = pin - b.Rotation(90, 0, 0) * b.Cylinder(1.5, 20)
    assert rules(cross, mechanical.TURNED) == ["turned-shape"]
    assert rules(pin - b.Pos(5, 0, 0) * b.Box(2, 10, 10), mechanical.TURNED) == ["turned-shape"]  # a flat
    assert rules(block(), mechanical.TURNED) == ["turned-shape"]
    assert rules(b.Cylinder(150, 20), mechanical.TURNED) == ["size"]
    assert rules(b.Cylinder(5, 600), mechanical.TURNED) == ["size"]


BRACKET = '''"""A bracket.

Features: bracket.pocket
"""
from build123d import Box, Pos

PROCESS = "cnc-milled"
MATERIAL = "aluminum-6061"


def features():
    return {"bracket.pocket": Pos(9.25, 0, 2) * Box(20, 20, 8)}


def build():
    return Box(40, 40, 12) - features()["bracket.pocket"]  # leaves a 0.75 mm wall at +x
'''


@pytest.fixture()
def proj(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    overlay_example(dst)
    add_part(dst, "bracket", BRACKET)
    return dst


def test_command_reports_and_accepts(proj):
    r = sh(proj, "check", "machinability")
    assert r.returncode == 1 and "machining_service is not set" in r.stdout
    set_service(proj)
    assert "bracket is not built" in sh(proj, "check", "machinability").stdout
    assert sh(proj, "mechanical").returncode == 0
    r = sh(proj, "check", "machinability")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "sharp inside corner" in r.stdout and "in feature bracket.pocket;" in r.stdout and "[rule corner]" in r.stdout
    assert "mm thick" in r.stdout and "[rule wall]" in r.stdout  # the 0.75 mm left outside the pocket
    assert "unverified" in r.stdout
    checks = proj / "src/mechanical/checks.toml"
    checks.write_text('[[machinability.accepted]]\npart = "bracket"\nrule = "corner"\nfeature = "pocket"\nreason = "EDM quoted"\n'
                      '[[machinability.accepted]]\npart = "bracket"\nrule = "size"\nreason = "stale"\n'
                      '[[machinability.accepted]]\npart = "bracket"\nrule = "wall"\n')
    r = sh(proj, "check", "machinability")
    assert r.returncode == 0, r.stdout  # walls are warnings, the corner is accepted
    assert "[rule corner]" not in r.stdout and "[rule wall]" in r.stdout
    assert "size finding in bracket matched nothing" in r.stdout and "#3 needs a part, a reason" in r.stdout


def test_projects_without_machined_parts_are_not_checked(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    overlay_example(dst)
    assert machinability.check(dst, None) == []  # ty: the config is not even read
