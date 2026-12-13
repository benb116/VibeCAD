import pytest
from vibecad import fw_header, params
from vibecad.params import ParamsError, validate


def test_units_required():
    validate({"board": {"width_mm": 4.0, "name": "x", "on": True}})
    with pytest.raises(ParamsError, match="board.width"):
        validate({"board": {"width": 4.0}})
    with pytest.raises(ParamsError, match="holes"):
        validate({"board": {"holes": [[1, 2]]}})


def test_pins_are_strings():
    validate({"pins": {"led": "GPIO5"}})
    with pytest.raises(ParamsError):
        validate({"pins": {"led": 5}})


def test_attribute_access(tmp_path):
    (tmp_path / "project.toml").write_text('[project]\nname="x"\n')
    (tmp_path / "src" / "params").mkdir(parents=True)
    (tmp_path / "src" / "params" / "system.toml").write_text("[board]\nwidth_mm = 40.0\nholes_mm = [[1, 2]]\n")
    p = params.load(tmp_path)
    assert p.board.width_mm == 40.0 and p.board["holes_mm"] == [[1, 2]]
    with pytest.raises(AttributeError):
        p.board.depth_mm
    with pytest.raises(AttributeError):
        p.board.width_mm = 1


def test_vendor_params(tmp_path):
    (tmp_path / "src" / "params").mkdir(parents=True)
    (tmp_path / "vendor" / "motor" / "params").mkdir(parents=True)
    (tmp_path / "vendor" / "motor" / "params" / "system.toml").write_text("[shaft]\nd_mm = 5.0\n")
    assert params.load(tmp_path).vendor.motor.shaft.d_mm == 5.0


def test_header():
    h = fw_header.generate({
        "board": {"width_mm": 40.0, "holes_mm": [[3.5, 3.5], [36.0, 3.5]], "name": 'a"b', "flip": True},
        "timing": {"period_ms": 500},
        "pins": {"led_data": "GPIO5"},
        "vendor": {"x": {"a_mm": 1.0}},
    })
    assert "#define PARAM_BOARD_WIDTH_MM 40.0" in h
    assert "#define PARAM_BOARD_HOLES_MM { { 3.5, 3.5 }, { 36.0, 3.5 } }" in h
    assert "#define PARAM_BOARD_HOLES_MM_COUNT 2" in h
    assert '#define PARAM_BOARD_NAME "a\\"b"' in h
    assert "#define PARAM_BOARD_FLIP 1" in h
    assert "#define PARAM_TIMING_PERIOD_MS 500" in h
    assert "#define PIN_LED_DATA GPIO5" in h
    assert "VENDOR" not in h


def test_header_bad_pin():
    with pytest.raises(ValueError):
        fw_header.generate({"pins": {"x": "not an id"}})
