"""Assembly configurations: CONFIGS = [...] makes build(ctx, config) run once per pose, each its own scene."""
import pytest

from vibecad import mechanical


class Mod:
    __name__ = "assembly_x"


def with_configs(configs):
    m = Mod()
    m.CONFIGS = configs
    return m


def test_no_configs():
    assert mechanical.assembly_configs(Mod()) == []


def test_configs_listed():
    assert mechanical.assembly_configs(with_configs(["closed", "open"])) == ["closed", "open"]


@pytest.mark.parametrize("bad", [["a", "a"], ["has space"], ["a@b"], [""], [1]])
def test_bad_config_names(bad):
    with pytest.raises(ValueError, match="CONFIGS"):
        mechanical.assembly_configs(with_configs(bad))


def test_scene_names():
    assert mechanical.scene_name("widget", None) == "widget"
    assert mechanical.scene_name("widget", "closed", 0) == "widget"
    assert mechanical.scene_name("widget", "open", 1) == "widget@open"
