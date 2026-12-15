"""Orders and shipments: `docs/orders/index.csv` is the log (one row per purchase), this module lints it and prints the table.

    docs/orders/index.csv           one row per order: id, vendor, status, dates, tracking, costs, and the order's file
    docs/orders/O1-jlcpcb-boards.csv  what was in that order, in whatever format suits it (CSV, a vendor's cart export, a note)

`status` moves planned -> ordered -> shipped -> delivered (or cancelled / returned). `total_usd` is the invoice total,
shipping and tax included; when it is empty and the order file is a CSV with `qty` and `unit_usd` columns, the total is
computed from the lines. `spent_usd` totals the orders that were placed; `./vibecad check budget` does not read it (budgets
are estimates), but `./vibecad orders` shows it next to `sourcing.cost_target_usd`.

An order file may be anything. Only a CSV is read, and only for the columns it has among `qty`, `unit_usd` (to compare with
the total) and `mpn` (to see which BOM lines have been bought). Receipts are not kept here.
"""
from __future__ import annotations

import csv
import datetime as dt
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config
from .report import Finding

NAME = "orders"
DIR = "docs/orders"
INDEX = f"{DIR}/index.csv"
LEGACY = "docs/orders.toml"
STATUSES = ("planned", "ordered", "shipped", "delivered", "cancelled", "returned")
PLACED = ("ordered", "shipped", "delivered")
COLUMNS = ("id", "vendor", "status", "description", "ordered", "expected", "delivered", "tracking", "order_ref",
           "release", "shipping_usd", "tax_usd", "total_usd", "file")
REQUIRED = ("id", "vendor", "status")
MONEY = ("shipping_usd", "tax_usd", "total_usd")
DATES = ("ordered", "expected", "delivered")
NOT_ORDER_FILES = {"index.csv", "readme.md"}


@dataclass
class Order:
    id: str
    vendor: str
    status: str
    description: str = ""
    ordered: str = ""       # YYYY-MM-DD
    expected: str = ""      # YYYY-MM-DD
    delivered: str = ""     # YYYY-MM-DD
    tracking: str = ""      # carrier + number, or a tracking URL
    order_ref: str = ""     # the vendor's order number
    release: str = ""       # the release tag this order builds, if any
    shipping_usd: float | None = None
    tax_usd: float | None = None
    total_usd: float | None = None   # invoice total; computed from the lines when empty
    file: str = ""          # the order's file in docs/orders/ (default: the one starting with `<id>-`)
    path: Path | None = None
    lines_usd: float | None = None   # sum of qty x unit_usd of the order file, when it has both columns
    mpns: set[str] = field(default_factory=set)


def _num(v: str) -> float | None:
    v = (v or "").strip().lstrip("$").replace(",", "")
    return float(v) if v else None


def _find_file(d: Path, o: Order) -> Path | None:
    if o.file:
        return d / o.file
    for p in sorted(d.iterdir()):
        if p.is_file() and p.name.lower() not in NOT_ORDER_FILES and (p.name.startswith(o.id + "-") or p.stem == o.id):
            return p
    return None


def _read_lines(o: Order, findings: list[Finding], where: str) -> None:
    """Fill lines_usd and mpns from a CSV order file; any other format is only checked for existing."""
    if o.path is None or o.path.suffix.lower() != ".csv":
        return
    try:
        with o.path.open(newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        findings.append(Finding(NAME, f"{where}: cannot read {o.path.name}: {e}", "warning"))
        return
    cols = {(c or "").strip().lower(): c for c in (rows[0] if rows else {})}
    if "mpn" in cols:
        o.mpns = {(r.get(cols["mpn"]) or "").strip() for r in rows} - {""}
    if "unit_usd" in cols:
        total, qty_col = 0.0, cols.get("qty")
        try:
            for r in rows:
                u = _num(r.get(cols["unit_usd"]) or "")
                if u is not None:
                    total += u * (_num(r.get(qty_col) or "1") or 1 if qty_col else 1)
            o.lines_usd = total
        except ValueError:
            findings.append(Finding(NAME, f"{where}: {o.path.name} has a qty or unit_usd that is not a number", "warning"))


def load(root: Path) -> tuple[list[Order], list[Finding]]:
    findings: list[Finding] = []
    d, f = root / DIR, root / INDEX
    if (root / LEGACY).exists():
        findings.append(Finding(NAME, f"{LEGACY} is the old log and is no longer read; move its orders to {INDEX} "
                                      "(one row per order, see docs/orders/README.md)", "warning"))
    if not f.exists():
        return [], findings
    try:
        with f.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            header = [(h or "").strip() for h in (reader.fieldnames or [])]
            rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in reader]
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        return [], [*findings, Finding(NAME, f"{INDEX}: {e}")]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        return [], [*findings, Finding(NAME, f"{INDEX}: header lacks {missing}; columns are {', '.join(COLUMNS)}")]
    extra = [h for h in header if h not in COLUMNS]
    if extra:
        findings.append(Finding(NAME, f"{INDEX}: unknown columns {extra}", "warning"))
    out: list[Order] = []
    seen: set[str] = set()
    claimed: set[Path] = set()
    for i, raw in enumerate(rows, 1):
        where = f"{INDEX} order #{i} ({raw.get('id') or '?'})"
        if not any(raw.values()):
            continue
        if not all(raw.get(c) for c in REQUIRED):
            findings.append(Finding(NAME, f"{where}: id, vendor and status are required"))
            continue
        kw = {k: v for k, v in raw.items() if k in COLUMNS}
        bad_money = False
        for k in MONEY:
            try:
                kw[k] = _num(kw.get(k, ""))
            except ValueError:
                findings.append(Finding(NAME, f"{where}: {k} {raw.get(k)!r} is not a number"))
                kw[k], bad_money = None, True
        o = Order(**kw)
        if o.id in seen:
            findings.append(Finding(NAME, f"{where}: duplicate id"))
        seen.add(o.id)
        if not re.fullmatch(r"[A-Za-z0-9_.]+", o.id):
            findings.append(Finding(NAME, f"{where}: id may hold letters, digits, `_` and `.` only (it starts the order file's name)"))
        if o.status not in STATUSES:
            findings.append(Finding(NAME, f"{where}: status {o.status!r}; known: {', '.join(STATUSES)}"))
        for k in DATES:
            v = getattr(o, k)
            if v:
                try:
                    dt.date.fromisoformat(v)
                except ValueError:
                    findings.append(Finding(NAME, f"{where}: {k} {v!r} is not YYYY-MM-DD"))
        if o.status in PLACED and not o.ordered:
            findings.append(Finding(NAME, f"{where}: status {o.status} needs an `ordered` date"))
        if o.status == "delivered" and not o.delivered:
            findings.append(Finding(NAME, f"{where}: delivered order needs a `delivered` date"))
        if d.is_dir():
            o.path = _find_file(d, o)
        if o.file and (o.path is None or not o.path.is_file()):
            findings.append(Finding(NAME, f"{where}: file {o.file!r} is not in {DIR}/"))
            o.path = None
        elif o.path is not None and not o.path.is_file():
            o.path = None
        if o.path is not None:
            claimed.add(o.path.resolve())
            _read_lines(o, findings, where)
        if o.total_usd is None and o.lines_usd is not None:
            o.total_usd = round(o.lines_usd + (o.shipping_usd or 0) + (o.tax_usd or 0), 2)
        elif o.total_usd is not None and o.lines_usd is not None and not bad_money:
            calc = o.lines_usd + (o.shipping_usd or 0) + (o.tax_usd or 0)
            if abs(calc - o.total_usd) > 0.01:
                findings.append(Finding(NAME, f"{where}: lines {o.lines_usd:.2f} + shipping + tax = {calc:.2f}, but total_usd is "
                                              f"{o.total_usd:.2f} (discounts or a missing line?)", "warning"))
        if o.status in PLACED and o.total_usd is None:
            findings.append(Finding(NAME, f"{where}: placed order has no total_usd", "warning"))
        out.append(o)
    if d.is_dir():
        for p in sorted(d.iterdir()):
            if p.is_file() and p.name.lower() not in NOT_ORDER_FILES and p.resolve() not in claimed:
                findings.append(Finding(NAME, f"{DIR}/{p.name} belongs to no order in {INDEX} (name it `<id>-...` or set `file`)", "warning"))
    findings += _coverage(root, out)
    return out, findings


def _coverage(root: Path, orders: list[Order]) -> list[Finding]:
    """BOM lines no placed order has an `mpn` for. Only when some order file lists MPNs, and only a warning:
    parts can be bought in ways the log does not know."""
    placed = [o for o in orders if o.status in PLACED]
    if not any(o.mpns for o in placed):
        return []
    from .sourcing import bom as bom_mod
    bought = set().union(*(o.mpns for o in placed))
    missing = sorted({(r.get("MPN") or "").strip() for r in bom_mod.read_bom(root)} - bought - {""})
    return [Finding(NAME, f"BOM part {m} is in no placed order's file", "warning") for m in missing]


def check(root: Path) -> list[Finding]:
    return load(root)[1]


def spent_usd(orders: list[Order]) -> float:
    return sum(o.total_usd or 0.0 for o in orders if o.status in PLACED)


def table(root: Path, cfg: Config) -> str:
    orders, _ = load(root)
    if not orders:
        return f"No orders yet ({INDEX})."
    rows = ["| id | vendor | status | total | ordered | expected | delivered | tracking | description | file |", "|---|---|---|---|---|---|---|---|---|---|"]
    for o in orders:
        t = f"${o.total_usd:.2f}" if o.total_usd is not None else ""
        rows.append(f"| {o.id} | {o.vendor} | {o.status} | {t} | {o.ordered} | {o.expected} | {o.delivered} | {o.tracking} | "
                    f"{o.description} | {o.path.name if o.path else ''} |")
    total = spent_usd(orders)
    line = f"Spent on placed orders: ${total:.2f}"
    if cfg.sourcing.cost_target_usd:
        line += f" of a ${cfg.sourcing.cost_target_usd:g} target"
    open_ = [o.id for o in orders if o.status in ("ordered", "shipped")]
    if open_:
        line += f". In transit: {', '.join(open_)}"
    return "\n".join([*rows, "", line + "."])


def migrate_legacy(legacy_toml: Path, root: Path) -> int:
    """Turn the entries of an old `docs/orders.toml` (copy at `legacy_toml`) into rows of docs/orders/index.csv.
    Returns how many were written; an existing index.csv is left alone."""
    f = root / INDEX
    try:
        entries = tomllib.loads(legacy_toml.read_text()).get("order", [])
    except (OSError, tomllib.TOMLDecodeError):
        return 0
    if not entries or f.exists():
        return 0
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for e in entries:
            row = dict(e)
            what, notes = e.get("what", ""), e.get("notes", "")
            row["description"] = f"{what} ({notes})" if what and notes else what or notes
            w.writerow(row)
    return len(entries)
