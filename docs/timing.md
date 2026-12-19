# Timing contract · 排程规则

## One ordered track · 单轨时间轴

Clock values are integer seconds from show-day midnight. They never wrap.
Every cue owns its following changeover. A fixed cue start partitions the
track **before that cue**. A given end is an additional hard clock after
the final changeover. No cross-window borrowing, splitting, reordering or
automatic dropping is allowed.

一个固定开播点切开前后两个窗口，自己归入后一个。每段的间场属于这一段；
收尾时刻在最后一次间场之后。只按原顺序排，不跨窗口挪时长，也不自动删除节目。

For a window starting at the current achievable clock `S`, let `T` be the
next hard clock, `B = T − S` the budget, and `L, N, U` the sums of minimum,
nominal and maximum lengths respectively, **each including all fixed gaps**.
For played cues all three lengths become the locked length, even if outside
the original bounds. In a free tail set `B = N` for computation.

```text
scheduled content + gaps = clamp(B, L, U)
signed adjustment        = clamp(B, L, U) − N
hold after the last gap  = max(0, B − U)
unavoidable lateness     = max(0, L − B)
next start               = S + clamp(B, L, U) + hold = T + lateness
```

The last equality applies only when T exists. If a previous target was
missed, the next budget is computed from the delayed start, and may even
be negative. Because no feasible schedule can use less than L seconds,
this greedy forward pass is earliest possible at each missed target.
A later recovery does not erase an earlier conflict.

时间充足但超过上限的部分变成明确的等待；少于最短总长时就按最短播出。
下个窗口从真实可达的时刻起算，预算可以为负数。后面追回时间也不会掩盖曾经的晚点。

## Integer allocation · 整秒分摊

Let `D` be the absolute adjustment. For a cut, capacity is nominal minus
minimum; for an extension it is maximum minus nominal. The same positive
weights apply either way.

1. Sort by exact rational `capacity / weight`. While the lowest breakpoint
   is at most `remaining D / remaining weight`, fill that capacity and remove
   the item. This can only increase the per-weight quota.
2. Divide the remaining integer seconds proportionally. Use integer quotient
   and remainder, never binary floating point.
3. Give leftover seconds to the largest remainders, breaking ties in input
   order. All active quotas are strictly below capacity, so rounding up is safe.

For example, cutting 15 seconds at weights 1 and 3 produces 4 and 11 seconds.
If the latter can give up only 8 seconds, the split is 7 and 8. This is weighted
apportionment, not editorial priority. A change in total budget can move a
rounding second between cues; individual allocations are not guaranteed
monotone across separate runs.

Time: O(n log n) worst case, O(n) extra space for n cues. No loop over seconds.
A live replan uses two passes (initial schedule, then a locked prefix).

先按“可让时长 ÷ 权重”从小到大处理已触顶段落，再按权重对剩余秒数做整数除法；
尾数大的优先多分一秒，同余则按输入顺序。使用精确分数和整数，不逐秒循环。
最坏时间 O(n log n)，额外空间 O(n)。改变预算时可能重新分配尾数秒，不保证每一段单调变化。

## On-air limit · 保点切出

Within a bounded window, after reserving the current gap and all subsequent
minimum lengths and gaps, the remainder is the latest possible observed stop:

```text
limit[i]  = T − gap[i] − Σ (minimum[j] + gap[j])   for later j in this window
margin[i] = limit[i] − stop[i]
```

The limit ignores **this** cue's own planned maximum; it measures how much
real overrun the remaining show can absorb. It is null on a free tail and
can be negative relative to midnight for an impossible schedule. On a
feasible initial plan, observing a stop exactly at the limit saves that target;
one second later misses it by one second, assuming every earlier cue ran to plan.

下一固定时刻减去本段间场，再减去后续各段最短时长和间场，即本段最晚可实际结束的时刻。
该值不改变本段计划上限；没有下一固定时刻则为空。负余量意味着按这一版流程已无法保点。

## Reports · 输出字段

Reports are deterministic, with no generated timestamps or absolute source paths.
JSON schema identifier: `takeboard/v1`. UTF-8 CSV repeats the show title,
overall result and window metadata on each row.

| Key | Interpretation |
|---|---|
| `ok`, `start`, `end`, `finish` | No missed clocks, opening, requested end or null, actual finish including gap and hold. |
| `windows[].window`, `rows[].window` | One-based window number. |
| `windows[].first`, `limit` | Zero-based half-open row interval, separate from the on-air limit. |
| `windows[].start`, `target` | Integer show-day seconds. The target is null on the open tail. |
| `windows[].target_id` | ID of the next hard-start cue; null for a finish or free tail. |
| `windows[].minimum`, `nominal`, `maximum`, `available` | L, N, U and B in seconds after locking. Available is null for an open tail. |
| `windows[].adjustment`, `hold`, `miss` | Signed content change, explicit wait, unavoidable delay (seconds). |
| `rows[].start`, `stop`, `ready` | Clocks formatted HH:MM:SS; ready = stop + gap + hold. |
| `rows[].anchor`, `window_target`, `window_miss_s` | Explicit input anchor or null, next hard clock or null, and window delay repeated per row; do not sum repeated values. |
| `rows[].duration_s`, `nominal_s`, `min_s`, `max_s` | Scheduled length and original specification in seconds. |
| `rows[].delta_s`, `revision_s`, `shift_s` | Length minus nominal, length minus initial plan, start minus initial start. |
| `rows[].anchor_limit`, `margin_s` | On-air limit clock and signed spare seconds, or null. |
| `rows[].state` | `fixed`, `planned`, `cut`, `stretch`, `actual` or `frozen`. Cut/extend refer to nominal, even when live deltas refer to first plan. |

CSV empty values stand for absent optional fields. For `title`, `owner`,
`notes` or show titles beginning with `=`, `+`, `-` or `@` after stripping
leading whitespace, CSV inserts a leading apostrophe. Integer deltas remain
numbers. Use JSON when exact original text matters.

窗口索引从 1 开始，窗口内行范围使用从 0 开始的左闭右开区间。窗口的时刻字段是从午夜起的整数秒，
行内时刻则格式化为 HH:MM:SS。CSV 每行重复窗口晚点，不能直接对所有行求和。
`delta_s` 对比原定时长，`revision_s` 对比初排时长，`shift_s` 对比初排开始时刻。
