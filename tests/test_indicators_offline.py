"""Technical indicators (indicators/): the numbers, what is known when, the candles and the collector's hook. Offline.
The tests of the numbers need talipp (requirements.txt); the one without it runs always."""
import math
import os
import random
import sqlite3
import tempfile
import unittest
from unittest import mock

from indicators import candles, store, technical
from orderflow.metrics import Metrics
from veliki import midcap

H = 3600
NOW = 1_800_000_000 // H * H + 100
END = NOW // H * H
needs_talipp = unittest.skipUnless(technical.available(), "talipp is not installed")


def bars(closes, end=END, step=H):
    return [(end - (len(closes) - i) * step, c) for i, c in enumerate(closes)]


def walk(n, seed=1, start=1e-5):
    r, out = random.Random(seed), [start]
    while len(out) < n:
        out.append(out[-1] * math.exp(r.gauss(0, 0.03)))
    return out


class Events(unittest.TestCase):
    def test_a_cross_is_a_change_of_side(self):
        self.assertEqual(technical.crosses([None, 0.1, 0.2, -0.1, 0.0, -0.1, 0.0, 0.3]), {3: -1, 7: 1})
        self.assertEqual(technical.crosses([None, None]), {})

    def test_divergence_is_dated_at_its_confirmation(self):
        rsi, price = [50.0] * 40, [10.0] * 40
        for k in range(40):                                   # two lows of the RSI, at 10 and 25
            rsi[k] = 30 + abs(k - 10) if k < 18 else 35 + abs(k - 25)
        price[10], price[25] = 9.0, 8.0
        self.assertEqual(technical.divergences(price, rsi), {30: 1})
        self.assertEqual(technical.divergences(price[:30], rsi[:30]), {})      # one candle earlier nobody knows it
        price[25] = 9.5                                       # both rise: no divergence
        self.assertEqual(technical.divergences(price, rsi), {})
        price[25] = 8.0
        self.assertEqual(technical.divergences([-p for p in price], [-x for x in rsi]), {30: -1})


@needs_talipp
class Numbers(unittest.TestCase):
    def test_averages_and_rsi(self):
        c = walk(120)
        s = technical.series(bars(c), H)[-1]
        mean = lambda n: sum(c[-n:]) / n
        self.assertAlmostEqual(s.fast, mean(9) / mean(21) - 1, 9)
        self.assertAlmostEqual(s.slow, mean(20) / mean(50) - 1, 9)
        self.assertTrue(0 < s.rsi < 100)
        self.assertEqual((s.ts, s.bars, s.close), (END, 120, c[-1]))
        self.assertGreater(technical.series(bars([1.01 ** i for i in range(80)]), H)[-1].rsi, 99)
        self.assertLess(technical.series(bars([0.99 ** i for i in range(80)]), H)[-1].rsi, 1)

    def test_a_turn_crosses_both_pairs(self):
        c = [100 - i * 0.5 for i in range(70)] + [65 + i * 2 for i in range(30)]
        s = technical.series(bars(c), H)[-1]
        self.assertEqual((s.fast_cross, s.slow_cross), (1, 1))
        self.assertLess(s.slow_age, s.fast_age)               # the slower pair turns later

    def test_too_few_candles_and_a_dead_price(self):
        s = technical.series(bars(walk(49)), H)
        self.assertEqual((s[19].fast, s[-1].slow, s[-1].rsi), (None, None, None))
        self.assertIsNotNone(s[20].fast)
        s = technical.series(bars([1.0] * 100), H)[-1]
        self.assertEqual((s.fast, s.fast_cross, s.slow_cross, s.rsi, s.div), (0.0, None, None, None, None))
        self.assertEqual(technical.series([], H), [])

    def test_later_candles_never_change_an_earlier_row(self):
        b, seen = bars(walk(1500, 7)), 0
        full = technical.series(b, H)
        for i in range(1, 1500, 37):
            self.assertEqual(technical.series(b[:i], H)[-1], full[i - 1])
        for kind in (1, -1):
            seen += any(s.div == kind and s.div_age == 0 for s in full)
        self.assertEqual(seen, 2)                             # both kinds occurred, so the check above covered them


    def test_the_answer_does_not_depend_on_how_much_history_was_loaded(self):
        """Training rebuilds a row from the whole stored series, the live pass sees the last LOAD candles."""
        b, seen = bars(walk(1500, 11)), set()
        full = technical.series(b, H)
        for i in range(candles.LOAD, 1500, 13):
            a, z = full[i - 1], technical.series(b[i - candles.LOAD:i], H)[-1]
            for k in ("fast_cross", "fast_age", "slow_cross", "slow_age", "div", "div_age"):
                self.assertEqual(getattr(a, k), getattr(z, k), (i, k))
            self.assertAlmostEqual(a.rsi, z.rsi, 2)
            seen.add(a.div)
            self.assertTrue(a.div_age is None or a.div_age <= technical.EVENT_AGE)
        self.assertEqual(seen, {None, 1, -1})


class Features(unittest.TestCase):
    def test_one_flat_dict_with_the_same_names(self):
        flow = Metrics(NOW, 3, 60, 2.0, 1.0, 1.0, 0.33, 2, 0.01, None)
        ta = technical.Signals(END, 60, 1e-5, 0.02, 1, 3, 0.01, None, None, 55.0, -1, 2)
        both, none = technical.features(ta, flow), technical.features()
        self.assertEqual(set(both), set(none))
        self.assertEqual((both["ta_rsi"], both["ta_div"], both["of_imbalance"], both["of_absorption"]), (55.0, -1, 0.33, None))
        self.assertEqual(set(none.values()), {None})
        self.assertNotIn("ta_close", both)


class InTheCollector(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path, self.hype = os.path.join(t.name, "midcap.db"), os.path.join(t.name, "hype.db")
        self.mid = midcap.connect(self.path)
        self.addCleanup(self.mid.close)
        self.lines = []

    def token(self, mint, tid, closes=(), snaps=(), member=1):
        self.mid.execute("INSERT INTO tokens (mint, id, member) VALUES (?,?,?)", (mint, tid, member))
        self.mid.executemany("INSERT INTO c1h VALUES (?,?,?,?,?,?,1)", [(mint, t, c, c, c, c) for t, c in closes])
        self.mid.executemany("INSERT INTO snap (id, ts, px) VALUES (?,?,?)", [(tid, t, p) for t, p in snaps])
        self.mid.commit()

    def rows(self):
        con = sqlite3.connect(self.hype)
        self.addCleanup(con.close)
        return con.execute("SELECT mint, ts, bars, seen_ts FROM ta_signals ORDER BY mint, ts").fetchall()

    def collect(self, now=NOW):
        return store.collect(self.mid, now, self.hype, self.lines.append)

    def test_candles_then_snapshots_and_only_finished_ones(self):
        b = bars([1.0] * 5, end=END - H)                      # the newest stored one was open when it was read
        snaps = [(END - 2 * H + k * 90, 2 + k / 100) for k in range(80)] + [(END + 50, 9.0)]
        self.token("A", 1, b, snaps)
        got = candles.closes(self.mid, "A", NOW)
        self.assertEqual(got, b[:-1] + [(END - 2 * H, 2.39), (END - H, 2.79)])

    def test_a_hole_ends_the_row_and_is_not_filled(self):
        b = bars([1.0] * 10)
        self.token("A", 1, b[:4] + b[5:])
        self.assertEqual(candles.closes(self.mid, "A", NOW), b[5:-1])
        self.token("B", 2, (), [(END - H + k * 900, 1.0) for k in range(4)])     # four prices are not an hour
        self.assertEqual(candles.closes(self.mid, "B", NOW), [])
        self.token("C", 3, (), [(END - H + k * 84, 1.0) for k in range(16)])     # enough prices, none near the close
        self.assertEqual(candles.closes(self.mid, "C", NOW), [])
        self.assertEqual(candles.closes(self.mid, "NOBODY", NOW), [])

    def full(self, mint, tid, n, **k):
        b = bars(walk(n, tid))
        self.token(mint, tid, b, [(b[-1][0] + j * 90, b[-1][1]) for j in range(40)], **k)

    @needs_talipp
    def test_one_row_a_token_an_hour(self):
        self.full("A", 1, 60)
        self.full("YOUNG", 2, 30)
        self.full("NEW", 3, 10)
        self.full("LEFT", 4, 60, member=0)
        self.assertEqual(self.collect(), 2)
        self.assertEqual(self.collect(NOW + 90), 0)           # the same hour
        self.assertEqual(self.rows(), [("A", END, 60, NOW), ("YOUNG", END, 30, NOW)])
        self.assertIn("od 3 tokena 2 ima svijeće za prosjek 9/21, 1 i za 20/50", self.lines[0])
        con = sqlite3.connect(self.hype)
        self.addCleanup(con.close)
        self.assertEqual(store.latest(con, "A", NOW).bars, 60)
        self.assertIsNone(store.latest(con, "A", NOW - 1))    # not computed yet at that moment
        self.assertIsNone(store.latest(con, "A", NOW + 3 * H))
        store.save(con, {"A": store.latest(con, "A", NOW)._replace(rsi=1.0)}, NOW + 5)
        self.assertNotEqual(store.latest(con, "A", NOW + 5).rsi, 1.0)            # a stored row stays

    def test_without_talipp_nothing_happens(self):
        self.full("A", 1, 60)
        with mock.patch.dict("sys.modules", {"talipp": None}):
            self.assertEqual(self.collect(), 0)
            self.assertEqual(technical.series(bars(walk(60)), H), [])
        self.assertFalse(os.path.exists(self.hype))
        self.assertEqual(len(self.lines), 1)

    def test_a_failure_never_stops_the_collector(self):
        fetch = {"dex_tokens": lambda m: [], "discover": dict, "rugcheck": lambda m: None, "signali_db": self.hype}
        with mock.patch.dict(midcap.FETCH, fetch, clear=True), mock.patch.object(midcap, "_archived", frozenset), \
                mock.patch.object(midcap, "candles", lambda *a: 0), mock.patch.object(midcap, "xmom_pass", lambda *a: 0.0), \
                mock.patch.object(store, "collect", side_effect=sqlite3.OperationalError("database is locked")) as c:
            out = midcap.run_pass(NOW, self.lines.append, self.path, force=True)
        self.assertEqual(c.call_args[0][1:3], (NOW, self.hype))
        self.assertIn("rc", out)                              # the pass went on
        self.assertTrue(any("signali: OperationalError" in s for s in self.lines))


if __name__ == "__main__":
    unittest.main()
