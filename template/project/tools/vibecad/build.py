"""tools/build entry point: same commands locally and in CI."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from . import bot, changes, config, decisions, electrical, fab, firmware, fit, mechanical, outputs
from . import params as params_mod
from .checks import kicad_params
from .sourcing import bom as bom_mod
from .sourcing import library, mcp
from .report import Finding, has_errors, print_findings

CHECKS = ("kicad-params", "decisions", "stale-outputs", "bom")


def run_checks(root: Path, names: list[str], assemblies: dict | None = None) -> list[Finding]:
    findings: list[Finding] = []
    for n in names:
        if n == "kicad-params":
            findings += kicad_params.check(root, params_mod.load(root))
        elif n == "decisions":
            findings += decisions.lint(root)
        elif n == "stale-outputs":
            findings += outputs.check(root)
        elif n == "bom":
            findings += bom_mod.check_mpns(root, config.load(root).sourcing.require_mpn)
        elif n == "fit":
            if assemblies is None:
                _, assemblies, f = mechanical.build_all(root)
                findings += f
            findings += fit.check(root, assemblies)
        else:
            raise SystemExit(f"unknown check {n!r}; known: {', '.join((*CHECKS, 'fit'))}")
    return findings


def cmd_docs(root: Path, force: bool, check_only: bool) -> list[Finding]:
    if check_only:
        return outputs.check(root)
    outs = [o for o in outputs.load(root) if o.kind == "docs"]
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tools/build")
    ap.add_argument("--root", type=Path, default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("electrical")
    e.add_argument("--only", nargs="+", choices=electrical.STEPS)
    m = sub.add_parser("mechanical")
    m.add_argument("--render", action="store_true")
    m.add_argument("--force", action="store_true")
    m.add_argument("--no-check", action="store_true")
    sub.add_parser("firmware")
    sub.add_parser("decisions")
    d = sub.add_parser("docs")
    d.add_argument("--force", action="store_true")
    d.add_argument("--check", action="store_true", help="only report stale outputs")
    f = sub.add_parser("fab")
    f.add_argument("--for", dest="profiles", action="append", metavar="PROFILE",
                   help="profile to build (repeatable); default: [fab] packages in project.toml, else implied by your choices")
    f.add_argument("--list", action="store_true", help="list available profiles")
    c = sub.add_parser("check")
    c.add_argument("names", nargs="*")
    sub.add_parser("all")
    sub.add_parser("bom-refresh", help="look up stock, price and lifecycle at the configured distributors (needs network; keys per docs/vendors/sourcing.md)")
    pi = sub.add_parser("part-import", help="import symbol, footprint and 3D model into electrical/lib by LCSC number")
    pi.add_argument("lcsc_id")
    sub.add_parser("mcp", help="write .mcp.json from sourcing.mcp in project.toml")
    ch = sub.add_parser("changes", help="print which domains changed (for CI)")
    ch.add_argument("--base")
    ch.add_argument("--all", action="store_true")
    v = sub.add_parser("viewer", help="static 3D viewer of every part and assembly (STEP to glTF)")
    v.add_argument("--out", type=Path, default=Path("build/site"))
    df = sub.add_parser("diff", help="visual diff against a base revision: 2-3 images, tables, and the viewer with before/after")
    df.add_argument("--base", required=True, help="git ref to compare against")
    df.add_argument("--out", type=Path, default=Path("build/site"))
    df.add_argument("--url-base", default="", help="URL prefix of the published output, for links in summary.md")
    sub.add_parser("bot", help="commit regenerated documentation outputs (CI)")
    a = ap.parse_args(argv)

    try:
        root = config.find_root(a.root)
        cfg = config.load(root)
        params_mod.load(root)  # validate early
    except (config.ConfigError, params_mod.ParamsError) as ex:
        print(ex, file=sys.stderr)
        return 2

    findings: list[Finding] = []
    try:
        if a.cmd == "electrical":
            findings = electrical.run(root, a.only)
        elif a.cmd == "mechanical":
            parts, asms, findings = mechanical.build_all(root, force=a.force)
            if a.render:
                mechanical.render_all(root, parts, asms)
            if not a.no_check:
                findings += fit.check(root, asms)
        elif a.cmd == "firmware":
            findings = firmware.run(root, cfg)
        elif a.cmd == "decisions":
            print(f"wrote {decisions.write_index(root).relative_to(root)}")
            findings = decisions.lint(root)
        elif a.cmd == "docs":
            findings = cmd_docs(root, a.force, a.check)
        elif a.cmd == "fab":
            if a.list:
                fab.list_profiles(cfg)
            else:
                findings = fab.run(root, cfg, a.profiles)
        elif a.cmd == "bom-refresh":
            findings = bom_mod.refresh(root, cfg)
        elif a.cmd == "part-import":
            for line in library.import_lcsc(root, a.lcsc_id):
                print(line)
        elif a.cmd == "mcp":
            print(f"wrote {mcp.write(root, cfg.sourcing.mcp).relative_to(root)}")
        elif a.cmd == "check":
            findings = run_checks(root, a.names or list(CHECKS))
        elif a.cmd == "changes":
            for k, v in changes.run(root, a.base, a.all).items():
                print(f"{k}={'true' if v else 'false'}")
        elif a.cmd == "viewer":
            from . import viewer  # imported here: needs numpy, which `tools/build docs` etc. do not

            viewer.run(root, root / a.out)
        elif a.cmd == "diff":
            from . import visualdiff

            visualdiff.run(root, a.base, root / a.out, a.url_base)
        elif a.cmd == "bot":
            return bot.main(root)
        elif a.cmd == "all":
            findings = electrical.run(root)
            findings += cmd_docs(root, True, False)
            findings += firmware.run(root, cfg)
            findings += run_checks(root, list(CHECKS))
    except electrical.KiCadMissing as ex:
        print(ex, file=sys.stderr)
        return 2
    print_findings(findings)
    return 1 if has_errors(findings) else 0
