"""Runs only where kicad-cli exists (the dev image in CI): the real KiCad steps on the example board."""
import shutil
import subprocess
import sys

import pytest
from conftest import ANSWER_SETS, overlay_example, render

pytestmark = pytest.mark.skipif(not shutil.which("kicad-cli"), reason="kicad-cli not installed")


def test_kicad_exports_on_example(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    overlay_example(dst)
    for step in ("schematic-pdf", "board-step", "renders"):
        r = subprocess.run([sys.executable, "./vibecad", "electrical", "--only", step], cwd=dst, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
    assert (dst / "src/electrical/generated/board.step").stat().st_size > 0
    r = subprocess.run([sys.executable, "./vibecad", "mechanical", "--render"], cwd=dst, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_fab_profiles_on_example(tmp_path):
    import zipfile

    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    overlay_example(dst)
    r = subprocess.run([sys.executable, "./vibecad", "fab", "--for", "jlcpcb", "--for", "jlcpcb-pcba", "--for", "digikey-bom"],
                       cwd=dst, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    with zipfile.ZipFile(dst / "build/fab/jlcpcb/gerbers.zip") as z:
        names = z.namelist()
    assert any(n.endswith(".gm1") or "Edge" in n for n in names), names
    assert any(n.endswith("PTH.drl") for n in names), names
    assert (dst / "build/fab/jlcpcb-pcba/cpl.csv").is_file() and (dst / "build/fab/digikey-bom/bom.csv").is_file()
