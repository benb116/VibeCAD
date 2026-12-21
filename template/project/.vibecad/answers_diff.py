#!/usr/bin/env python3
"""Which setup answers did `copier update` change, add or drop? Standard library only (the update workflow runs it before any tooling is installed).

    python3 .vibecad/answers_diff.py [--base HEAD] [--markdown]

Compares `.copier-answers.yml` in the working tree with the one in git at --base (default HEAD, the state before the update).
Copier keeps every saved answer that is still valid and (with `--skip-answered`, see update.md) asks only what is new or no
longer valid; without a terminal (CI, an agent) it fills those with the template's default instead. This script lists exactly
those, so a person can look at them: "changed" is a saved answer Copier dropped (the template removed that choice or its
validation now fails) and replaced, "added" is a new question, "removed" a question the template dropped.
Exit status is 0; this reports, it does not judge. `_commit` and the other `_` keys are not answers and are left out.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

FILE = ".copier-answers.yml"


def parse(text: str) -> dict[str, object]:
    """The subset of YAML that Copier writes into the answers file: `key: scalar`, `key:` + `- item` lines, `key: []`."""
    out: dict[str, object] = {}
    key = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith((" ", "-")) and line.lstrip().startswith("- ") and key is not None:
            items = out.get(key)
            if not isinstance(items, list):
                items = out[key] = []
            items.append(_scalar(line.lstrip()[2:]))
            continue
        k, sep, v = line.partition(":")
        if not sep:
            continue
        key = k.strip().strip("\"'")
        v = v.strip()
        out[key] = [] if v in ("[]", "") else _scalar(v)
    return out


def _scalar(v: str) -> object:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return {"true": True, "false": False}.get(v.lower(), v)


def answers(d: dict[str, object]) -> dict[str, object]:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def compare(old: dict[str, object], new: dict[str, object]) -> dict[str, list]:
    o, n = answers(old), answers(new)
    return {
        "changed": [(k, o[k], n[k]) for k in n if k in o and o[k] != n[k]],
        "added": [(k, n[k]) for k in n if k not in o],
        "removed": [(k, o[k]) for k in o if k not in n],
        "kept": [k for k in n if k in o and o[k] == n[k]],
    }


def git_show(root: Path, ref: str) -> str:
    r = subprocess.run(["git", "show", f"{ref}:{FILE}"], cwd=root, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def render(diff: dict[str, list], markdown: bool = False) -> str:
    bullet = "- " if markdown else "  "
    tick = (lambda s: f"`{s}`") if markdown else (lambda s: str(s))
    lines = []
    if diff["changed"]:
        lines.append("Saved answers Copier replaced (no longer valid in the new template; now its default; set another with `-d question=value`):")
        lines += [f"{bullet}{tick(k)}: {tick(a)} -> {tick(b)}" for k, a, b in diff["changed"]]
    if diff["added"]:
        lines.append("New questions (answered with the template's default; set another with `-d question=value`):")
        lines += [f"{bullet}{tick(k)}: {tick(v)}" for k, v in diff["added"]]
    if diff["removed"]:
        lines.append("Questions the template dropped:")
        lines += [f"{bullet}{tick(k)} (was {tick(v)})" for k, v in diff["removed"]]
    if not lines:
        lines.append(f"All {len(diff['kept'])} saved answers kept; no new questions.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", default="HEAD", help="git ref with the answers before the update (default HEAD)")
    ap.add_argument("--markdown", action="store_true", help="markdown bullets, for a PR body")
    ap.add_argument("--root", type=Path, default=Path.cwd())
    a = ap.parse_args(argv)
    f = a.root / FILE
    if not f.exists():
        print(f"no {FILE} in {a.root}", file=sys.stderr)
        return 2
    print(render(compare(parse(git_show(a.root, a.base)), parse(f.read_text())), a.markdown))
    return 0


if __name__ == "__main__":
    sys.exit(main())
