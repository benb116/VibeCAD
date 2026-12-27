"""What the git history says about releases: tags on a line, what was merged since, decisions touched, waivers.

Used by the release workflow (notes), `./vibecad status` and the session-start hook. Pure git plus the
decision headers; no network.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ..records import decisions
from . import release_rules, versions
from .versions import Version

MAIN = "main"
RELEASE_BRANCH = re.compile(r"^(?:origin/)?release/\d+\.x$")


def git(root: Path, *args: str) -> str | None:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def resolve(root: Path, ref: str) -> str | None:
    """A ref as a commit, trying the remote-tracking name when there is no local branch (CI checks out detached)."""
    for cand in (ref, f"origin/{ref}"):
        sha = git(root, "rev-parse", "--verify", "-q", f"{cand}^{{commit}}")
        if sha:
            return sha
    return None


def all_tags(root: Path) -> list[str]:
    return str(git(root, "tag", "--list") or "").split()


def tags_merged(root: Path, ref: str) -> list[Version]:
    """Hardware version tags reachable from ref, in release order (oldest first)."""
    out = str(git(root, "tag", "--merged", ref) or "")
    return versions.sort_tags(out.split())


def previous_tag(root: Path, tag: Version, ref: str) -> Version | None:
    """The newest tag before `tag` in stage order among those reachable from ref."""
    before = [v for v in tags_merged(root, ref) if v < tag]
    return before[-1] if before else None


def release_lines(root: Path) -> list[str]:
    """main (if it exists) and every release/N.x branch, local or remote, once each."""
    names: list[str] = []
    for line in (git(root, "branch", "-a", "--format=%(refname:short)") or "").split():
        name = line.removeprefix("origin/")
        if (name == MAIN or RELEASE_BRANCH.match(name)) and name not in names:
            names.append(name)
    return sorted(names, key=lambda n: (n != MAIN, n))


def on_allowed_branch(root: Path, sha: str) -> list[str]:
    """Lines (main, release/N.x) that contain the commit."""
    out = []
    for name in release_lines(root):
        ref = resolve(root, name)
        if ref and git(root, "merge-base", "--is-ancestor", sha, ref) is not None:
            out.append(name)
    return out


@dataclass
class Merged:
    title: str
    pr: int | None = None
    sha: str = ""


_PR = re.compile(r"\(#(\d+)\)\s*$")
_MERGE = re.compile(r"^Merge pull request #(\d+) from \S+")


def merged_since(root: Path, since: str | None, ref: str) -> list[Merged]:
    """PRs (and direct commits) on the first-parent line of ref after `since`, newest first."""
    rng = f"{since}..{ref}" if since else ref
    out = git(root, "log", "--first-parent", "--format=%H%x1f%s%x1f%b%x1e", rng) or ""
    items = []
    for rec in out.split("\x1e"):
        rec = rec.strip("\n")
        if not rec.strip():
            continue
        sha, subj, body = (rec.split("\x1f") + ["", ""])[:3]
        m = _MERGE.match(subj)
        if m:
            title = next((ln.strip() for ln in body.splitlines() if ln.strip()), subj)
            items.append(Merged(title, int(m.group(1)), sha[:7]))
            continue
        m = _PR.search(subj)
        if m:
            items.append(Merged(_PR.sub("", subj).strip(), int(m.group(1)), sha[:7]))
        else:
            items.append(Merged(subj, None, sha[:7]))
    return items


@dataclass
class DecisionChange:
    id: str
    title: str
    status: str
    change: str                    # added | changed
    was: str | None = None         # previous status when it changed


def decision_changes(root: Path, since: str | None, ref: str) -> list[DecisionChange]:
    """Decision files added or changed between `since` and ref, with status as of ref."""
    names = git(root, "diff", "--name-status", f"{since}..{ref}" if since else f"{git(root, 'hash-object', '-t', 'tree', '/dev/null')}..{ref}",
                "--", "docs/decisions/0*.md") or ""
    out = []
    for line in names.splitlines():
        parts = line.split("\t")
        flag, path = parts[0][0], parts[-1]
        if flag == "D":
            continue
        head = _header(root, ref, path)
        if not head.get("id") or head.get("scope") == "process":
            continue
        was = None
        if flag != "A" and since:
            was = _header(root, since, path).get("status")
        out.append(DecisionChange(str(head["id"]), str(head.get("title", "")), str(head.get("status", "")),
                                  "added" if flag == "A" else "changed",
                                  was if was and was != head.get("status") else None))
    return sorted(out, key=lambda d: int(d.id[1:]) if d.id[1:].isdigit() else 0)


def _header(root: Path, ref: str, path: str) -> dict:
    text = git(root, "show", f"{ref}:{path}")
    if text is None:
        return {}
    try:
        return decisions._split(text + "\n")
    except Exception:
        return {}


@dataclass
class Waiver:
    source: str                    # docs/waivers.toml, or the id of a decision with `waives:` (the older form)
    title: str
    release: str
    rules: list[str]
    status: str = ""


def waivers(root: Path) -> list[Waiver]:
    """Release waivers: docs/waivers.toml, and decisions with `waives:` written before that file existed."""
    out = [Waiver(release_rules.WAIVERS_FILE, w.reason, w.release, w.rules, "accepted")
           for w in release_rules.load_waivers(root)[0]]
    for d in decisions.load_all(root):
        if d.error or "waives" not in d.header:
            continue
        h = d.header
        out.append(Waiver(d.id, str(h.get("title", "")), str(h.get("release", "")),
                          [str(r) for r in (h.get("waives") or [])], str(h.get("status", ""))))
    return out


def waived_rules(root: Path, tag: str) -> dict[str, Waiver]:
    """rule -> the accepted waiver of it for this tag."""
    res: dict[str, Waiver] = {}
    for w in waivers(root):
        if w.release == tag and w.status == "accepted":
            for r in w.rules:
                res.setdefault(r, w)
    return res
