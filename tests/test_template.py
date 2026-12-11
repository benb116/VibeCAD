import subprocess
import sys

import pytest
from conftest import ANSWER_SETS, TOOLS, overlay_example, render
from vibecad import config

BUILD = [sys.executable, "tools/build"]


def sh(cwd, *args, check=True):
    return subprocess.run([*BUILD, *args], cwd=cwd, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("name", ANSWER_SETS)
def test_renders_and_loads(tmp_path, name):
    dst = render(tmp_path / "p", ANSWER_SETS[name])
    cfg = config.load(dst)
    d = ANSWER_SETS[name]
    assert cfg.project.name == "Widget"
    assert cfg.electrical.board_house == d.get("board_house", "jlcpcb")
    assert cfg.firmware.toolchain == d.get("firmware_toolchain", "platformio")
    for f in ("CLAUDE.md", "README.md", ".copier-answers.yml", "electrical/widget.kicad_pcb",
              "electrical/widget.kicad_sch", ".github/workflows/build.yml", "params/system.toml",
              "tools/build"):
        assert (dst / f).exists(), f
    wf = (dst / ".github/workflows/build.yml").read_text()
    assert "${{ github.ref }}" in wf and "[[" not in wf
    import yaml
    assert yaml.safe_load(wf)["jobs"]["build"]["container"]["image"] == "ghcr.io/benb116/vibecad-dev:0.1.0"
    assert "[[" not in (dst / "CLAUDE.md").read_text()
    for w in (dst / ".github/workflows").glob("*.yml"):   # an unparsable workflow only fails on GitHub
        assert isinstance(yaml.safe_load(w.read_text()), dict), w
        wf_ = yaml.safe_load(w.read_text())
        for jn, job in wf_["jobs"].items():   # the dev image's /bin/sh is dash: no `set -o pipefail`
            if "container" in job:
                for st in job["steps"]:
                    assert not any(l.lstrip().startswith("gh ") or "$(gh " in l for l in st.get("run", "").splitlines()), \
                        (w, jn, "the dev image has no gh: call it from a job on a plain runner")
                    if "pipefail" in st.get("run", ""):
                        assert st.get("shell") == "bash" or wf_.get("defaults", {}).get("run", {}).get("shell") == "bash", (w, jn)
    # blank project: params match the blank board and decisions lint clean
    r = sh(dst, "check", "decisions", "kicad-params")
    assert r.returncode == 0, r.stdout + r.stderr


def test_unknown_vendor_is_a_clear_error(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    (dst / "project.toml").write_text(
        (dst / "project.toml").read_text().replace('board_house = "jlcpcb"', 'board_house = "acme"'))
    r = sh(dst, "check")
    assert r.returncode == 2 and "unknown board house 'acme'" in r.stderr and "jlcpcb" in r.stderr


def test_blank_firmware_is_not_a_build_failure(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    from vibecad import firmware

    class Cfg:  # a blank project has no firmware sources: warn, do not run PlatformIO
        class firmware:
            toolchain = "platformio"

    import shutil
    if not shutil.which("pio"):
        import types
        import unittest.mock as m
        with m.patch("shutil.which", return_value="/bin/true"):
            findings = firmware.run(dst, Cfg)
    else:
        findings = firmware.run(dst, Cfg)
    assert [f.severity for f in findings] == ["warning"]
