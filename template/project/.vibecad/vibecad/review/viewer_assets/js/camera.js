// Camera: canvas size, perspective or parallel projection, fitting the view to the model.
import * as THREE from "three";
import { $, TAN, renderer, perspective, parallel, controls, state, redraw } from "./state.js";

let aspect = 1;

export function resize() {
  const m = $("c").parentElement; renderer.setSize(m.clientWidth, m.clientHeight, false);
  aspect = m.clientWidth / m.clientHeight; updateFrustum(); redraw();   // resizing clears the canvas
}
function updateFrustum() {
  const { halfH } = state;
  perspective.aspect = aspect; perspective.updateProjectionMatrix();
  Object.assign(parallel, { left: -halfH * aspect, right: halfH * aspect, top: halfH, bottom: -halfH }); parallel.updateProjectionMatrix();
}
// Switch cameras, keeping the viewing direction and the size of what is at the orbit target.
export function setProjection(name) {
  const { camera, box } = state;
  const next = name === "parallel" ? parallel : perspective;
  document.querySelectorAll("#proj button").forEach((b) => b.classList.toggle("on", b.dataset.proj === (next === parallel ? "parallel" : "perspective")));
  if (next === camera) return;
  const offset = camera.position.clone().sub(controls.target);
  if (next === parallel) {
    state.halfH = offset.length() * TAN; parallel.zoom = 1;
    // Distance does not change the size here, so stand well back: nothing gets cut off by the near plane.
    offset.setLength(Math.max(offset.length(), (box.isEmpty() ? 0 : box.getSize(new THREE.Vector3()).length()) * 5));
  } else offset.setLength(state.halfH / parallel.zoom / TAN);
  next.position.copy(controls.target).add(offset); next.up.copy(camera.up); next.near = camera.near; next.far = camera.far;
  state.camera = controls.object = next;
  updateFrustum(); controls.update();
}

export function fitView() {
  const { camera, box } = state;
  const c = box.getCenter(new THREE.Vector3()), r = box.getSize(new THREE.Vector3()).length() / 2 || 1;
  controls.target.copy(c);
  const dist = r * (camera === parallel ? 10 : 3.6);
  camera.position.copy(c).add(new THREE.Vector3(1, -1.4, 0.9).normalize().multiplyScalar(dist));
  state.halfH = r * 3.6 * TAN; parallel.zoom = 1;
  for (const cam of [perspective, parallel]) { cam.up.set(0, 0, 1); cam.near = r / 100; cam.far = r * 100; }
  updateFrustum();
}
