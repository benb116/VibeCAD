"""Is a regenerated output different from the committed one only by export noise?

Ported from the prototype project's only_noise.py (D39), plus timestamp-only text changes.

- .step: entities compared as a multiset with #ids removed; header skipped.
- .png: noise if at most PNG_TOLERANCE of pixels differ by more than PNG_LEVEL.
- text: equal after dropping export timestamp lines.
- anything else: byte for byte.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

PNG_LEVEL = 32
PNG_TOLERANCE = 0.0005
TIMESTAMP_LINES = [
    re.compile(r"created as .* date [0-9T:-]+"),
    re.compile(r"/(CreationDate|ModDate) "),
    re.compile(r"^FILE_NAME\('"),
]


def step_entities(data: bytes) -> Counter:
    text = data.decode(errors="replace")
    body = text.split("DATA;", 1)[-1]
    ents = (re.sub(r"#\d+", "#", e).strip() for e in body.split(";"))
    return Counter(e for e in ents if e)


def png_same(a: bytes, b: bytes) -> bool:
    import io

    import numpy as np
    from PIL import Image

    A = np.asarray(Image.open(io.BytesIO(a)).convert("RGB"), dtype=np.int16)
    B = np.asarray(Image.open(io.BytesIO(b)).convert("RGB"), dtype=np.int16)
    if A.shape != B.shape:
        return False
    big = int((np.abs(A - B).max(axis=2) > PNG_LEVEL).sum())
    return big <= PNG_TOLERANCE * A.shape[0] * A.shape[1]


def without_timestamps(data: bytes) -> list[str]:
    lines = data.decode(errors="replace").splitlines()
    return [l for l in lines if not any(p.search(l) for p in TIMESTAMP_LINES)]


def only_noise(old: bytes, new: bytes, suffix: str) -> bool:
    suffix = suffix.lower()
    if old == new:
        return True
    if suffix in (".step", ".stp"):
        return step_entities(old) == step_entities(new)
    if suffix == ".png":
        return png_same(old, new)
    if suffix in (".svg", ".csv", ".md", ".txt", ".json", ".pdf"):
        if suffix == ".pdf":
            old = re.sub(rb"/(CreationDate|ModDate|ID)[^\n]*", b"", old)
            new = re.sub(rb"/(CreationDate|ModDate|ID)[^\n]*", b"", new)
            return old == new
        return without_timestamps(old) == without_timestamps(new)
    return False
