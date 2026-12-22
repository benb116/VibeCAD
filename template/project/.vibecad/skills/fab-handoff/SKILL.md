---
name: fab-handoff
description: Prepare and verify the files and order details for a board house, assembler, print service or distributor - choose packages, build and inspect them, get an indicative quote, and log the order. Use when the engineer wants to send something to be made or bought. Choosing the version and tagging is release; picking parts is part-selection.
---

# Fab handoff

`release` decides the version and runs the guarantees; this skill is how a package is built, read and sent. Claude never orders: the engineer uploads and pays.

0. **Write the order notes** for each package the vendor's form cannot express: `docs/fab/<package>.md` (print orientation and where supports may not go, finishes to refuse, material and colour per part, quantities and spares, stackup, finish, panel notes). `./vibecad fab` copies it into the package as `ORDER-NOTES.md` (listed in `MANIFEST.json`, shown by `./vibecad quote`, attached to releases). Check it is filled and current before an order.
1. **Pick the packages** in `project.toml` `[fab] packages` (`./vibecad fab --list` shows profiles and what an empty list implies). Typical: a board house (`jlcpcb`, `pcbway`, `oshpark`), an assembly package (`jlcpcb-pcba`, `pcbway-assembly`), distributor BOMs (`digikey-bom`, `mouser-bom`, `lcsc-bom`, `adafruit-bom`, ...) a print service (`jlc3dp`, `craftcloud`, `home-fdm`) and, for milled or turned parts, a machine shop (`jlccnc`, `pcbway-cnc`, `xometry`). `docs/vendors/README.md` has the table of what each produces.
2. **Check the design against the house first.** `./vibecad check board-rules`, `./vibecad check printability`, `./vibecad check solderability` (assembly) and `./vibecad bom-refresh` (stock, price, lifecycle) before building anything. If a rule fails, fix the design or choose another process: do not tell the vendor to ignore it.
3. **Build:** `./vibecad fab [--for <profile>]` writes `build/fab/<profile>/` with a `MANIFEST.json` (file hashes, the git commit) and the zips to upload. Build from a clean, committed tree for anything that will be ordered; a package with uncommitted changes cannot be traced to a commit.
4. **Inspect what will actually be sent**, not only the checks: open the Gerbers in a viewer (the vendor's or KiCad's) and compare to `board_top.png`; read `MANIFEST.json` for the commit; for assembly, open `bom.csv` and `cpl.csv` and read the warnings the build printed (missing `LCSC` or other part-number fields, unplaced parts, do-not-populate lines). Orientation: JLCPCB rotates some packages differently from KiCad (SOT-23, SOIC, QFN), so check the vendor's placement preview and use `rotation_fixes` in the profile when parts are rotated; on two-sided assembly check `bottom_negate_x`.
5. **Quote:** `./vibecad quote [--for <profile>] [--qty N]` writes `build/quote/<profile>/QUOTE.md` with the order form values (layers, size, thickness, copper, finish, quantity as the vendor sells it, placements, unique parts, print process), the upload files, an indicative price and a checklist, plus distributor BOMs scaled to the quantity with `[quote] spares_pct`. The price is a rough figure from `.vibecad/capabilities/*.toml` without shipping or tax: tell the engineer to take the vendor's instant quote. Set finish, quantity and spares in `[quote]` in `project.toml`.
6. **Give the engineer the upload list**, per package: file, where to upload it, each option to select (from QUOTE.md), what to look at in the vendor's preview, and any warning that needs a decision. State what is a mandatory fix and what is a preference.
7. **Log it when they have ordered:** a row in `docs/orders/index.csv` (vendor, status, ordered date, expected, `release` tag, totals) with the order's own file in `docs/orders/` (the BOM upload works as is); `./vibecad orders` shows status and spend and `./vibecad check orders` lints it. Later update the row on shipping and delivery, then run the bench steps with `bench-results`, naming the tag in the note.

**Not here:** choosing the version, tag or waivers (`release`), picking or substituting parts (`part-selection`), designing for the process (`dfm-print`, `dfm-machining`, `pcb-layout-rules`).

## Done when

- `./vibecad check` passes on the commit being sent.
- `./vibecad quote` has written `build/quote/<profile>/QUOTE.md` and you opened the files it lists.
- The engineer has the upload list with options and warnings; nothing was ordered by you.
