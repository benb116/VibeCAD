from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Finding:
    check: str
    message: str
    severity: str = "error"  # error | warning

    def __str__(self) -> str:
        return f"[{self.severity}] {self.check}: {self.message}"


def has_errors(findings: list[Finding]) -> bool:
    return any(f.severity == "error" for f in findings)


def print_findings(findings: list[Finding]) -> None:
    for f in findings:
        print(f)
