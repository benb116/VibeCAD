"""`./vibecad status`: the change and release questions, nothing more.

  * the last release on each line (main, release/N.x) and what has been merged since;
  * whether the next release would pass, and what blocks it (the checks that need no build and no network);
  * open waivers, and fixes on a release branch that have not reached main.

`--brief` is what the session-start hook prints, so Claude knows what is unreleased before changing anything.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .. import config
from . import history, guarantees as release, versions
from ..report import Finding

BRIEF_ITEMS = 5
FULL_ITEMS = 15


@dataclass
class Line:
    name: str
    last: str | None = None            # tag
    short: str | None = None
    commits_since: int = 0
    merged: list[history.Merged] = field(default_factory=list)
    decisions: list[history.DecisionChange] = field(default_factory=list)
    not_on_main: list[str] = field(default_factory=list)   # release branches: fixes main does not have


@dataclass
class Status:
    project: str
    head: str
    branch: str
    lines: list[Line]
    next_tag: str | None
    blockers: list[str]
    warnings: list[str]
    waivers: list[dict]
    not_checked: list[str]


NOT_CHECKED = ["ERC/DRC, fit checks and the firmware build (./vibecad all, and CI)",
               "fab packages (./vibecad fab)", "stock at the distributors (./vibecad bom-refresh, needs keys)"]


def _line(root: Path, name: str) -> Line:
    ref = history.resolve(root, name)
    ln = Line(name)
    if not ref:
        return ln
    tags = history.tags_merged(root, ref)
    last = tags[-1] if tags else None
    if last:
        ln.last, ln.short = last.tag, last.short
    since = last.tag if last else None
    ln.merged = history.merged_since(root, since, ref)
    n = history.git(root, "rev-list", "--count", f"{since}..{ref}" if since else ref)
    ln.commits_since = int(n) if n and n.isdigit() else 0
    ln.decisions = history.decision_changes(root, since, ref)
    if name != history.MAIN:
        main = history.resolve(root, history.MAIN)
        if main:
            cherry = history.git(root, "cherry", main, ref) or ""
            for row in cherry.splitlines():
                if row.startswith("+"):
                    sha = row.split()[1]
                    ln.not_on_main.append(history.git(root, "log", "-1", "--format=%s (%h)", sha) or sha)
    return ln


def gather(root: Path, run_checks, tag: str | None = None) -> Status:
    cfg = config.load(root)
    head = (history.git(root, "rev-parse", "--short", "HEAD") or "?")
    branch = history.git(root, "rev-parse", "--abbrev-ref", "HEAD") or "?"
    lines = [_line(root, n) for n in history.release_lines(root)]
    if not lines:
        lines = [Line(history.MAIN)]
    # The next release: asked for, else the next build of the stage the current line is in.
    nxt = tag
    if not nxt:
        cur = next((ln for ln in lines if ln.name == (branch if branch in {x.name for x in lines} else history.MAIN)), lines[0])
        v = versions.try_parse(cur.last or "")
        nb = versions.next_build(v) if v else None
        nxt = nb.tag if nb else None
    blockers: list[str] = []
    warnings: list[str] = []
    findings: list[Finding] = run_checks(root, ["decisions", "kicad-params", "board-rules", "printability", "machinability", "features", "review"])
    if nxt:
        res = release.verify(root, cfg, nxt, "HEAD", run_checks=run_checks, online=False, rebuild=False)
        findings += res.findings
    else:
        findings += release.outputs.check(root) + release.bom_mod.check_mpns(root, strict=True)
    seen = set()
    for f in findings:
        text = f"{f.check}: {f.message}"
        if text in seen:
            continue
        seen.add(text)
        (blockers if f.severity == "error" else warnings if f.severity == "warning" else []).append(text)
    waivers = []
    existing = set(history.all_tags(root))
    for w in history.waivers(root):
        waivers.append({"source": w.source, "title": w.title, "release": w.release, "rules": w.rules,
                        "status": w.status, "open": w.release not in existing and w.status in ("accepted", "proposed")})
    return Status(cfg.project.name, head, branch, lines, nxt, blockers, warnings, waivers, NOT_CHECKED)


def render(s: Status, brief: bool = False) -> str:
    n = BRIEF_ITEMS if brief else FULL_ITEMS
    out = [f"VibeCAD status for {s.project} (HEAD {s.head} on {s.branch})", ""]
    for ln in s.lines:
        last = f"{ln.last} ({ln.short})" if ln.last else "no release yet"
        out.append(f"{ln.name}: last {last}; {ln.commits_since} commit(s) since")
        if ln.merged:
            out.append("  merged since:")
            out += [f"    - {m.title} (#{m.pr})" if m.pr else f"    - {m.title} ({m.sha})" for m in ln.merged[:n]]
            if len(ln.merged) > n:
                out.append(f"    ... and {len(ln.merged) - n} more")
        if ln.decisions:
            out.append("  decisions since: " + "; ".join(
                f"{d.id} {d.title} ({d.change if not d.was else d.was + ' to ' + d.status})" for d in ln.decisions[:n]))
        if ln.not_on_main:
            out.append(f"  fixes here that main does not have ({len(ln.not_on_main)}): " + "; ".join(ln.not_on_main[:n]))
    out.append("")
    nxt = f"the next build ({s.next_tag})" if s.next_tag else "the next release"
    if s.blockers:
        out.append(f"Would {nxt} pass? No, {len(s.blockers)} blocker(s) found without building:")
        out += [f"  - {b}" for b in s.blockers[:n]]
        if len(s.blockers) > n:
            out.append(f"  ... and {len(s.blockers) - n} more")
    else:
        out.append(f"Would {nxt} pass? Nothing blocks it in the checks that need no build.")
    if s.warnings and not brief:
        out += ["Warnings:"] + [f"  - {w}" for w in s.warnings[:n]]
    opened = [w for w in s.waivers if w["open"]]
    if opened:
        out.append("Open waivers: " + "; ".join(f"{w['source']} waives {', '.join(w['rules'])} for {w['release']}" for w in opened))
    elif not brief:
        out.append("Open waivers: none")
    if not brief:
        out.append("Not checked here: " + "; ".join(s.not_checked))
    return "\n".join(out) + "\n"


def to_json(s: Status) -> str:
    return json.dumps(asdict(s), indent=2, default=str)
