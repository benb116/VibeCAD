"""Parts and assemblies are built once for a given set of inputs, then read back from their STEP files."""
import pytest
from conftest import ANSWER_SETS, overlay_example, render

from vibecad import mechanical
from vibecad.records import outputs
from vibecad.records.noise import png_same
from vibecad.render_common import colored

pytest.importorskip("build123d")

ASSEMBLY = """from build123d import Box, Color, Compound, Pos

CONFIGS = ["closed", "open"]


def build(ctx, config):
    lift = {"closed": 0, "open": 40}[config]
    red, blue = Box(2, 2, 2), Pos(3, 0, 0) * Box(2, 2, 2)
    red.color, blue.color = Color(1, 0, 0), Color(0, 0, 1)
    pair = Pos(0, 0, 60) * Compound(children=[red, blue])
    return {"lid": Pos(0, 0, 20 + lift) * ctx.part("lid"), "base": ctx.part("base"), "extra": {"pair": pair}}
"""


@pytest.fixture
def proj(tmp_path, monkeypatch):
    p = render(tmp_path / "p", ANSWER_SETS["no-firmware"])
    overlay_example(p)
    (p / "src/mechanical/assemblies/widget.py").write_text(ASSEMBLY)
    monkeypatch.chdir(p)  # parts `import params`, which finds the project from here
    return p


def build(proj, **kw):
    log: list[str] = []
    _, assemblies, findings = mechanical.build_all(proj, log=log.append, **kw)
    assert not findings
    built = [m for m in log if "assembly" in m]
    return assemblies, built


def facts(shapes):
    return [(name, round(s.volume, 3), tuple(round(v, 3) for v in s.bounding_box().center()),
             sorted(str(c) for _, c in colored(s))) for name, s in shapes.items()]


def cached(built):
    return [m.endswith("(cached)") for m in built]


def test_second_build_reads_the_assembly_back(proj, tmp_path):
    cold, built = build(proj)
    assert cached(built) == [False, False]
    mechanical.render_all(proj, {}, cold, log=lambda _: None)
    png = proj / "src/mechanical/generated/assembly-widget.png"
    before = png.read_bytes()
    warm, built = build(proj)
    assert cached(built) == [True, True]
    assert list(warm) == list(cold) == ["widget", "widget@open"]
    for scene in cold:
        assert facts(warm[scene]) == facts(cold[scene])  # same names in the same order, geometry and colours
        assert warm[scene].config == cold[scene].config
    mechanical.render_all(proj, {}, warm, log=lambda _: None)
    assert png_same(before, png.read_bytes())
    assert cached(build(proj, force=True)[1]) == [False, False]


@pytest.mark.parametrize("path", ["src/mechanical/assemblies/widget.py", "src/mechanical/parts/lid.py", "src/system.toml"])
def test_an_edited_input_rebuilds(proj, path):
    build(proj)
    f = proj / path
    f.write_text(f.read_text() + "\n# changed\n")
    assert cached(build(proj)[1]) == [False, False]


def test_board_and_missing_files(proj):
    board = mechanical.board_step(proj)
    board.parent.mkdir(parents=True, exist_ok=True)
    from build123d import Box, export_step

    export_step(Box(10, 10, 1), str(board))
    part_key = mechanical._key(proj, proj / "src/mechanical/parts/lid.py")
    build(proj)
    stamped = board.read_text()
    board.write_text(stamped.replace("FILE_NAME('", "FILE_NAME('again ", 1))  # an export timestamp is not a change
    assert cached(build(proj)[1]) == [True, True]
    assert mechanical._key(proj, proj / "src/mechanical/parts/lid.py") == part_key
    export_step(Box(11, 10, 1), str(board))
    assert mechanical._key(proj, proj / "src/mechanical/parts/lid.py") != part_key  # a part may import the board
    assert cached(build(proj)[1]) == [False, False]
    (proj / "build/mechanical/assemblies/widget@open/lid.step").unlink()
    assert cached(build(proj)[1]) == [True, False]


def test_check_scripts_are_not_inputs(proj):
    render_output = next(o for o in outputs.load(proj) if o.path == "src/mechanical/generated/*.png")
    build(proj)
    before = outputs.inputs_hash(proj, render_output)
    script = proj / "src/mechanical/checks/topple.py"
    script.parent.mkdir(exist_ok=True)
    script.write_text("print('ok')\n")
    assert cached(build(proj)[1]) == [True, True]
    assert outputs.inputs_hash(proj, render_output) == before


def test_built_part_reads_the_current_build_and_never_a_stale_one(proj, monkeypatch):
    monkeypatch.setenv("VIBECAD_ROOT", str(proj))
    lid = proj / "src/mechanical/parts/lid.py"
    ran = proj / "ran.txt"
    note = f"\nopen({str(ran)!r}, 'a').write('x')\n"  # runs whenever the part's code does
    lid.write_text(lid.read_text() + note)
    volume = mechanical.built_part("lid").volume  # not built yet: made from the code
    assert ran.read_text() == "x" and not (proj / "build/mechanical/lid.step").exists()
    build(proj)
    ran.write_text("")
    assert mechanical.built_part("lid").volume == pytest.approx(volume)
    assert ran.read_text() == ""  # read back, the code did not run
    lid.write_text(lid.read_text() + "\n\n_build = build\n\n\ndef build():\n    from build123d import Box\n    return Box(1, 2, 3)\n")
    assert mechanical.built_part("lid").volume == pytest.approx(6)
    with pytest.raises(FileNotFoundError, match="no part 'nope'"):
        mechanical.built_part("nope")


def test_built_part_keeps_the_labels_of_a_part_in_pieces(proj):
    (proj / "src/mechanical/parts/badge.py").write_text(
        '"""A two-colour badge."""\nfrom build123d import Box, Color, Compound, Pos\n\n\ndef build():\n'
        "    a, b = Box(2, 2, 2), Pos(3, 0, 0) * Box(2, 2, 2)\n    a.label, a.color, b.label, b.color = 'plate', Color(1, 0, 0), 'text', Color(0, 0, 1)\n"
        "    return Compound(children=[a, b], label='badge')\n")
    build(proj)
    assert [c.label for c in mechanical.built_part("badge", proj).children] == ["plate", "text"]
