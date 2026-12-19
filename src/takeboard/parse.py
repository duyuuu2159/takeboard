"""Strict JSON/CSV input. Durations and clock times deliberately differ."""

from __future__ import annotations

import csv
from io import StringIO
import json
import re

from .model import Cue, Show, SpecError, MAX_CUES, checked_int


MAX_BYTES = 8 * 1024 * 1024
_REQUIRED = {"id", "title", "duration"}
_FIELDS = _REQUIRED | {"min", "max", "weight", "gap", "at", "owner", "notes"}
_CLOCK = re.compile(r"([0-9]{1,3}):([0-5][0-9])(?::([0-5][0-9]))?")
_DURATION = re.compile(r"(?:([0-9]{1,3}):([0-5][0-9])|([0-9]{1,5})):([0-5][0-9])")
_NUMBER = re.compile(r"[0-9]{1,7}")


def clock(value: object, where: str = "clock") -> int:
    match = _CLOCK.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise SpecError(f"{where}: expected HH:MM[:SS], e.g. 19:30 or 24:15:09")
    hour, minute, second = match.groups()
    return int(hour) * 3600 + int(minute) * 60 + int(second or 0)


def _number(value: object, where: str) -> int:
    if isinstance(value, str) and _NUMBER.fullmatch(value):
        return int(value)
    if type(value) is int:
        return value
    raise SpecError(f"{where}: expected an unsigned integer")


def duration(value: object, where: str = "duration") -> int:
    match = _DURATION.fullmatch(value) if isinstance(value, str) else None
    if match:
        hour, minute, total_minutes, second = match.groups()
        return checked_int(int(hour or 0) * 3600 + int(minute or total_minutes) * 60
                           + int(second), where)
    try:
        return checked_int(_number(value, where), where)
    except SpecError:
        raise SpecError(f"{where}: expected seconds, MM:SS or HH:MM:SS (max 999:59:59)") from None


def _fields(keys: set[str], required: set[str], allowed: set[str], where: str) -> None:
    if missing := sorted(required - keys):
        raise SpecError(f"{where}: missing {', '.join(missing)}")
    if extra := sorted(keys - allowed):
        raise SpecError(f"{where}: unknown field {extra[0]!r}")


def _cue(data: object, where: str) -> Cue:
    if not isinstance(data, dict):
        raise SpecError(f"{where}: expected an object")
    _fields(set(data), _REQUIRED, _FIELDS, where)
    try:
        return Cue(
            id=data["id"], title=data["title"],
            duration=duration(data["duration"]),
            minimum=duration(data["min"], "min") if "min" in data else None,
            maximum=duration(data["max"], "max") if "max" in data else None,
            weight=_number(data.get("weight", 1), "weight"),
            gap=duration(data.get("gap", 0), "gap"),
            at=clock(data["at"], "at") if "at" in data else None,
            owner=data.get("owner", ""), notes=data.get("notes", ""),
        )
    except SpecError as exc:
        raise SpecError(f"{where}: {exc}") from None


def _csv(text: str) -> list[Cue]:
    reader = csv.reader(StringIO(text, newline=""), strict=True)
    cues = []
    try:
        header = [s.strip() for s in next(reader, [])]
        if len(set(header)) != len(header):
            raise SpecError("CSV: duplicate column name")
        _fields(set(header), _REQUIRED, _FIELDS, "CSV header")
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise SpecError(f"CSV line {reader.line_num}: expected {len(header)} fields, got {len(row)}")
            data = {k: v.strip() for k, v in zip(header, row) if v.strip() or k in _REQUIRED}
            cues.append(_cue(data, f"CSV line {reader.line_num}"))
            if len(cues) > MAX_CUES:
                raise SpecError(f"CSV: maximum {MAX_CUES} cues")
    except csv.Error as exc:
        raise SpecError(f"CSV line {reader.line_num}: {exc}") from None
    return cues


def _unique(pairs: list[tuple[str, object]]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise SpecError(f"JSON: duplicate key {key!r}")
        obj[key] = value
    return obj


def _bad_constant(_: str) -> None:
    raise SpecError("JSON: non-finite numbers are not allowed")


def _json(text: str) -> tuple[dict, list[Cue]]:
    try:
        data = json.loads(text, object_pairs_hook=_unique, parse_constant=_bad_constant)
    except SpecError:
        raise
    except (ValueError, RecursionError) as exc:
        raise SpecError(f"JSON: {exc}") from None
    if not isinstance(data, dict):
        raise SpecError("JSON: expected a show object with a cues array")
    _fields(set(data), {"cues"}, {"cues", "title", "start", "end"}, "JSON")
    if not isinstance(data["cues"], list) or len(data["cues"]) > MAX_CUES:
        raise SpecError(f"JSON: cues must be an array of at most {MAX_CUES} items")
    return data, [_cue(item, f"cue #{i}") for i, item in enumerate(data["cues"], 1)]


def load_show(
    raw: str | bytes, format: str, *, title: str | None = None,
    start: str | None = None, end: str | None = None,
) -> Show:
    """Parse either format. Optional overrides replace the corresponding metadata."""
    try:
        payload = raw.encode("utf-8") if isinstance(raw, str) else raw
        if len(payload) > MAX_BYTES:
            raise SpecError("input exceeds 8 MiB")
        text = payload.decode("utf-8-sig")
    except UnicodeError:
        raise SpecError("expected UTF-8 input") from None
    if format == "csv":
        data, cues = {}, _csv(text)
    elif format == "json":
        data, cues = _json(text)
    else:
        raise SpecError("input must be a .csv or .json file")
    if "start" not in data and start is None:
        raise SpecError("provide --start HH:MM or a JSON start clock")
    start_sec = clock(start if start is not None else data["start"], "show.start")
    end_sec = None
    if end is not None or "end" in data:
        end_sec = clock(end if end is not None else data["end"], "show.end")
    return Show(title if title is not None else data.get("title", "Run of show"),
                start_sec, tuple(cues), end_sec)
