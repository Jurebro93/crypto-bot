"""25.12.: signs on the chart, order book balance and volume by price (makrosit/znacajke.py, signali.py, signalpovijest.py,
zidovi.py, ui/makro_signali.py). No network."""
import calendar
import json
import math
import os
import random
import re
import shutil
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C, signali as S, signalpovijest as P, tumac as T, zidovi as W, znacajke as Z  # noqa: E402
from ui import makro_signali as U, makrosit as MS  # noqa: E402

H, D = 3600, 86400
NOW = 1798214400 + 600          # ten minutes past a full hour


def walk(n, seed=1, end=NOW // H * H, step=H, p=100.0):
    """n finished candles up to `end`, a random walk."""
    r, out = random.Random(seed), []
    for i in range(n):
        o, p = p, p * math.exp(r.gauss(0, 0.01))
        q = 1000 + 500 * r.random()
        out.append((end - (n - i) * step, o, max(o, p) * 1.002, min(o, p) * 0.998, p, q, q * r.random()))
    return out


def flat(closes):
    return [(i * H, c, c, c, c, 1.0, 0.5) for i, c in enumerate(closes)]


class Net:
    """Binance klines of a made-up market; `bad` pairs answer 400, `down` raises for everything."""

    def __init__(self, bad=(), down=False, code=None):
        self.bad, self.down, self.code, self.seen, self.now = bad, down, code, [], NOW

    def __call__(self, url, body=None, headers=None, timeout=10):
        self.seen.append(url)
        if self.code:
            raise urllib.error.HTTPError(url, self.code, "x", {}, None)
        if self.down:
            raise OSError("down")
        pair, tf = re.search(r"symbol=(\w+)&interval=(\w+)", url).groups()
        if pair in self.bad:
            raise urllib.error.HTTPError(url, 400, "x", {}, None)
        step = S.FRAMES[tf]
        # one fixed series per pair and frame, cut at the clock: what a later pass sees is a longer copy of the same
        end = NOW // step * step + 60 * step
        rows = [r for r in walk(1200, sum(map(ord, pair + tf)), end, step) if r[0] <= self.now]
        m = re.search(r"startTime=(\d+)", url)
        rows = [r for r in rows if r[0] * 1000 >= int(m[1])][:1000] if m else rows[-1000:]
        return json.dumps([[r[0] * 1000, *map(str, r[1:5]), "1", 0, str(r[5]), 1, "1", str(r[6]), "0"] for r in rows]).encode()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "m.db")
        self.con = C.connect(self.db)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("MAKRO_SIG_COINS", None)

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_src(self, net, now=NOW):
        net.now = now
        with mock.patch.object(C, "_get", net):
            return C.tick(self.con, now, only=["signali"], log=None)["signali"]

    def signs(self):
        return self.con.execute("SELECT sym, tf, kind, ts, price FROM si_s ORDER BY 1,2,3,4").fetchall()


class Features(unittest.TestCase):
    def test_a_cross_is_dated_at_the_close_that_made_it(self):
        rows = flat([90.0] * 100 + [100.0] * 110 + [70.0] * 60 + [130.0] * 60)
        got, c = Z.crosses(rows), [r[4] for r in rows]
        self.assertEqual([k for k, _i in got], ["down", "up"])
        i = got[0][1]
        self.assertTrue(sum(c[i - 49:i + 1]) / 50 < sum(c[i - 199:i + 1]) / 200)
        self.assertTrue(sum(c[i - 50:i]) / 50 >= sum(c[i - 200:i]) / 200)
        self.assertEqual(Z.signals(rows, H)[0][1], (i + 1) * H)      # known when that candle closes
        self.assertEqual(Z.crosses(rows[:i]), [])
        self.assertIsNone(Z.mean_side([1.0] * 199, 198))

    def test_a_flat_price_has_no_sign(self):
        self.assertEqual(Z.signals(flat([0.1] * 400), H), [])

    def test_rsi(self):
        self.assertEqual(Z.rsi([float(i) for i in range(1, 30)])[-1], 100.0)
        self.assertEqual(Z.rsi([float(i) for i in range(30, 1, -1)])[-1], 0.0)
        r = Z.rsi([10, 11] * 20)
        self.assertIsNone(r[13])
        self.assertTrue(40 < r[-1] < 60)

    def test_divergence_waits_for_its_confirming_candles(self):
        rows = walk(900, 3)
        ev = Z.divergences(rows)
        self.assertGreater(len(ev), 5)
        self.assertEqual({k for k, _i in ev}, {"bull", "bear"})
        r = Z.rsi([x[4] for x in rows])
        for k, i in ev:
            a = i - Z.SIDE                                    # the turning point itself
            sg, col = (1, 3) if k == "bull" else (-1, 2)
            self.assertTrue(all(sg * r[a] < sg * r[j] for j in range(a - 5, a + 6) if j != a))
            self.assertIn((k, i), Z.divergences(rows[:i + 1]))
            self.assertNotIn(k, [x for x, j in Z.divergences(rows[:i]) if j >= i])
            before = [b for b in range(a - Z.GAP[1], a - Z.GAP[0] + 1)
                      if sg * r[b] < sg * r[a] and sg * rows[b][col] > sg * rows[a][col]]
            self.assertTrue(before)                            # RSI higher, price lower than at an earlier turning point

    def test_an_unchanged_close_is_a_tie_not_a_turning_point(self):
        """The RSI stays the same when the price does; rounding in its last digit must not decide."""
        rows = walk(900, 3)
        n = 0
        for _k, i in Z.divergences(rows):
            a = i - Z.SIDE                                     # repeat the close of the turning point in the next candle
            same = rows[:a + 1] + [(r[0] + H, *r[1:]) for r in rows[a:]]
            same[a + 1] = (same[a + 1][0], *[rows[a][4]] * 4, 1.0, 0.5)
            x = Z.rsi([r[4] for r in same])
            self.assertAlmostEqual(x[a], x[a + 1], 9)
            n += x[a] != x[a + 1]
            self.assertFalse({a + Z.SIDE, a + 1 + Z.SIDE} & {j for k, j in Z.divergences(same) if k == _k})
        self.assertGreater(n, 0)                               # some of them do differ in the last digit

    def test_nothing_is_known_early(self):
        rows = walk(900, 4)
        full = Z.signals(rows, H)
        for cut in (300, 555, 800):
            t = rows[cut - 1][0] + H
            self.assertEqual(Z.signals(rows[:cut], H), [s for s in full if s[1] <= t])

    def test_unfinished_and_broken_candles_are_left_out(self):
        k = [[(NOW // H * H - i * H) * 1000, "1", "2", "1", "1", "1", 0, "5", 1, "1", "3", "0"] for i in range(3)]
        got = Z.parse_klines(k + [["x"]], H, NOW)
        self.assertEqual([r[0] for r in got], [NOW // H * H - 2 * H, NOW // H * H - H])
        self.assertEqual(got[0][5:], (5.0, 3.0))

    def test_aggregate(self):
        rows = walk(50, 5, end=100 * 4 * H + 2 * H)
        got = Z.aggregate(rows, 4)
        self.assertEqual(got[-1][0] + 4 * H, 400 * H)          # the last two hours are not a finished candle
        part = [r for r in rows if r[0] // (4 * H) == 99]
        self.assertEqual(got[-1][1:5], (part[0][1], max(r[2] for r in part), min(r[3] for r in part), part[-1][4]))
        self.assertAlmostEqual(got[-1][5], sum(r[5] for r in part))

    def test_profile_keeps_the_whole_volume(self):
        rows = walk(168, 6) + [(0, 100, 100, 100, 100, 77.0, 7.0)]
        p = Z.profile(rows)
        self.assertAlmostEqual(sum(p["v"]), sum(r[5] for r in rows), 4)
        self.assertAlmostEqual(sum(p["n"]), sum(2 * r[6] - r[5] for r in rows), 4)
        self.assertTrue(p["lo"] < Z.busiest(p) < p["hi"])
        self.assertIsNone(Z.profile([]))
        self.assertAlmostEqual(Z.taker_net([(0, 1, 1, 1, 1, 10.0, 7.0)]), 0.4)

    def test_basket_counts_only_coins_of_that_moment(self):
        a = Z.on_grid([(i * H, 1, 1, 1, 100.0 + i, 1, 1) for i in range(400)], 0, 401)
        late = Z.on_grid([(i * H, 1, 1, 1, 5.0 * i, 1, 1) for i in range(300, 400)], 0, 401)
        dead = Z.on_grid([(i * H, 1, 1, 1, 10.0, 1, 1) for i in range(250)], 0, 401)
        self.assertAlmostEqual(Z.basket_change([a, late], 310, 334, least=1), a[0][334] / a[0][310] - 1)
        self.assertAlmostEqual(Z.basket_change([a, dead], 240, 264, least=2), (a[0][264] / a[0][240] - 1) / 2)
        self.assertIsNone(Z.basket_change([a, dead], 310, 334, least=2))


class Source(Base):
    def test_first_passes_then_only_what_is_new(self):
        net = Net()
        self.assertEqual(self.run_src(net), "ok")
        self.assertEqual(len(net.seen), S.FIRST_MAX)
        self.run_src(net, NOW + 60)
        self.assertEqual(len(net.seen), 18)
        self.run_src(net, NOW + 120)
        self.assertEqual(len(net.seen), 18)                    # nothing has finished since
        self.run_src(net, NOW + H)
        self.assertEqual(len([u for u in net.seen[18:] if "interval=1h" in u]), 6)
        self.assertTrue(all("startTime=" in u for u in net.seen[18:]))
        n = self.con.execute("SELECT COUNT(*), MAX(ts) FROM si_k WHERE sym='SOL' AND tf='1h'").fetchone()
        self.assertEqual(n, (1000, NOW // H * H))

    def test_signs_are_never_moved_or_added_to_the_past(self):
        net = Net()
        self.run_src(net)
        self.run_src(net, NOW + 60)
        for k in range(1, 40):
            old, at = self.signs(), NOW + (k - 1) * H + 60
            self.run_src(net, NOW + k * H)
            new = self.signs()
            self.assertTrue(set(old) <= set(new))
            for s in set(new) - set(old):
                self.assertGreater(s[3], at - H, s)
                self.assertLessEqual(s[3], NOW + k * H)
        self.assertGreater(len(new), 20)

    def test_one_coin_failing_leaves_the_others(self):
        net = Net(bad=("WIFUSDT",))
        self.assertEqual(self.run_src(net), "ok")
        st = S.stored(self.con)
        self.assertEqual(len(st["coins"]), 6)
        self.assertIn("SOL", st["prof"])
        self.assertNotIn("WIF", st["prof"])
        self.assertNotIn("BTC", st["prof"])
        self.assertIn("WIF 1h", C.latest(self.con, "signali")[1]["_errs"][0])

    def test_an_exchange_that_is_down_is_not_asked_coin_by_coin(self):
        for net, n in ((Net(down=True), 2), (Net(code=429), 1), (Net(code=451), 2)):
            self.assertNotEqual(self.run_src(net), "ok")
            self.assertEqual(len(net.seen), n)
        self.assertIsNone(S.stored(self.con))

    def test_an_answer_without_candles_is_not_a_good_one(self):
        for ans, asked in ((b'{"code":0,"msg":"x"}', 2), (b"[]", S.FIRST_MAX)):
            net = mock.Mock(return_value=ans)
            with mock.patch.object(C, "_get", net):
                self.assertNotEqual(C.tick(self.con, NOW, only=["signali"], log=None)["signali"], "ok")
            self.assertEqual(net.call_count, asked)
        self.assertIsNone(S.stored(self.con))
        self.run_src(Net())
        self.run_src(Net(), NOW + 60)
        for ans in (b'{"code":-1}', b"[]"):                    # the same with stored candles
            with mock.patch.object(C, "_get", return_value=ans):
                self.assertNotEqual(C.tick(self.con, NOW + H, only=["signali"], log=None)["signali"], "ok")

    def test_a_pair_that_stopped_trading_is_no_failure(self):
        os.environ["MAKRO_SIG_COINS"] = "SOL,PNUT"
        self.run_src(Net())
        net = Net()
        net.now = NOW + H

        def get(url, *a, **k):
            return b"[]" if "PNUT" in url else net(url)
        with mock.patch.object(C, "_get", get):
            self.assertEqual(C.tick(self.con, NOW + H, only=["signali"], log=None)["signali"], "ok")
            self.assertEqual(C.tick(self.con, NOW + H + 60, only=["signali"], log=None)["signali"], "ok")      # only PNUT is asked
        self.assertNotIn("_errs", C.latest(self.con, "signali")[1])

    def test_any_coin_list(self):
        self.assertEqual([c for c, _p in S.coins()], ["BTC", "SOL", "WIF", "BONK", "PENGU", "TRUMP"])
        self.assertEqual(S.coins(" doge,PEPE, doge,x:1000XUSDT,,b/d"), [("DOGE", "DOGEUSDT"), ("PEPE", "PEPEUSDT"), ("X", "1000XUSDT")])
        os.environ["MAKRO_SIG_COINS"] = ",".join(f"C{i}" for i in range(30))
        net = Net()
        for k in range(8):
            self.assertEqual(self.run_src(net, NOW + k), "ok")
        self.assertEqual(self.con.execute("SELECT COUNT(DISTINCT sym||tf) FROM si_k").fetchone()[0], 90)
        n = len(net.seen)
        self.run_src(net, NOW + H)
        self.assertGreaterEqual(len(net.seen) - n, 30)         # the cap on first loads never starves the hourly reading

    def test_rows_older_than_the_prune_stay(self):
        old = NOW - 400 * D
        self.con.execute("INSERT INTO si_k VALUES ('SOL','1d',?,1,1,1,1,1,1)", (old,))
        self.con.execute("INSERT INTO si_s VALUES ('SOL','1d','up',?,1)", (old,))
        self.con.execute("INSERT INTO si_ob VALUES (?,'okx',1,1,1,1)", (old,))
        C._store(self.con, "x", old, {})
        C.tick(self.con, NOW, only=["none"], log=None)
        for t in ("si_k", "si_s", "si_ob"):
            self.assertEqual(self.con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0], 1, t)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM snap").fetchone()[0], 0)


def book(mid, bid, ask, far=0.03):
    """A two-sided book with `bid` and `ask` USD within 1 % and a level far away."""
    return ([(mid * 0.999, bid / (mid * 0.999)), (mid * (1 - far), 1.0)],
            [(mid * 1.001, ask / (mid * 1.001)), (mid * (1 + far), 1.0)])


class Books(Base):
    def test_balance(self):
        b, a, mid = W.balance(*book(100, 300, 100), 1)
        self.assertAlmostEqual((b, a, mid)[0], 300)
        self.assertAlmostEqual(a, 100)
        self.assertAlmostEqual(mid, 100)
        self.assertIsNone(W.balance(*book(100, 300, 100, far=0.015), 2))      # the book does not reach that far
        self.assertIsNone(W.balance([], [(1, 1)], 1))
        self.assertIsNone(W.balance([(101, 1), (90, 1)], [(100, 1), (110, 1)], 1))

    def read(self, now, hl=True):
        b, a = book(80, 300, 100)
        plain = {"bids": [[p, q] for p, q in b], "asks": [[p, q] for p, q in a]}
        self.asked = []

        def net(url, body=None, headers=None, timeout=10):
            if body:
                self.asked.append(body)
                if not hl:
                    raise OSError("x")
                return json.dumps({"levels": [[{"px": str(p), "sz": str(q)} for p, q in s] for s in (b, a)]}).encode()
            if "okx" in url:
                return json.dumps({"code": "0", "data": [plain]}).encode()
            if "kraken" in url:
                raise OSError("x")
            return json.dumps(plain).encode()
        with mock.patch.object(C, "_get", net):
            return C.tick(self.con, now, only=["zidovi"], log=None)["zidovi"]

    def test_stored_per_exchange_and_the_walls_stay_as_they_were(self):
        C._store(self.con, "zidovi", NOW - 5 * D, {"mid": 70, "depth": {"bid": {"2": 9.0}, "ask": {"2": 4.0}}})
        self.assertEqual(self.read(NOW), "ok")
        self.assertEqual(self.asked, [{"type": "l2Book", "coin": "SOL", "nSigFigs": 3}])
        z = C.latest(self.con, "zidovi")[1]
        self.assertEqual(z["ex"], ["binance", "binance_f", "coinbase", "okx"])      # no perpetual book in the walls
        self.assertEqual(self.con.execute("SELECT * FROM si_ob WHERE ex='all5'").fetchall(), [(NOW - 5 * D, "all5", 2, 9.0, 4.0, 70.0)])
        kb = W.stored_balance(self.con)
        self.assertEqual((kb["ts"], kb["since"], list(kb["ex"])), (NOW, NOW, ["binance", "okx", "hyperliquid"]))
        self.assertEqual(self.read(NOW + H, hl=False), "ok")
        kb = W.stored_balance(self.con)
        self.assertEqual((kb["since"], list(kb["ex"])), (NOW, ["binance", "okx"]))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM si_ob WHERE ex='all5'").fetchone()[0], 1)      # once

    def test_rounding_follows_the_price(self):
        with mock.patch.object(C, "_json", return_value={"levels": [[], []]}) as j:
            W.hl_book(99.9)
            W.hl_book(150)
        self.assertEqual([c.kwargs["body"]["nSigFigs"] for c in j.call_args_list], [3, 4])

    def test_words_need_every_exchange(self):
        self.assertEqual(U.tilt({"a": (60, 40), "b": (70, 30)}), "buy")
        self.assertEqual(U.tilt({"a": (30, 70), "b": (40, 60)}), "sell")
        self.assertEqual(U.tilt({"a": (60, 40), "b": (51, 49)}), "even")
        self.assertEqual(U.tilt({"a": (90, 10)}), "one")


class Past(unittest.TestCase):
    def outcome(self, bump):
        r = random.Random(7)
        y = [r.gauss(0, 0.02) for _ in range(20000)]
        ev = list(range(100, 19900, 200))
        for i in ev:
            y[i] += bump
        return ev, y

    def test_verdicts(self):
        r = random.Random(1)
        ev, y = self.outcome(0.05)
        o = P.judge(ev, y, 24, 0, r, 300)
        self.assertEqual((o["v"], o["n"]), ("yes", 99))
        self.assertGreater(o["mean"], 0.04)
        ev, y = self.outcome(0.0)
        self.assertEqual(P.judge(ev, y, 24, 0, r, 300)["v"], "no")
        self.assertEqual(P.judge(ev[:20], y, 24, 0, r, 300)["v"], "few")
        self.assertEqual(P.judge([100 + i for i in range(60)], y, 24, 0, r, 300)["v"], "few")      # one crowd, not 60 cases
        self.assertEqual(P.judge([], y, 24, 0, r, 300), {"n": 0, "v": "few"})

    def test_the_newer_part_must_agree(self):
        ev, y = self.outcome(0.05)
        for i in ev[55:]:
            y[i] -= 0.1
        self.assertEqual(P.judge(ev, y, 24, 0, random.Random(1), 300)["v"], "no")

    def test_the_printed_share_is_tested_too(self):
        r = random.Random(3)
        y = [r.choice((-0.01, 0.01)) for _ in range(20000)]
        ev = list(range(100, 19900, 100))
        for i in ev:                                           # rises more often, on average no change
            y[i] = r.choice((0.01, 0.01, 0.01, -0.03))
        o = P.judge(ev, y, 24, 0, random.Random(1), 300)
        self.assertEqual(o["v"], "part")
        self.assertGreater(o["up_old"][1], 0)
        self.assertLess(o["old"][1], 0)

    def test_flow(self):
        r = random.Random(2)
        x = [r.random() for _ in range(400)]
        self.assertEqual(P.judge_flow([(v, v + r.random() / 5) for v in x], r, 200)["v"], "yes")
        self.assertEqual(P.judge_flow([(v, r.random()) for v in x] + [(None, 1)], r, 200)["n"], 400)
        self.assertEqual(P.judge_flow([(1, 1)] * 5, r)["v"], "few")

    def test_a_verdict_must_survive_other_random_draws(self):
        def run(first, later):
            it = iter(later)
            with mock.patch.object(P, "judge", side_effect=lambda *a: {"v": next(it, first)}) as j:
                return P.steady({"v": first, "n": 9}, [], [], 72, 0), j.call_count
        self.assertEqual(run("part", []), ({"v": "part", "n": 9}, P.AGAIN))
        self.assertEqual(run("yes", ["yes", "part", "yes"])[0]["v"], "part")
        self.assertEqual(run("part", ["yes", "no"]), ({"v": "no", "n": 9}, 2))
        self.assertEqual(run("few", []), ({"v": "few", "n": 9}, 0))

    def raw(self, n=1200, coins=("BTC", "A", "B", "C")):
        """Every frame its own window, as the exchange gives it: the daily candles begin long before the hourly ones."""
        end = D * 20100
        return {f: {c: walk(n, i, end=end, step=step) for i, c in enumerate(coins)} for f, step in S.FRAMES.items()}

    def test_measure_end_to_end(self):
        out = P.measure(self.raw(), ["BTC", "A"], ["A", "B", "C"], nb=30, log=lambda *a: None)
        self.assertEqual(len(out["cells"]), 24)
        for f in S.FRAMES:
            self.assertGreater(out["cells"][f"BTC|{f}|bull"]["n"], 5)
        self.assertEqual((out["held"], out["early"]), ([3, 3], ["A", "B", "C"]))
        self.assertEqual(set(out["flow"]), {"BTC|busiest", "A|busiest", "BTC|busiest4", "A|busiest4"})
        day = {f: calendar.timegm(time.strptime(out["frames"][f]["from"], "%Y-%m-%d")) for f in S.FRAMES}
        self.assertEqual(day["1h"], D * 20050)                 # listed long before the hourly window: no week of waiting there
        self.assertEqual(day["1d"], D * (20100 - 1200 + 8))    # the first close and a week
        self.assertEqual(out["tested"] + out["few"], 24)

    def test_a_basket_on_candles_of_any_length(self):
        """The change over three days is the same whether it is read on 1 h, 4 h or daily candles."""
        hours = {c: walk(24 * 60, i, end=D * 20100) for i, c in enumerate("ABC")}
        raw = {"1h": hours, "4h": {c: Z.aggregate(r, 4) for c, r in hours.items()}, "1d": {c: Z.aggregate(r, 24) for c, r in hours.items()}}
        got = []
        for f, step in S.FRAMES.items():
            b = P.Basket(raw[f], "ABC", step, {c: 0 for c in "ABC"})
            y = b.outcome(3 * D)
            got.append([y[b.index(t)] for t in range(D * 20060, D * 20097, D)])
        for a, b, c in zip(*got):
            self.assertAlmostEqual(a, b)
            self.assertAlmostEqual(a, c)

    def test_a_new_coin_waits_and_a_stopped_one_leaves(self):
        end, rows = D * 20100, {c: walk(24 * 60, i, end=D * 20100) for i, c in enumerate("ABCD")}
        rows["C"] = rows["C"][24 * 30:]                         # listed 30 days ago
        rows["D"] = rows["D"][:24 * 40]                         # stopped 20 days ago
        born = {"A": 0, "B": 0, "C": rows["C"][0][0], "D": 0}
        b = P.Basket(rows, "ABCD", H, born)
        i = b.index(rows["C"][0][0] + H)
        self.assertEqual(b.held(i + b.wait - 1), ["A", "B", "D"])
        self.assertEqual(b.held(i + b.wait), ["A", "B", "C", "D"])
        k = b.index(rows["D"][-1][0] + H)
        self.assertEqual((b.held(k + 3), b.held(k + 4)), (["A", "B", "C", "D"], ["A", "B", "C"]))
        self.assertEqual(b.day(b.n - 1), time.strftime("%Y-%m-%d", time.gmtime(end)))

    def test_no_look_ahead(self):
        """Later candles change neither the signs nor the outcomes already over."""
        raw = self.raw(900)
        cut = {f: {c: r[:-50] for c, r in x.items()} for f, x in raw.items()}
        for f, step in S.FRAMES.items():
            a, b = (P.Basket(x[f], "ABC", step) for x in (raw, cut))
            ya, yb = a.outcome(S.AHEAD[f]), b.outcome(S.AHEAD[f])
            h = S.AHEAD[f] // step
            self.assertEqual(ya[:b.n - h], yb[:b.n - h])
            sa, sb = P.signs(raw[f]["BTC"], step, a), P.signs(cut[f]["BTC"], step, b)
            self.assertEqual({k: [i for i in v if i < b.n] for k, v in sa.items()}, sb)

    def test_the_committed_file(self):
        h = S.history()
        self.assertEqual((h["tested"] + h["few"], h["yes"], h["part"]), (len(h["cells"]), 0, 0))
        self.assertEqual((set(h["frames"]), h["_iz"]), (set(S.FRAMES), ["hyperliquid"]))
        self.assertGreaterEqual(h["frames"]["1d"]["from"], "2023-03-01")        # nothing from before the exchange's own trading
        for c, _p in S.coins(S.COINS):
            for f in S.FRAMES:
                for k in Z.KINDS:
                    o = S.past(c, f, k)
                    self.assertIn(o["v"], ("no", "few"))
                    self.assertTrue(o["n"] == 0 or 0 <= o["up"] <= 1)
                    if o["v"] == "no":                         # neither the change nor the printed share held in both parts
                        for a, b in (("old", "new"), ("up_old", "up_new")):
                            self.assertEqual(P._agree(o[a], o[b]), 0)
        self.assertEqual(len(h["early"]), h["held"][0])


HIST = {"yes": 0, "cells": {"SOL|1h|up": {"n": 41, "v": "no", "up": 0.44, "upu": 0.49, "from": "2022-01-05"},
                            "SOL|4h|bear": {"n": 11, "v": "few", "up": 0.9, "upu": 0.49, "from": "2022-01-05"},
                            "WIF|1h|down": {"n": 80, "v": "yes", "up": 0.7, "upu": 0.49, "from": "2024-01-05"}},
        "flow": {"SOL|takers": {"v": "no"}}}


def text(html):
    html = re.sub(r"<(script|style).*?</\1>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("\u00a0", " ")


class Page(Base):
    def state(self, **kw):
        at = NOW // H * H
        c = [{"s": s, "tf": {f: {"side": 1 if f == "1h" else -1, "at": at // S.FRAMES[f] * S.FRAMES[f]} for f in S.FRAMES}}
             for s in ("BTC", "SOL", "WIF")]
        p = Z.profile(walk(168, 8, p=0.0000123))
        prof = {"SOL": {**p, "top": Z.busiest(p), "px": p["hi"], "at": at, "net7": 0.1, "net1": -0.02}}
        sig = [{"s": "SOL", "tf": "1h", "k": "up", "ts": NOW - 2 * H, "px": 1}, {"s": "SOL", "tf": "4h", "k": "bear", "ts": NOW - D, "px": 1},
               {"s": "BTC", "tf": "1d", "k": "bull", "ts": NOW - 3 * D, "px": 1}, {"s": "WIF", "tf": "1h", "k": "down", "ts": NOW - 30 * H, "px": 1}]
        return {"now": NOW, "signali": {"ts": NOW, "coins": c, "sig": sig, "prof": prof},
                "knjige": {"ts": NOW, "since": NOW, "ex": {"binance": (3e6, 2e6), "okx": (1e6, 9e5)}}, **kw}

    def test_past_in_words(self):
        self.assertEqual(U.past_text("hr", "SOL", "1h", "up", HIST),
                         "Dosad 41 put od siječnja 2022. Meme coini su u sljedeća 24 sata rasli u 44 % slučajeva, a inače rastu u 49 %. "
                         "Pouzdanu razliku nismo našli.")
        self.assertEqual(U.past_text("en", "SOL", "1h", "up", HIST),
                         "Seen 41 times since January 2022. Memecoins rose in 44% of the cases over the next 24 hours; usually it is 49%. "
                         "We found no reliable difference.")
        for lang in ("hr", "en"):
            self.assertNotIn("%", U.past_text(lang, "SOL", "4h", "bear", HIST))      # few: no share is shown
            self.assertEqual(U.past_text(lang, "DOGE", "1h", "up", HIST), U.TX[lang]["unknown"])
            self.assertIn("70", U.past_text(lang, "WIF", "1h", "down", HIST))
            for f, w in (("1h", "sljedeća 24 sata"), ("4h", "sljedeća 3 dana"), ("1d", "sljedećih 7 dana")):
                for v in ("no", "part", "yes"):
                    h = {"cells": {f"BTC|{f}|up": {"n": 40, "v": v, "up": 0.5, "upu": 0.44, "from": "2022-01-05"}}}
                    self.assertIn(w if lang == "hr" else U.TX["en"]["ahead"][f], U.past_text(lang, "BTC", f, "up", h))

    def test_a_rare_sign_of_a_memecoin_shows_the_four_together(self):
        h = {"group": {"name": "2 memes", "coins": ["WIF", "BONK"]},
             "cells": {"WIF|1h|up": {"n": 13, "v": "few", "up": 0.5, "upu": 0.48, "from": "2026-06-13"}, "WIF|1d|up": {"n": 0, "v": "few"},
                       "SOL|1h|up": {"n": 13, "v": "few", "up": 0.5, "upu": 0.48, "from": "2026-06-13"},
                       "WIF|4h|up": {"n": 11, "v": "few", "up": 0.6, "upu": 0.45, "from": "2024-11-13"}, "2 memes|4h|up": {"n": 20, "v": "few"},
                       "2 memes|1d|up": {"n": 41, "v": "no", "up": 0.4, "upu": 0.42, "from": "2024-09-22"},
                       "2 memes|1h|up": {"n": 62, "v": "no", "up": 0.5, "upu": 0.48, "from": "2026-06-12"}}}
        self.assertEqual(U.past_text("hr", "WIF", "1h", "up", h),
                         "Dosad samo 13 puta. Premalo da bi se išta reklo. Zato gledamo WIF i BONK zajedno. Dosad 62 puta od lipnja 2026. Meme "
                         "coini su u sljedeća 24 sata rasli u 50 % slučajeva, a inače rastu u 48 %. Pouzdanu razliku nismo našli.")
        self.assertIn("So we look at WIF and BONK together. Seen 62 times since June 2026.", U.past_text("en", "WIF", "1h", "up", h))
        self.assertTrue(U.past_text("en", "WIF", "1d", "up", h).startswith(U.TX["en"]["never"] + " So we look"))
        for c, f in (("SOL", "1h"), ("WIF", "4h")):                  # not a memecoin; the four together have too few as well
            self.assertNotIn("%", U.past_text("en", c, f, "up", h))

    def test_card(self):
        for lang in ("hr", "en"):
            t = text(U.card_html(lang, self.state(), {"label": "Mirno"}, HIST))
            tx = U.TX[lang]
            for s in ("Mirno", tx["none"], tx["what"]["up"], tx["what"]["bear"], tx["what"]["bull"], tx["unknown"], tx["nfa"]):
                self.assertIn(s, t)
            self.assertNotIn("WIF, ", t)                       # 30 hours after a 1 h sign: no longer new
            self.assertIn(tx["some"], text(U.card_html(lang, self.state(), None, {**HIST, "yes": 1})))
            self.assertNotIn(tx["none"], text(U.card_html(lang, self.state(), None, {})))

    def test_the_lead_says_what_could_not_be_tested(self):
        rest = {**HIST, "cells": {k: o for k, o in HIST["cells"].items() if o["v"] != "few"}}
        for lang in ("hr", "en"):
            tx = U.TX[lang]
            self.assertIn(tx["none"] + " " + tx["rest"], text(U.card_html(lang, self.state(), None, HIST)))
            self.assertNotIn(tx["rest"], text(U.card_html(lang, self.state(), None, rest)))
            t, h = text(U.card_html(lang, self.state(), None)), S.history()        # the committed file
            self.assertIn(tx["rest"], t)
            self.assertIn(f"{', '.join(h['early'][:-1])}{tx['both']}{h['early'][-1]}", t)
            self.assertRegex(t, rf"\b{h['held'][1]}\b")
            for f in S.FRAMES:
                self.assertIn(U.since(h["frames"][f]["from"], lang), t)
            self.assertNotRegex(t.split(tx["exp"][2][0])[1], r"Binance|OKX|Hyperliquid|\.\.")

    def test_no_new_sign_is_said_only_when_something_was_checked(self):
        M = self.state()
        M["signali"]["sig"] = []
        for lang in ("hr", "en"):
            tx = U.TX[lang]
            self.assertIn(tx["no_new"], text(U.card_html(lang, M, None, HIST)))
            t = text(U.card_html(lang, {**M, "now": NOW + 5 * H}, None, HIST))
            self.assertEqual(t.count(tx["stale"]), 3)
            self.assertNotIn(tx["no_new"], t)
            self.assertNotIn(tx["new_h"], t)

    def test_a_stopped_coin_shows_no_old_sign(self):
        M = self.state(now=NOW + 5 * H)
        t = text(U.card_html("hr", M, None, HIST))
        self.assertEqual(t.count(U.TX["hr"]["stale"]), 3)
        self.assertNotIn("SOL, 1 sat", t)

    def test_flow(self):
        for lang, day, mon in (("hr", "25.12.2026.", "lipnja 2027."), ("en", "25 December 2026", "June 2027")):
            t = text(U.flow_html(lang, self.state(), HIST))
            self.assertIn(U.TX[lang]["ob_even"], t)
            self.assertIn(day, t)
            self.assertIn(mon, t)
            self.assertIn("0,0000" if lang == "hr" else "$0.0000", t)
            self.assertIn(U.TX[lang]["vp_no"], t)
            self.assertNotIn(U.TX[lang]["ob_h"], U.flow_html(lang, self.state(knjige=None), HIST))
        self.assertEqual(U.flow_html("hr", {"now": NOW}, HIST), "")
        self.assertEqual(U.card_html("hr", {"now": NOW}, None, HIST), "")
        self.assertEqual(U.px(60.312, "en"), "$60.31")
        self.assertEqual(U.px(0.000001941, "hr"), "0,000001941 $")

    def test_no_advice_no_forecast_no_rules_on_the_page(self):
        for lang in ("hr", "en"):
            t = text(U.card_html(lang, self.state(), None, HIST) + U.flow_html(lang, self.state(), HIST)).lower()
            for bad in (r"\bkupi\b", r"\bprodaj\b", r"\bbuy now\b", r"should", r"trebaš", r"prognoz", r"forecast", r"will rise",
                        r"će rasti", r"će pasti", r"bootstrap", r"99 ?%", r"interval", r"wilder", r"\bmodel"):
                self.assertNotRegex(t, bad, lang)
            self.assertIn(U.TX[lang]["nfa"].lower(), t)

    def test_whole_page_in_order_and_from_stored_rows_only(self):
        net = Net()
        self.run_src(net)
        self.run_src(net, NOW + 60)
        C._store(self.con, "zidovi", NOW + 60, {"mid": 1})
        W.save_balance(self.con, NOW + 60, {"binance": book(80, 3e6, 1e6), "okx": book(80, 3e6, 1e6)})
        from tests import prekidaci
        with mock.patch.object(C, "_get", side_effect=AssertionError("a page view never fetches")), prekidaci.sve():        # 28.12.: the old signs, whatever izvori.json says
            M = T.snapshot(NOW + 120, self.db, os.path.join(self.tmp, "none.db"))
            for lang in ("hr", "en"):
                h = MS.body_html(lang, M, {}, None)
                self.assertLess(h.index("<h1>"), h.index("id=g-znak"))
                self.assertLess(h.index("id=g-znak"), h.index("id=g-gura"))
                self.assertIn(U.TX[lang]["ob_buy"], h)
            late = T.snapshot(NOW + 5 * H, self.db, os.path.join(self.tmp, "none.db"))
        self.assertNotIn("signali", late)
        self.assertNotIn("knjige", late)

    def test_a_broken_state_never_takes_the_page_down(self):
        with mock.patch("builtins.print"):
            h = MS.body_html("hr", {"now": NOW, "status": {}, "signali": {"coins": [{"x": 1}]}, "knjige": {"ex": {"q": 1}}}, {}, None)
        self.assertIn("<h1>", h)

    def test_nothing_that_trades_reads_it(self):
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("tests", "makrosit", "node_modules")]
            for f in files:
                if f.endswith(".py") and f not in ("makro_signali.py", "makro_top30.py", "makrosit.py"):
                    with open(os.path.join(base, f), encoding="utf-8") as fh:
                        self.assertNotRegex(fh.read(), r"makrosit[. ]+(import )?(signali|znacajke|signalpovijest)", f)


if __name__ == "__main__":
    unittest.main()
