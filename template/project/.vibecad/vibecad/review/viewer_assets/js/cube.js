// View cube: a small cube in the corner that shows the camera's orientation and, when clicked, turns the view to
// one of 26 directions: the 6 faces (Front, Back, Left, Right, Top, Bottom), the 12 edges and the 8 corners (isometric).
// It draws on its own small canvas with its own renderer; the model's scene and camera are untouched.
import * as THREE from "three";
import { $, controls, state, redraw } from "./state.js";

const SIZE = 128, CUT = 0.62;                  // canvas size in px; a face's centre spans -CUT..CUT of the cube's half-width
// Face names by outward normal in the CAD frame (Z up, front is the -Y side; the default view looks at front/right/top).
const LABEL = { "1,0,0": "Right", "-1,0,0": "Left", "0,1,0": "Back", "0,-1,0": "Front", "0,0,1": "Top", "0,0,-1": "Bottom" };

const css = getComputedStyle(document.body);
const ink = css.color, face = css.getPropertyValue("--panel").trim() || "#fff", accent = css.getPropertyValue("--acc").trim() || "#0969da";
const line = css.getPropertyValue("--line").trim() || "#888";

function labelTexture(text) {
  const c = document.createElement("canvas"); c.width = c.height = 128;
  const g = c.getContext("2d");
  g.fillStyle = face; g.fillRect(0, 0, 128, 128);
  g.fillStyle = ink; g.font = "700 38px system-ui, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
  g.fillText(text, 64, 66);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}
// Which way a face's label reads upright: sides have Z up; the top has Y up; the bottom has Y down (as in the views below).
function faceIndex(n) { return n[0] ? (n[0] > 0 ? 0 : 1) : n[1] ? (n[1] > 0 ? 2 : 3) : (n[2] > 0 ? 4 : 5); }   // BoxGeometry's group order

const scene = new THREE.Scene();
const cam = new THREE.OrthographicCamera(-1.8, 1.8, 1.8, -1.8, 0.1, 20);
const renderer = new THREE.WebGLRenderer({ canvas: $("cube"), antialias: true, alpha: true });
renderer.setPixelRatio(devicePixelRatio); renderer.setSize(SIZE, SIZE, false);
const picks = [], plain = new THREE.MeshBasicMaterial({ color: face }), hover = new THREE.MeshBasicMaterial({ color: accent });
const cut = [[-1, -CUT], [-CUT, CUT], [CUT, 1]];
for (const i of [0, 1, 2]) for (const j of [0, 1, 2]) for (const k of [0, 1, 2]) {
  const n = [i - 1, j - 1, k - 1];
  if (!n[0] && !n[1] && !n[2]) continue;
  const [a, b, c] = [i, j, k].map((v, d) => cut[v]);
  const geo = new THREE.BoxGeometry(a[1] - a[0], b[1] - b[0], c[1] - c[0]);
  const name = LABEL[n.join(",")];
  const mats = [0, 1, 2, 3, 4, 5].map(() => plain);
  if (name) { const m = new THREE.MeshBasicMaterial({ map: labelTexture(name) }); mats[faceIndex(n)] = m; }
  const mesh = new THREE.Mesh(geo, mats);
  mesh.position.set((a[0] + a[1]) / 2, (b[0] + b[1]) / 2, (c[0] + c[1]) / 2);
  mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: line })));
  mesh.userData = { dir: new THREE.Vector3(...n).normalize(), plain: mats.slice(), hover: mats.map(() => hover), face: !!name };
  scene.add(mesh); picks.push(mesh);
}

// The view for a direction: the camera on that side looking at the target, Z up, except from straight above or below.
function viewQuaternion(dir) {
  const up = Math.abs(dir.z) > 0.99 ? new THREE.Vector3(0, Math.sign(dir.z), 0) : new THREE.Vector3(0, 0, 1);
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().lookAt(dir, new THREE.Vector3(), up));
}

// Turn the camera about the target to the direction `dir` (a THREE.Vector3 on the viewer's side), keeping its distance.
let anim = null;
export function viewFrom(dir, ms = 350) {
  const cam = state.camera, d = dir.clone().normalize();
  anim = { from: cam.quaternion.clone(), to: viewQuaternion(d), dist: cam.position.distanceTo(controls.target), t0: performance.now(), ms };
  redraw();
}
export const stopTurn = () => { anim = null; };
const canvas = controls.domElement;
for (const t of ["pointerdown", "wheel"]) canvas.addEventListener(t, stopTurn, { passive: true });

const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), el = $("cube");
let over = null;
function pick(e) {
  const r = el.getBoundingClientRect();
  ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, cam);
  const hit = ray.intersectObjects(picks, false)[0];
  return hit ? hit.object : null;
}
function highlight(m) {
  if (m === over) return;
  if (over) paint(over, false);
  over = m;
  if (m) paint(m, true);
  el.style.cursor = m ? "pointer" : "";
}
// Edges and corners turn to the accent colour; a face keeps its label and is tinted.
function paint(m, on) {
  if (m.userData.face) m.userData.plain.forEach((x) => x !== plain && x.color.set(on ? "#9cc7ff" : "#ffffff"));
  else m.material = on ? m.userData.hover : m.userData.plain;
}
el.addEventListener("pointermove", (e) => highlight(pick(e)));
el.addEventListener("pointerleave", () => highlight(null));
el.addEventListener("click", (e) => { const m = pick(e); if (m) viewFrom(m.userData.dir); });

function orient() {
  const { camera } = state;
  cam.position.copy(camera.position).sub(controls.target).normalize().multiplyScalar(6);
  cam.up.copy(camera.up); cam.lookAt(0, 0, 0);
}
// Called for each frame drawn: advance the turn, then show the cube from where the camera is. True while the turn runs.
export function updateCube() {
  const camera = state.camera;
  if (anim) {
    const k = Math.min(1, (performance.now() - anim.t0) / anim.ms), s = k * k * (3 - 2 * k);
    camera.quaternion.slerpQuaternions(anim.from, anim.to, s);
    camera.up.set(0, 1, 0).applyQuaternion(camera.quaternion);
    camera.position.set(0, 0, anim.dist).applyQuaternion(camera.quaternion).add(controls.target);
    if (k >= 1) anim = null;
  }
  orient();
  renderer.render(scene, cam);
  return !!anim;
}
// Where the middle of a face, edge or corner (given by its direction, e.g. 1,-1,0) is on the cube's canvas, in CSS px; for tests.
function screenOf(dir) {
  orient(); cam.updateMatrixWorld();         // the frame that shows the latest view may not be drawn yet
  const v = new THREE.Vector3(Math.sign(dir.x) * 0.8, Math.sign(dir.y) * 0.8, Math.sign(dir.z) * 0.8).project(cam);
  return [(v.x + 1) / 2 * SIZE, (1 - v.y) / 2 * SIZE];
}
window.__viewCube = { viewFrom, screenOf, get busy() { return !!anim; } };   // for tests
