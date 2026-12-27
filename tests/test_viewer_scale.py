"""Real-size ("1:1") zoom in the viewer: the scale maths (run under node) and that the controls are wired."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ASSETS = Path(__file__).parent.parent / "template/project/.vibecad/vibecad/review/viewer_assets"

NODE = shutil.which("node")


def run_js(expr: str):
    script = f'import * as s from "{(ASSETS / "js/scale.js").as_uri()}"; console.log(JSON.stringify({expr}));'
    out = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@pytest.mark.skipif(not NODE, reason="no node")
def test_default_is_96_css_px_per_inch_and_calibration_overrides_it():
    assert run_js("s.cssPxPerMm(0, 1) * 25.4") == pytest.approx(96)
    assert run_js("s.cssPxPerMm(null, 2) * 25.4") == pytest.approx(96)
    # a card 85.6 mm wide matched at 324 CSS px at device pixel ratio 2
    cal = run_js("s.calibrationFromMatch(324, 85.6, 2)")
    assert run_js(f"s.cssPxPerMm({cal}, 2)") == pytest.approx(324 / 85.6)
    # browser zoom to 200 % (dpr 4): the same screen now has half as many CSS px per mm of real length
    assert run_js(f"s.cssPxPerMm({cal}, 4)") == pytest.approx(324 / 85.6 / 2)


@pytest.mark.skipif(not NODE, reason="no node")
def test_one_to_one_makes_a_25_4_mm_ball_96_px_in_both_projections():
    px, h, half, tan = run_js("[s.cssPxPerMm(0, 1), 800, 40, Math.tan(35 * Math.PI / 360)]")[0], 800, 40, 0.3153
    # orthographic: the view is h / px mm tall, so 25.4 mm is 96 px
    zoom = run_js(f"s.orthoZoom({half}, {h}, {px})")
    assert run_js(f"s.orthoPxPerMm({half}, {zoom}, {h}) * 25.4") == pytest.approx(96)
    # perspective: at the distance chosen, the plane through the target is at 96 px per 25.4 mm
    dist = run_js(f"s.perspectiveDistance({h}, {px}, {tan})")
    assert run_js(f"s.perspectivePxPerMm({dist}, {h}, {tan}) * 25.4") == pytest.approx(96)


@pytest.mark.skipif(not NODE, reason="no node")
def test_labels_and_units():
    assert run_js("[s.scaleLabel(3.78, 3.78), s.scaleLabel(7.56, 3.78), s.scaleLabel(0.945, 3.78)]") == ["1:1", "2:1", "1:4"]
    assert run_js('[s.formatLength(25.4, "in"), s.formatLength(25.4, "mm")]') == ["1.000 in", "25.40 mm"]


def test_controls_are_wired():
    html = (ASSETS / "index.html").read_text()
    for el in ("actual", "calibrate", "calib", "calscale", "calsave", "calreset", "units", "scale"):
        assert f'id="{el}"' in html
    main = (ASSETS / "js/main.js").read_text()
    assert "actual.js" in main and "updateScale" in main
    assert "localStorage" in (ASSETS / "js/actual.js").read_text()


def test_view_controls_float_over_the_viewport_not_in_the_sidebar():
    html = (ASSETS / "index.html").read_text()
    side, rest = html.split("</aside>")
    bar = rest.split('id="viewbar"')[1].split('id="p3d"')[0]
    for el in ("proj", "edges", "measure", "reset", "actual", "calibrate", "units", "views"):
        assert f'id="{el}"' not in side and f'id="{el}"' in bar
    assert 'id="axis"' in side                     # the section slider and the model tree stay in the sidebar
