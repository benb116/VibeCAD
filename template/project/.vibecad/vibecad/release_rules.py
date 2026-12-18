""".github/release-rules.toml: stage-specific release rules the project adds to the built-in guarantees.

The built-in rules (tag, branch, checks, requirements, fab, bom-upload, marking, stale-outputs, mpn, stock) are in
.vibecad/vibecad/release.py and docs/change-and-release.md. This file is where the engineer decides how
strict each stage is. Everything in it is optional; delete the file for the built-in rules only.

    # Make a built-in rule start later: before `from` it is reported as a warning, from `from` on it
    # refuses the release. Stages: proto < evt < dvt < pvt < release.
    [builtin.stock]
    from = "evt"

    # Rules of your own. `id` is what a decision's `waives:` names; `from` is the first stage it applies to.
    [[rule]]
    id = "lifecycle"          # no part the distributors list as NRND, EOL or obsolete
    kind = "lifecycle"
    from = "dvt"
    forbid = ["nrnd", "eol", "obsolete"]

    [[rule]]
    id = "stock-margin"       # every part has at least 3 builds' worth in stock
    kind = "stock-margin"
    from = "pvt"
    factor = 3

    [[rule]]
    id = "manufacturer"       # every BOM line has a value in this column of src/electrical/generated/bom.csv
    kind = "bom-field"
    from = "evt"
    field = "Manufacturer"

`lifecycle` and `stock-margin` read the stock snapshot of the same release check (`build/sourcing/bom-status.json`),
so they run only when the stock lookup does: not with `--offline` and not in `./vibecad status`.
A decision waives a custom rule exactly like a built-in one (`waives: [lifecycle]`, `release: <tag>`).
"""
from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import versions
from .report import Finding
from .sourcing import bom as bom_mod

FILE = ".github/release-rules.toml"
BUILTIN = ("tag", "branch", "checks", "fab", "bom-upload", "marking", "stale-outputs", "mpn", "stock", "requirements")
DEFAULT_FROM = {"requirements": "evt"}  # built-ins that start later than the first stage unless [builtin.<id>] says otherwise
SCOPABLE = tuple(r for r in BUILTIN if r not in ("tag", "branch"))  # a tag that is not a version has no stage
STAGES = (*versions.STAGES, "release")
LIFECYCLES = ("nrnd", "eol", "obsolete")
ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")


def _stage(v: str) -> str:
    if v not in STAGES:
        raise ValueError(f"unknown stage {v!r}; known: {', '.join(STAGES)}")
    return v


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Builtin(_M):
    from_: str = Field(alias="from")

    @field_validator("from_")
    @classmethod
    def _from(cls, v: str) -> str:
        return _stage(v)


class Rule(_M):
    id: str
    kind: Literal["lifecycle", "stock-margin", "bom-field"]
    from_: str = Field(alias="from")
    forbid: list[str] = list(LIFECYCLES)      # lifecycle
    factor: float = Field(default=2, gt=0)    # stock-margin
    field: str = ""                           # bom-field

    @field_validator("from_")
    @classmethod
    def _from(cls, v: str) -> str:
        return _stage(v)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError("id must be lowercase letters, digits and dashes")
        if v in BUILTIN:
            raise ValueError(f"{v!r} is a built-in rule; scope it under [builtin.{v}] instead")
        return v

    @field_validator("forbid")
    @classmethod
    def _forbid(cls, v: list[str]) -> list[str]:
        bad = [x for x in v if x not in LIFECYCLES]
        if bad:
            raise ValueError(f"unknown lifecycle {bad[0]!r}; known: {', '.join(LIFECYCLES)}")
        return v


class RuleFile(_M):
    builtin: dict[str, Builtin] = {}
    rule: list[Rule] = []


@dataclass
class Loaded:
    builtin: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_FROM))   # built-in id -> first stage it refuses
    rules: list[Rule] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def load(root: Path) -> Loaded:
    f = root / FILE
    if not f.is_file():
        return Loaded()
    try:
        raw = RuleFile.model_validate(tomllib.loads(f.read_text()))
    except tomllib.TOMLDecodeError as e:
        return Loaded(problems=[f"{FILE} is not valid TOML ({e})"])
    except ValidationError as e:
        return Loaded(problems=[f"{FILE}: {'.'.join(str(p) for p in x['loc'])}: {x['msg']}" for x in e.errors()])
    out = Loaded()
    for k, b in raw.builtin.items():
        if k not in SCOPABLE:
            out.problems.append(f"{FILE}: [builtin.{k}] is not a rule that can be scoped; known: {', '.join(SCOPABLE)}")
        else:
            out.builtin[k] = b.from_
    seen: set[str] = set()
    for r in raw.rule:
        if r.id in seen:
            out.problems.append(f"{FILE}: rule {r.id!r} is defined twice")
        seen.add(r.id)
        if r.kind == "bom-field" and not r.field:
            out.problems.append(f"{FILE}: rule {r.id!r} (bom-field) needs field = \"<BOM column>\"")
        out.rules.append(r)
    return out


def waivable(root: Path) -> tuple[str, ...]:
    """Every rule id a decision can waive: the built-ins and the project's own."""
    return (*BUILTIN, *(r.id for r in load(root).rules))


def check(root: Path) -> list[Finding]:
    return [Finding("release-rules", p) for p in load(root).problems]


def _rank(stage: str) -> int:
    return STAGES.index(stage)


def _tag_rank(v: versions.Version) -> int:
    return _rank(v.stage or "release")


def scope_builtin(findings: list[Finding], v: versions.Version, loaded: Loaded) -> list[Finding]:
    """Built-in findings of a rule that starts at a later stage become warnings."""
    out = []
    for x in findings:
        start = loaded.builtin.get(x.check)
        if start and x.severity == "error" and _rank(start) > _tag_rank(v):
            out.append(Finding(x.check, f"{x.message} (not refused before {start}; this is {v.stage or 'a release'})", "warning"))
        else:
            out.append(x)
    return out


def _snapshot(root: Path) -> list[dict]:
    f = root / "build" / "sourcing" / "bom-status.json"
    return json.loads(f.read_text()).get("lines", []) if f.is_file() else []


def evaluate(root: Path, v: versions.Version, loaded: Loaded, online: bool) -> list[Finding]:
    """The project's own rules that apply from this tag's stage on."""
    out: list[Finding] = []
    for r in loaded.rules:
        if _rank(r.from_) > _tag_rank(v):
            continue
        if r.kind == "bom-field":
            for row in bom_mod.read_bom(root):
                if not (row.get(r.field) or "").strip():
                    out.append(Finding(r.id, f"{row.get('Refs') or row.get('Reference')} has no {r.field!r} in src/electrical/generated/bom.csv "
                                       f"(rule {r.id}, from {r.from_})"))
            continue
        if not online:
            continue
        for ln in _snapshot(root):
            offers = ln.get("offers", [])
            if r.kind == "lifecycle":
                for o in offers:
                    if o.get("lifecycle") in r.forbid:
                        out.append(Finding(r.id, f"{ln['mpn']} ({ln['refs']}) is {o['lifecycle'].upper()} at {o['distributor']}; "
                                           f"{v.stage or 'a release'} builds may not use such parts (rule {r.id}, from {r.from_}): "
                                           "pick an alternate or waive the rule with a decision"))
            elif offers:  # stock-margin; a part with no offers is the stock rule's finding
                best = max(o.get("stock", 0) for o in offers)
                if best < ln["need"] * r.factor:
                    out.append(Finding(r.id, f"{ln['mpn']} ({ln['refs']}) has {best} in stock; needs {ln['need']} x {r.factor:g} "
                                       f"(rule {r.id}, from {r.from_})"))
    return out
