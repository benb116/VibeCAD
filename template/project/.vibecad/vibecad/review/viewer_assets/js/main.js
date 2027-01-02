// Entry point: the sidebar and tab controls, then loading the site's manifest.
import * as THREE from "three";
import { $, renderer, scene, controls, group, overlay, caps, edges, xray, state, hash, redraw, setDraw } from "./state.js";
import { resize, setProjection, fitView } from "./camera.js";
import { buildEdges } from "./selection.js";
import { updateClip } from "./section.js";
import { setMode, setScene } from "./model.js";
import { clearMeasure } from "./pointer.js";
import { watchBuilds } from "./watch.js";
import { updateCube, viewFrom } from "./cube.js";
import { updateScale } from "./actual.js";
import "./rotate.js";

addEventListener("resize", resize); resize();
// Draw only when something may have changed (see redraw in state.js). Any input asks for a frame, caught before its handler
// runs; the frame is drawn after it. While the camera still moves (damping, a view cube turn) each frame asks for the next.
let frames = 0;
setDraw(() => {
  updateScale();
  if (state.tab !== "3d") return;             // the model is hidden
  frames += 1;
  if (updateCube()) redraw();
  controls.update(); renderer.render(scene, state.camera);
});
controls.addEventListener("change", redraw);
for (const type of ["pointerdown", "pointermove", "pointerup", "pointerout", "wheel", "click", "keydown", "input", "change"])
  addEventListener(type, redraw, { capture: true, passive: true });
for (const id of ["c", "cube"]) $(id).addEventListener("webglcontextrestored", redraw);
// KiCanvas loads and zooms on its own, so on its tabs the scale readout is refreshed by a slow timer.
setInterval(() => { if (state.tab !== "3d" && !document.hidden) updateScale(); }, 250);

// View preferences, kept in the browser (storage can be unavailable, e.g. blocked by its settings).
function remember(key, value) { try { localStorage.setItem(`vibecad-${key}`, value); } catch (e) {} }
function recall(key) { try { return localStorage.getItem(`vibecad-${key}`); } catch (e) { return null; } }

$("scene").onchange = (e) => setScene(e.target.value);
document.querySelectorAll("#mode button").forEach((b) => b.onclick = () => setMode(b.dataset.mode));
document.querySelectorAll("#proj button").forEach((b) => b.onclick = () => {
  setProjection(b.dataset.proj); remember("projection", b.dataset.proj); });
$("edges").onchange = () => { remember("edges", $("edges").checked ? "on" : "off"); buildEdges(); };
setProjection(recall("projection"));
$("edges").checked = recall("edges") === "on";
document.querySelectorAll("#axis button").forEach((b) => b.onclick = () => {
  state.axis = b.dataset.axis; document.querySelectorAll("#axis button").forEach((x) => x.classList.toggle("on", x === b && state.axis)); updateClip(); });
$("cut").oninput = $("flip").onchange = updateClip;
$("measure").onclick = () => { state.measuring = !state.measuring; $("measure").classList.toggle("on", state.measuring); renderer.domElement.style.cursor = state.measuring ? "crosshair" : ""; if (!state.measuring) clearMeasure(); };
$("reset").onclick = fitView;
document.querySelectorAll("#views button").forEach((b) => b.onclick = () => viewFrom(new THREE.Vector3(...b.dataset.view.split(",").map(Number))));
$("vbtoggle").onclick = () => { const c = $("viewbar").classList.toggle("collapsed"); $("vbtoggle").textContent = c ? "View ▸" : "View ▾"; remember("viewbar", c ? "collapsed" : "open"); };
if (recall("viewbar") === "collapsed") $("vbtoggle").click();

// Board and Schematic tabs: KiCanvas (vendored, no third-party requests) on the KiCad files copied into the site.
// With a base revision there is also Before (the base's files) and Changes (the pixel diff and the list of changes).
const esc = (t) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function setTab(t) {
  const e = state.manifest.electrical || {};
  if (t !== "3d" && !(t === "board" ? e.board : (e.schematic || []).length)) t = "3d";
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
  $("p3d").hidden = t !== "3d"; $("pecad").hidden = t === "3d"; document.body.classList.toggle("ecad", t !== "3d");
  state.tab = t;
  if (t === "3d") resize(); else showEcad();
  hash();
}
function showEcad() {
  const e = state.manifest.electrical || {}, t = state.tab, d = e.diff;
  const hasBase = !!(e.base && (t === "board" ? e.base.board : (e.base.schematic || []).length));
  if (!d) state.emode = "head";
  else if (!hasBase && state.emode === "base") state.emode = "diff";
  $("evers").hidden = !d;
  document.querySelectorAll("#emode button").forEach((b) => { b.classList.toggle("on", b.dataset.emode === state.emode);
    b.disabled = b.dataset.emode === "base" && !hasBase; });
  const mine = d ? d.changes.filter((c) => c.domain === t) : [];
  $("elist").innerHTML = mine.length ? mine.map((c) => `<div class="ech ${esc(c.kind)}">${esc(c.text)}</div>`).join("")
    : `<div class="mut">No ${t} changes since ${esc(d ? d.label : "the base")}.</div>`;
  if (state.emode === "diff") {
    const imgs = d.images.filter((n) => t === "board" ? n === "diff-board.png" : n.startsWith("diff-sheet-"));
    $("pecad").innerHTML = `<div id="ediff"><div class="mut" style="margin-bottom:8px">Pixel diff of the committed render: ` +
      `new ink green, removed ink red (board: changed pixels red). Switch to After or Before to inspect either side.</div>` +
      (imgs.map((n) => `<img src="electrical/${n}" alt="${n}">`).join("") || `<div class="mut">The render did not change.</div>`) + `</div>`;
    return;
  }
  const side = state.emode === "base" ? e.base : e;
  const srcs = t === "board" ? [side.board] : side.schematic;
  $("pecad").innerHTML = `<kicanvas-embed controls="full" controlslist="nodownload" theme="kicad" ${t === "board" ? 'type="pcb"' : 'type="schematic"'}>` +
    srcs.map((u) => `<kicanvas-source src="${u}"></kicanvas-source>`).join("") + `</kicanvas-embed>`;
}
document.querySelectorAll("#emode button").forEach((b) => b.onclick = () => { state.emode = b.dataset.emode; showEcad(); hash(); });
document.querySelectorAll("#tabs button").forEach((b) => b.onclick = () => setTab(b.dataset.tab));

const manifest = state.manifest = await (await fetch("manifest.json", { cache: "no-store" })).json();
if (manifest.watch) watchBuilds();
const hasE = manifest.electrical && (manifest.electrical.board || (manifest.electrical.schematic || []).length);
if (hasE) $("tabs").hidden = false;
for (const s of manifest.scenes.filter((s) => !s.pose_of)) $("scene").append(new Option(s.name + (s.diff ? "  •  changed" : ""), s.name));
const q = new URLSearchParams(location.hash.slice(1));
state.featureSel = q.get("feature");
state.emode = ["head", "base", "diff"].includes(q.get("emode")) ? q.get("emode") : (manifest.electrical && manifest.electrical.diff ? "diff" : "head");
state.mode = q.get("mode") || (manifest.scenes.some((s) => s.diff) ? "diff" : "head");
if (manifest.scenes.length) setScene(q.get("scene") || (manifest.scenes.find((s) => s.diff) || manifest.scenes[0]).name);
else { $("msg").textContent = "No mechanical models yet" + (hasE ? ": see the Board and Schematic tabs." : "."); $("msg").hidden = false; }
setTab(q.get("tab") || (manifest.scenes.length || !hasE ? "3d" : "board"));
window.__viewer = { scene, get camera() { return state.camera; }, controls, group, edges, overlay, caps, xray, redraw, get frames() { return frames; } };   // for tests and scripting; redraw() after changing the scene or camera
