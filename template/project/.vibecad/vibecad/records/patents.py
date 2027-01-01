"""Patent reports: docs/patents/<number>.toml (the report), .claims.txt (the claims, verbatim), .review.toml (a person's
changes to its judgements) and .html (the page made from them).

The report holds one judgement per claim element: met, unclear or not met. Everything above that is worked out here and,
with the same rules, in patent_report.html, so a changed judgement flows to the claim, to every claim that depends on it
and to the result:

- an independent claim is as good as its worst element (every element must be present to infringe it);
- a dependent claim includes its parent, so it is the worse of what it adds and its parent.

This is an engineering screen, not legal advice, and no wording here says a design is clear.
"""
from __future__ import annotations

import datetime
import functools
import html
import http.server
import json
import re
import secrets
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from ..report import Finding

NAME = "patents"
FOLDER = "docs/patents"
MET, UNCLEAR, UNCHECKED, NOT_MET = "met", "unclear", "not checked", "not met"
ORDER = (MET, UNCLEAR, UNCHECKED, NOT_MET)  # best match first: a claim takes the last of its parts
JUDGEMENTS = (MET, UNCLEAR, NOT_MET)
STATUSES = ("in force", "expired", "pending", "abandoned", "unknown")
NUMBER_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{4,}$")
# "the device of claim 1", "according to claim 1 or 2", "as claimed in any of claims 1 to 3"
PARENT_RE = re.compile(r"\bclaims?\s+(\d+)((?:\s*(?:,|or|and|to|-|\u2013|through)\s*(?:claims?\s+)?\d+)*)", re.I)
GLUE = {"a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "and", "or", "wherein", "whereby", "comprising", "comprises", "further",
        "including", "the", "ii", "iii", "iv", "said", "that", "which", "characterized", "in", "by", "having"}
EMBED = re.compile(r'<script type="application/json" id="data">(.*?)</script>', re.S)


class PatentError(ValueError):
    pass


def worst(values: list[str]) -> str:
    return max(values, key=ORDER.index)


@dataclass
class Report:
    number: str
    path: Path
    data: dict
    claims: dict[int, str]
    parents: dict[int, list[int]]
    review: dict[str, dict] = field(default_factory=dict)

    @property
    def entries(self) -> dict[int, dict]:
        return {c["number"]: c for c in self.data.get("claim", [])}

    def judged(self) -> dict[str, dict]:
        """Every item that carries its own judgement, by id: an element ("1a") or a dependent claim ("12")."""
        out: dict[str, dict] = {}
        for n, c in self.entries.items():
            if "element" in c:
                out.update({str(e["id"]): e for e in c["element"]})
            else:
                out[str(n)] = c
        return out

    def match(self, ident: str) -> str:
        if ident in self.review:
            return self.review[ident]["match"]
        return self.judged().get(ident, {}).get("match", UNCHECKED)

    def own(self, n: int) -> str:
        els = self.entries.get(n, {}).get("element")
        return worst([self.match(str(e["id"])) for e in els]) if els else self.match(str(n))

    def whole(self, n: int) -> str:
        ps = self.parents[n]
        return worst([self.own(n), min((self.whole(p) for p in ps), key=ORDER.index)]) if ps else self.own(n)

    def independent(self) -> list[int]:
        return [n for n in self.claims if not self.parents[n]]

    def result(self) -> str:
        """The closest match among the independent claims: a dependent claim can never be a better match than its parent."""
        return min((self.whole(n) for n in self.independent()), key=ORDER.index)


# --- reading -----------------------------------------------------------------------------------------------------------

def parse_claims(text: str) -> dict[int, str]:
    """Numbered claims from pasted text. A line opens claim n only if claim n-1 came before it, so numbers inside a claim are safe."""
    out: dict[int, str] = {}
    for line in html.unescape(text).splitlines():
        m = re.match(r"^\s*(\d+)\s*[.)]\s+(.*)$", line)
        if m and int(m[1]) == len(out) + 1:
            out[int(m[1])] = m[2].strip()
        elif out and line.strip():
            out[len(out)] += " " + line.strip()
    return {n: re.sub(r"\s+", " ", t) for n, t in out.items()}


def find_parents(n: int, text: str) -> list[int] | None:
    """The claim(s) this one depends on, [] if none, None if the text names several in a way the report must spell out."""
    m = PARENT_RE.search(text[:400])
    if not m or int(m[1]) >= n:
        return []
    return None if m[2] else [int(m[1])]


def report_files(root: Path) -> list[Path]:
    return [f for f in sorted((root / FOLDER).glob("*.toml")) if not f.name.endswith(".review.toml")]


def _toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as ex:
        raise PatentError(f"{path.name}: {ex}") from ex


def load(path: Path) -> Report:
    """Read one report; PatentError when it cannot be used at all (lint reports the finer problems)."""
    number, data = path.stem, _toml(path)
    if not NUMBER_RE.match(number):
        raise PatentError(f"{path.name}: name the file after the patent, such as US6265984B1.toml")
    text = path.with_name(f"{number}.claims.txt")
    if not text.is_file():
        raise PatentError(f"{path.name}: {text.name} is missing; paste the patent's claims into it, word for word")
    claims = parse_claims(text.read_text(encoding="utf-8"))
    if not claims:
        raise PatentError(f"{text.name}: no numbered claims (each starts on its own line: `1. A device ...`)")
    entries = data.get("claim", [])
    for c in entries:
        n = c.get("number")
        if n not in claims:
            raise PatentError(f"{path.name}: [[claim]] number = {n} is not in {text.name}")
        for it in c.get("element", [c]):
            if it.get("match", UNCHECKED) not in ORDER:
                raise PatentError(f"{path.name}: claim {n}: match = {it.get('match')!r} is not one of {', '.join(ORDER)}")
            if "element" in c and not it.get("id"):
                raise PatentError(f"{path.name}: claim {n}: an element has no id")
    if len({c["number"] for c in entries}) != len(entries):
        raise PatentError(f"{path.name}: two [[claim]] tables have the same number")
    ids = [str(e["id"]) for c in entries for e in c.get("element", [])]
    if len(set(ids)) != len(ids) or set(ids) & {str(n) for n in claims}:
        raise PatentError(f"{path.name}: element ids must be unique and not a bare claim number (use 1a, 1b, ...)")
    by_number = {c["number"]: c for c in entries}
    parents: dict[int, list[int]] = {}
    for n, t in claims.items():
        given = by_number.get(n, {}).get("depends_on")
        found = find_parents(n, t) if given is None else ([given] if isinstance(given, int) else list(given))
        if found is None:
            raise PatentError(f"{path.name}: claim {n} names more than one claim; add a [[claim]] with depends_on = [..]")
        if any(p not in claims or p >= n for p in found):
            raise PatentError(f"{path.name}: claim {n}: depends_on must name earlier claims")
        parents[n] = found
    rep = Report(number, path, data, claims, parents)
    rep.review = load_review(rep)
    return rep


def review_file(rep: Report) -> Path:
    return rep.path.with_name(f"{rep.number}.review.toml")


def load_review(rep: Report) -> dict[str, dict]:
    f = review_file(rep)
    return clean_review(rep, _toml(f).get("judgement", []), f.name) if f.is_file() else {}


def clean_review(rep: Report, rows: object, where: str) -> dict[str, dict]:
    """Checked rows of a review, by id. They come from a hand-edited file or the page, so nothing is taken on trust."""
    if not isinstance(rows, list):
        raise PatentError(f"{where}: expected a list of judgements")
    known = set(rep.judged()) | {str(n) for n in rep.claims if "element" not in rep.entries.get(n, {})}
    out: dict[str, dict] = {}
    for r in rows:
        ident = str(r.get("id", "")) if isinstance(r, dict) else ""
        if ident not in known:
            raise PatentError(f"{where}: {ident or r!r} is not an element or dependent claim of this report")
        if r.get("match") not in JUDGEMENTS:
            raise PatentError(f"{where}: {ident}: match must be one of {', '.join(JUDGEMENTS)}")
        was = r.get("was", UNCHECKED)
        note = re.sub(r"[\x00-\x1f\x7f]+", " ", str(r.get("note", ""))).strip()[:1000]
        out[ident] = {"id": ident, "match": r["match"], "was": was if was in ORDER else UNCHECKED, "note": note, "date": str(r.get("date", ""))[:10]}
    return out


def review_text(rep: Report, review: dict[str, dict]) -> str:
    q = functools.partial(json.dumps, ensure_ascii=False)  # a JSON string is a valid TOML basic string
    lines = [f"# Judgements in {rep.number} changed by a person; they win over the report's own.",
             f"# Written by the report page (`./vibecad patents --edit {rep.number}`); fine to edit by hand, then run `./vibecad patents`."]
    for r in review.values():
        lines += ["", "[[judgement]]", *(f"{k} = {q(r[k])}" for k in ("id", "match", "was", "note", "date") if r[k])]
    return "\n".join(lines) + "\n"


def save_review(rep: Report, rows: object) -> None:
    """Store a person's judgements and remake the page. A judgement equal to the report's own is not a change."""
    today = datetime.date.today().isoformat()
    review = {}
    for ident, r in clean_review(rep, rows, "review").items():
        own = rep.judged().get(ident, {}).get("match", UNCHECKED)
        if r["match"] == own and not r["note"]:
            continue
        old = rep.review.get(ident)
        same = old and (old["match"], old["note"]) == (r["match"], r["note"])
        review[ident] = old if old and same else {**r, "was": own, "date": today}
    rep.review = review
    f = review_file(rep)
    if review:
        f.write_text(review_text(rep, review), encoding="utf-8")
    else:
        f.unlink(missing_ok=True)


# --- the design the report was made against --------------------------------------------------------------------------------

def _git(root: Path, *args: str) -> str | None:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout.strip() if r.returncode == 0 else None


def design_version(root: Path) -> dict:
    """The commit (and the nearest version tag) a report is made against."""
    commit = _git(root, "rev-parse", "--short=10", "HEAD")
    if not commit:
        raise PatentError("the project has no commit yet: a report must name the design version it checked")
    out: dict = {"commit": commit, "version": _git(root, "describe", "--tags", "--match", "v[0-9]*") or "",
                 "date": datetime.date.today().isoformat()}
    if _git(root, "status", "--porcelain", "--", "src", "docs/decisions", "docs/requirements.md"):
        out["uncommitted"] = True
    return out


def stamp(root: Path, path: Path) -> dict:
    """Write the current design version into the report's [design] table, keeping everything else as it is."""
    v, text = design_version(root), path.read_text(encoding="utf-8")
    m = re.search(r"(?m)^\[design\][^\n]*\n((?:(?!\[).*\n?)*)", text)
    if not m:
        raise PatentError(f"{path.name}: no [design] table to stamp")
    kept = [ln for ln in m[1].splitlines() if not re.match(r"\s*(commit|version|date|uncommitted)\s*=", ln)]
    new = [f"{k} = {json.dumps(x)}" for k, x in v.items() if x]
    path.write_text(text[: m.start(1)] + "\n".join([*new, *kept]).rstrip() + "\n\n" + text[m.end(1):], encoding="utf-8")
    return v


def source_of(root: Path, ref: str) -> Path | None:
    """The file behind an evidence reference: R6, D23 or a path from the project root."""
    if re.fullmatch(r"R\d+", ref):
        f = root / "docs" / "requirements.md"
        return f if f.is_file() and _requirement(f.read_text(encoding="utf-8"), ref) else None
    if re.fullmatch(r"D\d+", ref):
        return next(iter((root / "docs" / "decisions").glob(f"{int(ref[1:]):04d}-*.md")), None)
    f = root / ref
    return f if f.is_file() and f.resolve().is_relative_to(root.resolve()) else None


def _requirement(text: str, ref: str) -> str:
    row = next((ln for ln in text.splitlines() if re.match(rf"^\|\s*{ref}\s*\|", ln)), "")
    return re.sub(r"\s+", " ", row)


def changed_sources(root: Path, rep: Report) -> dict[str, list[str]] | None:
    """Evidence that is no longer what it was at the report's commit: {reference: [ids citing it]}. None: that commit is not here."""
    commit = str(rep.data.get("design", {}).get("commit", ""))
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit) or _git(root, "cat-file", "-e", f"{commit}^{{commit}}") is None:
        return None
    cited: dict[str, list[str]] = {}
    for ident, it in rep.judged().items():
        for ref in it.get("evidence", []):
            cited.setdefault(ref, []).append(ident)
    out = {}
    for ref, ids in cited.items():
        f = source_of(root, ref)
        if f is None:
            continue
        old = _git(root, "show", f"{commit}:./{f.relative_to(root).as_posix()}")
        new = f.read_text(encoding="utf-8", errors="replace").strip()
        if ref[0] == "R" and ref[1:].isdigit():
            old, new = _requirement(old or "", ref), _requirement(new, ref)
        if old != new:
            out[ref] = ids
    return out


# --- checks ------------------------------------------------------------------------------------------------------------

def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:[/'.-][a-z0-9]+)*", text.lower())


def uncovered(claim: str, parts: list[str]) -> tuple[list[str], list[str]]:
    """(claim language no element quotes, element text that is not in the claim). A part may skip words with ` ... `."""
    words = _words(claim)
    used = [False] * len(words)
    foreign = []
    for part in parts:
        for seg in re.split(r"\s*(?:\.\.\.|\u2026)\s*", part.replace("**", "")):
            w = _words(seg)
            at = [i for i in range(len(words) - len(w) + 1) if words[i:i + len(w)] == w] if w else []
            if w and not at:
                foreign.append(seg)
            for i in at:
                used[i:i + len(w)] = [True] * len(w)
    gaps, run = [], []
    for w, u in [*zip(words, used), ("", True)]:
        if not u:
            run.append(w)
        else:
            if set(run) - GLUE:
                gaps.append(" ".join(run))
            run = []
    return gaps, foreign


def lint_report(root: Path, rep: Report) -> list[Finding]:
    rel = f"{FOLDER}/{rep.path.name}"
    out: list[Finding] = []

    def add(msg: str, severity: str = "error", file: str = rel) -> None:
        out.append(Finding(NAME, f"{rep.number}: {msg}", severity, file=file))

    pat, design = rep.data.get("patent", {}), rep.data.get("design", {})
    if not pat.get("title"):
        add("[patent] needs a title")
    if pat.get("status") not in STATUSES:
        add(f"[patent] status must be one of {', '.join(STATUSES)}")
    elif not (pat.get("status_source") and pat.get("status_checked")):
        add("[patent] needs status_source and status_checked (where the status came from, and when)")
    if not design.get("commit"):
        add(f"[design] has no commit: run `./vibecad patents --stamp {rep.number}`")
    if design.get("uncommitted"):
        add("was made against uncommitted changes, so nobody can check that design out: commit, re-check and stamp it again", "warning")

    for n in rep.independent():
        els = rep.entries.get(n, {}).get("element")
        if not els:
            add(f"claim {n} is independent and needs its [[claim.element]] tables")
            continue
        gaps, foreign = uncovered(rep.claims[n], [str(e.get("claim", "")) for e in els])
        for g in gaps:
            add(f"claim {n}: no element covers \"{g}\"; a skipped limitation can turn a miss into a match")
        for f in foreign:
            add(f"claim {n}: \"{f}\" is not in the claim text")
    for n in rep.claims:
        if rep.whole(n) == UNCHECKED and rep.parents[n]:
            add(f"claim {n} is not checked, and its parent is not ruled out", "warning")
    judged = rep.judged()
    for ident, it in judged.items():
        if it.get("match") in JUDGEMENTS and not it.get("design"):
            add(f"{ident}: say what the design has (design = \"...\")")
        if it.get("match") == UNCLEAR and not it.get("question"):
            add(f"{ident}: is unclear, so say what would decide it (question = \"...\")")
        for ref in it.get("evidence", []):
            if source_of(root, ref) is None:
                add(f"{ident}: evidence {ref!r} is not a requirement, a decision or a file in this project")
    for i, c in enumerate(rep.data.get("change", []), 1):
        for ident, m in c.get("sets", {}).items():
            if ident not in judged or m not in JUDGEMENTS:
                add(f"[[change]] {i}: sets {ident} = {m!r} is not a judgement in this report")
    for ident, r in rep.review.items():
        now = judged.get(ident, {}).get("match", UNCHECKED)
        if now != r["was"]:
            add(f"{ident}: changed by hand from \"{r['was']}\", but the report now says \"{now}\": look at it again", "warning", f"{FOLDER}/{review_file(rep).name}")
    for ref, ids in (changed_sources(root, rep) or {}).items():
        add(f"{ref} changed since {design.get('commit')}: re-check {', '.join(ids)}, then `./vibecad patents --stamp {rep.number}`", "warning")
    return out


def lint(root: Path) -> list[Finding]:
    out: list[Finding] = []
    reports = []
    for f in report_files(root):
        try:
            rep = load(f)
        except PatentError as ex:
            out.append(Finding(NAME, str(ex), file=f"{FOLDER}/{f.name}"))
            continue
        reports.append(rep)
        out += lint_report(root, rep)
        page = f.with_suffix(".html")
        m = EMBED.search(page.read_text(encoding="utf-8")) if page.is_file() else None
        if not m or m[1] != _embedded(page_data(root, rep)):  # only the data: a newer template's page layout is not an error
            out.append(Finding(NAME, f"{page.name} is out of date: run `./vibecad patents`", file=f"{FOLDER}/{page.name}"))
    index = root / FOLDER / "README.md"
    if not out and reports and (not index.is_file() or index.read_text(encoding="utf-8") != index_text(root, reports)):
        out.append(Finding(NAME, "the index is out of date: run `./vibecad patents`", file=f"{FOLDER}/README.md"))
    return out


# --- writing -----------------------------------------------------------------------------------------------------------

def _plain(x: object) -> object:
    """TOML values as JSON: dates become text."""
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_plain(v) for v in x]
    return x.isoformat() if isinstance(x, (datetime.date, datetime.time)) else x


def page_data(root: Path, rep: Report) -> dict:
    from .. import config

    return {
        "number": rep.number, "project": config.load(root).project.name, "patent": _plain(rep.data.get("patent", {})),
        "design": _plain(rep.data.get("design", {})), "order": list(ORDER),
        "claims": [{"n": n, "text": t, "parents": rep.parents[n], **{k: _plain(v) for k, v in rep.entries.get(n, {}).items() if k != "number"}}
                   for n, t in rep.claims.items()],
        "changes": _plain(rep.data.get("change", [])), "notes": _plain(rep.data.get("notes", {})), "review": list(rep.review.values()),
    }


def _embedded(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def page_html(root: Path, rep: Report, token: str = "") -> str:
    page = Path(__file__).with_name("patent_report.html").read_text(encoding="utf-8")
    title = html.escape(f"{rep.number} claim tree")
    return page.replace("@@TITLE@@", title).replace("@@TOKEN@@", token).replace("@@DATA@@", _embedded(page_data(root, rep)))


RESULT_TEXT = {MET: "**Matches as read**", UNCLEAR: "**Needs a closer look**", UNCHECKED: "Not finished", NOT_MET: "No match as read"}


def index_text(root: Path, reports: list[Report]) -> str:
    def row(r: Report) -> str:
        p, d = r.data.get("patent", {}), r.data.get("design", {})
        n = r.result()
        which = [str(c) for c in r.independent() if r.whole(c) == n]
        result = RESULT_TEXT[n] + (f" (claim {', '.join(which)})" if n in (MET, UNCLEAR) else "")
        title = str(p.get("title", "")).replace("|", "\\|")
        design = f"`{d.get('commit', '?')}`" + (f" ({d['version']})" if d.get("version") else "") + f", {d.get('date', '')}"
        return (f"| [{r.number}]({r.number}.html) | {title} | {p.get('status', 'unknown')}, checked {p.get('status_checked', '?')} | {result} | {design} "
                f"| {len(r.review) or ''} |")

    reports = sorted(reports, key=lambda r: (ORDER.index(r.result()), r.number))
    log = ["How the patents were found: [search-log.md](search-log.md).", ""] if (root / FOLDER / "search-log.md").is_file() else []
    return "\n".join([
        "# Patent reports", "", "<!-- Generated by `./vibecad patents` from the reports in this folder. Do not edit. -->", "",
        "An engineering screen, not legal advice: \"no match as read\" does not mean a design is clear to make or sell. Each report names the",
        "design version it was made against. The pages open in a browser (GitHub shows their source instead); `./vibecad patents --edit` opens",
        "them with saving, to change a judgement.", "", *log,
        "| Patent | Title | Status | Result | Design checked | Changed by hand |", "| --- | --- | --- | --- | --- | --- |", *(row(r) for r in reports), ""])


def write(root: Path) -> list[Path]:
    """Every page and the index. Raises PatentError for a report that cannot be read."""
    reports = [load(f) for f in report_files(root)]
    out = []
    for r in reports:
        page = r.path.with_suffix(".html")
        page.write_text(page_html(root, r), encoding="utf-8")
        out.append(page)
    if reports:
        index = root / FOLDER / "README.md"
        index.write_text(index_text(root, reports), encoding="utf-8")
        out.append(index)
    return out


SKELETON = '''# Patent report: see the patent-review skill. The claims go in {number}.claims.txt, word for word.

[patent]
title = ""
url = "https://patents.google.com/patent/{number}"
status = "unknown"          # in force | expired | pending | abandoned | unknown
status_source = ""          # where the status came from; say so if it is not the patent office's own record
status_checked = ""         # YYYY-MM-DD
# expires = ""              # estimated expiry
# priority = ""             # earliest priority date

[design]                    # written by `./vibecad patents --stamp {number}`
# configuration = ""        # the build or variant that was checked, if there is more than one

[notes]
# older_work = ""           # what it is worth as prior art
# not_read = ""             # what was not read: description, drawings, examination history, family
'''


def new(root: Path, number: str) -> list[Path]:
    """An empty report and claims file, stamped with the current design version."""
    if not NUMBER_RE.match(number):
        raise PatentError(f"{number!r} is not a patent number such as US6265984B1")
    f = root / FOLDER / f"{number}.toml"
    if f.exists():
        raise PatentError(f"{f.relative_to(root)} exists already")
    design_version(root)  # refuse before writing anything
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(SKELETON.format(number=number), encoding="utf-8")
    stamp(root, f)
    text = f.with_name(f"{number}.claims.txt")
    if not text.exists():
        text.write_text("", encoding="utf-8")
    return [f, text]


# --- the editor --------------------------------------------------------------------------------------------------------

class _Editor(http.server.BaseHTTPRequestHandler):
    def __init__(self, *a, root: Path, token: str, **k):
        self.root, self.token = root, token
        super().__init__(*a, **k)

    def log_message(self, format, *args):
        pass

    def _local(self) -> bool:
        return self.headers.get("Host", "").rsplit(":", 1)[0] in ("localhost", "127.0.0.1")

    def _report(self) -> Report | None:
        name = self.path.split("?")[0].strip("/").removesuffix(".html")
        return next((load(f) for f in report_files(self.root) if f.stem == name), None)

    def _send(self, code: int, body: str, kind: str = "text/plain") -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if not self._local():
            return self._send(403, "local only")
        try:
            if self.path == "/":
                links = "".join(f'<li><a href="/{f.stem}.html">{f.stem}</a></li>' for f in report_files(self.root))
                return self._send(200, f'<!DOCTYPE html><meta name="viewport" content="width=device-width"><title>Patent reports</title>'
                                       f'<body style="font:18px/1.8 system-ui;margin:32px"><h1>Patent reports</h1><ul>{links}</ul>', "text/html")
            rep = self._report()
            return self._send(200, page_html(self.root, rep, self.token), "text/html") if rep else self._send(404, "no such report")
        except PatentError as ex:
            return self._send(500, str(ex))

    def do_POST(self) -> None:
        # The token is in the page this server sent, and the custom header makes other sites' requests fail: only that page can save.
        if not self._local() or not secrets.compare_digest(self.headers.get("X-Vibecad", "").encode(), self.token.encode()):
            return self._send(403, "open the page from ./vibecad patents --edit")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 2_000_000:
                return self._send(413, "nothing to save, or too much")
            rep = self._report()
            if rep is None:
                return self._send(404, "no such report")
            save_review(rep, json.loads(self.rfile.read(size)))
            write(self.root)
        except (PatentError, ValueError) as ex:
            return self._send(400, str(ex))
        return self._send(200, json.dumps(list(rep.review.values())), "application/json")


def editor(root: Path, port: int) -> http.server.ThreadingHTTPServer:
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(_Editor, root=root, token=secrets.token_urlsafe(16)))


def edit(root: Path, number: str | None, port: int) -> int:
    """Serve the reports on this machine with saving: a changed judgement goes to <number>.review.toml and the pages are remade."""
    if not report_files(root):
        print(f"patents: no reports in {FOLDER}/", file=sys.stderr)
        return 2
    try:
        srv = editor(root, port)
    except OSError as ex:
        print(f"patents: cannot serve on port {port} ({ex.strerror}); choose another with --port", file=sys.stderr)
        return 2
    print(f"patents: http://localhost:{srv.server_address[1]}/{number + '.html' if number else ''} (Ctrl-C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def run(root: Path, a) -> tuple[int | None, list[Finding]]:
    """`./vibecad patents`: (exit code, None to go by the findings; findings)."""
    try:
        if a.new:
            print("wrote " + ", ".join(str(p.relative_to(root)) for p in new(root, a.new)))
            return 0, []
        if a.stamp:
            f = root / FOLDER / f"{a.stamp}.toml"
            if f not in report_files(root):
                raise PatentError(f"no report {FOLDER}/{a.stamp}.toml")
            v = stamp(root, f)
            print(f"{f.name}: design {v['commit']}" + (" with uncommitted changes" if v.get("uncommitted") else ""))
        for p in write(root):
            print(f"wrote {p.relative_to(root)}")
        if a.edit is not None:
            return edit(root, a.edit or None, a.port), []
    except PatentError as ex:
        return None, [Finding(NAME, str(ex))]
    return None, lint(root)
