"""Setup and build follow the firmware toolchain in project.toml: no PlatformIO for avr-gcc."""
import shutil
import subprocess
import sys

import pytest

from conftest import ANSWER_SETS, render


def _import(dst):
    sys.path.insert(0, str(dst / ".vibecad"))
    from vibecad import config, env
    from vibecad.firmware import build as firmware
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


def test_platformio_ci_caches_packages_and_objects(tmp_path):
    import yaml
    pio = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "firmware_toolchain": "platformio"})
    wf = (pio / ".github/workflows/build.yml").read_text()
    steps = yaml.safe_load(wf)["jobs"]["firmware"]["steps"]
    assert any("actions/cache" in str(s.get("uses")) for s in steps)
    assert any("PLATFORMIO_BUILD_CACHE_DIR" in (s.get("env") or {}) for s in steps)
    other = render(tmp_path / "q", {**ANSWER_SETS["defaults"], "firmware_toolchain": "none"})
    assert ".platformio" not in (other / ".github/workflows/build.yml").read_text()   # no PlatformIO cache without PlatformIO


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


def test_custom_toolchain_runs_project_commands_and_legacy_names_load(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "firmware_toolchain": "custom"})
    config, env, firmware = _import(dst)
    assert not (dst / "src/firmware/platformio.ini").exists() and not (dst / "src/firmware/Makefile").exists()
    f = env.project_features(dst)
    assert not f["firmware"] and not f["avr"]
    toml = dst / "project.toml"
    cfg = config.load(dst)
    assert [x.severity for x in firmware.run(dst, cfg)] == ["warning"]  # no commands set
    (dst / "src/firmware/src").mkdir(parents=True, exist_ok=True)
    (dst / "src/firmware/src/a.c").write_text("x\n")
    toml.write_text(toml.read_text().replace('toolchain = "custom"', 'toolchain = "custom"\ntest = "echo $VIBECAD_FIRMWARE_GEN > ran.txt"\nbuild = "false"'))
    findings = firmware.run(dst, config.load(dst))
    assert (dst / "src/firmware/ran.txt").read_text().strip().endswith("build/firmware")
    assert [f.message for f in findings] == ["firmware build failed: false"]
    toml.write_text(toml.read_text().replace('toolchain = "custom"', 'toolchain = "zephyr"'))
    assert config.load(dst).firmware.toolchain == "custom"
    assert firmware.commands(config.load(dst))["test"].startswith("echo")


def test_make_preset_and_overrides(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "firmware_toolchain": "make"})
    config, env, firmware = _import(dst)
    c = firmware.commands(config.load(dst))
    assert c["test"] == "make test" and c["build"] == "make" and c["artifacts"]
    f = env.project_features(dst)
    assert not f["firmware"] and not f["avr"]
