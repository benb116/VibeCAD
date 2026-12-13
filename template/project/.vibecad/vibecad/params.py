"""Loader for src/params/system.toml (and vendor/*/src/params/system.toml).

Rules: numeric values must carry their unit in the key name (``width_mm``);
strings and booleans are free; the ``[pins]`` table holds strings only.
"""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any
from . import layout

UNITS = {
    "mm", "um", "cm", "m", "deg", "rad", "ms", "us", "ns", "s", "hz", "khz", "mhz",
    "v", "mv", "a", "ma", "ua", "g", "kg", "c", "usd", "pct", "ppm", "ohm", "kohm",
    "nf", "uf", "pf", "n", "nm", "mm3", "mm2", "count", "bits", "baud",
}


class ParamsError(Exception):
    pass


class Table:
    """Read-only attribute/item view of a nested dict."""

    def __init__(self, data: dict[str, Any]):
        object.__setattr__(self, "_d", data)

    def __getattr__(self, name: str):
        try:
            return _wrap(self._d[name])
        except KeyError:
            raise AttributeError(f"no parameter {name!r} (have: {', '.join(self._d)})") from None

    __getitem__ = __getattr__

    def __contains__(self, k):
        return k in self._d

    def __iter__(self):
        return iter(self._d)

    def __setattr__(self, k, v):
        raise AttributeError("params are read-only; edit src/params/system.toml")

    def to_dict(self) -> dict[str, Any]:
        return self._d


def _wrap(v):
    return Table(v) if isinstance(v, dict) else v


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _all_nums(v) -> bool:
    if isinstance(v, list):
        return bool(v) and all(_all_nums(x) for x in v)
    return _is_num(v)


def _has_unit(key: str) -> bool:
    return "_" in key and key.rsplit("_", 1)[1].lower() in UNITS


def validate(data: dict[str, Any], source: str = "params") -> None:
    errors: list[str] = []

    def walk(node: dict[str, Any], path: str):
        for k, v in node.items():
            here = f"{path}.{k}" if path else k
            if isinstance(v, dict):
                walk(v, here)
            elif path.split(".")[0] == "pins":
                if not isinstance(v, str):
                    errors.append(f"{here}: [pins] values must be strings (e.g. \"GPIO5\")")
            elif _all_nums(v) and not _has_unit(k):
                errors.append(
                    f"{here}: numeric value needs a unit in the key name "
                    f"(e.g. {k}_mm); units: {', '.join(sorted(UNITS))}"
                )

    walk(data, "")
    if errors:
        raise ParamsError(f"{source}:\n  " + "\n  ".join(errors))


def load_file(path: Path) -> dict[str, Any]:
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ParamsError(f"{path}: {e}") from e
    validate(data, str(path))
    return data


def load(root: Path | None = None) -> Table:
    from .config import find_root

    root = root or find_root()
    f = layout.params_file(root)
    data = load_file(f) if f.exists() else {}
    vendors: dict[str, Any] = {}
    for dep in sorted(d for d in (root / "vendor").glob("*") if d.is_dir()):  # a dependency may use either layout
        vf = layout.params_file(dep)
        if vf.is_file():
            vendors[dep.name] = load_file(vf)
    if vendors:
        data = {**data, "vendor": vendors}
    return Table(data)
