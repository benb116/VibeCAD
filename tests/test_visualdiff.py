"""Visual diff (./vibecad diff) and the static viewer (./vibecad viewer), on the rendered example."""
import functools
import http.server
import json
import math
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from conftest import ANSWER_SETS, git_init, launch_chromium, overlay_example, render

BUILD = [sys.executable, "./vibecad"]


def sh(cwd, *args):
    return subprocess.run([*BUILD, *args], cwd=cwd, capture_output=True, text=True)


def commit(proj, msg="change"):
    subprocess.run(["git", "add", "-A"], cwd=proj, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg], cwd=proj, check=True)


@pytest.fixture()
def proj(tmp_path):
    dst = render(tmp_path / "p", {**ANSWER_SETS["board"], "firmware_toolchain": "none"})
    overlay_example(dst)
    from build123d import Box, Pos, export_step

    (dst / "src" / "electrical" / "generated").mkdir(parents=True, exist_ok=True)
    export_step(Pos(120, -115, 0.8) * Box(40, 30, 1.6), str(dst / "src" / "electrical" / "generated" / "board.step"))
    git_init(dst)
    return dst


def change_geometry(proj):
    f = proj / "src/system.toml"
    f.write_text(f.read_text().replace("wall_mm = 2.0", "wall_mm = 2.5").replace("cavity_height_mm = 12.0", "cavity_height_mm = 14.0"))


def test_diff_of_a_geometry_change(proj):
    change_geometry(proj)
    r = sh(proj, "diff", "--base", "HEAD", "--out", "build/site", "--url-base", "https://x.test/pr/7/")
    assert r.returncode == 0, r.stdout + r.stderr
    site = proj / "build/site"
    images = sorted(site.glob("diff-*.png"))
    assert 1 <= len(images) <= 3 and all(i.stat().st_size > 5000 for i in images)
    md = (site / "summary.md").read_text()
    assert "![" in md and "https://x.test/pr/7/diff-1.png" in md
    assert "| `enclosure.wall_mm` | `2.0` | `2.5` |" in md
    assert "| base | modified |" in md and "| lid | modified |" in md
    # large sections are collapsed, with counts in the summary lines
    assert md.count("<details>") == md.count("</details>") >= 3
    assert "<summary>Pictures (" in md and "<summary>Parameters (" in md and "<summary>Parts (" in md
    assert md.index("<details><summary>Pictures") < md.index("![")
    assert "(https://x.test/pr/7/index.html#scene=" in md
    data = json.loads((site / "diff.json").read_text())
    base = next(s for s in data["scenes"] if s["name"] == "base")
    node = base["nodes"][0]
    assert node["added_mm3"] > 100 and node["removed_mm3"] > 10
    # the base worktree is cleaned up and the checkout is untouched
    assert not (proj / "build/diff-base").exists()
    assert subprocess.run(["git", "worktree", "list"], cwd=proj, capture_output=True, text=True).stdout.count("\n") == 1


def test_diff_between_two_commits_ignores_the_working_tree(proj):
    change_geometry(proj)
    commit(proj, "thicker wall")
    toml = proj / "src/system.toml"
    toml.write_text(toml.read_text().replace("wall_mm = 2.5", "wall_mm = 3.0"))  # not committed
    r = sh(proj, "diff", "--base", "HEAD~1", "--head", "HEAD")
    assert r.returncode == 0, r.stdout + r.stderr
    site = proj / "build/site"
    assert "| `enclosure.wall_mm` | `2.0` | `2.5` |" in (site / "summary.md").read_text()
    assert (site / "models/base/base.glb").exists() and (site / "models/diff/base.glb").exists()
    assert "wall_mm = 3.0" in toml.read_text()
    assert not (proj / "build/diff-head").exists()
    assert subprocess.run(["git", "worktree", "list"], cwd=proj, capture_output=True, text=True).stdout.count("\n") == 1


def test_no_change_means_no_images(proj):
    r = sh(proj, "diff", "--base", "HEAD")
    assert r.returncode == 0, r.stdout + r.stderr
    site = proj / "build/site"
    assert not list(site.glob("diff-*.png"))
    assert "No visible change" in (site / "summary.md").read_text()


def test_images_are_capped_and_cover_each_domain(proj):
    import pymupdf as fitz
    import numpy as np
    from PIL import Image

    img = proj / "src/electrical/generated"
    img.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.full((200, 200, 3), 90, dtype=np.uint8)).save(img / "board_top.png")
    doc = fitz.open()
    doc.new_page(width=300, height=200).insert_text((20, 40), "R1 10k", fontsize=18)
    doc.save(proj / "src/electrical/generated/schematic.pdf")
    (proj / "src/electrical/generated/bom.csv").write_text("Refs,Value,Footprint,Qty,MPN\nR1,10k,0603,1,RC0603\n")
    commit(proj, "generated files")
    change_geometry(proj)
    Image.fromarray(np.full((200, 200, 3), 90, dtype=np.uint8)).save(img / "board_top.png")
    a = np.full((200, 200, 3), 90, dtype=np.uint8)
    a[40:120, 60:140] = (30, 160, 60)
    Image.fromarray(a).save(img / "board_top.png")
    doc = fitz.open()
    p = doc.new_page(width=300, height=200)
    p.insert_text((20, 40), "R1 22k", fontsize=18)
    p.insert_text((20, 100), "R2 1k", fontsize=18)
    doc.save(proj / "src/electrical/generated/schematic.pdf")
    (proj / "src/electrical/generated/bom.csv").write_text(
        "Refs,Value,Footprint,Qty,MPN\nR1,22k,0603,1,RC0603-22\nR2,1k,0603,1,RC0603-1\n")
    r = sh(proj, "diff", "--base", "HEAD")
    assert r.returncode == 0, r.stdout + r.stderr
    data = json.loads((proj / "build/site/diff.json").read_text())
    kinds = [i["kind"] for i in data["images"]]
    assert len(kinds) == 3
    assert {"mechanical", "board", "schematic"} <= set(kinds)
    assert len(data["bom"]) >= 2
    md = (proj / "build/site/summary.md").read_text()
    assert "<summary>BOM (" in md and "22k" in md


def test_serve_needs_a_built_viewer(proj):
    r = sh(proj, "serve", "nothing-here", "--port", "0")
    assert r.returncode == 2 and "no viewer" in r.stderr


def test_viewer_site(proj):
    r = sh(proj, "viewer", "--out", "build/site")
    assert r.returncode == 0, r.stdout + r.stderr
    site = proj / "build/site"
    manifest = json.loads((site / "manifest.json").read_text())
    names = {s["name"] for s in manifest["scenes"]}
    assert {"base", "lid", "assembly-widget"} <= names
    for n in names:
        assert (site / "models/head" / f"{n}.glb").stat().st_size > 500
    assert (site / "index.html").exists() and (site / "vendor/three.module.min.js").exists()
    assert (site / "viewer.css").exists() and (site / "js/main.js").exists()
    assert (site / "vendor/kicanvas.js").exists()
    assert len(manifest["build"]) == 10  # cache-busts model URLs; changes with the geometry
    assert manifest["electrical"]["board"].endswith(".kicad_pcb")
    assert manifest["electrical"]["schematic"][0].endswith(".kicad_sch")
    assert (site / manifest["electrical"]["board"]).exists()
    asm = next(s for s in manifest["scenes"] if s["name"] == "assembly-widget")
    assert asm["nodes"] == ["base", "board", "lid"]


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 64  # the page asks for all its scripts at once


def test_viewer_without_mechanical_models(tmp_path):
    from vibecad.review import viewer

    pw = pytest.importorskip("playwright.sync_api")
    site = tmp_path / "site"
    shutil.copytree(viewer.ASSETS, site)
    (site / "manifest.json").write_text(json.dumps({"base": None, "scenes": [], "electrical": {}}))
    srv = Server(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with pw.sync_playwright() as p:
            b = launch_chromium(p)
            page = b.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{srv.server_address[1]}/index.html")
            page.wait_for_function("!!window.__viewer", timeout=20000)
            page.click("#mode button[data-mode=base]")
            assert not errors
            assert "No mechanical models" in page.inner_text("#msg") and page.url.endswith("#tab=3d")
            b.close()
    finally:
        srv.shutdown()


@pytest.fixture()
def served(proj):
    change_geometry(proj)
    r = sh(proj, "diff", "--base", "HEAD")
    assert r.returncode == 0, r.stdout + r.stderr
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a, **k):
            pass

    handler = functools.partial(Quiet, directory=str(proj / "build/site"))
    srv = Server(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/index.html"
    srv.shutdown()


def test_viewer_draws_only_when_something_changes(served):
    """An idle viewer must not draw (it drained the battery), and everything that changes the picture must."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = launch_chromium(p)
        page = b.new_page(viewport={"width": 800, "height": 500})
        page.goto(served + "#scene=assembly-widget&mode=head")
        page.wait_for_function("window.__viewer && window.__viewer.group.children.length === 1", timeout=20000)
        frames = "window.__viewer.frames"

        def settle():
            """Wait until no frame is drawn for half a second; fails if the viewer never stops. The limit is in frames,
            not seconds: a pan glides for about 130 frames, which takes many seconds with slow software rendering."""
            n = start = page.evaluate(frames)
            while n - start < 400:
                page.wait_for_timeout(500)
                n, last = page.evaluate(frames), n
                if n == last:
                    return n
            raise AssertionError("the idle viewer keeps drawing")

        def redraws(act):
            """`act` changes what the canvas shows, without any other event to bring the change on screen."""
            n, old = settle(), page.locator("#c").screenshot()
            act()
            assert settle() > n
            assert page.locator("#c").screenshot() != old

        c = page.locator("#c").bounding_box()
        cx, cy = c["x"] + c["width"] / 2, c["y"] + c["height"] / 2

        def drag(button):
            page.mouse.move(cx, cy)
            page.mouse.down(button=button)
            page.mouse.move(cx + 80, cy + 40, steps=4)
            page.mouse.up(button=button)

        assert settle() > 0
        redraws(lambda: drag("left"))                           # rotate
        redraws(lambda: drag("right"))                          # pan, with damping
        redraws(lambda: page.mouse.wheel(0, -300))
        redraws(lambda: page.keyboard.press("ArrowLeft"))
        redraws(lambda: page.evaluate("window.__viewCube.viewFrom(window.__viewer.camera.up.clone().set(0, 0, 1))"))   # animated
        assert page.evaluate("window.__viewer.camera.position.clone().sub(window.__viewer.controls.target).normalize().z") == pytest.approx(1, abs=1e-3)
        redraws(lambda: page.click("#reset"))
        redraws(lambda: page.click("#edges"))
        redraws(lambda: page.click("#axis button[data-axis=x]"))
        redraws(lambda: page.click("button[data-mode=diff]"))    # loads another model
        redraws(lambda: page.set_viewport_size({"width": 700, "height": 450}))
        redraws(lambda: page.evaluate("window.__viewer.group.visible = false; window.__viewer.redraw()"))   # scripting
        b.close()


def test_viewer_in_a_browser(served):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = launch_chromium(p)
        page = b.new_page(viewport={"width": 1200, "height": 800})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(served + "#scene=assembly-widget&mode=diff")
        page.wait_for_function("window.__viewer && window.__viewer.group.children.length === 1", timeout=20000)
        page.wait_for_timeout(1000)
        assert "assembly-widget" in page.inner_text("#changes") or "board" in page.inner_text("#changes")
        # the canvas shows something: not one flat colour
        shot = page.locator("#c").screenshot()
        from PIL import Image
        import io

        colours = Image.open(io.BytesIO(shot)).convert("RGB").getcolors(maxcolors=100000)
        assert len(colours) > 20
        # after / before switch, section and measure work
        page.click("button[data-mode=base]")
        page.wait_for_function("window.__viewer.group.children.length === 1")
        assert page.evaluate("window.__viewer.caps.visible") is False
        assert page.evaluate("window.__viewer.camera.isPerspectiveCamera")
        page.click('#proj button[data-proj="parallel"]')
        assert page.evaluate("window.__viewer.camera.isOrthographicCamera")
        page.reload()                                           # the choice is remembered
        page.wait_for_function("window.__viewer && window.__viewer.group.children.length === 1", timeout=20000)
        assert page.evaluate("window.__viewer.camera.isOrthographicCamera")
        page.click('#proj button[data-proj="perspective"]')
        assert page.evaluate("window.__viewer.camera.isPerspectiveCamera")
        # switching version keeps the view; Reset view still refits
        page.evaluate("window.__viewer.camera.position.set(11, 22, 333)")
        for m in ("head", "diff", "base"):
            page.click(f"button[data-mode={m}]")
            page.wait_for_function("document.getElementById('msg').hidden")
            assert abs(page.evaluate("window.__viewer.camera.position.z") - 333) < 1
        page.click("#reset")
        assert abs(page.evaluate("window.__viewer.camera.position.z") - 333) > 1
        # rotation has no poles: dragging half the view's height tumbles past the top, Alt-drag rolls
        c = page.locator("#c").bounding_box()
        cx, cy = c["x"] + c["width"] / 2, c["y"] + c["height"] / 2
        up = "window.__viewer.camera.up.toArray()"

        def drag(x0, y0, x1, y1):
            page.mouse.move(x0, y0)
            page.mouse.down()
            page.mouse.move(x1, y1, steps=10)
            page.mouse.up()

        drag(cx, cy - c["height"] / 4, cx, cy + c["height"] / 4)
        assert page.evaluate(up)[2] < -0.5                      # upside down
        page.click("#reset")
        assert page.evaluate(up) == [0, 0, 1]
        before = page.evaluate("window.__viewer.camera.position.toArray()")
        page.keyboard.down("Alt")
        drag(cx + 100, cy, cx, cy - 100)
        page.keyboard.up("Alt")
        assert abs(page.evaluate(up)[2]) < 0.9                  # rolled, from the same viewpoint
        assert page.evaluate("window.__viewer.camera.position.toArray()") == pytest.approx(before)
        page.click("#reset")
        # orbiting turns about the model point under the pointer, so the target moves; over empty space it stays put
        target = "window.__viewer.controls.target.toArray()"
        home = page.evaluate(target)
        drag(c["x"] + 5, c["y"] + 5, c["x"] + 65, c["y"] + 5)
        assert page.evaluate(target) == pytest.approx(home)
        page.click("#reset")
        drag(cx, cy, cx + 60, cy)
        assert page.evaluate(target) != pytest.approx(home)
        page.click("#reset")
        # the view cube turns the view to a face, edge or corner, animated, Z up (Top: Y up), and follows the camera
        cube = page.locator("#cube").bounding_box()

        def click_cube(x, y, z):
            px, py = page.evaluate(f"window.__viewCube.screenOf({{x: {x}, y: {y}, z: {z}}})")
            page.mouse.click(cube["x"] + px, cube["y"] + py)
            page.wait_for_function("!window.__viewCube.busy")

        page.click("#reset")
        click_cube(0, -1, 0)                                    # Front: looking along +Y from -Y, X to the right
        d = page.evaluate("(() => { const c = window.__viewer.camera; return [c.position.clone().sub(window.__viewer.controls.target).normalize().toArray(), c.up.toArray()] })()")
        assert d[0] == pytest.approx([0, -1, 0], abs=1e-3) and d[1] == pytest.approx([0, 0, 1], abs=1e-3)
        click_cube(1, -1, 1)                                    # a corner first: the Top face is edge-on from Front
        click_cube(0, 0, 1)                                     # Top: Y up the screen
        d = page.evaluate("(() => { const c = window.__viewer.camera; return [c.position.clone().sub(window.__viewer.controls.target).normalize().toArray(), c.up.toArray()] })()")
        assert d[0] == pytest.approx([0, 0, 1], abs=1e-3) and d[1] == pytest.approx([0, 1, 0], abs=1e-3)
        click_cube(1, 1, 1)                                     # a corner: isometric
        d = page.evaluate("(() => { const c = window.__viewer.camera; return [c.position.clone().sub(window.__viewer.controls.target).normalize().toArray(), c.up.toArray()] })()")
        assert d[0] == pytest.approx([0.577, 0.577, 0.577], abs=1e-2) and d[1][2] > 0.5
        click_cube(1, 1, 0)                                     # an edge
        d = page.evaluate("(() => { const c = window.__viewer.camera; return [c.position.clone().sub(window.__viewer.controls.target).normalize().toArray(), c.up.toArray()] })()")
        assert d[0] == pytest.approx([0.707, 0.707, 0], abs=1e-2) and d[1] == pytest.approx([0, 0, 1], abs=1e-2)
        page.click('#proj button[data-proj="parallel"]')        # works in the parallel view too
        click_cube(1, 0, 0)
        assert page.evaluate("window.__viewer.camera.position.clone().sub(window.__viewer.controls.target).normalize().toArray()") == pytest.approx([1, 0, 0], abs=1e-3)
        page.click('#proj button[data-proj="perspective"]')
        page.click("#reset")
        # arrow keys orbit in 15 degree steps, the same way as a drag in that direction
        seen = "(() => { const c = window.__viewer.camera; return c.position.clone().sub(window.__viewer.controls.target).normalize().toArray() })()"
        near, far = math.cos(math.radians(15)), math.sin(math.radians(15))
        for key, want in (("ArrowLeft", [far, -near, 0]), ("ArrowRight", [-far, -near, 0]),
                          ("ArrowUp", [0, -near, -far]), ("ArrowDown", [0, -near, far])):
            click_cube(0, -1, 0)
            page.keyboard.press(key)
            assert page.evaluate(seen) == pytest.approx(want, abs=1e-3), key
        click_cube(0, -1, 0)
        page.focus("#scene")                                    # a focused field keeps its arrow keys
        page.keyboard.press("ArrowLeft")
        assert page.evaluate(seen) == pytest.approx([0, -1, 0], abs=1e-3)
        corner = page.locator("#c").bounding_box()
        page.mouse.click(corner["x"] + 5, corner["y"] + 5)
        page.keyboard.press("ArrowLeft")                        # a click on the model takes the keys back
        assert page.evaluate(seen) == pytest.approx([far, -near, 0], abs=1e-3)
        page.click("#reset")
        # edges are drawn on request, one set per mesh
        assert page.evaluate("window.__viewer.edges.children.length") == 0
        page.check("#edges")
        assert page.evaluate("window.__viewer.edges.children.length") > 0
        page.click("button[data-axis=y]")
        # a cut has a filled face for each part, and a hidden part takes its face with it
        parts = page.locator("#parts input").count()
        assert page.evaluate("window.__viewer.caps.visible && window.__viewer.caps.children.length") == parts
        shown = "window.__viewer.caps.children.filter(c => c.visible).length"
        page.click("#parts input >> nth=0")
        assert page.evaluate(shown) == parts - 1
        page.click("#parts input >> nth=0")
        assert page.evaluate(shown) == parts
        # selecting works from the list and from the model, and both show in the list
        picked = "[...document.querySelectorAll('#parts .row.sel')].map(r => r.dataset.part)"
        first = page.locator("#parts .row").first.get_attribute("data-part")
        page.click("#parts .pname >> nth=0")
        assert page.evaluate(picked) == [first]
        page.keyboard.press("Escape")
        assert page.evaluate(picked) == []
        box = page.locator("#c").bounding_box()
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        assert len(page.evaluate(picked)) == 1
        page.mouse.click(box["x"] + 5, box["y"] + 5)
        assert page.evaluate(picked) == []
        page.click("#measure")
        page.click("#parts input >> nth=0")
        page.click("#parts input >> nth=0")
        page.mouse.click(750, 400)
        page.mouse.click(790, 430)
        page.wait_for_selector("#hud", state="visible", timeout=5000)
        assert " mm" in page.inner_text("#hud")
        # Board and Schematic tabs render through the vendored KiCanvas, with no third-party requests
        external = []
        page.on("request", lambda r: external.append(r.url) if not r.url.startswith(served.rsplit("/", 1)[0]) and not r.url.startswith(("data:", "blob:")) else None)
        for tab in ("board", "schematic"):
            page.click(f"#tabs button[data-tab={tab}]")
            page.wait_for_selector("kicanvas-embed", timeout=10000)
            page.wait_for_function("(() => { const e = document.querySelector('kicanvas-embed'); return e && e.shadowRoot && e.shadowRoot.querySelector('kc-board-app, kc-schematic-app, canvas') })()", timeout=20000)
        assert external == []
        # KiCanvas requests its own template placeholder ("$$:0:$$") as an image before filling it in: harmless
        assert [e for e in errors if "404" not in e] == []
        assert not [e for e in errors if "404" in e][2:]
        b.close()


# ---------------------------------------------------------------- picked views, walkthrough, named features

def write_review(proj, text):
    (proj / ".github").mkdir(exist_ok=True)
    (proj / ".github/review.toml").write_text(text)


def test_review_views_and_walkthrough_replace_the_automatic_pick(proj):
    change_geometry(proj)
    write_review(proj, '''walkthrough = """
Walls are thicker (D2). Look at the base first.
"""

[[view]]
scene = "base"
view = "iso-back"
caption = "Thicker walls seen from behind"

[[view]]
scene = "lid"
caption = "The lid grew to match"

[[view]]
scene = "nonexistent"
caption = "x"
''')
    r = sh(proj, "diff", "--base", "HEAD", "--out", "build/site")
    assert r.returncode == 0, r.stdout + r.stderr
    data = json.loads((proj / "build/site/diff.json").read_text())
    assert data["picked_views"] and data["walkthrough"].startswith("Walls are thicker")
    assert [(i["title"], i["view"]) for i in data["images"]][0] == ("base", "iso-back")
    assert [i["caption"] for i in data["images"]] == ["Thicker walls seen from behind", "The lid grew to match"]
    md = (proj / "build/site/summary.md").read_text()
    assert md.index("What changed and why") < md.index("diff-1.png")
    assert "Walls are thicker (D2)" in md and "no part or assembly of that name changed" in md and "Thicker walls seen from behind" in md


def test_review_file_is_ignored_unless_the_pr_changed_it(proj):
    write_review(proj, 'walkthrough = "old story"\n[[view]]\nscene = "lid"\ncaption = "old"\n')
    commit(proj, "review of an earlier PR")
    change_geometry(proj)
    r = sh(proj, "diff", "--base", "HEAD", "--out", "build/site")
    assert r.returncode == 0, r.stdout + r.stderr
    data = json.loads((proj / "build/site/diff.json").read_text())
    assert not data["picked_views"] and data["walkthrough"] == ""
    assert "old story" not in (proj / "build/site/summary.md").read_text()


def test_bad_review_file_falls_back_and_says_so(proj):
    change_geometry(proj)
    write_review(proj, '[[view]]\nsceen = "typo"\n')
    r = sh(proj, "diff", "--base", "HEAD", "--out", "build/site")
    assert r.returncode == 0, r.stdout + r.stderr
    md = (proj / "build/site/summary.md").read_text()
    assert "using the automatic views" in md and "diff-1.png" in md
    assert sh(proj, "check", "review").returncode == 0  # a warning, never a failure
    write_review(proj, '[[view]]\nscene = "lid"\nview = "sideways"\n')
    assert "sideways" in sh(proj, "check", "review").stdout


def test_features_lint(proj):
    assert sh(proj, "check", "features").stdout.strip() == ""
    lid = proj / "src/mechanical/parts/lid.py"
    t = lid.read_text()
    lid.write_text(t.replace("Features: lid.plate.", "Features: lid.plate, lid.snap_rib."))
    out = sh(proj, "check", "features").stdout
    assert "the note names lid.snap_rib but features() does not return it" in out
    lid.write_text(t.replace('return {"lid.plate": build()}', 'return {"lid.plate": build(), "lid.vent": build()}'))
    assert "features() returns lid.vent but the note" in sh(proj, "check", "features").stdout
    lid.write_text(t.replace("\n\ndef features():\n    return {\"lid.plate\": build()}\n", "\n"))
    assert "has no features()" in sh(proj, "check", "features").stdout
    lid.write_text('import params\nfrom build123d import Box\n\ndef build():\n    return Box(1, 1, 1)\n')
    assert "no design-intent note" in sh(proj, "check", "features").stdout


def test_viewer_manifest_has_features_and_diff_names_the_ones_touched(proj):
    change_geometry(proj)
    r = sh(proj, "diff", "--base", "HEAD", "--out", "build/site")
    assert r.returncode == 0, r.stdout + r.stderr
    site = proj / "build/site"
    manifest = json.loads((site / "manifest.json").read_text())
    base = next(s for s in manifest["scenes"] if s["name"] == "base")
    assert [f["name"] for f in base["features"]] == ["base.standoff", "base.cavity"]
    assert (site / "models/head/base.features.glb").stat().st_size > 500
    assert any(f["touched"] for f in base["features"])  # the cavity grew
    md = (site / "summary.md").read_text()
    assert "Named features touched" in md and "`base.cavity`" in md
    assert "mode=diff&feature=" in md and "mode=changes" not in md


def test_feature_highlight_in_a_browser(served):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = launch_chromium(p)
        page = b.new_page(viewport={"width": 1200, "height": 800})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(served + "#scene=base&mode=head")
        page.wait_for_function("window.__viewer && window.__viewer.group.children.length === 1", timeout=20000)
        assert page.is_visible("#featuresec")
        names = page.eval_on_selector_all("#features button", "bs => bs.map(b => b.dataset.feature)")
        assert names == ["base.standoff", "base.cavity"]
        assert page.inner_text("button[data-feature='base.cavity']").endswith("changed")
        assert page.evaluate("window.__viewer.overlay.children.length") == 0
        page.click("button[data-feature='base.standoff']")
        page.wait_for_function("window.__viewer.overlay.children.length === 1", timeout=10000)
        # the other feature's meshes are hidden, the part is faded behind it, and the choice is in the link
        shown = page.evaluate("(() => { let n = 0; window.__viewer.overlay.traverse(o => { if (o.isMesh && o.visible) n++; }); return n; })()")
        assert shown >= 4  # four standoffs
        assert page.evaluate("(() => { let o = 1; window.__viewer.group.traverse(m => { if (m.isMesh) o = Math.min(o, m.material.opacity); }); return o; })()") < 0.5
        assert "feature=base.standoff" in page.url
        page.click("button[data-feature='base.standoff']")
        page.wait_for_function("window.__viewer.overlay.children.length === 0")
        # a link opens with the feature already highlighted
        page.goto(served + "#scene=base&mode=diff&feature=base.cavity")
        page.reload()
        page.wait_for_function("window.__viewer.overlay.children.length === 1", timeout=20000)
        assert [e for e in errors if "404" not in e] == []
        b.close()


def test_diff_only_writes_the_sets_asked_for(proj):
    change_geometry(proj)
    site = proj / "build/site"
    r = sh(proj, "diff", "--base", "HEAD", "--only", "viewer")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (site / "manifest.json").exists() and (site / "models/diff/base.glb").exists()
    assert not list(site.glob("diff*")) and not (site / "summary.md").exists()
    r = sh(proj, "diff", "--base", "HEAD", "--only", "report,images", "--out", "build/r")
    assert r.returncode == 0, r.stdout + r.stderr
    assert list((proj / "build/r").glob("diff-*.png")) and "![" in (proj / "build/r/summary.md").read_text()
    assert not (proj / "build/r/manifest.json").exists()
    r = sh(proj, "diff", "--base", "HEAD", "--only", "pictures")
    assert r.returncode == 2 and "unknown set pictures" in r.stderr


def test_watch_rebuilds_and_the_page_follows(proj):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    log = (proj.parent / "watch.log").open("w")
    w = subprocess.Popen([*BUILD, "watch", "--port", str(port)], cwd=proj, stdout=log, stderr=subprocess.STDOUT)
    site = proj / "build/watch/site"

    def built_after(last):
        end = time.time() + 180
        while time.time() < end:
            assert w.poll() is None, (proj.parent / "watch.log").read_text()
            try:
                state = json.loads((site / "build.json").read_text())
                if state["id"] > last and not state["building"] and not state["message"] and (site / "manifest.json").exists():
                    return state["id"]
            except (OSError, ValueError):
                pass
            time.sleep(0.5)
        raise AssertionError((proj.parent / "watch.log").read_text())

    try:
        first = built_after(0)
        assert json.loads((site / "manifest.json").read_text())["watch"] == first
        pw = pytest.importorskip("playwright.sync_api")
        with pw.sync_playwright() as p:
            b = launch_chromium(p)
            page = b.new_page(viewport={"width": 1200, "height": 800})
            page.goto(f"http://127.0.0.1:{port}/index.html#scene=assembly-widget&mode=head")
            page.wait_for_function("window.__viewer && window.__viewer.group.children.length === 1", timeout=30000)
            page.click("button[data-axis=y]")
            page.click("#parts .pname >> nth=0")
            page.evaluate("window.__viewer.camera.position.set(11, 22, 333); window.__old = true")
            page.wait_for_timeout(2000)  # the page notes the current build
            change_geometry(proj)
            built_after(first)
            page.wait_for_function("!window.__old && window.__viewer && window.__viewer.caps.visible", timeout=30000)
            assert page.locator("#parts .row.sel").count() == 1
            assert abs(page.evaluate("window.__viewer.camera.position.z") - 333) < 1
            # with auto-update off a change only waits; Rebuild builds it and the page follows
            second = json.loads((site / "build.json").read_text())["id"]
            assert page.locator("#rebuild").is_hidden()
            page.click("#auto")
            page.wait_for_selector("#rebuild", state="visible")
            toml = proj / "src/system.toml"
            toml.write_text(toml.read_text().replace("wall_mm = 2.5", "wall_mm = 3.0"))
            page.wait_for_function("document.querySelector('#watchstate').textContent === 'Changes not built yet'", timeout=15000)
            page.wait_for_timeout(4000)
            assert json.loads((site / "build.json").read_text())["id"] == second
            page.evaluate("window.__old = true")
            page.click("#rebuild")
            built_after(second)
            page.wait_for_function("!window.__old && window.__viewer && window.__viewer.group.children.length === 1", timeout=30000)
            page.wait_for_selector("#rebuild", state="visible")  # the switch stays off across the reload
            b.close()
    finally:
        w.terminate()
        w.wait(timeout=30)


def test_watch_reports_progress_from_the_build_output(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "template/project/.vibecad"))
    from vibecad.review import watch

    site = tmp_path / "site"
    site.mkdir()
    state = watch.State(site)
    code = "print('diff: [2/6] Building the mechanical parts'); print('mechanical: lid built')"
    rc, out = watch.run_reporting([sys.executable, "-c", code], tmp_path, state)
    assert rc == 0 and "lid built" in out
    saved = json.loads((site / "build.json").read_text())
    assert (saved["step"], saved["steps"], saved["label"]) == (2, 6, "Building the mechanical parts")
    assert saved["log"][-1] == "mechanical: lid built"
    assert "build.json" in watch.PLACEHOLDER and "s.label" in watch.PLACEHOLDER


def test_watch_stops_cleanly_on_ctrl_c(proj):
    import signal
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    w = subprocess.Popen([*BUILD, "watch", "--port", str(port)], cwd=proj, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    site = proj / "build/watch/site"
    end = time.time() + 60
    while time.time() < end and not (site / "build.json").exists():
        time.sleep(0.2)
    time.sleep(2)  # mid-build
    w.send_signal(signal.SIGINT)
    out, _ = w.communicate(timeout=20)
    assert w.returncode == 0 and "Traceback" not in out, out


def test_the_base_build_is_cached_by_commit(proj):
    change_geometry(proj)
    for _ in range(2):
        r = sh(proj, "diff", "--base", "HEAD")
        assert r.returncode == 0, r.stdout + r.stderr
        md = (proj / "build/site/summary.md").read_text()
        assert "| base | modified |" in md and "| lid | modified |" in md
    cached = list((proj / "build/.cache/diff-base").glob("*/ok"))
    assert len(cached) == 1
    commit(proj)  # a new base commit gets its own build, and now nothing differs
    r = sh(proj, "diff", "--base", "HEAD")
    assert "No visible change" in (proj / "build/site/summary.md").read_text()
    assert len(list((proj / "build/.cache/diff-base").glob("*/ok"))) == 2


def test_board_change_gets_a_before_side_and_a_semantic_list_in_the_viewer(proj):
    pcb = proj / "src/electrical/widget.kicad_pcb"
    assert pcb.exists()
    pcb.write_text(pcb.read_text().replace("(at 103.5 103.5)", "(at 104.5 103.5)", 1))
    r = sh(proj, "diff", "--base", "HEAD")
    assert r.returncode == 0, r.stdout + r.stderr
    site = proj / "build/site"
    md = (site / "summary.md").read_text()
    assert "<summary>Board and schematic (1 changed)" in md and "H1 moved 1.00 mm" in md
    el = json.loads((site / "manifest.json").read_text())["electrical"]
    assert el["base"]["board"] == "electrical/base/widget.kicad_pcb" and (site / el["base"]["board"]).exists()
    assert el["diff"]["changes"][0]["ref"] == "H1"
    assert json.loads((site / "diff.json").read_text())["electrical"][0]["kind"] == "moved"


def test_board_tab_before_after_and_changes_in_a_browser(proj):
    pw = pytest.importorskip("playwright.sync_api")
    pcb = proj / "src/electrical/widget.kicad_pcb"
    pcb.write_text(pcb.read_text().replace("(at 103.5 103.5)", "(at 104.5 103.5)", 1))
    assert sh(proj, "diff", "--base", "HEAD").returncode == 0

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a, **k):
            pass

    srv = Server(("127.0.0.1", 0), functools.partial(Quiet, directory=str(proj / "build/site")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with pw.sync_playwright() as p:
            b = launch_chromium(p)
            page = b.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{srv.server_address[1]}/index.html#tab=board")
            page.wait_for_selector("#elist .ech")
            assert "H1 moved 1.00 mm" in page.inner_text("#elist") and "emode=diff" in page.url
            for mode, src in (("head", "electrical/widget.kicad_pcb"), ("base", "electrical/base/widget.kicad_pcb")):
                page.click(f"#emode button[data-emode={mode}]")
                assert page.get_attribute("kicanvas-source", "src") == src and f"emode={mode}" in page.url or mode == "head"
            assert not errors
            b.close()
    finally:
        srv.shutdown()


def test_uncommitted_kicad_edits_are_rendered_live_for_the_changes_image(proj, monkeypatch, tmp_path):
    """`vibecad watch` builds from the working tree: the committed renders lag, so the pixel diff renders them."""
    sys.path.insert(0, str(proj / ".vibecad"))
    from vibecad.electrical import build as electrical
    from vibecad.review import visualdiff

    fake = tmp_path / "kicad-cli"
    fake.write_text('#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -o ] && out=$2; shift; done\nprintf x > "$out"\n')
    fake.chmod(0o755)
    monkeypatch.setattr(electrical, "kicad_cli", lambda: [str(fake)])
    monkeypatch.setattr(electrical, "project_files", lambda root: (root / "a.kicad_sch", root / "a.kicad_pcb"))
    assert visualdiff.live_renders(proj) is None                      # committed: the committed renders are right
    pcb = proj / "src/electrical/widget.kicad_pcb"
    pcb.write_text(pcb.read_text().replace("(at 103.5 103.5)", "(at 104.5 103.5)", 1))
    assert visualdiff.live_renders(proj) == (b"x", b"x")              # uncommitted: rendered now
    monkeypatch.setattr(electrical, "kicad_cli", lambda: ["/nonexistent/kicad-cli"])
    logged = []
    assert visualdiff.live_renders(proj, log=logged.append) is None and "could not render" in logged[0]
