"""Graduation Survival 2, the rug rule (longtail/crash.py), without network or database: "in its first 6 hours the
price fell 80 % or more within 5 minutes and never came back to half of the level before the fall". The shapes are
the ones seen on real graduations on 8 Dec 2026 (pump then dump, bleed then dump, slow bleeders)."""
import unittest

from longtail import crash

C = 1_765_000_000      # creation time (not on a minute boundary: the first candle starts 40 s before it)
T0 = C - 40


def candles(seq, t0=T0):
    """[(minute, open, high, low, close)] -> minute candles (ts, o, h, l, c, v), oldest first."""
    return [(t0 + 60 * m, o, h, lo, c, 1000.0) for m, o, h, lo, c in seq]


def flat(m0, m1, p):
    return [(m, p, p, p, p) for m in range(m0, m1)]


class Rule(unittest.TestCase):
    def test_pump_then_one_candle_minus_96_is_a_rug(self):
        rows = candles([(0, 1, 1.5, 1, 1.5), (1, 1.5, 2.2, 1.5, 2.2), (2, 2.2, 3, 2.2, 3.0),
                        (3, 3.0, 3.0, 0.12, 0.12)] + flat(4, 60, 0.05))
        r = crash.rule(rows, C, 1.0)
        self.assertEqual(r["crash"], 1)
        self.assertAlmostEqual(r["crash_min"], (T0 + 180 - C) / 60)
        self.assertAlmostEqual(r["pre_x"], 3.0)
        self.assertAlmostEqual(r["bottom_x"], 0.05)
        self.assertAlmostEqual(r["after_x"], 0.12 / 3.0)
        self.assertAlmostEqual(r["peak_x"], 3.0)
        self.assertEqual(r["n_min"], 60)

    def test_bleed_then_one_minute_minus_85_is_a_rug(self):
        rows = candles([(m, 1 - 0.01 * m, 1 - 0.01 * m, 1 - 0.01 * (m + 1), 1 - 0.01 * (m + 1)) for m in range(30)]
                       + [(30, 0.70, 0.70, 0.105, 0.11)] + flat(31, 90, 0.08))
        r = crash.rule(rows, C, 1.0)
        self.assertEqual(r["crash"], 1)
        self.assertAlmostEqual(r["crash_min"], (T0 + 30 * 60 - C) / 60)
        self.assertLess(r["pre_x"], 0.76)                # the level before the fall is the bled price, not the start
        self.assertGreater(r["pre_x"], 0.69)
        self.assertAlmostEqual(r["peak_x"], 1.0)

    def test_slow_bleeders_are_not_rugs(self):
        for worst_minute, five_min in ((0.22, 0.43), (0.32, 0.48)):
            seq, p = [], 1.0
            for m in range(0, 120):
                if m == 20:
                    lo = p * (1 - worst_minute)
                    seq.append((m, p, p, lo, lo))
                    p = lo
                elif 21 <= m <= 24:
                    step = (1 - five_min) / (1 - worst_minute)       # the rest of the 5-minute fall
                    lo = p * step ** 0.25
                    seq.append((m, p, p, lo, lo))
                    p = lo
                else:
                    seq.append((m, p, p, p * 0.999, p * 0.999))
                    p *= 0.999
            r = crash.rule(candles(seq), C, 1.0)
            self.assertEqual(r["crash"], 0, (worst_minute, five_min))
            self.assertIsNone(r["crash_min"])
            self.assertEqual(r["n_min"], 120)
            self.assertAlmostEqual(r["peak_x"], 1.0)

    def test_the_edge_of_the_fall(self):
        for low, want in ((0.197, 1), (0.2, 1), (0.21, 0)):
            rows = candles(flat(0, 10, 1.0) + [(10, 1.0, 1.0, low, low)] + flat(11, 40, low))
            self.assertEqual(crash.rule(rows, C, 1.0)["crash"], want, low)

    def test_coming_back_to_half_is_not_a_rug(self):
        for back, want in ((0.40, 1), (0.5, 1), (0.55, 0)):
            rows = candles(flat(0, 10, 2.0) + [(10, 2.0, 2.0, 0.2, 0.2)] + flat(11, 50, 0.2)
                           + [(50, 0.2, 2.0 * back, 0.2, 2.0 * back)] + flat(51, 80, 0.3))
            r = crash.rule(rows, C, 1.0)
            self.assertEqual(r["crash"], want, back)
            if want:
                self.assertAlmostEqual(r["after_x"], back)

    def test_a_wick_that_recovers_then_a_real_crash_counts_at_the_real_one(self):
        rows = candles(flat(0, 10, 1.0) + [(10, 1.0, 1.0, 0.1, 0.9)] + flat(11, 40, 0.9)
                       + [(40, 0.9, 0.9, 0.05, 0.05)] + flat(41, 80, 0.04))
        r = crash.rule(rows, C, 1.0)
        self.assertEqual(r["crash"], 1)
        self.assertAlmostEqual(r["crash_min"], (T0 + 40 * 60 - C) / 60)
        self.assertAlmostEqual(r["pre_x"], 0.9)

    def test_a_crash_in_the_first_minute_is_measured_against_the_graduation_price(self):
        rows = candles([(0, 1.0, 1.0, 0.05, 0.06)] + flat(1, 30, 0.05))
        r = crash.rule(rows, C, 1.0)
        self.assertEqual((r["crash"], r["crash_min"]), (1, 0.0))       # the candle starts before `created`: minute 0
        self.assertAlmostEqual(r["pre_x"], 1.0)
        self.assertAlmostEqual(r["bottom_x"], 0.05)
        # without a graduation price the first open stands in for it
        self.assertEqual(crash.rule(rows, C, None)["crash"], 1)
        # the graduation price counts for the first 5 minutes only
        late = candles([(8, 0.3, 0.3, 0.05, 0.3)] + flat(9, 30, 0.3))
        self.assertEqual(crash.rule(late, C, 1.0)["crash"], 0)

    def test_five_minutes_are_measured_on_time_not_on_candles(self):
        # sparse minutes: the last close before the fall is 7 minutes old, so it is outside the 5-minute window
        sparse = candles([(0, 1, 1, 1, 1), (1, 1, 2, 1, 2.0), (8, 0.3, 0.3, 0.25, 0.3), (9, 0.3, 0.3, 0.28, 0.3)])
        self.assertEqual(crash.rule(sparse, C, 1.0)["crash"], 0)
        # the same fall 4 minutes after that close is inside it
        near = candles([(0, 1, 1, 1, 1), (1, 1, 2, 1, 2.0), (5, 0.3, 0.3, 0.25, 0.3), (9, 0.3, 0.3, 0.28, 0.3)])
        r = crash.rule(near, C, 1.0)
        self.assertEqual(r["crash"], 1)
        self.assertAlmostEqual(r["pre_x"], 2.0)
        # ... and a 10-minute window sees the sparse one too
        self.assertEqual(crash.rule(sparse, C, 1.0, win_s=600)["crash"], 1)

    def test_only_the_first_six_hours_count(self):
        rows = candles(flat(0, 5, 1.0) + [(400, 1.0, 1.0, 0.01, 0.01)])     # minute 400 is past the window
        r = crash.rule(rows, C, 1.0)
        self.assertEqual((r["crash"], r["n_min"]), (0, 5))
        before = candles([(-3, 9.0, 9.0, 9.0, 9.0)] + flat(0, 5, 1.0))        # a candle before the pool existed
        self.assertEqual(crash.rule(before, C, 1.0)["n_min"], 5)

    def test_no_candles(self):
        r = crash.rule([], C, 1.0)
        self.assertEqual((r["crash"], r["n_min"], r["crash_min"], r["peak_x"]), (0, 0, None, None))
        self.assertEqual(crash.rule(None, C, 1.0)["n_min"], 0)
        self.assertEqual(crash.rule([(C, 1, 1, 1, 1, 1)], None, 1.0)["n_min"], 0)
        self.assertEqual(crash.row([], C, 1.0), (0, None, None, None, None, None, None, None))

    def test_unsorted_and_broken_rows_do_not_raise(self):
        rows = candles(flat(0, 10, 1.0) + [(10, 1.0, 1.0, 0.1, 0.1)] + flat(11, 20, 0.1))
        mixed = list(reversed(rows)) + [(C + 60, None, None, None, None, None), ("x",), ()]
        self.assertEqual(crash.rule(mixed, C, 1.0)["crash"], 1)


class Sens(unittest.TestCase):
    def test_string_has_the_four_variants_in_order(self):
        # falls to 0.25 of the level before within one minute: a rug at 70 %, not at 80 or 90 %
        rows = candles(flat(0, 10, 1.0) + [(10, 1.0, 1.0, 0.25, 0.25)] + flat(11, 40, 0.25))
        self.assertEqual(crash.sens(rows, C, 1.0), "70/5:1,90/5:0,80/3:0,80/10:0")
        self.assertEqual(crash.rule(rows, C, 1.0)["crash"], 0)
        # a fall to 0.15 whose last close before it is 4 minutes old: the 3-minute window does not see it
        gap = candles(flat(0, 3, 1.0) + [(6, 0.15, 0.15, 0.15, 0.15)] + flat(7, 40, 0.15), t0=C + 400)
        self.assertEqual(crash.sens(gap, C, 1.0), "70/5:1,90/5:0,80/3:0,80/10:1")
        self.assertEqual(crash.sens([], C, 1.0), "70/5:0,90/5:0,80/3:0,80/10:0")

    def test_row_is_what_the_table_stores(self):
        rows = candles(flat(0, 10, 1.0) + [(10, 1.0, 1.0, 0.04, 0.05)] + flat(11, 40, 0.05))
        n_min, is_crash, minute, pre_x, bottom_x, after_x, peak_x, sens = crash.row(rows, C, 1.0)
        self.assertEqual((n_min, is_crash, pre_x, bottom_x, after_x, peak_x), (40, 1, 1.0, 0.04, 0.05, 1.0))
        self.assertEqual(minute, round((T0 + 600 - C) / 60, 2))
        self.assertEqual(sens, "70/5:1,90/5:1,80/3:1,80/10:1")


if __name__ == "__main__":
    unittest.main()
