"""Fabrication outputs: `./vibecad fab [--for <profile> ...]`.

Each profile (.vibecad/profiles/<name>.toml, see profiles.py) is built into build/fab/<name>/ with
a MANIFEST.json (file hashes and the git commit), plus the zip archives it lists. Nothing here is
committed; releases build the same profiles and attach them.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from . import bomupload, hardware, ibom
from ..electrical import build as electrical
from .. import mechanical
from . import profiles as P
from ..electrical.pcb import _kid, _kids, parse_sexpr
from ..report import Finding

NAME = "fab"
OUT = "build/fab"
POS_FIELDS = {"ref": "Ref", "value": "Val", "package": "Package", "x": "PosX", "y": "PosY", "rot": "Rot", "side": "Side"}


ORDER_NOTES = "ORDER-NOTES.md"
NOTES_DIR = "docs/fab"


def order_notes_file(root: Path, name: str) -> Path | None:
    """The project's instructions for this package (print orientation, supports, finish, quantities, panel
    notes): `docs/fab/<package>.md`. Copied into the package as ORDER-NOTES.md and attached to releases."""
    f = root / NOTES_DIR / f"{name}.md"
    return f if f.is_file() else None


def _run(cmd: list[str]) -> None:
    print("+", " ".join(cmd))
    r = subprocess.run(cmd)
    if r.returncode:
        raise SystemExit(f"command failed ({r.returncode}): {' '.join(cmd[:4])}")


def board_layers(pcb: Path) -> list[str]:
    """Layer names the board defines, in file order."""
    node = _kid(parse_sexpr(pcb.read_text()), "layers")
    return [k[1] for k in node[1:] if isinstance(k, list) and len(k) > 1]


def gerber_layers(pcb: Path, step: P.Gerbers) -> list[str]:
    have = board_layers(pcb)
    copper = [n for n in have if n.endswith(".Cu")]
    wanted = copper + step.layers + (["F.Paste", "B.Paste"] if step.paste else [])
    return [n for n in dict.fromkeys(wanted) if n in have]


def _gerbers(exe, pcb, out: Path, s: P.Gerbers) -> list[Finding]:
    layers = gerber_layers(pcb, s)
    if "Edge.Cuts" not in layers:
        return [Finding(NAME, "the board has no Edge.Cuts outline; board houses reject it")]
    out.mkdir(parents=True, exist_ok=True)
    cmd = [*exe, "pcb", "export", "gerbers", "--layers", ",".join(layers), "-o", str(out) + "/"]
    if not s.protel_ext:
        cmd.append("--no-protel-ext")
    _run([*cmd, str(pcb)])
    return []


def _drill(exe, pcb, out: Path, s: P.Drill) -> list[Finding]:
    out.mkdir(parents=True, exist_ok=True)
    cmd = [*exe, "pcb", "export", "drill", "--format", "excellon", "--drill-origin", "absolute",
           "--excellon-zeros-format", "decimal", "--excellon-oval-format", s.oval, "-u", "mm", "-o", str(out) + "/"]
    if s.separate_th:
        cmd.append("--excellon-separate-th")
    _run([*cmd, str(pcb)])
    return []


def _pos(exe, pcb, out: Path, s: P.Pos) -> list[Finding]:
    out.mkdir(parents=True, exist_ok=True)
    bad = [c.field for c in s.columns if c.field not in POS_FIELDS]
    if bad:
        return [Finding(NAME, f"pos column field(s) {bad} unknown; use one of {', '.join(POS_FIELDS)}")]
    with tempfile.TemporaryDirectory() as td:
        raw = Path(td) / "pos.csv"
        cmd = [*exe, "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both", "-o", str(raw)]
        for flag, on in (("--smd-only", s.smd_only), ("--exclude-dnp", s.exclude_dnp),
                         ("--bottom-negate-x", s.bottom_negate_x)):
            if on:
                cmd.append(flag)
        _run([*cmd, str(pcb)])
        rows = list(csv.DictReader(raw.open(newline="")))
    fixes = [(re.compile(k), v) for k, v in s.rotation_fixes.items()]
    with (out / s.filename).open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow([c.header for c in s.columns])
        for r in sorted(rows, key=lambda r: _natural(r["Ref"])):
            r = dict(r)
            for rx, deg in fixes:
                if rx.search(r["Package"]):
                    r["Rot"] = f"{(float(r['Rot']) + deg) % 360:g}"
            r["Side"] = s.side_labels.get(r["Side"].lower(), r["Side"])
            w.writerow([r[POS_FIELDS[c.field]] for c in s.columns])
    return []


def _natural(ref: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", ref)]


def _hardware_rows(root: Path, s: P.Bom, profile: str) -> list[dict]:
    """Bought hardware (src/mechanical/purchased/hardware.toml) for this distributor profile, as BOM rows."""
    part_col = next((c for c in s.columns if c.required and c.field not in ("MPN", "${QUANTITY}")), None)
    if part_col is None:
        return []
    names = {part_col.field.lower(), profile.removesuffix("-bom").lower()}
    rows = []
    for p in hardware.for_distributor(root, names):
        row = {}
        for c in s.columns:
            if c.field == "${QUANTITY}":
                row[c.header] = str(hardware.order_qty(p))
            elif c is part_col:
                row[c.header] = str(p["part_number"])
            elif c.field == "MPN":
                row[c.header] = str(p.get("mpn", ""))
            elif c.field in ("Reference", "${REFERENCE}"):
                row[c.header] = "hardware"
            elif c.field in ("Value", "${DESCRIPTION}"):
                row[c.header] = str(p.get("description", ""))
            else:
                row[c.header] = ""
        rows.append(row)
    return rows


def _bom(root: Path, exe, sch, out: Path, s: P.Bom, profile: str = "") -> list[Finding]:
    out.mkdir(parents=True, exist_ok=True)
    f = out / s.filename
    extra = _hardware_rows(root, s, profile)
    if sch is not None:
        cmd = [*exe, "sch", "export", "bom", "--fields", ",".join(c.field for c in s.columns),
               "--labels", ",".join(c.header for c in s.columns), "--group-by", ",".join(s.group_by),
               "--sort-field", "Reference", "--ref-delimiter", ",", "--ref-range-delimiter", "", "-o", str(f)]
        if s.exclude_dnp:
            cmd.append("--exclude-dnp")
        _run([*cmd, str(sch)])
    else:
        f.write_text(",".join(c.header for c in s.columns) + "\n")
    if extra:
        with f.open("a", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=[c.header for c in s.columns])
            w.writerows(extra)
    return bomupload.check(root, s, f, profile, sum(int(r[next(c.header for c in s.columns if c.field == '${QUANTITY}')]) for r in extra) if extra and any(c.field == '${QUANTITY}' for c in s.columns) else 0)


def _mechanical(root: Path, out: Path, s: P.Mechanical, kind: str) -> list[Finding]:
    processes = mechanical.MACHINED if kind == "machining" else (mechanical.PRINTED,)
    _, _, findings = mechanical.build_all(root)
    out.mkdir(parents=True, exist_ok=True)
    src = root / "build" / "mechanical"
    parts = [p.stem for p in mechanical.files_made_by(root, *processes)]
    if not mechanical.part_files(root):
        findings.append(Finding(NAME, "no parts in src/mechanical/parts/ to export", "warning"))
    findings += [f for f in mechanical.check_specs(root) if f.severity == "error"]
    for name in parts:
        for fmt in s.formats:
            if (src / f"{name}.{fmt}").exists():
                shutil.copy2(src / f"{name}.{fmt}", out / f"{name}.{fmt}")
    if kind == "machining" and parts:
        # what the order form asks for per file, which a STEP does not carry
        specs = mechanical.part_specs(root)
        with (out.parent / "parts.csv").open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["Part", "Process", "Material", "Finish"])
            w.writerows([n, specs[n].process, specs[n].material, specs[n].finish] for n in parts)
    return findings


def _copy(root: Path, out: Path, s: P.Copy) -> list[Finding]:
    files = sorted(p for p in root.glob(s.src) if p.is_file())
    if not files:
        return [Finding(NAME, f"nothing matches {s.src}")]
    out.mkdir(parents=True, exist_ok=True)
    for p in files:
        shutil.copy2(p, out / p.name)
    return []


def _zip(base: Path, name: str, dirs: list[str]) -> list[Finding]:
    files = sorted(p for d in dirs for p in (base / d).rglob("*") if p.is_file())
    if not files:
        return [Finding(NAME, f"{name}: nothing to archive in {dirs}")]
    with zipfile.ZipFile(base / name, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            info = zipfile.ZipInfo(p.relative_to(base / dirs[0]).as_posix() if len(dirs) == 1 else p.relative_to(base).as_posix(),
                                   (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    return []


def _git(root: Path) -> dict:
    def g(*a):
        r = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else None
    return {"commit": g("rev-parse", "HEAD"), "dirty": bool(g("status", "--porcelain", "--", ".", ":!build"))}


BOARD_STEPS = ("gerbers", "drill", "pos", "bom", "ibom")  # a bom step also runs with no board when hardware.toml has lines for it


def has_board(root: Path) -> bool:
    d = electrical.layout.electrical(root)
    return any(d.glob("*.kicad_sch")) and any(d.glob("*.kicad_pcb"))


def build_profile(root: Path, prof: P.Profile) -> list[Finding]:
    base = root / OUT / prof.name
    shutil.rmtree(base, ignore_errors=True)
    base.mkdir(parents=True)
    findings: list[Finding] = []
    exe = sch = pcb = None
    steps = prof.steps
    board = has_board(root)
    if not board:
        skipped = [s for s in steps if s.type in BOARD_STEPS and not (s.type == "bom" and _hardware_rows(root, s, prof.name))]
        steps = [s for s in steps if s not in skipped]
        if skipped:
            print(f"fab: no board yet (src/electrical/ has no .kicad_sch and .kicad_pcb): skipping "
                  f"{', '.join(sorted({s.type for s in skipped}))}")
    if any(s.type in ("gerbers", "drill", "pos") or (s.type == "bom" and board) for s in steps):
        exe = electrical.kicad_cli()
        sch, pcb = electrical.project_files(root)
    for s in steps:
        out = base / s.dir if s.dir else base
        if s.type == "gerbers":
            findings += _gerbers(exe, pcb, out, s)
        elif s.type == "drill":
            findings += _drill(exe, pcb, out, s)
        elif s.type == "pos":
            findings += _pos(exe, pcb, out, s)
        elif s.type == "bom":
            findings += _bom(root, exe, sch if board else None, out, s, prof.name)
        elif s.type == "ibom":
            findings += ibom.build(electrical.project_files(root)[1], out, Path(s.filename).stem)
        elif s.type == "mechanical":
            findings += _mechanical(root, out, s, prof.kind)
        elif s.type == "copy":
            findings += _copy(root, out, s)
    for zname, dirs in prof.zips.items():
        findings += _zip(base, zname, dirs)
    notes = order_notes_file(root, prof.name)
    if notes:
        shutil.copy2(notes, base / ORDER_NOTES)
    files = {p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(base.rglob("*")) if p.is_file()}
    (base / "MANIFEST.json").write_text(json.dumps(
        {"profile": prof.name, "title": prof.title, "upload": prof.upload, "order_notes": ORDER_NOTES if notes else None,
         "git": _git(root), "files": files},
        indent=2) + "\n")
    return findings


def skip_reason(root: Path, prof: P.Profile) -> str | None:
    """Why a package would come out empty, so it is left out; None when there is something to put in it."""
    if not has_board(root) and all(s.type in BOARD_STEPS and not (s.type == "bom" and _hardware_rows(root, s, prof.name))
                                   for s in prof.steps):
        return ("it only holds board files and the project has no board yet "
                "(`./vibecad add-board` adds one) or bought hardware for it (src/mechanical/purchased/hardware.toml)")
    if prof.kind == "print" and mechanical.none_printed(root):
        return 'no part is printed (every part file has another PROCESS)'
    if prof.kind == "machining" and not mechanical.files_made_by(root, *mechanical.MACHINED):
        return 'no part is machined (no part file has PROCESS = "cnc-milled" or "cnc-turned")'
    return None


def unassigned(root: Path, cfg, requested: list[str] | None) -> list[Finding]:
    """Machined parts that the implied packages would leave out because no service is chosen."""
    if requested or cfg.fab.packages or cfg.sourcing.machining_service or not mechanical.files_made_by(root, *mechanical.MACHINED):
        return []
    return [Finding(NAME, "machined parts are in no package: set [sourcing] machining_service in project.toml "
                    "(jlccnc, pcbway-cnc or xometry)", "warning")]


def run(root: Path, cfg, requested: list[str] | None) -> list[Finding]:
    try:
        names = P.resolve(cfg, requested, root)
    except P.ProfileError as e:
        raise SystemExit(str(e)) from e
    findings: list[Finding] = unassigned(root, cfg, requested)
    for n in names:
        prof = P.load(n)
        print(f"fab: {n}: {prof.title}")
        reason = skip_reason(root, prof)
        if reason:
            print(f"fab: {n}: skipped, {reason}")
            continue
        f = build_profile(root, prof)
        findings += f
        if not any(x.severity == "error" for x in f):
            print(f"fab: {n} -> {OUT}/{n}/\n     {prof.upload}")
    return findings


def list_profiles(cfg, root: Path | None = None) -> None:
    chosen = set(P.resolve(cfg, None, root))
    for n in P.names():
        p = P.load(n)
        print(f"{'*' if n in chosen else ' '} {n:16} {p.kind:9} {p.title}")
    print("\n* = built by `./vibecad fab` with no --for (project.toml [fab] packages, else implied by your choices)")
