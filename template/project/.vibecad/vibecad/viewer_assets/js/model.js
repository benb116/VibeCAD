// Loading the model on show, the parts list, and choosing the scene and version.
import * as THREE from "three";
import { $, MM, clip, group, caps, edges, xray, loader, state, nameOf, hash } from "./state.js";
import { fitView } from "./camera.js";
import { buildEdges, select, applySelection } from "./selection.js";
import { buildCaps, placeCaps, updateClip } from "./section.js";
import { drawFeatures, applyFeature } from "./features.js";
import { clearMeasure } from "./pointer.js";
import { restoreView } from "./watch.js";

const PALETTE = ["#8aa4c8", "#c88a8a", "#8ac89a", "#c8bd8a", "#a98ac8", "#8ac3c8"];
const COLORS = { added: "#2da44e", removed: "#d1242f", context: "#b8bec6" };
let fitted = null;                            // model the view was last fitted to

function material(color, opts = {}) {
  return new THREE.MeshStandardMaterial({ color, roughness: 0.6, metalness: 0.05, side: THREE.DoubleSide,
    clippingPlanes: state.axis ? [clip] : [], polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1, ...opts });  // offset: edges draw on top
}

let swatches = {};                            // part -> the first colour of its own, set by load()
function nodeColor(name, i) {
  if (state.mode === "diff") return COLORS[name] || COLORS.context;
  return swatches[name] || PALETTE[i % PALETTE.length];
}

async function load() {
  group.clear(); caps.clear(); edges.clear(); xray.clear(); clearMeasure();
  const { current: s, mode, manifest } = state, url = `models/${mode}/${s.name}.glb${manifest.watch || manifest.build ? `?b=${manifest.watch || manifest.build}` : ""}`;
  $("msg").textContent = "Loading…"; $("msg").hidden = false;
  let gltf;
  try { gltf = await loader.loadAsync(url); } catch (e) { $("msg").textContent = `No ${mode === "base" ? "before" : mode === "diff" ? "changes" : "after"} model for ${s.name}.`; return; }
  $("msg").hidden = true;
  const root = gltf.scene; root.scale.setScalar(MM); group.add(root);
  // The exporter adds a Z-up to Y-up rotation on the scene node; undo it to stay in the CAD frame.
  root.traverse((o) => { if (o.name === s.name && o !== root) o.quaternion.identity(); });
  swatches = {};
  root.traverse((o) => {
    if (!o.isMesh) return;
    const top = nameOf(o), i = Math.max(0, s.nodes.indexOf(top));
    o.userData.node = top;
    // A colour set in build123d arrives as a glTF material; an uncoloured shape gets the loader's default one.
    const own = gltf.parser.associations.get(o.material)?.materials === undefined ? null : `#${o.material.color.getHexString()}`;
    if (own) swatches[top] ||= own;
    const c = state.mode === "diff" ? nodeColor(top, i) : own || PALETTE[i % PALETTE.length];
    o.material = material(c, state.mode === "diff" && top === "context" ? { transparent: true, opacity: 0.22, depthWrite: false } : {});
    o.visible = !state.hidden.has(top);
  });
  root.updateMatrixWorld(true);
  state.box = new THREE.Box3().setFromObject(root);
  if (fitted !== s.name) { fitView(); fitted = s.name; }   // After / Before / Changes keep the view
  drawParts(); buildCaps(); buildEdges(); updateClip(); drawFeatures(); applyFeature(); restoreView();
}

function drawParts() {
  const { mode, current, hidden } = state;
  const el = $("parts"); el.innerHTML = "";
  const names = mode === "diff" ? ["context", "added", "removed"] : current.nodes;
  names.forEach((n, i) => {
    const l = document.createElement("div"); l.className = "row"; l.dataset.part = n;
    const cb = Object.assign(document.createElement("input"), { type: "checkbox", checked: !hidden.has(n) });
    cb.onchange = () => { cb.checked ? hidden.delete(n) : hidden.add(n); group.traverse((o) => { if (o.userData.node === n) o.visible = cb.checked; }); placeCaps(); applySelection(); };
    const sw = document.createElement("span"); sw.className = "sw"; sw.style.background = nodeColor(n, i);
    const t = Object.assign(document.createElement("span"), { className: "pname", textContent: n });
    t.onclick = sw.onclick = () => select(n);
    l.append(cb, sw, t); el.append(l);
  });
}

export function setMode(m) {
  const { current } = state;
  if (!current) return;                       // no mechanical models
  if (m === "base" && !current.base || m === "diff" && !current.diff) m = "head";
  if (m === "head" && !current.head) m = current.base ? "base" : "head";
  state.mode = m;
  document.querySelectorAll("#mode button").forEach((b) => { b.classList.toggle("on", b.dataset.mode === m);
    b.disabled = (b.dataset.mode === "base" && !current.base) || (b.dataset.mode === "diff" && !current.diff) || (b.dataset.mode === "head" && !current.head && !current.base); });
  $("legend").innerHTML = m === "diff" ? `<span class="add">■ added</span> &nbsp; <span class="del">■ removed</span> &nbsp; ■ unchanged (faded)` : "";
  hash(); load();
}

export function setScene(name) {
  const { manifest } = state;
  const current = state.current = manifest.scenes.find((s) => s.name === name) || manifest.scenes[0];
  $("scene").value = current.name; state.hidden.clear(); state.selected = null;
  if (!(current.features || []).some((f) => f.name === state.featureSel)) state.featureSel = null;
  const ch = current.changes || [];
  $("changes").innerHTML = ch.length ? `<h2>Changes since ${manifest.base || "the base"}</h2>` + ch.map((c) =>
    `<div>${c.node}: ${c.kind === "moved" ? `moved ${c.moved_mm} mm` : c.kind} <span class="add">+${c.added_mm3} mm³</span> <span class="del">−${c.removed_mm3} mm³</span></div>`).join("") : "";
  setMode(state.mode);
}
