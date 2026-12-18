"""Render the template, drop in the example sources and run every build and check that needs no KiCad."""
import shutil
import subprocess
import sys

import pytest
from conftest import ANSWER_SETS, overlay_example, render

BUILD = [sys.executable, "./vibecad"]


def sh(cwd, *args):
    return subprocess.run([*BUILD, *args], cwd=cwd, capture_output=True, text=True)


@pytest.fixture()
def proj(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "firmware_toolchain": "none"})
    overlay_example(dst)
    # Stand-in for KiCad's board STEP (CI gets the real one from kicad-cli): 40 x 30 x 1.6, offset like KiCad's.
    from build123d import Box, Pos, export_step

    (dst / "src" / "electrical" / "generated").mkdir(parents=True, exist_ok=True)
    export_step(Pos(120, -115, 0.8) * Box(40, 30, 1.6), str(dst / "src" / "electrical" / "generated" / "board.step"))
    return dst


def test_kicad_params_decisions(proj):
    r = sh(proj, "check", "kicad-params", "decisions")
    assert r.returncode == 0, r.stdout + r.stderr


def test_decisions_index(proj):
    r = sh(proj, "decisions")
    assert r.returncode == 0, r.stdout + r.stderr
    idx = (proj / "docs/decisions/README.md").read_text()
    assert "D2" in idx and "Board sits on four standoffs" in idx


def test_mechanical_build_fit_render_and_cache(proj):
    r = sh(proj, "mechanical", "--render")
    assert r.returncode == 0, r.stdout + r.stderr
    for f in ("base.step", "base.stl", "lid.step", "widget.step"):
        assert (proj / "build/mechanical" / f).stat().st_size > 0
    for f in ("base.png", "lid.png", "assembly-widget.png"):
        assert (proj / "src/mechanical/generated" / f).stat().st_size > 1000
    r2 = sh(proj, "mechanical")
    assert "base (cached)" in r2.stdout and "lid (cached)" in r2.stdout
    # a params change invalidates the cache
    f = proj / "src/system.toml"
    f.write_text(f.read_text().replace("wall_mm = 2.0", "wall_mm = 2.5"))
    r3 = sh(proj, "mechanical", "--no-check")
    assert "base built" in r3.stdout


def test_part_cache_follows_helper_modules_and_purchased_files(proj):
    """The mechanical-design skill puts shared geometry in src/mechanical/skeleton.py: editing it (or a supplier file
    in purchased/) must rebuild the parts that import it, not report them "(cached)"."""
    mech = proj / "src/mechanical"
    (mech / "skeleton.py").write_text("LID_EXTRA_MM = 0.0\n")
    lid = mech / "parts/lid.py"
    lid.write_text("import skeleton  # noqa: F401  (shared geometry)\n" + lid.read_text())
    r = sh(proj, "mechanical", "--no-check")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "lid built" in r.stdout
    assert "lid (cached)" in sh(proj, "mechanical", "--no-check").stdout           # nothing changed: still cached
    (mech / "skeleton.py").write_text("LID_EXTRA_MM = 1.0\n")
    r = sh(proj, "mechanical", "--no-check")
    assert "lid built" in r.stdout and "lid (cached)" not in r.stdout, r.stdout
    assert "lid (cached)" in sh(proj, "mechanical", "--no-check").stdout
    (mech / "purchased").mkdir(exist_ok=True)
    (mech / "purchased/magnet.step").write_text("ISO-10303-21;\n")
    assert "lid built" in sh(proj, "mechanical", "--no-check").stdout               # a supplier file changed
    # outputs and assemblies are not inputs: touching them leaves the parts cached
    (mech / "generated").mkdir(exist_ok=True)
    (mech / "generated/noise.py").write_text("x = 1\n")
    (mech / "assemblies/widget.py").write_text((mech / "assemblies/widget.py").read_text() + "\n# touched\n")
    assert "lid (cached)" in sh(proj, "mechanical", "--no-check").stdout


def test_part_cache_key_includes_the_tooling_and_build123d(proj, monkeypatch):
    from vibecad import mechanical
    part = proj / "src/mechanical/parts/lid.py"
    k = mechanical._key(proj, part)
    monkeypatch.setattr(mechanical, "_tool_version", lambda: "another build123d")
    assert mechanical._key(proj, part) != k


def test_fit_catches_interference(proj):
    f = proj / "src/system.toml"
    f.write_text(f.read_text().replace("standoff_height_mm = 3.0", "standoff_height_mm = 4.0"))
    r = sh(proj, "mechanical")
    # taller standoff pushes nothing (board position is derived), but the lid/base fit must still hold
    assert r.returncode in (0, 1)
    f.write_text(f.read_text().replace("cavity_height_mm = 12.0", "cavity_height_mm = 5.0"))
    r = sh(proj, "mechanical")
    assert r.returncode == 1 and "[error] fit" in r.stdout, r.stdout + r.stderr


def test_fit_catches_floating_board(proj):
    p = proj / "src/mechanical/assemblies/widget.py"
    p.write_text(p.read_text().replace("e.standoff_height_mm)", "e.standoff_height_mm + 1.0)"))
    r = sh(proj, "mechanical")
    assert r.returncode == 1 and "should touch" in r.stdout, r.stdout


def test_firmware_header_and_host_test(proj):
    r = sh(proj, "firmware")
    assert r.returncode == 0, r.stdout + r.stderr
    h = proj / "build/firmware"
    text = (h / "params.h").read_text()
    assert "#define PIN_STATUS_LED GPIO5" in text and "PARAM_TIMING_BLINK_PERIOD_MS 500" in text
    assert "FW_VERSION" in (h / "version.h").read_text()
    exe = proj / "build/fw_test"
    cc = subprocess.run(["gcc", "-Wall", "-Werror", f"-I{h}", "-I", str(proj / "src/firmware/src"),
                         str(proj / "src/firmware/test/test_main.c"), "-o", str(exe)], capture_output=True, text=True)
    assert cc.returncode == 0, cc.stderr
    assert subprocess.run([str(exe)], capture_output=True, text=True).stdout.strip() == "ok"


def test_stale_outputs_flow(proj):
    # keep only outputs that need no KiCad
    toml = proj / ".github/outputs.toml"
    keep = toml.read_text().split("[[output]]")
    toml.write_text("".join("[[output]]" + b for b in keep if "src/mechanical/generated" in b or "decisions/README" in b))
    r = sh(proj, "check", "stale-outputs")
    assert r.returncode == 1 and "missing" in r.stdout
    r = sh(proj, "docs")
    assert r.returncode == 0, r.stdout + r.stderr
    assert sh(proj, "check", "stale-outputs").returncode == 0
    assert (proj / ".github/outputs-manifest.json").exists()
    f = proj / "src/system.toml"
    f.write_text(f.read_text().replace("wall_mm = 2.0", "wall_mm = 2.5"))
    r = sh(proj, "check", "stale-outputs")
    assert r.returncode == 1 and "mechanical/generated/*.png is stale" in r.stdout
    assert sh(proj, "docs").returncode == 0
    assert sh(proj, "check", "stale-outputs").returncode == 0


def test_bad_params_fail_early(proj):
    f = proj / "src/system.toml"
    f.write_text(f.read_text() + "\n[x]\nlength = 5.0\n")
    r = sh(proj, "check")
    assert r.returncode == 2 and "x.length" in r.stderr


def test_electrical_without_kicad_is_a_clear_error(proj):
    from vibecad import env

    if env.find_kicad_cli():  # on PATH or not, e.g. the macOS app
        pytest.skip("kicad-cli present")
    r = sh(proj, "electrical")
    assert r.returncode == 2 and "kicad-cli not found" in r.stderr
