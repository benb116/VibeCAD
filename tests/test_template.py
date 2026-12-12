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
    has_pcb = d.get("has_pcb", True)
    for f in ("AGENTS.md", "CLAUDE.md", ".claude/skills/release/SKILL.md", ".agents/skills/release/SKILL.md", ".codex/config.toml", ".gemini/settings.json", "docs/template/agents.md", "README.md", ".copier-answers.yml", ".github/workflows/build.yml", "params/system.toml",
              "tools/build", "docs/orders.toml", "docs/template/update.md", "docs/template/changelog.md"):
        assert (dst / f).exists(), f
    for f in ("electrical/widget.kicad_pcb", "electrical/widget.kicad_sch"):
        assert (dst / f).exists() == has_pcb, f
    assert cfg.electrical.tool == ("kicad" if has_pcb else "none")
    wf = (dst / ".github/workflows/build.yml").read_text()
    assert "${{ github.ref }}" in wf and "[[" not in wf
    import yaml
    assert yaml.safe_load(wf)["jobs"]["build"]["container"]["image"] == "ghcr.io/benb116/vibecad-dev:0.1.0"
    assert "[[" not in (dst / "AGENTS.md").read_text()
    assert (dst / "CLAUDE.md").read_text().startswith("@AGENTS.md")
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


def test_no_pcb_project_builds_and_checks_without_kicad(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["no-pcb"])
    assert not (dst / "electrical").exists()
    from vibecad import outputs
    assert not any(o.needs == "electrical" for o in outputs.load(dst))
    r = sh(dst, "electrical")
    assert r.returncode == 0 and "no custom board" in r.stdout
    r = sh(dst, "check", "decisions", "kicad-params", "board-rules", "orders", "budget")
    assert r.returncode == 0, r.stdout + r.stderr
    r = sh(dst, "orders")
    assert r.returncode == 0 and "No orders yet" in r.stdout


def test_orders_lint(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    (dst / "docs/orders.toml").write_text(
        '[[order]]\nid = "O1"\nvendor = "jlcpcb"\nstatus = "shipped"\ntotal_usd = 12.5\n'
        '[[order]]\nid = "O1"\nvendor = "x"\nstatus = "lost"\n')
    r = sh(dst, "check", "orders")
    assert r.returncode == 1
    assert "needs an `ordered` date" in r.stdout and "duplicate id" in r.stdout and "status 'lost'" in r.stdout


def test_add_board_later(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["no-pcb"])
    r = sh(dst, "add-board")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (dst / "electrical/widget.kicad_pcb").exists()
    assert config.load(dst).electrical.tool == "kicad"
    from vibecad import outputs
    assert any(o.needs == "electrical" for o in outputs.load(dst))
    r = sh(dst, "add-board")
    assert r.returncode != 0
    assert sh(dst, "check", "kicad-params").returncode == 0


def test_agent_files_are_generated_and_in_step(tmp_path):
    """One canonical copy (AGENTS.md, .agents/skills, sourcing.mcp); everything agent-specific is derived."""
    from conftest import REPO
    from vibecad import agents

    for root in (REPO / "template/project", render(tmp_path / "p", ANSWER_SETS["defaults"])):
        assert agents.check(root, ["pcbparts"]) == [], root
    dst = tmp_path / "p"
    (dst / ".agents/skills/release/SKILL.md").write_text((dst / ".agents/skills/release/SKILL.md").read_text() + "\nedit\n")
    assert any("differs" in f.message for f in agents.check(dst, ["pcbparts"]))
    assert "tools/build agents" in sh(dst, "check", "agents").stdout + sh(dst, "check", "agents").stderr
    assert sh(dst, "agents").returncode == 0
    assert sh(dst, "check", "agents").returncode == 0
    assert (dst / ".claude/skills/release/SKILL.md").read_text().endswith("edit\n")
