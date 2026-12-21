"""Assembly configurations: CONFIGS = [...] makes build(ctx, config) run once per pose, each its own scene."""
import pytest

from vibecad import mechanical


class Mod:
    __name__ = "assembly_x"


def with_configs(configs):
    m = Mod()
    m.CONFIGS = configs
    return m


def test_no_configs():
    assert mechanical.assembly_configs(Mod()) == []


def test_configs_listed():
    assert mechanical.assembly_configs(with_configs(["closed", "open"])) == ["closed", "open"]


@pytest.mark.parametrize("bad", [["a", "a"], ["has space"], ["a@b"], [""], [1]])
def test_bad_config_names(bad):
    with pytest.raises(ValueError, match="CONFIGS"):
        mechanical.assembly_configs(with_configs(bad))


def test_scene_names():
    assert mechanical.scene_name("widget", None) == "widget"
    assert mechanical.scene_name("widget", "closed", 0) == "widget"
    assert mechanical.scene_name("widget", "open", 1) == "widget@open"


# ---- end to end: build, manifest, and the pose switch in a browser
import functools  # noqa: E402
import http.server  # noqa: E402
import json  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402

from conftest import ANSWER_SETS, git_init, launch_chromium, overlay_example, render  # noqa: E402

POSED = """from build123d import Pos

CONFIGS = ["closed", "open"]


def build(ctx, config):
    lift = {"closed": 0, "open": 40}[config]
    return {"base": ctx.part("base"), "lid": Pos(0, 0, 20 + lift) * ctx.part("lid")}
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    proj = render(tmp_path_factory.mktemp("poses") / "p", ANSWER_SETS["no-firmware"])
    overlay_example(proj)
    git_init(proj)
    (proj / "src/mechanical/assemblies/widget.py").write_text(POSED)
    r = subprocess.run([sys.executable, "./vibecad", "diff", "--base", "HEAD", "--only", "viewer"], cwd=proj, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return proj / "build/site"


def test_manifest_lists_poses(site):
    scenes = {s["name"]: s for s in json.loads((site / "manifest.json").read_text())["scenes"]}
    closed, opened = scenes["assembly-widget"], scenes["assembly-widget@open"]
    assert closed["pose"] == "closed" and opened["pose"] == "open"
    assert closed["poses"] == opened["poses"] == [{"name": "closed", "scene": "assembly-widget"}, {"name": "open", "scene": "assembly-widget@open"}]
    assert "pose_of" not in closed and opened["pose_of"] == "assembly-widget"
    assert "poses" not in scenes["lid"]
    assert (site / "models/head/assembly-widget@open.glb").exists()


def test_pose_switch_in_a_browser(site):
    pw = pytest.importorskip("playwright.sync_api")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a, **k):
            pass

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 64

    srv = Server(("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with pw.sync_playwright() as p:
            b = launch_chromium(p)
            page = b.new_page(viewport={"width": 1200, "height": 800})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{srv.server_address[1]}/index.html#scene=assembly-widget&mode=head")
            page.wait_for_selector("#parts .row[data-part=lid]", timeout=20000)
            assert [o for o in page.locator("#scene option").all_inner_texts() if "@" in o] == []   # one entry for the assembly
            assert page.locator("#poses option").all_inner_texts() == ["closed", "open"]
            page.click("#parts .row[data-part=base] input")      # hide the base, then switch pose
            page.select_option("#poses", "assembly-widget@open")
            page.wait_for_function("location.hash.includes('assembly-widget@open')")
            page.wait_for_function("document.getElementById('poses').value === 'assembly-widget@open'")
            page.wait_for_function("document.getElementById('msg').hidden")
            hidden = page.evaluate("(() => { const s = new Set(); window.__viewer.group.traverse(o => { if (o.isMesh && !o.visible) s.add(o.userData.node); }); return [...s]; })()")
            assert hidden == ["base"]                           # the view carried over to the other pose
            assert not errors
            b.close()
    finally:
        srv.shutdown()
