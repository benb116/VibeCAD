# Electrical

_Short description of how the electronics work and meet the other disciplines (power, interfaces, the board outline and connector positions it takes from `src/params/system.toml`)._

- `<name>.kicad_pro`, `.kicad_sch`, `.kicad_pcb`: the source of truth.
- `lib/`: project symbols, footprints and 3D models. `checks.toml`: accepted ERC/DRC findings, each with a reason.
- `datasheets/README.md`: links to datasheets (the PDFs themselves are git-ignored). One line per part: MPN, URL.
