// Section view: the clipping plane and the filled cut faces.
import * as THREE from "three";
import { $, clip, group, overlay, caps, state } from "./state.js";
import { applySelection } from "./selection.js";

// Section caps (stencil buffer): per part, count back faces up and front faces down behind the cut;
// pixels left non-zero are inside the solid, so fill them on the cut plane.
export function buildCaps() {
  caps.clear();
  const parts = new Map();
  group.updateMatrixWorld(true);
  group.traverse((o) => { if (o.isMesh && !(state.mode === "diff" && o.userData.node === "context"))
    parts.set(o.userData.node, [...(parts.get(o.userData.node) || []), o]); });
  let order = 1;
  for (const [name, meshes] of parts) {
    const part = new THREE.Group(); part.userData.node = name; caps.add(part);
    for (const mesh of meshes) for (const [side, op] of [[THREE.BackSide, THREE.IncrementWrapStencilOp], [THREE.FrontSide, THREE.DecrementWrapStencilOp]]) {
      const m = new THREE.MeshBasicMaterial({ side, clippingPlanes: [clip], colorWrite: false, depthWrite: false, depthTest: false,
        stencilWrite: true, stencilFunc: THREE.AlwaysStencilFunc, stencilFail: op, stencilZFail: op, stencilZPass: op });
      const s = new THREE.Mesh(mesh.geometry, m); s.matrixAutoUpdate = false; s.matrix.copy(mesh.matrixWorld); s.renderOrder = order; part.add(s);
    }
    const color = meshes[0].material.color.clone().multiplyScalar(0.6);
    const face = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide,
      stencilWrite: true, stencilRef: 0, stencilFunc: THREE.NotEqualStencilFunc,
      stencilFail: THREE.ReplaceStencilOp, stencilZFail: THREE.ReplaceStencilOp, stencilZPass: THREE.ReplaceStencilOp }));
    face.userData.face = true; face.renderOrder = order + 0.5; face.onAfterRender = (r) => r.clearStencil(); part.add(face);
    order += 1;
  }
}
export function placeCaps() {
  const { axis, box, hidden } = state;
  caps.visible = !!axis;
  if (!axis) return;
  const size = box.getSize(new THREE.Vector3()).length() * 2, centre = box.getCenter(new THREE.Vector3());
  for (const part of caps.children) {
    part.visible = !hidden.has(part.userData.node);
    for (const o of part.children) if (o.userData.face) {
      clip.projectPoint(centre, o.position); o.scale.setScalar(size);
      o.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), clip.normal);
    }
  }
}

export function updateClip() {
  const { axis, box } = state;
  for (const g of [group, overlay]) g.traverse((o) => { if (o.isMesh) { o.material.clippingPlanes = axis ? [clip] : []; o.material.needsUpdate = true; } });
  $("cut").disabled = $("flip").disabled = !axis;
  if (!axis) { placeCaps(); applySelection(); return; }
  const i = { x: 0, y: 1, z: 2 }[axis], lo = box.min.getComponent(i), hi = box.max.getComponent(i);
  const d = lo + (hi - lo) * Number($("cut").value), sign = $("flip").checked ? -1 : 1;
  clip.normal.set(0, 0, 0).setComponent(i, -sign); clip.constant = sign * d;
  placeCaps(); applySelection();
}
