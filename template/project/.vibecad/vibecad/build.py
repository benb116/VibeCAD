"""`./vibecad` entry point: the same commands locally and in CI (CI only calls these)."""
from __future__ import annotations

import argparse
import itertools
import subprocess
import sys
from pathlib import Path

from .agents import files as agents
from .electrical import boardsync, build as electrical, kicad_reports
from .records import bot, decisions, outputs, patents
from .checks import budget, fit, machinability, projectchecks, requirements, results, solderability, templatecheck
from .fab import capabilities, packages as fab, orders, quote, tracking
from . import changes, config, env, mechanical
from .firmware import build as firmware
from .release import guarantees as release, release_rules
from .review import walkthrough as review
from . import params as params_mod
from .checks import registry
from .sourcing import bom as bom_mod
from .sourcing import library
from .report import Finding, findings_json, has_errors, print_findings

CHECKS = registry.BUILTIN_CHECKS


def all_checks(root: Path, cfg, files: list[str] | None = None) -> list[str]:
    """Every built-in check, then the project's own (`[[checks.project]]`); `files` (CI with a base) drops project checks whose inputs did not change."""
    return [*CHECKS, *(c.name for c in cfg.checks.project if projectchecks.affected(c, files))]


def list_checks(root: Path, cfg, as_json: bool = False) -> str:
    """`./vibecad check --list`: every check and build step, what it does, and whether it has anything to look at here."""
    rows = [(c.name, c.description, c.kind) for c in registry.CHECKS if c.kind != "step"]
    rows += [(c.name, c.description or c.run, "project") for c in cfg.checks.project]
    rows += [(c.name, c.description, c.kind) for c in registry.CHECKS if c.kind == "step"]
    states = {n: registry.state(root, cfg, n) for n, _, _ in rows}
    if as_json:
        import json

        return json.dumps([{"name": n, "description": d, "runs": k, "active": states[n].active, "why": states[n].why,
                            "reads": states[n].reads} for n, d, k in rows], indent=2) + "\n"
    w = max(len(n) for n, _, _ in rows)
    out = []
    for n, desc, kind in rows:
        s = states[n]
        out.append(f"{n.ljust(w)}  [{kind}] {desc}")
        out.append(f"{' ' * w}  {'on' if s.active else 'IDLE'}: {s.why}; reads {s.reads}")
    out += ["", "./vibecad check            runs the default and project checks; ./vibecad check NAME... runs only those named",
            "IDLE checks have nothing to look at: they pass `check`, and a requirement that cites one stays open.",
            "step entries are not `check` names: ./vibecad electrical, ./vibecad firmware and CI run them."]
    return "\n".join(out) + "\n"


def run_checks(root: Path, names: list[str], assemblies: dict | None = None) -> list[Finding]:
    """Run the named checks in order. Neighbouring project checks run at the same time (see projectchecks.run_many); a
    built-in never overlaps one, because `fit` may be building the parts that project checks read."""
    own = projectchecks.names(root)
    runs = {n: registry.BY_NAME[n].run for n in names if n in registry.BY_NAME}
    for n in names:
        if not runs.get(n) and n not in own:
            raise SystemExit(f"unknown check {n!r}; known: {', '.join((*CHECKS, 'fit', *own))} (`./vibecad check --list` says what each does; `fit` runs only when named)")
    findings: list[Finding] = []
    for project, group in itertools.groupby(names, key=lambda n: n in own):
        found: dict[str, list[Finding]] = {}
        if project:
            found = projectchecks.run_many(root, config.load(root), list(group))
        else:
            for n in group:
                run = runs[n]
                assert run is not None  # checked above
                found[n] = run(root, assemblies)
        results.save(root, found)
        findings += [f for fs in found.values() for f in fs]
    return findings


def run_evidence(root: Path, cfg, name: str) -> list[Finding]:
    """One piece of evidence named in docs/requirements.md; RuntimeError if it cannot run here."""
    if env.reuse_build() and name in ("erc", "drc", "firmware"):  # CI's final job: the discipline jobs already ran them
        if name == "firmware":
            if firmware.marker(root).exists():
                return []
            raise RuntimeError("firmware was not built in this run (no firmware changes), so there is no result to read")
        rep = root / "build" / "electrical" / f"{name}.json"
        if not rep.exists():
            raise RuntimeError(f"no {name.upper()} report from this run")
        return kicad_reports.check_file(name, rep, root)
    if name in ("erc", "drc"):
        try:
            return [f for f in electrical.run(root, [name])]
        except electrical.KiCadMissing as ex:
            raise RuntimeError(f"kicad-cli not available: {ex}") from ex
    if name == "firmware":
        return firmware.run(root, cfg)
    earlier = results.load(root, name)  # CI's final job ran `./vibecad check` just before
    if earlier is not None:
        print(f"check {name}: result of this job's earlier run")
        return earlier
    return run_checks(root, [name])


def cmd_requirements(root: Path, cfg, a) -> int:
    results, budgets = requirements.evaluate(root, cfg, lambda n: run_evidence(root, cfg, n))
    md = requirements.markdown(results, budgets)
    print(requirements.to_json(results, budgets) if a.json else md or "no requirements in docs/requirements.md")
    if a.append:
        with open(a.append, "a") as f:
            f.write("\n" + md + "\n")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(md + "\n")
    bad = [r.req.id for r in results if r.status == "fail"] + [f"budget:{k}" for k, b in budgets.items() if b.status == "fail"]
    return 1 if bad else 0


def cmd_docs(root: Path, force: bool, check_only: bool, domain: str | None = None, adopt: bool = False) -> list[Finding]:
    """Rebuild stale documentation outputs. `domain` limits it to one CI job's outputs; `adopt` records them as
    fresh without running anything (the job just built them: `./vibecad electrical`, `mechanical --render`)."""
    if check_only:
        return outputs.check(root)
    outs = [o for o in outputs.load(root) if o.kind == "docs" and (not domain or outputs.domain(o) == domain)]
    if adopt:
        have = [o for o in outs if outputs.expand(root, [o.path])]
        outputs.refresh(root, have)
        print(f"docs: {len(have)} output(s) recorded as built")
        return []
    manifest = outputs.read_manifest(root)
    seen: set[str] = set()
    findings: list[Finding] = []
    for o in outs:
        if not force and outputs.status(root, o, manifest) == "fresh":
            continue
        if o.run not in seen:
            seen.add(o.run)
            print(f"docs: {o.path}: {o.run}")
            r = subprocess.run(o.run, shell=True, cwd=root)
            if r.returncode:
                findings.append(Finding("docs", f"`{o.run}` failed ({r.returncode})"))
                continue
        outputs.refresh(root, [o])
    return findings


def build_disciplines(root: Path, cfg, electrical_on: bool, mech_on: bool, fw_on: bool) -> list[Finding]:
    """Build the disciplines `ci` and `all` share, and adopt each one's documentation outputs right after, as the CI jobs
    do (`docs --domain X --adopt`). The caller's `cmd_docs` then rebuilds only what is still stale (the "other" outputs),
    instead of re-running every KiCad export as a subprocess because the manifest still held the old hashes."""
    findings: list[Finding] = []
    if electrical_on:
        findings += electrical.run(root)
        cmd_docs(root, False, False, "electrical", adopt=True)
    if mech_on:
        parts, asms, f = mechanical.build_all(root)
        mechanical.render_all(root, parts, asms)
        findings += f + fit.check(root, asms)
        cmd_docs(root, False, False, "mechanical", adopt=True)
    if fw_on:
        fw = firmware.run(root, cfg)
        firmware.record(root, fw)
        findings += fw
    return findings


def cmd_ci(root: Path, cfg, base: str | None, diff: bool) -> list[Finding]:
    """What the Build workflow does, on this machine: the same commands, in the same order.

    With --base REF only the disciplines that changed since REF are rebuilt (like CI's path filters);
    without it everything is. The workflow's bot commit and the Pages preview are the only parts that need GitHub.
    """
    findings = run_checks(root, ["decisions", "kicad-params"])
    domains = changes.run(root, base, everything=base is None)
    findings += build_disciplines(root, cfg, domains["kicad"], domains["mech"], domains["firmware"])
    findings += cmd_docs(root, False, False)
    findings += run_checks(root, all_checks(root, cfg, changes.changed_files(root, base)))
    if diff and base:
        from .review import visualdiff

        visualdiff.run(root, base, root / "build" / "site", "")
        print("ci: visual diff in build/site/ (python3 -m http.server -d build/site)")
    return findings


def cmd_release(root: Path, cfg, a) -> int:
    if a.action == "changelog":
        print(release.changelog(root, a.ref))
        return 0
    if not a.tag:
        print(f"release {a.action} needs a tag, e.g. v1.0.0-proto.1", file=sys.stderr)
        return 2
    if a.action == "notes":
        print(release.notes(root, a.tag, a.ref))
        return 0
    res = None
    if a.action == "check" or a.action == "package":
        res = release.verify(root, cfg, a.tag, a.ref, run_checks=run_checks, online=not a.offline, rebuild=not a.no_rebuild,
                             run_evidence=lambda n: run_evidence(root, cfg, n))
        print_findings(res.findings)
        if not res.ok:
            print(f"release {a.tag}: refused ({sum(f.severity == 'error' for f in res.findings)} problem(s))")
            return 1
        print(f"release {a.tag}: all guarantees hold" + (f" ({len(res.waived)} waived)" if res.waived else ""))
    if a.action == "package":
        out = release.package(root, cfg, a.tag, res, a.ref)
        print(f"release {a.tag}: package in {out.relative_to(root)}/")
    return 0


# Commands `./vibecad` runs before the tooling's packages are imported (the script routes them early). They are
# registered here too so `./vibecad --help` lists them; their own options are parsed where they run.
LIGHT_COMMANDS = {
    "setup": "install the tooling into .venv (.vibecad/setup; --help lists its options)",
    "ci-env": "print the container the CI jobs run in, for $GITHUB_OUTPUT (CI)",
    "release-next": "suggest the next version tag and what is unreleased since the last one (the release skill, the Release workflow)",
    "publish-preview": "publish the PR's visual diff to the gh-pages preview (CI)",
    "cleanup-preview": "remove the gh-pages preview of a closed PR (CI)",
    "guard": "agent hook: refuse edits to template-owned and generated files (--after: remind about checks); reads the tool call as JSON on stdin",
}


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="vibecad", description="Builds, checks and status for this project; CI runs the same commands. `./vibecad <command> --help` for a command's options.")
    ap.add_argument("--root", type=Path, default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("electrical", help="board: ERC, DRC, reports, BOM, fab-ready outputs from the KiCad files (needs kicad-cli)")
    e.add_argument("--only", nargs="+", choices=electrical.STEPS)
    m = sub.add_parser("mechanical", help="build every part and assembly in src/mechanical (STEP, docs outputs), then the fit checks")
    m.add_argument("--render", action="store_true")
    m.add_argument("--force", action="store_true")
    m.add_argument("--no-check", action="store_true")
    sub.add_parser("firmware", help="build and test the firmware with the toolchain chosen in project.toml")
    sub.add_parser("decisions", help="rewrite docs/decisions/README.md (the index) and lint the decision records")
    pt = sub.add_parser("patents", help="rewrite the index of the patent reports in docs/patents/ and lint them; --view shows them")
    pt.add_argument("--new", metavar="NUMBER", help="start a report for this patent (such as US6265984B1), marked with the current design version")
    pt.add_argument("--stamp", metavar="NUMBER", help="mark this report as made against the current design version (after re-checking it)")
    pt.add_argument("--view", nargs="?", const="", metavar="NUMBER", help="show the reports as claim trees on this machine, and save judgements changed there")
    pt.add_argument("--export", metavar="NUMBER", help="write one report as a single page to send to someone (build/patents/)")
    pt.add_argument("--port", type=int, default=8010)
    st = sub.add_parser("status", help="change and release status: what is unreleased on each line, and whether the next release would pass")
    st.add_argument("--brief", action="store_true", help="short form, for the session-start hook")
    st.add_argument("--json", action="store_true")
    st.add_argument("--for", dest="tag", metavar="TAG", help="check against this tag instead of the next build of the current stage")
    d = sub.add_parser("docs", help="rebuild the documentation outputs whose inputs changed (.github/outputs.toml); --check only reports stale ones")
    d.add_argument("--force", action="store_true")
    d.add_argument("--check", action="store_true", help="only report stale outputs")
    d.add_argument("--domain", choices=["electrical", "mechanical", "other"], help="only the outputs one CI job builds")
    d.add_argument("--adopt", action="store_true", help="with --domain: record those outputs as built, run nothing (CI jobs, after building)")
    d.add_argument("--merge", nargs="+", type=Path, metavar="MANIFEST", help="fold per-job manifests into the committed one (CI)")
    f = sub.add_parser("fab", help="build the fab packages (board, assembly, print, distributor BOMs) into build/fab/")
    f.add_argument("--for", dest="profiles", action="append", metavar="PROFILE",
                   help="profile to build (repeatable); default: [fab] packages in project.toml, else implied by your choices")
    f.add_argument("--list", action="store_true", help="list available profiles")
    q0 = sub.add_parser("quote", help="prepare quotes and orders: build the fab packages, then per vendor the order details, upload files, indicative price and checklist (build/quote/)")
    q0.add_argument("--for", dest="profiles", action="append", metavar="PROFILE", help="package to quote (repeatable); default as for `fab`")
    q0.add_argument("--qty", type=int, help="units to order (default: [quote] quantity, else [sourcing] build_quantity)")
    q0.add_argument("--rebuild", action="store_true", help="always rebuild the fab packages (default: reuse ones built from this commit with nothing uncommitted)")
    c = sub.add_parser("check", help="run checks: all of them, or those named; `check --list` shows each one and what it does")
    c.add_argument("names", nargs="*", help="checks to run (default: every built-in check and the project's own)")
    c.add_argument("--list", action="store_true", help="list the checks with a line on what each does, and exit")
    c.add_argument("--json", action="store_true", help="print the findings as JSON ({ok, findings: [{check, severity, message, file, line}]}); the exit code is unchanged")
    sub.add_parser("all", help="everything: electrical, docs (forced), firmware and every check")
    ci = sub.add_parser("ci", help="everything the Build workflow runs, locally: checks, the builds that changed, outputs, all checks")
    ci.add_argument("--base", help="git ref to compare against (e.g. origin/main): rebuild only what changed since; default: everything")
    ci.add_argument("--diff", action="store_true", help="with --base: also build the visual diff and viewer into build/site/")
    bs = sub.add_parser("board-sync", help="write the board outline, mounting holes and thickness from src/system.toml and board_outline.py into the .kicad_pcb ([board] outline_source = \"mechanical\")")
    bs.add_argument("--check", action="store_true", help="only report whether the board is in sync (nothing is written)")
    ab = sub.add_parser("add-board", help="add the blank KiCad project (src/electrical/) once the design needs a custom board")
    ab.add_argument("--house", help="PCB fab house to start with (sets [electrical] board_house): jlcpcb | pcbway | oshpark")
    sub.add_parser("orders", help="orders and shipments from docs/orders/index.csv: status table and spend")
    tr = sub.add_parser("track", help="latest carrier status of open orders (ordered/shipped with a tracking value) via Ship24; needs SHIP24_API_KEY, see docs/orders/README.md")
    tr.add_argument("--update", action="store_true", help="record shipped / delivered status and dates in docs/orders/index.csv")
    sub.add_parser("rules", help="write src/electrical/<project>.kicad_dru and docs/vendors/capabilities.md from .vibecad/capabilities/*.toml")
    sub.add_parser("bom-refresh", help="look up stock, price and lifecycle at the configured distributors (needs network; keys per docs/vendors/sourcing.md)")
    ps = sub.add_parser("part-search", help="look one MPN up at the configured distributors, or those named with --provider (e.g. octopart); needs keys per docs/vendors/sourcing.md")
    ps.add_argument("mpn")
    ps.add_argument("--qty", type=int, default=1)
    ps.add_argument("--provider", action="append", help="lcsc | digikey | mouser | octopart (repeatable); default: sourcing.distributors")
    pi = sub.add_parser("part-import", help="import symbol, footprint and 3D model into src/electrical/lib by LCSC number")
    pi.add_argument("lcsc_id")
    sub.add_parser("mcp", help="same as `agents` (kept for older notes)")
    sub.add_parser("agents", help="write the files of the agent harnesses chosen in project.toml [agents] (skills, MCP servers, hooks) from .vibecad/skills and sourcing.mcp")
    ch = sub.add_parser("changes", help="print which domains changed (for CI)")
    ch.add_argument("--base")
    ch.add_argument("--all", action="store_true")
    v = sub.add_parser("viewer", help="static 3D viewer of every part and assembly (STEP to glTF)")
    v.add_argument("--out", type=Path, default=Path("build/site"))
    sv = sub.add_parser("serve", help="serve a built viewer on this machine")
    sv.add_argument("dir", nargs="?", type=Path, default=Path("build/site"))
    sv.add_argument("--port", type=int, default=8000)
    df = sub.add_parser("diff", help="visual diff against a base revision: 2-3 images, tables, and the viewer with before/after")
    df.add_argument("--base", required=True, help="git ref to compare against")
    df.add_argument("--head", help="git ref to show as \"after\" (default: the working tree, uncommitted changes included)")
    df.add_argument("--out", type=Path, default=Path("build/site"))
    df.add_argument("--only", action="append", metavar="SET",
                    help="write only these: images, report (summary.md, diff.json), viewer; comma-separated or repeated (default: all)")
    df.add_argument("--url-base", default="", help="URL prefix of the published output, for links in summary.md")
    w = sub.add_parser("watch", help="rebuild the before/after viewer whenever the design changes, serve it and refresh the open page")
    w.add_argument("--base", default="HEAD", help="git ref shown as \"before\" (default: HEAD)")
    w.add_argument("--port", type=int, default=8000)
    w.add_argument("--out", type=Path, default=Path("build/watch"))
    r = sub.add_parser("release", help="release guarantees, notes and package for a version tag (docs/change-and-release.md)")
    r.add_argument("action", choices=["check", "notes", "package", "changelog"])
    r.add_argument("tag", nargs="?", help="version tag, e.g. v1.0.0-proto.2")
    r.add_argument("--ref", default="HEAD", help="commit the release is built from")
    r.add_argument("--offline", action="store_true", help="check: skip the stock lookup (never for a real release)")
    r.add_argument("--no-rebuild", action="store_true", help="check: only the git and output-staleness rules, no rebuild")
    q = sub.add_parser("requirements", help="traceability: pass/fail/manual/open per requirement, plus mass and cost budgets (runs the checks they name)")
    q.add_argument("--out", type=Path, help="write the markdown here")
    q.add_argument("--json", action="store_true", help="print the results as JSON (id, status, evidence, details, file and line) instead of markdown")
    q.add_argument("--append", type=Path, help="append the markdown to this file (the PR comment body)")
    sub.add_parser("bot", help="commit regenerated documentation outputs (CI)")
    for name, text in LIGHT_COMMANDS.items():
        sub.add_parser(name, help=text, add_help=False).add_argument("rest", nargs=argparse.REMAINDER)
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    a = ap.parse_args(argv)

    if a.cmd in LIGHT_COMMANDS:  # the ./vibecad script runs these before this module is imported; this is for `python -m vibecad.build`
        from . import env
        script = Path(__file__).resolve().parent.parent.parent
        if a.cmd == "guard":
            from .agents import guard
            return guard.main(script, a.rest)
        if a.cmd in ("publish-preview", "cleanup-preview"):
            from .review import previews
            return previews.main([a.cmd, *a.rest])
        return env.light_main([a.cmd, *a.rest], script)
    try:
        root = config.find_root(a.root)
        cfg = config.load(root)
        params_mod.load(root)  # validate early
    except (config.ConfigError, params_mod.ParamsError) as ex:
        print(ex, file=sys.stderr)
        return 2

    findings: list[Finding] = []
    try:
        if a.cmd == "status":
            from .release import status

            s = status.gather(root, run_checks, a.tag)
            print(status.to_json(s) if a.json else status.render(s, a.brief), end="")
        elif a.cmd == "electrical":
            findings = electrical.run(root, a.only)
        elif a.cmd == "mechanical":
            parts, asms, findings = mechanical.build_all(root, force=a.force)
            if a.render:
                mechanical.render_all(root, parts, asms)
            if not a.no_check:
                findings += fit.check(root, asms)
        elif a.cmd == "firmware":
            findings = firmware.run(root, cfg)
            firmware.record(root, findings)
        elif a.cmd == "decisions":
            print(f"wrote {decisions.write_index(root).relative_to(root)}")
            findings = decisions.lint(root)
        elif a.cmd == "patents":
            code, findings = patents.run(root, a)
            if code is not None:
                return code
        elif a.cmd == "docs":
            if a.merge:
                print("docs: manifest entries from the jobs: " + ", ".join(outputs.merge_manifests(root, a.merge)))
                findings = []
            else:
                findings = cmd_docs(root, a.force, a.check, a.domain, a.adopt)
        elif a.cmd == "fab":
            if a.list:
                fab.list_profiles(cfg, root)
            else:
                findings = fab.run(root, cfg, a.profiles)
        elif a.cmd == "quote":
            findings = quote.run(root, cfg, a.profiles, a.qty, a.rebuild)
        elif a.cmd == "rules":
            try:
                for p in capabilities.write(root, cfg):
                    print(f"wrote {p.relative_to(root)}")
            except capabilities.CapabilityError as ex:
                findings = [Finding("rules", str(ex))]
        elif a.cmd == "bom-refresh":
            findings = bom_mod.refresh(root, cfg)
        elif a.cmd == "part-search":
            names = a.provider or cfg.sourcing.distributors
            unknown = [n for n in names if n not in bom_mod.PROVIDERS]
            if unknown:
                findings = [Finding("part-search", f"no lookup for {', '.join(unknown)} (lookups: {', '.join(bom_mod.PROVIDERS)})")]
            else:
                offers, findings = bom_mod.search(a.mpn, a.qty, bom_mod.make_providers(names))
                if offers:
                    print(bom_mod.search_table(offers, a.qty))
        elif a.cmd == "part-import":
            for line in library.import_lcsc(root, a.lcsc_id):
                print(line)
        elif a.cmd == "board-sync":
            done, findings = boardsync.sync(root, check_only=a.check)
            for line in done:
                print(line)
        elif a.cmd == "add-board":
            for line in electrical.add_board(root, a.house):
                print(line)
        elif a.cmd == "orders":
            print(orders.table(root, cfg))
            findings = orders.check(root)
        elif a.cmd == "track":
            findings = tracking.run(root, a.update)
        elif a.cmd in ("mcp", "agents"):
            try:
                print("wrote: " + (", ".join(agents.sync(root, cfg)) or "nothing to change"))
            except ValueError as ex:
                print(ex)
                return 1
        elif a.cmd == "check":
            if a.list:
                print(list_checks(root, cfg, a.json), end="")
                return 0
            if a.json:  # stdout is the JSON alone: whatever the checks print goes to stderr
                import contextlib

                with contextlib.redirect_stdout(sys.stderr):
                    findings = run_checks(root, a.names or all_checks(root, cfg))
                print(findings_json(findings))
                return 1 if has_errors(findings) else 0
            findings = run_checks(root, a.names or all_checks(root, cfg))
        elif a.cmd == "changes":
            for k, v in changes.run(root, a.base, a.all).items():
                print(f"{k}={'true' if v else 'false'}")
        elif a.cmd == "viewer":
            from .review import viewer  # imported here: needs numpy, which `./vibecad docs` etc. do not

            viewer.run(root, root / a.out)
        elif a.cmd == "serve":
            from .review import watch

            return watch.serve(root / a.dir, a.port)
        elif a.cmd == "diff":
            from .review import visualdiff

            only = {s.strip() for v in a.only or [] for s in v.split(",") if s.strip()}
            if only - set(visualdiff.OUTPUTS):
                ap.error(f"--only: unknown set {', '.join(sorted(only - set(visualdiff.OUTPUTS)))} "
                         f"(choose from {', '.join(visualdiff.OUTPUTS)})")
            if a.head:
                visualdiff.run_between(root, a.base, a.head, root / a.out, a.url_base, only=only)
            else:
                visualdiff.run(root, a.base, root / a.out, a.url_base, only=only)
        elif a.cmd == "watch":
            from .review import watch

            return watch.run(root, a.base, root / a.out, a.port)
        elif a.cmd == "release":
            return cmd_release(root, cfg, a)
        elif a.cmd == "requirements":
            return cmd_requirements(root, cfg, a)
        elif a.cmd == "bot":
            return bot.main(root)
        elif a.cmd == "ci":
            findings = cmd_ci(root, cfg, a.base, a.diff)
        elif a.cmd == "all":
            findings = build_disciplines(root, cfg, True, True, True)
            findings += cmd_docs(root, True, False, "other")  # electrical and mechanical outputs were just built and adopted
            findings += run_checks(root, all_checks(root, cfg))
    except electrical.KiCadMissing as ex:
        print(ex, file=sys.stderr)
        return 2
    print_findings(findings)
    return 1 if has_errors(findings) else 0
