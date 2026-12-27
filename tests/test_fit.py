"""`check fit` must see overlapping parts (build123d 0.14's intersect() returns a ShapeList without .volume)."""
import pytest

pytest.importorskip("build123d")
from build123d import Box, Pos  # noqa: E402

from vibecad.checks import fit  # noqa: E402


def run(tmp_path, a, b):
    return fit.check(tmp_path, {"asm": {"a": a, "b": b}})


def test_overlap_is_reported(tmp_path):
    assert fit.overlap_volume(Box(10, 10, 10), Pos(5, 0, 0) * Box(10, 10, 10)) == pytest.approx(500)
    f = run(tmp_path, Box(10, 10, 10), Pos(5, 0, 0) * Box(10, 10, 10))
    assert len(f) == 1 and "interfere by 500" in f[0].message


def test_separate_parts_pass(tmp_path):
    assert run(tmp_path, Box(10, 10, 10), Pos(20, 0, 0) * Box(10, 10, 10)) == []


def test_measuring_error_is_a_finding(tmp_path):
    class Broken:
        def intersect(self, other):
            raise RuntimeError("boom")

    f = run(tmp_path, Broken(), Box(1, 1, 1))
    assert len(f) == 1 and "could not measure" in f[0].message


def test_pair_configs_filter(tmp_path):
    from vibecad.mechanical import Shapes

    (tmp_path / "src/mechanical/checks").mkdir(parents=True)
    (tmp_path / "src/mechanical/checks/fit.toml").write_text(
        '[[pair]]\na = "a"\nb = "b"\ncontact = true\nconfigs = ["closed"]\n')

    def asm(config):
        s = Shapes({"a": Box(10, 10, 10), "b": Pos(30, 0, 0) * Box(10, 10, 10)})
        s.config = config
        return s

    assert len(fit.check(tmp_path, {"w": asm("closed")})) == 1   # must touch when closed, and does not
    assert fit.check(tmp_path, {"w@open": asm("open")}) == []     # the rule does not apply when open
