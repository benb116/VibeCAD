"""Publish and clean up the PR preview (visual diff and viewer) on the gh-pages branch. Stdlib only.

Runs in CI on a plain runner, and locally with `git` and `gh` signed in:
  ./vibecad publish-preview --site build/site [--pr 12] [--sha SHA]   (no --pr: publishes latest/)
  ./vibecad cleanup-preview --pr 12
Needs GH_TOKEN (or `gh auth`) and write access to the repository. Settings > Pages > deploy from branch
gh-pages makes the result visible.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MARKER = "<!-- vibecad-visual-diff -->"
INDEX = ('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=latest/">'
         '<a href="latest/">Latest preview</a>\n')


def _run(cmd, cwd=None, check=True, capture=False):
    return subprocess.run(cmd, cwd=cwd, check=check, text=True, capture_output=capture)


def _repo() -> str:
    repo = os.environ.get("GITHUB_REPOSITORY")
    if repo:
        return repo
    url = _run(["git", "remote", "get-url", "origin"], capture=True).stdout.strip()
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url)
    if not m:
        raise SystemExit("cannot tell the GitHub repository; set GITHUB_REPOSITORY=owner/name")
    return m.group(1)


def _remote(repo: str) -> str:
    if os.environ.get("VIBECAD_PAGES_REMOTE"):  # tests, or a mirror
        return os.environ["VIBECAD_PAGES_REMOTE"]
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    return f"https://x-access-token:{token}@github.com/{repo}.git" if token else f"https://github.com/{repo}.git"


def _has_branch(remote: str) -> bool:
    return _run(["git", "ls-remote", "--exit-code", "--heads", remote, "gh-pages"], check=False, capture=True).returncode == 0


def _identity():
    _run(["git", "config", "--global", "user.name", "vibecad-bot"])
    _run(["git", "config", "--global", "user.email", "vibecad-bot@users.noreply.github.com"])


def url_for(repo: str, dest: str) -> str:
    owner, name = repo.split("/")
    return f"https://{owner.lower()}.github.io/{name}/{dest}/"


def publish(site: Path, pr: str | None, sha: str, repo: str) -> tuple[str, str]:
    """Push the site to gh-pages; returns (Pages URL, gh-pages commit that holds it)."""
    dest = f"pr/{pr}" if pr else "latest"
    remote = _remote(repo)
    _identity()
    pages_sha = ""
    for attempt in range(1, 5):
        with tempfile.TemporaryDirectory() as tmp:
            pages = Path(tmp) / "pages"
            if _has_branch(remote):
                _run(["git", "clone", "-q", "--depth", "1", "--branch", "gh-pages", remote, str(pages)])
            else:
                pages.mkdir()
                _run(["git", "init", "-q", "-b", "gh-pages"], cwd=pages)
                _run(["git", "remote", "add", "origin", remote], cwd=pages)
            shutil.rmtree(pages / dest, ignore_errors=True)
            shutil.copytree(site, pages / dest)
            (pages / ".nojekyll").touch()
            if not (pages / "index.html").exists():
                (pages / "index.html").write_text(INDEX)
            _run(["git", "add", "-A"], cwd=pages)
            if _run(["git", "commit", "-q", "-m", f"Preview {dest} at {sha[:7]}"], cwd=pages, check=False).returncode:
                pages_sha = _run(["git", "rev-parse", "HEAD"], cwd=pages, capture=True).stdout.strip()
                break  # nothing changed
            if _run(["git", "push", "-q", "origin", "gh-pages"], cwd=pages, check=False).returncode == 0:
                pages_sha = _run(["git", "rev-parse", "HEAD"], cwd=pages, capture=True).stdout.strip()
                break
        time.sleep(attempt * 3)
    # Best effort: turn Pages on for the branch if nobody has yet (needs admin rights).
    _run(["gh", "api", "-X", "POST", f"repos/{repo}/pages", "-f", "source[branch]=gh-pages", "-f", "source[path]=/"],
         check=False, capture=True)
    return url_for(repo, dest), pages_sha


def image_url(repo: str, pages_sha: str, dest: str, name: str) -> str:
    """A github.com blob URL pinned to the gh-pages commit. Unlike the Pages site (which lags the push, and
    is not served to private repositories on every plan), GitHub renders it in a comment for anyone who can
    read the repository, and the commit never changes."""
    return f"https://github.com/{repo}/blob/{pages_sha}/{dest}/{name}?raw=true"


def comment(site: Path, pr: str, sha: str, repo: str, url: str, pages_sha: str = "") -> None:
    """One visual diff comment per PR, updated in place."""
    summary = (site / "summary.md").read_text()
    dest = f"pr/{pr}"
    if pages_sha:
        summary = re.sub(r"\]\((diff-[0-9]+\.png)\)", lambda m: f"]({image_url(repo, pages_sha, dest, m.group(1))})", summary)
    # ?v=<head sha> makes browsers and the Pages CDN fetch the new page after a push
    summary = re.sub(r"\]\((diff-[0-9]+\.png|index\.html)", lambda m: f"]({url}{m.group(1)}?v={sha[:7]}", summary)
    body = (f"{MARKER}\n{summary}\n\n<sub>Updated for {sha[:7]}. Needs GitHub Pages on the gh-pages branch; otherwise "
            "download the `site` artifact of the run and serve it with `python -m http.server`.</sub>\n")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(body)
    ids = _run(["gh", "api", f"repos/{repo}/issues/{pr}/comments", "--paginate", "--jq",
                f'[.[] | select(.body | startswith("{MARKER}"))][0].id // empty'], capture=True).stdout.split()
    if ids:
        _run(["gh", "api", "-X", "PATCH", f"repos/{repo}/issues/comments/{ids[0]}", "-F", f"body=@{f.name}"], capture=True)
    else:
        _run(["gh", "api", "-X", "POST", f"repos/{repo}/issues/{pr}/comments", "-F", f"body=@{f.name}"], capture=True)
    os.unlink(f.name)


def cleanup(pr: str, repo: str) -> None:
    remote = _remote(repo)
    if not _has_branch(remote):
        return
    _identity()
    for attempt in range(1, 4):
        with tempfile.TemporaryDirectory() as tmp:
            pages = Path(tmp) / "pages"
            _run(["git", "clone", "-q", "--depth", "1", "--branch", "gh-pages", remote, str(pages)])
            if not (pages / "pr" / pr).is_dir():
                return
            _run(["git", "rm", "-rq", f"pr/{pr}"], cwd=pages)
            _run(["git", "commit", "-q", "-m", f"Remove preview of PR {pr}"], cwd=pages)
            if _run(["git", "push", "-q", "origin", "gh-pages"], cwd=pages, check=False).returncode == 0:
                return
        time.sleep(attempt * 3)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="vibecad", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("publish-preview", help="publish build/site to the gh-pages branch and comment on the PR")
    p.add_argument("--site", default="build/site")
    p.add_argument("--pr", default=os.environ.get("PR") or None)
    p.add_argument("--sha", default=os.environ.get("GITHUB_SHA"), help="default: $GITHUB_SHA or HEAD")
    p.add_argument("--no-comment", action="store_true", help="publish only, do not comment on the PR")
    c = sub.add_parser("cleanup-preview", help="remove a closed PR's preview from gh-pages")
    c.add_argument("--pr", required=True)
    a = ap.parse_args(argv)
    repo = _repo()
    if a.cmd == "cleanup-preview":
        cleanup(a.pr, repo)
        return 0
    site = Path(a.site)
    if not site.is_dir() or not any(site.iterdir()):
        raise SystemExit(f"{site} is empty; run `./vibecad diff` or `./vibecad viewer` first")
    sha = a.sha or _run(["git", "rev-parse", "HEAD"], capture=True).stdout.strip()
    url, pages_sha = publish(site, a.pr, sha, repo)
    print(f"published: {url}")
    if a.pr and not a.no_comment:
        comment(site, a.pr, sha, repo, url, pages_sha)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
