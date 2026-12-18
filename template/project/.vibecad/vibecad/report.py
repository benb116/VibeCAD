from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Finding:
    check: str
    message: str
    severity: str = "error"  # error | warning
    file: str | None = None  # project-relative path with forward slashes, where the check knows it
    line: int | None = None  # 1-based, where the check knows it

    def __str__(self) -> str:
        return f"[{self.severity}] {self.check}: {self.message}"

    def to_dict(self) -> dict:
        return {"check": self.check, "severity": self.severity, "message": self.message, "file": self.file, "line": self.line}


def has_errors(findings: list[Finding]) -> bool:
    return any(f.severity == "error" for f in findings)


def findings_json(findings: list[Finding]) -> str:
    """What `./vibecad check --json` prints: ok is false when any finding is an error."""
    import json

    return json.dumps({"ok": not has_errors(findings), "findings": [f.to_dict() for f in findings]}, indent=2)


def print_findings(findings: list[Finding]) -> None:
    for f in findings:
        print(f)
