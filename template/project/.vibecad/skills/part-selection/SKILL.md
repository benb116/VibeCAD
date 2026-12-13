---
name: part-selection
description: Choose electronic components using distributor parametric search and datasheets, and record MPNs with reasons. Use when a part must be picked or replaced.
---

# Part selection

Uses the distributors in `project.toml` (`sourcing.distributors`). If supplier MCP tools are connected (`.mcp.json` or `.codex/config.toml`, see `docs/vendors/sourcing.md`), use them for parametric search, stock, price breaks and alternates; otherwise browse the distributors' parametric search pages and datasheets. Either way, confirm the final MPN, stock and price on the distributor's own page or API response, not from memory.

1. **Write the need first:** function, key electrical values, package constraints, voltage, current, temperature, quantity, target price. Check `docs/requirements.md` and `[workshop]` in `project.toml`: with only a soldering iron avoid QFN, LGA, BGA and passives below 0603; with a hot plate or reflow oven and a stencil, leadless is fine.
2. **Search** the first distributor's parametric search with the real filters (in stock, active lifecycle, package, ratings). Also check LCSC/JLCPCB if the board house or assembly route is JLCPCB (basic and preferred parts avoid extra fees).
3. **Shortlist 2 to 4 candidates.** For each open the manufacturer datasheet and read the absolute maximum ratings, the recommended operating conditions, the pinout, and the recommended layout or land pattern.
4. **Record**, in a decision if it shapes the design, or in `src/electrical/datasheets/README.md` (MPN and URL) and the schematic's `MPN` field: manufacturer, MPN, distributor part number, stock and unit price at the time (with date), and why it won over the others.
5. **Do not guess part numbers.** If a page does not load or a number cannot be confirmed, say so and ask the engineer. Never put an unverified MPN in the schematic.
6. Flag single-source, low-stock, NRND or EOL parts and name an alternate.

7. **Adafruit and Amazon** have no lookups: browse the product page, record the Adafruit product ID or Amazon ASIN (and the seller) in the symbol's `Adafruit` or `Amazon` field, and read stock and price off the page with the date. `bom-refresh` skips them.
8. **Check the whole BOM** once parts are on the board: `./vibecad electrical`, then `./vibecad bom-refresh` (stock, price, lifecycle; needs network and keys for DigiKey/Mouser) and read `build/sourcing/bom-status.md`.
9. **Symbols and footprints:** for an LCSC part run `./vibecad part-import C<number>`, then check the footprint against the datasheet land pattern and mark it verified in `src/electrical/lib/parts.md`. For other parts use the manufacturer's or SnapEDA/SamacSys files and put them in `src/electrical/lib/`.

Purchasing is the engineer's: prepare the list, do not order.
