"""Requirements traceability: docs/requirements.md -> the checks, budgets and bench notes that cover each one.

The table's third column, "Verified by", is a comma-separated list of evidence:
  * a check by name: kicad-params, pins, fit, decisions, bom, board-rules, printability, machinability, solderability, features, erc, drc, firmware,
    or one of the project's own (`[[checks.project]]` in project.toml)
  * `budget:mass` or `budget:cost` (docs/budget.toml)
  * `bench:<file>` a note in docs/bench/ (manual evidence)
  * `manual` (a human signs it off; no evidence yet)
  * empty or `none`: nothing covers it yet
A requirement's status: fail if any check or budget fails, else manual if any evidence is manual, else
pass if all of it passed, else open (nothing covers it, a check could not run, or a check has nothing to look at
(see checks/registry.py): erc on a project with no board verifies nothing).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import budget as budget_mod
from . import projectchecks
from . import registry
from ..config import Config
from ..report import Finding

NAME = "requirements"
FILE = "docs/requirements.md"
CHECK_TOKENS = ("kicad-params", "pins", "fit", "decisions", "bom", "board-rules", "printability", "machinability", "solderability", "features", "erc", "drc", "firmware")
ID_RE = re.compile(r"^R\d+$")


@dataclass
class Requirement:
    id: str
    text: str
    evidence: list[str]
    line: int = 0               # in docs/requirements.md


@dataclass
class Result:
    req: Requirement
    status: str                     # pass | fail | manual | open
    details: list[str] = field(default_factory=list)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse(root: Path) -> list[Requirement]:
    f = root / FILE
    if not f.exists():
        return []
    out = []
    for n, line in enumerate(f.read_text().splitlines(), 1):
        if not line.lstrip().startswith("|"):
            continue
        c = _cells(line)
        if len(c) < 3 or not ID_RE.match(c[0].strip("` *")):
            continue
        ev = [t.strip("` ").lower() if not t.strip("` ").lower().startswith("bench:") else t.strip("` ")
              for t in re.split(r"[,;]", c[2])]
        ev = [t for t in ev if t and t not in ("none", "-", "tbd")]
        out.append(Requirement(c[0].strip("` *"), c[1], ev, n))
    return out


def token_problem(root: Path, tok: str) -> str | None:
    own = projectchecks.names(root)
    if tok in CHECK_TOKENS or tok in own or tok == "manual" or tok in ("budget:mass", "budget:cost"):
        return None
    if tok.startswith("bench:"):
        rel = tok[len("bench:"):]
        return None if (root / "docs" / "bench" / rel).is_file() else f"bench note docs/bench/{rel} does not exist"
    return (f"unknown evidence {tok!r}; use a check ({', '.join((*CHECK_TOKENS, *own))}), budget:mass, budget:cost, "
            "bench:<file in docs/bench>, manual, or leave it empty")


def lint(root: Path) -> list[Finding]:
    reqs = parse(root)
    out: list[Finding] = []
    seen: set[str] = set()
    for r in reqs:
        if r.id in seen:
            out.append(Finding(NAME, f"{r.id} appears twice in {FILE}", file=FILE, line=r.line))
        seen.add(r.id)
        for t in r.evidence:
            if p := token_problem(root, t):
                out.append(Finding(NAME, f"{r.id}: {p}", file=FILE, line=r.line))
        if not r.evidence:
            out.append(Finding(NAME, f"{r.id} has no verification yet (name a check, a budget or a bench note)", "warning", FILE, r.line))
    return out


def evaluate(root: Path, cfg: Config, run_check: Callable[[str], list[Finding]],
             budgets: dict[str, budget_mod.Budget] | None = None) -> tuple[list[Result], dict[str, budget_mod.Budget]]:
    """run_check(name) runs one check or step and returns its findings; it may raise RuntimeError("why") if it cannot run."""
    budgets = budgets if budgets is not None else budget_mod.evaluate(root, cfg)
    cache: dict[str, tuple[str, list[Finding]]] = {}

    def outcome(tok: str) -> tuple[str, str]:        # (pass|fail|manual|open, detail)
        if tok == "manual":
            return "manual", "manual sign-off, no evidence yet"
        if tok.startswith("bench:"):
            problem = token_problem(root, tok)
            return ("manual", f"bench note `{tok[6:]}`") if problem is None else ("open", problem)
        if tok.startswith("budget:"):
            b = budgets[tok[7:]]
            if b.status == "unknown":
                return "open", f"{b.key} budget not computed: {b.note or 'no target'}"
            return b.status, f"{b.key} {b.total:.1f} of {b.target:g} {b.unit}"
        if token_problem(root, tok):
            return "open", token_problem(root, tok) or tok
        idle = registry.state(root, cfg, tok)
        if not idle.active:
            return "open", f"`{tok}` has nothing to check: {idle.why}"
        if tok not in cache:
            try:
                fs = run_check(tok)
                bad = [f for f in fs if f.severity == "error"]
                cache[tok] = ("fail" if bad else "pass", bad)
            except RuntimeError as e:
                cache[tok] = ("open", [Finding(tok, str(e))])
        st, fs = cache[tok]
        return st, (f"`{tok}`: {fs[0].message}" + (f" (+{len(fs) - 1} more)" if len(fs) > 1 else "") if fs else f"`{tok}`")

    results = []
    for r in parse(root):
        parts = [outcome(t) for t in r.evidence]
        sts = [s for s, _ in parts]
        status = ("open" if not sts else "fail" if "fail" in sts else "open" if "open" in sts
                  else "manual" if "manual" in sts else "pass")
        results.append(Result(r, status, [d for _, d in parts]))
    return results, budgets


def to_json(results: list[Result], budgets: dict[str, budget_mod.Budget]) -> str:
    """`./vibecad requirements --json`: one entry per requirement and budget, for an agent to read without parsing the table."""
    import json

    return json.dumps({
        "requirements": [{"id": r.req.id, "text": r.req.text, "status": r.status, "evidence": r.req.evidence, "details": r.details,
                          "file": FILE, "line": r.req.line} for r in results],
        "budgets": {k: {"status": b.status, "unit": b.unit, "target": b.target, "total": b.total, "note": b.note} for k, b in budgets.items()},
    }, indent=2)


def markdown(results: list[Result], budgets: dict[str, budget_mod.Budget]) -> str:
    if not results and not any(b.target is not None for b in budgets.values()):
        return ""
    n = {s: sum(r.status == s for r in results) for s in ("pass", "fail", "manual", "open")}
    lines = ["### Requirements", "",
             f"{n['pass']} pass, {n['fail']} fail, {n['manual']} manual, {n['open']} open (of {len(results)}).", ""]
    if results:
        # collapsed unless something fails; the counts above stay visible
        lines += [f"<details{' open' if n['fail'] else ''}><summary>Requirement table</summary>", "",
                  "| ID | Requirement | Status | Evidence |", "| --- | --- | --- | --- |"]
        label = {"pass": "pass", "fail": "**FAIL**", "manual": "manual", "open": "open"}
        for r in sorted(results, key=lambda r: ("fail", "open", "manual", "pass").index(r.status)):
            lines.append(f"| {r.req.id} | {r.req.text} | {label[r.status]} | {'; '.join(r.details) or '-'} |")
        lines += ["", "</details>", ""]
    lines += budget_mod.markdown(budgets)
    return "\n".join(lines)
