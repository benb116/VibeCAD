"""Which domains a change touches, for CI path filters."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

# the PR review file only feeds the visual diff comment, and the outputs manifest is written by the bot
# (a hash of the generated files): neither must make CI rebuild everything
ALL = r"^(\.vibecad/|vibecad$|\.github/(?!review\.toml$|outputs-manifest\.json$)|project\.toml$)"
DOMAINS = {
    "kicad": r"^(src/electrical/(?!generated/)|src/system\.toml$|src/mechanical/board_outline\.py$)",
    "mech": r"^(src/mechanical/(?!generated/)|src/system\.toml$|src/electrical/(?!generated/))",
    "firmware": r"^(src/firmware/|src/system\.toml$)",
    "docs": r"^(docs/decisions/|docs/requirements\.md$|docs/waivers\.toml$)",
}


def classify(files: list[str]) -> dict[str, bool]:
    everything = any(re.search(ALL, f) for f in files)
    return {k: everything or any(re.search(p, f) for f in files) for k, p in DOMAINS.items()}


def changed_files(root: Path, base: str | None) -> list[str] | None:
    """None means there is no usable base: treat everything as changed."""
    if not base or set(base) == {"0"}:
        return None
    ok = subprocess.run(["git", "cat-file", "-e", f"{base}^{{commit}}"], cwd=root, capture_output=True)
    if ok.returncode:
        return None
    r = subprocess.run(["git", "diff", "--name-only", base, "HEAD"], cwd=root, capture_output=True, text=True, check=True)
    return r.stdout.split()


def run(root: Path, base: str | None, everything: bool = False) -> dict[str, bool]:
    files = None if everything else changed_files(root, base)
    if files is None:
        return {k: True for k in DOMAINS}
    return classify(files)
