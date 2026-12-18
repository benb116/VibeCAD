#!/usr/bin/env python3
"""Roll the template changelog at release time (used by .github/workflows/release.yml).

    tools/changelog.py roll <version> [--notes FILE] [--dry-run]

A PR does not edit `template/project/.vibecad/docs/changelog.md` (two PRs adding a line at the same spot conflict).
It adds one file, `changelog.d/<short-name>.md`, whose text is the entry. `roll` moves every fragment, newest first,
plus whatever is still under `## Unreleased` in the changelog, into a `## v<version>` section, deletes the fragments
and leaves `## Unreleased` empty. Entries already under `## Unreleased` (written before fragments existed) are kept.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = Path("template/project/.vibecad/docs/changelog.md")
FRAGMENTS = Path("changelog.d")
UNRELEASED = re.compile(r"^## Unreleased\n(.*?)(?=^## |\Z)", re.S | re.M)


def _added_at(root: Path, f: Path) -> int:
    """Commit time of the commit that added the fragment (0 when git cannot say), to order entries newest first."""
    try:
        out = subprocess.run(["git", "log", "--diff-filter=A", "--format=%ct", "--", str(f.relative_to(root))],
                             cwd=root, capture_output=True, text=True, check=True).stdout.split()
        return int(out[0]) if out else 0
    except (OSError, subprocess.CalledProcessError, ValueError):
        return 0


def fragments(root: Path = ROOT) -> list[Path]:
    """The fragment files, newest first, ties by name. README.md and dotfiles are not fragments."""
    files = [p for p in (root / FRAGMENTS).glob("*.md") if p.name.lower() != "readme.md" and not p.name.startswith(".")]
    return sorted(files, key=lambda p: (-_added_at(root, p), p.name))


def entry(text: str) -> str:
    text = text.strip()
    return text if text.startswith("- ") else "- " + text


def roll(root: Path, version: str) -> str:
    """Rewrite the changelog (and delete the fragments); return the new section's body (the release notes)."""
    path = root / CHANGELOG
    s = path.read_text()
    m = UNRELEASED.search(s)
    if not m:
        raise SystemExit(f"no '## Unreleased' section in {CHANGELOG}")
    files = fragments(root)
    parts = [entry(f.read_text()) for f in files if f.read_text().strip()]
    legacy = m.group(1).strip()
    if legacy:
        parts.append(legacy)
    if not parts:
        raise SystemExit("nothing to release: no fragments in changelog.d/ and nothing under '## Unreleased'")
    body = "\n".join(parts)
    path.write_text(s[:m.start()] + f"## Unreleased\n\n## v{version}\n\n{body}\n\n" + s[m.end():])
    for f in files:
        f.unlink()
    return body


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("roll", help="move the fragments into a new version section")
    r.add_argument("version", help="without the leading v")
    r.add_argument("--notes", help="write the release notes here")
    r.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    body = roll(Path(a.root), a.version)
    if a.notes:
        Path(a.notes).write_text(body + "\n\nHow to update a project: `.vibecad/docs/update.md` (tell Claude \"update the template\").\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
