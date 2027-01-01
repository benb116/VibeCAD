"""Fab profiles. A stand-in kicad-cli records its arguments and writes plausible files, so the
profile logic (layers, flags, column mapping, zips, warnings) is tested without KiCad; the real
export on the example board is in test_kicad.py."""
import csv
import json
import os
import stat
import subprocess
import sys
import zipfile

import pytest
from conftest import ANSWER_SETS, overlay_example, render

STUB = '''#!{py}
import json, sys
from pathlib import Path
a = sys.argv[1:]
if a == ["--version"]:
    print("10.0.9"); sys.exit(0)
Path("{log}").open("a").write(json.dumps(a) + "\\n")
def opt(n):
    return a[a.index(n) + 1] if n in a else None
if a[:3] == ["pcb", "export", "gerbers"]:
    for l in opt("--layers").split(","):
        Path(opt("-o"), "x-" + l.replace(".", "_") + ".gbr").write_text("G04*")
elif a[:3] == ["pcb", "export", "drill"]:
    Path(opt("-o"), "x-PTH.drl").write_text("M48")
elif a[:3] == ["pcb", "export", "pos"]:
    Path(opt("-o")).write_text("Ref,Val,Package,PosX,PosY,Rot,Side\\nR10,10k,R_0603,1,2,90,top\\nR2,1k,R_0603,3,4,0,bottom\\n")
elif a[:3] == ["sch", "export", "bom"]:
    labels = opt("--labels").split(",")
    row = ["" for _ in labels]
    row[0] = "R1" if labels[0] in ("Designator", "Comment") else "1"
    Path(opt("-o")).write_text(",".join(labels) + "\\n" + ",".join(row) + "\\n")
else:
    sys.exit(3)
'''


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    dst = render(tmp_path / "p", {**ANSWER_SETS["board"], "firmware_toolchain": "none"})
    overlay_example(dst)
    (dst / "src" / "electrical" / "widget.kicad_sch").write_text("(kicad_sch)")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "calls.log"
    exe = bindir / "kicad-cli"
    exe.write_text(STUB.format(py=sys.executable, log=log))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    return dst


def fab(p, *args):
    return subprocess.run([sys.executable, "./vibecad", "fab", *args], cwd=p, capture_output=True, text=True)


def calls(p):
    return [json.loads(l) for l in (p.parent / "calls.log").read_text().splitlines()]


def test_list_profiles(proj):
    r = fab(proj, "--list")
    assert r.returncode == 0
    for n in ("jlcpcb-pcba", "pcbway", "oshpark", "digikey-bom", "jlc3dp", "home-fdm"):
        assert n in r.stdout


def test_unknown_profile_lists_known(proj):
    r = fab(proj, "--for", "nope")
    assert r.returncode != 0 and "jlcpcb-pcba" in (r.stdout + r.stderr)


def test_jlcpcb_board_package(proj):
    r = fab(proj, "--for", "jlcpcb")
    assert r.returncode == 0, r.stdout + r.stderr
    base = proj / "build/fab/jlcpcb"
    g = next(c for c in calls(proj) if c[2] == "gerbers")
    # only layers the board defines, copper first
    assert g[g.index("--layers") + 1] == "F.Cu,B.Cu,Edge.Cuts"
    d = next(c for c in calls(proj) if c[2] == "drill")
    assert "--excellon-separate-th" in d and "alternate" in d
    with zipfile.ZipFile(base / "gerbers.zip") as z:
        assert "x-Edge_Cuts.gbr" in z.namelist() and "x-PTH.drl" in z.namelist()
    m = json.loads((base / "MANIFEST.json").read_text())
    assert m["profile"] == "jlcpcb" and "gerbers.zip" in m["files"] and "upload" in m


def test_zip_is_deterministic(proj):
    fab(proj, "--for", "jlcpcb")
    a = (proj / "build/fab/jlcpcb/gerbers.zip").read_bytes()
    fab(proj, "--for", "jlcpcb")
    assert a == (proj / "build/fab/jlcpcb/gerbers.zip").read_bytes()


def test_jlcpcb_pcba_columns_and_warning(proj):
    r = fab(proj, "--for", "jlcpcb-pcba")
    assert r.returncode == 0, r.stdout + r.stderr  # a missing part number warns, it does not fail
    assert "LCSC" in r.stdout and "[warning]" in r.stdout
    base = proj / "build/fab/jlcpcb-pcba"
    assert (base / "bom.csv").read_text().splitlines()[0] == "Comment,Designator,Footprint,LCSC Part #"
    rows = list(csv.reader((base / "cpl.csv").open()))
    assert rows[0] == ["Designator", "Val", "Package", "Mid X", "Mid Y", "Rotation", "Layer"]
    assert [r[0] for r in rows[1:]] == ["R2", "R10"] and rows[1][-1] == "Bottom"  # natural order, labels mapped
    assert any("F.Paste" not in c[c.index("--layers") + 1] for c in calls(proj) if c[2] == "gerbers")


def test_oshpark_includes_board_file(proj):
    assert fab(proj, "--for", "oshpark").returncode == 0
    assert (proj / "build/fab/oshpark/board/widget.kicad_pcb").is_file()


def test_defaults_follow_project_choices(proj):
    # defaults: jlcpcb board house, digikey + lcsc distributors, home-fdm printing
    r = fab(proj)
    assert r.returncode == 0, r.stdout + r.stderr
    for n in ("jlcpcb", "digikey-bom", "lcsc-bom", "home-fdm"):
        assert (proj / "build/fab" / n / "MANIFEST.json").is_file(), n


def test_print_profile_needs_no_kicad(proj, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    r = fab(proj, "--for", "home-fdm")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (proj / "build/fab/home-fdm/parts/base.stl").stat().st_size > 0


IBOM_STUB = '''#!/bin/sh
# stands in for a Python with pcbnew: `-c "import pcbnew"` succeeds, `-m InteractiveHtmlBom...` writes the page
if [ "$1" = "-c" ]; then exit 0; fi
echo "$@" > "{log}"
dest=""; name=""
while [ $# -gt 0 ]; do
  case "$1" in --dest-dir) dest="$2";; --name-format) name="$2";; esac
  shift
done
echo "<html>ibom</html>" > "$dest/$name.html"
'''


def _fake_ibom(proj, tmp_path, monkeypatch, with_python=True):
    pkg = tmp_path / "site" / "InteractiveHtmlBom"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "site"))
    log = tmp_path / "ibom.args"
    py = tmp_path / "bin" / "ibom-python"
    py.write_text(IBOM_STUB.format(log=log))
    py.chmod(py.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("IBOM_PYTHON", str(py) if with_python else str(tmp_path / "nope"))
    return log


def test_hand_assembly_writes_interactive_bom(proj, tmp_path, monkeypatch):
    log = _fake_ibom(proj, tmp_path, monkeypatch)
    r = fab(proj, "--for", "hand-assembly")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (proj / "build/fab/hand-assembly/ibom.html").read_text().startswith("<html>")
    args = log.read_text()
    assert "InteractiveHtmlBom.generate_interactive_bom" in args and "--no-browser" in args
    assert "widget.kicad_pcb" in args and "MPN" in args
    assert "ibom.html" in (proj / "build/fab/hand-assembly/MANIFEST.json").read_text()


def test_interactive_bom_missing_pcbnew_is_a_warning(proj, tmp_path, monkeypatch):
    _fake_ibom(proj, tmp_path, monkeypatch, with_python=False)
    r = fab(proj, "--for", "hand-assembly")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pcbnew" in r.stdout + r.stderr
    assert not (proj / "build/fab/hand-assembly/ibom.html").exists()


def test_hand_assembly_is_in_the_defaults_for_hand_assembly(proj):
    r = subprocess.run([sys.executable, "./vibecad", "fab", "--list"], cwd=proj, capture_output=True, text=True)
    assert "* hand-assembly" in r.stdout


def test_board_steps_are_skipped_when_there_is_no_board(proj):
    for f in (proj / "src" / "electrical").glob("*.kicad_*"):
        f.unlink()
    r = fab(proj, "--for", "digikey-bom")
    assert r.returncode == 0, r.stderr + r.stdout
    assert "no board yet" in r.stdout or "skipped" in r.stdout


def test_hardware_toml_feeds_distributor_bom_without_a_board(proj):
    for f in (proj / "src" / "electrical").glob("*.kicad_*"):
        f.unlink()
    d = proj / "src" / "mechanical" / "purchased"
    d.mkdir(parents=True, exist_ok=True)
    (d / "hardware.toml").write_text(
        '[[part]]\ndistributor = "McMaster"\npart_number = "91290A115"\nqty = 4\ndescription = "M3 x 8 screw"\n'
        '[[part]]\ndistributor = "mcmaster"\npart_number = "PACKED"\nqty = 101\npack_qty = 100\n'
        '[[part]]\ndistributor = "amazon"\npart_number = "B0TEST"\nqty = 1\ndescription = "USB cable"\n')
    r = fab(proj, "--for", "mcmaster-bom")
    assert r.returncode == 0, r.stderr + r.stdout
    rows = list(csv.DictReader((proj / "build/fab/mcmaster-bom/bom.csv").open()))
    assert [(x["McMaster-Carr Part Number"], x["Quantity"]) for x in rows] == [("91290A115", "4"), ("PACKED", "2")]
    r = fab(proj, "--for", "digikey-bom")
    assert "skipped" in r.stdout


def test_order_notes_are_copied_into_the_package(proj, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    (proj / "docs" / "fab").mkdir(parents=True, exist_ok=True)
    (proj / "docs" / "fab" / "home-fdm.md").write_text("Print the base flat, no supports on the show face.\n")
    r = fab(proj, "--for", "home-fdm")
    assert r.returncode == 0, r.stdout + r.stderr
    base = proj / "build/fab/home-fdm"
    assert "show face" in (base / "ORDER-NOTES.md").read_text()
    m = json.loads((base / "MANIFEST.json").read_text())
    assert m["order_notes"] == "ORDER-NOTES.md" and "ORDER-NOTES.md" in m["files"]


def test_no_order_notes_means_none_in_the_manifest(proj, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    fab(proj, "--for", "home-fdm")
    base = proj / "build/fab/home-fdm"
    assert not (base / "ORDER-NOTES.md").exists()
    assert json.loads((base / "MANIFEST.json").read_text())["order_notes"] is None


def test_purchased_notes_do_not_change_part_cache_key(proj):
    sys.path.insert(0, str(proj / ".vibecad"))
    try:
        from vibecad import mechanical
    finally:
        sys.path.pop(0)
    purchased = proj / "src" / "mechanical" / "purchased"
    purchased.mkdir(parents=True, exist_ok=True)
    (purchased / "screw.step").write_text("ISO-10303-21;")
    (purchased / "note.md").write_text("a")
    (purchased / "hardware.toml").write_text("")
    names = {p.name for p in mechanical.key_inputs(proj)}
    assert "screw.step" in names and "note.md" not in names and "hardware.toml" not in names
