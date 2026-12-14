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


class State:
    """What the page reads from build.json. The build loop and the request handler both write it."""

    def __init__(self, site: Path):
        self.site, self.lock, self.wake = site, threading.RLock(), threading.Event()
        self.data = {"id": 0, "auto": True, "building": False, "pending": False, "message": ""}
        self.requested = False

    def write(self, folder: Path | None = None) -> None:
        folder = folder or self.site
        tmp = folder / "build.json.tmp"
        tmp.write_text(json.dumps(self.data))
        tmp.replace(folder / "build.json")

    def set(self, **changes) -> None:
        with self.lock:
            if any(self.data[k] != v for k, v in changes.items()) or not (self.site / "build.json").exists():
                self.data.update(changes)
                self.write()


def build(root: Path, base: str, out: Path, build_id: int, state: State) -> bool:
    site, staging = out / "site", out / "next"
    state.set(building=True, pending=False)
    shutil.rmtree(staging, ignore_errors=True)
    tool = Path(__file__).resolve().parents[2] / "vibecad"  # the tooling this watcher belongs to
    r = subprocess.run([sys.executable, str(tool), "--root", str(root), "diff", "--base", base,
                        "--only", "viewer", "--out", str(staging)], cwd=root, capture_output=True, text=True)
    if r.returncode or not (staging / "manifest.json").exists():
        tail = (r.stdout + r.stderr)[-2000:]
        state.set(building=False, message="Build failed; showing the last good one.\n\n" + tail)
        print(f"watch: build failed\n{tail}", flush=True)
        return False
    manifest = json.loads((staging / "manifest.json").read_text())
    manifest["watch"] = build_id  # tells the page to poll for the next build
    (staging / "manifest.json").write_text(json.dumps(manifest, indent=2))
    with state.lock:  # no request may write into the folder while it is swapped
        state.data.update(id=build_id, building=False, message="")
        state.write(staging)
        shutil.rmtree(site, ignore_errors=True)
        staging.rename(site)
    print(f"watch: {time.strftime('%H:%M:%S')} rebuilt", flush=True)
    return True


class _Server(http.server.ThreadingHTTPServer):
    # The page asks for all its scripts at once; the default queue of 5 resets some on a busy machine.
    request_queue_size = 64


class _Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, state: State, **k):
        self.state = state
        super().__init__(*a, **k)

    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_POST(self):
        # The custom header and Host check keep other web pages from driving the watcher.
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        if not self.headers.get("X-Vibecad") or host not in ("localhost", "127.0.0.1"):
            return self.send_error(403)
        if self.path in ("/auto/on", "/auto/off"):
            self.state.set(auto=self.path.endswith("on"))
        elif self.path == "/rebuild":
            self.state.requested = True
        else:
            return self.send_error(404)
        self.state.wake.set()
        self.send_response(204)
        self.end_headers()


def serve(site: Path, port: int) -> int:
    """Serve a built viewer. `python -m http.server` can reset some of the page's requests (its queue holds 5)."""
    if not (site / "index.html").exists():
        print(f"serve: no viewer in {site}; build one with ./vibecad viewer or ./vibecad diff --base origin/main", file=sys.stderr)
        return 2
    try:
        srv = _Server(("127.0.0.1", port), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site)))
    except OSError as ex:
        print(f"serve: cannot serve on port {port} ({ex.strerror}); choose another with --port", file=sys.stderr)
        return 2
    print(f"serve: http://localhost:{srv.server_address[1]} (Ctrl-C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def run(root: Path, base: str, out: Path, port: int) -> int:
    site = out / "site"
    shutil.rmtree(site, ignore_errors=True)
    site.mkdir(parents=True)
    # Shown until the first build lands (or if it fails).
    (site / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="3"><title>Building…</title>'
        '<pre>Building…</pre><script>fetch("build.json").then(r=>r.json()).then(s=>{if(s.message)'
        'document.querySelector("pre").textContent=s.message})</script>')
    state = State(site)
    try:
        srv = _Server(("127.0.0.1", port), functools.partial(_Handler, directory=str(site), state=state))
    except OSError as ex:
        print(f"watch: cannot serve on port {port} ({ex.strerror}); choose another with --port", file=sys.stderr)
        return 2
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"watch: http://localhost:{srv.server_address[1]} (before = {base}; Ctrl-C to stop)", flush=True)
    seen, build_id = None, int(time.time())
    try:
        while True:
            now = snapshot(root, base)
            state.set(pending=now != seen)
            if state.requested or (now != seen and (state.data["auto"] or seen is None)):
                time.sleep(SETTLE_S)
                if snapshot(root, base) != now:
                    continue
                state.requested = False
                seen, build_id = now, build_id + 1
                build(root, base, out, build_id, state)
            state.wake.wait(1)
            state.wake.clear()
    except KeyboardInterrupt:
        return 0
    finally:
        srv.shutdown()
