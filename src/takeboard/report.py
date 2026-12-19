"""Stable machine exports and compact bilingual console output."""

from __future__ import annotations

import csv
from dataclasses import asdict
from io import StringIO
import json

from .plan import Plan, Row, Window


STATES = {
    "actual": "Actual 实录",
    "frozen": "Frozen 锁定",
    "cut": "Cut 压缩",
    "stretch": "Extend 延长",
    "fixed": "Fixed 定长",
    "planned": "Plan 原长",
}


def at(seconds: int) -> str:
    if seconds < 0:
        return "-" + at(-seconds)
    hour, rem = divmod(seconds, 3600)
    return f"{hour:02}:{rem // 60:02}:{rem % 60:02}"


def span(seconds: int, *, signed: bool = False) -> str:
    sign = "-" if seconds < 0 else "+" if signed and seconds else ""
    seconds = abs(seconds)
    return sign + (at(seconds) if seconds >= 3600 else f"{seconds // 60:02}:{seconds % 60:02}")


def target_id(result: Plan, w: Window) -> str | None:
    return result.rows[w.limit].cue.id if w.limit < len(result.rows) else None


def target_name(result: Plan, w: Window) -> str:
    if w.target is None:
        return "Free end 自由收尾"
    label = target_id(result, w) or "Finish 收尾"
    return f"{label} @ {at(w.target)}"


def conflict(result: Plan, w: Window) -> str:
    first = result.rows[w.first].cue.id
    last = result.rows[w.limit - 1].cue.id
    return (f"{first} → {last}: {target_name(result, w)} · "
            f"Late 晚点 {span(w.miss)} · Min 最短 {span(w.minimum)} · "
            f"Budget 可用 {span(w.available)} · Earliest 最早 {at(w.target + w.miss)}")


def _row_data(r: Row, index: int, w: Window) -> dict:
    return {
        "window": index, "id": r.cue.id, "title": r.cue.title, "owner": r.cue.owner,
        "start": at(r.start), "stop": at(r.stop), "duration_s": r.duration,
        "nominal_s": r.cue.duration, "min_s": r.cue.minimum, "max_s": r.cue.maximum,
        "weight": r.cue.weight, "delta_s": r.delta, "state": r.state,
        "shift_s": r.shift, "revision_s": r.revision,
        "anchor_limit": at(r.anchor_limit) if r.anchor_limit is not None else None,
        "margin_s": r.margin,
        "gap_s": r.cue.gap, "hold_s": r.hold, "ready": at(r.ready),
        "anchor": at(r.cue.at) if r.cue.at is not None else None,
        "window_target": at(w.target) if w.target is not None else None,
        "window_miss_s": w.miss, "notes": r.cue.notes,
    }


def _rows(result: Plan):
    for i, w in enumerate(result.windows, 1):
        for r in result.rows[w.first:w.limit]:
            yield _row_data(r, i, w)


def json_report(result: Plan) -> str:
    """All numbers except indices and weights are integer seconds."""
    windows = []
    for i, w in enumerate(result.windows, 1):
        data = asdict(w)
        data.update(window=i, target_id=target_id(result, w), available=w.available)
        windows.append(data)
    document = {
        "schema": "takeboard/v1", "ok": result.ok, "title": result.show.title,
        "start": at(result.show.start),
        "end": at(result.show.end) if result.show.end is not None else None,
        "finish": at(result.finish), "windows": windows, "rows": list(_rows(result)),
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def _sheet_cell(value: object) -> object:
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def csv_report(result: Plan) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    for i, row in enumerate(_rows(result)):
        record = {"show": result.show.title, "ok": result.ok, **row}
        if not i:
            writer.writerow(record.keys())
        writer.writerow(_sheet_cell(v) for v in record.values())
    return output.getvalue()


def text_report(result: Plan) -> str:
    status = "ON TIME 准点" if result.ok else "CONFLICT 冲突"
    lines = [
        f"{result.show.title} | {status}",
        f"{at(result.show.start)} → {at(result.finish)}  ·  {len(result.rows)} cues 节目",
    ]
    for w in result.windows:
        if w.miss:
            lines.append("! " + conflict(result, w))
    live = any(r.state == "actual" for r in result.rows)
    for i, w in enumerate(result.windows, 1):
        lines.append(f"\n[{i:02}] → {target_name(result, w)}" +
                     (f"  ! {span(w.miss)} late 晚点" if w.miss else ""))
        for r in result.rows[w.first:w.limit]:
            owner = f" / {r.cue.owner}" if r.cue.owner else ""
            diff = r.revision if live else r.delta
            delta = f" {span(diff, signed=True)}" if diff else ""
            lines.append(f"{at(r.start)}–{at(r.stop)}  {span(r.duration)}  "
                         f"{r.cue.id}  {r.cue.title}{owner}  [{STATES[r.state]}{delta}]")
            if r.anchor_limit is not None:
                lines.append(f"    Limit 保点切出 {at(r.anchor_limit)} · "
                             f"Margin 余量 {span(r.margin, signed=True)}")
            if r.cue.notes:
                lines.append("    " + r.cue.notes)
            if r.cue.gap:
                lines.append(f"    {at(r.stop)}  Changeover 间场 {span(r.cue.gap)}")
            if r.hold:
                lines.append(f"    {at(r.stop + r.cue.gap)}  Hold 等待 {span(r.hold)}")
    lines.append("\nΔ vs first plan 相对初排" if live else "\nΔ vs nominal 相对原长")
    return "\n".join(lines) + "\n"
