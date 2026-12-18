import pytest
from vibecad import config


def write(tmp_path, text):
    (tmp_path / "project.toml").write_text(text)
    return tmp_path


def test_minimal(tmp_path):
    c = config.load(write(tmp_path, '[project]\nname="x"\n'))
    assert c.electrical.board_house == "jlcpcb" and c.mechanical.backend == "build123d"


def test_unknown_vendor_lists_known(tmp_path):
    with pytest.raises(config.ConfigError) as e:
        config.load(write(tmp_path, '[project]\nname="x"\n[electrical]\nboard_house="acme"\n'))
    assert "electrical.board_house" in str(e.value) and "jlcpcb" in str(e.value)


def test_unknown_key(tmp_path):
    with pytest.raises(config.ConfigError, match="extra|Extra"):
        config.load(write(tmp_path, '[project]\nname="x"\n[sourcing]\ndistrib=[]\n'))


def test_list_vendor(tmp_path):
    with pytest.raises(config.ConfigError, match="distributor"):
        config.load(write(tmp_path, '[project]\nname="x"\n[sourcing]\ndistributors=["digikey","nope"]\n'))


def test_find_root(tmp_path):
    write(tmp_path, '[project]\nname="x"\n')
    sub = tmp_path / "a" / "b"
    sub.mkdir(parents=True)
    assert config.find_root(sub) == tmp_path.resolve()


@pytest.mark.parametrize("backend", ["freecad", "hybrid"])
def test_planned_backend_is_rejected_not_ignored(tmp_path, backend):
    with pytest.raises(config.ConfigError) as e:
        config.load(write(tmp_path, f'[project]\nname="x"\n[mechanical]\nbackend="{backend}"\n'))
    assert "planned, not built" in str(e.value) and "build123d" in str(e.value)
