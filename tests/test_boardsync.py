"""board-sync: the mechanical side writes the board outline, mounting holes and thickness into the .kicad_pcb."""
import shutil

import pytest
from conftest import REPO
from vibecad.electrical import boardsync, build as electrical
from vibecad import changes
from vibecad import params as params_mod
from vibecad.checks import kicad_params
from vibecad.electrical.pcb import arc_extent_points, read_board

EX = REPO / "examples" / "widget"


def project(tmp_path, source="mechanical", extra=""):
    p = tmp_path / "p"
    shutil.copytree(EX, p, dirs_exist_ok=True)
    (p / "project.toml").write_text('[project]\nname="Widget"\n')
    f = p / "src" / "system.toml"
    text = f.read_text().replace("[board]\n", f'[board]\noutline_source = "{source}"\n{extra}', 1)
    f.write_text(text)
    return p


def pcb(p):
    return next((p / "src" / "electrical").glob("*.kicad_pcb"))


def findings(p):
    return [str(f) for f in kicad_params.check(p, params_mod.load(p))]


def edit(p, old, new):
    f = p / "src" / "system.toml"
    assert old in f.read_text()
    f.write_text(f.read_text().replace(old, new))


def test_default_source_is_kicad_and_sync_refuses(tmp_path):
    p = project(tmp_path, "kicad")
    assert findings(p) == []
    done, found = boardsync.sync(p)
    assert not done and "owns its outline" in str(found[0])
    assert boardsync.source({}) == "kicad"


def test_in_sync_board_is_not_rewritten(tmp_path):
    p = project(tmp_path)
    before = pcb(p).read_text()
    assert findings(p) == []
    done, found = boardsync.sync(p)
    assert not found and "already in sync" in done[0]
    assert pcb(p).read_text() == before


def test_stale_board_is_reported_then_synced_and_the_rest_is_kept(tmp_path):
    p = project(tmp_path)
    before = pcb(p).read_text()
    edit(p, "width_mm = 40.0", "width_mm = 50.0")
    edit(p, "[[3.5, 3.5], [36.5, 3.5], [3.5, 26.5], [36.5, 26.5]]", "[[3.5, 3.5], [46.5, 3.5], [3.5, 26.5], [46.5, 26.5]]")
    msgs = findings(p)
    assert any("Edge.Cuts outline differs" in m and "board-sync" in m for m in msgs), msgs
    assert any("no mounting hole at (46.5" in m for m in msgs), msgs
    _, found = boardsync.sync(p, check_only=True)
    assert found
    done, found = boardsync.sync(p)
    assert not found, found
    assert findings(p) == []
    info = read_board(pcb(p))
    assert (info.width, info.height, info.origin) == (50.0, 30.0, (100.0, 100.0))
    assert sorted((round(h.x, 3), round(h.y, 3)) for h in info.holes)[-1] == (46.5, 26.5)
    after = pcb(p).read_text()
    assert 'USB_C_Receptacle_Example' in after and after.count("(footprint ") == before.count("(footprint ")
    # idempotent
    done, _ = boardsync.sync(p)
    assert "already in sync" in done[0]
    assert pcb(p).read_text() == after


def test_hole_diameter_and_thickness(tmp_path):
    p = project(tmp_path)
    edit(p, "mount_hole_d_mm = 3.2", "mount_hole_d_mm = 2.5")
    edit(p, "thickness_mm = 1.6", "thickness_mm = 1.2")
    assert boardsync.sync(p)[1] == []
    info = read_board(pcb(p))
    assert info.thickness == 1.2 and {h.d for h in info.holes} == {2.5}
    assert findings(p) == []


def test_rounded_corners(tmp_path):
    p = project(tmp_path, extra="corner_radius_mm = 3.0\n")
    assert boardsync.sync(p)[1] == []
    text = pcb(p).read_text()
    assert text.count("(gr_arc") == 4 and text.count("(gr_line") == 4 and "(gr_rect" not in text
    info = read_board(pcb(p))
    assert (round(info.width, 3), round(info.height, 3)) == (40.0, 30.0)
    assert findings(p) == []
    assert "already in sync" in boardsync.sync(p)[0][0]


def test_arc_bounding_box_includes_the_bulge():
    # half circle of radius 5 centred (0, 0), from (-5, 0) over the top (y up in KiCad's y-down means -y) to (5, 0)
    pts = arc_extent_points((-5, 0), (0, -5), (5, 0))
    assert min(y for _, y in pts) == pytest.approx(-5)
    assert max(y for _, y in pts) == pytest.approx(0, abs=1e-9)


def test_new_board_takes_the_outline_from_params(tmp_path):
    p = tmp_path / "p"
    (p / "src").mkdir(parents=True)
    (p / "project.toml").write_text('[project]\nname="Widget"\n[electrical]\ntool = "none"\n')
    (p / "src" / "system.toml").write_text('[board]\noutline_source = "mechanical"\nwidth_mm = 55.0\nheight_mm = 20.0\n'
                                           'mount_holes_mm = [[4.0, 4.0]]\nmount_hole_d_mm = 3.0\n')
    lines = electrical.add_board(p)
    assert any("wrote" in line for line in lines), lines
    info = read_board(next((p / "src" / "electrical").glob("*.kicad_pcb")))
    assert (info.width, info.height) == (55.0, 20.0) and len(info.holes) == 1


def test_add_board_without_mechanical_source_keeps_scaffold(tmp_path):
    p = tmp_path / "p"
    (p / "src").mkdir(parents=True)
    (p / "project.toml").write_text('[project]\nname="Widget"\n[electrical]\ntool = "none"\n')
    (p / "src" / "system.toml").write_text("[board]\nwidth_mm = 55.0\nheight_mm = 20.0\n")
    lines = electrical.add_board(p)
    assert "next: set board size" in lines[-1]
    assert read_board(next((p / "src" / "electrical").glob("*.kicad_pcb"))).width == 40.0


def test_unknown_source_is_reported(tmp_path):
    p = project(tmp_path, "freecad")
    assert any("outline_source" in m for m in findings(p))


def test_board_outline_change_marks_kicad_and_mech():
    r = changes.classify(["src/mechanical/board_outline.py"])
    assert r["kicad"] and r["mech"] and not r["firmware"]


OUTLINE = '''"""Board outline: an L-shaped board with a rounded corner and a round cutout."""
import params
from build123d import Circle, Pos, Rectangle, Align, fillet


def outline():
    b = params.board
    shape = Rectangle(b.width_mm, b.height_mm, align=Align.MIN) - Pos(b.width_mm - 10, b.height_mm - 8) * Rectangle(10, 8, align=Align.MIN)
    shape = shape - Pos(10, 10) * Circle(2)
    return shape
'''


def test_build123d_outline(tmp_path, monkeypatch):
    pytest.importorskip("build123d")
    p = project(tmp_path)
    monkeypatch.chdir(p)  # `import params` finds the project from the working directory
    (p / "src" / "mechanical" / "board_outline.py").write_text(OUTLINE)
    assert any("Edge.Cuts outline differs" in m for m in findings(p))
    done, found = boardsync.sync(p)
    assert not found, found
    text = pcb(p).read_text()
    assert text.count("(gr_line") == 6 and text.count("(gr_circle") == 1
    info = read_board(pcb(p))
    assert (info.width, info.height, info.origin) == (40.0, 30.0, (100.0, 100.0))
    assert findings(p) == []
    assert "already in sync" in boardsync.sync(p)[0][0]
    # a width that no longer matches the outline is an error on the params side too
    edit(p, "width_mm = 40.0", "width_mm = 41.0")
    assert any("outline() in board_outline.py measures" in m for m in findings(p))
