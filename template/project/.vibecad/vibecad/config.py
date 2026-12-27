"""project.toml schema and loader. Unknown vendors fail with the list of known ones."""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Annotated

from . import profiles
from pydantic import AfterValidator, BeforeValidator, BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

BACKENDS = {"build123d"}
PLANNED_BACKENDS = {"freecad", "hybrid"}  # accepted by older templates but never read by any code
BOARD_HOUSES = {"jlcpcb", "pcbway", "oshpark"}
ASSEMBLY = {"hand", "jlcpcb-pcba", "pcbway-assembly"}
# Presets that fill in the firmware contract (install/test/build/artifacts). "custom": the project says what to run.
TOOLCHAINS = {"platformio", "avr-gcc", "make", "custom", "none"}
LEGACY_TOOLCHAINS = {"zephyr": "custom", "esp-idf": "custom"}  # names from v0.2.2: no preset, so the project's own commands
DISTRIBUTORS = {"digikey", "mouser", "octopart", "lcsc", "adafruit", "amazon", "mcmaster", "misumi"}
LINK_ONLY = {"adafruit", "amazon", "mcmaster", "misumi"}  # no stock/price lookup (see docs/vendors/sourcing.md): a BOM list to order from by hand
MCP_SERVERS = {"pcbparts", "partuno", "nexar"}
PRINT_SERVICES = {"jlc3dp", "craftcloud", "home-fdm"}
MACHINING_SERVICES = {"jlccnc", "pcbway-cnc", "xometry"}
FAB_PACKAGES = set(profiles.names())  # one file per package in .vibecad/profiles/
SOLDERING = {"iron", "hot-air", "hot-plate", "reflow-oven", "none"}
MAGNIFICATION = {"none", "loupe", "microscope"}
EQUIPMENT = {"multimeter", "bench-supply", "oscilloscope", "logic-analyzer", "calipers", "cnc", "laser-cutter", "lathe", "mill", "drill-press", "hand-tools", "heat-gun"}
PRINTERS = {"fdm", "sla", "none"}
AUTONOMY = {"guided", "balanced", "autonomous"}
COMMITS = {"ask", "checkpoints", "auto"}
HARNESSES = {"claude", "codex", "gemini", "other"}  # agent harnesses; see vibecad/agents.py


def _backend(v: str) -> str:
    if v in PLANNED_BACKENDS:
        raise ValueError(f"mechanical backend {v!r} is planned, not built: only build123d builds parts today (docs/cad-comparison.md in the VibeCAD repo). Set backend = \"build123d\" in project.toml.")
    return v


def _one_of(kind: str, allowed: set[str]):
    def check(v: str) -> str:
        if v not in allowed:
            raise ValueError(
                f"unknown {kind} {v!r}; known: {', '.join(sorted(allowed))}. "
                f"To add one, add a profile under .vibecad/profiles/ (and list it in .vibecad/vibecad/config.py if it is a new board house, distributor or print service)."
            )
        return v

    return AfterValidator(check)


def _each(kind: str, allowed: set[str]):
    one = _one_of(kind, allowed).func

    def check(vs: list[str]) -> list[str]:
        return [one(v) for v in vs]

    return AfterValidator(check)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Project(_Model):
    name: str = Field(min_length=1)
    description: str = ""  # what the engineer wants to design and build, in their words (written by /new-project)


class Mechanical(_Model):
    backend: Annotated[str, BeforeValidator(_backend), _one_of("mechanical backend", BACKENDS)] = "build123d"


class Electrical(_Model):
    tool: Annotated[str, _one_of("electrical tool", {"kicad", "none"})] = "kicad"  # none: no custom board, no src/electrical/
    board_house: Annotated[str, _one_of("board house", BOARD_HOUSES)] = "jlcpcb"
    assembly: Annotated[str, _one_of("assembly route", ASSEMBLY)] = "hand"
    house_class: str | None = None  # a class in .vibecad/capabilities/<board house>.toml; default: the one for the board's copper layers


class Firmware(_Model):
    """The firmware contract. The toolchain is a preset for the commands; any of them can be set to override it.
    Commands run in src/firmware/ in a shell; `install` also runs from `.vibecad/setup`, so it is project code."""
    toolchain: Annotated[str, BeforeValidator(lambda v: LEGACY_TOOLCHAINS.get(v, v)), _one_of("firmware toolchain", TOOLCHAINS)] = "platformio"
    install: str | None = None  # fetch what the build needs (a device pack, a compiler); setup and CI run it
    test: str | None = None  # host tests
    build: str | None = None  # target build
    artifacts: list[str] = []  # globs, relative to the project root, of files a release attaches


class PrintLimits(_Model):
    """Per-project overrides of the print process's numbers (`.vibecad/` is the template's, so a stale value is fixed here)."""
    min_wall_mm: float | None = Field(default=None, gt=0)
    min_feature_mm: float | None = Field(default=None, gt=0)
    hole_tolerance_mm: float | None = Field(default=None, gt=0)
    build_volume_mm: tuple[float, float, float] | None = None


class MachiningLimits(_Model):
    """Per-project overrides of the machining service's numbers, for milled and turned parts alike."""
    min_wall_mm: float | None = Field(default=None, gt=0)
    min_wall_plastic_mm: float | None = Field(default=None, gt=0)
    min_internal_radius_mm: float | None = Field(default=None, gt=0)
    min_hole_mm: float | None = Field(default=None, gt=0)
    max_hole_depth_ratio: float | None = Field(default=None, gt=0)
    max_pocket_depth_ratio: float | None = Field(default=None, gt=0)
    max_size_mm: tuple[float, float, float] | None = None
    max_diameter_mm: float | None = Field(default=None, gt=0)
    max_length_mm: float | None = Field(default=None, gt=0)


class Sourcing(_Model):
    distributors: Annotated[list[str], _each("distributor", DISTRIBUTORS)] = ["digikey"]
    print_service: Annotated[str, _one_of("print service", PRINT_SERVICES)] = "home-fdm"
    print_process: str | None = None  # a process in .vibecad/capabilities/<print service>.toml; default: the first
    print_limits: PrintLimits = PrintLimits()  # `[sourcing.print_limits]`: override the chosen process's numbers for this project
    # who machines the parts with PROCESS = "cnc-milled" or "cnc-turned"; needed only once there is one
    machining_service: Annotated[str, _one_of("machining service", MACHINING_SERVICES)] | None = None
    machining_limits: MachiningLimits = MachiningLimits()  # `[sourcing.machining_limits]`
    cost_target_usd: float | None = None
    build_quantity: int = Field(default=1, ge=1)  # boards per order, for stock and price checks
    require_mpn: bool = False  # true: BOM lines without an MPN fail `./vibecad check` (turn on before the first order)
    mcp: Annotated[list[str], _each("MCP server", MCP_SERVERS)] = ["pcbparts"]


class Fab(_Model):
    packages: Annotated[list[str], _each("fab package", FAB_PACKAGES)] = []


class Quote(_Model):
    """Order details `./vibecad quote` cannot read from the design (it takes the rest from the board and the capability data)."""
    quantity: int | None = Field(default=None, ge=1)  # boards or units to order; default: [sourcing] build_quantity
    finish: str | None = None  # surface finish; default: the first the board house offers
    copper_oz: float | None = None  # outer copper weight; default: the first the board house offers
    spares_pct: float = Field(default=0, ge=0)  # extra parts to buy in the distributor carts, in percent of each line (rounded up)
    solder_mask: str = "green"  # colour to enter on the board house's form


class Workshop(_Model):
    soldering: Annotated[list[str], _each("soldering tool", SOLDERING)] = ["iron"]
    stencil: bool = False
    magnification: Annotated[str, _one_of("magnification", MAGNIFICATION)] = "none"
    printers: Annotated[list[str], _each("printer", PRINTERS)] = ["fdm"]
    equipment: Annotated[list[str], _each("equipment", EQUIPMENT)] = []  # other bench and shop tools Claude may plan around
    other: str = ""  # anything not listed: "Prusa MK4, 0.4 nozzle", "no workshop, outsource everything"


class Workflow(_Model):
    # How Claude works with this engineer. Written by /new-project; change any time.
    autonomy: Annotated[str, _one_of("autonomy", AUTONOMY)] = "guided"
    commits: Annotated[str, _one_of("commit policy", COMMITS)] = "ask"


class Agents(_Model):
    # Which coding agents this project is set up for: only their folders and files are generated (`./vibecad agents`).
    harnesses: Annotated[list[str], _each("agent harness", HARNESSES)] = ["claude"]


# Check ids a project's own checks must not reuse: the built-ins `./vibecad check` runs, plus the other evidence names
# docs/requirements.md accepts (see requirements.py).
BUILTIN_CHECKS = ("kicad-params", "pins", "decisions", "stale-outputs", "bom", "board-setting", "board-rules", "printability", "machinability", "solderability", "features", "review", "release-rules", "requirements", "budget", "orders", "agents", "template")
RESERVED_CHECK_NAMES = {*BUILTIN_CHECKS, "fit", "erc", "drc", "firmware", "manual", "none", "tbd"}


class ProjectCheck(_Model):
    """A check of the project's own: `run` is a shell command run from the project root; exit code 0 passes."""
    name: str = Field(pattern=r"^[a-z][a-z0-9-]*$")  # lower-case words with hyphens: it is a CLI argument and a cell of docs/requirements.md
    run: str = Field(min_length=1)
    inputs: list[str] = []  # globs relative to the project root; CI with a base runs the check only if one matches a changed file. Empty: always
    description: str = ""

    @field_validator("name")
    @classmethod
    def _not_builtin(cls, v: str) -> str:
        if v in RESERVED_CHECK_NAMES:
            raise ValueError(f"{v!r} is a built-in check or evidence name; pick another (built-in: {', '.join(sorted(RESERVED_CHECK_NAMES))})")
        return v


class Checks(_Model):
    project: list[ProjectCheck] = []

    @model_validator(mode="after")
    def _unique(self):
        seen: set[str] = set()
        for c in self.project:
            if c.name in seen:
                raise ValueError(f"project check {c.name!r} is defined twice")
            seen.add(c.name)
        return self


class Config(_Model):
    project: Project
    mechanical: Mechanical = Mechanical()
    electrical: Electrical = Electrical()
    firmware: Firmware = Firmware()
    sourcing: Sourcing = Sourcing()
    fab: Fab = Fab()
    quote: Quote = Quote()
    workshop: Workshop = Workshop()
    workflow: Workflow = Workflow()
    agents: Agents = Agents()
    checks: Checks = Checks()


class ConfigError(Exception):
    pass


def find_root(start: Path | None = None) -> Path:
    p = (start or Path.cwd()).resolve()
    for d in [p, *p.parents]:
        if (d / "project.toml").is_file():
            return d
    raise ConfigError("no project.toml found in this directory or any parent")


def load(root: Path) -> Config:
    path = root / "project.toml"
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from e
    try:
        return Config.model_validate(data)
    except ValidationError as e:
        lines = [f"{path}: invalid"]
        for err in e.errors():
            loc = ".".join(str(x) for x in err["loc"])
            lines.append(f"  {loc}: {err['msg'].removeprefix('Value error, ')}")
        raise ConfigError("\n".join(lines)) from e
