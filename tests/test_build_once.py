"""`./vibecad all` and `ci` build each discipline once and adopt its documentation outputs straight away, as the CI jobs do,
so `docs` does not re-run every KiCad export (as `./vibecad electrical --only ...` subprocesses) on outputs it has just made."""
from types import SimpleNamespace

from conftest import TOOLS  # noqa: F401  (puts the tooling on sys.path)
from vibecad import build, changes, mechanical
from vibecad.electrical import build as electrical
from vibecad.firmware import build as firmware


def stub(monkeypatch):
    calls = []
    monkeypatch.setattr(electrical, "run", lambda root, only=None: calls.append("electrical") or [])
    monkeypatch.setattr(mechanical, "build_all", lambda root, force=False: calls.append("mechanical") or ({}, {}, []))
    monkeypatch.setattr(mechanical, "render_all", lambda *a, **k: calls.append("render"))
    monkeypatch.setattr(build.fit, "check", lambda *a, **k: [])
    monkeypatch.setattr(firmware, "run", lambda root, cfg: calls.append("firmware") or [])
    monkeypatch.setattr(firmware, "record", lambda root, f: calls.append("record"))

    def docs(root, force, check_only, domain=None, adopt=False):
        calls.append(("docs", force, domain, adopt))
        return []

    monkeypatch.setattr(build, "cmd_docs", docs)
    monkeypatch.setattr(build, "run_checks", lambda *a, **k: [])
    monkeypatch.setattr(build, "all_checks", lambda *a, **k: [])
    return calls


def test_all_adopts_each_discipline_and_never_forces_a_second_build(monkeypatch, tmp_path):
    calls = stub(monkeypatch)
    monkeypatch.setattr(build.config, "find_root", lambda r: tmp_path)
    monkeypatch.setattr(build.config, "load", lambda r: SimpleNamespace())
    monkeypatch.setattr(build.params_mod, "load", lambda r: None)
    assert build.main(["all"]) == 0
    assert calls == ["electrical", ("docs", False, "electrical", True), "mechanical", "render",
                     ("docs", False, "mechanical", True), "firmware", "record", ("docs", True, "other", False)]
    assert calls.count("electrical") == 1


def test_ci_adopts_after_each_discipline_then_rebuilds_only_the_rest(monkeypatch, tmp_path):
    calls = stub(monkeypatch)
    monkeypatch.setattr(changes, "run", lambda root, base, everything=False: {"kicad": True, "mech": True, "firmware": True})
    monkeypatch.setattr(changes, "changed_files", lambda root, base: [])
    build.cmd_ci(tmp_path, SimpleNamespace(), None, False)
    assert calls == ["electrical", ("docs", False, "electrical", True), "mechanical", "render",
                     ("docs", False, "mechanical", True), "firmware", "record", ("docs", False, None, False)]


def test_ci_skips_adopting_a_discipline_that_did_not_change(monkeypatch, tmp_path):
    calls = stub(monkeypatch)
    monkeypatch.setattr(changes, "run", lambda root, base, everything=False: {"kicad": False, "mech": False, "firmware": False})
    monkeypatch.setattr(changes, "changed_files", lambda root, base: [])
    build.cmd_ci(tmp_path, SimpleNamespace(), "origin/main", False)
    assert calls == [("docs", False, None, False)]
