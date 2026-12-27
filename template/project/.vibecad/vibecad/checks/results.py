"""What `./vibecad check` found, kept for a later command of the same CI job.

The Build workflow's final job runs `./vibecad check` and then `./vibecad requirements`, which needs the outcome of the
same checks. The results are reused only inside one attempt of one job of one GitHub run, where nothing edits the
project in between. On a person's machine nothing is written or read: files change there, so `requirements` runs its checks.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .. import env
from ..report import Finding

FILE = "build/.cache/check-results.json"


def _run_id() -> str | None:
    """This attempt of this CI job, or None outside the workflow's final job."""
    if not env.reuse_build() or not os.environ.get("GITHUB_RUN_ID"):
        return None
    return "/".join(os.environ.get(k, "") for k in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_JOB"))


def save(root: Path, found: dict[str, list[Finding]]) -> None:
    """Add these checks' findings to the ones this job already has; a check that ran again replaces its earlier result."""
    run = _run_id()
    if run is None:
        return
    f = root / FILE
    checks = {**_read(f, run), **{name: [x.to_dict() for x in fs] for name, fs in found.items()}}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"run": run, "checks": checks}))


def load(root: Path, name: str) -> list[Finding] | None:
    """The findings of a check that already ran in this job, or None: run it."""
    run = _run_id()
    found = _read(root / FILE, run).get(name) if run else None
    return None if found is None else [Finding(**x) for x in found]


def _read(f: Path, run: str) -> dict:
    try:
        saved = json.loads(f.read_text())
        return saved["checks"] if saved["run"] == run else {}
    except (OSError, ValueError, KeyError, TypeError):  # none yet, or not one of ours
        return {}
