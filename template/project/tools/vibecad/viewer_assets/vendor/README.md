Vendored three.js r170 (MIT, see LICENSE): `three.module.min.js` from `build/`, and OrbitControls,
GLTFLoader and BufferGeometryUtils from `examples/jsm/`. Vendored so the viewer is a self-contained
static folder that works offline and does not load code from a third-party CDN. To update, replace
these files with the same files from a newer `three` npm release and re-test the viewer
(`pytest tests/test_viewer_browser.py`).
