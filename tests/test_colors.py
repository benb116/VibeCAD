"""Colours set in build123d survive the STEP files the viewer and renders read."""
import pytest

from vibecad.render_common import PALETTE, colored, for_export

build123d = pytest.importorskip("build123d")
RED, BLUE = (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)


def box(color=None, x=0):
    b = build123d.Pos(x, 0, 0) * build123d.Box(1, 1, 1)
    if color:
        b.color = build123d.Color(*color)
    return b


def round_trip(shape, path):
    build123d.export_step(for_export(shape), str(path))
    return build123d.import_step(str(path))


def by_x(shape):
    return [c for s, c in sorted(colored(shape), key=lambda p: p[0].center().X)]


@pytest.mark.parametrize("move", [0, 10])
def test_multi_colour_part_keeps_its_colours_when_placed(tmp_path, move):
    part = build123d.Compound(children=[box(RED), box(BLUE, 3), box(None, 6)])
    got = round_trip(build123d.Pos(move, 0, 0) * part, tmp_path / "p.step")
    assert by_x(got) == [RED, BLUE, None]
    assert got.bounding_box().center().X == pytest.approx(move + 3)


def test_single_and_uncoloured_shapes(tmp_path):
    assert by_x(round_trip(box(RED), tmp_path / "a.step")) == [RED]
    assert by_x(round_trip(box(), tmp_path / "b.step")) == [None]


def test_render_layers_prefer_forced_then_own_then_palette():
    from vibecad.render import layers

    shapes = {"a": box(RED), "b": box()}
    assert [x["color"] for x in layers(shapes)] == [RED, PALETTE[1]]
    assert [x["color"] for x in layers(shapes, fallback={"a": "#000000", "b": "#111111"})] == [RED, "#111111"]
    assert [x["color"] for x in layers(shapes, colors={"a": "#222222"})] == ["#222222", PALETTE[1]]
