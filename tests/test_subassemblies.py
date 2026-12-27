"""Nested assemblies: build() may return dicts in dicts, which the viewer lists as collapsible groups."""
import functools
import http.server
import json
import subprocess
import sys
import threading

import pytest
from conftest import ANSWER_SETS, git_init, launch_chromium, overlay_example, render

from vibecad import mechanical
from vibecad.review import viewer

NESTED = """from build123d import Box, Pos


def build(ctx):
    lid = {"lid": Pos(0, 0, 20) * ctx.part("lid"), "latch": {"pin": Pos(0, 0, 60) * Box(2, 2, 2), "hook": Pos(9, 0, 60) * Box(2, 2, 2)}}
    return {"base": ctx.part("base"), "lid": lid}
"""
TREE = ["base", {"name": "lid", "children": ["lid", {"name": "latch", "children": ["pin", "hook"]}]}]


def test_flatten():
    assert mechanical.flatten({"a": 1, "b": 2}) == ({"a": 1, "b": 2}, ["a", "b"])
    flat, tree = mechanical.flatten({"base": 1, "lid": {"lid": 2, "latch": {"pin": 3, "hook": 4}}})
    assert flat == {"base": 1, "lid": 2, "pin": 3, "hook": 4} and tree == TREE
    with pytest.raises(ValueError, match="'pin'"):
        mechanical.flatten({"pin": 1, "lid": {"pin": 2}})


def test_merge_trees():
    assert viewer.merge_trees(TREE, TREE) == TREE
    # what only the base has goes back into its subassembly; a part that changed group is listed once, where it is now
    base = ["hook", {"name": "lid", "children": ["seal"]}, {"name": "old", "children": ["foot"]}, {"name": "gone", "children": ["base"]}]
    assert viewer.merge_trees(TREE, base) == [
        "base", {"name": "lid", "children": [*TREE[1]["children"], "seal"]}, {"name": "old", "children": ["foot"]}]
    assert "seal" not in json.dumps(TREE)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    proj = render(tmp_path_factory.mktemp("nested") / "p", ANSWER_SETS["no-firmware"])
    overlay_example(proj)
    git_init(proj)  # the base: a flat assembly
    (proj / "src/mechanical/assemblies/widget.py").write_text(NESTED)
    r = subprocess.run([sys.executable, "./vibecad", "diff", "--base", "HEAD", "--only", "viewer"], cwd=proj, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return proj / "build/site"


def test_manifest_has_the_tree(site):
    scenes = {s["name"]: s for s in json.loads((site / "manifest.json").read_text())["scenes"]}
    asm = scenes["assembly-widget"]
    assert asm["tree"] == TREE
    assert asm["nodes"] == ["base", "hook", "lid", "pin"]
    assert "tree" not in scenes["lid"]


def test_tree_in_a_browser(site):
    pw = pytest.importorskip("playwright.sync_api")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a, **k):
            pass

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 64

    srv = Server(("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    visible = """() => { const s = new Set(); window.__viewer.group.traverse(o => { if (o.isMesh && o.visible) s.add(o.userData.node); }); return [...s].sort(); }"""
    try:
        with pw.sync_playwright() as p:
            b = launch_chromium(p)
            page = b.new_page(viewport={"width": 1200, "height": 800})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{srv.server_address[1]}/index.html#scene=assembly-widget&mode=head")
            page.wait_for_selector("#parts .row[data-part=pin]", timeout=20000)
            lid, latch = "#parts .asm[data-asm='lid']", "#parts .asm[data-asm='lid/latch']"
            assert page.locator("#parts .row").count() == 6     # four parts, two groups
            # collapsing hides the rows, not the parts
            page.click(f"{lid} > .row .asmhead")
            assert not page.is_visible("#parts .row[data-part=pin]") and not page.is_visible("#parts .row[data-part=lid]")
            assert page.evaluate(visible) == ["base", "hook", "lid", "pin"]
            # a group's box hides all it holds, at every depth, and a group with some parts hidden is half-ticked
            page.click(f"{lid} > .row input")
            assert page.evaluate(visible) == ["base"]
            page.click(f"{lid} > .row .asmhead")
            page.click("#parts .row[data-part=pin] input")
            assert page.evaluate(visible) == ["base", "pin"]
            for g in (lid, latch):
                assert page.evaluate(f'document.querySelector("{g} > .row input").indeterminate')
            page.click(f"{lid} > .row input")                   # from half-ticked: show all
            assert page.evaluate(visible) == ["base", "hook", "lid", "pin"]
            # selecting a part opens the groups that hold it, also after the list is drawn again
            page.click(f"{latch} > .row .asmhead")
            page.click(f"{lid} > .row .asmhead")
            page.click("#mode button[data-mode=base]")
            page.wait_for_function("document.getElementById('msg').hidden")
            page.click("#mode button[data-mode=head]")
            page.wait_for_function("document.getElementById('msg').hidden")
            assert not page.is_visible("#parts .row[data-part=lid]")
            page.evaluate("import('./js/selection.js').then(m => m.select('pin'))")
            page.wait_for_selector("#parts .row.sel[data-part=pin]")
            assert page.is_visible(latch)
            # a part alone has the plain list
            page.select_option("#scene", "lid")
            page.wait_for_function("document.querySelectorAll('#parts .row').length === 1 || !document.querySelector('#parts .asm')")
            assert not errors
            b.close()
    finally:
        srv.shutdown()
