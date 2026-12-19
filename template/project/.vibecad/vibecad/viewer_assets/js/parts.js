// The parts list: a row per part, inside a collapsible group per subassembly when the assembly has any.
import { $, group, state } from "./state.js";
import { select, applySelection } from "./selection.js";
import { placeCaps } from "./section.js";

const el = (tag, className, text) => Object.assign(document.createElement(tag), { className, textContent: text || "" });
const partsIn = (n) => typeof n === "string" ? [n] : n.children.flatMap(partsIn);
const check = (title) => Object.assign(document.createElement("input"), { type: "checkbox", title });

// Show or hide parts, in the model and its section faces.
function setHidden(names, hide) {
  for (const n of names) hide ? state.hidden.add(n) : state.hidden.delete(n);
  group.traverse((o) => { if (names.includes(o.userData.node)) o.visible = !hide; });
  placeCaps(); applySelection(); syncChecks();
}
// A group's box is ticked when all its parts show, half-ticked when some do.
function syncChecks() {
  document.querySelectorAll("#parts .row").forEach((r) => {
    const names = r.vibecadParts, shown = names.filter((n) => !state.hidden.has(n)).length, cb = r.querySelector("input");
    cb.checked = shown === names.length; cb.indeterminate = shown > 0 && shown < names.length;
  });
}

function partRow(name, color) {
  const row = el("div", "row"); row.dataset.part = name; row.vibecadParts = [name];
  const cb = check("Show or hide"), sw = el("span", "sw"), label = el("span", "pname", name);
  cb.onchange = () => setHidden([name], !cb.checked);
  sw.style.background = color;
  label.onclick = sw.onclick = () => select(name);
  row.append(cb, sw, label);
  return row;
}

function groupRow(node, path, colorOf) {
  const box = el("div", "asm"), row = el("div", "row"), kids = el("div", "kids"), names = partsIn(node);
  box.dataset.asm = path; row.vibecadParts = names;
  const cb = check("Show or hide the subassembly"), head = el("button", "asmhead"), count = el("span", "mut", String(names.length));
  cb.onchange = () => setHidden(names, !cb.checked);
  head.append(el("span", "twist"), el("span", "asmname", node.name), count);
  const draw = () => { const open = !state.collapsed.has(path); kids.hidden = !open; head.setAttribute("aria-expanded", open); };
  box.setOpen = (open) => { open ? state.collapsed.delete(path) : state.collapsed.add(path); draw(); };
  head.onclick = () => box.setOpen(kids.hidden);
  row.append(cb, head); fill(kids, node.children, path + "/", colorOf); box.append(row, kids); draw();
  return box;
}
function fill(into, nodes, prefix, colorOf) {
  for (const n of nodes) into.append(typeof n === "string" ? partRow(n, colorOf(n)) : groupRow(n, prefix + n.name, colorOf));
}

export function drawParts(nodes, colorOf) {
  $("parts").innerHTML = "";
  fill($("parts"), nodes, "", colorOf);
  syncChecks();
}
