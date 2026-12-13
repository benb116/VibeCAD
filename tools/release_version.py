#!/usr/bin/env python3
"""Work out the version for a template release (used by .github/workflows/release.yml).

    tools/release_version.py [--bump patch|minor|major] [--version X.Y.Z[-pre]] [--tags FILE]

Prints the new version without the "v" and exits 0, or prints why not and exits 1.
Tags come from `git tag` unless --tags names a file with one tag per line (for tests).

- An explicit --version wins over --bump. It must be semver (a leading "v" is allowed).
- Otherwise the bump is applied to the latest stable tag (vX.Y.Z, no pre-release suffix).
  Pre-release tags such as v0.3.0-rc.1 never count as the base, so a bump goes from the last real release.
- With no prior stable tag the base is 0.0.0, so patch gives 0.0.1, minor 0.1.0, major 1.0.0.
- Either way the result must be newer than the latest stable tag and must not be an existing tag.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z.-]+)?$")
STABLE_TAG = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
BUMPS = ("patch", "minor", "major")


class ReleaseVersionError(ValueError):
    pass


def latest_stable(tags: list[str]) -> tuple[int, int, int] | None:
    found = [tuple(int(x) for x in m.groups()) for t in tags if (m := STABLE_TAG.match(t.strip()))]
    return max(found) if found else None


def bump(base: tuple[int, int, int] | None, level: str) -> tuple[int, int, int]:
    if level not in BUMPS:
        raise ReleaseVersionError(f"bump must be one of {', '.join(BUMPS)}, not '{level}'")
    major, minor, patch = base or (0, 0, 0)
    if level == "major":
        return (major + 1, 0, 0)
    if level == "minor":
        return (major, minor + 1, 0)
    return (major, minor, patch + 1)


def compute(tags: list[str], level: str = "patch", explicit: str = "") -> str:
    tags = [t.strip() for t in tags if t.strip()]
    last = latest_stable(tags)
    explicit = explicit.strip()
    if explicit:
        v = explicit[1:] if explicit.startswith("v") else explicit
        m = SEMVER.match(v)
        if not m:
            raise ReleaseVersionError(f"'{explicit}' is not semver (X.Y.Z or X.Y.Z-pre.N)")
        core = tuple(int(x) for x in m.groups()[:3])
    else:
        core = bump(last, level)
        v = ".".join(map(str, core))
    if last is not None and core <= last:
        raise ReleaseVersionError(f"v{v} is not newer than v{'.'.join(map(str, last))}")
    if f"v{v}" in tags:
        raise ReleaseVersionError(f"tag v{v} already exists")
    return v


def git_tags() -> list[str]:
    out = subprocess.run(["git", "tag", "--list", "v[0-9]*"], check=True, capture_output=True, text=True)
    return out.stdout.split()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bump", default="patch", choices=BUMPS)
    ap.add_argument("--version", default="", help="explicit version; overrides --bump")
    ap.add_argument("--tags", help="file with one tag per line, instead of `git tag`")
    a = ap.parse_args(argv)
    tags = open(a.tags).read().split() if a.tags else git_tags()
    try:
        print(compute(tags, a.bump, a.version))
    except ReleaseVersionError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
