"""Graduation Survival 2, the analysis (longtail/analyze.py and longtail/lt2.py), offline.

One rule in one place: the fast Kaplan-Meier equals the old one float for float, delayed entry counts a graduation
only from the age at which it was first seen, silent pools die on an hourly grid (R1, behind SILENT_ZERO), day candles
carry the fate to 90 days with the gap rule (R2), the rug / creator / seller joins (R3), the data block every page
reads (compute) and the read-only counts command. No network, no key; every database is a temporary file."""
import math
import os
import random
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from longtail import analyze as A  # noqa: E402


def km_ref(items, checkpoints=A.CHECKPOINTS):
    """The body of analyze.km as it was on 8 Dec 2026 (one pass over every item per event time), kept as the
    reference the fast version must equal."""
    times = sorted({e for e, _ in items if e is not None})
    s, curve = 1.0, []
    for t in times:
        at_risk = sum(1 for e, last in items if (e if e is not None else last) >= t)
        deaths = sum(1 for e, _ in items if e == t)
        if at_risk:
            s *= 1 - deaths / at_risk
        curve.append((t, s))
    res = {}
    for cp in checkpoints:
        val = 1.0
        for t, sv in curve:
            if t <= cp:
                val = sv
        at_risk = sum(1 for e, last in items if (e if e is not None else last) >= cp)
        res[cp] = {"survival": round(val, 4), "at_risk": at_risk}
    return res, curve


def km_entry_ref(items, entry, checkpoints):
    """Delayed entry by the definition, one pass per event time: at risk at t when entry < t <= exit; an item whose
    exit is at or before its entry never counts."""
    kept = [(e, last, en) for (e, last), en in zip(items, entry) if (e if e is not None else last) > en]
    times = sorted({e for e, _l, _en in kept if e is not None})
    s, curve, risk = 1.0, [], {}
    for t in times:
        n = sum(1 for e, last, en in kept if en < t <= (e if e is not None else last))
        d = sum(1 for e, _l, _en in kept if e == t)
        s *= 1 - d / n
        curve.append((t, s))
        risk[t] = n
    res, prev = {}, None
    for cp in sorted(checkpoints):
        val = 1.0
        for t, sv in curve:
            if t <= cp:
                val = sv
        n = sum(1 for e, last, en in kept if en < cp <= (e if e is not None else last))
        between = [risk[t] for t in times if (prev is None or t > prev) and t <= cp]
        res[cp] = {"survival": round(val, 4), "at_risk": n, "min_risk": min([n] + between)}
        prev = cp
    return res, curve


def _random_items(rng, n, ties=True):
    items = []
    for _ in range(n):
        last = rng.choice((0.5, 1, 2, 6, 24, 24.0, 30, 72, 168, 170)) if ties else rng.uniform(0.01, 400)
        if rng.random() < 0.6:
            items.append((last, last))
        else:
            items.append((None, last))
    return items


class Km(unittest.TestCase):
    def test_equal_to_the_old_body_on_random_inputs(self):
        rng = random.Random(11)
        cases = [[], [(3, 3)], [(None, 3)], [(None, 5)] * 7, [(2, 2)] * 5, [(0, 0), (None, 0)]]
        for k in range(60):
            cases.append(_random_items(rng, rng.randint(1, 120), ties=k % 2 == 0))
        for items in cases:
            for cps in (A.CHECKPOINTS, (1, 6, 24, 72, 168, 720, 1440, 2160), (5000,), (0.25, 0.5)):
                want, got = km_ref(items, cps), A.km(items, cps)
                self.assertEqual(got, want, (items[:5], cps))   # same floats, same keys, same curve
                self.assertEqual(A.km(items, cps, entry=None), want)

    def test_steps_are_the_sweep_km_multiplies(self):
        items = [(2, 2), (2, 2), (None, 30), (50, 50), (None, 1)]
        self.assertEqual(A.km_steps(items), [(2, 2, 4), (50, 1, 1)])
        self.assertEqual(A.km_steps([]), [])
        self.assertEqual(A.km_steps([(None, 9)]), [])

    def test_fast_on_a_production_sized_group(self):
        rng = random.Random(3)
        items = _random_items(rng, 11_400, ties=False)
        entry = [0 if rng.random() < 0.3 else rng.uniform(0, 300) for _ in items]
        t0 = time.perf_counter()
        A.km(items, (1, 6, 24, 72, 168, 720, 1440, 2160))
        t1 = time.perf_counter()
        A.km(items, (1, 6, 24, 72, 168, 720, 1440, 2160), entry=entry)
        t2 = time.perf_counter()
        self.assertLess(t1 - t0, 0.5)
        self.assertLess(t2 - t1, 0.5)


class KmEntry(unittest.TestCase):
    def test_dead_before_entry_never_counts(self):
        # found at 10 h, already dead at 5 h: no death, no risk; the other two decide the curve
        items = [(5, 5), (20, 20), (None, 40)]
        res, curve = A.km(items, (6, 24, 72), entry=[10, 0, 0])
        self.assertEqual(curve, [(20, 0.5)])
        self.assertEqual(res[6]["survival"], 1.0)
        self.assertEqual(res[6]["at_risk"], 2)
        self.assertEqual(res[24]["survival"], 0.5)
        # an event exactly at the entry age is "at or before": dropped as well
        res2, curve2 = A.km([(10, 10), (None, 40)], (24,), entry=[10, 0])
        self.assertEqual(curve2, [])
        self.assertEqual(res2[24]["at_risk"], 1)

    def test_risk_set_is_entry_lt_t_le_exit(self):
        # three watched from the start, two found at 100 h (history): they join the risk set only after 100 h
        items = [(1, 1), (None, 200), (None, 200), (150, 150), (None, 300)]
        entry = [0, 0, 0, 100, 100]
        self.assertEqual(A.km_steps(items, entry), [(1, 1, 3), (150, 1, 4)])
        res, _curve = A.km(items, (24, 100, 168, 250), entry=entry)
        self.assertEqual(res[24]["at_risk"], 2)
        self.assertEqual(res[100]["at_risk"], 2)    # entry < t: an item found at exactly 100 h is not yet at risk at 100
        self.assertEqual(res[168]["at_risk"], 3)
        self.assertEqual(res[250]["at_risk"], 1)
        self.assertAlmostEqual(res[168]["survival"], round((2 / 3) * (3 / 4), 4))
        # without entry the two late finds would count as watched from minute 0 (the inflated number)
        self.assertGreater(A.km(items, (168,))[0][168]["survival"], res[168]["survival"])

    def test_min_risk_is_the_smallest_risk_set_since_the_previous_checkpoint(self):
        items = [(2, 2)] * 3 + [(None, 10)] + [(30, 30)] + [(None, 60)] * 5
        entry = [0] * 4 + [20] * 6
        res, _ = A.km(items, (6, 24, 72), entry=entry)
        self.assertEqual(res[6]["min_risk"], 1)      # at 6 h only the one censored at 10 h is still watched
        self.assertEqual(res[24]["min_risk"], 6)     # nothing dies in (6, 24]; six are at risk at 24 h
        self.assertEqual(res[72]["min_risk"], 0)     # nobody is watched to 72 h
        self.assertNotIn("min_risk", A.km(items, (6,))[0][6])

    def test_equal_to_the_definition_on_random_inputs(self):
        rng = random.Random(5)
        for k in range(80):
            items = _random_items(rng, rng.randint(1, 90), ties=k % 2 == 0)
            entry = [rng.choice((0, 0, 0.5, 2, 24, 168, 200)) for _ in items]
            cps = (1, 6, 24, 72, 168, 720)
            want = km_entry_ref(items, entry, cps)
            got = A.km(items, cps, entry=entry)
            self.assertEqual(got[1], want[1])
            self.assertEqual(got[0], want[0])

    def test_none_entry_reads_as_zero(self):
        items = [(3, 3), (None, 9)]
        self.assertEqual(A.km(items, (6,), entry=[None, None])[1], A.km(items, (6,), entry=[0, 0])[1])


class Band(unittest.TestCase):
    def test_single_step_by_hand(self):
        # 10 at risk, 2 die: S = 0.8; Greenwood sum 2 / (10 * 8) = 0.025; se on the log(-log) scale = sqrt(0.025) /
        # |ln 0.8| = 0.70857; k = exp(1.96 * se) = 4.0100; lo = 0.8 ** k = 0.4087, hi = 0.8 ** (1 / k) = 0.9459
        steps = A.km_steps([(1, 1)] * 2 + [(None, 5)] * 8)
        lo, hi = A.km_band(steps, (1,))[1]
        self.assertAlmostEqual(lo, 0.4087, places=3)
        self.assertAlmostEqual(hi, 0.9459, places=3)

    def test_lo_le_s_le_hi_and_none_at_zero_or_one(self):
        rng = random.Random(9)
        for _ in range(40):
            items = _random_items(rng, rng.randint(5, 200), ties=False)
            entry = [0 if rng.random() < 0.5 else rng.uniform(0, 100) for _ in items]
            cps = (1, 6, 24, 72, 168, 720)
            res, _ = A.km(items, cps, entry=entry)
            band = A.km_band(A.km_steps(items, entry), cps)
            for cp in cps:
                lo, hi = band[cp]
                s = res[cp]["survival"]
                if s in (0.0, 1.0) and lo is None:
                    self.assertIsNone(hi)
                    continue
                self.assertIsNotNone(lo, (cp, s))
                self.assertLessEqual(lo, s + 1e-4)
                self.assertGreaterEqual(hi, s - 1e-4)
                self.assertTrue(0 < lo <= hi < 1)
        self.assertEqual(A.km_band([], (24,)), {24: (None, None)})                     # nobody died: S = 1
        self.assertEqual(A.km_band(A.km_steps([(1, 1)]), (24,)), {24: (None, None)})   # everybody died: S = 0
        self.assertTrue(all(math.isfinite(x) for x in A.km_band(A.km_steps([(1, 1), (None, 2)]), (24,))[24]))


if __name__ == "__main__":
    unittest.main()
