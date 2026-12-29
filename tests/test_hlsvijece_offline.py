"""28.12.: the one reader of the exchange's candles (makrosit/hlsvijece.py). No network."""
import io
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import hlsvijece as L  # noqa: E402

H, D = 3600, 86400
NOW = 20800 * D + 600


def row(t, c=100.0, n=5, v=10.0, **kw):
    return {"t": t * 1000, "T": (t + H) * 1000 - 1, "s": "X", "i": "1h", "o": str(c), "h": str(c * 1.01), "l": str(c * 0.99),
            "c": str(c), "v": str(v), "n": n, **kw}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        assert s > 0
        self.t += s


class Pace(unittest.TestCase):
    def test_weight_is_the_documented_one(self):
        self.assertEqual([L.weight(n) for n in (0, 1, 60, 61, 5000)], [20, 21, 21, 22, 104])

    def test_never_more_than_the_limit_in_any_minute(self):
        c = Clock()
        g, sent = L.Gate(clock=c, sleep=c.sleep), []
        for _ in range(60):
            g.wait(104)
            sent.append(c.t)
        for t in sent:
            self.assertLessEqual(104 * sum(t <= x < t + 60 for x in sent), L.PER_MIN)
        for a, b in zip(sent, sent[1:]):
            self.assertGreaterEqual(b - a, L.GAP)

    def test_small_requests_go_one_a_second(self):
        c = Clock()
        g, t0 = L.Gate(clock=c, sleep=c.sleep), c.t
        for _ in range(10):
            g.wait(20)
        self.assertAlmostEqual(c.t - t0, 9 * L.GAP)

    def test_a_request_heavier_than_the_limit_still_goes(self):
        c = Clock()
        L.Gate(per_min=50, clock=c, sleep=c.sleep).wait(104)

    def test_every_job_of_a_process_waits_at_one_gate(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIs(L.Reader(d).gate, L.Reader(d).gate)

    def test_the_real_cost_replaces_the_expected_one(self):
        c = Clock()
        g = L.Gate(per_min=200, clock=c, sleep=c.sleep)
        g.wait(104)
        g.settle(20)
        t = c.t
        g.wait(104)
        self.assertLess(c.t - t, 2)


class Rows(unittest.TestCase):
    def test_only_finished_and_whole_rows(self):
        t = NOW // H * H
        got = [row(t - 2 * H), row(t - H), row(t), row(t - 3 * H, h="x"), row(t - 4 * H, h="90"), row(t - 5 * H, l="0"),
               row(t - 6 * H + 60), {"t": 1}, None or {}, row(t - H, c=101.0)]
        rows = L.parse(got, H, NOW)
        self.assertEqual([r[0] for r in rows], [t - 2 * H, t - H])       # the running hour and every broken row are out
        self.assertEqual(rows[-1][4], 101.0)                             # a doubled row: the later one
        self.assertAlmostEqual(rows[0][5], 10 * (101 + 99 + 100) / 3)    # dollars

    def test_prices_from_before_its_own_trading_are_dropped(self):
        t = NOW // H * H - 10 * H
        rows = L.parse([row(t, n=0, v=0), row(t + H, 105, n=0, v=0), row(t + 2 * H, 106), row(t + 3 * H, 106, n=0, v=0),
                        row(t + 4 * H, 107)], H, NOW)
        self.assertEqual([r[0] for r in L.own(rows)], [t + 2 * H, t + 3 * H, t + 4 * H])   # a later quiet hour stays
        self.assertEqual(L.own(rows[:2]), [])

    def test_names(self):
        names = {"BTC": True, "kPEPE": True, "MEW": False}
        self.assertEqual([L.name_of(c, names) for c in ("BTC", "PEPE", "MEW", "QNT")], ["BTC", "kPEPE", "MEW", None])


class Reading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.asked, self.slept, self.first = [], [], NOW // H * H - 9000 * H
        c = Clock()
        self.gate = L.Gate(clock=c, sleep=c.sleep)

    def net(self, body):
        """The exchange: hourly rows from `first` on, the newest 5,000 of what was asked for."""
        self.asked.append(body["req"])
        a, b = body["req"]["startTime"] // 1000, body["req"]["endTime"] // 1000
        return [row(t, 100 + (t // H) % 7) for t in range(max(a, self.first), b + 1) if t % H == 0][-L.BACK:]

    def reader(self, net=None):
        return L.Reader(self.tmp, gate=self.gate, net=net or self.net, sleep=self.slept.append)

    def test_the_past_grows_and_is_never_dropped(self):
        r = self.reader()
        a = r.load("BTC", "1h", NOW)
        self.assertEqual(len(a), L.BACK - 1)                             # the running hour is not finished
        self.assertEqual(len(a[0]), 6)                                   # no seventh field that looks like takers' buying
        self.assertEqual(self.reader().load("BTC", "1h", NOW + 60), a)   # nothing new: no request
        self.assertEqual(len(self.asked), 1)
        b = self.reader().load("BTC", "1h", NOW + 100 * D)
        self.assertEqual(self.asked[1]["startTime"], (a[-1][0] + H) * 1000)
        self.assertEqual((b[0], len(b)), (a[0], L.BACK - 1 + 2400))
        self.assertEqual([y[0] - x[0] for x, y in zip(b, b[1:])], [H] * (len(b) - 1))
        self.assertEqual(self.reader().load("BTC", "1h", NOW + 200 * D, fresh=False), b)

    def test_a_failure_keeps_what_is_stored(self):
        a = self.reader().load("BTC", "1h", NOW)

        def down(body):
            raise OSError("down")
        with self.assertRaises(OSError):
            self.reader(down).load("BTC", "1h", NOW + 2 * D)
        self.assertEqual(self.slept, [5, 10, 15])
        self.assertEqual(self.reader().load("BTC", "1h", NOW, fresh=False), a)
        with self.assertRaises(ValueError):
            self.reader(lambda body: {"error": 1}).load("BTC", "1h", NOW + 2 * D)
        self.assertFalse([f for f in os.listdir(self.tmp) if f.endswith(".part")])

    def test_a_busy_exchange_gets_a_rest(self):
        n = []

        def busy(body):
            n.append(1)
            if len(n) < 3:
                raise urllib.error.HTTPError(L.URL, 429, "x", {}, io.BytesIO(b""))
            return self.net(body)
        self.assertTrue(self.reader(busy).load("BTC", "1h", NOW))
        self.assertEqual(self.slept, [L.REST] * 2)

    def test_no_such_coin_is_asked_once(self):
        n = []

        def none(body):
            n.append(1)
            raise urllib.error.HTTPError(L.URL, 500, "x", {}, io.BytesIO(b"null"))
        with self.assertRaises(urllib.error.HTTPError):
            self.reader(none).load("NEMA", "1h", NOW)
        self.assertEqual((len(n), self.slept), (1, []))

    def test_a_stopped_coin(self):
        self.assertEqual(self.reader(lambda body: []).load("MEW", "1h", NOW), [])
        self.assertEqual(os.listdir(self.tmp), [])

    def test_a_name_never_leaves_the_folder(self):
        for bad in ("../x", "a/b", ""):
            with self.assertRaises(ValueError):
                self.reader().load(bad, "1h", NOW)

    def test_list_of_coins(self):
        r = self.reader(lambda body: {"universe": [{"name": "BTC"}, {"name": "MEW", "isDelisted": True}]})
        self.assertEqual(r.coins(), {"BTC": True, "MEW": False})


class Nights(unittest.TestCase):
    """The past of the measurements is kept: a few requests a night."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.con = sqlite3.connect(os.path.join(self.tmp, "m.db"))
        self.con.execute("CREATE TABLE t (x)")
        self.addCleanup(self.con.close)
        self.assertEqual(L.folder_of(self.con), os.path.join(os.path.realpath(self.tmp), "hl_svijece"))
        self.asked, self.down = [], False
        for k, v in (("GAP", 0), ("PER_MIN", 10 ** 9)):
            p = mock.patch.object(L, k, v)
            p.start()
            self.addCleanup(p.stop)

    def net(self, body):
        if body["type"] == "meta":
            return {"universe": [{"name": "BTC"}, {"name": "kPEPE"}, {"name": "MEW", "isDelisted": True}]}
        if self.down:
            raise OSError("down")
        q = body["req"]
        self.asked.append((q["coin"], q["interval"]))
        step, a, b = L.FRAMES[q["interval"]], q["startTime"] // 1000, q["endTime"] // 1000
        end = b if q["coin"] != "MEW" else NOW - 90 * D
        return [row(t) for t in range(-(-a // step) * step, end + 1, step)][-L.BACK:]

    def night(self, now):
        n = len(self.asked)
        with mock.patch.object(L, "series", return_value=[(c, f) for c in ("BTC", "PEPE", "MEW", "QNT") for f in L.FRAMES]):
            out = L.src_hl_svijece(now, self.con, self.net)
        return out, self.asked[n:]

    def test_fills_then_only_what_is_old(self):
        with mock.patch.object(L, "NIGHT", 4):
            a, b, c = self.night(NOW), self.night(NOW + D), self.night(NOW + 2 * D)
        self.assertEqual([len(x[1]) for x in (a, b, c)], [4, 4, 1])
        self.assertEqual((a[0]["left"], b[0]["left"], c[0]["left"]), (5, 1, 0))
        self.assertEqual(len(set(a[1] + b[1] + c[1])), 9)              # three coins in three frames; QNT is not there
        self.assertEqual(self.night(NOW + 3 * D)[1], [])
        later = self.night(NOW + 30 * D)[1]
        self.assertEqual({x[0] for x in later}, {"BTC", "kPEPE"})      # the stopped coin is not asked for again
        kept = L.Reader(L.folder_of(self.con)).load("BTC", "1h", NOW, fresh=False)
        self.assertEqual(len(kept), L.BACK - 1 + 30 * 24)              # longer than the exchange's own

    def test_a_silent_exchange_loses_nothing(self):
        self.night(NOW)
        had = sorted(os.listdir(L.folder_of(self.con)))
        self.assertTrue(had)
        self.down = True
        with self.assertRaises(ValueError):
            self.night(NOW + 40 * D)
        self.assertEqual(sorted(os.listdir(L.folder_of(self.con))), had)

    def test_what_is_kept_is_what_is_measured(self):
        from makrosit import signalpovijest as P
        s = L.series()
        self.assertEqual(len(s), len(set(s)))
        self.assertLessEqual({(m, f) for m in P.MEMES for f in L.FRAMES} | {("BTC", f) for f in L.FRAMES}, set(s))
        self.assertLess(len(s) / (L.OLD / D), L.NIGHT)                 # a full round fits into the time after which it is old again


class Rules(unittest.TestCase):
    def test_one_exchange_and_nothing_that_trades(self):
        with open(L.__file__, encoding="utf-8") as f:
            self.assertEqual(set(re.findall(r"https?://([\w.]+)", f.read())), {"api.hyperliquid.xyz"})
        for d in ("paper", "live", "veliki", "strat", "momentum", "raspon"):
            for base, _dirs, files in os.walk(os.path.join(ROOT, d)):
                for n in files:
                    if n.endswith(".py"):
                        with open(os.path.join(base, n), encoding="utf-8") as f:
                            self.assertNotRegex(f.read(), r"hlsvijece")

    def test_no_candles_in_the_repository(self):
        self.assertFalse([n for n in os.listdir(os.path.join(ROOT, "makrosit")) if n.endswith((".gz", ".part"))])


if __name__ == "__main__":
    unittest.main()
