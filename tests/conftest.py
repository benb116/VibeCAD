import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TOOLS = REPO / "template" / "project" / ".vibecad"
sys.path.insert(0, str(TOOLS))

ANSWER_SETS = {
    "defaults": {"project_name": "Widget"},
    "pcbway-mouser-none": {
        "project_name": "Widget",
        "add_board": "pcbway",
        "distributors": ["mouser"],
        "print_service": "jlc3dp",
        "firmware_toolchain": "none",
    },
    "no-firmware": {"project_name": "Widget", "firmware_toolchain": "none"},
    # "add_board" is not a copier answer: render() runs `./vibecad add-board` (with that house, or the default for True) afterwards
    "board": {"project_name": "Widget", "add_board": True},
    "oshpark-avr": {
        "project_name": "Widget",
        "add_board": "oshpark",
        "distributors": ["digikey", "mouser", "lcsc"],
        "print_service": "craftcloud",
        "firmware_toolchain": "avr-gcc",
    },
}


def launch_chromium(p):
    """Headless Chromium for the viewer tests: CHROMIUM_PATH, else Playwright's own download.
    Without a browser the test is skipped, except in CI, where that would hide a broken setup."""
    try:
        return p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None,
                                 args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    except Exception as ex:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"no chromium: {ex}")


_RENDERED: dict[str, Path] = {}


def render(dst: Path, data: dict) -> Path:
    """Render the template into dst. A copier run costs about a second, and most tests render the same answers,
    so each distinct set is rendered once per test process and later calls copy that pristine tree.
    The environment is part of the key because the copier tasks run `./vibecad agents` in it."""
    import json
    import tempfile

    from copier import run_copy

    data = dict(data)
    add_board = data.pop("add_board", False)
    key = json.dumps(add_board) + json.dumps([data, os.environ.get("PYTHONPATH"), os.environ.get("VIBECAD_NO_VENV")], sort_keys=True, default=str)
    if key not in _RENDERED:
        pristine = Path(tempfile.mkdtemp(prefix="vibecad-render-")) / "p"
        run_copy(str(REPO), str(pristine), data=data, defaults=True, unsafe=True,
                 vcs_ref="HEAD", quiet=True)
        # the real manifest is generated into the tagged release commit only (.github/workflows/release.yml)
        from vibecad.checks import templatecheck
        templatecheck.write(pristine / ".vibecad")
        if add_board:
            cmd = [sys.executable, "./vibecad", "add-board"] + (["--house", add_board] if isinstance(add_board, str) else [])
            subprocess.run(cmd, cwd=pristine, check=True, capture_output=True)
        _RENDERED[key] = pristine
    shutil.copytree(_RENDERED[key], dst, symlinks=True, dirs_exist_ok=True)
    return dst


@pytest.fixture(scope="session", autouse=True)
def _drop_rendered_cache():
    yield
    for p in _RENDERED.values():
        shutil.rmtree(p.parent, ignore_errors=True)


def overlay_example(dst: Path) -> None:
    src = REPO / "examples" / "widget"
    for f in src.rglob("*"):
        if f.is_file() and f.name != "README.md":
            t = dst / f.relative_to(src)
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, t)


def git_init(dst: Path) -> None:
    for c in (["init", "-q", "-b", "main"], ["add", "-A"],
              ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init"]):
        subprocess.run(["git", *c], cwd=dst, check=True)


@pytest.fixture(scope="session")
def example_project(tmp_path_factory) -> Path:
    dst = tmp_path_factory.mktemp("widget")
    render(dst, ANSWER_SETS["defaults"])
    overlay_example(dst)
    return dst
