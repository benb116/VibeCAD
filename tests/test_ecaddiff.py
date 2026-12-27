"""Semantic diff of KiCad board and schematic files (ecaddiff.py), and its place in the viewer manifest."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "template/project/.vibecad"))
from vibecad.review import ecaddiff  # noqa: E402

PCB = (Path(__file__).resolve().parents[1] / "examples/widget/src/electrical/widget.kicad_pcb").read_text()

SCH = '''(kicad_sch (lib_symbols (symbol "Device:R" (property "Reference" "R" (at 0 0 0))))
  (symbol (lib_id "Device:R") (at 10 20 0) (property "Reference" "R1" (at 0 0 0)) (property "Value" "10k" (at 0 0 0)) (property "Footprint" "R_0402" (at 0 0 0)))
  (symbol (lib_id "power:GND") (at 1 1 0) (property "Reference" "#PWR01" (at 0 0 0)) (property "Value" "GND" (at 0 0 0)))
  (label "VLED" (at 0 0 0)) (wire (pts (xy 0 0) (xy 5 0))))'''


def test_parse_quotes_and_nesting():
    assert ecaddiff.parse('(a "b c" (d 1) "e\\"f")') == ["a", "b c", ["d", "1"], 'e"f']


def test_identical_files_have_no_changes():
    assert ecaddiff.board_changes(PCB, PCB) == []
    assert ecaddiff.schematic_changes(SCH, SCH) == []


def test_board_move_value_add_remove():
    moved = PCB.replace("(at 103.5 103.5)", "(at 104.5 103.5)", 1)
    ch = ecaddiff.board_changes(PCB, moved)
    assert [(c["ref"], c["kind"]) for c in ch] == [("H1", "moved")] and "1.00 mm" in ch[0]["text"]
    assert ch[0]["x"] == 104.5
    renamed = PCB.replace('"Value" "MountingHole"', '"Value" "Hole"', 1)
    assert ecaddiff.board_changes(PCB, renamed)[0]["text"] == "H1 value MountingHole -> Hole"
    gone = ecaddiff.board_changes(PCB, "(kicad_pcb)")
    assert gone and all(c["kind"] == "removed" for c in gone)


def test_board_net_and_routing_changes():
    a = '(kicad_pcb (net 1 "A") (net 2 "B") (footprint "L:F" (layer "F.Cu") (at 0 0) (property "Reference" "U1") (pad "1" smd rect (net 1 "A"))) (segment (net 1)))'
    b = a.replace('(pad "1" smd rect (net 1 "A"))', '(pad "1" smd rect (net 2 "B"))').replace("(segment (net 1))", "(via (net 2))")
    kinds = {(c["kind"], c["text"]) for c in ecaddiff.board_changes(a, b)}
    assert ("net", "U1 pad 1: net A -> B") in kinds
    assert ("routing", "net A: tracks 1 -> 0, vias 0 -> 0") in kinds and ("routing", "net B: tracks 0 -> 0, vias 0 -> 1") in kinds


def test_schematic_changes_ignore_library_symbols_and_power_flags():
    new = SCH.replace('"10k"', '"22k"').replace('(label "VLED" (at 0 0 0))', '(label "VCC" (at 0 0 0))').replace("(xy 5 0)", "(xy 6 0)")
    texts = [c["text"] for c in ecaddiff.schematic_changes(SCH, new)]
    assert "R1 value 10k -> 22k" in texts
    assert "net label VCC added" in texts and "net label VLED removed" in texts
    assert "wires: 1 added, 1 removed" in texts
    assert not any("#PWR" in t or "R " == t[:2] for t in texts)
