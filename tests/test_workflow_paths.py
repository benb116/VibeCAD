"""Workflows must not point at files that do not exist (the release workflow once read a
changelog path from before the layout move and only failed when somebody ran it)."""
import re

import pytest
from conftest import REPO, ANSWER_SETS, render

# A repo-relative path: starts with a known top-level dir/file, has no placeholders or globs.
ROOTS = ("template/", "docs/", "tests/", "migrations/", "examples/", "src/", ".vibecad/", ".github/", "vibecad/")
TOKEN = re.compile(r"""[\w./-]+""")


def referenced_paths(text):
    for tok in TOKEN.findall(text):
        tok = tok.rstrip(".")
        if tok.startswith(ROOTS) and "." in tok.rsplit("/", 1)[-1] or tok.rstrip("/") in ("template/project", ".vibecad", ".github/workflows"):
            yield tok


def missing(base, text):
    return sorted({p for p in referenced_paths(text) if not (base / p).exists()})


def test_repo_workflows_reference_existing_paths():
    for wf in (REPO / ".github" / "workflows").glob("*.yml"):
        # paths are repo-relative, or project-relative when they name what a project gets (template/project/)
        bad = [p for p in missing(REPO, wf.read_text()) if not (REPO / "template" / "project" / p).exists()]
        assert not bad, f"{wf.name} references paths that do not exist: {bad}"


def test_rendered_workflows_reference_existing_paths(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["board"])
    for wf in (dst / ".github" / "workflows").glob("*.yml"):
        # output files (build/, generated/, docs/*.md written by the run) are not checked: only template-owned roots
        text = "\n".join(l for l in wf.read_text().splitlines() if ".vibecad/" in l or ".github/" in l or "src/" in l)
        bad = [p for p in missing(dst, text) if p.startswith((".vibecad/", ".github/workflows/")) or p.startswith("src/")]
        bad = [p for p in bad if not p.startswith((".github/outputs-manifest", ".github/review"))]
        bad = [p for p in bad if p != "src/requirements.txt"]   # the project's own packages: optional, a cache key hashes it if present
        assert not bad, f"{wf.name} references paths that do not exist: {bad}"


def test_detects_stale_path():
    stale = "template/project/docs/template/changelog.md"
    assert missing(REPO, f'p = "{stale}"') == [stale]
    assert missing(REPO, 'p = "template/project/.vibecad/docs/changelog.md"') == []
