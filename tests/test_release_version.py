"""Version computation for the template's Release workflow (tools/release_version.py)."""
import importlib.util
import pytest
from conftest import REPO

spec = importlib.util.spec_from_file_location("release_version", REPO / "tools" / "release_version.py")
rv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rv)

TAGS = ["v0.1.0", "v0.2.0", "v0.2.1", "fw-v9.9.9", "v0.3.0-rc.1"]


@pytest.mark.parametrize("level,want", [("patch", "0.2.2"), ("minor", "0.3.0"), ("major", "1.0.0")])
def test_bump_from_latest_stable(level, want):
    assert rv.compute(TAGS, level) == want


def test_default_is_patch_and_blank_explicit_is_ignored():
    assert rv.compute(TAGS, "patch", "  ") == "0.2.2"


def test_tags_sort_numerically_not_alphabetically():
    assert rv.compute(["v0.9.0", "v0.10.0", "v0.2.0"], "patch") == "0.10.1"


@pytest.mark.parametrize("level,want", [("patch", "0.0.1"), ("minor", "0.1.0"), ("major", "1.0.0")])
def test_no_prior_tag(level, want):
    assert rv.compute([], level) == want
    assert rv.compute(["v0.1.0-rc.1", "fw-v1.0.0"], level) == want  # pre-release and other tags do not count


def test_explicit_overrides_bump():
    assert rv.compute(TAGS, "patch", "1.4.0") == "1.4.0"
    assert rv.compute(TAGS, "major", "v0.2.5") == "0.2.5"
    assert rv.compute(TAGS, "patch", "0.3.0-rc.2") == "0.3.0-rc.2"


@pytest.mark.parametrize("bad", ["1.0", "abc", "01.0.0", "1.0.0-", "1.0.0 beta"])
def test_explicit_must_be_semver(bad):
    with pytest.raises(rv.ReleaseVersionError, match="not semver"):
        rv.compute(TAGS, "patch", bad)


@pytest.mark.parametrize("old", ["0.2.1", "0.2.0", "0.1.9", "0.2.1-rc.1"])
def test_explicit_must_be_newer_than_latest_stable(old):
    with pytest.raises(rv.ReleaseVersionError, match="not newer"):
        rv.compute(TAGS, "patch", old)


def test_existing_tag_is_refused():
    with pytest.raises(rv.ReleaseVersionError, match="already exists"):
        rv.compute(TAGS + ["v0.3.0-rc.1"], "patch", "0.3.0-rc.1")


def test_bad_bump():
    with pytest.raises(rv.ReleaseVersionError):
        rv.compute(TAGS, "huge")


def test_cli(tmp_path, capsys):
    f = tmp_path / "tags"
    f.write_text("v1.2.3\n")
    assert rv.main(["--tags", str(f), "--bump", "minor"]) == 0
    assert capsys.readouterr().out.strip() == "1.3.0"
    assert rv.main(["--tags", str(f), "--version", "1.2.3"]) == 1
