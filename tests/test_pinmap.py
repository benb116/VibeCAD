import shutil

from conftest import REPO
from vibecad.firmware import fw_header
from vibecad import params as params_mod
from vibecad.checks import pinmap
from vibecad.checks.pinmap import Node

EX = REPO / "examples" / "widget"

XML = """<export version="E"><nets>
<net code="1" name="/STATUS_LED"><node ref="U1" pin="12" pinfunction="GPIO5" pintype="bidirectional"/><node ref="R1" pin="1"/></net>
<net code="2" name="/BTN"><node ref="U1" pin="13" pinfunction="GPIO6_13"/></net>
</nets></export>"""


def project(tmp_path):
    shutil.copytree(EX, tmp_path / "p", dirs_exist_ok=True)
    p = tmp_path / "p"
    (p / "project.toml").write_text('[project]\nname="Widget"\n')
    return p


def msgs(fs, sev=None):
    return [str(f) for f in fs if sev is None or f.severity == sev]


def test_netlist_xml_matches():
    nodes = pinmap.parse_netlist_xml(XML)
    assert pinmap.check_nodes({"status_led": "GPIO5", "btn": "GPIO6"}, nodes) == []


def test_wrong_pin_and_missing_net():
    nodes = pinmap.parse_netlist_xml(XML)
    m = msgs(pinmap.check_nodes({"status_led": "GPIO7", "buzzer": "GPIO8"}, nodes))
    assert any("reaches U1.GPIO5" in x for x in m) and any("no net named BUZZER" in x for x in m)


def test_pin_prefix_and_pcb_pads():
    pcb = '(kicad_pcb (footprint "X" (property "Reference" "U1") (pad "3" smd rect (net 1 "PIN_LED") (pinfunction "PA5"))))'
    nodes = pinmap.parse_pcb_pads(pcb)
    assert nodes == [Node("PIN_LED", "U1", "3", "PA5")]
    assert pinmap.check_nodes({"led": "PA5"}, nodes) == []


def test_duplicate_pin_value():
    assert "both" in msgs(pinmap.check_params({"a": "GPIO5", "b": "gpio5"}))[0]


def test_firmware_sources(tmp_path):
    p = project(tmp_path)
    prm = params_mod.load(p)
    assert pinmap.check(p, prm, nodes=[]) == []
    (p / "src" / "firmware" / "src" / "x.c").write_text("int a = PIN_BUZZER;\n")
    m = msgs(pinmap.check(p, prm, nodes=[]))
    assert any("PIN_BUZZER" in x for x in m)


def test_stale_header(tmp_path):
    p = project(tmp_path)
    prm = params_mod.load(p)
    h = p / "build" / "firmware" / "params.h"
    h.parent.mkdir(parents=True)
    h.write_text(fw_header.generate(prm.to_dict()))
    assert pinmap.check(p, prm, nodes=[]) == []
    h.write_text("old")
    assert "stale" in msgs(pinmap.check(p, prm, nodes=[]))[0]


def test_example_only_warns(tmp_path):
    p = project(tmp_path)
    fs = pinmap.check(p, params_mod.load(p))
    assert fs and all(f.severity == "warning" for f in fs)
