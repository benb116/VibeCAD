"""Decision records: docs/decisions/NNNN-slug.md with YAML front matter."""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..report import Finding

NAME = "decisions"
STATUSES = {"proposed", "accepted", "superseded", "reversed", "deprecated"}
# Decisions are about the product. `scope: process` marks an older record about tooling, so the index lists it apart.
SCOPES = ("product", "process")
ID_RE = re.compile(r"^D\d+$")
FILE_RE = re.compile(r"^(\d{4})-[a-z0-9][a-z0-9-]*\.md$")


@dataclass
class Decision:
    path: Path
    header: dict = field(default_factory=dict)
    error: str | None = None

    @property
    def id(self) -> str:
        return str(self.header.get("id", ""))

    @property
    def process(self) -> bool:
        """Not a design decision: marked so, or a release waiver from before docs/waivers.toml."""
        return is_process(self.header)


def is_process(header: dict) -> bool:
    return header.get("scope") == "process" or "waives" in header


def _split(text: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---\s*\n", text, re.S)
    if not m:
        raise ValueError("missing YAML front matter between --- lines")
    data = yaml.safe_load(m.group(1))
    if not isinstance(data, dict):
        raise ValueError("front matter is not a mapping")
    return data


def load_all(root: Path) -> list[Decision]:
    out = []
    for f in sorted((root / "docs" / "decisions").glob("0*.md")):
        try:
            out.append(Decision(f, _split(f.read_text())))
        except (ValueError, yaml.YAMLError) as e:
            out.append(Decision(f, error=str(e)))
    return out


def requirement_ids(root: Path) -> set[str]:
    f = root / "docs" / "requirements.md"
    return set(re.findall(r"\bR\d+\b", f.read_text())) if f.exists() else set()


def lint(root: Path) -> list[Finding]:
    out: list[Finding] = []
    ds = load_all(root)
    reqs = requirement_ids(root)
    by_id: dict[str, Decision] = {}

    def err(d: Decision, msg: str):
        out.append(Finding(NAME, f"{d.path.name}: {msg}", file=f"docs/decisions/{d.path.name}"))

    for d in ds:
        if d.error:
            err(d, d.error)
            continue
        h = d.header
        for k in ("id", "title", "status", "date"):
            if k not in h:
                err(d, f"missing header field {k!r}")
        if "id" not in h:
            continue
        if not ID_RE.match(d.id):
            err(d, f"id {d.id!r} must look like D12")
        elif d.id in by_id:
            err(d, f"id {d.id} already used by {by_id[d.id].path.name}")
        else:
            by_id[d.id] = d
        m = FILE_RE.match(d.path.name)
        if not m:
            err(d, "file name must be NNNN-kebab-slug.md")
        elif ID_RE.match(d.id) and int(m.group(1)) != int(d.id[1:]):
            err(d, f"file number {m.group(1)} does not match id {d.id}")
        if h.get("status") not in STATUSES:
            err(d, f"status {h.get('status')!r} not one of {', '.join(sorted(STATUSES))}")
        if "date" in h:
            dt = h["date"]
            if not isinstance(dt, datetime.date):
                try:
                    datetime.date.fromisoformat(str(dt))
                except ValueError:
                    err(d, f"date {dt!r} is not YYYY-MM-DD")
        if h.get("scope", "product") not in SCOPES:
            err(d, f"scope {h.get('scope')!r} not one of {', '.join(SCOPES)}")
        for k in ("supersedes", "superseded_by", "requirements"):
            if not isinstance(h.get(k, []), list):
                err(d, f"{k} must be a list")

    for d in by_id.values():
        h = d.header
        if "waives" in h:
            from ..release import release_rules, versions

            known = release_rules.waivable(root)
            rules = h.get("waives")
            if not isinstance(rules, list) or not rules:
                err(d, "waives must be a non-empty list of release rules")
            else:
                for r in rules:
                    if r not in known:
                        err(d, f"waives {r!r}, which is not a release rule; known: {', '.join(known)}")
            if not versions.try_parse(str(h.get("release", ""))):
                err(d, "a decision with waives needs release: <tag> (for example v1.0.0-proto.2); it waives for that one release")
        for other in h.get("supersedes") or []:
            o = by_id.get(other)
            if o is None:
                err(d, f"supersedes {other}, which does not exist")
            elif d.id not in (o.header.get("superseded_by") or []):
                err(d, f"supersedes {other}, but {other} does not list {d.id} in superseded_by")
        for other in h.get("superseded_by") or []:
            o = by_id.get(other)
            if o is None:
                err(d, f"superseded_by {other}, which does not exist")
            elif d.id not in (o.header.get("supersedes") or []):
                err(d, f"superseded_by {other}, but {other} does not list {d.id} in supersedes")
        if (h.get("superseded_by") or []) and h.get("status") not in ("superseded", "reversed"):
            err(d, "has superseded_by but status is not superseded or reversed")
        if h.get("status") == "superseded" and not (h.get("superseded_by") or []):
            err(d, "status is superseded but superseded_by is empty")
        for r in h.get("requirements") or []:
            if r not in reqs:
                err(d, f"requirement {r} not found in docs/requirements.md")
    return out


def index_text(root: Path) -> str:
    ds = [d for d in load_all(root) if not d.error and d.id]
    ds.sort(key=lambda d: int(d.id[1:]) if ID_RE.match(d.id) else 0)
    process = [d for d in ds if d.process]
    design = [d for d in ds if not d.process]
    current = [d for d in design if d.header.get("status") in ("proposed", "accepted")]
    old = [d for d in design if d not in current]

    def row(d: Decision) -> str:
        h = d.header
        extra = ""
        if h.get("superseded_by"):
            extra = " (by " + ", ".join(h["superseded_by"]) + ")"
        return f"| {d.id} | [{h.get('title', '')}]({d.path.name}) | {h.get('status')}{extra} | {h.get('date', '')} |"

    head = "| ID | Decision | Status | Date |\n| --- | --- | --- | --- |"
    lines = [
        "# Decisions",
        "",
        "<!-- Generated by `./vibecad decisions` from the file headers. Do not edit. -->",
        "",
        "## Current",
        "",
        head,
        *[row(d) for d in current],
        "",
        "## Superseded, reversed or deprecated",
        "",
        head,
        *[row(d) for d in old],
        "",
    ]
    if process:
        lines += ["## Process records (not design decisions)", "", head, *[row(d) for d in process], ""]
    return "\n".join(lines)


def write_index(root: Path) -> Path:
    p = root / "docs" / "decisions" / "README.md"
    p.write_text(index_text(root))
    return p
