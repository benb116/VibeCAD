"""Import a part's symbol, footprint and 3D model into src/electrical/lib/ by LCSC number, via easyeda2kicad.

easyeda2kicad (AGPL-3.0) runs as an external command and is not linked. Imported geometry comes from a
community database: verify the footprint against the datasheet land pattern before layout.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from datetime import date
from pathlib import Path
from .. import layout

LIB = "easyeda"  # library nickname; files are src/electrical/lib/easyeda.{kicad_sym,pretty,3dshapes}
LOG = "parts.md"


def _table_entry(kind: str, uri: str) -> str:
    return f'  (lib (name "{LIB}")(type "KiCad")(uri "${{KIPRJMOD}}/{uri}")(options "")(descr "easyeda2kicad imports"))\n'


def ensure_tables(root: Path) -> None:
    """Register the library in the project-local sym-lib-table and fp-lib-table (idempotent)."""
    ed = layout.electrical(root)
    for fname, head, uri in (("sym-lib-table", "sym_lib_table", f"lib/{LIB}.kicad_sym"),
                             ("fp-lib-table", "fp_lib_table", f"lib/{LIB}.pretty")):
        f = ed / fname
        text = f.read_text() if f.exists() else f"({head}\n  (version 7)\n)\n"
        if f'(name "{LIB}")' in text:
            continue
        text = text.rstrip()
        assert text.endswith(")"), f"{f} is not an S-expression table"
        f.write_text(text[:-1].rstrip("\n") + "\n" + _table_entry(head, uri) + ")\n")


def import_lcsc(root: Path, lcsc_id: str, runner=subprocess.run) -> list[str]:
    """Run easyeda2kicad for one part; returns messages (errors raise SystemExit)."""
    lcsc_id = lcsc_id.strip().upper()
    if not re.fullmatch(r"C\d+", lcsc_id):
        raise SystemExit(f"{lcsc_id!r} is not an LCSC part number (like C2040)")
    exe = shutil.which("easyeda2kicad")
    if exe is None and runner is subprocess.run:
        raise SystemExit("easyeda2kicad not found: `pip install easyeda2kicad` (see docs/vendors/sourcing.md)")
    lib = layout.electrical(root) / "lib"
    lib.mkdir(parents=True, exist_ok=True)
    r = runner([exe or "easyeda2kicad", "--full", f"--lcsc_id={lcsc_id}", "--output", str(lib / LIB), "--overwrite"])
    if r.returncode:
        raise SystemExit(f"easyeda2kicad failed for {lcsc_id} ({r.returncode})")
    ensure_tables(root)
    log = lib / LOG
    if not log.exists():
        log.write_text("# Imported parts\n\nSymbols, footprints and 3D models from EasyEDA/LCSC via easyeda2kicad. "
                       "Verify each footprint against the datasheet before layout, then tick it.\n\n"
                       "| LCSC | Imported | Footprint verified |\n| --- | --- | --- |\n")
    if f"| {lcsc_id} |" not in log.read_text():
        with log.open("a") as fh:
            fh.write(f"| {lcsc_id} | {date.today().isoformat()} | no |\n")
    return [f"imported {lcsc_id} into src/electrical/lib/{LIB}.* and registered it in the project library tables",
            f"verify the footprint against the datasheet, then mark it in src/electrical/lib/{LOG}"]
