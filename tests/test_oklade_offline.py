"""28.12.: open bets with borrowed money around a move (makrosit/oklade.py). No network."""
import json
import os
import random
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from makrosit import collect as C, oklade as O  # noqa: E402

H, D = 3600, 86400
NOW = 1_798_000_000 // H * H + 2820            # the pass runs 47 minutes into the hour


def noise(days=31, size=.002, base=50000.0, end=NOW):
    """Hourly readings that wander by about `size` an hour."""
    r, v, out = random.Random(4), base, {}
    for k in range(days * 24, -1, -1):
        v = base + (v - base) * .9 + base * r.gauss(0, size)
        out[end - k * H] = v
    return out


def jump(pts, hours, by):
    """The same readings with the open bets changed by `by` over the last `hours`."""
    ts = sorted(pts)[-hours:]
    return {**pts, **{t: pts[t] * (1 + by * (i + 1) / hours) for i, t in enumerate(ts)}}


class Verdict(unittest.TestCase):
    def test_new_bets_closed_bets_and_little_change(self):
        q = noise()
        t0, t1 = NOW - 5 * H, NOW
        for by, kind in ((.06, "leverage"), (-.06, "closing"), (.001, "flat")):
            x = O.verdict(jump(q, 5, by), t0, t1, NOW)
            self.assertEqual(x["kind"], kind)
            self.assertGreaterEqual(x["lim"], O.FLOOR)
        self.assertAlmostEqual(O.verdict(jump(q, 5, .06), t0, t1, NOW)["chg"], .06, 1)

    def test_a_wild_market_needs_a_larger_change(self):
        calm, wild = noise(size=.001), noise(size=.02)
        a, b = (O.verdict(q, NOW - 12 * H, NOW, NOW)["lim"] for q in (calm, wild))
        self.assertEqual(a, O.FLOOR)
        self.assertGreater(b, .03)

    def test_a_rise_of_the_price_alone_is_no_new_bet(self):
        q = {t: 50000.0 for t in noise()}
        self.assertEqual(O.verdict(q, NOW - 5 * H, NOW, NOW)["kind"], "flat")

    def test_waits_for_the_reading_after_the_move(self):
        q = {t: v for t, v in jump(noise(), 5, .06).items() if t < NOW - H}
        x = O.verdict(q, NOW - 5 * H, NOW, NOW)
        self.assertEqual((x["kind"], x["chg"]), ("nodata", None))
        self.assertGreater(x["now"], 0)

    def test_nothing_from_later_and_nothing_from_old_readings(self):
        q = noise()
        a = O.verdict(q, NOW - 5 * H, NOW, NOW)
        self.assertEqual(a, O.verdict({**q, NOW + H: 9e9}, NOW - 5 * H, NOW, NOW))
        self.assertIsNone(O.verdict({t: v for t, v in q.items() if t < NOW - 4 * H}, NOW - 9 * H, NOW - 5 * H, NOW))
        self.assertIsNone(O.verdict({}, NOW - 5 * H, NOW, NOW))

    def test_two_weeks_before_a_word(self):
        self.assertEqual(O.verdict(jump(noise(days=10), 5, .06), NOW - 5 * H, NOW, NOW)["kind"], "nodata")

    def test_most_calm_hours_get_no_word(self):
        """The limit is twice the usual size, so on quiet readings most windows get no strong word."""
        q = noise(days=60, size=.01)
        ts = sorted(q)
        k = [O.verdict(q, ts[i], ts[i + 12], ts[i + 12])["kind"] for i in range(40 * 24, len(ts) - 12, 7)]
        self.assertLess(sum(x not in ("flat", "usual") for x in k) / len(k), .3)

    def test_hardly_changed_is_said_only_of_less_than_one_percent(self):
        """28.12. (check): +4.0 % where 2.1 % is usual was told as "hardly changed", because the limit is twice the usual size."""
        q = noise(size=.02)
        lim = O.verdict(q, NOW - 5 * H, NOW, NOW)["lim"]
        self.assertGreater(lim, .03)
        base = {**q, **{NOW - k * H: q[NOW - 5 * H] for k in range(5)}}
        for by, kind in ((.004, "flat"), (-.009, "flat"), (.012, "usual"), (-.012, "usual"), (lim * .95, "usual"), (lim * 1.05, "leverage"), (-lim * 1.05, "closing")):
            self.assertEqual(O.verdict({**base, NOW: base[NOW] * (1 + by)}, NOW - 5 * H, NOW, NOW)["kind"], kind, by)

    def test_what_is_usual_is_never_learned_from_the_move_itself(self):
        """Wild hours after the start of the move would raise its own limit, and in the replay they would be the future."""
        r, q, t0 = random.Random(9), noise(days=50, size=.001), NOW - 15 * D
        wild = {t: v * (r.uniform(.8, 1.2) if t > t0 else 1) for t, v in q.items()}
        for hours in O.SPANS:
            self.assertEqual(O.usual(wild, t0, hours), O.usual(q, t0, hours))
            self.assertGreater(O.usual(wild, NOW, hours), 1.5 * O.usual(q, NOW, hours))                 # the same hours count once they lie before a window

    def test_one_missing_reading_does_not_take_the_answer_away(self):
        """28.12. (check): in three hours of four the window ends now, and a single refused request left "we do not know yet" although the reading before it was an hour old."""
        q = {t: v * (1 + .05 * max(0, min(1, (t - (NOW - 24 * H)) / (24 * H)))) for t, v in noise(size=.0005).items()}
        whole = O.verdict(q, NOW - 24 * H, NOW, NOW)
        less = {t: v for t, v in q.items() if t < NOW}
        x = O.verdict(less, NOW - 24 * H, NOW, NOW)
        self.assertEqual((whole["kind"], x["kind"]), ("leverage", "leverage"))
        self.assertAlmostEqual(x["chg"], whole["chg"], 2)
        self.assertEqual(x["chg"], x["now"])
        self.assertEqual(O.verdict({t: v for t, v in q.items() if t < NOW - H}, NOW - 24 * H, NOW, NOW)["kind"], "nodata")         # two are missing: too old
        self.assertEqual(O.verdict(less, NOW - 3 * H, NOW, NOW)["kind"], "nodata")         # a move of three hours, one of them not read: that would be half a measurement
        self.assertEqual(O.verdict(less, NOW - H // 2, NOW, NOW)["kind"], "nodata")        # nothing read since it began: never "hardly changed"
        t1 = NOW - 8 * H                                                                   # a hole of three hours right after the end of a move that is long over
        hole = {t: v for t, v in q.items() if not t1 <= t < t1 + 3 * H}
        self.assertEqual(O.verdict(hole, t1 - 16 * H, t1, NOW)["kind"], O.verdict(q, t1 - 16 * H, t1, NOW)["kind"])


class All(unittest.TestCase):
    def test_an_exchange_that_is_missing_for_an_hour_moves_nothing(self):
        by = {k * H: {"a": 100.0, "b": 50.0, "c": 10.0} for k in range(5)}
        del by[2 * H]["b"]
        self.assertEqual(set(O.chain(by).values()), {1.0})
        by[3 * H] = {"a": 110.0, "b": 55.0, "c": 11.0}
        by[4 * H] = dict(by[3 * H])
        self.assertAlmostEqual(O.chain(by)[4 * H], 1.1)

    def test_a_broken_number_and_a_half_answer_are_no_change(self):
        by = {k * H: {"a": 100.0, "b": 50.0} for k in range(5)}
        by[1 * H] = {"a": 100.0, "b": 5000.0}
        self.assertEqual(set(O.chain(by).values()), {1.0})
        self.assertEqual(len(O.chain(by)), 5)                       # and the next hours are read again
        by[3 * H] = {"b": 50.0}                                     # the larger one is missing: not a reading
        self.assertEqual(sorted(O.chain(by)), [0, H, 2 * H, 4 * H])

    def many(self, n=20, **kw):
        """{ts: {exchange: open bets}}: five exchanges, nothing changes. kw: exchange = {hour: factor}."""
        size = {"a": 30.0, "b": 25.0, "c": 20.0, "d": 15.0, "e": 10.0}
        return {k * H: {x: v * kw.get(x, {}).get(k, 1) for x, v in size.items()} for k in range(n)}

    def test_a_number_that_comes_back_leaves_no_trace(self):
        """28.12. (check): an exchange with 30 % answered one hour with half of its bets; the fall was counted, the way back was "broken", so the sum stayed 15 % lower for good."""
        for f in (.45, .51, .6, .65, .79, .9, 1.12, 1.4, 1.6, 3):
            for hours in (1, 2, 3):
                x = O.chain(self.many(a={5 + k: f for k in range(hours)}))
                self.assertEqual([round(v, 9) for v in x.values()], [1.0] * 20, (f, hours))
        for f in (.51, .6, .79):                                                           # and in the hour in which nobody can know yet that it will come back
            self.assertEqual(round(O.chain(self.many(n=6, a={5: f}))[5 * H], 9), 1.0, f)
        x = O.chain(self.many(a={k: .5 for k in range(5, 13)}))                            # eight hours: longer than we look ahead, but no other exchange went along
        self.assertEqual({round(v, 9) for v in x.values()}, {1.0})

    def test_a_crash_that_takes_all_of_them_is_no_broken_number(self):
        """The limit for one exchange, held against the step of the others: against its own last number, a day on which everybody loses half of the bets would read "hardly changed"."""
        for f in (.75, .6, .45):
            by = self.many(**{x: {k: f * g for k in range(10, 20)} for x, g in zip("abcde", (1, 1.05, .95, 1.1, .85))})
            for n in (11, 12, 20):                                                         # in the hour itself, one later, and long after
                x = O.sane(O.chain({t: q for t, q in by.items() if t < n * H}))
                self.assertAlmostEqual(x[max(x)], f, 1, (f, n))
        by = self.many(n=11, a={10: .9}, b={10: .6}, c={10: .75}, d={10: .5}, e={10: .95})         # and when they fall by very different parts
        self.assertLess(O.chain(by)[10 * H], .85)

    def test_an_exchange_that_comes_back_brings_its_change(self):
        by = {0: {"a": 100.0, "b": 100.0}, H: {"a": 100.0}, 2 * H: {"a": 100.0, "b": 110.0}, 3 * H: {"a": 100.0, "b": 110.0, "new": 500.0}}
        x = O.chain(by)
        self.assertEqual((x[H], round(x[2 * H], 6), round(x[3 * H], 6)), (1.0, 1.05, 1.05))

    def test_a_new_level_is_taken_after_three_readings(self):
        by = {k * H: {"a": 1000.0, "b": 100.0 if k < 3 else 300.0 if k < 8 else 330.0} for k in range(10)}
        x = O.chain(by)
        self.assertEqual(x[7 * H], 1.0)                             # the jump itself is never believed
        self.assertAlmostEqual(x[9 * H], 1330 / 1300)               # what comes after it is

    def test_a_hole_of_a_day_starts_again(self):
        self.assertEqual(sorted(O.chain({0: {"a": 1.0}, H: {"a": 2.0}, 40 * H: {"a": 3.0}, 41 * H: {"a": 3.0}})), [40 * H, 41 * H])

    def test_answer_of_the_derivatives_list(self):
        def r(ex, coin, oi, fund=.01, kind="perpetual", index=50000, vol=1e6):
            return {"exchange_id": ex, "coin_id": coin, "open_interest": oi, "index": index, "funding_rate": fund, "basis": -.05, "volume_24h": vol,
                    "contract_type": kind}
        got = O.parse_cg([r("x", "bitcoin", 5e9), r("x", "bitcoin", 1e9, .5), r("y", "bitcoin", 4e9, None), r("tiny", "bitcoin", 1e6),
                          r("x", "bitcoin", 9e9, kind="futures"), r("x", "dogecoin", 9e9), r("z", "ethereum", None), r("z", "ethereum", 3e9, index=0), {}])
        self.assertEqual(set(got), {"BTC"})
        self.assertEqual(set(got["BTC"]), {"x", "y"})
        oi, fund, basis, vol = got["BTC"]["x"]
        self.assertAlmostEqual(oi, 120000)
        self.assertAlmostEqual(fund, .0001)                        # percent there, of its largest contract
        self.assertAlmostEqual(basis, -.0005)
        self.assertEqual(vol, 2e6)
        self.assertIsNone(got["BTC"]["y"][1])
        self.assertEqual(O.parse_cg(None), {})


class One(unittest.TestCase):
    def test_a_broken_number_of_the_one_exchange_says_nothing_on_the_first_screen(self):
        """28.12.: until all of them speak, the answer of the first card hangs on one number an hour."""
        q = noise()
        t0, t1 = NOW - 5 * H, NOW
        for bad in (50.0, 5e6):
            for t in (NOW, NOW - 3 * H, NOW - 6 * H):
                x = O.verdict(O.sane({**q, t: bad}), t0, t1, NOW)
                self.assertIn(x["kind"], ("flat", "nodata"), (bad, NOW - t))              # at the very end the next reading decides, never the broken one
                self.assertLess(abs(x["now"]), .02)
        self.assertEqual(O.sane(q), q)
        self.assertEqual(O.sane({}), {})

    def test_a_doubled_or_halved_number_leaves_the_answer_as_it_was(self):
        """28.12. (check): only a number four times off was left out. One doubled reading at the end of a jump was "Yes, new ones came, 100.6 % more" for as long as the jump was told."""
        q = noise(size=.0008)
        t0, t1 = NOW - 14 * H, NOW - 9 * H
        want = O.verdict(q, t0, t1, NOW)
        self.assertEqual(want["kind"], "flat")
        for f in (2, .5, 3.9, .26, 1.3, .7, 10, .1):
            for t in (t0, t1, t1 + H):
                for n in (1, 2, 3):
                    x = O.verdict(O.sane({**q, **{t + k * H: q[t + k * H] * f for k in range(n)}}), t0, t1, NOW)
                    self.assertEqual(x["kind"], "flat", (f, (t - NOW) // H, n))
                    self.assertAlmostEqual(x["now"], want["now"], delta=.01)

    def test_the_newest_number_alone(self):
        """Nothing confirms it yet: with a calm price it waits for the next one, with a price that ran it is believed at once (bets do go in an hour then)."""
        q = noise(size=.0008)
        for f in (.5, .7, 1.3):
            one = {**q, NOW: q[NOW] * f}
            self.assertEqual(O.sure(one, False), {t: v for t, v in q.items() if t < NOW}, f)
            self.assertEqual(O.sure(one, True), one)
            two = {**one, NOW + H: one[NOW] * 1.01}                                        # the next one says the same
            self.assertEqual(O.sure(two, False), two)
        falling = {**q, NOW - H: q[NOW] * .7, NOW: q[NOW] * .45}                           # still falling: the one before was a jump too
        self.assertEqual(O.sure(falling, False), falling)
        for few in ({}, {NOW: 1.0}, {NOW - H: 1.0, NOW: 2.0}, q):
            self.assertEqual(O.sure(few, False), few)

    def test_a_crash_that_halves_the_bets_is_not_a_broken_number(self):
        q = noise()
        q[NOW - H], q[NOW] = q[NOW - 2 * H] * .55, q[NOW - 2 * H] * .42
        self.assertEqual(O.sane(q), q)
        self.assertEqual(O.verdict(O.sane(q), NOW - 5 * H, NOW, NOW)["kind"], "closing")

    def test_a_step_no_market_makes_is_a_new_way_of_counting(self):
        """28.12. (check): ten times as much that stayed was "902.6 % more bets". The new level holds from its third reading on, and the step to it is nobody's bets."""
        for f in (10, 2, .1):
            q = {k * H: (100.0 + k) * (1 if k < 5 else f) for k in range(10)}
            for n in (6, 7):
                self.assertEqual(O.sane({t: v for t, v in q.items() if t < n * H}), {t: v for t, v in q.items() if t < 5 * H}, (f, n))
            for n in (8, 10):
                x = O.sane({t: v for t, v in q.items() if t < n * H})
                self.assertEqual(sorted(x), [k * H for k in range(n)])
                self.assertEqual(x[(n - 1) * H], q[(n - 1) * H])                           # the amounts are the ones counted now ...
                self.assertAlmostEqual(x[(n - 1) * H] / x[0], 104 / 100 * (99 + n) / 105, 6)          # ... and what changed before and after the step is still there


class Stored(unittest.TestCase):
    def setUp(self):
        self.con = C.connect(os.path.join(tempfile.mkdtemp(), "m.db"))
        self.addCleanup(self.con.close)

    def reading(self, ts, oi=50000.0, px=50000.0):
        C._store(self.con, "hyperliquid", ts, {"BTC": {"funding_h": .0000125, "oi_usd": oi * px, "mark": px, "vol24": 3e9}, "ETH": {"mark": None}})

    def test_a_contract_against_another_coin(self):
        """28.12., from a live answer: Binance's Ether against Bitcoin has its index in bitcoins. One price a coin: it counts as the 44 million dollars it is, nobody is pushed out."""
        def row(ex, sym, idx, oi):
            return {"coin_id": "ethereum", "exchange_id": ex, "symbol": sym, "contract_type": "perpetual", "index": idx, "open_interest": oi, "funding_rate": .006, "basis": 0.0, "volume_24h": 1}
        rows = [row("binance_futures", "ETHUSDT", 1540.0, 4.26e9), row("binance_futures", "ETHBTC", 0.03180049, 44072985.83), row("bybit", "ETHUSDT", 1539.5, 1.2e9), row("okex_swap", "ETH-USDT-SWAP", 1540.5, 9e8)]
        e = O.parse_cg(rows)["ETH"]
        self.assertEqual(set(e), {"binance_futures", "bybit", "okex_swap"})
        self.assertAlmostEqual(e["binance_futures"][0], (4.26e9 + 44072985.83) / 1539.75, delta=1)
        self.assertAlmostEqual(e["binance_futures"][1], .00006)

    def test_the_first_run_saves_everything_snap_still_holds(self):
        for k in range(50):
            self.reading(NOW - k * H, 50000 + k, 50000 + 100 * k)
        self.assertEqual(O.save_hl(self.con), 50)
        self.assertEqual(O.save_hl(self.con), 0)
        self.reading(NOW + H)
        self.assertEqual(O.save_hl(self.con), 1)
        pts, scope = O.points(self.con, "BTC", NOW)
        self.assertEqual((scope, len(pts), round(pts[NOW - 3 * H], 6)), ("one", 50, 50003.0))
        self.assertAlmostEqual(O.funding(self.con, "BTC", NOW), .0001)
        self.assertIsNone(O.funding(self.con, "BTC", NOW + 9 * H))
        self.con.execute("DELETE FROM snap")                       # what the hourly pass does after 40 days
        self.assertEqual(len(O.points(self.con, "BTC", NOW)[0]), 50)

    def test_all_exchanges_speak_once_every_day_of_the_card_has_a_word(self):
        self.con.execute(O.SCHEMA)
        for k in range((O.WIDE_D + 1) * 24, -1, -1):
            for ex, v in (("a", 9e4), ("b", 3e4)):
                self.con.execute("INSERT INTO okl VALUES (?,?,?,?,?,?,?)", (NOW - k * H, "BTC", ex, v, None, None, None))
            self.con.execute("INSERT INTO okl VALUES (?,?,?,?,?,?,?)", (NOW - k * H, "BTC", "hl", 5e4, None, None, None))
        self.assertEqual(O.points(self.con, "BTC", NOW)[1], "all")
        self.assertEqual(O.points(self.con, "BTC", NOW - 2 * D)[1], "one")          # a day short
        t = NOW - D + H                                                             # the first hour in which all of them speak: no word is lost, neither for the move
        pts, scope = O.points(self.con, "BTC", t)                                   # of yesterday nor for the seven days before
        self.assertEqual(scope, "all")
        self.assertEqual(O.verdict(pts, t - 36 * H, t - 24 * H, t)["kind"], "flat")
        for k in range(1, 8):
            a = t // D * D - k * D
            self.assertEqual(O.verdict(pts, a, a + D, a + D + H, True)["kind"], "flat", k)
        self.assertEqual(O.points(self.con, "BTC", NOW + 5 * H)[1], "one")          # late: back to the one that may still be fresh

    def test_one_exchange_against_all(self):
        self.con.execute(O.SCHEMA)
        day = NOW // D * D
        for k in range(60 * 24, -1, -1):
            t = day - k * H
            up = 1 + .05 * max(0, min(1, (t - (day - 5 * D)) / D))          # five days ago every exchange but one gained 5 % in a day
            for ex, v in (("a", 9e4 * up), ("b", 3e4 * up), ("hl", 5e4)):
                self.con.execute("INSERT INTO okl VALUES (?,?,?,?,?,?,?)", (t, "BTC", ex, v, None, None, None))
        x = O.agree(self.con, day + H, days=20)
        self.assertEqual((x["n"], x["same"], x["opposite"]), (20, 19, 0))

    def test_how_often_each_word(self):
        pts = {t: v * (1.05 if t >= NOW // D * D - 2 * D else 1) for t, v in noise(days=30, size=.0005).items()}      # one step up, three days ago
        w = O.words(pts, NOW)
        self.assertEqual(w["leverage"], 1)
        self.assertEqual(sum(w.values()), 29)
        self.assertEqual((w["early"], w.get("nodata", 0)), (14, 0))                    # the first two weeks cannot have a word: said apart from days with a hole
        self.assertEqual(O.words({}, NOW), {})
        a = NOW // D * D - 5 * D
        self.assertEqual(O.words({t: v for t, v in pts.items() if not a - 3 * H < t < a + 3 * H}, NOW)["nodata"], 2)      # no reading near one midnight: its two days

    def test_the_share_of_strong_words_is_taken_of_the_days_that_can_have_one(self):
        """28.12. (check): eight of ten such days were 33 % of all 24, so the check after the deploy ("more than a third: stop") could not ring."""
        r, day, v, pts = random.Random(2), NOW // D * D, 5e4, {}
        for k in range(24 * 24, -1, -1):
            t = day - k * H
            d = k // 24                                                                    # days left; the last ten, all but two, move 4 % for good
            v *= 1 + r.gauss(0, .0004) + ((.04 if d % 2 else -.04) / 24 if d < 10 and d not in (3, 6) else 0)
            pts[t] = v
        w = O.words(pts, day + H)
        self.assertEqual((w["early"], w["leverage"] + w["closing"]), (14, 8))
        self.assertEqual(O.tally(w), (10, 8))
        con = C.connect(os.path.join(tempfile.mkdtemp(), "m.db"))
        self.addCleanup(con.close)
        con.execute(O.SCHEMA)
        con.executemany("INSERT INTO okl VALUES (?,?,?,?,?,?,?)", [(t, "BTC", "hl", x, None, None, None) for t, x in pts.items()])
        with mock.patch.object(C, "ro", return_value=con), mock.patch("time.time", return_value=day + H), mock.patch("builtins.print") as pr:
            O.main()
        self.assertIn("Nove i zatvaranje zajedno: 8 od 10 (80 %)", pr.call_args[0][0])
        self.assertIn("Bez riječi: 14 dana", pr.call_args[0][0])

    def test_one_call_an_hour(self):
        row = {"exchange_id": "x", "coin_id": "bitcoin", "open_interest": 5e9, "index": 5e4, "contract_type": "perpetual"}
        with mock.patch.object(C, "cg", return_value=[row]) as cg:
            self.assertEqual(O.src_cg_perp(NOW, self.con)["BTC"], {"n": 1, "oi": 100000.0})
        cg.assert_called_once_with(O.PATH)
        with mock.patch.object(C, "cg", return_value=[]), self.assertRaises(ValueError):
            O.src_cg_perp(NOW, self.con)

    def test_no_table_is_no_error(self):
        self.assertEqual(O.points(self.con, "BTC", NOW), ({}, "one"))
        self.assertIsNone(O.funding(self.con, "BTC", NOW))


if __name__ == "__main__":
    unittest.main()
