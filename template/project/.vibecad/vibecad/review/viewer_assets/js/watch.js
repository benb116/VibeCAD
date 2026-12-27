// `./vibecad watch`: reload when a new build lands, keeping camera, section, hidden parts and selection.
import { $, parallel, controls, state } from "./state.js";
import { select } from "./selection.js";

const VIEW_KEY = "vibecad-view";
let pendingView = JSON.parse(sessionStorage.getItem(VIEW_KEY) || "null");
sessionStorage.removeItem(VIEW_KEY);
function saveView() {
  sessionStorage.setItem(VIEW_KEY, JSON.stringify({ pos: state.camera.position.toArray(), up: state.camera.up.toArray(), target: controls.target.toArray(),
    height: state.halfH / parallel.zoom, axis: state.axis, cut: $("cut").value, flip: $("flip").checked, selected: state.selected, hidden: [...state.hidden], collapsed: [...state.collapsed] }));
}
export function restoreView() {
  const v = pendingView; pendingView = null;
  if (!v) return;
  state.camera.position.fromArray(v.pos); if (v.up) state.camera.up.fromArray(v.up); controls.target.fromArray(v.target);
  if (v.height) { parallel.zoom = state.halfH / v.height; parallel.updateProjectionMatrix(); }
  $("cut").value = v.cut; $("flip").checked = v.flip;
  if (v.axis) document.querySelector(`#axis button[data-axis="${v.axis}"]`).click();
  v.hidden.forEach((n) => document.querySelector(`#parts .row[data-part="${n}"] input`)?.click());
  (v.collapsed || []).forEach((p) => document.querySelector(`#parts .asm[data-asm="${CSS.escape(p)}"]`)?.setOpen(false));
  if (v.selected) select(v.selected);
}
export function watchBuilds() {
  const panel = document.createElement("section"); panel.id = "watch";
  panel.innerHTML = `<h2>Updates</h2><label class="row"><input type="checkbox" id="auto" checked> Auto-update</label>
    <div class="seg"><button id="rebuild" hidden>Rebuild</button></div><div class="mut" id="watchstate"></div><pre class="mut" id="watchlog" hidden></pre>`;
  $("scene").closest("section").before(panel);
  const banner = document.createElement("pre"); banner.id = "watcherror";
  banner.hidden = true; document.body.append(banner);
  const send = (path) => fetch(path, { method: "POST", headers: { "X-Vibecad": "1" } }).catch(() => {});
  $("auto").onchange = () => { $("rebuild").hidden = $("auto").checked; send(`auto/${$("auto").checked ? "on" : "off"}`); };
  $("rebuild").onclick = () => { $("watchstate").textContent = "Rebuilding…"; send("rebuild"); };
  setInterval(async () => {
    let s;
    try { s = await (await fetch("build.json", { cache: "no-store" })).json(); }
    catch (e) { $("watchstate").textContent = "Watcher not running"; return; }
    if (s.id !== state.manifest.watch) { saveView(); location.reload(); return; }
    $("auto").checked = s.auto; $("rebuild").hidden = s.auto;
    const secs = s.started ? Math.round(Date.now() / 1000 - s.started) : 0;
    $("watchstate").textContent = s.building ? `Rebuilding…${s.steps ? ` step ${s.step} of ${s.steps}: ${s.label}` : ""} (${secs}s)` : s.pending && !s.auto ? "Changes not built yet" : "Up to date";
    $("watchlog").hidden = !s.building || !(s.log || []).length; $("watchlog").textContent = (s.log || []).slice(-5).join("\n");
    banner.hidden = !s.message; banner.textContent = s.message;
  }, 1000);
}
