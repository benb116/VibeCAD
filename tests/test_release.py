"""Versions, release guarantees, notes and status. Git history is built in a temp repo; no KiCad needed
(the guarantees that rebuild are covered by --no-rebuild here and by the workflow in CI)."""
import json
import subprocess
import sys

import pytest
from conftest import ANSWER_SETS, TOOLS, git_init, overlay_example, render

from vibecad.release import versions  # noqa: E402  (conftest puts tools/ on sys.path)

BUILD = [sys.executable, "./vibecad"]


def sh(cwd, *args):
    return subprocess.run([*BUILD, *args], cwd=cwd, capture_output=True, text=True)


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


def commit(cwd, msg):
    git(cwd, "add", "-A")
    git(cwd, "commit", "-q", "-m", msg)


# ---------------------------------------------------------------- release-next (the workflow's manual run)

@pytest.mark.parametrize("tags,stage,bump,patch_line,want", [
    ([], "auto", "auto", False, "v1.0.0-proto.1"),
    ([], "release", "auto", False, "v1.0.0"),
    (["v1.0.0-proto.1"], "auto", "auto", False, "v1.0.0-proto.2"),
    (["v1.0.0-proto.2"], "evt", "auto", False, "v1.0.0-evt.1"),
    (["v1.0.0-evt.2"], "auto", "auto", False, "v1.0.0-evt.3"),
    (["v1.0.0-evt.2"], "release", "auto", False, "v1.0.0"),
    (["v1.0.0-proto.1", "v1.0.0-pvt.1"], "pvt", "auto", False, "v1.0.0-pvt.2"),
    (["v1.0.0"], "auto", "auto", False, "v1.1.0-proto.1"),
    (["v1.0.0"], "auto", "major", False, "v2.0.0-proto.1"),
    (["v1.0.0"], "auto", "patch", False, "v1.0.1"),
    (["v1.0.0"], "auto", "auto", True, "v1.0.1"),
    (["v1.0.0"], "evt", "minor", False, "v1.1.0-evt.1"),
    (["v1.0.0", "v1.1.0-evt.2"], "auto", "major", False, "v2.0.0-proto.1"),
    (["v1.0.0", "v1.1.0-proto.1"], "auto", "minor", False, "v1.1.0-proto.2"),
    (["v1.0.0-proto.1"], "auto", "minor", False, "v1.1.0-proto.1"),
    (["fw-v9.9.9", "v1.0.0-proto.1"], "auto", "auto", False, "v1.0.0-proto.2"),
])
def test_release_next(tags, stage, bump, patch_line, want):
    assert versions.suggest(tags, stage, bump, patch_line)[0].tag == want


@pytest.mark.parametrize("tags,stage,bump", [
    (["v1.0.0-dvt.1"], "evt", "auto"),            # no going back
    (["v1.0.0"], "beta", "auto"),
    (["v1.0.0"], "auto", "huge"),
])
def test_release_next_refuses(tags, stage, bump):
    with pytest.raises(versions.VersionError):
        versions.suggest(tags, stage, bump)


# ---------------------------------------------------------------- versions

def test_stage_order_is_not_alphabetical():
    tags = ["v1.0.0", "v1.0.0-pvt.1", "v1.0.0-dvt.2", "v1.0.0-evt.1", "v1.0.0-proto.10", "v1.0.0-proto.2", "v0.9.0", "v1.0.1",
            "fw-v1.4.0", "latest"]
    assert [v.tag for v in versions.sort_tags(tags)] == [
        "v0.9.0", "v1.0.0-proto.2", "v1.0.0-proto.10", "v1.0.0-evt.1", "v1.0.0-dvt.2", "v1.0.0-pvt.1", "v1.0.0", "v1.0.1"]


def test_short_form_and_marks():
    v = versions.parse("v1.0.0-evt.2")
    assert v.short == "1.0 EVT2" and v.is_prerelease and v.base == "1.0.0"
    assert versions.parse("v1.0.0").short == "1.0" and versions.parse("v1.2.1").short == "1.2.1"
    assert versions.marks("REV 1.0  evt2", v)  # spacing and case do not matter
    assert versions.marks("Widget 1.0 EVT2", v) and versions.marks("1.0 evt2", v)
    assert not versions.marks("1.0 EVT21", v) and not versions.marks("11.0 EVT2", v)
    assert versions.marks("v1.0.0-evt.2", v)
    assert versions.next_build(v).tag == "v1.0.0-evt.3" and versions.next_build(versions.parse("v1.0.0")) is None


@pytest.mark.parametrize("bad", ["1.0.0", "v1.0", "v1.0.0-beta.1", "v1.0.0-evt", "v1.0.0-evt.0", "fw-v1.0.0", "v01.0.0x"])
def test_bad_tags(bad):
    with pytest.raises(versions.VersionError):
        versions.parse(bad)


# ---------------------------------------------------------------- a project with history

@pytest.fixture()
def proj(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "firmware_toolchain": "none", "agent_harnesses": ["claude", "codex"]})
    overlay_example(dst)
    git_init(dst)
    git(dst, "tag", "v1.0.0-proto.1")
    f = dst / "src/system.toml"
    f.write_text(f.read_text().replace("wall_mm = 2.0", "wall_mm = 2.4"))
    commit(dst, "Thicker walls (#4)")
    d = next((dst / "docs/decisions").glob("0002-*.md"))
    d.write_text(d.read_text().replace("status: accepted", "status: accepted").rstrip() + "\n- 2026-12-11: clarified.\n")
    commit(dst, "Merge pull request #5 from x/y\n\nClarify the standoff decision")
    return dst


def test_release_next_command(proj):
    r = sh(proj, "release-next")
    assert r.returncode == 0 and r.stdout.strip() == "tag=v1.0.0-proto.2", r.stderr
    assert "Thicker walls (#4)" in r.stderr and "`1.0 PROTO2`" in r.stderr and "0002-board-on-standoffs" in r.stderr
    assert sh(proj, "release-next", "--stage", "evt").stdout.strip() == "tag=v1.0.0-evt.1"
    assert sh(proj, "release-next", "--bump", "major").stdout.strip() == "tag=v2.0.0-proto.1"
    assert sh(proj, "release-next", "--tag", "v1.0.0-proto.1").returncode == 0   # existing tag: re-publish
    assert sh(proj, "release-next", "--tag", "v0.9.0").returncode == 1
    assert sh(proj, "release-next", "--bump", "patch").stdout.strip() == "tag=v1.0.1"


def test_notes_and_changelog(proj):
    git(proj, "tag", "v1.0.0-proto.2")
    r = sh(proj, "release", "notes", "v1.0.0-proto.2")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Changes since v1.0.0-proto.1" in r.stdout
    assert "Thicker walls (#4)" in r.stdout and "Clarify the standoff decision (#5)" in r.stdout
    assert "Marked on the hardware as **1.0 PROTO2**" in r.stdout and "Pre-release" in r.stdout
    assert "D2" in r.stdout  # the decision file changed
    log = sh(proj, "release", "changelog").stdout
    assert log.index("v1.0.0-proto.2") < log.index("v1.0.0-proto.1")  # newest first


def test_release_check_rules_and_waivers(proj):
    r = sh(proj, "release", "check", "v1.0.0-proto.2", "--no-rebuild", "--offline")
    assert r.returncode == 1
    assert "[error] marking: no silkscreen text" in r.stdout
    assert "[error] stale-outputs" in r.stdout  # nothing was ever built in this repo
    assert "refused" in r.stdout
    # the mark on the board satisfies the marking rule
    pcb = next((proj / "src" / "electrical").glob("*.kicad_pcb"))
    pcb.write_text(pcb.read_text().rstrip().rstrip(")") + '\t(gr_text "1.0 PROTO2" (at 110 110) (layer "F.SilkS") (effects (font (size 1 1))))\n)\n')
    commit(proj, "Mark the board")
    r = sh(proj, "release", "check", "v1.0.0-proto.2", "--no-rebuild", "--offline")
    assert "marking" not in r.stdout
    # a decision waives the remaining rule for this one release
    (proj / "docs/decisions/0009-waive-stale.md").write_text(
        "---\nid: D9\ntitle: Release proto 2 with stale outputs\nstatus: accepted\ndate: 2026-12-11\nwaives: [stale-outputs]\n"
        "release: v1.0.0-proto.2\n---\n\n## Decision\n\nShip it.\n\n## Why\n\nBench only.\n")
    commit(proj, "Waive")
    r = sh(proj, "release", "check", "v1.0.0-proto.2", "--no-rebuild", "--offline")
    assert r.returncode == 0, r.stdout
    assert "[waived] stale-outputs" in r.stdout and "waived by D9" in r.stdout
    notes = sh(proj, "release", "notes", "v1.0.0-proto.2").stdout
    assert "## Waivers" in notes and "`stale-outputs` waived by D9" in notes
    # the waiver is for that tag only
    r = sh(proj, "release", "check", "v1.0.0-proto.3", "--no-rebuild", "--offline")
    assert r.returncode == 1 and "[error] stale-outputs" in r.stdout


def test_waiver_decisions_are_linted(proj):
    (proj / "docs/decisions/0009-bad.md").write_text(
        "---\nid: D9\ntitle: Bad\nstatus: accepted\ndate: 2026-12-11\nwaives: [vibes]\n---\n\n## Decision\n\nx\n")
    r = sh(proj, "check", "decisions")
    assert r.returncode == 1
    assert "vibes" in r.stdout and "needs release" in r.stdout


def test_waivers_file(proj):
    (proj / "docs/waivers.toml").write_text(
        '[[waiver]]\nrelease = "v1.0.0-proto.2"\nrules = ["stale-outputs", "marking"]\nreason = "Bench only."\n')
    commit(proj, "Waive")
    assert sh(proj, "check", "release-rules").returncode == 0
    r = sh(proj, "release", "check", "v1.0.0-proto.2", "--no-rebuild", "--offline")
    assert r.returncode == 0, r.stdout
    assert "[waived] stale-outputs" in r.stdout and "waived by docs/waivers.toml" in r.stdout
    notes = sh(proj, "release", "notes", "v1.0.0-proto.2").stdout
    assert "`stale-outputs` waived by docs/waivers.toml: Bench only." in notes
    r = sh(proj, "release", "check", "v1.0.0-proto.3", "--no-rebuild", "--offline")
    assert r.returncode == 1 and "[error] stale-outputs" in r.stdout


def test_bad_waivers_file_waives_nothing(proj):
    (proj / "docs/waivers.toml").write_text(
        '[[waiver]]\nrelease = "v1.0.0-proto.2"\nrules = ["vibes"]\nreason = "x"\n[[waiver]]\nrules = ["stale-outputs"]\n')
    r = sh(proj, "check", "release-rules")
    assert r.returncode == 1
    assert "'vibes' is not a release rule" in r.stdout and "waiver 2: release" in r.stdout
    r = sh(proj, "release", "check", "v1.0.0-proto.2", "--no-rebuild", "--offline")
    assert r.returncode == 1 and "[error] stale-outputs" in r.stdout


def test_release_refuses_a_tag_off_main(proj):
    git(proj, "checkout", "-q", "-b", "feature")
    (proj / "x.txt").write_text("x")
    commit(proj, "wip")
    git(proj, "checkout", "-q", "main")
    git(proj, "tag", "v1.0.0-proto.3", "feature")
    r = sh(proj, "release", "check", "v1.0.0-proto.3", "--ref", "feature", "--no-rebuild", "--offline")
    assert "[error] branch" in r.stdout and "[error] tag" not in r.stdout
    r = sh(proj, "release", "check", "v1.0.0-wip", "--no-rebuild", "--offline")
    assert "[error] tag" in r.stdout and "not a hardware version tag" in r.stdout


def test_package_collects_flat_named_assets(proj):
    from vibecad import config
    from vibecad.release import guarantees as release

    cfg = config.load(proj)
    (proj / "src" / "electrical" / "generated").mkdir(parents=True, exist_ok=True)
    (proj / "src/electrical/generated/bom.csv").write_text("Refs,Value,Footprint,Qty,MPN\nR1,10k,R_0603,1,RC0603\n")
    (proj / "build/fab/jlcpcb").mkdir(parents=True)
    (proj / "build/fab/jlcpcb/gerbers.zip").write_bytes(b"PK")
    (proj / "build/fab/jlcpcb/MANIFEST.json").write_text("{}")
    (proj / "build/fab/hand-assembly").mkdir(parents=True)
    (proj / "build/fab/hand-assembly/ibom.html").write_text("<html>ibom</html>")
    out = release.package(proj, cfg, "v1.0.0-proto.1")
    names = sorted(p.name for p in out.iterdir())
    assert "widget-v1.0.0-proto.1-jlcpcb-gerbers.zip" in names
    assert "widget-v1.0.0-proto.1-hand-assembly-ibom.html" in names
    assert "widget-v1.0.0-proto.1-bom.csv" in names and "RELEASE-NOTES.md" in names
    manifest = json.loads((out / "widget-v1.0.0-proto.1-release.json").read_text())
    assert manifest["prerelease"] and manifest["short"] == "1.0 PROTO1" and manifest["files"]


def test_status_reports_lines_blockers_and_waivers(proj):
    git(proj, "tag", "v1.0.0-proto.2", "HEAD~1")
    git(proj, "checkout", "-q", "-b", "release/1.x", "v1.0.0-proto.1")
    (proj / "fix.txt").write_text("fix")
    commit(proj, "Production fix (#7)")
    git(proj, "checkout", "-q", "main")
    (proj / "docs/decisions/0009-waive.md").write_text(
        "---\nid: D9\ntitle: Waive stock\nstatus: accepted\ndate: 2026-12-11\nwaives: [stock]\nrelease: v1.0.0-proto.3\n---\n\n## Decision\n\nx\n")
    commit(proj, "Waiver (#8)")
    r = subprocess.run([sys.executable, "./vibecad", "status"], cwd=proj, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = r.stdout
    assert "main: last v1.0.0-proto.2 (1.0 PROTO2)" in out
    assert "release/1.x: last v1.0.0-proto.1" in out
    assert "Production fix (#7)" in out and "fixes here that main does not have" in out
    assert "the next build (v1.0.0-proto.3)" in out and "No," in out
    assert "D9 waives stock for v1.0.0-proto.3" in out
    brief = subprocess.run([sys.executable, "./vibecad", "status", "--brief"], cwd=proj, capture_output=True, text=True).stdout
    assert 0 < len(brief) < len(out) and "Not checked here" not in brief
    js = json.loads(subprocess.run([sys.executable, "./vibecad", "status", "--json"], cwd=proj, capture_output=True, text=True).stdout)
    assert js["next_tag"] == "v1.0.0-proto.3" and js["waivers"][0]["open"]


def test_session_hook_and_workflows_are_in_the_template(proj):
    settings = json.loads((proj / ".claude/settings.json").read_text())
    cmd = settings["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    assert 'vibecad" status --brief' in cmd and cmd.endswith("|| true")
    import tomllib
    codex = tomllib.loads((proj / ".codex/config.toml").read_text())
    assert 'vibecad" status --brief' in codex["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    assert codex["mcp_servers"]["pcbparts"]["url"].startswith("https://")
    for wf in ("release", "fab", "bom-refresh", "template-update"):
        text = (proj / f".github/workflows/{wf}.yml").read_text()
        assert ("ci-env" in text or wf == "template-update") and "[[" not in text
    rel = (proj / ".github/workflows/release.yml").read_text()
    assert "release package" in rel and "--prerelease" in rel and "--verify-tag" in rel
    assert "release-next" in rel and "workflow_dispatch" in rel and "publish:" in rel and "--target" in rel
    for s in ("release", "status", "design-review", "pr-walkthrough"):
        assert (proj / f".claude/skills/{s}/SKILL.md").read_text().startswith("---\nname: " + s)


def test_review_file_does_not_trigger_a_full_rebuild():
    from vibecad import changes

    assert not any(changes.classify([".github/review.toml"]).values())
    assert all(changes.classify([".github/workflows/build.yml"]).values())
    assert all(changes.classify([".vibecad/capabilities/jlcpcb.toml"]).values())


# ---------------------------------------------------------------- release-rules.toml

def _rules(proj, text):
    (proj / ".github/release-rules.toml").write_text(text)


def _snapshot(proj, lifecycle="eol", stock=500):
    out = proj / "build/sourcing"
    out.mkdir(parents=True, exist_ok=True)
    (out / "bom-status.json").write_text(json.dumps({"lines": [
        {"refs": "U1", "mpn": "ABC123", "need": 10,
         "offers": [{"distributor": "digikey", "stock": stock, "lifecycle": lifecycle}]}]}))


def test_template_ships_optional_default_rules(proj):
    from vibecad.release import release_rules
    loaded = release_rules.load(proj)
    assert not loaded.problems
    assert {r.id for r in loaded.rules} >= {"lifecycle", "stock-margin"}


def test_custom_rules_apply_from_their_stage(proj):
    from vibecad.release import release_rules
    loaded = release_rules.load(proj)
    _snapshot(proj, "eol")
    assert not release_rules.evaluate(proj, versions.parse("v1.0.0-evt.1"), loaded, online=True)
    got = release_rules.evaluate(proj, versions.parse("v1.0.0-dvt.1"), loaded, online=True)
    assert [f.check for f in got] == ["lifecycle"] and "EOL at digikey" in got[0].message and got[0].severity == "error"
    # stock-margin starts at pvt: 500 in stock covers 10 x 3, 20 does not
    _snapshot(proj, "", stock=20)
    assert not release_rules.evaluate(proj, versions.parse("v1.0.0-dvt.1"), loaded, online=True)
    got = release_rules.evaluate(proj, versions.parse("v1.0.0"), loaded, online=True)
    assert [f.check for f in got] == ["stock-margin"]
    # without the stock lookup the snapshot rules do not run
    assert not release_rules.evaluate(proj, versions.parse("v1.0.0"), loaded, online=False)


def test_builtin_rule_scoped_to_a_later_stage_warns_before(proj):
    _rules(proj, '[builtin.stale-outputs]\nfrom = "evt"\n')
    commit(proj, "Scope the rule")
    r = sh(proj, "release", "check", "v1.0.0-proto.2", "--no-rebuild", "--offline")
    assert "[warning] stale-outputs" in r.stdout and "not refused before evt" in r.stdout
    assert "[error] stale-outputs" not in r.stdout
    r = sh(proj, "release", "check", "v1.0.0-evt.1", "--no-rebuild", "--offline")
    assert "[error] stale-outputs" in r.stdout


def test_bom_field_rule_runs_offline(proj):
    _rules(proj, '[[rule]]\nid = "manufacturer"\nkind = "bom-field"\nfrom = "proto"\nfield = "Manufacturer"\n')
    (proj / "src" / "electrical" / "generated").mkdir(parents=True, exist_ok=True)
    (proj / "src/electrical/generated/bom.csv").write_text("Refs,Qty,MPN,Manufacturer\nU1,1,ABC123,\nR1,1,RC0402,Yageo\n")
    commit(proj, "Rule and BOM")
    r = sh(proj, "release", "check", "v1.0.0-proto.2", "--no-rebuild", "--offline")
    assert "[error] manufacturer: U1 has no 'Manufacturer'" in r.stdout and "R1 has no" not in r.stdout
    (proj / "docs/decisions/0009-waive-mfr.md").write_text(
        "---\nid: D9\ntitle: Ship without manufacturers\nstatus: accepted\ndate: 2026-12-11\nwaives: [manufacturer]\n"
        "release: v1.0.0-proto.2\n---\n\n## Decision\n\nShip.\n\n## Why\n\nBench.\n")
    commit(proj, "Waive")
    r = sh(proj, "release", "check", "v1.0.0-proto.2", "--no-rebuild", "--offline")
    assert "[waived] manufacturer" in r.stdout and "waived by D9" in r.stdout


def test_bad_rules_file_is_reported_and_unknown_waivers_still_fail(proj):
    _rules(proj, '[[rule]]\nid = "stock"\nkind = "lifecycle"\nfrom = "dvt"\n'
                 '[[rule]]\nid = "x"\nkind = "lifecycle"\nfrom = "gold"\n[builtin.tag]\nfrom = "evt"\n')
    r = sh(proj, "check", "release-rules")
    assert r.returncode == 1 and "built-in rule" in r.stdout and "unknown stage 'gold'" in r.stdout
    _rules(proj, "[[rule\n")
    assert "not valid TOML" in sh(proj, "check", "release-rules").stdout
    (proj / "docs/decisions/0009-bad.md").write_text(
        "---\nid: D9\ntitle: Bad\nstatus: accepted\ndate: 2026-12-11\nwaives: [lifecycle]\nrelease: v1.0.0-dvt.1\n---\n\n## Decision\n\nx\n")
    _rules(proj, "")  # no custom rules: `lifecycle` is not a rule here
    assert "lifecycle" in sh(proj, "check", "decisions").stdout


# ---------------------------------------------------------------- the release runs every check and the requirements

def _fake_rebuild(monkeypatch):
    """Stub the builds (they need KiCad, build123d outputs, a toolchain): only what verify asks the runners for is under test."""
    from vibecad.fab import packages as fab
    from vibecad.electrical import build as electrical
    from vibecad.firmware import build as firmware
    from vibecad import mechanical
    from vibecad.release import guarantees as release
    monkeypatch.setattr(electrical, "run", lambda root: [])
    monkeypatch.setattr(mechanical, "build_all", lambda root: ({}, {}, []))
    monkeypatch.setattr(firmware, "run", lambda root, cfg: [])
    monkeypatch.setattr(fab, "run", lambda root, cfg, only: [])
    return release


def test_release_runs_every_check_and_project_check(proj, monkeypatch):
    """It used to run a fixed six (decisions, kicad-params, pins, fit, board-rules, printability)."""
    from vibecad import config
    release = _fake_rebuild(monkeypatch)
    toml = proj / "project.toml"
    toml.write_text(toml.read_text() + '\n[[checks.project]]\nname = "topple"\nrun = "true"\n')
    cfg = config.load(proj)
    asked = []
    release.verify(proj, cfg, "v1.0.0-proto.2", run_checks=lambda root, names, asms=None: asked.extend(names) or [],
                   online=False)
    for n in ("solderability", "budget", "features", "requirements", "orders", "agents", "decisions", "kicad-params", "topple", "fit"):
        assert n in asked, n
    assert asked.count("fit") == 1
    assert "bom" not in asked  # the strict `mpn` rule covers it
    assert "stale-outputs" not in asked  # covered by its own rule, so a waiver of it is not undone here


def test_a_failing_project_check_refuses_the_release(proj, monkeypatch):
    from vibecad import config
    from vibecad.report import Finding
    release = _fake_rebuild(monkeypatch)
    toml = proj / "project.toml"
    toml.write_text(toml.read_text() + '\n[[checks.project]]\nname = "topple"\nrun = "false"\n')
    res = release.verify(proj, config.load(proj), "v1.0.0-proto.2", online=False,
                         run_checks=lambda root, names, asms=None: [Finding("topple", "tipped over")] if "topple" in names else [])
    assert any(x.check == "checks" and "topple: tipped over" in x.message and x.severity == "error" for x in res.findings)


def _failing_requirement(proj):
    f = proj / "docs/requirements.md"
    f.write_text("# Requirements\n\n| ID | Requirement | Verified by |\n| --- | --- | --- |\n"
                 "| R5 | It is fair. | balance |\n")
    toml = proj / "project.toml"
    toml.write_text(toml.read_text() + '\n[[checks.project]]\nname = "balance"\nrun = "false"\n')


def test_a_failing_requirement_blocks_evt_and_later_not_proto(proj, monkeypatch):
    from vibecad import config
    from vibecad.report import Finding
    release = _fake_rebuild(monkeypatch)
    _failing_requirement(proj)
    kw = dict(online=False, run_checks=lambda root, names, asms=None: [],
              run_evidence=lambda name: [Finding(name, "off balance by 3 g")])
    cfg = config.load(proj)
    evt = release.verify(proj, cfg, "v1.0.0-evt.1", **kw)
    assert any(x.check == "requirements" and x.severity == "error" and "R5 fails" in x.message and "off balance" in x.message
               for x in evt.findings)
    proto = release.verify(proj, cfg, "v1.0.0-proto.2", **kw)
    reqs = [x for x in proto.findings if x.check == "requirements"]
    assert reqs and all(x.severity == "warning" for x in reqs)   # starts at evt, like a scoped built-in


def test_requirements_rule_can_be_waived_and_scoped(proj, monkeypatch):
    from vibecad import config
    from vibecad.release import release_rules
    from vibecad.report import Finding
    assert "requirements" in release_rules.BUILTIN and release_rules.load(proj).builtin["requirements"] == "evt"
    release = _fake_rebuild(monkeypatch)
    _failing_requirement(proj)
    (proj / "docs/decisions/0009-waive-req.md").write_text(
        "---\nid: D9\ntitle: Ship evt.1 with R5 open\nstatus: accepted\ndate: 2026-12-11\nwaives: [requirements]\n"
        "release: v1.0.0-evt.1\n---\n\n## Decision\n\nShip it.\n\n## Why\n\nBench only.\n")
    commit(proj, "Waive")
    res = release.verify(proj, config.load(proj), "v1.0.0-evt.1", online=False,
                         run_checks=lambda root, names, asms=None: [],
                         run_evidence=lambda name: [Finding(name, "off balance")])
    assert any(x.check == "requirements" and x.severity == "waived" for x in res.findings)
    assert not any(x.check == "requirements" and x.severity == "error" for x in res.findings)
