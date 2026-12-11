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
        r = subprocess.run([sys.executable, "tools/build", "electrical", "--only", step], cwd=dst, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
    assert (dst / "generated/board.step").stat().st_size > 0
    r = subprocess.run([sys.executable, "tools/build", "mechanical", "--render"], cwd=dst, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
