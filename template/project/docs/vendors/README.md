Guides for the chosen board house, print service and distributors: what to upload, design rules, lead times, gotchas.

## Fab packages

`./vibecad fab` builds the files each vendor wants into `build/fab/<profile>/` (git-ignored), with a `MANIFEST.json` (file hashes, git commit) and the `.zip` archives to upload. It runs the same locally and in CI, so build one any time to view Gerbers or get a test quote.

```
./vibecad fab --list                          # profiles, and which ones a bare `./vibecad fab` builds
./vibecad fab                                 # [fab] packages in project.toml, else what your choices imply
./vibecad fab --for jlcpcb-pcba --for digikey-bom
```

**Getting a quote.** `./vibecad quote [--for <profile> ...] [--qty N] [--rebuild]` builds (or reuses, when built from this commit with nothing uncommitted) the same packages and prepares each order in `build/quote/<profile>/`: `QUOTE.md` and `quote.json` with the order form values (board: layers, size, thickness, copper, finish, quantity rounded to what the vendor sells; assembly: sides, placements, unique parts; print: process, part sizes and volumes), the files to upload, an indicative price and an upload checklist; for `*-bom` packages also `bom-x<N>.csv`, the distributor's own BOM columns scaled to the quantity plus `[quote] spares_pct`. `build/quote/README.md` summarises them. `octopart-bom` makes a BOM for Octopart's BOM tool, to compare offers from all sellers before choosing one. Prices come from the rough figures in `.vibecad/capabilities/*.toml` and the last `./vibecad bom-refresh`; shipping, tax and the vendors' real quotes are not included, so treat them as an order-of-magnitude check. Nothing is ordered or uploaded for you.

Pick packages for the project in `project.toml`: `[fab] packages = ["jlcpcb-pcba", "digikey-bom", "jlc3dp"]`.

| Profile | Produces |
|---|---|
| `jlcpcb`, `pcbway`, `oshpark` | `gerbers.zip` (Gerbers with the vendor's recommended settings, Excellon drill); OSH Park also gets the `.kicad_pcb`, which it prefers |
| `jlcpcb-pcba`, `pcbway-assembly` | the above plus paste layers, `bom.csv` and `cpl.csv` in the vendor's columns |
| `digikey-bom`, `mouser-bom`, `lcsc-bom` | `bom.csv` in the distributor's upload columns |
| `adafruit-bom`, `amazon-bom`, `mcmaster-bom`, `misumi-bom` | `bom.csv` order list (quantity, product ID, ASIN or part number, MPN): these shops have no BOM upload, so you order from it by hand |
| `jlc3dp`, `craftcloud`, `home-fdm` | `parts/*.step` and `*.stl` of the printed parts |
| `jlccnc`, `pcbway-cnc`, `xometry` | `parts/*.step` of the milled and turned parts, and `parts.csv` (process, material, finish) |

**Part-number fields.** Distributor and assembly BOMs read custom symbol fields: `MPN` always, plus `LCSC` (JLCPCB assembly, LCSC), `DigiKey`, `Mouser`, `Adafruit` (product ID) and `Amazon` (ASIN), `McMaster` and `Misumi` (part numbers). Lines missing a required field produce a warning that lists them. The `part-selection` skill sets these.

**Known limits.** JLCPCB orients some packages differently from KiCad (SOT-23, SOIC, QFN often need 90 or 180 degrees). The placement review at JLCPCB shows it, and `rotation_fixes` in the profile applies a correction by footprint name. Bottom-side X mirroring is off by default (`bottom_negate_x`); check the placement preview on a two-sided assembly.

**Checks on the uploads.** `bom.csv` files for distributors are checked as they are built: columns as the profile says, quantities positive whole numbers, no part on two lines, required part numbers filled (a warning), quantities adding up to the schematic BOM (a warning: do-not-populate parts are left out of uploads). The release refuses a malformed upload.

**Fab capabilities and design rules.** What the chosen board house and print service can make is data in `.vibecad/capabilities/<vendor>.toml` (classes by layer count for boards, processes for printing, each with its source page and date). `./vibecad rules` turns it into `src/electrical/<name>.kicad_dru`, which KiCad's DRC reads (so ERC/DRC findings include "this fab can't make it"), and `docs/vendors/capabilities.md`, the readable table. `./vibecad check board-rules` compares the board's layers, size and thickness with the class, and `check printability` compares every `*wall_mm` parameter, the measured thinnest wall of each built part (warnings; accept a known spot in `src/mechanical/checks.toml`) and each part's size with the print process. `./vibecad check solderability` is the third of these for the workshop rather than a vendor: it classifies each footprint (0201, 0402, QFN, BGA, bottom pad, fine pitch) and warns where `[workshop]` has no tool for it; accept a part you will outsource in `src/electrical/checks.toml` with a reason. The bundled numbers are `verified = false` until someone compares them with the vendor's page: do that before the first order, then set `verified = true` and the date. Using a different class: `[electrical] house_class = "standard-4layer"`; a different process: `[sourcing] print_process = "sla-resin"`; your own printer, or a number you found stale: `[sourcing.print_limits]` in `project.toml` (`min_wall_mm`, `min_feature_mm`, `hole_tolerance_mm`, `build_volume_mm`) overrides the process's values, since `.vibecad/` must not be edited. `check printability` warns while the profile is `verified = false`.

**Machined parts.** A part file with `PROCESS = "cnc-milled"` or `"cnc-turned"` (and a `MATERIAL`) leaves the print packages and goes to the shop in `[sourcing] machining_service`; its limits are `.vibecad/capabilities/<service>.toml`, overridden by `[sourcing.machining_limits]`. No price is estimated for them: take the vendor's instant quote.

**Adding a vendor** is one file in `.vibecad/profiles/<name>.toml` (steps: `gerbers`, `drill`, `pos`, `bom`, `mechanical`, `copy`; schema in `.vibecad/vibecad/fab/profiles.py`), plus a capability file `.vibecad/capabilities/<name>.toml` for a board house or print service, and the name in `.vibecad/vibecad/config.py` if it is a new board house, distributor or print service. Column sets follow each vendor's published templates as of when they were written; if an upload rejects a column, fix the profile.
