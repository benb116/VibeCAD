// Named features: the geometry a name in the part's design-intent note stands for, drawn over the part.
import * as THREE from "three";
import { $, MM, HIGHLIGHT, clip, group, overlay, loader, state, hash, redraw } from "./state.js";
import { updateEdges } from "./selection.js";

export function drawFeatures() {
  const fs = state.current.features || [], el = $("features"); el.innerHTML = "";
  $("featuresec").hidden = !fs.length;
  fs.forEach((f) => {
    const b = document.createElement("button"); b.className = "feat" + (f.name === state.featureSel ? " on" : "");
    b.textContent = f.name; b.dataset.feature = f.name;
    if (f.touched) { const t = document.createElement("span"); t.className = "tch"; t.textContent = "changed"; b.append(t); }
    b.onclick = () => { state.featureSel = state.featureSel === f.name ? null : f.name; drawFeatures(); applyFeature(); hash(); };
    el.append(b);
  });
}
const featureGltf = {};
export async function applyFeature() {
  overlay.clear();
  const { current, mode, manifest } = state;
  const fs = current.features || [], i = fs.findIndex((f) => f.name === state.featureSel);
  const dim = i >= 0;
  group.traverse((o) => {
    if (!o.isMesh) return;
    const ctx = mode === "diff" && o.userData.node === "context", m = o.material;
    m.transparent = dim || ctx; m.opacity = dim ? 0.3 : ctx ? 0.22 : 1; m.depthWrite = !(dim || ctx); m.needsUpdate = true;
  });
  updateEdges();
  if (i < 0) return;
  const url = `models/head/${current.name}.features.glb${manifest.watch || manifest.build ? `?b=${manifest.watch || manifest.build}` : ""}`;
  try { featureGltf[url] = featureGltf[url] || await loader.loadAsync(url); } catch (e) { return; }
  const root = featureGltf[url].scene.clone(true);
  root.scale.setScalar(MM); root.traverse((o) => { if (o.name === state.current.name && o !== root) o.quaternion.identity(); });
  root.traverse((o) => {
    if (!o.isMesh) return;
    let n = o; while (n.parent && n.parent.type !== "Scene" && n.parent.name !== state.current.name) n = n.parent;
    o.visible = n.name === `f${i}`;
    o.material = new THREE.MeshBasicMaterial({ color: HIGHLIGHT, transparent: true, opacity: 0.8, depthTest: false, side: THREE.DoubleSide,
      clippingPlanes: state.axis ? [clip] : [] });
    o.renderOrder = 5;
  });
  overlay.add(root); redraw();
}
