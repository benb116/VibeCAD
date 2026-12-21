// Clicks on the model: picking a part, and measuring.
import * as THREE from "three";
import { $, HIGHLIGHT, renderer, clip, group, markers, state } from "./state.js";
import { select } from "./selection.js";
import { units } from "./actual.js";
import { formatLength } from "./scale.js";

// The first visible point of the model under the pointer. In a section, a first hit on a back face
// means the click landed on that part's cut face.
const ray = new THREE.Raycaster();
export function hitAt(e) {
  const r = renderer.domElement.getBoundingClientRect();
  ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), state.camera);
  return ray.intersectObjects(group.children, true).find((h) => h.object.visible && (!state.axis || clip.distanceToPoint(h.point) >= 0));
}

let down = null;
renderer.domElement.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
renderer.domElement.addEventListener("pointerup", (e) => {
  if (state.measuring || e.button !== 0 || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
  const hit = hitAt(e);
  select(hit ? hit.object.userData.node : null);
});
addEventListener("keydown", (e) => { if (e.key === "Escape" && state.selected) select(null); });

// Measure: two clicks on the model give the straight-line distance in mm.
let pts = [], showMeasure = null;
document.addEventListener("vibecad-units", () => { if (showMeasure && !$("hud").hidden) showMeasure(); });
export function clearMeasure() { pts = []; showMeasure = null; markers.clear(); $("hud").hidden = true; }
renderer.domElement.addEventListener("click", (e) => {
  if (!state.measuring) return;
  const hit = hitAt(e);
  if (!hit) return;
  if (pts.length >= 2) clearMeasure();
  pts.push(hit.point.clone());
  const size = state.box.getSize(new THREE.Vector3()).length() / 150;
  const m = new THREE.Mesh(new THREE.SphereGeometry(size, 12, 8), new THREE.MeshBasicMaterial({ color: HIGHLIGHT, depthTest: false }));
  m.position.copy(hit.point); m.renderOrder = 10; markers.add(m);
  if (pts.length === 2) {
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: HIGHLIGHT, depthTest: false }));
    line.renderOrder = 10; markers.add(line);
    const d = pts[0].distanceTo(pts[1]), v = pts[1].clone().sub(pts[0]);
    showMeasure = () => { const f = (x) => formatLength(Math.abs(x), units.current);
      $("hud").textContent = `${formatLength(d, units.current)}   (Δx ${f(v.x)}, Δy ${f(v.y)}, Δz ${f(v.z)})`; };
    showMeasure(); $("hud").hidden = false;
  }
});
