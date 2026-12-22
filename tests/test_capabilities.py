"""Fab capability data, KiCad design rules, board and printability checks, BOM upload checks."""
import csv
import subprocess
import sys

import pytest
from conftest import ANSWER_SETS, overlay_example, render

from vibecad import bomupload, capabilities, config, profiles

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


def test_printability_measures_built_walls(tmp_path):
    """A boss whose hole leaves 0.5 mm of wall fails no `*wall_mm` parameter but is found in the geometry."""
    import numpy as np
    from build123d import Box, Cylinder, export_stl

    from vibecad import wallthickness

    def mesh(shape, name):
        f = tmp_path / f"{name}.stl"
        export_stl(shape, str(f))
        return f

    thin = Cylinder(2.5, 6) - Cylinder(2.0, 6)  # 0.5 mm wall
    ok = Cylinder(2.5, 6) - Cylinder(1.0, 6)  # 1.5 mm wall
    r = wallthickness.measure(tmp_path, "boss", mesh(thin, "thin"), 0.6, None, {})
    assert r and abs(r[0].thickness - 0.5) < 0.05 and r[0].area > 10
    assert wallthickness.measure(tmp_path, "boss", mesh(ok, "ok"), 0.6, None, {}) == []
    # a solid block's sharp edges are thin only in a sliver: no region
    assert wallthickness.measure(tmp_path, "box", mesh(Box(10, 10, 10), "box"), 0.6, None, {}) == []


def test_thickness_cutoff_matches_the_full_ray_cast(tmp_path):
    """Capping rays at max_dist and testing only nearby triangles gives the same thickness wherever it is below the cap."""
    import numpy as np
    from build123d import Box, Cylinder, export_stl

    from vibecad import wallthickness as w

    shape = (Box(30, 20, 12) - Cylinder(6, 12)) + Cylinder(2.5, 20) - Cylinder(1.5, 20)
    f = tmp_path / "part.stl"
    export_stl(shape, str(f))
    tris = w.read_stl(f)
    pts, normals, _ = w.sample_surface(tris, np.random.default_rng(0))
    full = w.thickness(tris, pts, normals)
    cap = 2.5
    fast = w.thickness(tris, pts, normals, max_dist=cap)
    below = full < cap
    assert below.any() and (~below).any()
    assert np.allclose(fast[below], full[below], atol=1e-9)
    assert np.all(fast[~below] >= cap - 1e-9)
