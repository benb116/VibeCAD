"""A render's mesh does not depend on whether the part was just built or read back from the STEP cache."""
import pytest

from vibecad.render_common import mesh

build123d = pytest.importorskip("build123d")


def test_mesh_is_the_same_fresh_or_cached(tmp_path):
    fresh = build123d.Sphere(50)
    build123d.export_step(fresh, str(tmp_path / "s.step"))
    build123d.export_stl(fresh, str(tmp_path / "s.stl"))  # leaves a fine mesh on the shape
    cached = build123d.import_step(str(tmp_path / "s.step"))
    (fv, ft), (cv, ct) = mesh(fresh), mesh(cached)
    assert len(ft) == len(ct)
    assert len(ft) > 5000  # smooth, not the 868-triangle polygon
