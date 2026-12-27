"""The documentation-output bot (port of the prototype project's D39), one reusable step.

Run after `./vibecad docs` in CI. On a same-repo PR it commits the regenerated documentation
outputs to the PR branch in one "Regenerate outputs for <sha>" commit; everywhere else it is a dry
run that lists what differs. Noise (timestamps, STEP entity numbering, anti-aliasing) is dropped, and
nothing is committed unless a generator input changed since the branch's last bot commit.

Environment: DRY_RUN=true|false, HEAD_REF, BASE_SHA, SRC_SHA, GITHUB_OUTPUT, GITHUB_STEP_SUMMARY.
No "[skip ci]" in the commit message: it would end up in the squash commit on main.
"""
from __future__ import annotations

import fnmatch
import os
import subprocess
from pathlib import Path

from . import noise, outputs

BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
SUBJECT = "Regenerate outputs for"


def git(root: Path, *args: str, check=True) -> str:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def output_paths(root: Path) -> list[str]:
    """Pathspecs of every docs output, plus the manifest."""
    specs = [o.path for o in outputs.load(root) if o.kind == "docs"]
    return sorted(set(specs + [outputs.MANIFEST]))


def changed(root: Path, specs: list[str]) -> list[str]:
    """Modified or new files matching the output pathspecs."""
    out = git(root, "status", "--porcelain", "--untracked-files=all", "--", *[f":(glob){s}" for s in specs])
    return [l[3:].strip().strip('"') for l in out.splitlines() if l.strip()]


def drop_noise(root: Path, files: list[str]) -> list[str]:
    dropped = []
    for f in files:
        tracked = git(root, "ls-files", "--", f).strip()
        if not tracked:
            continue
        old = subprocess.run(["git", "show", f"HEAD:{f}"], cwd=root, capture_output=True).stdout
        new = (root / f).read_bytes() if (root / f).exists() else None
        if new is not None and f != outputs.MANIFEST and noise.only_noise(old, new, Path(f).suffix):
            git(root, "checkout", "--", f)
            dropped.append(f)
    return dropped


def generator_inputs(root: Path) -> list[str]:
    pats = {".github/outputs.toml", ".vibecad/**", ".github/workflows/build.yml"}
    for o in outputs.load(root):
        if o.kind == "docs":
            pats.update(i for i in o.inputs if not fnmatch.fnmatch(i, "src/*/generated/*"))
    return sorted(pats)


def inputs_changed_since_last_bot(root: Path, base_sha: str | None) -> bool:
    """True if a generator input differs from the branch's last bot commit (or there is none)."""
    if not base_sha:
        return True
    last = git(root, "log", "-1", "--format=%H", f"--grep=^{SUBJECT}", "-E", f"{base_sha}..HEAD",
               "--author=github-actions", check=False).strip()
    if not last:
        return True
    r = subprocess.run(["git", "diff", "--quiet", last, "HEAD", "--", *[f":(glob){p}" for p in generator_inputs(root)]],
                       cwd=root)
    return r.returncode != 0


def summary(text: str) -> None:
    f = os.environ.get("GITHUB_STEP_SUMMARY")
    if f:
        with open(f, "a") as fh:
            fh.write(text + "\n")
    print(text)


def run(root: Path, dry_run: bool, head_ref: str | None, base_sha: str | None, src_sha: str) -> str | None:
    """Returns the new commit sha, or None if nothing was committed."""
    specs = output_paths(root)
    files = changed(root, specs)
    dropped = drop_noise(root, files)
    for f in dropped:
        print(f"{f}: export noise only, not committed.")
    if dropped:
        # a reverted file is an input of other outputs: re-hash against what is committed, or the
        # manifest stays tied to the noisy export and those outputs read as stale/missing
        outputs.refresh(root, [o for o in outputs.load(root) if o.kind == "docs"])
    if not inputs_changed_since_last_bot(root, base_sha):
        print("No generator input changed since the last bot commit: nothing to commit.")
        git(root, "checkout", "--", *[f for f in specs if git(root, "ls-files", "--", f).strip()], check=False)
        for f in changed(root, specs):
            if not git(root, "ls-files", "--", f).strip():
                (root / f).unlink()
    left = changed(root, specs)
    if left:
        git(root, "add", "-A", "--", *left)
    title = ("### Generated files that differ from what's committed (not committed)" if dry_run
             else f"### Generated files committed to {head_ref}")
    stat = git(root, "diff", "--cached", "--stat").strip()
    if not stat:
        summary(f"{title}\n\nNone: they are already up to date.")
        return None
    summary(f"{title}\n\n```\n{stat}\n```")
    if dry_run:
        git(root, "reset", "-q")
        return None
    git(root, "-c", f"user.name={BOT_NAME}", "-c", f"user.email={BOT_EMAIL}", "commit", "-q", "-m", f"{SUBJECT} {src_sha[:7]}")
    sha = git(root, "rev-parse", "HEAD").strip()
    try:
        git(root, "push", "origin", f"HEAD:refs/heads/{head_ref}")
    except RuntimeError:
        print(f"{head_ref} moved on since {src_sha[:7]}: leaving the outputs to its run.")
        return None
    return sha


def main(root: Path) -> int:
    env = os.environ
    dry = env.get("DRY_RUN", "true").lower() != "false"
    sha = run(root, dry, env.get("HEAD_REF"), env.get("BASE_SHA") or None, env.get("SRC_SHA", "HEAD"))
    out = env.get("GITHUB_OUTPUT")
    if sha and out:
        with open(out, "a") as fh:
            fh.write(f"sha={sha}\n")
    return 0
