"""Quote preparation: `./vibecad quote [--for <profile> ...] [--qty N] [--rebuild]`.

Gets everything a vendor's order form asks for into one place, so getting a quote or choosing parts is a matter of
uploading files and typing the numbers printed here. It does not call any vendor and never orders anything.

For each fab profile (the same list `./vibecad fab` builds: project.toml `[fab] packages`, else what your choices imply) it
  1. builds the profile with `fab` into build/fab/<profile>/, or reuses that folder when it was built from this very
     commit with nothing uncommitted (`--rebuild` always builds);
  2. writes build/quote/<profile>/QUOTE.md and quote.json: the order details (board: layers, size, thickness, copper, finish,
     quantity; assembly: sides, placements, unique parts; print: parts, volumes, process; distributor: lines and
     quantities), the files to upload with their paths, an indicative price, and an upload checklist;
  3. for distributor BOM profiles (`*-bom`), writes the BOM scaled to the quantity (plus `[quote] spares_pct`) as
     build/quote/<profile>/bom-x<N>.csv, in the columns of the distributor's own BOM upload (the profile's);
  4. writes build/quote/README.md, the summary of all of them, and prints it.
The price is indicative: board and print prices come from the rough per-area and per-volume figures in
.vibecad/capabilities/*.toml; parts come from the last `./vibecad bom-refresh` (build/sourcing/bom-status.json), the
cheapest in-stock offer per line. Neither includes shipping, tax or duty, and none is a vendor's quote.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any

from . import capabilities as C
from . import packages as fab
from .. import layout
from ..electrical import pcb
from . import profiles as P
from ..config import Config
from ..report import Finding

NAME = "quote"
OUT = "build/quote"
DISCLAIMER = ("Indicative only: rough published figures (.vibecad/capabilities/*.toml) and the last `./vibecad bom-refresh`; "
              "no shipping, tax or duty. Take the vendor's own quote as the price.")


# ---------------------------------------------------------------- building or reusing the fab package

def _fresh(root: Path, prof: P.Profile) -> bool:
    """The package in build/fab/<name>/ was built from this commit and nothing has changed since."""
    mf = root / fab.OUT / prof.name / "MANIFEST.json"
    if not mf.is_file():
        return False
    g = fab._git(root)
    try:
        saved = json.loads(mf.read_text()).get("git", {})
    except ValueError:
        return False
    return bool(g["commit"]) and not g["dirty"] and not saved.get("dirty") and saved.get("commit") == g["commit"]


def _files(root: Path, name: str) -> list[str]:
    mf = root / fab.OUT / name / "MANIFEST.json"
    return sorted(json.loads(mf.read_text()).get("files", {})) if mf.is_file() else []


def _rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- what the design says

def quantity(cfg: Config, override: int | None = None) -> int:
    return override or cfg.quote.quantity or cfg.sourcing.build_quantity


def capability_name(prof: P.Profile) -> str | None:
    """The capability file of a board, assembly or print profile: its own name, else the part before the first hyphen
    (jlcpcb-pcba, pcbway-assembly)."""
    for n in (prof.name, prof.name.split("-")[0]):
        if n in C.names():
            return n
    return None


def _round_up(n: int, step: int) -> int:
    return int(math.ceil(n / step) * step)


def board_order(root: Path, cfg: Config, cap: C.Capability, qty: int) -> tuple[dict, list[Finding]]:
    """Order-form values for the board at this vendor, and whether the board fits the vendor's class."""
    pcbs = sorted(layout.electrical(root).glob("*.kicad_pcb"))
    if not pcbs:
        return {}, [Finding(NAME, f"{cap.vendor}: no board in src/electrical/ to quote")]
    layers = C.copper_layers(pcbs[0])
    wanted = cfg.electrical.house_class if cap.name == cfg.electrical.board_house else None
    try:
        cls = C.board_class(cap, layers, wanted)
        info = pcb.read_board(pcbs[0])
    except (C.CapabilityError, ValueError) as e:
        return {}, [Finding(NAME, f"{cap.vendor}: {e}")]
    findings = [Finding(NAME, f"{cap.vendor}: {f.message}") for f in C.check_board_against(pcbs[0], cap, cls)]
    finish = cfg.quote.finish or cls.finishes[0]
    oz = cfg.quote.copper_oz or cls.copper_oz[0]
    if finish not in cls.finishes:
        findings.append(Finding(NAME, f"{cap.vendor} does not offer finish {finish!r} ({', '.join(cls.finishes)}); change [quote] finish"))
    if oz not in cls.copper_oz:
        findings.append(Finding(NAME, f"{cap.vendor} does not offer {oz:g} oz copper ({', '.join(f'{x:g}' for x in cls.copper_oz)}); change [quote] copper_oz"))
    order_qty = _round_up(max(qty, cls.min_qty), cls.qty_step)
    d = {
        "class": cls.name, "layers": layers, "width_mm": round(info.width, 3), "height_mm": round(info.height, 3),
        "thickness_mm": info.thickness if info.thickness is not None else cls.thickness_mm[-1 if 1.6 in cls.thickness_mm else 0],
        "copper_oz": oz, "finish": finish, "solder_mask": cfg.quote.solder_mask,
        "quantity_wanted": qty, "quantity_to_order": order_qty,
        "min_qty": cls.min_qty, "qty_step": cls.qty_step,
    }
    if info.thickness is None:
        findings.append(Finding(NAME, f"{cap.vendor}: the board file has no thickness; set it in the board setup (the form needs it)", "warning"))
    area = info.width * info.height / 100.0  # cm2
    d["area_cm2"] = round(area, 3)
    d["board_usd"] = (None if cls.price_per_cm2_usd is None
                      else round(max(cls.price_min_order_usd, order_qty * area * cls.price_per_cm2_usd), 2))
    return d, findings


def assembly_order(root: Path, cap: C.Capability, base: Path, qty: int, board_usd: float | None) -> dict:
    cpl = _rows(base / "cpl.csv")
    bom = _rows(base / "bom.csv")
    sides = sorted({(r.get("Layer") or r.get("Side") or "").strip() for r in cpl} - {""})
    d: dict = {"placements_per_board": len(cpl), "unique_parts": len(bom), "sides": sides, "boards": qty}
    missing = [h for h in ("LCSC Part #", "Manufacturer Part Number") if bom and h in bom[0] and any(not (r[h] or "").strip() for r in bom)]
    d["lines_without_part_number"] = sum(1 for r in bom if missing and any(not (r[h] or "").strip() for h in missing))
    a = cap.assembly
    if a is None:
        d["assembly_usd"] = None
    else:
        d["assembly_usd"] = round(a.setup_usd + a.stencil_usd + a.per_unique_part_usd * len(bom)
                                  + a.per_placement_usd * len(cpl) * qty, 2)
    d["boards_plus_assembly_usd"] = (None if d["assembly_usd"] is None or board_usd is None
                                     else round(board_usd + d["assembly_usd"], 2))
    return d


def _part_stats(root: Path) -> dict[str, tuple[tuple[float, float, float], float]]:
    """name -> (bounding box mm, volume cm3) of each built part."""
    from .. import mechanical

    out = {}
    try:
        from build123d import import_step
    except ImportError:
        return out
    for f in mechanical.part_files(root):
        step = root / "build" / "mechanical" / f"{f.stem}.step"
        if step.exists():
            shape = import_step(str(step))
            s = shape.bounding_box().size
            out[f.stem] = ((s.X, s.Y, s.Z), shape.volume / 1000.0)
    return out


def print_order(root: Path, cfg: Config, cap: C.Capability, files: list[str], qty: int) -> tuple[dict, list[Finding]]:
    try:
        proc = C.print_process(cap, cfg.sourcing.print_process if cap.name == cfg.sourcing.print_service else None)
    except C.CapabilityError as e:
        return {}, [Finding(NAME, str(e))]
    from .. import mechanical

    specs = mechanical.part_specs(root)
    stats = {k: v for k, v in _part_stats(root).items() if k not in specs or specs[k].process == mechanical.PRINTED}
    findings: list[Finding] = []
    parts: list[dict[str, Any]] = []
    vol = sorted(proc.build_volume_mm)
    for name, (size, v) in sorted(stats.items()):
        if any(a > b + 1e-6 for a, b in zip(sorted(size), vol)):
            findings.append(Finding(NAME, f"{cap.vendor}: part {name} ({size[0]:.1f} x {size[1]:.1f} x {size[2]:.1f} mm) does not fit "
                                    f"the {proc.name} build volume {proc.build_volume_mm[0]:g} x {proc.build_volume_mm[1]:g} x {proc.build_volume_mm[2]:g} mm"))
        parts.append({"part": name, "size_mm": [round(x, 2) for x in size], "volume_cm3": round(v, 3)})
    d: dict = {"process": proc.name, "description": proc.description, "quantity": qty, "parts": parts,
               "min_wall_mm": proc.min_wall_mm, "files": [f for f in files if f.endswith((".step", ".stl"))]}
    if proc.price_per_cm3_usd is not None and parts:
        raw = sum(p["volume_cm3"] for p in parts) * qty * proc.price_per_cm3_usd
        d["print_usd"] = round(max(proc.price_min_order_usd, raw), 2)
    else:
        d["print_usd"] = None
    return d, findings


def machining_order(root: Path, cfg: Config, cap: C.Capability, files: list[str], qty: int) -> tuple[dict, list[Finding]]:
    from .. import mechanical

    specs = mechanical.part_specs(root)
    parts = [{"part": name, "process": specs[name].process, "material": specs[name].material, "finish": specs[name].finish or "as machined",
              "size_mm": [round(x, 2) for x in size], "volume_cm3": round(v, 3)}
             for name, (size, v) in sorted(_part_stats(root).items()) if name in specs and specs[name].process in mechanical.MACHINED]
    tolerances = sorted({m.general_tolerance_mm for m in cap.machining if m.general_tolerance_mm})
    return {"quantity": qty, "parts": parts, "general_tolerance_mm": tolerances[0] if tolerances else None,
            "files": [f for f in files if f.endswith((".step", ".csv"))]}, []


# ---------------------------------------------------------------- distributor BOMs

def _sourcing(root: Path) -> dict | None:
    f = root / "build" / "sourcing" / "bom-status.json"
    return json.loads(f.read_text()) if f.is_file() else None


def parts_estimate(status: dict | None, qty: int, distributor: str | None = None) -> tuple[float | None, int, int]:
    """(price, priced lines, lines) for `qty` units from a bom-refresh result: the cheapest offer per line that has the stock
    (at one distributor if named). The price None means there is no result at all."""
    if not status:
        return None, 0, 0
    builds = max(1, status.get("builds", 1))
    total, priced = 0.0, 0
    for ln in status.get("lines", []):
        need = math.ceil(ln["need"] / builds * qty)
        offers = [o for o in ln["offers"] if o.get("unit_price_usd") is not None and o.get("stock", 0) >= need
                  and (distributor is None or distributor.lower() in o["distributor"].lower())]
        if offers:
            total += min(o["unit_price_usd"] for o in offers) * need
            priced += 1
    return round(total, 2), priced, len(status.get("lines", []))


def scaled_bom(base: Path, step: P.Bom, out: Path, qty: int, spares_pct: float) -> tuple[Path | None, int]:
    """The profile's bom.csv with each quantity multiplied by the boards ordered, plus spares. Returns (file, lines)."""
    src = base / (f"{step.dir}/" if step.dir else "") / step.filename
    rows = _rows(src)
    qcols = [c.header for c in step.columns if c.field == "${QUANTITY}"]
    if not rows or not qcols:
        return None, 0
    out.mkdir(parents=True, exist_ok=True)
    dst = out / f"{Path(step.filename).stem}-x{qty}{Path(step.filename).suffix}"
    with dst.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            r = dict(r)
            r[qcols[0]] = str(math.ceil(int(float(r[qcols[0]])) * qty * (1 + spares_pct / 100.0) - 1e-9))
            w.writerow(r)
    return dst, len(rows)


# ---------------------------------------------------------------- one profile

def checklist(root: Path, prof: P.Profile, order: dict, files: list[str], cap: C.Capability | None, extra: list[str]) -> list[str]:
    items = [f"Files built from commit `{order.get('commit', '?')[:8]}`" + (" (uncommitted changes: commit before ordering)" if order.get("dirty") else ""),
             f"Upload: {prof.upload}"]
    if prof.kind in ("board", "assembly"):
        items += ["Enter the order details above exactly; let the vendor's own preview confirm the board outline, hole count and layer stack-up",
                  "Compare the vendor's online Gerber viewer with `./vibecad electrical` renders: outline, silkscreen, no missing layers"]
    if prof.kind == "assembly":
        items += ["In the vendor's placement review, check the rotation and polarity of every polarised part and IC against the datasheet "
                  "(vendors' library orientations differ from KiCad's; fix with `rotation_fixes` in the profile)",
                  "Check every BOM line matched a real, in-stock part; resolve lines the vendor marks missing, out of stock or alternates",
                  "Confirm which parts you supply yourself and which the vendor sources"]
    if prof.kind == "print":
        items += ["Check the vendor's model preview for units (mm) and scale",
                  "Pick the material and colour for each part; the process above is the one the wall and fit checks assume"]
    if prof.kind == "machining":
        items += ["Check the vendor's model preview for units (mm) and scale",
                  "Set the material and finish of each file as in `parts.csv`",
                  "STEP files carry no threads or tolerances: attach a drawing, or note them on the form, for every tapped hole and fit "
                  "tighter than the general tolerance",
                  "Read the vendor's manufacturability comments before paying, and fix the model rather than accepting a change silently"]
    if prof.kind == "bom":
        items += ["Map the columns in the vendor's BOM tool if it asks (the header names are the profile's)",
                  "Check substitutions it offers against the design's decision records before accepting them",
                  "Compare stock for the quantity here, not for one board"]
    items += extra
    if (root / fab.OUT / prof.name / fab.ORDER_NOTES).is_file():
        items.append(f"Follow `{fab.ORDER_NOTES}` (shown above): it holds this project's own instructions for the vendor")
    elif prof.kind in ("print", "board", "assembly", "machining"):
        items.append(f"No order notes: write `{fab.NOTES_DIR}/{prof.name}.md` (print orientation, supports, finish, colour, quantities, panel notes) and run `./vibecad fab`")
    if cap is not None and not cap.verified:
        items.append(f"The {cap.vendor} capability numbers are not verified against their page ({cap.source}, as of {cap.as_of}): compare them first")
    return items


def _fmt_usd(v) -> str:
    return "n/a" if v is None else f"${v:,.2f}"


def _md(prof: P.Profile, order: dict, files: list[str], items: list[str], cost_lines: list[tuple[str, str]], notes: str = "") -> str:
    out = [f"# Quote: {prof.title}", "", f"Vendor: {prof.vendor} · profile `{prof.name}` · {order['quantity']} unit(s)", "",
           "## Order details", ""]
    for k, v in order["details"].items():
        out.append(f"- **{k}**: {v}")
    out += ["", "## Files to upload", "", *(f"- `{f}`" for f in files), "", "## Indicative price", ""]
    out += [f"- {k}: {v}" for k, v in cost_lines] or ["- no price data"]
    out += ["", f"_{DISCLAIMER}_", ""]
    if notes.strip():
        out += ["## Order notes", "", notes.strip(), ""]
    out += ["## Upload checklist", "", *(f"- [ ] {i}" for i in items), ""]
    return "\n".join(out)


def quote_profile(root: Path, cfg: Config, prof: P.Profile, qty: int, status: dict | None) -> tuple[dict, list[Finding]]:
    base = root / fab.OUT / prof.name
    out_dir = root / OUT / prof.name
    out_dir.mkdir(parents=True, exist_ok=True)
    findings: list[Finding] = []
    files = [f"{fab.OUT}/{prof.name}/{f}" for f in _files(root, prof.name)]
    git = fab._git(root)
    cap_name = capability_name(prof)
    cap = C.load(cap_name) if cap_name else None
    details: dict[str, str] = {}
    cost: list[tuple[str, str]] = []
    total: float | None = None
    extra: list[str] = []
    raw: dict = {}

    if prof.kind in ("board", "assembly"):
        if cap is None:
            findings.append(Finding(NAME, f"{prof.name}: no capability data (.vibecad/capabilities/{prof.name.split('-')[0]}.toml), so no order details"))
        else:
            raw, f = board_order(root, cfg, cap, qty)
            findings += f
        if raw:
            assert cap is not None  # raw is only set when a capability was found
            details = {"Layers": str(raw["layers"]), "Board size": f"{raw['width_mm']:g} x {raw['height_mm']:g} mm",
                       "Thickness": f"{raw['thickness_mm']:g} mm", "Outer copper": f"{raw['copper_oz']:g} oz",
                       "Surface finish": raw["finish"], "Solder mask": raw["solder_mask"],
                       "Quantity": f"{raw['quantity_to_order']}" + (f" (you need {qty}; {cap.vendor} sells {raw['min_qty']} minimum in steps of {raw['qty_step']})"
                                                                    if raw["quantity_to_order"] != qty else ""),
                       "Class": raw["class"]}
            cost.append(("Bare boards", _fmt_usd(raw["board_usd"])))
            total = raw["board_usd"]
            if prof.kind == "assembly":
                assert cap is not None  # raw is only set when a capability was found
                a = assembly_order(root, cap, base, raw["quantity_to_order"], raw["board_usd"])
                raw["assembly"] = a
                details["Assembled sides"] = ", ".join(a["sides"]) or "none"
                details["Placements per board"] = str(a["placements_per_board"])
                details["Unique parts"] = str(a["unique_parts"])
                cost.append(("Assembly (setup, stencil, placements)", _fmt_usd(a["assembly_usd"])))
                parts, priced, n = parts_estimate(status, raw["quantity_to_order"], "lcsc")
                if parts is None:
                    cost.append(("Parts", "unknown: run `./vibecad bom-refresh` for the cheapest in-stock offers"))
                else:
                    cost.append(("Parts (cheapest in-stock offers, LCSC)", f"{_fmt_usd(parts)} for {priced} of {n} lines"))
                    raw["parts_usd"] = parts
                if a["lines_without_part_number"]:
                    extra.append(f"{a['lines_without_part_number']} BOM line(s) have no vendor part number: set the field in the schematic (see the bom-upload warnings) or the vendor cannot place them")
                if a["boards_plus_assembly_usd"] is not None:
                    total = round(a["boards_plus_assembly_usd"] + (parts or 0), 2)
            elif total is not None:
                pass
        extra.append("Boards and assembly are two lines on the vendor's form: change the thickness and finish there if the form's defaults differ")
    elif prof.kind == "print":
        if cap is None:
            findings.append(Finding(NAME, f"{prof.name}: no capability data (.vibecad/capabilities/{prof.name}.toml)"))
        else:
            raw, f = print_order(root, cfg, cap, _files(root, prof.name), qty)
            findings += f
        if raw:
            details = {"Process": f"{raw['process']} ({raw['description']})", "Quantity (of each part)": str(qty),
                       "Parts": ", ".join(f"{p['part']} ({p['size_mm'][0]:g} x {p['size_mm'][1]:g} x {p['size_mm'][2]:g} mm, {p['volume_cm3']:g} cm3)"
                                          for p in raw["parts"]) or "none built"}
            cost.append(("Printing", _fmt_usd(raw["print_usd"])))
            total = raw["print_usd"]
            extra.append("One of each part per unit is assumed; change the quantity on the vendor's form for parts that repeat")
    elif prof.kind == "machining":
        if cap is None:
            findings.append(Finding(NAME, f"{prof.name}: no capability data (.vibecad/capabilities/{prof.name}.toml)"))
        else:
            raw, f = machining_order(root, cfg, cap, _files(root, prof.name), qty)
            findings += f
        if raw:
            tol = raw["general_tolerance_mm"]
            details = {"Quantity (of each part)": str(qty),
                       "General tolerance": f"+-{tol:g} mm (compare with the vendor's default)" if tol else "the vendor's default",
                       "Parts": "; ".join(f"{p['part']}: {p['process']}, {p['material']}, {p['finish']}, "
                                          f"{p['size_mm'][0]:g} x {p['size_mm'][1]:g} x {p['size_mm'][2]:g} mm" for p in raw["parts"]) or "none built"}
            cost.append(("Machining", "not estimated: take the vendor's instant quote"))
    elif prof.kind == "bom":
        for s in prof.steps:
            if isinstance(s, P.Bom):
                f, n = scaled_bom(base, s, out_dir, qty, cfg.quote.spares_pct)
                if f is None:
                    findings.append(Finding(NAME, f"{prof.name}: no {s.filename} to scale (no BOM, or the profile has no quantity column)"))
                    continue
                path = f.relative_to(root).as_posix()
                files = [path] + files
                details = {"Lines": str(n), "Quantity": f"{qty} unit(s)" + (f" + {cfg.quote.spares_pct:g}% spares" if cfg.quote.spares_pct else ""),
                           "Upload this one": path}
                raw = {"lines": n, "file": path}
                parts, priced, nl = parts_estimate(status, qty, prof.vendor)
                if parts is None:
                    cost.append(("Parts", "unknown: run `./vibecad bom-refresh` for the cheapest in-stock offers"))
                else:
                    cost.append((f"Parts at {prof.vendor} (cheapest in-stock offers)", f"{_fmt_usd(parts)} for {priced} of {nl} lines"))
                    raw["parts_usd"], total = parts, parts
                if cfg.quote.spares_pct == 0:
                    extra.append("Spares are 0%: set `[quote] spares_pct` (and rerun) to buy extra small passives, or change the quantities in the cart")
                break
        else:
            findings.append(Finding(NAME, f"{prof.name}: the profile has no BOM step"))

    order = {"profile": prof.name, "vendor": prof.vendor, "kind": prof.kind, "quantity": qty, "details": details,
             "commit": git["commit"] or "", "dirty": git["dirty"], "files": files, "indicative_total_usd": total, "raw": raw}
    items = checklist(root, prof, order, files, cap, extra)
    notes_file = base / fab.ORDER_NOTES
    notes_text = notes_file.read_text() if notes_file.is_file() else ""
    order["checklist"] = items
    (out_dir / "QUOTE.md").write_text(_md(prof, order, files, items, cost, notes_text))
    (out_dir / "quote.json").write_text(json.dumps(order, indent=2, default=str) + "\n")
    return order, findings


# ---------------------------------------------------------------- the command

def summary(orders: list[dict], qty: int) -> str:
    out = ["# Quote preparation", "", f"{qty} unit(s). Per-vendor details and the upload checklist are in each folder's QUOTE.md.", "",
           "| Package | Vendor | Upload | Indicative |", "| --- | --- | --- | --- |"]
    for o in orders:
        up = [f for f in o["files"] if f.endswith(("zip", "csv", "step", "stl", "html"))]
        shown = ", ".join(f"`{f.rsplit('/', 1)[-1]}`" for f in up[:4]) + (" ..." if len(up) > 4 else "")
        out.append(f"| `{o['profile']}` | {o['vendor']} | {shown} | {_fmt_usd(o['indicative_total_usd'])} |")
    known = [o["indicative_total_usd"] for o in orders if o["indicative_total_usd"] is not None]
    out += ["", f"Indicative sum of the known figures (a board from one house and parts from several distributors are not alternatives: read the table by vendor): {_fmt_usd(sum(known)) if known else 'n/a'}",
            "", f"_{DISCLAIMER}_", ""]
    return "\n".join(out)


def run(root: Path, cfg: Config, requested: list[str] | None, qty: int | None = None, rebuild: bool = False) -> list[Finding]:
    try:
        names = P.resolve(cfg, requested, root)
    except P.ProfileError as e:
        raise SystemExit(str(e)) from e
    n = quantity(cfg, qty)
    findings: list[Finding] = fab.unassigned(root, cfg, requested)
    status = _sourcing(root)
    orders = []
    for name in names:
        prof = P.load(name)
        reason = fab.skip_reason(root, prof)
        if reason:
            print(f"quote: {name}: skipped, {reason}")
            continue
        if not rebuild and _fresh(root, prof):
            print(f"quote: {name}: reusing build/fab/{name}/ (same commit, nothing uncommitted)")
        else:
            print(f"quote: {name}: building {prof.title}")
            findings += fab.build_profile(root, prof)
        o, f = quote_profile(root, cfg, prof, n, status)
        orders.append(o)
        findings += f
    out = root / OUT
    out.mkdir(parents=True, exist_ok=True)
    text = summary(orders, n)
    (out / "README.md").write_text(text)
    for o in orders:
        print(f"\n{o['vendor']} ({o['profile']}): {o['indicative_total_usd'] if o['indicative_total_usd'] is not None else 'no price'}")
        for k, v in o["details"].items():
            print(f"  {k}: {v}")
        print("  Upload checklist:")
        for i in o["checklist"]:
            print(f"    [ ] {i}")
    print(f"\nwrote {OUT}/README.md and {OUT}/<package>/QUOTE.md\n{DISCLAIMER}")
    if status is None:
        findings.append(Finding(NAME, "no build/sourcing/bom-status.json: part prices are unknown until `./vibecad bom-refresh` has run", "warning"))
    return findings
