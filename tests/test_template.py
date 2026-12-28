import os
import subprocess
import sys

import pytest
from conftest import ANSWER_SETS, TOOLS, overlay_example, render
from vibecad import config

BUILD = [sys.executable, "./vibecad"]


def sh(cwd, *args, check=True):
    return subprocess.run([*BUILD, *args], cwd=cwd, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("name", ANSWER_SETS)
def test_renders_and_loads(tmp_path, name):
    dst = render(tmp_path / "p", ANSWER_SETS[name])
    cfg = config.load(dst)
    d = ANSWER_SETS[name]
    assert cfg.project.name == "Widget"
    assert cfg.electrical.board_house == (d["add_board"] if isinstance(d.get("add_board"), str) else "jlcpcb")
    assert cfg.firmware.toolchain == d.get("firmware_toolchain", "platformio")
    has_pcb = bool(d.get("add_board"))
    for f in ("AGENTS.md", "CLAUDE.md", ".claude/skills/release/SKILL.md", ".vibecad/skills/release/SKILL.md", ".vibecad/docs/agents.md", "README.md",
              ".copier-answers.yml", ".github/workflows/build.yml", "src/system.toml", "vibecad", "docs/orders/README.md", "docs/architecture.md",
              ".vibecad/docs/update.md", ".vibecad/docs/changelog.md", ".vibecad/docs/dev-environment.md", "src/mechanical/README.md", "src/firmware/README.md"):
        assert (dst / f).exists(), f
    for f in ("src/electrical/widget.kicad_pcb", "src/electrical/widget.kicad_sch", "src/electrical/README.md"):
        assert (dst / f).exists() == has_pcb, f
    for gone in ("tools", "docs/overview", "docs/template", "electrical", "mechanical", "firmware", "params", "scripts", ".agents", ".codex", ".gemini"):
        assert not (dst / gone).exists(), gone   # default harness is claude only; nothing from the old layout
    assert cfg.electrical.tool == ("kicad" if has_pcb else "none")
    wf = (dst / ".github/workflows/build.yml").read_text()
    assert "${{ github.ref }}" in wf and "[[" not in wf
    import yaml
    jobs = yaml.safe_load(wf)["jobs"]
    assert jobs["electrical"]["container"] == "${{ fromJSON(needs.env.outputs.container) }}" and "env" in jobs
    assert "[[" not in (dst / "AGENTS.md").read_text()
    assert (dst / "CLAUDE.md").read_text().startswith("@AGENTS.md")
    assert cfg.agents.harnesses == d.get("agent_harnesses", ["claude"])
    for w in (dst / ".github/workflows").glob("*.yml"):   # an unparsable workflow only fails on GitHub
        assert isinstance(yaml.safe_load(w.read_text()), dict), w
        wf_ = yaml.safe_load(w.read_text())
        for jn, job in wf_["jobs"].items():   # the KiCad image's /bin/sh is dash: no `set -o pipefail`
            if "container" in job:
                for st in job["steps"]:
                    assert not any(l.lstrip().startswith("gh ") or "$(gh " in l for l in st.get("run", "").splitlines()), \
                        (w, jn, "the KiCad image has no gh: call it from a job on a plain runner")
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
    from vibecad.firmware import build as firmware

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
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    assert not (dst / "src" / "electrical").exists()
    from vibecad.records import outputs
    assert not any(o.needs == "electrical" for o in outputs.load(dst))
    r = sh(dst, "electrical")
    assert r.returncode == 0 and "no custom board" in r.stdout
    r = sh(dst, "check", "decisions", "kicad-params", "board-rules", "orders", "budget")
    assert r.returncode == 0, r.stdout + r.stderr
    r = sh(dst, "orders")
    assert r.returncode == 0 and "No orders yet" in r.stdout


def _orders(dst, index, **files):
    d = dst / "docs/orders"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.csv").write_text(index)
    for n, t in files.items():
        (d / n).write_text(t)


HDR = "id,vendor,status,description,ordered,expected,delivered,tracking,order_ref,release,shipping_usd,tax_usd,total_usd,file\n"


def test_orders_lint(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    _orders(dst, HDR + "O1,jlcpcb,shipped,,,,,,,,,,12.5,\nO1,x,lost,,,,,,,,,,,gone.csv\nO2,x,planned\n")
    r = sh(dst, "check", "orders")
    assert r.returncode == 1
    for msg in ("needs an `ordered` date", "duplicate id", "status 'lost'", "file 'gone.csv' is not in docs/orders/"):
        assert msg in r.stdout, msg


def test_orders_files_totals_and_orphans(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    _orders(dst, HDR + "O1,jlcpcb,delivered,boards,2026-01-15,,2026-01-29,,,,6,0,,\nO2,mcmaster,ordered,screws,2026-02-01,,,,,,,,99,\nO3,x,planned,,,,,,,,,,,note.txt\n",
            **{"O1-boards.csv": "mpn,qty,unit_usd\nATTINY1616,5,1.00\n", "O2-screws.csv": "item,qty,unit_usd\nM2,10,0.50\n",
               "note.txt": "anything", "stray.pdf": "x"})
    r = sh(dst, "check", "orders")
    assert r.returncode == 0, r.stdout
    assert "but total_usd is 99.00" in r.stdout and "stray.pdf belongs to no order" in r.stdout
    t = sh(dst, "orders").stdout
    assert "$11.00" in t and "O1-boards.csv" in t   # O1 total computed: 5 x 1.00 + 6; O2 spend uses its stated 99
    assert "Spent on placed orders: $110.00" in t


def test_orders_legacy_file_warns_and_migrates(tmp_path):
    import pathlib
    from vibecad.fab import orders, orders_legacy
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    old = tmp_path / "orders.toml"
    old.write_text('[[order]]\nid = "O1"\nvendor = "jlcpcb"\nstatus = "ordered"\nwhat = "5x board"\ntotal_usd = 18.4\nordered = "2026-01-15"\n'
                   '[[order]]\nid = "O2"\nvendor = "mcmaster"\nstatus = "planned"\nwhat = "screws"\nnotes = "later"\n')
    assert orders_legacy.migrate_legacy(old, dst) == 2
    rows, findings = orders.load(dst)
    assert [(o.id, o.total_usd, o.description) for o in rows] == [("O1", 18.4, "5x board"), ("O2", None, "screws (later)")]
    assert not [f for f in findings if f.severity == "error"]
    assert orders_legacy.migrate_legacy(old, dst) == 0   # never overwrites an index
    (dst / "docs/orders.toml").write_text("# stub")
    assert "no longer read" in sh(dst, "check", "orders").stdout


def test_add_board_later(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    r = sh(dst, "add-board")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (dst / "src/electrical/widget.kicad_pcb").exists()
    assert config.load(dst).electrical.tool == "kicad"
    from vibecad.records import outputs
    assert any(o.needs == "electrical" for o in outputs.load(dst))
    r = sh(dst, "add-board")
    assert r.returncode != 0
    assert sh(dst, "check", "kicad-params").returncode == 0


def test_add_board_takes_a_house(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    assert config.load(dst).electrical.tool == "none" and not (dst / "src/electrical").exists()
    r = sh(dst, "add-board", "--house", "acme")
    assert r.returncode != 0 and "unknown board house" in (r.stdout + r.stderr) and not (dst / "src/electrical").exists()
    r = sh(dst, "add-board", "--house", "oshpark")
    assert r.returncode == 0, r.stdout + r.stderr
    cfg = config.load(dst)
    assert cfg.electrical.tool == "kicad" and cfg.electrical.board_house == "oshpark"
    assert (dst / "src/electrical/README.md").exists()


def test_agent_files_are_generated_and_in_step(tmp_path):
    """One canonical copy (AGENTS.md, .vibecad/skills, sourcing.mcp); everything agent-specific is derived."""
    from vibecad.agents import files as agents

    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "agent_harnesses": ["claude", "codex"]})
    assert agents.check(dst, config.load(dst)) == []
    (dst / ".agents/skills/release/SKILL.md").write_text((dst / ".agents/skills/release/SKILL.md").read_text() + "\nedit\n")
    assert any("differs" in f.message for f in agents.check(dst, config.load(dst)))
    out = sh(dst, "check", "agents")
    assert out.returncode == 1 and "./vibecad agents" in out.stdout + out.stderr
    assert sh(dst, "agents").returncode == 0
    assert sh(dst, "check", "agents").returncode == 0
    assert "edit" not in (dst / ".agents/skills/release/SKILL.md").read_text()


def test_part_selection_covers_mechanical_parts_and_is_reachable(tmp_path):
    """Mechanical design and research must route bought hardware through part-selection, in every chosen agent."""
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "agent_harnesses": ["claude", "codex"]})
    for root in (".vibecad/skills", ".claude/skills", ".agents/skills"):
        sel = (dst / root / "part-selection/SKILL.md").read_text()
        head = sel.split("---")[1]
        assert "mechanical" in head and "screws" in head, root   # the description is what triggers the skill
        assert "## Mechanical parts" in sel and "sourcing.distributors" in sel and "purchased" in sel, root
        mech = (dst / root / "mechanical-design/SKILL.md").read_text()
        assert "`part-selection` skill" in mech, root
        assert "part-selection" in (dst / root / "trade-study/SKILL.md").read_text(), root
    agents_md = (dst / "AGENTS.md").read_text()
    assert "`part-selection` skill" in agents_md and "screws, magnets, bearings" in agents_md
    assert "part-selection" in (dst / "src/mechanical/README.md").read_text()


def test_mechanical_catalog_suppliers_are_selectable(tmp_path):
    from vibecad.fab import profiles

    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "distributors": ["digikey", "mcmaster", "misumi"]})
    cfg = config.load(dst)
    assert cfg.sourcing.distributors == ["digikey", "mcmaster", "misumi"]
    names = profiles.resolve(cfg, None)   # every chosen distributor has an order-list profile
    assert {"mcmaster-bom", "misumi-bom"} <= set(names)


def test_only_chosen_harnesses_get_files(tmp_path):
    only = {
        "claude": {".claude/settings.json", ".claude/skills", ".mcp.json", "CLAUDE.md"},
        "codex": {".codex/config.toml", ".agents/skills"},
        "gemini": {".gemini/settings.json", ".agents/skills"},
        "other": {".agents/skills"},
    }
    every = set().union(*only.values())
    for h, want in only.items():
        dst = render(tmp_path / h, {**ANSWER_SETS["defaults"], "agent_harnesses": [h]})
        for f in want:
            assert (dst / f).exists(), (h, f)
        for f in every - want:
            assert not (dst / f).exists(), (h, f)
        assert sh(dst, "check", "agents").returncode == 0
    # an agent-less project is valid, and dropping a harness later removes its generated files (not other files)
    dst = tmp_path / "claude"
    (dst / ".claude/settings.local.json").write_text("{}")
    (dst / ".claude/skills/my-own").mkdir()
    (dst / ".claude/skills/my-own/SKILL.md").write_text("---\nname: my-own\n---\n")
    t = dst / "project.toml"
    t.write_text(t.read_text().replace('harnesses = ["claude"]', 'harnesses = ["codex"]'))
    assert sh(dst, "agents").returncode == 0
    assert (dst / ".agents/skills/release/SKILL.md").exists() and (dst / ".codex/config.toml").exists()
    assert not (dst / ".mcp.json").exists() and not (dst / "CLAUDE.md").exists() and not (dst / ".claude/settings.json").exists()
    assert not (dst / ".claude/skills/release").exists()
    assert (dst / ".claude/settings.local.json").exists() and (dst / ".claude/skills/my-own/SKILL.md").exists()


def test_unknown_harness_is_a_clear_error(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    t = dst / "project.toml"
    t.write_text(t.read_text().replace('harnesses = ["claude"]', 'harnesses = ["vim"]'))
    r = sh(dst, "check")
    assert r.returncode == 2 and "unknown agent harness 'vim'" in r.stderr and "codex" in r.stderr


def test_ci_command_runs_the_same_steps_locally(tmp_path):
    """`./vibecad ci` = what the Build workflow runs. Without KiCad it stops with the usual clear message; with
    --base and nothing changed, it only runs the checks."""
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    from conftest import git_init
    git_init(dst)
    r = sh(dst, "ci", "--base", "HEAD")
    assert r.returncode == 0, r.stdout + r.stderr


def test_workflows_do_not_call_the_wrapped_tools(tmp_path):
    """Everything CI builds must be runnable locally: workflow steps call ./vibecad, never the tools it wraps.
    This is a banned-word list; inline GitHub plumbing (template update, PR comments, release publish) is allowed."""
    import re

    import yaml
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    banned = re.compile(r"\b(kicad-cli|pio|pytest|build123d|xvfb-run)\b|\.vibecad/")
    for w in (dst / ".github/workflows").glob("*.yml"):
        if w.name == "template-update.yml":   # runs copier, builds nothing
            continue
        for job in yaml.safe_load(w.read_text())["jobs"].values():
            for st in job.get("steps", []):
                for line in st.get("run", "").splitlines():
                    assert not banned.search(line), (w.name, line)


def test_layout_resolves_old_and_new(tmp_path):
    from vibecad import layout
    old = tmp_path / "old"
    (old / "mechanical").mkdir(parents=True)
    (old / "params").mkdir()
    (old / "params" / "system.toml").write_text("")
    assert layout.mechanical(old) == old / "mechanical" and layout.params_file(old) == old / "params" / "system.toml"
    new = tmp_path / "new"
    (new / "src" / "mechanical").mkdir(parents=True)
    assert layout.mechanical(new) == new / "src" / "mechanical" and layout.electrical(new) == new / "src" / "electrical"


@pytest.mark.parametrize("has_pcb", [True, False])
def test_ci_env_picks_the_container_from_the_project(tmp_path, has_pcb):
    """CI runs a board project in KiCad's image and anything else on the plain runner; it needs only the standard library."""
    import json
    dst = render(tmp_path / "p", {"project_name": "Widget", "add_board": has_pcb})
    r = subprocess.run(["python3", "-S", "./vibecad", "ci-env"], cwd=dst, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = dict(l.split("=", 1) for l in r.stdout.splitlines())
    box = json.loads(out["container"])
    assert bool(box and box["image"].startswith("kicad/kicad:") and box["options"].startswith("--user root")) == has_pcb
    assert out["kicad"] == str(has_pcb).lower()
    assert out["bom"] == str(has_pcb).lower()   # bom-refresh reads the schematic's BOM: no board, nothing to look up
    import yaml
    for w in (dst / ".github/workflows").glob("*.yml"):
        for name, job in yaml.safe_load(w.read_text())["jobs"].items():
            if "container" in job:
                assert "env" in ([job["needs"]] if isinstance(job["needs"], str) else job["needs"]) and "env" in yaml.safe_load(w.read_text())["jobs"], (w.name, name)


def test_bom_refresh_is_skipped_without_a_bom(tmp_path):
    """The weekly refresh job (and the issue job after it) does not start for a project with no board."""
    import yaml
    dst = render(tmp_path / "p", {"project_name": "Widget", "add_board": False})
    jobs = yaml.safe_load((dst / ".github/workflows/bom-refresh.yml").read_text())["jobs"]
    assert "bom" in jobs["env"]["outputs"] and jobs["refresh"]["if"] == "needs.env.outputs.bom == 'true'"
    assert jobs["issue"]["needs"] == "refresh" and "if" not in jobs["issue"]   # skipped with its dependency


def test_build_workflow_has_a_job_per_discipline(tmp_path):
    """The Build workflow splits by discipline: only electrical (and the final build job) use KiCad's image, firmware runs on a plain runner."""
    import yaml
    dst = render(tmp_path / "p", ANSWER_SETS["board"])
    jobs = yaml.safe_load((dst / ".github/workflows/build.yml").read_text())["jobs"]
    assert {"env", "electrical", "mechanical", "firmware", "build", "checks"} <= set(jobs)
    assert "changes" not in jobs and {"mech", "firmware", "kicad", "container"} <= set(jobs["env"]["outputs"])   # one bootstrap job, not two in series
    assert "container" in jobs["electrical"] and not any("container" in jobs[j] for j in ("mechanical", "firmware", "build"))
    assert "--domain firmware" in str(jobs["firmware"]["steps"]) and "--domain electrical" in str(jobs["electrical"]["steps"])
    assert set(jobs["checks"]["needs"]) >= {"electrical", "mechanical", "firmware", "build"}
    # the final job needs the Python tools only (build123d for the diff/viewer/budget), not the mechanical job's domain
    assert "--domain core" in str(jobs["build"]["steps"]) and "--domain mechanical" not in str(jobs["build"]["steps"])


def test_build_workflow_runs_the_full_check_unconditionally(tmp_path):
    """Every PR, push and fork PR runs a bare `./vibecad check` (all built-ins and project checks), after the outputs
    are regenerated and before the bot step; only the bot commit's re-check is limited, to stale-outputs."""
    import yaml
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    steps = yaml.safe_load((dst / ".github/workflows/build.yml").read_text())["jobs"]["build"]["steps"]
    runs = [(i, st) for i, st in enumerate(steps) if st.get("run", "").strip() == "./vibecad check"]
    assert len(runs) == 1, "exactly one bare ./vibecad check in the build job"
    i, st = runs[0]
    assert "if" not in st, "the full check must not be conditional (it used to run only when the bot pushed)"
    order = [s.get("run", "").strip() for s in steps]
    assert order.index("./vibecad docs") < i < order.index("./vibecad bot")
    bot_check = [s for s in steps if s.get("run", "").strip() == "./vibecad check stale-outputs"]
    assert len(bot_check) == 1 and "steps.bot.outputs.sha" in bot_check[0]["if"]


def test_workflows_only_read_declared_job_outputs(tmp_path):
    """An undeclared `needs.<job>.outputs.<name>` is an empty string, not an error: the job behind the `if` is just skipped."""
    import re

    import yaml
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    for w in (dst / ".github/workflows").glob("*.yml"):
        text = w.read_text()
        jobs = yaml.safe_load(text)["jobs"]
        for job, output in re.findall(r"needs\.([\w-]+)\.outputs\.([\w-]+)", text):
            assert output in jobs[job].get("outputs", {}), f"{w.name}: {job} does not declare the output {output!r}"


@pytest.mark.parametrize("domain", ["core", "mechanical", "firmware"])
def test_doctor_checks_only_the_jobs_domain(tmp_path, domain):
    """A CI job installs only its domain's tools, so doctor (the last step of setup) must not require the others'."""
    dst = render(tmp_path / "p", ANSWER_SETS["oshpark-avr"])   # a board and avr-gcc firmware
    bare = tmp_path / "bin"   # no kicad-cli, avr-gcc or make on PATH
    bare.mkdir()
    env = {**os.environ, "PATH": str(bare), "KICAD_CLI": "", "VIBECAD_NO_VENV": "1"}
    code = "import runpy,sys; from vibecad import env; env.kicad_status=lambda: ('missing', 'none'); sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
    env["PYTHONPATH"] = str(dst / ".vibecad")
    def doctor(*args):
        return subprocess.run([sys.executable, "-c", code, str(dst / ".vibecad/doctor"), *args], cwd=dst, env=env, capture_output=True, text=True)
    assert doctor().returncode == 1
    r = doctor("--domain", domain)
    assert "kicad    not checked" in r.stdout, r.stdout + r.stderr
    assert r.returncode == (1 if domain == "firmware" else 0), r.stdout + r.stderr
    assert doctor("--domain", "electrical").returncode == 1


def test_changes_runs_before_install_and_docs_merge_takes_the_jobs_entries(tmp_path):
    import json
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    r = subprocess.run(["python3", "-S", "./vibecad", "changes", "--all"], cwd=dst, capture_output=True, text=True)
    assert r.returncode == 0 and "firmware=true" in r.stdout, r.stderr
    import sys
    sys.path.insert(0, str(dst / ".vibecad"))
    from vibecad.records import outputs
    man = dst / ".github" / "outputs-manifest.json"
    man.write_text(json.dumps({"a": "1", "b": "1"}))
    f1, f2 = tmp_path / "f1.json", tmp_path / "f2.json"
    f1.write_text(json.dumps({"a": "2", "b": "1"}))
    f2.write_text(json.dumps({"a": "1", "b": "3"}))
    assert outputs.merge_manifests(dst, [f1, f2]) == ["a", "b"]
    assert json.loads(man.read_text()) == {"a": "2", "b": "3"}


def _without_heavy_deps(tmp_path):
    """An env where numpy, build123d and the other heavy packages cannot be imported, as on a machine before `.vibecad/setup`
    (pydantic stays: copier itself brings it)."""
    d = tmp_path / "nodeps"
    d.mkdir()
    (d / "sitecustomize.py").write_text(
        "import sys\n"
        "from importlib.abc import MetaPathFinder\n"
        "class _Block(MetaPathFinder):\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in {'numpy', 'build123d', 'matplotlib', 'PIL', 'fitz', 'pymupdf', 'easyeda2kicad', 'scipy'}:\n"
        "            raise ModuleNotFoundError(f\"No module named '{name}'\", name=name)\n"
        "sys.meta_path.insert(0, _Block())\n")
    import os
    return {**os.environ, "PYTHONPATH": str(d), "VIBECAD_NO_VENV": "1"}


def test_copier_tasks_and_agents_work_before_setup(tmp_path, monkeypatch):
    """`copier copy/update` runs `./vibecad agents` before anything is installed: it must not need numpy and friends."""
    env = _without_heavy_deps(tmp_path)
    probe = subprocess.run([sys.executable, "-c", "import numpy"], env=env, capture_output=True)
    assert probe.returncode != 0, "the import blocker does not work"
    for k in ("PYTHONPATH", "VIBECAD_NO_VENV"):
        monkeypatch.setenv(k, env[k])
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "agent_harnesses": ["claude"]})  # runs the copier tasks
    assert (dst / ".claude/skills/release/SKILL.md").exists(), "the copier task did not write the agent files"
    out = subprocess.run([sys.executable, "./vibecad", "agents"], cwd=dst, env=env, capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.startswith("wrote:"), out.stdout + out.stderr


def test_missing_packages_say_to_run_setup(tmp_path):
    env = _without_heavy_deps(tmp_path)
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    out = subprocess.run([sys.executable, "./vibecad", "check"], cwd=dst, env=env, capture_output=True, text=True)
    assert out.returncode != 0 and ".vibecad/setup" in out.stderr and "Traceback" not in out.stderr


def test_standard_hardware_library_works_with_the_pinned_build123d():
    from importlib.metadata import version

    from bd_warehouse.fastener import HexNut, SocketHeadCapScrew

    pins = (TOOLS / "requirements.txt").read_text()
    assert f"build123d=={version('build123d')}" in pins  # the library did not move it
    screw = SocketHeadCapScrew(size="M3-0.5", length=8, fastener_type="iso4762")
    nut = HexNut(size="M3-0.5", fastener_type="iso4032")
    assert screw.is_valid and nut.is_valid and screw.volume > nut.volume > 0


def test_reuse_build_reads_the_jobs_results(tmp_path, monkeypatch):
    """The final CI job has no KiCad or firmware toolchain: with VIBECAD_REUSE_BUILD=1 evidence comes from build/."""
    import json, sys
    dst = render(tmp_path / "p", {"project_name": "Widget", "has_pcb": False})
    sys.path.insert(0, str(dst / ".vibecad"))
    from vibecad import build, config
    from vibecad.firmware import build as firmware
    from vibecad.report import Finding
    monkeypatch.setenv("VIBECAD_REUSE_BUILD", "1")
    cfg = config.load(dst)
    try:
        build.run_evidence(dst, cfg, "firmware")
        raise AssertionError("expected RuntimeError")
    except RuntimeError:
        pass
    firmware.record(dst, [])
    assert build.run_evidence(dst, cfg, "firmware") == []
    firmware.record(dst, [Finding("firmware", "boom")])
    assert not firmware.marker(dst).exists()
    rep = dst / "build" / "electrical"
    rep.mkdir(parents=True)
    (rep / "erc.json").write_text(json.dumps({"sheets": []}))
    assert isinstance(build.run_evidence(dst, cfg, "erc"), list)


def test_update_from_before_add_board_keeps_the_projects_board(tmp_path):
    """v0.2.7 removed has_pcb/board_house and the template's src/electrical/. A plain `copier update` of an older project would
    delete its board and reset `tool`/`board_house`; the _migrations in copier.yml must put them back."""
    import shutil
    import re
    from conftest import REPO
    from copier import run_copy, run_update

    def git(*a, cwd):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)

    old_ref = subprocess.run(["git", "log", "-1", "--format=%H", "8252d52^"], cwd=REPO, capture_output=True, text=True)
    if old_ref.returncode != 0 or not old_ref.stdout.strip():
        pytest.skip("history before v0.2.7 is not available (shallow clone)")
    # A scratch template repo: the pre-v0.2.7 template tagged v0.2.6, then the current one tagged v0.2.8.
    tpl = tmp_path / "tpl"
    tpl.mkdir()
    git("init", "-q", "-b", "main", cwd=tpl)

    def load(ref):
        for p in tpl.iterdir():
            if p.name != ".git":
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        subprocess.run(f"git archive {ref} | tar -x -C {tpl}", shell=True, cwd=REPO, check=True)
        git("add", "-A", cwd=tpl)

    load(old_ref.stdout.strip())
    git("commit", "-q", "-m", "old", cwd=tpl)
    git("tag", "v0.2.6", cwd=tpl)
    proj = tmp_path / "proj"
    run_copy(str(tpl), str(proj), data={"project_name": "Widget", "has_pcb": True, "board_house": "oshpark"},
             defaults=True, unsafe=True, vcs_ref="v0.2.6", quiet=True)
    pcb = proj / "src/electrical/widget.kicad_pcb"
    assert pcb.exists()
    pcb.write_text(pcb.read_text() + "\n; my layout\n")
    git("init", "-q", "-b", "main", cwd=proj)
    git("add", "-A", cwd=proj)
    git("commit", "-q", "-m", "init", cwd=proj)

    load("HEAD")
    git("commit", "-q", "-m", "new", cwd=tpl)
    git("tag", "v0.2.8", cwd=tpl)
    run_update(str(proj), defaults=True, unsafe=True, overwrite=True, vcs_ref="v0.2.8", quiet=True, skip_answered=True)

    assert pcb.exists() and "; my layout" in pcb.read_text()
    assert (proj / "src/electrical/widget.kicad_sch").exists()
    cfg = config.load(proj)
    assert cfg.electrical.tool == "kicad" and cfg.electrical.board_house == "oshpark"
    assert not (proj / ".vibecad-update-keep").exists()


def test_update_converts_orders_toml_to_index_csv(tmp_path):
    """v0.2.9 replaced docs/orders.toml by docs/orders/index.csv; the _migrations in copier.yml carry the entries over."""
    import shutil
    from conftest import REPO
    from copier import run_copy, run_update

    def git(*a, cwd):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)

    tpl = tmp_path / "tpl"
    tpl.mkdir()
    git("init", "-q", "-b", "main", cwd=tpl)

    old_ref = subprocess.run(["git", "log", "-1", "--format=%H", "1c06c0b^"], cwd=REPO, capture_output=True, text=True)
    if old_ref.returncode != 0 or not old_ref.stdout.strip():
        pytest.skip("history before the orders change is not available (shallow clone)")

    def load(from_git):
        for p in tpl.iterdir():
            if p.name != ".git":
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        if from_git:   # the committed template: still has docs/orders.toml
            subprocess.run(f"git archive {old_ref.stdout.strip()} | tar -x -C {tpl}", shell=True, cwd=REPO, check=True)
        else:          # the working tree
            for n in ("copier.yml", "template", "migrations"):
                s = REPO / n
                shutil.copytree(s, tpl / n) if s.is_dir() else shutil.copy(s, tpl / n)
        git("add", "-A", cwd=tpl)

    load(True)
    git("commit", "-q", "-m", "old", cwd=tpl)
    git("tag", "v0.2.8", cwd=tpl)
    proj = tmp_path / "proj"
    run_copy(str(tpl), str(proj), data={"project_name": "Widget"}, defaults=True, unsafe=True, vcs_ref="v0.2.8", quiet=True)
    (proj / "docs/orders.toml").write_text('[[order]]\nid = "O1"\nvendor = "jlcpcb"\nstatus = "ordered"\nwhat = "5x board"\n'
                                           'total_usd = 18.4\nordered = "2026-01-15"\n')
    git("init", "-q", "-b", "main", cwd=proj)
    git("add", "-A", cwd=proj)
    git("commit", "-q", "-m", "init", cwd=proj)
    load(False)
    git("commit", "-q", "-m", "new", cwd=tpl)
    git("tag", "v0.2.9", cwd=tpl)
    run_update(str(proj), defaults=True, unsafe=True, overwrite=True, vcs_ref="v0.2.9", quiet=True, skip_answered=True)

    assert not (proj / "docs/orders.toml").exists() and not (proj / ".vibecad-update-keep").exists()
    r = sh(proj, "orders")
    assert r.returncode == 0 and "O1" in r.stdout and "$18.40" in r.stdout, r.stdout + r.stderr


def test_agents_md_block_is_managed_and_project_text_survives(tmp_path):
    from vibecad.agents import files as agents

    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    cfg = config.load(dst)
    text = (dst / "AGENTS.md").read_text()
    assert text.count(agents.BEGIN) == 1 and text.count(agents.END) == 1 and "## Project rules" in text
    assert "{distributors}" not in text and "[[" not in text
    assert agents.check(dst, cfg) == []
    # every template skill is named in the block
    for n in agents._skill_names(dst):
        assert f"`{n}`" in text, n
    # the project's own text outside the markers is untouched by regeneration and by a template change to the block
    (dst / "AGENTS.md").write_text(text.replace("## Project rules", "## Project rules\n\n- Keep the weight under 5 g.", 1))
    (dst / ".vibecad/agents-base.md").write_text((dst / ".vibecad/agents-base.md").read_text() + "\nNew template rule.\n")
    assert any("out of step" in f.message for f in agents.check(dst, cfg))
    assert sh(dst, "agents").returncode == 0
    new = (dst / "AGENTS.md").read_text()
    assert "New template rule." in new and "- Keep the weight under 5 g." in new
    assert agents.check(dst, cfg) == []
    # a hand edit inside the block fails the check; a damaged marker stops the writer without touching the file
    (dst / "AGENTS.md").write_text(new.replace("New template rule.", "My own rule."))
    assert any("edited by hand" in f.message for f in agents.check(dst, cfg))
    broken = new.replace(agents.END, "")
    (dst / "AGENTS.md").write_text(broken)
    r = sh(dst, "agents")
    assert r.returncode == 1 and "exactly one" in r.stdout and (dst / "AGENTS.md").read_text() == broken


def test_agents_md_from_before_the_block_is_migrated(tmp_path):
    """A project from v0.3.x: the template's bullets are replaced by the block; its own lines and bullets stay."""
    from vibecad.agents import files as agents

    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    cfg = config.load(dst)
    legacy = """# AGENTS.md

Widget: a mechatronic project (board, printed/machined parts, firmware) in one repo, built by CI.

- **Source** (edit these): `src/` and `docs/`.
- **Generated** (never hand-edit): `build/`.
- **Commands**: `./vibecad {electrical|mechanical}`
- Choices: `project.toml` (digikey, jlcpcb).
- **Template docs** are in `.vibecad/docs/`.

## Widget

- Keep the lid symmetric.
"""
    (dst / "AGENTS.md").write_text(legacy)
    assert agents.check(dst, cfg)
    assert sh(dst, "agents").returncode == 0
    new = (dst / "AGENTS.md").read_text()
    assert agents.check(dst, cfg) == [] and new.count(agents.BEGIN) == 1
    assert "- **Source**" not in new and "built by CI.\n\n- **" not in new
    assert new.index(agents.BEGIN) < new.index("## Widget") and "- Keep the lid symmetric." in new
    # with neither markers nor old bullets there is nothing to anchor on: say so, change nothing
    (dst / "AGENTS.md").write_text("# AGENTS.md\n\nJust mine.\n")
    r = sh(dst, "agents")
    assert r.returncode == 1 and agents.BEGIN in r.stdout and (dst / "AGENTS.md").read_text() == "# AGENTS.md\n\nJust mine.\n"

def test_every_job_that_installs_the_tools_restores_the_uv_cache_first(tmp_path):
    """`./vibecad setup` downloads Python and the CAD wheels: each job restores uv's cache (the tool-cache action) before it."""
    import yaml
    dst = render(tmp_path / "p", ANSWER_SETS["board"])
    action = yaml.safe_load((dst / ".github/actions/tool-cache/action.yml").read_text())
    assert any("actions/cache" in str(s.get("uses")) for s in action["runs"]["steps"])
    for w in (dst / ".github/workflows").glob("*.yml"):
        for name, job in yaml.safe_load(w.read_text())["jobs"].items():
            steps = job.get("steps", [])
            setups = [i for i, s in enumerate(steps) if "vibecad setup" in s.get("run", "")]
            for i in setups:
                assert any(s.get("uses") == "./.github/actions/tool-cache" for s in steps[:i]), (w.name, name)


def test_fab_workflow_gates_its_first_job_on_the_label(tmp_path):
    """A push to a PR without the `fab` label must not start the `env` job (a runner, a checkout and a skipped-check entry)."""
    import yaml
    dst = render(tmp_path / "p", ANSWER_SETS["board"])
    jobs = yaml.safe_load((dst / ".github/workflows/fab.yml").read_text())["jobs"]
    assert "'fab'" in jobs["env"]["if"] and "workflow_dispatch" in jobs["env"]["if"]
    assert "if" not in jobs["fab"] and jobs["fab"]["needs"] == "env" and jobs["comment"]["needs"] == "fab"


def test_mechanical_job_restores_the_built_parts_between_runs(tmp_path):
    """The part stamps in build/.cache/mechanical only help if the cache outlives the run; helpers and tooling must bust it."""
    import yaml
    dst = render(tmp_path / "p", ANSWER_SETS["board"])
    steps = yaml.safe_load((dst / ".github/workflows/build.yml").read_text())["jobs"]["mechanical"]["steps"]
    cache = next(s for s in steps if "actions/cache" in str(s.get("uses")))
    assert "build/.cache/mechanical" in cache["with"]["path"] and "build/mechanical" in cache["with"]["path"]
    # the exact key covers parts, helpers and tooling; the fallback drops only the parts, so one edited part rebuilds alone
    assert "src/mechanical/parts/**" in cache["with"]["key"] and "!src/mechanical/parts/**" in cache["with"]["restore-keys"]
    assert ".vibecad/vibecad/**" in cache["with"]["restore-keys"] and "src/system.toml" not in cache["with"]["restore-keys"]
    assert steps.index(cache) < next(i for i, s in enumerate(steps) if "vibecad mechanical" in s.get("run", ""))

def test_no_dev_container_left_in_docs_skills_or_messages():
    """The dev container was removed in v0.2.x: tell people the real command (`.vibecad/setup`, `.vibecad/doctor`).
    The changelog is history and may name it."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    pat = re.compile(r"dev[ -]?container|devcontainer|\btools/setup\b", re.I)
    image = re.compile(r"dev[ _-]image", re.I)  # history.md is the log and may name it
    hits = []
    for base in (root / "docs", root / "template", root / "AGENTS.md", root / "README.md"):
        for f in ([base] if base.is_file() else base.rglob("*")):
            if not f.is_file() or f.name == "changelog.md" or f.suffix in (".png", ".svg", ".json", ".js", ".glb"):
                continue
            try:
                text = f.read_text()
            except UnicodeDecodeError:
                continue
            hits += [f"{f.relative_to(root)}:{n}" for n, line in enumerate(text.splitlines(), 1)
                     if pat.search(line) or (f.name != "history.md" and image.search(line))]
    assert not hits, "stale reference to the removed dev container or tools/ scripts:\n" + "\n".join(hits)


def test_track_parses_numbers_and_updates_index(tmp_path):
    import sys
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    sys.path.insert(0, str(dst / ".vibecad"))
    from vibecad.fab import tracking
    assert tracking.parse_number("DHL 1234567890") == "1234567890"
    assert tracking.parse_number("https://t.17track.net/en#nums=RR123456789CN") == "RR123456789CN"
    assert tracking.parse_number("https://www.ups.com/track?tracknum=1Z999AA10123456784&loc=en") == "1Z999AA10123456784"
    assert tracking.parse_number("pending") == ""
    _orders(dst, HDR + "O1,jlcpcb,shipped,boards,2026-01-15,,,DHL 1234567890,,,,,12.5,\nO2,x,ordered,,2026-01-16,,,,,,,,,\nO3,x,delivered,,2026-01-01,,2026-01-05,1234567899,,,,,,\n")
    calls = []

    def http(method, url, headers, body):
        calls.append(body["trackingNumber"])
        return {"data": {"trackings": [{"shipment": {"statusMilestone": "delivered", "delivery": {"estimatedDeliveryDate": "2026-01-29T00:00:00Z"}},
                                        "events": [{"status": "Delivered", "occurrenceDatetime": "2026-01-28T10:00:00Z", "location": "Home"},
                                                   {"status": "In transit", "occurrenceDatetime": "2026-01-20T10:00:00Z"}]}]}}
    out = []
    f = tracking.run(dst, update=False, env={}, http=http, out=out.append)
    assert calls == [] and f and f[0].severity == "warning"
    f = tracking.run(dst, update=True, env={"SHIP24_API_KEY": "k"}, http=http, out=out.append)
    assert calls == ["1234567890"] and not f
    row = (dst / "docs/orders/index.csv").read_text().splitlines()[1]
    assert ",delivered," in row and "2026-01-28" in row
    assert sh(dst, "check", "orders").returncode == 0
