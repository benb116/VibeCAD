"""Shipment tracking: the latest carrier status of the orders in `docs/orders/index.csv` that are on their way.

    ./vibecad track              print each open order's latest status (ordered or shipped, with a `tracking` value)
    ./vibecad track --update     also move `status` to shipped / delivered and fill `delivered` in index.csv

The lookup goes through Ship24, an aggregator that detects the carrier from the number and has a free plan (a few shipments
a month, which is plenty for a hardware project; check the current limit at ship24.com/pricing). It needs an API key in
`SHIP24_API_KEY` (docs/orders/README.md); without one the command says so and does nothing, like `bom-refresh` without keys.
Only the number is sent (never the project, vendor or description). Each lookup registers the number with Ship24, so
`delivered` and `cancelled` orders are never looked up again.

The `tracking` column is free text: `DHL 1234567890`, a bare number, or a carrier's tracking URL. `parse_number` finds the
number in it. Stdlib only; the HTTP call is injectable for tests. Written from Ship24's public API description and not yet
run against the live service.
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import re
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

from . import orders as orders_mod
from ..report import Finding
from ..sourcing.providers import Http, SourcingError, urllib_http

NAME = "track"
KEY_ENV = "SHIP24_API_KEY"
API = "https://api.ship24.com/public/v1/trackers/track"
OPEN = ("ordered", "shipped")
URL_PARAMS = ("tracknum", "trackingnumber", "tracking_number", "trackingnumbers", "tracknumbers", "tlabels", "tracking", "number", "nums", "id")

# Ship24 statusMilestone -> the order status it implies (None: leave the order's status alone)
MILESTONE_STATUS = {"delivered": "delivered", "in_transit": "shipped", "out_for_delivery": "shipped",
                    "failed_attempt": "shipped", "available_for_pickup": "shipped", "exception": "shipped"}


@dataclass
class Status:
    number: str
    milestone: str = "unknown"          # Ship24's statusMilestone, e.g. in_transit, delivered
    detail: str = ""                    # the latest event's text
    when: str = ""                      # that event's time, as Ship24 gives it
    location: str = ""
    eta: str = ""                       # estimated delivery date, if the carrier gives one
    delivered_on: str = ""              # YYYY-MM-DD, when milestone is delivered
    events: list[dict] = field(default_factory=list)


def parse_number(text: str) -> str:
    """The tracking number in a `tracking` cell: a URL's tracking parameter or last path part, else the last token of 8+
    letters/digits that has a digit ("DHL 1234567890" -> "1234567890"). "" when there is none."""
    text = (text or "").strip()
    if not text:
        return ""
    if re.match(r"https?://", text, re.I):
        u = urllib.parse.urlparse(text)
        q = {k.lower(): v[0] for k, v in urllib.parse.parse_qs(u.query + "&" + u.fragment).items() if v}
        for k in URL_PARAMS:
            if q.get(k):
                return re.split(r"[,\s]", q[k])[0]
        text = u.path.rstrip("/").rsplit("/", 1)[-1] or text
    tokens = [t for t in re.split(r"[\s:#]+", text) if re.fullmatch(r"[A-Za-z0-9-]{8,}", t) and re.search(r"\d", t)]
    return tokens[-1] if tokens else ""


def lookup(number: str, key: str, http: Http = urllib_http) -> Status:
    data = http("POST", API, {"Authorization": f"Bearer {key}"}, {"trackingNumber": number})
    trackings = (data.get("data") or {}).get("trackings") or []
    if not trackings:
        raise SourcingError(f"Ship24 returned no tracking for {number}")
    t = trackings[0]
    ship = t.get("shipment") or {}
    events = sorted(t.get("events") or [], key=lambda e: e.get("occurrenceDatetime") or "", reverse=True)
    last = events[0] if events else {}
    s = Status(number, ship.get("statusMilestone") or "unknown", last.get("status") or "", last.get("occurrenceDatetime") or "",
               last.get("location") or "", ((ship.get("delivery") or {}).get("estimatedDeliveryDate") or "")[:10], events=events)
    if s.milestone == "delivered":
        s.delivered_on = (ship.get("delivery") or {}).get("actualDeliveryDate", "") or s.when
        s.delivered_on = s.delivered_on[:10]
    return s


def _update_index(root: Path, changes: dict[str, dict[str, str]]) -> None:
    """Rewrite index.csv with `changes` ({order id: {column: value}}), keeping the header and column order."""
    f = root / orders_mod.INDEX
    with f.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        header = list(reader.fieldnames or [])
        rows = list(reader)
    for r in rows:
        r.update(changes.get((r.get("id") or "").strip(), {}))
    with f.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def run(root: Path, update: bool = False, env: Mapping[str, str] | None = None, http: Http = urllib_http,
        out: Callable[[str], None] = print) -> list[Finding]:
    env = os.environ if env is None else env
    orders, findings = orders_mod.load(root)
    findings = [f for f in findings if f.severity == "error"]
    todo = [o for o in orders if o.status in OPEN and o.tracking]
    for o in orders:
        if o.status in OPEN and not o.tracking:
            out(f"{o.id} ({o.vendor}): no tracking value yet")
    if not todo:
        out("No open orders with tracking.")
        return findings
    key = env.get(KEY_ENV, "").strip()
    if not key:
        out(f"{len(todo)} open order(s) with tracking, but {KEY_ENV} is not set: nothing looked up (docs/orders/README.md).")
        return [*findings, Finding(NAME, f"{KEY_ENV} is not set, so shipment status was not looked up", "warning")]
    rows = ["| id | vendor | tracking | status | latest | where | est. delivery |", "|---|---|---|---|---|---|---|"]
    changes: dict[str, dict[str, str]] = {}
    for o in todo:
        number = parse_number(o.tracking)
        if not number:
            findings.append(Finding(NAME, f"{o.id}: no tracking number found in {o.tracking!r}", "warning"))
            continue
        try:
            s = lookup(number, key, http)
        except SourcingError as e:
            findings.append(Finding(NAME, f"{o.id}: {e}", "warning"))
            continue
        latest = f"{s.detail} ({s.when[:10]})" if s.detail else ""
        rows.append(f"| {o.id} | {o.vendor} | {number} | {s.milestone} | {latest} | {s.location} | {s.eta} |")
        new = MILESTONE_STATUS.get(s.milestone)
        ch: dict[str, str] = {}
        if new and new != o.status:
            ch["status"] = new
        if s.milestone == "delivered" and not o.delivered:
            ch["delivered"] = s.delivered_on or dt.date.today().isoformat()
        if s.eta and not o.expected and s.milestone != "delivered":
            ch["expected"] = s.eta
        if ch:
            changes[o.id] = ch
    out("\n".join(rows))
    for oid, ch in changes.items():
        out(f"{oid}: " + ", ".join(f"{k} -> {v}" for k, v in ch.items()) + ("" if update else "  (run with --update to record)"))
    if update and changes:
        _update_index(root, changes)
        out(f"updated {orders_mod.INDEX}")
    return findings
