"""Generate params.h for firmware from src/params/system.toml."""
from __future__ import annotations

import re
from typing import Any

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _name(*parts: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", "_".join(parts)).strip("_").upper()


def _num(v) -> str:
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return str(v)
    s = repr(float(v))
    return s if ("." in s or "e" in s) else s + ".0"


def _val(v) -> str:
    if isinstance(v, list):
        return "{ " + ", ".join(_val(x) for x in v) + " }"
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return _num(v)


def generate(data: dict[str, Any]) -> str:
    out = [
        "/* Generated from src/params/system.toml by ./vibecad firmware. Do not edit. */",
        "#ifndef PARAMS_H",
        "#define PARAMS_H",
        "",
    ]

    def walk(node: dict[str, Any], path: tuple[str, ...]):
        for k, v in node.items():
            if k == "vendor" and not path:
                continue  # other repos' parameters are not firmware's business
            if isinstance(v, dict):
                walk(v, (*path, k))
            elif path and path[0] == "pins":
                if not IDENT.match(v):
                    raise ValueError(f"pins.{k}: {v!r} is not a C identifier")
                out.append(f"#define PIN_{_name(k)} {v}")
            else:
                name = "PARAM_" + _name(*path, k)
                out.append(f"#define {name} {_val(v)}")
                if isinstance(v, list):
                    out.append(f"#define {name}_COUNT {len(v)}")

    walk(data, ())
    out += ["", "#endif /* PARAMS_H */", ""]
    return "\n".join(out)
