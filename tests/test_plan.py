from fractions import Fraction
from itertools import product
import random
import unittest

from takeboard import Cue, Show, SpecError, plan
from takeboard.plan import _share


def reference(amount, caps, weights):
    """Independent, slow simultaneous water-fill oracle, only for small cases."""
    out = [0] * len(caps)
    pending = set(range(len(caps)))
    while pending:
        total = sum(weights[i] for i in pending)
        quotas = {i: Fraction(amount * weights[i], total) for i in pending}
        full = {i for i in pending if quotas[i] >= caps[i]}
        if not full:
            for i in pending:
                out[i] = int(quotas[i])
                amount -= out[i]
            ordered = sorted(pending, key=lambda i: (out[i] - quotas[i], i))
            for i in ordered[:amount]:
                out[i] += 1
            break
        for i in full:
            out[i] = caps[i]
            amount -= out[i]
        pending -= full
    return out


def run(length, *cues):
    return plan(Show("T", 0, cues, length))


class Allocation(unittest.TestCase):
    def test_exhaustive_capped_shares_against_oracle(self):
        for caps in product((0, 1, 3), repeat=3):
            for weights in product((1, 2, 5), repeat=3):
                for amount in range(sum(caps) + 1):
                    self.assertEqual(_share(amount, caps, weights),
                                     reference(amount, caps, weights),
                                     (amount, caps, weights))

    def test_large_steps_do_not_depend_on_seconds(self):
        self.assertEqual(_share(10**17, [10**17] * 3, [1, 2, 1]),
                         [25 * 10**15, 50 * 10**15, 25 * 10**15])

    def test_ties_follow_input_not_identifier(self):
        cues = [Cue(k, k, 10, 1, 20) for k in "zba"]
        self.assertEqual([r.duration for r in run(28, *cues).rows], [9, 9, 10])
        self.assertEqual([r.duration for r in run(32, *cues).rows], [11, 11, 10])

    def test_weighted_cut_then_saturation(self):
        a = Cue("a", "A", 100, 95, weight=3)
        b = Cue("b", "B", 100, 50)
        self.assertEqual([r.duration for r in run(196, a, b).rows], [97, 99])
        self.assertEqual([r.duration for r in run(180, a, b).rows], [95, 85])

    def test_weighted_growth_independent_of_cut_room(self):
        a = Cue("a", "A", 10, maximum=20, weight=2)
        b = Cue("b", "B", 10, maximum=20)
        self.assertEqual([r.duration for r in run(29, a, b).rows], [16, 13])


class Anchors(unittest.TestCase):
    def test_open_tail_does_not_stretch(self):
        result = run(None, Cue("a", "A", 20, maximum=40, gap=4))
        self.assertEqual((result.finish, result.rows[0].hold), (24, 0))
        self.assertIsNone(result.rows[0].margin)

    def test_fixed_gaps_and_explicit_final_hold(self):
        row = run(90, Cue("a", "A", 20, maximum=30, gap=5)).rows[0]
        self.assertEqual((row.stop, row.hold, row.ready), (30, 55, 90))
        self.assertEqual((row.anchor_limit, row.margin), (85, 55))

    def test_early_window_does_not_borrow_from_next(self):
        result = run(180, Cue("a", "A", 80, 70, gap=2),
                     Cue("b", "B", 120, 90, at=60))
        self.assertFalse(result.ok)
        self.assertEqual([w.miss for w in result.windows], [12, 0])
        self.assertEqual(result.rows[1].start, 72)
        self.assertEqual(result.finish, 180)

    def test_negative_budget_and_impossible_before_zero(self):
        result = run(25, Cue("a", "A", 50, gap=20),
                     Cue("b", "B", 10, at=12))
        self.assertEqual(result.rows[0].anchor_limit, -8)
        self.assertEqual([w.available for w in result.windows], [12, -45])
        self.assertEqual([w.miss for w in result.windows], [58, 55])
        self.assertEqual(result.finish, 80)

    def test_interior_hold_precedes_next_clock(self):
        result = run(None, Cue("a", "A", 1, gap=5),
                     Cue("b", "B", 10, at=12))
        self.assertEqual((result.rows[0].hold, result.rows[1].start), (6, 12))
        self.assertEqual(result.finish, 22)

    def test_seeded_conservation_and_minimal_lateness(self):
        rng = random.Random(271828)
        for case in range(500):
            opening = cursor = rng.randrange(0, 500)
            cues = []
            for j in range(rng.randint(1, 22)):
                anchor = None
                if j and rng.random() < 0.25:
                    cursor += rng.randint(1, 800)
                    anchor = cursor
                length = rng.randint(1, 160)
                cues.append(Cue(str(j), "Cue", length, rng.randint(1, length),
                                length + rng.randint(0, 60), rng.randint(1, 50),
                                rng.randint(0, 30), anchor))
            end = cursor + rng.randint(1, 900) if rng.random() < 0.8 else None
            show = Show(str(case), opening, tuple(cues), end)
            result = plan(show)
            self.assertEqual(result, plan(show))
            now = opening
            for w in result.windows:
                rows = result.rows[w.first:w.limit]
                self.assertEqual(w.start, now)
                minimum = sum(r.cue.minimum + r.cue.gap for r in rows)
                max_span = sum(r.cue.maximum + r.cue.gap for r in rows)
                self.assertEqual((w.minimum, w.maximum), (minimum, max_span))
                if w.target is None:
                    self.assertEqual((w.adjustment, w.hold, w.miss), (0, 0, 0))
                else:
                    self.assertEqual(w.miss, max(0, now + minimum - w.target))
                    self.assertEqual(w.hold, max(0, w.target - now - max_span))
                for r in rows:
                    self.assertEqual(r.start, now)
                    self.assertLessEqual(r.cue.minimum, r.duration)
                    self.assertLessEqual(r.duration, r.cue.maximum)
                    self.assertGreaterEqual(r.hold, 0)
                    if w.target is not None:
                        self.assertGreaterEqual(r.margin, -w.miss)
                    now += r.duration + r.cue.gap + r.hold
                self.assertEqual(now - w.start, w.nominal + w.adjustment + w.hold)
                if w.target is not None:
                    self.assertEqual(now, w.target + w.miss)
            self.assertEqual(result.finish, now)


class LiveDesk(unittest.TestCase):
    def setUp(self):
        self.show = Show("L", 100, (Cue("a", "A", 20, 10, 30),
                                    Cue("b", "B", 20, 10, 30, gap=5),
                                    Cue("c", "C", 20, 10, 30)), 162)

    def test_unreported_prefix_is_frozen_at_plan_not_nominal(self):
        self.assertEqual(plan(self.show).rows[0].duration, 19)
        result = plan(self.show, actual={"b": 25})
        self.assertEqual([r.state for r in result.rows], ["frozen", "actual", "cut"])
        self.assertEqual([r.duration for r in result.rows], [19, 25, 13])
        self.assertEqual([r.revision for r in result.rows], [0, 6, -6])
        self.assertEqual([r.shift for r in result.rows], [0, 0, 6])

    def test_through_clock_is_before_changeover(self):
        result = plan(self.show, through=("b", 144))
        self.assertEqual(result.rows[1].stop, 144)
        self.assertEqual(result.rows[2].start, 149)
        self.assertEqual(result, plan(self.show, actual={"b": 25}))

    def test_actual_ignores_own_bounds_without_hiding_conflict(self):
        result = plan(self.show, actual={"a": 45})
        self.assertEqual(result.rows[0].duration, 45)
        self.assertEqual(result.windows[0].miss, 8)
        self.assertEqual(result.rows[0].margin, -8)

    def test_multiple_observations_preserve_gaps_on_skip(self):
        result = plan(self.show, actual={"a": 15, "b": 0})
        self.assertEqual([r.duration for r in result.rows], [15, 0, 30])
        self.assertEqual(result.rows[2].start, 120)
        self.assertEqual(result.rows[2].hold, 12)

    def test_past_miss_remains_visible_even_when_finish_recovers(self):
        show = Show("L", 0, (Cue("a", "A", 10), Cue("b", "B", 20, 5, at=10)), 30)
        result = plan(show, actual={"a": 20, "b": 10})
        self.assertFalse(result.ok)
        self.assertEqual([w.miss for w in result.windows], [10, 0])
        self.assertEqual(result.finish, 30)

    def test_reject_bad_corrections(self):
        for kwargs in ({"actual": {"a": -1}}, {"actual": {"a": True}},
                       {"actual": {"wrong": 2}}, {"through": ("b", 100)},
                       {"through": ("wrong", 110)},
                       {"actual": {"a": 8}, "through": ("b", 140)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(SpecError):
                plan(self.show, **kwargs)

    def test_anchor_limit_is_tight_to_one_second(self):
        rng = random.Random(9817)
        for _ in range(120):
            cues = tuple(Cue(str(i), "A", 10, rng.randint(1, 10), rng.randint(10, 15),
                             rng.randint(1, 10), rng.randint(0, 8))
                         for i in range(rng.randint(1, 9)))
            minimum = sum(c.minimum + c.gap for c in cues)
            show = Show("Live", 0, cues, minimum + rng.randint(0, 90))
            base = plan(show)
            for r in base.rows:
                exact = plan(show, through=(r.cue.id, r.anchor_limit))
                late = plan(show, through=(r.cue.id, r.anchor_limit + 1))
                self.assertTrue(exact.ok)
                self.assertEqual(late.windows[0].miss, 1)

    def test_all_skipped_open_tail_can_be_zero_length(self):
        show = Show("Zero", 0, (Cue("a", "A", 1),))
        result = plan(show, actual={"a": 0})
        self.assertTrue(result.ok)
        self.assertEqual(result.finish, 0)
