Guides for the chosen board house, print service and distributors: what to upload, design rules, lead times, gotchas.

## Fab packages

`tools/build fab` builds the files each vendor wants into `build/fab/<profile>/` (git-ignored), with a `MANIFEST.json` (file hashes, git commit) and the `.zip` archives to upload. It runs the same locally and in CI, so build one any time to view Gerbers or get a test quote.

```
tools/build fab --list                          # profiles, and which ones a bare `tools/build fab` builds
tools/build fab                                 # [fab] packages in project.toml, else what your choices imply
tools/build fab --for jlcpcb-pcba --for digikey-bom
```

Pick packages for the project in `project.toml`: `[fab] packages = ["jlcpcb-pcba", "digikey-bom", "jlc3dp"]`.

| Profile | Produces |
|---|---|
| `jlcpcb`, `pcbway`, `oshpark` | `gerbers.zip` (Gerbers with the vendor's recommended settings, Excellon drill); OSH Park also gets the `.kicad_pcb`, which it prefers |
| `jlcpcb-pcba`, `pcbway-assembly` | the above plus paste layers, `bom.csv` and `cpl.csv` in the vendor's columns |
| `digikey-bom`, `mouser-bom`, `lcsc-bom` | `bom.csv` in the distributor's upload columns |
| `jlc3dp`, `craftcloud`, `home-fdm` | `parts/*.step` and `*.stl` from the mechanical build |

**Part-number fields.** Distributor and assembly BOMs read custom symbol fields: `MPN` always, plus `LCSC` (JLCPCB assembly, LCSC), `DigiKey`, `Mouser`. Lines missing a required field produce a warning that lists them. The `part-selection` skill sets these.

**Known limits.** JLCPCB orients some packages differently from KiCad (SOT-23, SOIC, QFN often need 90 or 180 degrees). The placement review at JLCPCB shows it, and `rotation_fixes` in the profile applies a correction by footprint name. Bottom-side X mirroring is off by default (`bottom_negate_x`); check the placement preview on a two-sided assembly.

**Adding a vendor** is one file in `tools/profiles/<name>.toml` (steps: `gerbers`, `drill`, `pos`, `bom`, `mechanical`, `copy`; schema in `tools/vibecad/profiles.py`), plus the name in `tools/vibecad/config.py` if it is a new board house, distributor or print service. Column sets follow each vendor's published templates as of when they were written; if an upload rejects a column, fix the profile.
