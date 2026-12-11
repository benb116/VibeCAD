# Sourcing: supplier tools and API keys

Research and checks only. Nothing here buys parts.

## What is wired

| Need | Command or tool | Keys |
| --- | --- | --- |
| Search, stock, price and alternates while designing | MCP servers listed in `.mcp.json` (`sourcing.mcp` in `project.toml`) | none for `pcbparts` |
| Is every BOM line buyable, in stock, in budget | `tools/build bom-refresh` writes `build/sourcing/bom-status.md` | per distributor, below |
| Does every BOM line have an MPN | `tools/build check bom` (offline; set `require_mpn = true` to make it fail CI) | none |
| Symbol, footprint, 3D model for an LCSC part | `tools/build part-import C2040` | none |

All of it is pluggable: `sourcing.distributors` picks the lookups, `sourcing.mcp` picks the MCP servers. Run `tools/build mcp` after changing `sourcing.mcp`.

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
| Nexar | `NEXAR_CLIENT_ID`, `NEXAR_CLIENT_SECRET` | [nexar.com](https://nexar.com) |
| LCSC / JLCPCB | none; `bom-refresh` uses the community [jlcsearch](https://docs.tscircuit.com/web-apis/jlcsearch-api) API (`JLCSEARCH_URL` points it at your own mirror) | |

Without a key `bom-refresh` skips that distributor with a warning. `.github/workflows/bom-refresh.yml` runs it weekly with these as repository secrets (`DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET`, `MOUSER_API_KEY`) and keeps a "BOM health" issue current; the release workflow uses them for the stock rule, where a skipped distributor counts as a failure.

## Library import

`tools/build part-import C2040` runs [easyeda2kicad](https://github.com/uPesy/easyeda2kicad.py) (AGPL-3.0, used as an external command) and writes `electrical/lib/easyeda.kicad_sym`, `easyeda.pretty/` and `easyeda.3dshapes/`, registers them in `electrical/sym-lib-table` and `fp-lib-table`, and logs the part in `electrical/lib/parts.md`. The geometry comes from a community database: compare the footprint with the datasheet's land pattern before layout and mark it verified in the log.

## Not covered yet

McMaster-Carr (its API needs an approved account and a client certificate) and Misumi: use the part-selection skill by hand and put purchased STEP files in `mechanical/purchased/` with their source URL. Ordering is always the engineer's.
