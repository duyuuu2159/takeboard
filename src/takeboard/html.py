"""A self-contained desk sheet. No remote resources or script execution."""

from __future__ import annotations

from html import escape
from importlib.resources import files

from .plan import Plan, Row, Window
from .report import STATES, at, conflict, span, target_name


def _clock_band(result: Plan) -> str:
    # Each block has a fixed width in integer millionths, rounded only for display.
    pieces = []
    length = result.finish - result.show.start
    if not length:
        return ""
    for i, w in enumerate(result.windows):
        size = result.rows[w.limit - 1].ready - w.start
        style = "late" if w.miss else f"tone{i % 3}"
        pieces.append(f'<span class="{style}" style="flex-grow:{size * 1_000_000 // length}"></span>')
    return '<div class="band" aria-hidden="true">' + "".join(pieces) + "</div>"


def _metric(name: str, value: str) -> str:
    return f"<div><dt>{name}</dt><dd>{value}</dd></div>"


def _heading(result: Plan, live: bool) -> str:
    status = "On time · 准点" if result.ok else "Conflict · 冲突"
    revision = "Live replan · 实时重排" if live else "Run of show · 流程单"
    metrics = (
        _metric("Start 开场", at(result.show.start))
        + _metric("Finish 收尾", at(result.finish))
        + _metric("Length 总长", span(result.finish - result.show.start))
        + _metric("Gaps 间场", span(sum(r.cue.gap for r in result.rows)))
        + _metric("Hold 等待", span(sum(r.hold for r in result.rows)))
    )
    issues = "".join(f"<li>{escape(conflict(result, w))}</li>" for w in result.windows if w.miss)
    if issues:
        issues = f'<aside><h2>Missed anchors · 未达固定时刻</h2><ul>{issues}</ul></aside>'
    klass = "good" if result.ok else "bad"
    return f"""
    <header>
      <div class="mast">
        <div class="word"><i aria-hidden="true"></i>Takeboard</div>
        <span>{revision}</span>
      </div>
      <div class="headline">
        <h1>{escape(result.show.title)}</h1><strong class="status {klass}">{status}</strong>
      </div>
      <dl>{metrics}</dl>{_clock_band(result)}
    </header>{issues}"""


def _cue(row: Row, number: int, live: bool) -> str:
    cue = row.cue
    delta = row.revision if live else row.delta
    marker = f'<b class="delta">{span(delta, signed=True)}</b>' if delta else ""
    notes = f"<small>{escape(cue.notes)}</small>" if cue.notes else ""
    shift = f'<em>Δ {span(row.shift, signed=True)}</em>' if row.shift else ""
    gap = f'<span>{span(cue.gap)}</span>' if cue.gap else '<span class="dim">—</span>'
    hold = (f'<small class="hold">Hold 等待 {span(row.hold)}</small>' if row.hold else "")
    limit = '<span class="dim">—</span>'
    if row.anchor_limit is not None:
        tone = "bad" if row.margin < 0 else "good" if row.margin else ""
        limit = (f'<span>{at(row.anchor_limit)}</span>'
                 f'<small class="{tone}">{span(row.margin, signed=True)}</small>')
    owner = escape(cue.owner) if cue.owner else "—"
    return f"""
    <tr>
      <td class="index">{number:02}</td>
      <td class="clock"><b>{at(row.start)}</b><small>{at(row.stop)}</small>{shift}</td>
      <th scope="row"><span class="cue-id">{escape(cue.id)}</span>{escape(cue.title)}{notes}</th>
      <td class="owner" data-label="Lead 负责">{owner}</td>
      <td class="length" data-label="Length 时长"><b>{span(row.duration)}</b>
        {marker}<small class="{row.state}">{STATES[row.state]}</small></td>
      <td class="limit" data-label="Limit 保点切出">{limit}</td>
      <td class="gap" data-label="Gap 间场">{gap}{hold}</td>
    </tr>"""


def _section(result: Plan, w: Window, i: int, live: bool) -> str:
    target = escape(target_name(result, w))
    budget = "—" if w.available is None else span(w.available)
    issue = f'<strong class="bad">Late 晚点 {span(w.miss)}</strong>' if w.miss else ""
    rows = "".join(_cue(result.rows[j], j + 1, live) for j in range(w.first, w.limit))
    return f"""
    <section>
      <div class="window">
        <h2><span class="tag">{i:02}</span> → {target}</h2>
        <div>Min 最短 <b>{span(w.minimum)}</b> · Budget 可用 <b>{budget}</b> {issue}</div>
      </div>
      <table aria-label="{target}">
        <thead><tr>
          <th scope="col">#</th><th scope="col">In / Out 起止</th>
          <th scope="col">Cue / Notes 节目及提示</th><th scope="col">Lead 负责</th>
          <th scope="col">Length 时长</th><th scope="col">Limit 保点切出</th>
          <th scope="col">Gap 间场</th>
        </tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </section>"""


def html_report(result: Plan) -> str:
    css = files("takeboard").joinpath("desk.css").read_text(encoding="utf-8")
    live = any(r.state == "actual" for r in result.rows)
    title = escape(result.show.title)
    sections = "".join(_section(result, w, i, live) for i, w in enumerate(result.windows, 1))
    note = "Δ vs first plan · 相对初排" if live else "Δ vs nominal · 相对原长"
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
  <title>{title} — Takeboard</title>
  <style>{css}</style>
</head>
<body>
  <main>
{_heading(result, live)}{sections}
    <p class="key">Limit = last stop that saves the next anchor, not the cue maximum.
      <span lang="zh">保点切出是守住下一固定时刻的最晚结束时间，不是排程上限。</span></p>
    <footer><b>Takeboard</b><span>{len(result.rows)} cues 节目 · {note}</span>
      <span>Gap then hold · 先间场后等待</span></footer>
  </main>
</body>
</html>
"""
