"""The viewer zooms toward the pointer (SolidWorks style), in both camera modes."""
from pathlib import Path

ASSETS = Path(__file__).parent.parent / "template/project/.vibecad/vibecad/viewer_assets"


def test_zoom_to_cursor_enabled_and_supported():
    assert "controls.zoomToCursor = true" in (ASSETS / "js/state.js").read_text()
    # the vendored OrbitControls must implement it, for perspective and orthographic cameras
    orbit = (ASSETS / "vendor/addons/controls/OrbitControls.js").read_text()
    assert "zoomToCursor" in orbit and "isOrthographicCamera" in orbit
