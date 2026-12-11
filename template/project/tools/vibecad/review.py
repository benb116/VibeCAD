""".github/review.toml: the views and walkthrough an author (usually Claude) picks for a pull request.

The automatic visual diff picks the biggest changes. A person reviewing wants the story: which two
or three pictures show what this PR is about, and what to look at in each. The author writes that in
`.github/review.toml` in the PR; `tools/build diff` uses it, and the PR comment shows the walkthrough
above the pictures. The file is read only when the PR changed it, so a stale one left on main does nothing.

    walkthrough = '''
    The lid now closes with a snap rib instead of screws (D7). Look at the rib first, then the
    clearance to the board.
    '''

    [[view]]                 # at most three, in this order
    scene = "lid"            # a part (lid) or assembly (assembly-widget) that changed
    view = "iso-back"        # iso | iso-back | top | front | right  (omit: the tool picks the best one)
    caption = "The new snap rib on the inside of the lid"

    [[view]]
    kind = "board"           # the top render of the board
    caption = "The USB connector moved 2 mm toward the edge"

    [[view]]
    kind = "schematic"
    sheet = 2                # 1-based
    caption = "The new regulator"
"""
from __future__ import annotations

import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .render_common import VIEWS

FILE = ".github/review.toml"
MAX_VIEWS = 3


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class View(_M):
    kind: Literal["mechanical", "board", "schematic"] = "mechanical"
    scene: str | None = None
    view: str | None = None
    sheet: int | None = Field(default=None, ge=1)
    caption: str = ""


class Review(_M):
    walkthrough: str = ""
    view: list[View] = []


@dataclass
class Loaded:
    review: Review | None = None
    notes: list[str] = field(default_factory=list)   # problems, shown to the author in the PR comment


def parse(text: str) -> Loaded:
    try:
        r = Review.model_validate(tomllib.loads(text))
    except tomllib.TOMLDecodeError as e:
        return Loaded(None, [f"{FILE} is not valid TOML ({e}); using the automatic views"])
    except ValidationError as e:
        return Loaded(None, [f"{FILE} is invalid ({'; '.join(x['loc'][-1].__str__() + ': ' + x['msg'] for x in e.errors())}); using the automatic views"])
    notes = []
    for v in r.view:
        if v.kind == "mechanical" and not v.scene:
            notes.append("a mechanical view needs `scene`")
        if v.view and v.view not in VIEWS:
            notes.append(f"view {v.view!r} is not one of {', '.join(VIEWS)}")
    if len(r.view) > MAX_VIEWS:
        notes.append(f"{len(r.view)} views listed; only the first {MAX_VIEWS} are shown")
    r.walkthrough = r.walkthrough.strip()
    return Loaded(r, notes)


def load(root: Path, base_ref: str) -> Loaded:
    """The review file, if this PR changed it (it differs from the base's copy)."""
    f = root / FILE
    if not f.is_file():
        return Loaded()
    old = subprocess.run(["git", "show", f"{base_ref}:{FILE}"], cwd=root, capture_output=True)
    if old.returncode == 0 and old.stdout == f.read_bytes():
        return Loaded()
    return parse(f.read_text())


def check(root: Path) -> list:
    """Offline lint for `tools/build check review`: the file parses and its views are well formed."""
    from .report import Finding

    f = root / FILE
    if not f.is_file():
        return []
    ld = parse(f.read_text())
    return [Finding("review", n, "warning") for n in ld.notes]
