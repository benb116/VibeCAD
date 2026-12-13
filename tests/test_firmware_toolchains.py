"""Setup and build follow the firmware toolchain in project.toml: no PlatformIO for avr-gcc."""
import shutil
import subprocess
import sys

import pytest

from conftest import ANSWER_SETS, render


def _import(dst):
    sys.path.insert(0, str(dst / ".vibecad"))
    from vibecad import config, env, firmware
    return config, env, firmware


def test_avr_project_has_makefile_and_no_platformio(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["oshpark-avr"])
    assert (dst / "src/firmware/Makefile").exists()
    assert not (dst / "src/firmware/platformio.ini").exists()
    _, env, _ = _import(dst)
    f = env.project_features(dst)
    assert f["avr"] and not f["firmware"]


def test_platformio_project_has_no_makefile(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "firmware_toolchain": "platformio"})
    assert (dst / "src/firmware/platformio.ini").exists()
    assert not (dst / "src/firmware/Makefile").exists()
    _, env, _ = _import(dst)
    f = env.project_features(dst)
    assert f["firmware"] and not f["avr"]


def test_no_toolchain_needs_nothing(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "firmware_toolchain": "none"})
    _, env, _ = _import(dst)
    f = env.project_features(dst)
    assert not f["firmware"] and not f["avr"]


@pytest.mark.skipif(not shutil.which("make") or not shutil.which("gcc"), reason="needs make and a host compiler")
def test_avr_firmware_runs_host_tests(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["oshpark-avr"])
    fw = dst / "src/firmware"
    (fw / "src").mkdir(exist_ok=True)
    (fw / "test").mkdir(exist_ok=True)
    (fw / "src/main.c").write_text("int main(void) { return 0; }\n")
    (fw / "src/add.c").write_text("int add(int a, int b) { return a + b; }\n")
    (fw / "test/test_main.c").write_text("int add(int, int);\nint main(void) { return add(2, 2) == 4 ? 0 : 1; }\n")
    config, _, firmware = _import(dst)
    cfg = config.load(dst) if hasattr(config, "load") else None
    findings = firmware.run(dst, cfg)
    msgs = [f.message for f in findings]
    assert not any("make test failed" in m for m in msgs), msgs
    if not shutil.which("avr-gcc"):
        assert any("avr-gcc not found" in m for m in msgs)
    assert (dst / "build/firmware/params.h").exists()
