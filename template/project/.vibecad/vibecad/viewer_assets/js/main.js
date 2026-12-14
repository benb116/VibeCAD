// Entry point: the sidebar and tab controls, then loading the site's manifest.
import { $, renderer, scene, controls, group, overlay, caps, edges, xray, state, hash } from "./state.js";
import { resize, setProjection, fitView } from "./camera.js";
import { buildEdges } from "./selection.js";
import { updateClip } from "./section.js";
import { setMode, setScene } from "./model.js";
import { clearMeasure } from "./pointer.js";
import { watchBuilds } from "./watch.js";
import "./rotate.js";

addEventListener("resize", resize); resize();
(function tick() { controls.update(); renderer.render(scene, state.camera); requestAnimationFrame(tick); })();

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

// Board and Schematic tabs: KiCanvas (vendored, no third-party requests) on the KiCad files copied into the site.
function setTab(t) {
  const e = state.manifest.electrical || {};
  if (t !== "3d" && !(t === "board" ? e.board : (e.schematic || []).length)) t = "3d";
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
  $("p3d").hidden = t !== "3d"; $("pecad").hidden = t === "3d"; document.body.classList.toggle("ecad", t !== "3d");
  if (t === "3d") resize();
  else {
    const srcs = t === "board" ? [e.board] : e.schematic;
    $("pecad").innerHTML = `<kicanvas-embed controls="full" controlslist="nodownload" theme="kicad" ${t === "board" ? 'type="pcb"' : 'type="schematic"'}>` +
      srcs.map((u) => `<kicanvas-source src="${u}"></kicanvas-source>`).join("") + `</kicanvas-embed>`;
  }
  state.tab = t; hash();
}
document.querySelectorAll("#tabs button").forEach((b) => b.onclick = () => setTab(b.dataset.tab));

const manifest = state.manifest = await (await fetch("manifest.json", { cache: "no-store" })).json();
if (manifest.watch) watchBuilds();
const hasE = manifest.electrical && (manifest.electrical.board || (manifest.electrical.schematic || []).length);
if (hasE) $("tabs").hidden = false;
for (const s of manifest.scenes) $("scene").append(new Option(s.name + (s.diff ? "  •  changed" : ""), s.name));
const q = new URLSearchParams(location.hash.slice(1));
state.featureSel = q.get("feature");
state.mode = q.get("mode") || (manifest.scenes.some((s) => s.diff) ? "diff" : "head");
if (manifest.scenes.length) setScene(q.get("scene") || (manifest.scenes.find((s) => s.diff) || manifest.scenes[0]).name);
else { $("msg").textContent = "No mechanical models yet" + (hasE ? ": see the Board and Schematic tabs." : "."); $("msg").hidden = false; }
setTab(q.get("tab") || (manifest.scenes.length || !hasE ? "3d" : "board"));
window.__viewer = { scene, get camera() { return state.camera; }, group, edges, overlay, caps, xray };   // for tests and scripting
