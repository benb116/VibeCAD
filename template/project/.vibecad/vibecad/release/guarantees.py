"""Release guarantees, notes and packaging: `./vibecad release {check|notes|package} <tag>`.

Before a tag publishes, `check` rebuilds everything from that commit and refuses if (rule ids in brackets):
  [tag]            the tag is not a valid hardware version;
  [branch]         the commit is not on main or a release/N.x branch;
  [checks]         any check fails (ERC, DRC, fit, decisions, KiCad vs params, firmware build);
  [fab]            a fab package cannot be built;
  [bom-upload]     a distributor BOM upload is malformed;
  [marking]        the version on the hardware (board silkscreen, firmware version string) is not the tag;
  [stale-outputs]  a committed documentation output is stale for that commit;
  [mpn]            a BOM line has no MPN;
  [stock]          a part is not found or not in stock at the chosen distributors (needs the API keys).
The project can start a built-in rule at a later stage and add rules of its own (no NRND or EOL parts from dvt, say)
in .github/release-rules.toml; see release_rules.py.
An entry in docs/waivers.toml (`release`, `rules`, `reason`) waives rules for that one release; the
notes list every waiver. See docs/change-and-release.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import layout
from .. import config, mechanical
from ..electrical import build as electrical, pcb
from ..fab import packages as fab
from ..firmware import build as firmware
from . import history, release_rules, versions
from ..records import outputs
from ..checks import requirements
from ..config import Config
from ..report import Finding
from ..sourcing import bom as bom_mod
from .versions import Version

OUT = "build/release"
SILK = {"F.SilkS", "B.SilkS", "F.Silkscreen", "B.Silkscreen"}


@dataclass
class Result:
    tag: Version | None
    findings: list[Finding] = field(default_factory=list)
    waived: dict[str, history.Waiver] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not any(f.severity == "error" for f in self.findings)


# ---------------------------------------------------------------- the guarantees

def check_branch(root: Path, sha: str) -> list[Finding]:
    lines = history.on_allowed_branch(root, sha)
    if lines:
        return []
    return [Finding("branch", "the tagged commit is not on main or a release/N.x branch; tag a commit that has been merged "
                    "(a tag on a PR branch builds something that was never reviewed into main)")]


def silkscreen_texts(pcb_file: Path) -> list[str]:
    """Text on the silkscreen layers, with ${REVISION} replaced by the title block's rev."""
    root = pcb.parse_sexpr(pcb_file.read_text())
    tb = pcb._kid(root, "title_block")
    rev = (pcb._kid(tb, "rev") or [None, ""])[1] if tb else ""
    texts = []
    for node in _walk(root):
        if node and node[0] in ("gr_text", "fp_text") and len(node) > 2:
            layer = pcb._kid(node, "layer")
            if layer and layer[1] in SILK:
                t = node[1] if node[0] == "gr_text" else node[2]
                if isinstance(t, str):
                    texts.append(t.replace("${REVISION}", str(rev)))
    return texts


def _walk(node):
    if isinstance(node, list):
        yield node
        for c in node:
            yield from _walk(c)


def check_marking(root: Path, v: Version, cfg: Config, firmware_built: bool = True) -> list[Finding]:
    out: list[Finding] = []
    boards = sorted((layout.electrical(root)).glob("*.kicad_pcb"))
    if boards and not any(versions.marks(t, v) for t in silkscreen_texts(boards[0])):
        out.append(Finding("marking", f"no silkscreen text on {boards[0].name} carries the version: add a text item "
                           f"'{v.short}' on F.SilkS or B.SilkS (or '${{REVISION}}' with the title block revision set to '{v.short}')"))
    if firmware_built and cfg.firmware.toolchain != "none":
        # the firmware build reads the tag from VIBECAD_VERSION, so version.h is the proof
        h = root / "build" / "firmware" / "version.h"
        if not h.exists() or f'FW_VERSION "{v.tag}"' not in h.read_text():
            out.append(Finding("marking", f"build/firmware/version.h does not carry {v.tag}: the firmware version string must be the tag"))
    return out


# Checks `verify` does not run through the `checks` rule because another rule already covers them (so a waiver
# of that rule is not undone by a duplicate finding here): stale outputs, MPNs (strict, below), release rules.
_OWN_RULE = ("stale-outputs", "bom", "release-rules")


def release_checks(cfg: Config) -> list[str]:
    """Every built-in check and every `[[checks.project]]` check (inputs ignored: a release runs them all), then `fit`."""
    return [*(c for c in config.BUILTIN_CHECKS if c not in _OWN_RULE), *(c.name for c in cfg.checks.project), "fit"]


def verify(root: Path, cfg: Config, tag: str, ref: str = "HEAD", *, run_checks, online: bool = True,
           rebuild: bool = True, run_evidence=None) -> Result:
    """Run every guarantee. run_checks(root, names) is ./vibecad's check runner and run_evidence(name) runs one piece
    of requirement evidence (both passed in to avoid a cycle)."""
    try:
        v = versions.parse(tag)
    except versions.VersionError as e:
        return Result(None, [Finding("tag", str(e))])
    res = Result(v)
    f = res.findings
    sha = history.git(root, "rev-parse", f"{ref}^{{commit}}")
    if not sha:
        return Result(v, [Finding("tag", f"cannot resolve {ref}")])
    tag_sha = history.git(root, "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}")
    if tag_sha and tag_sha != sha:
        f.append(Finding("tag", f"tag {tag} points at {tag_sha[:7]}, not at {sha[:7]}"))
    f += check_branch(root, sha)
    f += outputs.check(root)

    if rebuild:
        os.environ["VIBECAD_VERSION"] = tag
        try:
            f += _retag("checks", electrical.run(root))
            _, asms, mf = mechanical.build_all(root)
            f += _retag("checks", mf)
            f += _retag("checks", firmware.run(root, cfg))
            f += _retag("checks", run_checks(root, release_checks(cfg), asms))
            if run_evidence:
                f += _requirements(root, cfg, run_evidence)
        except electrical.KiCadMissing as e:
            f.append(Finding("checks", str(e)))
        f += _retag("fab", fab.run(root, cfg, None), keep=("bom-upload",))
    f += check_marking(root, v, cfg, firmware_built=rebuild)
    f += _retag("mpn", bom_mod.check_mpns(root, strict=True))
    if online:
        for x in bom_mod.refresh(root, cfg):
            # a distributor we could not ask counts as stock we could not verify
            sev = "error" if "skipping" in x.message else x.severity
            f.append(Finding("stock", x.message, sev))
    rules = release_rules.load(root)
    f += _retag("checks", release_rules.check(root))
    f += release_rules.evaluate(root, v, rules, online)
    res.findings = _apply_waivers(root, res, tag, release_rules.scope_builtin(f, v, rules))
    return res


def _requirements(root: Path, cfg: Config, run_evidence) -> list[Finding]:
    """A requirement (or mass/cost budget) that fails is a `requirements` finding; open and manual ones are not."""
    results, budgets = requirements.evaluate(root, cfg, run_evidence)
    out = [Finding("requirements", f"{r.req.id} fails: {'; '.join(r.details) or r.req.text}")
           for r in results if r.status == "fail"]
    out += [Finding("requirements", f"budget:{k} fails: {b.total:.1f} of {b.target:g} {b.unit}")
            for k, b in budgets.items() if b.status == "fail"]
    return out


def _retag(rule: str, findings: list[Finding], keep: tuple[str, ...] = ()) -> list[Finding]:
    return [x if x.check in keep else Finding(rule, f"{x.check}: {x.message}", x.severity) for x in findings]


def _apply_waivers(root: Path, res: Result, tag: str, findings: list[Finding]) -> list[Finding]:
    res.waived = history.waived_rules(root, tag)
    out = []
    for x in findings:
        w = res.waived.get(x.check)
        if w and x.severity == "error":
            out.append(Finding(x.check, f"{x.message} (waived by {w.source})", "waived"))
        else:
            out.append(x)
    return out


# ---------------------------------------------------------------- notes

def _project_name(root: Path) -> str:
    from .. import config
    return config.load(root).project.name


def notes(root: Path, tag: str, ref: str = "HEAD", waived: dict | None = None) -> str:
    """Release notes: what changed since the previous version in stage order, decisions and merged PRs."""
    v = versions.parse(tag)
    prev = history.previous_tag(root, v, ref)
    since = prev.tag if prev else None
    lines = [f"# {_project_name(root)} {v.tag}", "",
             f"Marked on the hardware as **{v.short}**. " + ("Pre-release build." if v.is_prerelease else "Release."), ""]
    lines += [f"Changes since {prev.tag}." if prev else "First release.", ""]
    dcs = history.decision_changes(root, since, ref)
    if dcs:
        lines += ["## Decisions", ""]
        for d in dcs:
            what = d.change if not d.was else f"{d.was} to {d.status}"
            lines.append(f"- {d.id} {d.title} ({what})")
        lines.append("")
    merged = history.merged_since(root, since, ref)
    if merged:
        lines += ["## Merged", ""]
        for m in merged:
            lines.append(f"- {m.title} (#{m.pr})" if m.pr else f"- {m.title} ({m.sha})")
        lines.append("")
    waived = waived if waived is not None else history.waived_rules(root, tag)
    if waived:
        lines += ["## Waivers", "", "Rules waived for this release:", ""]
        for rule, w in sorted(waived.items()):
            lines.append(f"- `{rule}` waived by {w.source}: {w.title}")
        lines.append("")
    return "\n".join(lines)


def changelog(root: Path, ref: str = "HEAD") -> str:
    """Every hardware version reachable from ref, newest first in stage order, each with its merged PRs and decisions."""
    vs = history.tags_merged(root, ref)
    out = [f"# Changelog: {_project_name(root)}", ""]
    for i in range(len(vs) - 1, -1, -1):
        v, prev = vs[i], (vs[i - 1] if i else None)
        out += [f"## {v.tag} ({v.short})", ""]
        for d in history.decision_changes(root, prev.tag if prev else None, v.tag):
            out.append(f"- {d.id} {d.title} ({d.change if not d.was else d.was + ' to ' + d.status})")
        for m in history.merged_since(root, prev.tag if prev else None, v.tag):
            out.append(f"- {m.title} (#{m.pr})" if m.pr else f"- {m.title} ({m.sha})")
        out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------- package

def _zip_dir(src: Path, dest: Path) -> None:
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file():
                info = zipfile.ZipInfo(p.relative_to(src).as_posix(), (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, p.read_bytes())


def package(root: Path, cfg: Config, tag: str, res: Result | None = None, ref: str = "HEAD") -> Path:
    """Collect everything a release attaches into build/release/<tag>/ (flat file names, prefixed with the project and tag)."""
    v = versions.parse(tag)
    out = root / OUT / tag
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    slug = re.sub(r"[^a-z0-9]+", "-", cfg.project.name.lower()).strip("-")
    pre = f"{slug}-{v.tag}"
    assets: list[Path] = []

    def add(src: Path, name: str):
        if src.is_file():
            shutil.copy2(src, out / f"{pre}-{name}")
            assets.append(out / f"{pre}-{name}")

    for prof_dir in sorted((root / fab.OUT).glob("*/")):
        if not prof_dir.is_dir():
            continue
        for z in sorted(prof_dir.glob("*.zip")):
            add(z, f"{prof_dir.name}-{z.name}")
        man = prof_dir / "MANIFEST.json"
        if man.exists():
            add(man, f"{prof_dir.name}-MANIFEST.json")
        order_notes = prof_dir / fab.ORDER_NOTES
        if order_notes.exists():
            add(order_notes, f"{prof_dir.name}-{fab.ORDER_NOTES}")
        for c in sorted([*prof_dir.glob("*.csv"), *prof_dir.glob("*.html")]):   # .html: the hand-assembly iBOM
            add(c, f"{prof_dir.name}-{c.name}")
    for name in ("bom.csv", "schematic.pdf", "board.step"):
        add(layout.generated(root, "electrical") / name, name)
    for name in ("bom-status.json", "bom-status.md"):
        add(root / "build" / "sourcing" / name, name)
    mech = root / "build" / "mechanical"
    if mech.is_dir() and any(mech.glob("*.step")):
        tmp = out / "_mech"
        tmp.mkdir()
        for p in sorted(mech.glob("*.*")):
            if p.suffix in (".step", ".stl"):
                shutil.copy2(p, tmp / p.name)
        _zip_dir(tmp, out / f"{pre}-mechanical.zip")
        shutil.rmtree(tmp)
        assets.append(out / f"{pre}-mechanical.zip")
    fw = root / "build" / "firmware"
    pio = sorted((layout.firmware(root) / ".pio" / "build").glob("*/firmware.*")) if (layout.firmware(root) / ".pio" / "build").is_dir() else []
    avr = sorted({p for g in firmware.commands(cfg)["artifacts"] for p in root.glob(g) if p.is_file()})
    if fw.is_dir() or pio:
        tmp = out / "_fw"
        tmp.mkdir()
        for p in [*sorted(fw.glob("*.h")), *pio, *avr]:
            shutil.copy2(p, tmp / (p.parent.name + "-" + p.name if p in pio else p.name))
        if any(tmp.iterdir()):
            _zip_dir(tmp, out / f"{pre}-firmware.zip")
            assets.append(out / f"{pre}-firmware.zip")
        shutil.rmtree(tmp)
    waived = res.waived if res else history.waived_rules(root, tag)
    (out / "RELEASE-NOTES.md").write_text(notes(root, tag, ref, waived))
    (out / f"{pre}-CHANGELOG.md").write_text(changelog(root, ref))
    assets.append(out / f"{pre}-CHANGELOG.md")
    manifest = {"tag": v.tag, "short": v.short, "prerelease": v.is_prerelease,
                "commit": history.git(root, "rev-parse", ref),
                "waived": {r: w.source for r, w in waived.items()},
                "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(assets)}}
    (out / f"{pre}-release.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return out
