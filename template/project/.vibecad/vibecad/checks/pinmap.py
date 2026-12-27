"""Pin map consistency: schematic nets <-> [pins] in src/system.toml <-> firmware (params.h and sources).

Convention: every `[pins]` entry `status_led = "GPIO5"` has a net named `STATUS_LED` (any case, with or without a
`PIN_` prefix, in any sheet) in the schematic, and the net reaches the MCU or SBC-header pin whose name is `GPIO5`.
Pin names are compared with the netlist's pin function, so name pins as the symbol does (`PA5`, `IO5`, `GPIO17`).
For a Raspberry Pi, `GPIOn` is the BCM number, as in the `Connector:Raspberry_Pi_2_3` symbol.

Netlist source, first that works: `kicad-cli sch export netlist` on src/electrical/*.kicad_sch (the schematic is the
source), else the pad nets and pad functions in src/electrical/*.kicad_pcb (a warning says so).
"""
from __future__ import annotations

import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from .. import env, layout
from ..firmware import fw_header
from ..params import Table
from ..electrical.pcb import _kid, _kids, parse_sexpr
from ..report import Finding

NAME = "pins"
PIN_USE = re.compile(r"\bPIN_([A-Z0-9_]+)\b")


@dataclass(frozen=True)
class Node:
    net: str
    ref: str
    pin: str
    func: str


def _norm(s: str) -> str:
    return s.strip().lstrip("/").rsplit("/", 1)[-1].upper()


def _net_key(name: str) -> str:
    n = _norm(name)
    return n[4:] if n.startswith("PIN_") else n


def func_matches(func: str, want: str) -> bool:
    """kicad-cli may append `_<pin number>` to a function name it has to disambiguate."""
    f, w = func.strip().upper(), want.strip().upper()
    return f == w or re.fullmatch(re.escape(w) + r"_\d+", f) is not None or w in f.split("/")


def parse_netlist_xml(text: str) -> list[Node]:
    root = ET.fromstring(text)
    return [
        Node(net.get("name", ""), n.get("ref", ""), n.get("pin", ""), n.get("pinfunction") or n.get("pinname") or "")
        for net in root.iter("net") for n in net.iter("node")
    ]


def parse_pcb_pads(text: str) -> list[Node]:
    out: list[Node] = []
    for fp in _kids(parse_sexpr(text), "footprint"):
        props = {p[1]: p[2] for p in _kids(fp, "property") if len(p) > 2}
        for pad in _kids(fp, "pad"):
            net = _kid(pad, "net")
            func = _kid(pad, "pinfunction")
            if net and len(net) > 2 and net[2]:
                out.append(Node(net[2], props.get("Reference", "?"), str(pad[1]), func[1] if func else ""))
    return out


def load_nodes(root: Path) -> tuple[list[Node], list[Finding]]:
    el = layout.electrical(root)
    saved = root / "build" / "electrical" / "netlist.xml"
    if env.reuse_build() and saved.exists():  # exported by this run's electrical job
        return parse_netlist_xml(saved.read_text()), []
    for sch in sorted(el.glob("*.kicad_sch")):
        cli = env.find_kicad_cli()
        if not cli:
            break
        with tempfile.TemporaryDirectory() as d:
            dst = Path(d) / "n.xml"
            r = subprocess.run([*cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", str(dst), str(sch)],
                               capture_output=True, text=True)
            if r.returncode == 0 and dst.exists():
                return parse_netlist_xml(dst.read_text()), []
            return [], [Finding(NAME, f"kicad-cli could not export a netlist from {sch.name}: {(r.stderr or r.stdout).strip()[:200]}")]
    for pcb in sorted(el.glob("*.kicad_pcb")):
        nodes = parse_pcb_pads(pcb.read_text())
        if nodes:
            return nodes, [Finding(NAME, f"compared against the nets on {pcb.name} (no schematic or no kicad-cli); install KiCad (.vibecad/setup --add kicad) for the schematic", "warning")]
    return [], [Finding(NAME, "no schematic netlist or board nets to compare [pins] with; only the firmware side was checked", "warning")]


def check_nodes(pins: dict[str, str], nodes: list[Node]) -> list[Finding]:
    out: list[Finding] = []
    by_net: dict[str, list[Node]] = {}
    for n in nodes:
        by_net.setdefault(_net_key(n.net), []).append(n)
    for key, want in pins.items():
        members = by_net.get(_net_key(key))
        if not members:
            out.append(Finding(NAME, f"pins.{key} = {want!r}: no net named {key.upper()} in the schematic"))
        elif not any(func_matches(m.func, want) for m in members):
            on = ", ".join(f"{m.ref}.{m.func or m.pin}" for m in members)
            out.append(Finding(NAME, f"pins.{key} = {want!r}: net {key.upper()} reaches {on}, none is {want}"))
    return out


def check_params(pins: dict[str, str]) -> list[Finding]:
    out: list[Finding] = []
    seen: dict[str, str] = {}
    for k, v in pins.items():
        if v.upper() in seen:
            out.append(Finding(NAME, f"pins.{k} and pins.{seen[v.upper()]} are both {v!r}"))
        seen[v.upper()] = k
    return out


def check_firmware(root: Path, pins: dict[str, str], full: dict) -> list[Finding]:
    out: list[Finding] = []
    known = {re.sub(r"[^A-Za-z0-9]+", "_", k).strip("_").upper() for k in pins}
    used: set[str] = set()
    src = layout.firmware(root) / "src"
    files = [p for p in src.rglob("*") if p.suffix in (".c", ".h", ".cpp", ".hpp", ".ino")] if src.is_dir() else []
    for f in files:
        for m in PIN_USE.finditer(f.read_text(errors="replace")):
            used.add(m.group(1))
            if m.group(1) not in known:
                out.append(Finding(NAME, f"{f.relative_to(root)} uses PIN_{m.group(1)}, which is not in [pins]"))
    if files:
        for k in sorted(known - used):
            out.append(Finding(NAME, f"pins.{k.lower()} is in [pins] but no firmware source uses PIN_{k}", "warning"))
    hdr = root / "build" / "firmware" / "params.h"
    if hdr.exists() and hdr.read_text() != fw_header.generate(full):
        out.append(Finding(NAME, "build/firmware/params.h is stale; run ./vibecad firmware"))
    return out


def check(root: Path, params: Table, nodes: list[Node] | None = None) -> list[Finding]:
    full = params.to_dict()
    pins = full.get("pins") or {}
    if not pins:
        return []
    out = check_params(pins) + check_firmware(root, pins, full)
    extra: list[Finding] = []
    if nodes is None:
        nodes, extra = load_nodes(root)
    out += extra
    if nodes:
        out += check_nodes(pins, nodes)
    return out
