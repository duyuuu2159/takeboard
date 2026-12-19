"""Plan disjoint anchor windows in chronological order using exact arithmetic."""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Mapping, Sequence

from .model import Cue, Show, SpecError, checked_int


@dataclass(frozen=True)
class Row:
    cue: Cue
    start: int
    duration: int
    state: str
    hold: int = 0
    shift: int = 0
    revision: int = 0
    anchor_limit: int | None = None

    @property
    def stop(self) -> int:
        return self.start + self.duration

    @property
    def delta(self) -> int:
        return self.duration - self.cue.duration

    @property
    def margin(self) -> int | None:
        """Observed-stop tolerance; not permission to exceed the planned maximum."""
        return None if self.anchor_limit is None else self.anchor_limit - self.stop

    @property
    def ready(self) -> int:
        return self.stop + self.cue.gap + self.hold


@dataclass(frozen=True)
class Window:
    first: int            # inclusive cue index
    limit: int            # exclusive cue index
    start: int            # earliest actual window start
    target: int | None    # next hard clock, None for a free tail
    minimum: int          # all amounts include fixed gaps
    nominal: int          # substitution of actual/frozen durations already applied
    maximum: int
    adjustment: int       # change applied to the remaining flexible material
    hold: int             # explicit padding after final gap
    miss: int             # earliest achievable lateness at target

    @property
    def available(self) -> int | None:
        return None if self.target is None else self.target - self.start


@dataclass(frozen=True)
class Plan:
    show: Show
    rows: tuple[Row, ...]
    windows: tuple[Window, ...]

    @property
    def ok(self) -> bool:
        return not any(w.miss for w in self.windows)

    @property
    def finish(self) -> int:
        return self.rows[-1].ready


def _share(amount: int, room: Sequence[int], weights: Sequence[int]) -> list[int]:
    """Capped weighted quotas, largest remainders, then stable input order.

    Preconditions: 0 <= amount <= sum(room); weights are positive integers.
    Sort once by the breakpoint room/weight; after saturating any item, the
    quota per unit weight can only increase. No per-second iteration.
    """
    shares = [0] * len(room)
    if not amount:
        return shares
    order = sorted(range(len(room)), key=lambda i: Fraction(room[i], weights[i]))
    total_weight = sum(weights)
    for offset, index in enumerate(order):
        if room[index] * total_weight > amount * weights[index]:
            active = order[offset:]
            break
        shares[index] = room[index]
        amount -= shares[index]
        total_weight -= weights[index]
    else:
        return shares  # every cap filled
    remainders = []
    for i in active:
        shares[i], remainder = divmod(amount * weights[i], total_weight)
        remainders.append((-remainder, i))
    leftover = amount - sum(shares[i] for i in active)
    for _, i in sorted(remainders)[:leftover]:
        shares[i] += 1
    return shares


def _schedule(show: Show, locked: Mapping[str, tuple[int, str]]) -> Plan:
    rows: list[Row] = []
    windows: list[Window] = []
    cursor = show.start
    begin = 0
    boundaries = [(i, c.at) for i, c in enumerate(show.cues) if i and c.at is not None]
    boundaries.append((len(show.cues), show.end))
    for limit, target in boundaries:
        group = show.cues[begin:limit]
        nominal = [locked[c.id][0] if c.id in locked else c.duration for c in group]
        cut = [0 if c.id in locked else c.duration - c.minimum for c in group]
        grow = [0 if c.id in locked else c.maximum - c.duration for c in group]
        wanted = sum(nominal) + sum(c.gap for c in group)
        low, high = wanted - sum(cut), wanted + sum(grow)
        available = wanted if target is None else target - cursor
        change = min(high, max(low, available)) - wanted
        hold = max(0, available - high)
        miss = max(0, low - available)
        windows.append(Window(begin, limit, cursor, target, low, wanted, high, change, hold, miss))
        shares = _share(abs(change), cut if change < 0 else grow, [c.weight for c in group])
        suffix_minimum = low
        for i, cue in enumerate(group):
            # Last possible ACTUAL stop preserving this window's target, regardless
            # of this cue's own maximum. Keep its gap and every later minimum.
            suffix_minimum -= nominal[i] - cut[i] + cue.gap
            latest = None if target is None else target - suffix_minimum - cue.gap
            duration = nominal[i] + (-shares[i] if change < 0 else shares[i])
            if cue.id in locked:
                state = locked[cue.id][1]
            elif duration != cue.duration:
                state = "cut" if change < 0 else "stretch"
            else:
                state = "fixed" if cue.minimum == cue.maximum else "planned"
            row = Row(cue, cursor, duration, state, hold if i == len(group) - 1 else 0,
                      anchor_limit=latest)
            rows.append(row)
            cursor = row.ready
        begin = limit
    return Plan(show, tuple(rows), tuple(windows))


def plan(
    show: Show, *, actual: Mapping[str, int] | None = None, through: tuple[str, int] | None = None
) -> Plan:
    """Replan without changing the durations of finished cues.

    actual: observed lengths keyed by cue ID. Missing entries up to the last
    observation keep their original scheduled lengths.
    through: (ID, observed wall-clock stop) assumes all earlier cues ran to plan.
    """
    if actual and through is not None:
        raise SpecError("choose actual durations or a through clock, not both")
    base = _schedule(show, {})
    if not actual and through is None:
        return base
    positions = {cue.id: i for i, cue in enumerate(show.cues)}
    if through is not None:
        name, stop = through
        if name not in positions:
            raise SpecError(f"through: unknown cue {name!r}")
        checked_int(stop, f"{name}.stop")
        duration = stop - base.rows[positions[name]].start
        if duration < 0:
            raise SpecError(f"{name}: observed stop precedes the scheduled start")
        actual = {name: duration}
    assert actual
    for key, duration in actual.items():
        if key not in positions:
            raise SpecError(f"actual: unknown cue {key!r}")
        checked_int(duration, f"{key}.actual")
    last = max(positions[key] for key in actual)
    locked = {
        r.cue.id: (actual[r.cue.id], "actual") if r.cue.id in actual else (r.duration, "frozen")
        for r in base.rows[:last + 1]
    }
    live = _schedule(show, locked)
    rows = tuple(replace(r, shift=r.start - b.start, revision=r.duration - b.duration)
                 for r, b in zip(live.rows, base.rows))
    return replace(live, rows=rows)
