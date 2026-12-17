#!/usr/bin/env python3
"""Move a VibeCAD project made before v0.2.0 to the `src/` layout. Run it from the project root, before `copier update`.

    python3 0.2.0-layout.py [--dry-run]

What moves (your files only; `git mv`, so history follows):

    electrical/ mechanical/ firmware/           ->  src/<same>/
    params/system.toml                          ->  src/system.toml
    generated/{schematic.pdf,bom.csv,board.step,images/board_*.png}  ->  src/electrical/generated/
    generated/images/parts/*.png                                      ->  src/mechanical/generated/
    docs/overview/system.md                     ->  docs/architecture.md
    docs/overview/<discipline>.md               ->  src/<discipline>/README.md (written above any README already there)

Stub overview files (the template's placeholder text) are dropped. The template's own files (tools/, .agents/,
.claude/, .codex/, .gemini/, .mcp.json, docs/template/, scripts/) are left for `copier update` to replace.
generated/.manifest.json is deleted: its hashes cover the old paths. Regenerate with `./vibecad docs`
(needs KiCad) or let CI's bot do it on the PR.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

STUB = "_Short description of how this subsystem works and meets the others._"
DRY = "--dry-run" in sys.argv
root = Path.cwd()


def say(msg: str) -> None:
    print(("would " if DRY else "") + msg)


def git_tracked(p: Path) -> bool:
    return subprocess.run(["git", "ls-files", "--error-unmatch", str(p)], cwd=root, capture_output=True).returncode == 0


def move(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    if dst.exists():
        print(f"SKIP {src} -> {dst}: destination exists; merge by hand")
        return
    say(f"move {src.relative_to(root)} -> {dst.relative_to(root)}")
    if DRY:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if subprocess.run(["git", "mv", str(src), str(dst)], cwd=root, capture_output=True).returncode:
        shutil.move(str(src), str(dst))


def remove(p: Path) -> None:
    if not p.exists():
        return
    say(f"remove {p.relative_to(root)}")
    if DRY:
        return
    if p.is_dir():
        shutil.rmtree(p)
    else:
        p.unlink()


def body(text: str) -> str:
    """An overview file without its '# x overview' heading, or '' if it is the template's stub."""
    lines = text.strip().splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    out = "\n".join(lines).strip()
    return "" if out in ("", STUB) else out


def main() -> int:
    if not (root / "project.toml").is_file() or not (root / ".copier-answers.yml").is_file():
        print("run this from the root of a VibeCAD project (project.toml and .copier-answers.yml)", file=sys.stderr)
        return 2
    if (root / "src").is_dir():
        print("src/ already exists: this project looks migrated", file=sys.stderr)
        return 2

    for d in ("electrical", "mechanical", "firmware"):
        move(root / d, root / "src" / d)
    move(root / "params" / "system.toml", root / "src" / "system.toml")
    if not DRY and (root / "params").is_dir() and not any((root / "params").iterdir()):
        (root / "params").rmdir()
    elif (root / "params").is_dir():
        print("NOTE params/ has other files; move them by hand (only system.toml is read by the tooling)")

    g = root / "generated"
    ge, gm = root / "src" / "electrical" / "generated", root / "src" / "mechanical" / "generated"
    for name in ("schematic.pdf", "bom.csv", "board.step"):
        move(g / name, ge / name)
    for p in sorted((g / "images").glob("board*")) if (g / "images").is_dir() else []:
        move(p, ge / p.name)
    for p in sorted((g / "images" / "parts").glob("*")) if (g / "images" / "parts").is_dir() else []:
        move(p, gm / p.name)
    remove(g / ".manifest.json")
    if not DRY:
        for d in (g / "images" / "parts", g / "images", g):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()

    ov = root / "docs" / "overview"
    if ov.is_dir():
        sysdoc = body((ov / "system.md").read_text()) if (ov / "system.md").exists() else ""
        if sysdoc and not (root / "docs" / "architecture.md").exists():
            say("write docs/architecture.md from docs/overview/system.md")
            if not DRY:
                (root / "docs" / "architecture.md").write_text("# Architecture\n\n" + sysdoc + "\n")
        for disc in ("mechanical", "electrical", "firmware"):
            f = ov / f"{disc}.md"
            text = body(f.read_text()) if f.exists() else ""
            if not text:
                continue
            readme = root / "src" / disc / "README.md"
            old = readme.read_text().strip() if readme.exists() else ""
            say(f"write src/{disc}/README.md from docs/overview/{disc}.md" + (" (existing README kept below it)" if old else ""))
            if not DRY:
                readme.parent.mkdir(parents=True, exist_ok=True)
                readme.write_text(f"# {disc.capitalize()}\n\n{text}\n" + (f"\n## Notes\n\n{old}\n" if old else ""))
        remove(ov)

    print("\nNext: review `git status`, commit, then `copier update --skip-answered --trust --vcs-ref v0.2.0`"
          " (it asks only which coding agents you use), `./vibecad agents`, `./vibecad check`.")
    print("Scripts or docs of your own that mention tools/build or tools/status now say ./vibecad (and ./vibecad status).")
    return 0


sys.exit(main())
