# Sourcing: supplier tools and API keys

Research and checks only. Nothing here buys parts.

## What is wired

| Need | Command or tool | Keys |
| --- | --- | --- |
| Search, stock, price and alternates while designing | MCP servers listed in `.mcp.json` and `.codex/config.toml` (`sourcing.mcp` in `project.toml`) | none for `pcbparts` |
| Is every BOM line buyable, in stock, in budget | `./vibecad bom-refresh` writes `build/sourcing/bom-status.md` | per distributor, below |
| Does every BOM line have an MPN | `./vibecad check bom` (offline; set `require_mpn = true` to make it fail CI) | none |
| One MPN across distributors, any time | `./vibecad part-search MPN [--qty N] [--provider octopart]` prints offers (stock, price at the quantity, lifecycle, link) | per provider, below |
| Symbol, footprint, 3D model for an LCSC part | `./vibecad part-import C2040` | none |

All of it is pluggable: `sourcing.distributors` picks the lookups, `sourcing.mcp` picks the MCP servers. Run `./vibecad agents` after changing `sourcing.mcp`.

## MCP servers (community projects, not ours)

| Name | Covers | Keys |
| --- | --- | --- |
| `pcbparts` ([Averyy/pcbparts-mcp](https://github.com/Averyy/pcbparts-mcp), MIT, hosted at pcbparts.dev) | JLCPCB/LCSC search with live stock and price, alternates, design rules, KiCad symbols; DigiKey and Mouser lookups on a shared daily quota | none |
| `partuno` ([JPMarhefka/partuno](https://github.com/JPMarhefka/partuno), Apache-2.0, runs locally with `uvx`) | DigiKey and Mouser search, offers, BOM analysis | your own keys |
| `nexar` ([LukeL99/nexar-mcp](https://github.com/LukeL99/nexar-mcp)) | Octopart across distributors | Nexar client id and secret |

Review a server before trusting it with keys: the hosted one sees your queries (part numbers). For a private design, self-host it (the repo has a Docker image) or use a local server with your own keys.

## Adding keys

Keys are read from your environment and never committed. In Claude Code on the web, add them as environment secrets for the project's environment; locally, export them in your shell.

| Distributor | Variables | Where to get them |
| --- | --- | --- |
| DigiKey | `DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET` | an organization and production app at [developer.digikey.com](https://developer.digikey.com), with the Product Information API |
| Mouser | `MOUSER_API_KEY` | [Mouser API hub](https://www.mouser.com/api-hub/), Search API |
| Octopart (Nexar API) | `NEXAR_CLIENT_ID`, `NEXAR_CLIENT_SECRET` | [nexar.com](https://nexar.com): create an app with the Supply scope. The free plan has a query limit; check the current one before running `bom-refresh` on a long BOM |
| LCSC / JLCPCB | none; `bom-refresh` uses the community [jlcsearch](https://docs.tscircuit.com/web-apis/jlcsearch-api) API (`JLCSEARCH_URL` points it at your own mirror) | |

**Octopart as the first search.** Add `octopart` to `sourcing.distributors` (or pass `--provider octopart`) and it reports each seller's offer as `octopart:<seller>` (Avnet, DigiKey, Mouser, Farnell and others, authorized sellers only), so one query compares them. Use it to find candidates, then confirm the choice at the seller (`--provider digikey`, `mouser`). Octopart overlaps DigiKey and Mouser: with all three configured a line shows the same stock twice and the cost estimate takes the cheapest, so for `bom-refresh` prefer the direct lookups plus `lcsc`, and use Octopart for search. It does not cover LCSC/JLCPCB assembly stock. The lookup was written from Nexar's public documentation and has been tested against mocked responses only, not the live API: check the first real result by hand. Octopart also has a web BOM upload tool, not wired in here.

Without a key `bom-refresh` skips that distributor with a warning. `.github/workflows/bom-refresh.yml` runs it weekly with these as repository secrets (`DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET`, `MOUSER_API_KEY`, `NEXAR_CLIENT_ID`, `NEXAR_CLIENT_SECRET`) and keeps a "BOM health" issue current; the release workflow uses them for the stock rule, where a skipped distributor counts as a failure.

## Library import

`./vibecad part-import C2040` runs [easyeda2kicad](https://github.com/uPesy/easyeda2kicad.py) (AGPL-3.0, used as an external command) and writes `src/electrical/lib/easyeda.kicad_sym`, `easyeda.pretty/` and `easyeda.3dshapes/`, registers them in `src/electrical/sym-lib-table` and `fp-lib-table`, and logs the part in `src/electrical/lib/parts.md`. The geometry comes from a community database: compare the footprint with the datasheet's land pattern before layout and mark it verified in the log.

## Adafruit and Amazon: order lists, no lookups

Adding `adafruit` or `amazon` to `sourcing.distributors` builds an order list (`adafruit-bom`, `amazon-bom`; set the `Adafruit` product ID or `Amazon` ASIN field on the symbol). `bom-refresh` and the release stock rule skip them: nothing is looked up, so they never count as "not checked". Use them for dev boards, breakouts, cables, tools and other things the engineer buys in a shop. Amazon is also a mechanical supplier (fasteners, magnets, bearings, enclosures, tubing, stock material, tools): mechanical hardware is not in the schematic BOM, so it gets no order list; record it as below. What exists, as of December 2026:

- **Amazon.** The Product Advertising API v5 was retired in May 2026. Its successor, the Creators API, is only for Amazon Associates with an approved account and recent qualifying sales (sources say 10 in 30 days), and is meant for sites that link to Amazon: not a fit for a design repo. The Amazon MCP servers found (scrapers of public pages, or purchase brokers) are unofficial and break on markup changes, so none is wired in. Search Amazon by hand and record the ASIN and seller; for exact parts prefer a distributor with an MPN lookup.
- **Adafruit.** There is a public JSON API (`adafruit.com/api/products`, `/api/product/<pid>`, `/api/categories`; docs at [adafruit.com/products_api](https://www.adafruit.com/products_api)) with a limit of 5 requests a minute, and use beyond an online store needs Adafruit's permission. No official MCP server. It is not wired into `bom-refresh` for that reason (and its response fields were not checked against a live call); check stock on the product page. An Adafruit lookup could be added as a `Provider` in `.vibecad/vibecad/sourcing/providers.py` once permission is in hand.

## McMaster-Carr and Misumi: order lists, no lookups

Adding `mcmaster` or `misumi` to `sourcing.distributors` builds an order list (`mcmaster-bom`, `misumi-bom`) like Adafruit and Amazon, and `bom-refresh` skips them. They are the mechanical catalog suppliers: drawings and STEP files for screws, bearings, shafts, extrusions, standoffs and stock. The part-selection skill's Mechanical parts section uses them in that role; put purchased STEP files in `src/mechanical/purchased/` with the part number and source URL. List each bought line in `src/mechanical/purchased/hardware.toml` (`[[part]]`: `distributor`, `part_number`, `qty`, `description`, optional `mpn`, `pack_qty`, `price_usd` per piece) and `./vibecad fab` puts it in that distributor's order list, with or without a board.

- **McMaster-Carr** has a Product Information API ([mcmaster.com/help/api](https://www.mcmaster.com/help/api/)), but it is not like DigiKey's or Mouser's: it is for approved customers only (request it from their eProcurement team), every request needs the client certificate and password McMaster issues you, you log in with a username and password for a token that lasts 24 hours, and a part must be added to your subscribed list before its data, price, drawings and STEP files can be fetched. As of December 2026 it is not wired into `bom-refresh`: it needs an account and certificate (secrets that cannot be shared in a template), and the response fields were not checked against a live call. Once an account exists, a `McMaster` `Provider` can be added to `.vibecad/vibecad/sourcing/providers.py`. Until then, look parts up on mcmaster.com as the part-selection skill describes (an agent cannot see prices there) and record the part number.
- **Misumi** has no public API found; use its website (configurable dimensions, CAD download) and record the part number and configuration.

Ordering is always the engineer's.

## Not covered yet

Lookups for McMaster-Carr and Misumi (above). Amazon listings rarely have CAD: model the part from the listed dimensions (confirm them on the listing, or measure a sample before relying on them), and record the ASIN, seller and the dimensions' source in the part's design-intent note or next to the STEP file in `src/mechanical/purchased/`. Marketplace listings change and sellers swap products under one ASIN, so for a part that must fit, prefer a catalog part with a drawing (McMaster-Carr, Misumi).
