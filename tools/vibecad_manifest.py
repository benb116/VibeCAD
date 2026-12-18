#!/usr/bin/env python3
"""Write template/project/.vibecad/manifest.json: the hash of every file in .vibecad/.

Run it after any change under template/project/.vibecad/ (tests/test_agent_ergonomics.py fails while it is out of date).
Projects compare their .vibecad/ with it in `./vibecad check template`, to see a hand-patched file before `copier update` overwrites it.
"""
import sys
from pathlib import Path

TOOLING = Path(__file__).resolve().parent.parent / "template" / "project" / ".vibecad"
sys.path.insert(0, str(TOOLING))

from vibecad import templatecheck  # noqa: E402

if __name__ == "__main__":
    f = templatecheck.write(TOOLING)
    print(f"wrote {f.relative_to(TOOLING.parent.parent.parent)} ({len(templatecheck.compute(TOOLING))} files)")
