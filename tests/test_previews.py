"""publish-preview and cleanup-preview against a local bare repo standing in for GitHub, with a stub `gh`."""
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ANSWER_SETS, render

GH = '''#!{py}
import json, os, sys
from pathlib import Path
a = sys.argv[1:]
Path("{log}").open("a").write(json.dumps(a) + "\\n")
for x in a:
    if x.startswith("body=@"):
        Path("{log}.body").write_text(Path(x[6:]).read_text())
if "--paginate" in a:
    print(os.environ.get("STUB_COMMENT_ID", ""))   # the earlier comment, if any
'''


@pytest.fixture()
def env(tmp_path, monkeypatch):
    bare = tmp_path / "pages.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    gh = bindir / "gh"
    gh.write_text(GH.format(py=sys.executable, log=tmp_path / "gh.log"))
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("VIBECAD_PAGES_REMOTE", str(bare))
    monkeypatch.setenv("GITHUB_REPOSITORY", "Owner/Repo")
    monkeypatch.setenv("HOME", str(tmp_path))  # the bot identity goes in a throwaway global git config
    monkeypatch.delenv("PR", raising=False)
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<p>viewer</p>")
    (site / "summary.md").write_text("Changes: [view](index.html) ![d](diff-1.png)\n")
    return tmp_path, bare, site


def vc(root, *args):
    return subprocess.run([sys.executable, "./vibecad", *args], cwd=root, capture_output=True, text=True)


def files(bare):
    return subprocess.run(["git", "--git-dir", str(bare), "ls-tree", "-r", "--name-only", "gh-pages"],
                          capture_output=True, text=True).stdout.split()


def test_publish_comment_and_cleanup(env):
    tmp, bare, site = env
    root = render(tmp / "p", ANSWER_SETS["board"])
    r = vc(root, "publish-preview", "--site", str(site), "--pr", "7", "--sha", "abcdef123456")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "https://owner.github.io/Repo/pr/7/" in r.stdout
    assert "pr/7/index.html" in files(bare) and "index.html" in files(bare) and ".nojekyll" in files(bare)
    posts = [json.loads(l) for l in (tmp / "gh.log").read_text().splitlines()]
    post = next(c for c in posts if "POST" in c and any("issues/7/comments" in x for x in c))
    assert post  # the comment was posted

    # a push to main publishes latest/ and does not comment
    (tmp / "gh.log").unlink()
    r = vc(root, "publish-preview", "--site", str(site), "--sha", "abcdef123456")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "latest/index.html" in files(bare)
    assert not any("issues" in " ".join(json.loads(l)) for l in (tmp / "gh.log").read_text().splitlines())

    r = vc(root, "cleanup-preview", "--pr", "7")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pr/7/index.html" not in files(bare) and "latest/index.html" in files(bare)


def test_second_push_updates_the_same_comment_and_busts_caches(env, monkeypatch):
    tmp, bare, site = env
    root = render(tmp / "p", ANSWER_SETS["board"])
    r = vc(root, "publish-preview", "--site", str(site), "--pr", "7", "--sha", "aaaaaaa1111")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pr/7/index.html?v=aaaaaaa)" in (tmp / "gh.log.body").read_text()

    # a later push finds the marked comment and PATCHes it in place: no second POST, links carry the new sha
    (tmp / "gh.log").unlink()
    monkeypatch.setenv("STUB_COMMENT_ID", "4242")
    r = vc(root, "publish-preview", "--site", str(site), "--pr", "7", "--sha", "bbbbbbb2222")
    assert r.returncode == 0, r.stdout + r.stderr
    calls = [json.loads(l) for l in (tmp / "gh.log").read_text().splitlines()]
    assert any("PATCH" in c and "repos/Owner/Repo/issues/comments/4242" in c for c in calls)
    assert not any("POST" in c and any("issues/7/comments" in x for x in c) for c in calls)
    body = (tmp / "gh.log.body").read_text()
    assert "index.html?v=bbbbbbb" in body and "github.com/Owner/Repo/blob/" in body and "/pr/7/diff-1.png?raw=true" in body and "Updated for bbbbbbb" in body


def test_publish_needs_a_site(env):
    tmp, bare, site = env
    root = render(tmp / "p", ANSWER_SETS["board"])
    (site / "index.html").unlink(); (site / "summary.md").unlink()
    r = vc(root, "publish-preview", "--site", str(site))
    assert r.returncode != 0 and "empty" in r.stderr
