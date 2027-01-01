---
name: part-selection
description: Choose a bought part, electronic or mechanical (ICs, passives, connectors, modules, screws, nuts, magnets, bearings, standoffs, extrusions, enclosures, stock), from the project's chosen suppliers and record it with reasons. Use whenever a part must be picked or replaced. Building the order files and quotes is fab-handoff.
---

# Part selection

Covers every bought part: electronic (steps 1 to 9) and mechanical hardware (see **Mechanical parts** below). Use it during mechanical design and research too, not only for the schematic: any time the design needs something that is bought rather than printed or machined.

Uses the distributors in `project.toml` (`sourcing.distributors`). If supplier MCP tools are connected (`.mcp.json` or `.codex/config.toml`, see `docs/vendors/sourcing.md`), use them for parametric search, stock, price breaks and alternates; otherwise browse the distributors' parametric search pages and datasheets. Either way, confirm the final MPN, stock and price on the distributor's own page or API response, not from memory.

1. **Write the need first:** function, key electrical values, package constraints, voltage, current, temperature, quantity, target price. Check `docs/requirements.md` and `[workshop]` in `project.toml`: with only a soldering iron avoid QFN, LGA, BGA and passives below 0603; with a hot plate or reflow oven and a stencil, leadless is fine. After the part is on the board, `./vibecad check solderability` says which footprints the workshop cannot assemble; prefer another package over accepting the warning, and when you do accept one, give the reason (fab assembles it, borrowed hot air) in `src/electrical/checks.toml`.
2. **Search.** If Octopart is set up (`NEXAR_CLIENT_ID` and `NEXAR_CLIENT_SECRET`, or the `nexar` MCP server), start there: `./vibecad part-search <MPN> --provider octopart --qty N` lists offers from many sellers (stock, price at your quantity, lifecycle) to find candidates and compare sellers. Octopart data can lag, so confirm the chosen offer on the seller's own page or with its own lookup (`--provider digikey|mouser`). Without keys it is skipped with a warning: go on with the next step. Then use the first distributor's parametric search with the real filters (in stock, active lifecycle, package, ratings). Also check LCSC/JLCPCB if the board house or assembly route is JLCPCB (basic and preferred parts avoid extra fees).
3. **Shortlist 2 to 4 candidates.** For each open the manufacturer datasheet and read the absolute maximum ratings, the recommended operating conditions, the pinout, and the recommended layout or land pattern.
4. **Record**, in a decision if it shapes the design, or in `src/electrical/datasheets/README.md` (MPN and URL) and the schematic's `MPN` field: manufacturer, MPN, distributor part number, stock and unit price at the time (with date), and why it won over the others.
5. **Do not guess part numbers.** If a page does not load or a number cannot be confirmed, say so and ask the engineer. Never put an unverified MPN in the schematic.
6. Flag single-source, low-stock, NRND or EOL parts and name an alternate.

7. **Adafruit and Amazon** have no lookups: browse the product page, record the Adafruit product ID or Amazon ASIN (and the seller) in the symbol's `Adafruit` or `Amazon` field, and read stock and price off the page with the date. `bom-refresh` skips them.
8. **Check the whole BOM** once parts are on the board: `./vibecad electrical`, then `./vibecad bom-refresh` (stock, price, lifecycle; needs network and keys for DigiKey/Mouser/Octopart) and read `build/sourcing/bom-status.md`.
9. **Symbols and footprints:** for an LCSC part run `./vibecad part-import C<number>`, then check the footprint against the datasheet land pattern and mark it verified in `src/electrical/lib/parts.md`. For other parts use the manufacturer's or SnapEDA/SamacSys files and put them in `src/electrical/lib/`.

## Mechanical parts

Fasteners, nuts, inserts, magnets, bearings, standoffs, springs, gaskets, extrusions, sheet and bar stock, tubing, enclosures, cables and tools. Same rules (real part, verified page, date, reason), with these changes:

1. **Write the need first:** function, load or fit, material (and finish, for corrosion or looks), thread or bore, length, tolerance, quantity, target price, and how it is made or fitted (`[workshop]`: a printed boss needs a heat-set insert size the printer can hold, a hand tool limits the head style). Take sizes from `src/system.toml` and `docs/requirements.md`; do not copy numbers into the part.
2. **Use the project's suppliers, in this order:** the distributors in `sourcing.distributors` (and any MCP servers from `sourcing.mcp`) first; then a catalog supplier with drawings and STEP files (McMaster-Carr, Misumi; link-only, no lookups: browse the product page and drawing) for a part that must fit; then Amazon or Adafruit, if listed, for commodity hardware, magnets, tubing, stock and tools. DigiKey, Mouser and LCSC also carry standoffs, spacers, hardware, switches and enclosures: search them with the same parametric filters. Do not pull in a supplier the engineer did not choose without saying so; if none of the listed ones carries the part, say that and name where you looked.
3. **Prefer standard sizes** the supplier stocks (ISO or DIN metric, as in `bd_warehouse`) over custom dimensions, and confirm every dimension that sets a fit (hole, length under head, thread, OD, width across flats) on the supplier's drawing or the listing, not from memory.
4. **Shortlist 2 to 3** and compare price at the real quantity, stock, lead time, material and whether CAD exists.
5. **Record it** where the geometry lives: the part's design-intent note or `src/mechanical/purchased/<name>.md` beside the STEP file (source URL, date saved): supplier, supplier part number (McMaster or Misumi number, DigiKey or Mouser number, Adafruit product ID, Amazon ASIN and seller), the dimensions that matter and where they came from, unit price and stock with the date, and why it won. Hardware has no schematic field and no `bom-refresh` lookup, so check stock and price by hand on the page. Also add one `[[part]]` to `src/mechanical/purchased/hardware.toml` (`distributor`, `part_number`, `qty` in pieces per build, `description`, optional `mpn`, `pack_qty` when it is sold in packs, and `price_usd` per piece, which is the pack price divided by `pack_qty`): `./vibecad fab` and `./vibecad quote` put it in that distributor's order list (`mcmaster-bom`, `amazon-bom`, ...) with or without a board, and the cost budget adds `price_usd` x `qty` (do not also list it as a `[[cost.item]]`). For a decision-worthy choice (a fastener family, a bearing, an enclosure) use the `decision-record` skill.
6. **CAD:** use a supplier STEP file in `src/mechanical/purchased/` when one exists, `bd_warehouse` for standard fasteners and bearings, otherwise model it from the confirmed dimensions (see `mechanical-design`). Marketplace listings change and sellers swap products under one ASIN, so for a part that must fit prefer a catalog part with a drawing.

Purchasing is the engineer's: prepare the list, do not order.

### Looking up McMaster-Carr parts

The site behaves differently for different tools. These notes are from January 2027; if a method stops working, try the others. `www.mcmaster.com` must be reachable (a cloud session may need it added to its allowed network domains).

1. **Write the need first** (step 1 above), with the size limits, load, material, quantity and a price ceiling.
2. **Search** the web, limited to mcmaster.com, in the words the tables use ("4.3 mm ID 9 mm OD 0.7 to 0.9 mm") plus the standard (ISO 7089, DIN 2093). McMaster's category names can differ from the usual ones. Results give part numbers but can be old or garbled.
3. **Compare sizes** by fetching a narrow category page with your page fetcher, such as `/products/dowel-pins/specifications-met~iso-8734/`. A broad one such as `/products/wave-washers/` gives only filter menus.
4. **Confirm every candidate** by fetching `https://www.mcmaster.com/product/<number>/`, which gives the spec table, before recording it or sizing a part to it. Never take a part number from a table summary alone: rows can shift. The short form `https://www.mcmaster.com/<number>/` fetches empty, but is fine as a link for the engineer. `curl` and headless browsers do not get the tables.
5. **Ask for prices early.** You cannot see them (the page shows `00000`). Say so, and send the engineer one short list of shortlist links to price, with pack sizes, before the design depends on a part.
6. **Stop at a login or a block**; do not work around it. McMaster's official API (`docs/vendors/sourcing.md`) is the proper route to automatic prices.
7. **Record** the number, dimensions, pack quantity (`pack_qty`), source page, date, and who saw the price.

## Done when

- The choice is recorded with supplier, part number, source of the dimensions, price and stock with their date, and why it won.
- `./vibecad check` passes; for electronic parts `./vibecad bom-refresh` shows stock and lifecycle.
- No part number was invented, and nothing was ordered.
