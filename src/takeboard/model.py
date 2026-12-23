"""The public data model; validate API calls as well as CLI inputs."""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


MAX_CUES = 10_000
MAX_TIME = 999 * 3600 + 3599
MAX_WEIGHT = 10_000
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


class SpecError(ValueError):
    """A problem with the supplied show or a live correction."""


def checked_text(value: object, where: str, limit: int, *, required: bool = True) -> str:
    if not isinstance(value, str) or (required and not value.strip()):
        raise SpecError(f"{where}: expected {'non-empty ' if required else ''}text")
    if len(value) > limit:
        raise SpecError(f"{where}: maximum length is {limit} characters")
    if any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in value):
        raise SpecError(f"{where}: use a single line without control characters")
    return value


def checked_int(value: object, where: str, low: int = 0, high: int = MAX_TIME) -> int:
    if type(value) is not int or not low <= value <= high:
        raise SpecError(f"{where}: expected an integer in {low}..{high}")
    return value


@dataclass(frozen=True)
class Cue:
    id: str
    title: str
    duration: int
    minimum: int | None = None
    maximum: int | None = None
    weight: int = 1
    gap: int = 0
    at: int | None = None
    owner: str = ""
    notes: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not IDENTIFIER.fullmatch(self.id):
            raise SpecError("id: use 1–64 ASCII letters/digits, dots, dashes or underscores; "
                            "start with a letter or digit")
        checked_text(self.title, f"{self.id}.title", 240)
        checked_text(self.owner, f"{self.id}.owner", 100, required=False)
        checked_text(self.notes, f"{self.id}.notes", 1200, required=False)
        checked_int(self.duration, f"{self.id}.duration", 1)
        if self.minimum is None:
            object.__setattr__(self, "minimum", self.duration)
        if self.maximum is None:
            object.__setattr__(self, "maximum", self.duration)
        checked_int(self.minimum, f"{self.id}.min", 1, self.duration)
        checked_int(self.maximum, f"{self.id}.max", self.duration)
        checked_int(self.weight, f"{self.id}.weight", 1, MAX_WEIGHT)
        checked_int(self.gap, f"{self.id}.gap")
        if self.at is not None:
            checked_int(self.at, f"{self.id}.at")


@dataclass(frozen=True)
class Show:
    title: str
    start: int
    cues: tuple[Cue, ...]
    end: int | None = None

    def __post_init__(self) -> None:
        checked_text(self.title, "show.title", 240)
        checked_int(self.start, "show.start")
        if not isinstance(self.cues, tuple) or not 1 <= len(self.cues) <= MAX_CUES:
            raise SpecError(f"cues: expected a tuple of 1..{MAX_CUES} cues")
        if not all(isinstance(c, Cue) for c in self.cues):
            raise SpecError("cues: expected Cue objects")
        if self.cues[0].at not in (None, self.start):
            raise SpecError(f"{self.cues[0].id}.at: first cue must begin at show.start")
        seen: set[str] = set()
        previous = self.start
        for i, cue in enumerate(self.cues):
            if cue.id in seen:
                raise SpecError(f"{cue.id}: duplicate cue id")
            seen.add(cue.id)
            if i and cue.at is not None:
                if cue.at <= previous:
                    raise SpecError(f"{cue.id}.at: clocks must increase; use 24:10 after midnight")
                previous = cue.at
        if self.end is not None:
            checked_int(self.end, "show.end")
            if self.end <= previous:
                raise SpecError("show.end: must follow all anchors; use 24:10 after midnight")
