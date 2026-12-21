"""The system `python3` can be older than the tooling needs (macOS ships 3.9, without `tomllib`)."""
import os
import shlex
import shutil
import subprocess
import sys

import pytest

from conftest import render


@pytest.fixture
def proj(tmp_path):
    return render(tmp_path / "p", {"project_name": "Widget", "firmware_toolchain": "none"})


@pytest.mark.skipif(sys.platform == "win32", reason=".vibecad/setup is a bash script")
def test_setup_never_runs_the_tooling_with_the_system_python(proj, tmp_path):
    """setup with a `python3` and a `uv` that cannot be used: everything it runs itself must go through .venv."""
    stubs, venv_bin = tmp_path / "stubs", proj / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    stubs.mkdir()
    for f, body in ((stubs / "python3", 'echo "system python3 used: $*" >&2; exit 1'), (stubs / "uv", "exit 0"),
                    (venv_bin / "python", f'exec {shlex.quote(sys.executable)} "$@"')):
        f.write_text(f"#!/bin/sh\n{body}\n")
        f.chmod(0o755)
    env = {**os.environ, "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}", "XDG_CONFIG_HOME": str(tmp_path / "cfg"),
           "VIBECAD_NO_VENV": "1"}  # the stub .venv is not one the doctor could re-exec into
    r = subprocess.run([shutil.which("bash"), ".vibecad/setup", "--domain", "firmware", "--yes"], cwd=proj, env=env,
                       capture_output=True, text=True)
    assert "system python3 used" not in r.stderr and "Traceback" not in r.stderr, r.stderr
    assert "firmware not needed" in r.stdout, r.stdout + r.stderr


@pytest.mark.parametrize("script", [["vibecad", "status", "--brief"], [".vibecad/doctor"]])
def test_runs_before_setup_without_tomllib(proj, tmp_path, script):
    """Both start on the system python3 before there is a .venv; a blocked `tomllib` stands in for Python 3.10."""
    (tmp_path / "sitecustomize.py").write_text('import sys\nsys.modules["tomllib"] = None\n')
    env = {**os.environ, "PYTHONPATH": str(tmp_path), "VIBECAD_NO_VENV": "1"}
    r = subprocess.run([sys.executable, *script], cwd=proj, env=env, capture_output=True, text=True)
    if script[0] == "vibecad":
        assert r.returncode == 0, r.stderr
    assert "tomllib" not in r.stderr, r.stderr
