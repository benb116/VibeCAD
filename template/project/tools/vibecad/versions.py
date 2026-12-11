"""Release versions: semver with stage pre-releases (docs/release-versioning.md in the VibeCAD repo).

    v1.0.0-proto.2   v1.0.0-evt.1   v1.0.0-dvt.1   v1.0.0-pvt.1   v1.0.0   v1.0.1

Semver sorts pre-release labels alphabetically (dvt < evt < proto < pvt); stages are ordered here
instead: proto < evt < dvt < pvt < release. Firmware tags (`fw-v1.4.0`) are not hardware versions
and never match.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

STAGES = ("proto", "evt", "dvt", "pvt")  # in order; a plain version is the release after pvt
_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)(?:-(proto|evt|dvt|pvt)\.(\d+))?$")


class VersionError(ValueError):
    pass


@dataclass(frozen=True)
class Version:
    major: int
    minor: int
    patch: int
    stage: str | None = None   # None for a release
    build: int = 0             # N of -stage.N

    @property
    def key(self) -> tuple:
        rank = STAGES.index(self.stage) if self.stage else len(STAGES)
        return (self.major, self.minor, self.patch, rank, self.build)

    def __lt__(self, other: "Version") -> bool:
        return self.key < other.key

    @property
    def is_prerelease(self) -> bool:
        return self.stage is not None

    @property
    def base(self) -> str:
        """The release this build leads to: 1.0.0 for v1.0.0-evt.2."""
        return f"{self.major}.{self.minor}.{self.patch}"

    @property
    def tag(self) -> str:
        return f"v{self.base}" + (f"-{self.stage}.{self.build}" if self.stage else "")

    @property
    def short(self) -> str:
        """What the hardware carries: '1.0 EVT2', '1.0.1 PROTO1' or '1.0' for a release (patch shown only when not 0)."""
        mm = f"{self.major}.{self.minor}" + (f".{self.patch}" if self.patch else "")
        return f"{mm} {self.stage.upper()}{self.build}" if self.stage else mm

    def __str__(self) -> str:
        return self.tag


def next_build(v: Version) -> Version | None:
    """The next build of the same stage (v1.0.0-evt.2 -> v1.0.0-evt.3); None after a release, where the next version is the engineer's call."""
    return Version(v.major, v.minor, v.patch, v.stage, v.build + 1) if v.stage else None


def parse(tag: str) -> Version:
    m = _TAG.match(tag)
    if not m:
        raise VersionError(
            f"{tag!r} is not a hardware version tag. Use vMAJOR.MINOR.PATCH, optionally -proto.N, -evt.N, -dvt.N or -pvt.N "
            "(for example v1.0.0-proto.2 or v1.0.0)")
    ma, mi, pa, stage, n = m.groups()
    if stage and int(n) < 1:
        raise VersionError(f"{tag!r}: build numbers start at 1")
    return Version(int(ma), int(mi), int(pa), stage, int(n) if n else 0)


def try_parse(tag: str) -> Version | None:
    try:
        return parse(tag)
    except VersionError:
        return None


def sort_tags(tags: list[str]) -> list[Version]:
    """Hardware version tags in release order, oldest first; other tags are ignored."""
    return sorted(v for t in tags if (v := try_parse(t)))


def previous(tag: Version, tags: list[str]) -> Version | None:
    """The newest tag before `tag` in stage order (the release notes diff against it)."""
    before = [v for v in sort_tags(tags) if v < tag]
    return before[-1] if before else None


def marks(text: str, v: Version) -> bool:
    """True when `text` carries the version in its short form ('1.0 EVT2', any case, any spacing) or as the tag."""
    flat = re.sub(r"\s+", " ", text).strip().lower()
    for form in (v.short.lower(), v.tag.lower()):
        if re.search(rf"(?<![\w.]){re.escape(form)}(?![\w.])", flat):
            return True
    return False
