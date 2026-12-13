import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TOOLS = REPO / "template" / "project" / ".vibecad"
sys.path.insert(0, str(TOOLS))

ANSWER_SETS = {
    "defaults": {"project_name": "Widget", "has_pcb": True},
    "pcbway-mouser-none": {
        "has_pcb": True,
        "project_name": "Widget",
        "has_pcb": True,
        "board_house": "pcbway",
        "distributors": ["mouser"],
        "print_service": "jlc3dp",
        "firmware_toolchain": "none",
    },
    "no-pcb": {"project_name": "Widget", "has_pcb": False, "firmware_toolchain": "none"},
    "oshpark-avr": {
        "project_name": "Widget",
        "has_pcb": True,
        "board_house": "oshpark",
        "distributors": ["digikey", "mouser", "lcsc"],
        "print_service": "craftcloud",
        "firmware_toolchain": "avr-gcc",
    },
}


def render(dst: Path, data: dict) -> Path:
    from copier import run_copy

    run_copy(str(REPO), str(dst), data=data, defaults=True, unsafe=True,
             vcs_ref="HEAD", quiet=True)
    return dst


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
