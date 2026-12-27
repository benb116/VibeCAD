#!/usr/bin/env python3
"""Write template/project/.vibecad/manifest.json: the hash of every file in .vibecad/.

The Release workflow runs it and commits the result only under the release tag (the file is git-ignored on main, so no PR can conflict on it); run it by hand to try `./vibecad check template`.
Projects compare their .vibecad/ with it in `./vibecad check template`, to see a hand-patched file before `copier update` overwrites it.
"""
import sys
from pathlib import Path

TOOLING = Path(__file__).resolve().parent.parent / "template" / "project" / ".vibecad"
sys.path.insert(0, str(TOOLING))

from vibecad.checks import templatecheck  # noqa: E402

if __name__ == "__main__":
    f = templatecheck.write(TOOLING)
    print(f"wrote {f.relative_to(TOOLING.parent.parent.parent)} ({len(templatecheck.compute(TOOLING))} files)")
