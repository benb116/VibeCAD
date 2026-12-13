# Mechanical

_Short description of how the mechanical design works and meets the other disciplines (what constrains the enclosure, which parameters it takes from `src/params/system.toml`)._

- `parts/<name>.py`: one build123d part each, with a design-intent note in its docstring and named features.
- `assemblies/`: top-level and sub-assemblies.
- `checks/fit.toml`: fit, clearance and interference checks.
- `purchased/`: vendor STEP files (screws, connectors, motors), each with its source URL in a sibling .md or in the file name.
