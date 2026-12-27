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


BUMPS = ("patch", "minor", "major")


def suggest(tags: list[str], stage: str = "auto", bump: str = "auto", patch_line: bool = False) -> tuple[Version, list[str]]:
    """The next version to tag, and the reasons, following the release skill's rules.

    `stage` is auto, proto, evt, dvt, pvt or release; `bump` is auto, patch, minor or major.
    - Latest tag is a stage build and bump is auto: stay on that version. Stage auto repeats the stage
      (evt.2 -> evt.3); a later stage starts at .1 (evt.2 -> dvt.1); release drops the suffix. Going back is refused.
    - Otherwise a new version starts from the newest release tag (none yet: the version in progress):
      bump auto is minor on main and patch on a release/N.x branch (`patch_line`); stage auto is proto, except a
      patch, which is a production fix with no visible change and goes straight to release.
    Raises VersionError when the result would not be newer than the latest tag, or already exists.
    """
    if stage != "auto" and stage not in STAGES + ("release",):
        raise VersionError(f"stage must be auto, {', '.join(STAGES)} or release, not {stage!r}")
    if bump != "auto" and bump not in BUMPS:
        raise VersionError(f"bump must be auto, {', '.join(BUMPS)}, not {bump!r}")
    vs = sort_tags(tags)
    last = vs[-1] if vs else None
    why: list[str] = [f"latest version tag: {last.tag}" if last else "no version tag yet"]
    if last is None:
        base, stage_eff = (1, 0, 0), (stage if stage != "auto" else "proto")
        why.append("the first version is 1.0.0")
    elif last.stage and bump == "auto":
        base = (last.major, last.minor, last.patch)
        stage_eff = stage if stage != "auto" else last.stage
        why.append(f"{last.tag} is a {last.stage} build of {last.base}, so this continues {last.base}")
        if stage_eff != "release" and STAGES.index(stage_eff) < STAGES.index(last.stage):
            raise VersionError(f"cannot go back from {last.stage} to {stage_eff} within {last.base}; "
                               "pick a later stage or a bump to start a new version")
    else:
        rels = [v for v in vs if not v.stage]
        ref = rels[-1] if rels else (Version(last.major, last.minor, last.patch) if last else None)  # no release yet: bump the version in progress
        level = bump if bump != "auto" else ("patch" if patch_line else "minor")
        ma, mi, pa = (ref.major, ref.minor, ref.patch) if ref else (0, 0, 0)
        base = {"major": (ma + 1, 0, 0), "minor": (ma, mi + 1, 0), "patch": (ma, mi, pa + 1)}[level]
        stage_eff = stage if stage != "auto" else ("release" if level == "patch" else "proto")
        why.append(f"{level} bump of {ref.tag if ref else 'nothing (0.0.0)'}"
                   + (" (auto: this is a release branch)" if bump == "auto" and patch_line else " (auto)" if bump == "auto" else "")
                   + {"major": ": form, fit or function changes, not interchangeable",
                      "minor": ": an interchangeable improvement",
                      "patch": ": a production fix with no visible change"}[level])
    if stage_eff == "release":
        cand = Version(*base)
    else:
        n = last.build + 1 if last and last.stage == stage_eff and (last.major, last.minor, last.patch) == base else 1
        cand = Version(*base, stage_eff, n)
    why.append(f"stage {stage_eff}" + (" (auto)" if stage == "auto" else ""))
    if last is not None and not last < cand:
        raise VersionError(f"{cand.tag} is not newer than {last.tag}; "
                           "to continue the version in progress use bump auto, otherwise pick a bigger bump")
    if cand.tag in tags:
        raise VersionError(f"tag {cand.tag} already exists")
    return cand, why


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
