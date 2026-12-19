// Part edges and part selection.
import * as THREE from "three";
import { $, HIGHLIGHT, clip, group, caps, edges, xray, state } from "./state.js";

// Edges: lines where faces meet at an angle, kept apart from the parts so picking and measuring never hit them.
const EDGE_ANGLE = 30;                        // degrees: flatter joins are the tessellation of a curve
export function buildEdges() {
  edges.clear();
  if (!$("edges").checked) return;
  group.updateMatrixWorld(true);
  group.traverse((o) => {
    if (!o.isMesh) return;
    o.geometry.userData.edges ||= new THREE.EdgesGeometry(o.geometry, EDGE_ANGLE);
    const l = new THREE.LineSegments(o.geometry.userData.edges, new THREE.LineBasicMaterial({ color: "#1f2328", transparent: true }));
    l.matrixAutoUpdate = false; l.matrix.copy(o.matrixWorld); l.userData.mesh = o; edges.add(l);
  });
  updateEdges();
}
// An edge follows its part: hidden with it, faded with it, cut with it.
export function updateEdges() {
  for (const l of edges.children) {
    const m = l.userData.mesh;
    l.visible = m.visible; l.material.opacity = 0.7 * m.material.opacity;
    l.material.clippingPlanes = state.axis ? [clip] : []; l.material.needsUpdate = true;
  }
}

// Part selection: orange on the part and its cut face, plus a faint see-through copy so enclosed parts show.
export function select(name) {
  state.selected = name === state.selected ? null : name;
  applySelection();
  const row = document.querySelector("#parts .row.sel");
  for (let g = row?.closest(".asm"); g; g = g.parentElement.closest(".asm")) g.setOpen(true);   // picked in the model: open its subassemblies
  row?.scrollIntoView({ block: "nearest" });
}
export function applySelection() {
  const { selected, axis, box } = state;
  updateEdges(); xray.clear();
  document.querySelectorAll("#parts .row").forEach((r) => r.classList.toggle("sel", r.dataset.part === selected));
  group.updateMatrixWorld(true);
  group.traverse((o) => {
    if (!o.isMesh) return;
    const on = o.userData.node === selected;
    o.userData.color ||= o.material.color.clone();
    o.material.color.copy(o.userData.color); if (on) o.material.color.set(HIGHLIGHT);
    if (!on || !o.visible || new THREE.Box3().setFromObject(o).getSize(new THREE.Vector3()).length() > 0.9 * box.getSize(new THREE.Vector3()).length()) return;
    const g = new THREE.Mesh(o.geometry, new THREE.MeshBasicMaterial({ color: HIGHLIGHT, transparent: true, opacity: 0.25,
      depthTest: false, depthWrite: false, clippingPlanes: axis ? [clip] : [] }));
    g.matrixAutoUpdate = false; g.matrix.copy(o.matrixWorld); g.renderOrder = 4; xray.add(g);
  });
  for (const part of caps.children) for (const o of part.children) if (o.userData.face) {
    o.userData.color ||= o.material.color.clone();
    o.material.color.copy(o.userData.color); if (part.userData.node === selected) o.material.color.set(HIGHLIGHT).multiplyScalar(0.7);
  }
}
