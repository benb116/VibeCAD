"""Environment detection shared by .vibecad/setup, .vibecad/doctor and the builds: where KiCad is, what the project needs.

Stdlib only, so .vibecad/setup can run it before the Python dependencies exist.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# KiCad major versions the tooling is written for. A different major is an error, a different minor
# or patch is only a warning (outputs record the version they were made with).
KICAD_SUPPORTED_MAJOR = 10
# CI runs board projects in KiCad's own image (no image of ours to build or publish) and installs the Python tools on top.
KICAD_IMAGE = "kicad/kicad:10.0.9-full"
# The runner's big preinstalled toolchains, mounted into the container so a step can delete them: the
# KiCad image plus a PlatformIO ESP32 toolchain otherwise fill the runner's disk ("No space left on device").
_FREE_MOUNTS = " -v /usr/local/lib/android:/free/android"
KICAD_FLATPAK = ["flatpak", "run", "--command=kicad-cli", "org.kicad.KiCad"]
_MAC_APPS = ("/Applications/KiCad/KiCad.app", "/Applications/KiCad.app", str(Path.home() / "Applications/KiCad/KiCad.app"))


def find_kicad_cli() -> list[str] | None:
    """Command (as an argv prefix) for kicad-cli, or None. Order: $KICAD_CLI, PATH, macOS app, Flatpak.

    An install the user already has is always used; nothing here installs or replaces KiCad.
    """
    env = os.environ.get("KICAD_CLI")
    if env and Path(env).exists():
        return [env]
    on_path = shutil.which("kicad-cli")
    if on_path:
        return [on_path]
    for app in _MAC_APPS:
        p = Path(app) / "Contents/MacOS/kicad-cli"
        if p.exists():
            return [str(p)]
    if shutil.which("flatpak"):
        r = subprocess.run(["flatpak", "info", "org.kicad.KiCad"], capture_output=True)
        if r.returncode == 0:
            return list(KICAD_FLATPAK)
    return None


def kicad_version(cmd: list[str] | None = None) -> str | None:
    cmd = cmd or find_kicad_cli()
    if not cmd:
        return None
    try:
        r = subprocess.run([*cmd, "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"\d+\.\d+(\.\d+)?", r.stdout or "")
    return m.group(0) if m else None


def kicad_status(cmd: list[str] | None = None) -> tuple[str, str]:
    """('ok'|'warn'|'error'|'missing', message) for the KiCad found on this machine."""
    cmd = cmd or find_kicad_cli()
    if not cmd:
        return "missing", "kicad-cli not found"
    v = kicad_version(cmd)
    if not v:
        return "warn", f"{cmd[0]} found but its version could not be read"
    major, minor = (int(x) for x in v.split(".")[:2])
    if major != KICAD_SUPPORTED_MAJOR:
        return "error", f"KiCad {v} found, but this template version supports KiCad {KICAD_SUPPORTED_MAJOR}.x"
    return "ok", f"KiCad {v}"


def project_features(root: Path) -> dict[str, bool]:
    """What the project needs, from what exists (not from answers given at setup, which go stale)."""
    from . import layout

    toml = root / "project.toml"
    text = toml.read_text() if toml.exists() else ""
    toolchain = re.search(r'(?m)^toolchain\s*=\s*"([^"]*)"', text)
    el, fw = layout.electrical(root), layout.firmware(root)
    # The toolchain in project.toml decides; platformio.ini only decides when none is recorded.
    tc = {"zephyr": "custom", "esp-idf": "custom"}.get(toolchain.group(1), toolchain.group(1)) if toolchain else ("platformio" if (fw / "platformio.ini").exists() else "")
    return {
        "kicad": any(el.glob("*.kicad_pcb")) or any(el.glob("*.kicad_sch")),
        "firmware": fw.is_dir() and tc == "platformio",  # the PlatformIO Python layer
        "avr": fw.is_dir() and tc == "avr-gcc",  # avr-gcc, avr-libc and make from the system
    }


def reuse_build() -> bool:
    """CI's final job sets VIBECAD_REUSE_BUILD=1: it has no KiCad or firmware toolchain and reads what the discipline jobs left in build/."""
    return os.environ.get("VIBECAD_REUSE_BUILD") == "1"


def venv_python(root: Path) -> Path:
    return root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def reexec_in_venv(root: Path) -> None:
    """If the project has a .venv (made by .vibecad/setup) and we are not in it, run this script there."""
    py = venv_python(root)
    if py.exists() and Path(sys.prefix).resolve() != (root / ".venv").resolve() and not os.environ.get("VIBECAD_NO_VENV"):
        os.execv(str(py), [str(py), *sys.argv])


def ci_env(root: Path) -> list[str]:
    """Lines for $GITHUB_OUTPUT: the container a CI job should run in (`null` = the plain runner), `kicad` (the project has a
    board) and `bom` (there is a BOM to look up at the distributors: `bom-refresh` reads the schematic's BOM, not
    `purchased/hardware.toml`, so that is a board)."""
    if project_features(root)["kicad"]:
        box = json.dumps({"image": KICAD_IMAGE, "options": "--user root" + _FREE_MOUNTS})  # the image's default user cannot apt-get
        return [f"container={box}", "kicad=true", "bom=true"]
    return ["container=null", "kicad=false", "bom=false"]


def light_main(argv: list[str], root: Path) -> int:
    """Commands that run with the standard library only (before `.vibecad/setup`, on a plain runner)."""
    if argv[0] == "ci-env":
        print("\n".join(ci_env(root)))
        return 0
    if argv[0] == "changes":  # which domains a change touches (CI path filters): no packages needed
        import argparse

        from . import changes

        ap = argparse.ArgumentParser(prog="vibecad changes", description="print which domains changed (for CI)")
        ap.add_argument("--base")
        ap.add_argument("--all", action="store_true")
        a = ap.parse_args(argv[1:])
        for k, v in changes.run(root, a.base, a.all).items():
            print(f"{k}={'true' if v else 'false'}")
        return 0
    if argv[0] == "release-next":  # the next version tag to release, for the Release workflow's manual run
        return release_next(root, argv[1:])
    if argv[0] == "setup":
        os.execv(str(root / ".vibecad" / "setup"), [str(root / ".vibecad" / "setup"), *argv[1:]])
    return 2


def release_next(root: Path, argv: list[str]) -> int:
    """Print `tag=vX.Y.Z[-stage.N]` (stdout, for $GITHUB_OUTPUT) and the reasoning plus what is unreleased (stderr, markdown)."""
    import argparse
    import subprocess

    from .release import versions

    ap = argparse.ArgumentParser(prog="vibecad release-next", description="suggest the next version tag (the release skill's rules)")
    ap.add_argument("--stage", default="auto")
    ap.add_argument("--bump", default="auto")
    ap.add_argument("--tag", default="", help="use this exact tag instead of the suggestion (checked)")
    a = ap.parse_args(argv)

    def git(*args: str) -> str:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else ""

    tags = git("tag", "--merged", "HEAD").split()
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    env_branch = os.environ.get("GITHUB_REF_NAME", "")
    patch_line = bool(re.match(r"^release/\d+\.x$", branch if branch not in ("", "HEAD") else env_branch))
    try:
        if a.tag.strip():
            v = versions.parse(a.tag.strip())
            vs = versions.sort_tags(tags)
            if v.tag in git("tag", "--list").split():
                why = [f"{v.tag} is an existing tag: it is checked and (with publish on) its release is re-published"]
            elif vs and not vs[-1] < v:
                raise versions.VersionError(f"{v.tag} is not newer than {vs[-1].tag}")
            else:
                why = [f"{v.tag} typed in by hand"]
        else:
            v, why = versions.suggest(tags, a.stage, a.bump, patch_line)
    except versions.VersionError as e:
        print(f"::error::{e}")
        print(e, file=sys.stderr)
        return 1
    last = versions.sort_tags(tags)[-1].tag if tags and versions.sort_tags(tags) else ""
    since = git("log", "--no-merges", "--format=- %s (%h)", f"{last}..HEAD" if last else "HEAD").splitlines()
    decisions = git("diff", "--name-only", f"{last}..HEAD", "--", "docs/decisions").splitlines() if last else []
    out = [f"## Release plan: `{v.tag}`", "", *[f"- {w}" for w in why],
           f"- hardware marking to expect: `{v.short}` (silkscreen or title block revision)", "",
           f"**Unreleased since {last or 'the start'}:** {len(since)} commit(s)", *since[:30]]
    if len(since) > 30:
        out.append(f"- ... and {len(since) - 30} more")
    if decisions:
        out += ["", "**Decisions touched:** " + ", ".join(Path(d).stem for d in decisions)]
    print("\n".join(out), file=sys.stderr)
    print(f"tag={v.tag}")
    return 0


def _cli(argv: list[str]) -> int:
    root = Path(__file__).resolve().parent.parent.parent
    sys.path.insert(0, str(root / ".vibecad"))
    a = argv[0] if argv else ""
    if a == "need":
        print("yes" if project_features(root)[argv[1]] else "no")
    elif a == "firmware-install":  # the project's own install command ([firmware] install), if any
        import tomllib
        toml = root / "project.toml"
        print((tomllib.loads(toml.read_text()).get("firmware", {}).get("install") or "") if toml.exists() else "")
    elif a == "kicad-ok":
        print("yes" if kicad_status()[0] in ("ok", "warn") else "no")
    elif a == "kicad-info":
        print(kicad_status()[1])
    elif a == "kicad-image":
        print(KICAD_IMAGE)
    elif a == "kicad-series":
        print(f"{KICAD_SUPPORTED_MAJOR}.0")
    else:
        return 2
    return 0


if __name__ == "__main__":
    from vibecad.env import _cli as main  # ty: ignore[missing-module-member]  # run as a package module, so the relative imports work

    sys.exit(main(sys.argv[1:]))
