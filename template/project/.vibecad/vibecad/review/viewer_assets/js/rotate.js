// Free rotation about all three screen axes: drag turns the model, Alt-drag rolls it, arrow keys turn it in steps.
// OrbitControls still pans and zooms; its own rotation keeps Z up and stops at the poles.
import * as THREE from "three";
import { renderer, controls, state } from "./state.js";
import { hitAt } from "./pointer.js";
import { stopTurn } from "./cube.js";

const canvas = renderer.domElement;
const q = new THREE.Quaternion(), axis = new THREE.Vector3();
controls.enableRotate = false;

// The centre of rotation: the model point under the pointer when the drag starts (as in SolidWorks), else the orbit target.
const pivot = new THREE.Vector3(), centre = new THREE.Vector3();

// Turn the camera, its up direction and the orbit target about an axis given in the camera's own frame, around a point.
// The target turns with the camera, so it stays on the view axis and the view does not jump.
function turn(about, x, y, z, angle) {
  centre.copy(about);                                       // `about` may be the target itself, which moves below
  const camera = state.camera;
  q.setFromAxisAngle(axis.set(x, y, z).applyQuaternion(camera.quaternion), angle);
  camera.position.sub(centre).applyQuaternion(q).add(centre);
  controls.target.sub(centre).applyQuaternion(q).add(centre);
  camera.up.applyQuaternion(q);
  camera.lookAt(controls.target);
}

const down = new Set();                       // pointers on the canvas; two or more is pinch and pan
let last = null;                              // the rotating pointer's previous position
canvas.addEventListener("pointerdown", (e) => {
  down.add(e.pointerId);
  const rotates = down.size === 1 && e.button === 0 && !(e.ctrlKey || e.metaKey || e.shiftKey);   // with a modifier: pan
  last = rotates ? [e.clientX, e.clientY] : null;
  if (rotates) pivot.copy((hitAt(e) || { point: controls.target }).point);   // empty space: keep the current target
});
canvas.addEventListener("pointermove", (e) => {
  if (!last || !down.has(e.pointerId)) return;
  const [x, y] = [e.clientX, e.clientY], [px, py] = last;
  last = [x, y];
  if (e.altKey) {                             // the model follows the pointer around the middle of the view
    const r = canvas.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const a = Math.atan2(cy - y, x - cx) - Math.atan2(cy - py, px - cx);
    turn(controls.target, 0, 0, 1, -Math.atan2(Math.sin(a), Math.cos(a)));                                       // shortest way round
  } else {                                    // a drag the height of the view is a full turn
    const k = 2 * Math.PI / canvas.clientHeight;
    turn(pivot, 0, 1, 0, -(x - px) * k);
    turn(pivot, 1, 0, 0, -(y - py) * k);
  }
});
for (const type of ["pointerup", "pointercancel"]) canvas.addEventListener(type, (e) => { down.delete(e.pointerId); last = null; });

// Arrow keys turn the model 15° about the orbit target, the way a drag in the arrow's direction does.
const STEP = THREE.MathUtils.degToRad(15);
const ARROWS = { ArrowLeft: [0, 1, 1], ArrowRight: [0, 1, -1], ArrowUp: [1, 0, 1], ArrowDown: [1, 0, -1] };   // camera x, camera y, sign
addEventListener("keydown", (e) => {
  const key = ARROWS[e.key];
  if (!key || state.tab !== "3d" || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;     // leave browser shortcuts alone
  if (e.target.closest?.("select, textarea, input:not([type=checkbox])")) return;                 // the arrows belong to the field
  e.preventDefault();
  stopTurn();                                                                                     // a view cube turn still running
  turn(controls.target, key[0], key[1], 0, key[2] * STEP);
});
