# Orders and shipments

`index.csv` has one row per purchase (a board order, a distributor cart, a print job, a fastener bag). Ask Claude to add or
update rows ("I ordered the boards from JLCPCB, tracking is ..."). `./vibecad orders` prints the table and what has been
spent; `./vibecad check orders` lints it. Create `index.csv` with this header when the first order is placed:

```
id,vendor,status,description,ordered,expected,delivered,tracking,order_ref,release,shipping_usd,tax_usd,total_usd,file
O1,jlcpcb,ordered,"5x main board, v1.0.0-proto.1",2026-01-15,2026-01-29,,DHL 1234567890,W2026011500123,v1.0.0-proto.1,6.00,0,18.40,
```

- `status`: planned, ordered, shipped, delivered, cancelled, returned. Dates are YYYY-MM-DD.
- `total_usd` is the invoice total, shipping and tax included. Leave it empty to have it computed from the order file's
  lines (`qty` x `unit_usd`, plus `shipping_usd` and `tax_usd`).
- `release` says which release tag the order builds.
- `file`: what was in the order. Optional; by default the file here whose name starts with the id (`O1-jlcpcb-boards.csv`).
  It can be any format: a CSV you wrote, a vendor's BOM upload or cart export, a note. A CSV is read for the columns it has
  among `qty`, `unit_usd` (compared with the total) and `mpn` (BOM lines no placed order lists get a warning).
- Receipts are not kept in the repository.

## Shipment status

`./vibecad track` looks up the latest carrier status of every order that is `ordered` or `shipped` and has a `tracking`
value, and prints a table. With `--update` it records what it found in `index.csv`: `status` becomes `shipped` or
`delivered`, `delivered` gets the carrier's delivery date, and an empty `expected` gets the carrier's estimate.

- `tracking` may be `DHL 1234567890`, a bare number or a carrier's tracking URL; only the number is sent.
- It uses [Ship24](https://www.ship24.com), which detects the carrier from the number (1,000+ carriers) and has a free plan
  with a small monthly shipment allowance (check the current limit on its pricing page; a looked-up number counts as one
  shipment, and delivered orders are never looked up again). Create a free account, make an API key in its dashboard and
  export it as `SHIP24_API_KEY`; in CI add it as a repository secret. Without the key the command prints a warning and does
  nothing.
- `.github/workflows/track.yml` runs it daily and keeps one "Shipments" issue current while something is on its way, then
  closes it. It never commits: run `./vibecad track --update` (or ask Claude) to record the result.
- Not yet run against the live service. If you would rather use a carrier's own free API (USPS, UPS, FedEx, DHL all issue
  free keys, one carrier each), add a lookup next to `lookup()` in `.vibecad/vibecad/fab/tracking.py`.
