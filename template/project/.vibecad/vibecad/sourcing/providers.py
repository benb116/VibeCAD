"""Distributor lookups by manufacturer part number (MPN). Stdlib only; HTTP is injectable for tests.

LCSC/JLCPCB uses the keyless community jlcsearch API (https://docs.tscircuit.com/web-apis/jlcsearch-api).
DigiKey (Product Information v4), Mouser (Search API) and Octopart (Nexar GraphQL) need your own API keys in the environment:
see docs/vendors/sourcing.md. A provider without credentials is skipped with a warning, never a failure.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable

Http = Callable[[str, str, dict, dict | str | None], dict]  # (method, url, headers, body) -> parsed JSON


class SourcingError(Exception):
    """Lookup failed (network, auth, unexpected response). Reported as a warning."""


class MissingCredentials(SourcingError):
    pass


@dataclass
class Offer:
    distributor: str
    mpn: str
    spn: str = ""  # distributor part number
    stock: int = 0
    unit_price_usd: float | None = None  # at the requested quantity
    lifecycle: str = ""  # "" | active | nrnd | eol | obsolete (best effort)
    note: str = ""  # e.g. "JLCPCB basic part"
    url: str = ""


def urllib_http(method: str, url: str, headers: dict, body: dict | str | None) -> dict:
    data = None
    if isinstance(body, dict):
        data = json.dumps(body).encode()
        headers = {**headers, "Content-Type": "application/json"}
    elif isinstance(body, str):
        data = body.encode()
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except Exception as e:  # network, HTTP status, bad JSON
        raise SourcingError(f"{method} {url.split('?')[0]}: {e}") from e


def _price_at(breaks: list[tuple[int, float]], qty: int) -> float | None:
    """Unit price from (break_qty, price) pairs: the largest break not above qty, else the smallest break."""
    breaks = sorted(breaks)
    if not breaks:
        return None
    best = breaks[0][1]
    for q, p in breaks:
        if q <= qty:
            best = p
    return best


def _money(s) -> float | None:
    m = re.search(r"[\d.,]+", str(s).replace(",", "")) if s not in (None, "") else None
    return float(m.group()) if m else None


class Provider:
    name = ""

    def __init__(self, http: Http = urllib_http, env: dict | None = None):
        self.http = http
        self.env = os.environ if env is None else env

    def lookup(self, mpn: str, qty: int) -> list[Offer]:
        raise NotImplementedError

    def _need(self, *keys: str) -> list[str]:
        missing = [k for k in keys if not self.env.get(k)]
        if missing:
            raise MissingCredentials(f"{self.name}: set {', '.join(missing)} (see docs/vendors/sourcing.md)")
        return [self.env[k] for k in keys]


class Lcsc(Provider):
    """LCSC / JLCPCB parts via jlcsearch. `JLCSEARCH_URL` overrides the host (self-hosted mirror)."""

    name = "lcsc"

    def lookup(self, mpn, qty):
        base = self.env.get("JLCSEARCH_URL", "https://jlcsearch.tscircuit.com")
        q = urllib.parse.urlencode({"search": mpn, "limit": 10, "full": "true"})
        data = self.http("GET", f"{base}/components/list.json?{q}", {}, None)
        out = []
        for c in data.get("components", []):
            if str(c.get("mfr", "")).lower() != mpn.lower() and str(c.get("lcsc", "")) != mpn.lstrip("C"):
                continue  # search is fuzzy: keep exact MPN (or LCSC number) matches only
            breaks = _price_breaks(c.get("price"))
            kind = "basic" if c.get("is_basic") else "preferred" if c.get("is_preferred") else "extended"
            out.append(Offer("lcsc", mpn, f"C{c['lcsc']}", int(c.get("stock") or 0), _price_at(breaks, qty),
                             note=f"JLCPCB {kind} part", url=f"https://lcsc.com/product-detail/C{c['lcsc']}.html"))
        return out


def _price_breaks(price) -> list[tuple[int, float]]:
    """jlcsearch gives a single price string, or (with full=true) a JSON list of {qFrom, price}."""
    if isinstance(price, str) and price.startswith("["):
        try:
            price = json.loads(price)
        except ValueError:
            return []
    if isinstance(price, list):
        return [(int(b.get("qFrom") or 1), float(b["price"])) for b in price if "price" in b]
    p = _money(price)
    return [(1, p)] if p is not None else []


class DigiKey(Provider):
    """DigiKey Product Information API v4 (client-credentials OAuth). DIGIKEY_CLIENT_ID / DIGIKEY_CLIENT_SECRET."""

    name = "digikey"

    def lookup(self, mpn, qty):
        cid, secret = self._need("DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET")
        base = self.env.get("DIGIKEY_API_URL", "https://api.digikey.com")
        tok = self.http("POST", f"{base}/v1/oauth2/token", {"Content-Type": "application/x-www-form-urlencoded"},
                        urllib.parse.urlencode({"client_id": cid, "client_secret": secret, "grant_type": "client_credentials"}))
        hdr = {"Authorization": f"Bearer {tok.get('access_token', '')}", "X-DIGIKEY-Client-Id": cid,
               "X-DIGIKEY-Locale-Site": "US", "X-DIGIKEY-Locale-Currency": "USD"}
        data = self.http("POST", f"{base}/products/v4/search/keyword", hdr, {"Keywords": mpn, "Limit": 10})
        out = []
        for p in data.get("Products", []):
            if str(p.get("ManufacturerProductNumber", "")).lower() != mpn.lower():
                continue
            var = (p.get("ProductVariations") or [{}])[0]
            breaks = [(int(b["BreakQuantity"]), float(b["UnitPrice"])) for b in var.get("StandardPricing", [])]
            status = str((p.get("ProductStatus") or {}).get("Status", ""))
            out.append(Offer("digikey", mpn, var.get("DigiKeyProductNumber", ""), int(p.get("QuantityAvailable") or 0),
                             _price_at(breaks, qty) or p.get("UnitPrice"), _lifecycle(status), url=p.get("ProductUrl", "")))
        return out


class Mouser(Provider):
    """Mouser Search API v1. MOUSER_API_KEY."""

    name = "mouser"

    def lookup(self, mpn, qty):
        (key,) = self._need("MOUSER_API_KEY")
        base = self.env.get("MOUSER_API_URL", "https://api.mouser.com")
        data = self.http("POST", f"{base}/api/v1/search/partnumber?apiKey={urllib.parse.quote(key)}", {},
                         {"SearchByPartRequest": {"mouserPartNumber": mpn, "partSearchOptions": "Exact"}})
        if data.get("Errors"):
            raise SourcingError(f"mouser: {data['Errors'][0].get('Message', data['Errors'][0])}")
        out = []
        for p in (data.get("SearchResults") or {}).get("Parts", []):
            if str(p.get("ManufacturerPartNumber", "")).lower() != mpn.lower():
                continue
            breaks = [(int(b["Quantity"]), _money(b["Price"])) for b in p.get("PriceBreaks", []) if _money(b.get("Price")) is not None]
            m = re.search(r"\d+", str(p.get("AvailabilityInStock") or p.get("Availability") or "").replace(",", ""))
            out.append(Offer("mouser", mpn, p.get("MouserPartNumber", ""), int(m.group()) if m else 0,
                             _price_at(breaks, qty), _lifecycle(str(p.get("LifecycleStatus", ""))), url=p.get("ProductDetailUrl", "")))
        return out


class Octopart(Provider):
    """Octopart through the Nexar GraphQL API (client-credentials OAuth): one lookup, offers from many sellers.

    NEXAR_CLIENT_ID / NEXAR_CLIENT_SECRET. `NEXAR_API_URL` and `NEXAR_TOKEN_URL` override the endpoints.
    Each seller's offer becomes an `Offer` named `octopart:<seller>`. Written from Nexar's public docs and not
    run against the live API: check a first lookup by hand (`./vibecad part-search MPN`).
    """

    name = "octopart"
    QUERY = (
        "query($q: String!) { supSearchMpn(q: $q, limit: 5) { results { part { mpn manufacturer { name } "
        "specs { attribute { shortname } displayValue } "
        "sellers(authorizedOnly: true) { company { name } offers { sku inventoryLevel clickUrl "
        "prices { quantity price currency } } } } } } }"
    )

    def lookup(self, mpn, qty):
        cid, secret = self._need("NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET")
        tok = self.http("POST", self.env.get("NEXAR_TOKEN_URL", "https://identity.nexar.com/connect/token"),
                        {"Content-Type": "application/x-www-form-urlencoded"},
                        urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": cid,
                                                "client_secret": secret, "scope": "supply.domain"}))
        if not tok.get("access_token"):
            raise SourcingError("octopart: no access token from Nexar (check NEXAR_CLIENT_ID / NEXAR_CLIENT_SECRET)")
        data = self.http("POST", self.env.get("NEXAR_API_URL", "https://api.nexar.com/graphql"),
                         {"Authorization": f"Bearer {tok['access_token']}"},
                         {"query": self.QUERY, "variables": {"q": mpn}})
        if data.get("errors"):
            raise SourcingError(f"octopart: {data['errors'][0].get('message', data['errors'][0])}")
        out = []
        results = ((data.get("data") or {}).get("supSearchMpn") or {}).get("results") or []
        for r in results:
            part = r.get("part") or {}
            if str(part.get("mpn", "")).lower() != mpn.lower():
                continue  # search is fuzzy: exact MPN only
            life = _lifecycle(" ".join(str(sp.get("displayValue", "")) for sp in part.get("specs") or []
                                       if "lifecycle" in str((sp.get("attribute") or {}).get("shortname", "")).lower()))
            for seller in part.get("sellers") or []:
                company = (seller.get("company") or {}).get("name", "?")
                for o in seller.get("offers") or []:
                    breaks = [(int(b["quantity"]), float(b["price"])) for b in o.get("prices") or []
                              if b.get("currency", "USD") == "USD" and b.get("price") is not None]
                    out.append(Offer(f"octopart:{company}", mpn, o.get("sku") or "", int(o.get("inventoryLevel") or 0),
                                     _price_at(breaks, qty), life, url=o.get("clickUrl") or ""))
        return out


def _lifecycle(s: str) -> str:
    s = s.lower()
    if "not for new" in s or "not recommended for new" in s or "nrnd" in s:
        return "nrnd"
    if "obsolete" in s or "discontinued" in s:
        return "obsolete"
    if "end of life" in s or "eol" in s or "last time buy" in s:
        return "eol"
    return "active" if s else ""


PROVIDERS: dict[str, type[Provider]] = {"lcsc": Lcsc, "digikey": DigiKey, "mouser": Mouser, "octopart": Octopart}
