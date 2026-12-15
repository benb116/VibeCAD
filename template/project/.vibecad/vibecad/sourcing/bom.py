"""BOM checks: every line has an MPN (offline), and every MPN is buyable, in stock and within budget (online)."""
from __future__ import annotations

import csv
import json
from dataclasses import asdict
from datetime import date
from pathlib import Path

from .. import layout
from ..config import Config
from ..report import Finding
from .providers import PROVIDERS, MissingCredentials, Offer, Provider, SourcingError

LOW_STOCK_FACTOR = 10  # warn when stock is under this many builds' worth


def read_bom(root: Path) -> list[dict]:
    f = layout.generated(root, "electrical") / "bom.csv"
    if not f.is_file():
        return []
    with f.open(newline="") as fh:
        return [r for r in csv.DictReader(fh) if (r.get("Refs") or r.get("Reference"))]


def _qty(row: dict) -> int:
    try:
        return int(float(row.get("Qty") or 1))
    except ValueError:
        return 1


def check_mpns(root: Path, strict: bool = False) -> list[Finding]:
    """Offline: BOM lines without an MPN cannot be bought. Fix the `MPN` field on the symbol."""
    rows = read_bom(root)
    return [Finding("bom", f"{r.get('Refs') or r.get('Reference')} ({r.get('Value', '?')}, {r.get('Footprint', '?')}) has no MPN; "
                    "pick a part (part-selection skill) and set the MPN field in the schematic",
                    "error" if strict else "warning")
            for r in rows if not (r.get("MPN") or "").strip()]


def make_providers(names: list[str], **kw) -> list[Provider]:
    """Providers for the configured distributors. Link-only ones (adafruit, amazon, mcmaster, misumi) have no lookup and are left out."""
    return [PROVIDERS[n](**kw) for n in names if n in PROVIDERS]


def search(mpn: str, qty: int, providers: list[Provider]) -> tuple[list[Offer], list[Finding]]:
    """Look one MPN up at each provider (no BOM needed). A provider without keys or that fails is a warning."""
    offers: list[Offer] = []
    findings: list[Finding] = []
    for p in providers:
        try:
            offers += p.lookup(mpn, qty)
        except MissingCredentials as e:
            findings.append(Finding("part-search", f"skipping {p.name}: {e}", "warning"))
        except SourcingError as e:
            findings.append(Finding("part-search", f"{p.name}: lookup failed: {e}", "warning"))
    if not offers and not findings:
        findings.append(Finding("part-search", f"{mpn}: no offers found; check the MPN", "warning"))
    return offers, findings


def search_table(offers: list[Offer], qty: int) -> str:
    out = [f"| Distributor | Part no. | Stock | Unit price at {qty} | Lifecycle | Link |", "| --- | --- | ---: | ---: | --- | --- |"]
    for o in sorted(offers, key=lambda o: (o.unit_price_usd is None, o.unit_price_usd or 0)):
        price = f"${o.unit_price_usd:.4f}" if o.unit_price_usd is not None else "?"
        out.append(f"| {o.distributor} | {o.spn} | {o.stock} | {price} | {o.lifecycle or '?'} | {o.url} |")
    return "\n".join(out)


def refresh(root: Path, cfg: Config, providers: list[Provider] | None = None) -> list[Finding]:
    """Online: query each configured distributor for each MPN; write build/sourcing/bom-status.{json,md}."""
    providers = providers if providers is not None else make_providers(cfg.sourcing.distributors)
    builds = cfg.sourcing.build_quantity
    findings: list[Finding] = []
    skipped: set[str] = set()
    lines = []
    for row in read_bom(root):
        mpn = (row.get("MPN") or "").strip()
        refs = row.get("Refs") or row.get("Reference") or "?"
        if not mpn:
            continue
        need = _qty(row) * builds
        offers: list[Offer] = []
        failed = False
        for p in providers:
            if p.name in skipped:
                continue
            try:
                offers += p.lookup(mpn, need)
            except MissingCredentials as e:
                skipped.add(p.name)
                findings.append(Finding("bom-stock", f"skipping {p.name}: {e}", "warning"))
            except SourcingError as e:
                failed = True
                findings.append(Finding("bom-stock", f"{mpn}: lookup failed: {e}", "warning"))
        lines.append({"refs": refs, "mpn": mpn, "need": need, "offers": [asdict(o) for o in offers]})
        # a lookup that errored says nothing about stock: don't report the part as missing
        if offers or not failed:
            findings += _judge(mpn, refs, need, offers, len(providers) > len(skipped))
    total, priced = _total(lines)
    target = cfg.sourcing.cost_target_usd
    if target is not None and priced and total > target:
        findings.append(Finding("bom-stock", f"parts cost ${total:.2f} for {builds} build(s) exceeds the ${target:.2f} target "
                                "(counts the cheapest in-stock offer per line, parts with a price only)", "warning"))
    out = root / "build" / "sourcing"
    out.mkdir(parents=True, exist_ok=True)
    (out / "bom-status.json").write_text(json.dumps({"date": date.today().isoformat(), "builds": builds, "lines": lines,
                                                    "parts_cost_usd": round(total, 2)}, indent=2))
    (out / "bom-status.md").write_text(_markdown(lines, total, builds))
    print(f"wrote {(out / 'bom-status.md').relative_to(root)}")
    return findings


def _judge(mpn, refs, need, offers, any_provider) -> list[Finding]:
    if not any_provider:
        return []
    if not offers:
        return [Finding("bom-stock", f"{mpn} ({refs}) not found at any configured distributor; check the MPN")]
    buyable = [o for o in offers if o.stock >= need]
    if not buyable:
        best = max(o.stock for o in offers)
        return [Finding("bom-stock", f"{mpn} ({refs}) needs {need} but the best stock is {best} ({_where(offers)})")]
    out = []
    if max(o.stock for o in buyable) < need * LOW_STOCK_FACTOR:
        out.append(Finding("bom-stock", f"{mpn} ({refs}) is low on stock: {max(o.stock for o in buyable)} for {need} needed", "warning"))
    for o in buyable:
        if o.lifecycle in ("nrnd", "eol", "obsolete"):
            out.append(Finding("bom-stock", f"{mpn} ({refs}) is {o.lifecycle.upper()} at {o.distributor}; name an alternate", "warning"))
    return out


def _where(offers):
    return ", ".join(f"{o.distributor}: {o.stock}" for o in offers)


def _cheapest(offers: list[Offer], need: int) -> float | None:
    prices = [o.unit_price_usd for o in offers if o.stock >= need and o.unit_price_usd is not None]
    return min(prices) if prices else None


def _total(lines) -> tuple[float, bool]:
    total, priced = 0.0, False
    for ln in lines:
        p = _cheapest([Offer(**o) for o in ln["offers"]], ln["need"])
        if p is not None:
            total += p * ln["need"]
            priced = True
    return total, priced


def _markdown(lines, total, builds) -> str:
    out = [f"# BOM sourcing status ({date.today().isoformat()}, {builds} build(s))", "",
           "| Refs | MPN | Need | Offers (stock @ unit price) |", "| --- | --- | --- | --- |"]
    for ln in lines:
        offs = "; ".join(f"{o['distributor']} {o['spn']}: {o['stock']} @ "
                         f"{'$%.4f' % o['unit_price_usd'] if o['unit_price_usd'] is not None else '?'}"
                         f"{' ' + o['lifecycle'].upper() if o['lifecycle'] in ('nrnd', 'eol', 'obsolete') else ''}"
                         for o in ln["offers"]) or "none found"
        out.append(f"| {ln['refs']} | {ln['mpn']} | {ln['need']} | {offs} |")
    out += ["", f"Parts cost (cheapest in-stock offer per line): ${total:.2f}", ""]
    return "\n".join(out)
