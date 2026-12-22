# Mechanical

_Short description of how the mechanical design works and meets the other disciplines (what constrains the enclosure, which parameters it takes from `src/system.toml`)._

- `parts/<name>.py`: one build123d part each, with a design-intent note in its docstring and named features. A part is printed unless it sets `PROCESS = "cnc-milled"` or `"cnc-turned"` and a `MATERIAL` (see the dfm-machining skill).
- `board_outline.py` (optional): `outline()` returns the board's shape when it is not a rectangle; `./vibecad board-sync` writes it into KiCad.
- `assemblies/`: top-level and sub-assemblies; `CONFIGS = [...]` in a module builds it in several poses (see the mechanical-design skill).
- `checks/fit.toml`: fit, clearance and interference checks.
- `purchased/`: vendor STEP files (screws, connectors, motors), each with its source URL in a sibling .md or in the file name. Choose bought hardware with the `part-selection` skill (mechanical parts) from the project's suppliers, and record supplier, part number, dimensions and date in that .md.
