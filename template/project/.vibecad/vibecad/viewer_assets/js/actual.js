// Real size: "1:1" shows the model at its true size on screen (a 25.4 mm ball is one inch across), and a calibration
// against a bank card makes that exact for this screen. Also the length unit (mm or in) and the live scale readout.
// Limits: the browser only knows 96 CSS px per inch, so without a calibration "1:1" is exact only on a screen that is
// really 96 ppi at 100 % browser zoom. A calibration is per screen; calibrate again on another monitor.
import { $, TAN, perspective, parallel, controls, state } from "./state.js";
import { cssPxPerMm, calibrationFromMatch, orthoZoom, perspectiveDistance, orthoPxPerMm, perspectivePxPerMm, scaleLabel, CARD_MM, UNITS } from "./scale.js";

function remember(key, value) { try { localStorage.setItem(`vibecad-${key}`, value); } catch (e) {} }
function recall(key) { try { return localStorage.getItem(`vibecad-${key}`); } catch (e) { return null; } }

export const units = { current: UNITS[recall("units")] ? recall("units") : "mm" };
export const realPxPerMm = () => cssPxPerMm(recall("calibration"), devicePixelRatio);   // CSS px per mm of the real thing

// Show the 3D model at real size: orthographic zoom, or the camera's distance, so the plane through the orbit target is 1:1.
export function actualSize3d() {
  const h = $("c").clientHeight, px = realPxPerMm();
  if (!h) return;
  const { camera } = state;
  if (camera === parallel) { parallel.zoom = orthoZoom(state.halfH, h, px); parallel.updateProjectionMatrix(); }
  else {
    const dir = camera.position.clone().sub(controls.target); if (!dir.lengthSq()) dir.set(1, -1.4, 0.9);
    dir.normalize();
    camera.position.copy(controls.target).addScaledVector(dir, perspectiveDistance(h, px, TAN));
  }
  controls.update();
}
// KiCanvas (vendored) keeps its viewer on the app element inside the embed's shadow root. Its camera zoom is CSS px per mm
// of the board or sheet, so the zoom is the figure itself.
const ecadViewer = () => document.querySelector("#pecad kicanvas-embed")?.shadowRoot?.querySelector("kc-board-app, kc-schematic-app")?.viewer;
function actualSizeEcad() {
  const v = ecadViewer();
  if (!v || !v.viewport) return;
  v.viewport.camera.zoom = realPxPerMm(); v.draw();
}
export function actualSize() { state.tab === "3d" ? actualSize3d() : actualSizeEcad(); }

// On-screen pixels per mm at the orbit target (3D) or on the sheet (Board, Schematic).
function shownPxPerMm() {
  if (state.tab !== "3d") { const v = ecadViewer(); return v?.viewport ? v.viewport.camera.zoom : 0; }
  const h = $("c").clientHeight;
  return state.camera === parallel ? orthoPxPerMm(state.halfH, parallel.zoom, h)
    : perspectivePxPerMm(state.camera.position.distanceTo(controls.target), h, TAN);
}
let shown = "";
export function updateScale() {
  const t = scaleLabel(shownPxPerMm(), realPxPerMm());
  if (t !== shown) { shown = t; $("scale").textContent = t ? `Scale ${t}` : ""; $("scale").classList.toggle("on", t === "1:1"); }
}

$("actual").onclick = actualSize;
document.querySelectorAll("#units button").forEach((b) => b.onclick = () => {
  units.current = b.dataset.unit; remember("units", units.current); showUnits(); document.dispatchEvent(new Event("vibecad-units")); });
function showUnits() { document.querySelectorAll("#units button").forEach((b) => b.classList.toggle("on", b.dataset.unit === units.current)); }
showUnits();

// Calibration: a card-shaped box on screen; stretch it to match a real bank card held against the screen.
const slider = $("calscale");
function sizeCard() {
  const f = +slider.value;
  $("calcard").style.width = `${CARD_MM[0] * realPxPerMm() * f}px`; $("calcard").style.height = `${CARD_MM[1] * realPxPerMm() * f}px`;
}
$("calibrate").onclick = () => { slider.value = 1; $("calib").hidden = false; sizeCard(); };
slider.oninput = sizeCard;
$("calcancel").onclick = () => { $("calib").hidden = true; };
$("calreset").onclick = () => { try { localStorage.removeItem("vibecad-calibration"); } catch (e) {} $("calib").hidden = true; };
$("calsave").onclick = () => {
  remember("calibration", calibrationFromMatch($("calcard").getBoundingClientRect().width, CARD_MM[0], devicePixelRatio));
  $("calib").hidden = true; actualSize();
};
