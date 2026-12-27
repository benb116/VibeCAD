Vendored three.js r170 (MIT, see LICENSE): `three.module.min.js` from `build/`, and OrbitControls,
GLTFLoader and BufferGeometryUtils from `examples/jsm/`. Vendored so the viewer is a self-contained
static folder that works offline and does not load code from a third-party CDN. To update, replace
these files with the same files from a newer `three` npm release and re-test the viewer
(`pytest tests/test_viewer_browser.py`).

Also vendored: `kicanvas.js` (KiCanvas, MIT, see LICENSE-kicanvas), the single-file build from
https://kicanvas.org/kicanvas/kicanvas.js (source: github.com/theacodes/kicanvas), used by the Board and
Schematic tabs. To update, download the same file again and re-test the viewer.

`kicanvas.js` is patched in one place: its Google Fonts stylesheet URL points at the vendored
`fonts/fonts.css` (Nunito and Material Symbols, both OFL/Apache-licensed Google Fonts, files as served
by fonts.gstatic.com), so the viewer makes no third-party requests. Redo this when updating.
