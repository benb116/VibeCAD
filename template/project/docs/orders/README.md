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
