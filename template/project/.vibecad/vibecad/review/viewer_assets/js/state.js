// What the modules share: the three.js scene, the state of the view and the page URL.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

export const $ = (id) => document.getElementById(id);
export const MM = 1000;                       // glTF is in metres, the design in millimetres
export const HIGHLIGHT = "#f59e0b";           // selected part, named feature, measurement

export const renderer = new THREE.WebGLRenderer({ canvas: $("c"), antialias: true, stencil: true });
renderer.setPixelRatio(devicePixelRatio);
renderer.localClippingEnabled = true;
export const scene = new THREE.Scene();
scene.background = new THREE.Color(getComputedStyle(document.body).backgroundColor);
export const FOV = 35, TAN = Math.tan(THREE.MathUtils.degToRad(FOV / 2));
export const perspective = new THREE.PerspectiveCamera(FOV, 1, 0.1, 100000);
export const parallel = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 100000);   // orthographic: parallel lines stay parallel
for (const c of [perspective, parallel]) c.up.set(0, 0, 1);                        // CAD frame: Z up
export const controls = new OrbitControls(perspective, renderer.domElement);
controls.enableDamping = true;
controls.zoomToCursor = true;                 // wheel zooms toward the pointer, as in SolidWorks (both cameras)
scene.add(new THREE.HemisphereLight(0xffffff, 0x778899, 1.6));
const sun = new THREE.DirectionalLight(0xffffff, 1.6); sun.position.set(0.5, -0.8, 1); scene.add(sun);
export const loader = new GLTFLoader();
export const clip = new THREE.Plane(new THREE.Vector3(1, 0, 0), 0);                // the section plane

function layer() { const g = new THREE.Group(); scene.add(g); return g; }
export const group = layer();                 // the model
export const overlay = layer();               // the highlighted feature
export const caps = layer();                  // section faces
export const edges = layer();
export const xray = layer();                  // see-through copy of the selected part
export const markers = layer();               // measurement

export const state = {
  manifest: null,
  current: null,                              // the scene (part or assembly) on show
  tab: "3d",
  emode: "head",                              // Board and Schematic tabs: head (after), base (before) or diff
  mode: "head",                               // head (after), base (before) or diff
  axis: "",                                   // section axis; "" is off
  box: new THREE.Box3(),                      // bounds of the model
  camera: perspective,
  halfH: 1,                                   // half the parallel view's height at zoom 1
  hidden: new Set(),                          // part names
  collapsed: new Set(),                       // closed subassemblies in the parts list, by path ("cap/latch")
  selected: null,                             // part name
  featureSel: null,                           // name of the highlighted feature
  measuring: false,
};

// Drawing on demand: the view is drawn on the next frame after redraw(), not all the time, so an idle viewer uses no
// battery. Input events and camera moves ask for a frame themselves (main.js); code that changes the picture at any other
// time (after an await, from a timer) must call redraw().
let drawFrame = null, queued = false;
export function setDraw(draw) { drawFrame = draw; redraw(); }
export function redraw() {
  if (queued || !drawFrame) return;
  queued = true;
  requestAnimationFrame(() => { queued = false; drawFrame(); });
}

// The top-level node a mesh belongs to: the part's name in the sidebar.
export function nameOf(o) { let n = o; while (n.parent && n.parent.type !== "Scene" && n.parent.name !== state.current.name) n = n.parent; return n.name || o.name; }

export function hash() {
  const { current, mode, tab, featureSel } = state;
  const view = current ? `scene=${current.name}&mode=${mode}&` : "";               // none without mechanical models
  history.replaceState(null, "", `#${view}tab=${tab}` + (tab !== "3d" && state.emode !== "head" ? `&emode=${state.emode}` : "") + (featureSel ? `&feature=${featureSel}` : ""));
}
