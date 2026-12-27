"""Fab capability data, KiCad design rules, board and printability checks, BOM upload checks."""
import csv
import subprocess
import sys

import pytest
from conftest import ANSWER_SETS, overlay_example, render

from vibecad.fab import bomupload, capabilities, profiles
from vibecad import config

BUILD = [sys.executable, "./vibecad"]


def sh(cwd, *args):
    return subprocess.run([*BUILD, *args], cwd=cwd, capture_output=True, text=True)


@pytest.fixture()
def proj(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["board"], "firmware_toolchain": "none"})
    overlay_example(dst)
    return dst


def test_every_vendor_in_the_config_has_capability_data():
    for house in config.BOARD_HOUSES:
        assert capabilities.load(house).kind == "board"
    for svc in config.PRINT_SERVICES:
        assert capabilities.load(svc).kind == "print"
    for shop in config.MACHINING_SERVICES:
        cap = capabilities.load(shop)
        assert cap.kind == "machining" and {m.name for m in cap.machining} == {"cnc-milled", "cnc-turned"}
        assert profiles.load(shop).kind == "machining"
    # sanity: no class asks for a trace thinner than its space-to-trace rules allow to exist
    for n in capabilities.names():
        c = capabilities.load(n)
        for k in c.classes:
            assert k.min_trace_mm > 0 and k.min_via_diameter_mm > k.min_via_drill_mm, (n, k.name)


def test_class_by_layers_and_unknown_layers():
    cap = capabilities.load("jlcpcb")
    assert capabilities.board_class(cap, 2).name == "standard-2layer"
    assert capabilities.board_class(cap, 4).name == "standard-4layer"
    with pytest.raises(capabilities.CapabilityError, match="not 8 layers"):
        capabilities.board_class(cap, 8)
    with pytest.raises(capabilities.CapabilityError, match="no class"):
        capabilities.board_class(cap, 2, "gold-plated")


def test_kicad_dru_content():
    cap = capabilities.load("oshpark")
    text = capabilities.kicad_dru(cap, cap.classes[0])
    assert text.startswith("(version 1)") and text.count("(rule ") == 9
    assert "(constraint track_width (min 0.1524mm))" in text
    assert "(constraint annular_width (min 0.127mm))" in text
    assert "A.Type == 'Via'" in text and "edge_clearance (min 0.381mm)" in text
    assert text.count("(") == text.count(")")


def test_rules_command_and_staleness(proj):
    r = sh(proj, "check", "stale-outputs")
    assert "kicad_dru is missing" in r.stdout and "capabilities.md is missing" in r.stdout
    r = sh(proj, "rules")
    assert r.returncode == 0, r.stdout + r.stderr
    dru = (proj / "src/electrical/widget.kicad_dru").read_text()
    assert "JLCPCB standard-2layer" in dru
    guide = (proj / "docs/vendors/capabilities.md").read_text()
    assert "Board house: JLCPCB bare boards" in guide and "unverified" in guide and "Other board houses" in guide
    assert "Print service: Your own FDM printer" in guide
    # rewriting with a different house changes the rules
    f = proj / "project.toml"
    f.write_text(f.read_text().replace('board_house = "jlcpcb"', 'board_house = "oshpark"'))
    sh(proj, "rules")
    assert "OSH Park 2layer" in (proj / "src/electrical/widget.kicad_dru").read_text()


def test_board_rules(proj):
    assert sh(proj, "check", "board-rules").returncode == 0
    pcb = proj / "src/electrical/widget.kicad_pcb"
    text = pcb.read_text()
    pcb.write_text(text.replace("(end 140 130)", "(end 103 102)"))
    r = sh(proj, "check", "board-rules")
    assert r.returncode == 1 and "below JLCPCB's minimum" in r.stdout
    pcb.write_text(text.replace("(thickness 1.6)", "(thickness 1.5)"))
    assert "thickness 1.5 mm is not offered" in sh(proj, "check", "board-rules").stdout
    pcb.write_text(text.replace('(2 "B.Cu" signal)', '(2 "In1.Cu" signal)\n\t\t(4 "In2.Cu" signal)\n\t\t(6 "In3.Cu" signal)\n\t\t(8 "In4.Cu" signal)\n\t\t(31 "B.Cu" signal)'))
    f = proj / "project.toml"
    f.write_text(f.read_text().replace('board_house = "jlcpcb"', 'board_house = "oshpark"'))
    r = sh(proj, "check", "board-rules")
    assert "makes 2, 4-layer boards" in r.stdout  # six copper layers: not an OSH Park service


def test_printability(proj):
    assert sh(proj, "check", "printability").returncode == 0
    f = proj / "src/system.toml"
    f.write_text(f.read_text().replace("wall_mm = 2.0", "wall_mm = 0.8"))
    r = sh(proj, "check", "printability")
    assert r.returncode == 1 and "enclosure.wall_mm = 0.8 mm is thinner" in r.stdout
    # a part bigger than the build volume (a stand-in STEP of 300 x 100 x 100)
    from build123d import Box, export_step

    f.write_text(f.read_text().replace("wall_mm = 0.8", "wall_mm = 2.0"))
    (proj / "build/mechanical").mkdir(parents=True)
    export_step(Box(300, 100, 100), str(proj / "build/mechanical/lid.step"))
    r = sh(proj, "check", "printability")
    assert "part lid is 300.0 x 100.0 x 100.0 mm and does not fit" in r.stdout
    # a bigger printer in the data file is the fix
    g = proj / ".vibecad/capabilities/home-fdm.toml"
    g.write_text(g.read_text().replace("[220, 220, 250]", "[400, 400, 400]"))
    assert sh(proj, "check", "printability").returncode == 0


def test_print_limits_override_and_unverified_warning(proj):
    pt = proj / "project.toml"
    pt.write_text(pt.read_text().replace('print_service = "home-fdm"', 'print_service = "jlc3dp"') if 'print_service = "home-fdm"' in pt.read_text() else pt.read_text())
    r = sh(proj, "check", "printability")
    assert "unverified" in r.stdout
    f = proj / "src/system.toml"
    f.write_text(f.read_text().replace("wall_mm = 2.0", "wall_mm = 0.5"))
    assert "thinner" in sh(proj, "check", "printability").stdout
    pt.write_text(pt.read_text() + "\n[sourcing.print_limits]\nmin_wall_mm = 0.4\n")
    r = sh(proj, "check", "printability")
    assert "thinner" not in r.stdout and "unverified" not in r.stdout


# ---------------------------------------------------------------- distributor BOM uploads

def _write(path, header, rows):
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def test_bom_upload_checks(tmp_path):
    step = profiles.load("digikey-bom").steps[0]
    header = [c.header for c in step.columns]
    f = tmp_path / "bom.csv"
    _write(f, header, [["2", "DK-1", "MPN1", "10k", "R1,R2"], ["1", "DK-2", "MPN2", "1uF", "C1"]])
    assert bomupload.check(tmp_path, step, f, "digikey-bom") == []
    _write(f, header, [["x", "DK-1", "MPN1", "10k", "R1"], ["0", "DK-2", "MPN2", "1uF", "C1"]])
    msgs = [x.message for x in bomupload.check(tmp_path, step, f)]
    assert any("'x' is not a positive whole number" in m for m in msgs) and any("'0'" in m for m in msgs)
    _write(f, header, [["1", "DK-1", "MPN1", "10k", "R1"], ["1", "DK-1", "MPN1", "10k", "R2"]])
    assert any("repeats line 2" in x.message for x in bomupload.check(tmp_path, step, f))
    _write(f, header, [["1", "", "MPN1", "10k", "R1"]])
    out = bomupload.check(tmp_path, step, f)
    assert out and out[0].severity == "warning" and "no 'Part Number'" in out[0].message
    _write(f, ["Qty"] + header[1:], [["1", "DK-1", "MPN1", "10k", "R1"]])
    assert "the profile says" in bomupload.check(tmp_path, step, f)[0].message
    # quantities must add up to the schematic BOM
    (tmp_path / "src" / "electrical" / "generated").mkdir(parents=True)
    (tmp_path / "src/electrical/generated/bom.csv").write_text("Refs,Value,Footprint,Qty,MPN\nR1,10k,R_0603,3,A\n")
    _write(f, header, [["2", "DK-1", "MPN1", "10k", "R1,R2"]])
    out = bomupload.check(tmp_path, step, f)
    assert out and "add up to 2" in out[0].message and out[0].severity == "warning"


def test_jlcpcb_copper_to_edge_matches_published_routed_limit():
    # Issue #20: the live page asks 0.2 mm from routed edges (0.4 mm only for V-cut); 0.3 was too strict.
    cap = capabilities.load("jlcpcb")
    for c in cap.classes:
        assert c.min_copper_to_edge_mm == 0.2
        assert c.min_board_mm == [3, 3] or tuple(c.min_board_mm) == (3, 3)
    assert "edge_clearance (min 0.2mm)" in capabilities.kicad_dru(cap, cap.classes[0])


def _mesh(tmp_path, shape, name="part"):
    from build123d import export_stl

    from vibecad.checks import wallthickness

    f = tmp_path / f"{name}.stl"
    export_stl(shape, str(f))
    return wallthickness.read_stl(f)


def test_printability_measures_built_walls(tmp_path):
    """A boss whose hole leaves 0.5 mm of wall fails no `*wall_mm` parameter but is found in the geometry."""
    from build123d import Box, Cylinder

    from vibecad.checks import wallthickness

    thin = Cylinder(2.5, 6) - Cylinder(2.0, 6)  # 0.5 mm wall
    r = wallthickness.measure(_mesh(tmp_path, thin), 0.6)
    assert r and abs(r[0].thickness - 0.5) < 0.05 and r[0].area > 10
    assert wallthickness.measure(_mesh(tmp_path, Cylinder(2.5, 6) - Cylinder(1.0, 6)), 0.6) == []  # 1.5 mm wall
    # a wall drawn at exactly the limit is not under it
    assert wallthickness.measure(_mesh(tmp_path, Cylinder(3, 6) - Cylinder(2.2, 6)), 0.8) == []


def test_tapers_are_not_thin_walls(tmp_path):
    """Chamfers, countersinks and sharp wedges thin out to nothing, but no wall is there."""
    from build123d import Box, Cone, Cylinder, Polygon, Pos, chamfer, extrude

    from vibecad.checks import wallthickness

    block = Box(40, 30, 6)
    shape = chamfer(block.edges(), 1.5) - Pos(0, 0, 2) * Cone(2, 5, 2) - Cylinder(2, 6)
    wedge = extrude(Polygon((0, 0), (10, 0), (0, 8), align=None), amount=20)  # faces at 39 degrees
    for s in (shape, wedge):
        assert wallthickness.measure(_mesh(tmp_path, s), 1.2, min_area=0.05) == []


def test_numpy_ray_cast_matches_embree(tmp_path):
    """Platforms with no Embree build get the same distances from the numpy ray cast."""
    import numpy as np
    from build123d import Box, Cylinder

    from vibecad.checks import wallthickness as w

    pytest.importorskip("embreex")
    tris = _mesh(tmp_path, (Box(30, 20, 12) - Cylinder(6, 12)) + Cylinder(2.5, 20) - Cylinder(1.5, 20))
    s = w.sample_surface(tris, np.random.default_rng(0), 1.0)
    origins, dirs = s.pts - s.normals * w.EPS, -s.normals
    fast, _ = w.cast(tris, origins, dirs, 2.5)
    slow, _ = w._cast_numpy(tris, origins, dirs, 2.5)
    both = np.isfinite(fast) & np.isfinite(slow)
    assert (np.isfinite(fast) != np.isfinite(slow)).mean() < 0.005  # rays along an edge may go either way
    assert both.any() and np.quantile(np.abs(fast[both] - slow[both]), 0.995) < 1e-3


# ---------------------------------------------------------------- the check on a built part

# two 0.5 mm webs, 30 mm apart, left by two pockets in a 4 mm plate
TWO_WEBS = """from build123d import Box, Pos


def build():
    plate = Box(60, 20, 4)
    for x in (-15, 15):
        plate -= Pos(x - 2.25, 0, 0) * Box(4, 8, 4) + Pos(x + 2.25, 0, 0) * Box(4, 8, 4)
    return plate


def features():
    return {"part.webs": Box(60, 20, 4)}
"""


def _project(tmp_path, source, process="sla-resin"):
    from vibecad import mechanical

    root = tmp_path / "p"
    (root / "src/mechanical/parts").mkdir(parents=True)
    (root / "src/system.toml").write_text("")
    (root / "src/mechanical/parts/part.py").write_text(source)
    mechanical.build_all(root, log=lambda *_: None)
    proc = capabilities.print_process(capabilities.load("jlc3dp"), process)

    def run(toml=""):
        from vibecad.checks import printability

        (root / "src/mechanical/checks.toml").write_text(toml)
        return printability.check(root, proc, "JLC3DP", mechanical.part_files(root))

    return run


def _rules(findings, severity="error"):
    return sorted(f.message.split("[rule ")[1].split(";")[0] for f in findings if f.severity == severity and "[rule " in f.message)


def test_thin_walls_fail_and_an_accepted_spot_does_not_hide_another(tmp_path, capsys):
    run = _project(tmp_path, TWO_WEBS)
    assert _rules(run()) == ["wall", "wall"]
    assert _rules(run('[printability]\nseverity = "warning"\n'), "warning").count("wall") == 2
    accept = '[[printability.accepted]]\npart = "part"\nfeature = "part.webs"\nreason = "a living hinge"\n'
    capsys.readouterr()
    assert _rules(run(accept)) == []
    assert "accepted wall in part.webs, down to 0.50 mm: a living hinge" in capsys.readouterr().out
    one = run(accept + "box = [[-18, -5, -3], [-12, 5, 3]]\n")  # only the left web
    assert _rules(one) == ["wall"] and "at (1" in one[0].message  # the right web
    assert _rules(run(accept + "min_mm = 0.7\n")) == ["wall", "wall"]  # thinner than what was accepted
    assert "matched nothing" in run(accept + "box = [[0, 0, 40], [1, 1, 41]]\n")[-1].message
    # the project's own limit, and a looser one
    assert _rules(run("[printability]\nmin_wall_mm = 0.4\n")) == []
    assert any("must be a number" in f.message for f in run('[printability]\nmin_wall_mm = "1"\n'))


def test_sealed_cavities_small_holes_and_narrow_gaps(tmp_path):
    source = """from build123d import Box, Cylinder, Pos


def build():
    block = Box(30, 20, 10) - Pos(-8, 0, 0) * Box(6, 6, 4)  # a void with no way out
    block -= Pos(4, 0, 0) * Cylinder(0.35, 10)  # a 0.7 mm hole
    return block - Pos(11, 0, 3) * Box(0.4, 20, 4)  # a 0.4 mm slot
"""
    run = _project(tmp_path, source)
    found = run()
    assert _rules(found) == ["cavity", "hole"] and _rules(found, "warning") == ["gap"]
    assert any("escape holes of at least 3 mm" in f.message for f in found)
    assert any("0.70 mm hole" in f.message for f in found) and any("0.40 mm gap" in f.message for f in found)
    accept = "".join(f'[[printability.accepted]]\npart = "part"\nrule = "{r}"\nreason = "meant"\n' for r in ("cavity", "hole", "gap"))
    assert run(accept) == []


def test_fdm_does_not_mind_a_sealed_cavity(tmp_path):
    run = _project(tmp_path, "from build123d import Box\n\n\ndef build():\n    return Box(20, 20, 20) - Box(10, 10, 10)\n", "fdm")
    assert run() == []


def test_open_mesh_and_unbuilt_parts(tmp_path):
    from build123d import Box

    from vibecad.checks import wallthickness as w

    tris = _mesh(tmp_path, Box(5, 5, 5))
    assert w.open_edges(tris) == 0 and w.open_edges(tris[1:]) == 3
    run = _project(tmp_path, "from build123d import Box\n\n\ndef build():\n    return Box(5, 5, 5)\n")
    for f in (tmp_path / "p/build/mechanical").iterdir():
        if f.is_file():
            f.unlink()
    assert [f.severity for f in run()] == ["warning"] and "is not built" in run()[0].message
