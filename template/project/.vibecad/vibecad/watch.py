"""`./vibecad watch`: rebuild the before/after viewer when the design or the base commit changes.

Each build is `diff --only viewer` into a staging folder that replaces the served one only if it succeeds,
so the page never sees a half-written site. The page learns of a new build from build.json and reloads.
"""
from __future__ import annotations

import functools
import http.server
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

IGNORE = {"generated", "__pycache__"}
SETTLE_S = 1.5  # let a multi-file save finish


def snapshot(root: Path, base: str) -> tuple:
    """What a build depends on: the base commit and every source file's size and time."""
    sha = subprocess.run(["git", "rev-parse", base], cwd=root, capture_output=True, text=True).stdout.strip()
    files = []
    for f in [root / "project.toml", *(root / "src").rglob("*")]:
        if f.name.startswith((".", "~")) or IGNORE & set(f.relative_to(root).parts):
            continue
        try:
            if f.is_file():
                st = f.stat()
                files.append((str(f), st.st_mtime_ns, st.st_size))
        except OSError:  # removed while we looked
            pass
    return sha, tuple(sorted(files))


def _status(site: Path, build_id: int, message: str = "") -> None:
    (site / "build.json").write_text(json.dumps({"id": build_id, "message": message}))


def build(root: Path, base: str, out: Path, build_id: int, last_id: int) -> bool:
    site, staging = out / "site", out / "next"
    _status(site, last_id, "Rebuilding…")
    shutil.rmtree(staging, ignore_errors=True)
    tool = Path(__file__).resolve().parents[2] / "vibecad"  # the tooling this watcher belongs to
    r = subprocess.run([sys.executable, str(tool), "--root", str(root), "diff", "--base", base,
                        "--only", "viewer", "--out", str(staging)], cwd=root, capture_output=True, text=True)
    if r.returncode or not (staging / "manifest.json").exists():
        tail = (r.stdout + r.stderr)[-2000:]
        _status(site, last_id, "Build failed; showing the last good one.\\n\\n" + tail)
        print(f"watch: build failed\n{tail}", flush=True)
        return False
    manifest = json.loads((staging / "manifest.json").read_text())
    manifest["watch"] = build_id  # tells the page to poll for the next build
    (staging / "manifest.json").write_text(json.dumps(manifest, indent=2))
    _status(staging, build_id)
    shutil.rmtree(site, ignore_errors=True)
    staging.rename(site)
    print(f"watch: {time.strftime('%H:%M:%S')} rebuilt", flush=True)
    return True


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def run(root: Path, base: str, out: Path, port: int) -> int:
    site = out / "site"
    shutil.rmtree(site, ignore_errors=True)
    site.mkdir(parents=True)
    # Shown until the first build lands (or if it fails).
    (site / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="3"><title>Building…</title>'
        '<pre>Building…</pre><script>fetch("build.json").then(r=>r.json()).then(s=>{if(s.message)'
        'document.querySelector("pre").textContent=s.message})</script>')
    try:
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(_Quiet, directory=str(site)))
    except OSError as ex:
        print(f"watch: cannot serve on port {port} ({ex.strerror}); choose another with --port", file=sys.stderr)
        return 2
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"watch: http://localhost:{srv.server_address[1]} (before = {base}; Ctrl-C to stop)", flush=True)
    seen, build_id, last = None, int(time.time()), 0
    try:
        while True:
            now = snapshot(root, base)
            if now != seen:
                time.sleep(SETTLE_S)
                if snapshot(root, base) != now:
                    continue
                seen, build_id = now, build_id + 1
                if build(root, base, out, build_id, last):
                    last = build_id
            time.sleep(1)
    except KeyboardInterrupt:
        return 0
    finally:
        srv.shutdown()
