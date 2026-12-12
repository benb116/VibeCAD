"""Orders and shipments: `docs/orders.toml` is the log, this module lints it and prints the table.

One `[[order]]` per purchase (a board order, a distributor cart, a print job, a fastener bag). `status`
moves ordered -> shipped -> delivered (or cancelled / returned). `spent_usd` totals the orders that were
placed, shipping and tax included; `tools/build check budget` does not read it (budgets are estimates),
but `tools/build orders` shows it next to `sourcing.cost_target_usd`.
"""
from __future__ import annotations

import datetime as dt
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .report import Finding

NAME = "orders"
FILE = "docs/orders.toml"
STATUSES = ("planned", "ordered", "shipped", "delivered", "cancelled", "returned")
PLACED = ("ordered", "shipped", "delivered")


@dataclass
class Order:
    id: str
    vendor: str
    status: str
    what: str = ""
    total_usd: float | None = None
    ordered: str = ""       # YYYY-MM-DD
    expected: str = ""      # YYYY-MM-DD
    delivered: str = ""     # YYYY-MM-DD
    tracking: str = ""      # carrier + number, or a tracking URL
    order_ref: str = ""     # the vendor's order number
    release: str = ""       # the release tag this order builds, if any
    notes: str = ""


def load(root: Path) -> tuple[list[Order], list[Finding]]:
    f = root / FILE
    if not f.exists():
        return [], []
    try:
        data = tomllib.loads(f.read_text())
    except tomllib.TOMLDecodeError as e:
        return [], [Finding(NAME, f"{FILE}: {e}")]
    out: list[Order] = []
    findings: list[Finding] = []
    seen: set[str] = set()
    fields = set(Order.__dataclass_fields__)
    for i, raw in enumerate(data.get("order", []), 1):
        where = f"{FILE} order #{i} ({raw.get('id', '?')})"
        extra = set(raw) - fields
        if extra:
            findings.append(Finding(NAME, f"{where}: unknown keys {sorted(extra)}"))
        if not raw.get("id") or not raw.get("vendor") or not raw.get("status"):
            findings.append(Finding(NAME, f"{where}: id, vendor and status are required"))
            continue
        o = Order(**{k: v for k, v in raw.items() if k in fields})
        if o.id in seen:
            findings.append(Finding(NAME, f"{where}: duplicate id"))
        seen.add(o.id)
        if o.status not in STATUSES:
            findings.append(Finding(NAME, f"{where}: status {o.status!r}; known: {', '.join(STATUSES)}"))
        for k in ("ordered", "expected", "delivered"):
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
        if o.status in PLACED and o.total_usd is None:
            findings.append(Finding(NAME, f"{where}: placed order has no total_usd", "warning"))
        out.append(o)
    return out, findings


def check(root: Path) -> list[Finding]:
    return load(root)[1]


def spent_usd(orders: list[Order]) -> float:
    return sum(o.total_usd or 0.0 for o in orders if o.status in PLACED)


def table(root: Path, cfg: Config) -> str:
    orders, _ = load(root)
    if not orders:
        return f"No orders yet ({FILE})."
    rows = ["| id | vendor | status | total | ordered | expected | delivered | tracking | what |", "|---|---|---|---|---|---|---|---|---|"]
    for o in orders:
        t = f"${o.total_usd:.2f}" if o.total_usd is not None else ""
        rows.append(f"| {o.id} | {o.vendor} | {o.status} | {t} | {o.ordered} | {o.expected} | {o.delivered} | {o.tracking} | {o.what} |")
    total = spent_usd(orders)
    line = f"Spent on placed orders: ${total:.2f}"
    if cfg.sourcing.cost_target_usd:
        line += f" of a ${cfg.sourcing.cost_target_usd:g} target"
    open_ = [o.id for o in orders if o.status in ("ordered", "shipped")]
    if open_:
        line += f". In transit: {', '.join(open_)}"
    return "\n".join([*rows, "", line + "."])
