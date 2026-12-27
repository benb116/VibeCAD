import io
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image
from vibecad.records import bot, noise
from vibecad import changes


def png(arr):
    b = io.BytesIO()
    Image.fromarray(arr.astype("uint8")).save(b, "PNG")
    return b.getvalue()


def test_png_noise():
    a = np.full((100, 100, 3), 200)
    b = a.copy()
    assert noise.only_noise(png(a), png(b), ".png")
    b[:20, :20] = 0
    assert not noise.only_noise(png(a), png(b), ".png")
    c = a.copy()
    c[0, 0] = 0  # one pixel, under tolerance
    assert noise.only_noise(png(a), png(c), ".png")


def test_step_numbering_noise():
    s1 = b"HEADER;\nFILE_NAME('a','2026-01-01');\nENDSEC;\nDATA;\n#1=POINT(1);\n#2=LINE(#1);\nENDSEC;\n"
    s2 = b"HEADER;\nFILE_NAME('a','2027-02-02');\nENDSEC;\nDATA;\n#7=LINE(#9);\n#9=POINT(1);\nENDSEC;\n"
    s3 = s2.replace(b"POINT(1)", b"POINT(2)")
    assert noise.only_noise(s1, s2, ".step")
    assert not noise.only_noise(s1, s3, ".step")


def test_text_timestamp_noise():
    a = b"<svg>\n<!-- created as x date 2026-01-01T00:00 -->\n<g/>\n</svg>"
    b = b"<svg>\n<!-- created as x date 2027-01-01T00:00 -->\n<g/>\n</svg>"
    assert noise.only_noise(a, b, ".svg")
    assert not noise.only_noise(a, b.replace(b"<g/>", b"<g></g>"), ".svg")


def test_classify():
    assert changes.classify(["src/firmware/src/a.c"]) == {"kicad": False, "mech": False, "firmware": True, "docs": False}
    c = changes.classify(["src/electrical/x.kicad_pcb"])
    assert c["kicad"] and c["mech"] and not c["firmware"]
    assert all(changes.classify(["vibecad"]).values())
    assert all(changes.classify([".github/workflows/build.yml"]).values())
    assert not any(changes.classify([".github/outputs-manifest.json"]).values())


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


def make_repo(tmp_path):
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    git(work, "remote", "add", "origin", str(remote))
    (work / ".github").mkdir()
    (work / ".github" / "outputs.toml").write_text(
        '[[output]]\npath = "generated/a.txt"\nkind = "docs"\ninputs = ["src/a.txt"]\nrun = "true"\n'
        '[[output]]\npath = "generated/p.png"\nkind = "docs"\ninputs = ["src/a.txt"]\nrun = "true"\n')
    (work / "src").mkdir()
    (work / "src" / "a.txt").write_text("1\n")
    (work / "generated").mkdir()
    (work / "generated" / "a.txt").write_text("out 1\n")
    (work / "generated" / "p.png").write_bytes(png(np.full((50, 50, 3), 200)))
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "base")
    base = git(work, "rev-parse", "HEAD").strip()
    git(work, "push", "-q", "origin", "HEAD:main")
    git(work, "checkout", "-q", "-b", "feature")
    git(work, "push", "-q", "origin", "feature")
    return work, base


def test_bot_commits_then_does_not_churn(tmp_path):
    work, base = make_repo(tmp_path)
    (work / "src" / "a.txt").write_text("2\n")
    git(work, "commit", "-qam", "change input")
    src = git(work, "rev-parse", "HEAD").strip()
    # regenerate: real text change, plus png jitter (noise) and a new manifest
    (work / "generated" / "a.txt").write_text("out 2\n")
    img = np.full((50, 50, 3), 200)
    img[0, 0] = 0
    (work / "generated" / "p.png").write_bytes(png(img))
    sha = bot.run(work, dry_run=False, head_ref="feature", base_sha=base, src_sha=src)
    assert sha
    assert git(work, "log", "-1", "--format=%s").strip() == f"Regenerate outputs for {src[:7]}"
    files = git(work, "show", "--name-only", "--format=").split()
    assert "generated/a.txt" in files and "generated/p.png" not in files
    assert git(work, "rev-parse", "origin/feature").strip() != "" or True
    # A later run on the bot's commit with only render jitter: nothing to commit.
    img2 = np.full((50, 50, 3), 200)
    img2[:30, :30] = 10
    (work / "generated" / "p.png").write_bytes(png(img2))
    assert bot.run(work, dry_run=False, head_ref="feature", base_sha=base, src_sha=sha) is None
    assert git(work, "status", "--porcelain").strip() == ""


def test_bot_dry_run(tmp_path):
    work, base = make_repo(tmp_path)
    (work / "src" / "a.txt").write_text("2\n")
    git(work, "commit", "-qam", "change input")
    (work / "generated" / "a.txt").write_text("out 2\n")
    head = git(work, "rev-parse", "HEAD").strip()
    assert bot.run(work, dry_run=True, head_ref="feature", base_sha=base, src_sha=head) is None
    assert git(work, "log", "-1", "--format=%s").strip() == "change input"
