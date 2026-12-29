"""When the price bounced after a fall (makrosit/odbijanje.py, ui/makro_odb.py), offline: what counts as a bounce, the
depth of a fall, separate falls, the sources (daily candles, only finished days with the exchange's own trades, the hourly
funding page by page over several nights, Fear & Greed), the money supply only from its publication day, a sign that the
newer part confirms against one that only the older part shows, the whole measurement on a made-up price path, and the
page section with and without a reliable sign."""
import calendar
import math
import os
import random
import shutil
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C  # noqa: E402
from makrosit import hlsvijece as L  # noqa: E402
from makrosit import odbijanje as O  # noqa: E402
from ui import makro_odb as MO  # noqa: E402

D = 86400
T0 = calendar.timegm((2021, 6, 1, 0, 0, 0))
NOW = calendar.timegm((2026, 12, 18, 10, 0, 0))


def day(i, c, h=None, lo=None, vol=1e9, t0=T0):
    return (t0 + i * D, c, h if h is not None else c, lo if lo is not None else c, c, vol)


def flat(n, c=100.0, t0=T0):
    return [day(i, c, t0=t0) for i in range(n)]


class OutcomeTest(unittest.TestCase):
    def test_first_touch(self):
        base = flat(3)
        up = base + [day(3, 100, h=111)] + flat(40)[4:]
        self.assertEqual(O.outcome(up, 0), 1)
        dn = base + [day(3, 100, lo=90)] + flat(40)[4:]            # 100 / 1.1 = 90.9
        self.assertEqual(O.outcome(dn, 0), 0)
        both = base + [day(3, 100, h=111, lo=90)] + flat(40)[4:]
        self.assertEqual(O.outcome(both, 0), "tie")
        self.assertEqual(O.outcome(flat(40), 0), "none")
        self.assertEqual(O.outcome(flat(10), 0), "pending")
        gap = flat(40)
        del gap[5]
        self.assertIsNone(O.outcome(gap, 0))
        late = flat(40)
        late[35] = day(35, 100, h=120)                            # after the 30-day horizon: not a bounce of day 0
        self.assertEqual(O.outcome(late, 0), "none")

    def test_barriers_are_symmetric_in_log(self):
        self.assertAlmostEqual(math.log(1 + O.MOVE), -math.log(1 / (1 + O.MOVE)))

    def test_depth(self):
        days = flat(40)
        self.assertEqual(O.depth(days, 35), 0.0)
        days[35] = day(35, 85)
        self.assertAlmostEqual(O.depth(days, 35), -0.15)
        self.assertIsNone(O.depth(days, 10))                      # not 30 days of history yet
        del days[20]
        self.assertIsNone(O.depth(days, 34))                      # a gap in the window

    def test_episodes(self):
        self.assertEqual(O.episodes([]), 0)
        self.assertEqual(O.episodes([0, D, 2 * D, 20 * D, 21 * D, 60 * D]), 3)
        self.assertEqual(O.episodes([0, 7 * D]), 1)               # back in a fall within a week: the same fall

    def test_volume_and_funding(self):
        days = [day(i, 100, vol=100.0) for i in range(40)]
        for i in (37, 38, 39):
            days[i] = day(i, 100, vol=300.0)
        self.assertAlmostEqual(O.f_vol(days, 39), 3.0)
        self.assertIsNone(O.f_vol(days, 20))
        fd = O.daily_mean([(T0 + 100, 0.0001), (T0 + 30000, 0.0003), (T0 + D, 0.0002), (T0 + 2 * D, -0.0001)])
        self.assertAlmostEqual(fd[T0], 0.0002)
        self.assertAlmostEqual(O.f_fund(fd, T0 + 2 * D), (0.0002 + 0.0002 - 0.0001) / 3)
        self.assertIsNone(O.f_fund(fd, T0 + 3 * D))               # a day without a funding: no value


class MoneyTest(unittest.TestCase):
    def test_only_from_the_publication_day(self):
        ms = [calendar.timegm((2025, m, 1, 0, 0, 0)) for m in range(1, 9)]
        m2 = {m: 2e13 * (1.01 ** i) for i, m in enumerate(ms)}
        f = O.m2_feature(m2)
        april = ms[3]                                             # April's figure: change January -> April
        may1 = ms[4]
        self.assertIsNone(f(may1 + (O.M2_LAG_D - 3) * D))          # not published yet, and nothing earlier exists
        self.assertAlmostEqual(f(may1 + O.M2_LAG_D * D), math.log(1.01 ** 3))
        m2[ms[4]] = m2[april] * 2                                 # May doubles: seen only from late June
        f = O.m2_feature(m2)
        self.assertAlmostEqual(f(ms[5] + 10 * D), math.log(1.01 ** 3))
        self.assertGreater(f(ms[5] + O.M2_LAG_D * D), 0.5)


class SignTest(unittest.TestCase):
    def dec(self, n, link):
        """n decided days; link(i, x) -> the chance of a bounce given the sign x of day i."""
        rnd = random.Random(5)
        out = []
        for i in range(n):
            x = rnd.random()
            out.append({"day": T0 + i * D, "y": 1 if rnd.random() < link(i, x) else 0, "sig": x})
        return out

    def test_confirmed_sign(self):
        r = O.sign_test(self.dec(900, lambda i, x: 0.15 + 0.7 * x), "sig", b=200)
        self.assertTrue(r["robust"])
        self.assertGreater(r["old"]["rho"], 0)
        self.assertGreater(r["new"]["rho"], 0)
        self.assertGreater(r["high"][1], r["low"][1] + 0.2)
        self.assertEqual(r["low"][0], 300)
        self.assertEqual(O.third(r["cut"][0], r["cut"]), -1)
        self.assertEqual(O.third(r["cut"][1], r["cut"]), 1)
        self.assertEqual(O.third(0.5, r["cut"]), 0)
        self.assertIsNone(O.third(None, r["cut"]))

    def test_old_years_only_is_not_reliable(self):
        """Strong in the older 60 %, gone in the newer 40 %: found, not confirmed."""
        r = O.sign_test(self.dec(900, lambda i, x: (0.15 + 0.7 * x) if i < 540 else 0.5), "sig", b=200)
        self.assertGreater(r["old"]["lo"], 0)
        self.assertFalse(r["robust"])

    def test_flipped_sign_is_not_reliable(self):
        r = O.sign_test(self.dec(900, lambda i, x: (0.15 + 0.7 * x) if i < 540 else (0.85 - 0.7 * x)), "sig", b=200)
        self.assertFalse(r["robust"])

    def test_too_few(self):
        r = O.sign_test(self.dec(O.MIN_N - 1, lambda i, x: x), "sig", b=50)
        self.assertIsNone(r["rho"])
        self.assertNotIn("low", r)
        self.assertFalse(r["robust"])


H = 3600


def hl(body, first=O.DATA_FROM - 100 * D, funding=O.DATA_FROM + 75 * D):
    """The exchange: daily candles (without a trade of its own before DATA_FROM) and the hourly funding, 500 an answer."""
    if body["type"] == "candleSnapshot":
        a, b = body["req"]["startTime"] // 1000, body["req"]["endTime"] // 1000
        return [{"t": t * 1000, "o": "100", "h": "110", "l": "90", "c": "105", "v": "7", "n": int(t >= O.DATA_FROM)}
                for t in range(max(first, -(-a // D) * D), b + 1, D)]
    a, b = max(funding, -(-body["startTime"] // 1000 // H) * H), body["endTime"] // 1000
    return [{"coin": body["coin"], "time": t * 1000 + 76, "fundingRate": "0.00001", "premium": "0"} for t in range(a, b + 1, H)][:O.FUND_PAGE]


class SourcesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.con = C.connect(os.path.join(self.tmp, "m.db"))
        self.addCleanup(self.con.close)
        O.ensure(self.con)
        self.asked = []

    def reader(self, net=hl):
        def ask(body):
            self.asked.append(body)
            return net(body)
        return L.Reader(self.tmp, gate=L.Gate(per_min=10 ** 9, gap=0), net=ask, tries=1)

    def test_candles_only_finished_days_with_its_own_trades(self):
        self.con.execute("INSERT INTO od_d VALUES ('ETH', 0, 1, 1, 1, 1, 1)")          # a row of the source used before
        self.assertEqual(O.candles(self.con, NOW, self.reader()), [])
        rows = O.load_days(self.con, "ETH")
        self.assertEqual(rows[0][0], O.DATA_FROM)
        self.assertEqual(rows[-1][0], NOW // D * D - D)            # today's candle is not finished
        self.assertEqual(rows[-1][1:5], (100.0, 110.0, 90.0, 105.0))
        self.assertAlmostEqual(rows[-1][5], 7 * (110 + 90 + 105) / 3)
        self.assertEqual(len(rows), (NOW // D * D - O.DATA_FROM) // D)
        self.assertEqual(len(self.asked), 2)                      # the whole past is one answer a coin
        O.candles(self.con, NOW + D, self.reader())
        self.assertEqual(self.asked[-1]["req"]["startTime"], (NOW // D * D - 3 * D) * 1000)       # later: only the last days
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM od_d WHERE sym='ETH'").fetchone()[0], 1)    # kept, not read

    def test_candle_error_keeps_the_other_coin(self):
        def net(body):
            if body["req"]["coin"] == "ETH":
                raise OSError("down")
            return hl(body)

        errs = O.candles(self.con, NOW, self.reader(net))
        self.assertEqual(len(errs), 1)
        self.assertIn("ETH", errs[0])
        self.assertGreater(len(O.load_days(self.con, "BTC")), 1000)
        self.assertEqual(O.load_days(self.con, "ETH"), [])

    def test_the_past_of_the_funding_comes_over_several_nights(self):
        first, nights = O.DATA_FROM + 75 * D, 0
        while True:
            n = len(self.asked)
            self.assertEqual(O.funding(self.con, NOW + nights * D, self.reader()), [])
            self.assertLessEqual(len(self.asked) - n, O.FUND_PASS)
            nights += 1
            got = {c: O.load_series(self.con, f"hlfund:{c}") for c in O.COINS}
            fund = O.features(self.con, "ETH", [], NOW + (nights - 1) * D)["fund"]
            if got["ETH"] and got["ETH"][-1][0] >= NOW - H:
                break
            self.assertIsNone(fund(0, first + 9 * D))              # half a past is not judged
            self.assertLess(nights, 9)
        self.assertEqual(nights, 5)
        self.assertIsNotNone(fund(0, first + 9 * D))
        for c in O.COINS:
            t = [x[0] for x in got[c]]
            self.assertEqual((t[0], {b - a for a, b in zip(t, t[1:])}), (first, {H}))              # every hour once
        n = len(self.asked)
        O.funding(self.con, NOW + 6 * D, self.reader())
        self.assertEqual(len(self.asked) - n, 2)                   # a usual night: one small answer a coin

    def test_funding_error_and_fng(self):
        def net(body):
            if body["coin"] == "BTC":
                raise urllib.error.HTTPError("x", 429, "busy", {}, None)
            return hl(body)

        self.assertEqual(O.funding(self.con, NOW, self.reader(net), most=3), ["funding BTC: HTTPError 429"])
        self.assertEqual(len(O.load_series(self.con, "hlfund:ETH")), 2 * O.FUND_PAGE)
        self.assertEqual(O.fng_history(self.con, get=lambda url: {"data": [
            {"value": "10", "timestamp": str(NOW // D * D)}, {"value": "x", "timestamp": "1"},
            {"value": "55", "timestamp": str(NOW // D * D - D)}]}), 2)
        self.assertEqual(dict(O.load_series(self.con, "fng"))[NOW // D * D], 10.0)

    def test_source_needs_candles(self):
        with mock.patch.object(C, "_get", side_effect=OSError("down")), mock.patch.object(L, "GAP", 0), \
                mock.patch.object(L.time, "sleep", side_effect=AssertionError("the next night is the retry")):
            with self.assertRaises(ValueError):
                O.src_odbijanje(NOW, self.con, b=10)

    def test_only_the_allowed_sources(self):
        with open(O.__file__, encoding="utf-8") as f:
            self.assertNotRegex(f.read().lower(), r"binance|bybit|okx|c\.bns|c\.fapi")


def wavy(n=1500, seed=2):
    """A price path with falls and recoveries from 2023 on: [(day, o, h, l, c, vol)]."""
    rnd = random.Random(seed)
    t0 = calendar.timegm((2023, 1, 1, 0, 0, 0))
    out, c = [], 30000.0
    for i in range(n):
        o = c
        c = o * math.exp(rnd.gauss(0, 0.03) + 0.02 * math.sin(i / 20.0))
        out.append((t0 + i * D, o, max(o, c) * 1.01, min(o, c) * 0.99, c, 1e9 * (1 + rnd.random())))
    return out


class AnalyseTest(unittest.TestCase):
    def test_summary(self):
        days = wavy()
        fng = {r[0]: 50 + 30 * math.sin(i / 9.0) for i, r in enumerate(days)}
        feats = {"vol": lambda i, d: O.f_vol(days, i), "fng": lambda i, d: fng.get(d),
                 "inf": lambda i, d: 0.1 if d > days[-40][0] else None}
        r = O.analyse(days, feats, b=60)
        self.assertGreaterEqual(r["n"], O.MIN_N)
        self.assertEqual(r["dip_days"], r["n"] + r["pending"] + r["undecided"])
        self.assertGreater(r["episodes"], 5)
        self.assertGreaterEqual(r["first"], O.TEST_FROM)
        self.assertTrue(0 < r["share"] < 1)
        self.assertLessEqual(r["lo"], r["share"])
        self.assertGreaterEqual(r["hi"], r["share"])
        self.assertEqual(set(r["feats"]), {"dd", "vol", "fng", "inf"})
        self.assertIsNone(r["feats"]["inf"]["rho"])                # a short series: counted, nothing said
        self.assertLess(r["feats"]["inf"]["n"], O.MIN_N)
        self.assertEqual(r["now"]["day"], days[-1][0])
        self.assertEqual(r["now"]["dip"], r["now"]["dd"] <= -O.DIP)
        self.assertTrue(set(r["now"]["thirds"]) <= {"dd", "vol", "fng"})
        if r["now"]["dip"]:
            self.assertGreaterEqual(r["now"]["run"], 1)
        else:
            self.assertEqual(r["now"]["run"], 0)

    def test_no_dip_days_before_the_test_begins(self):
        days = wavy(n=80)                                         # ends in March 2023
        r = O.analyse(days, {}, b=10)
        self.assertEqual(r["dip_days"], 0)
        self.assertIsNone(r["share"])


class PageTest(unittest.TestCase):
    def coin(self, robust=False, share=0.44, dip=True):
        f = {"n": 699, "rho": -0.2, "robust": robust, "low": [233, 0.6], "high": [233, 0.4], "cut": [0.0, 0.1]}
        return {"n": 699, "episodes": 32, "first": O.TEST_FROM, "last": NOW - 40 * D, "share": share, "lo": 0.32,
                "hi": 0.58, "dip_days": 792, "pending": 4, "undecided": 89,
                "now": {"day": NOW // D * D - D, "price": 44843.4, "dd": -0.31 if dip else -0.02, "dip": dip, "run": 40,
                        "thirds": {"fund": -1, "fng": -1}},
                "feats": {"fund": f, "fng": dict(f, robust=False), "inf": {"n": 41, "rho": None, "robust": False}}}

    def test_empty(self):
        for lang in ("en", "hr"):
            self.assertEqual(MO.odb_html(lang, {}), "")
            self.assertEqual(MO.odb_html(lang, {"odb": {"coins": {}}}), "")

    def test_nothing_reliable(self):
        M = {"odb": {"coins": {"BTC": self.coin(), "ETH": self.coin(share=0.40)}}}
        hr, en = MO.odb_html("hr", M), MO.odb_html("en", M)
        self.assertIn("id=g-odb", hr)
        self.assertIn("Nijedan znak nije prošao provjeru", hr)
        self.assertIn("(4 usporedbi)", hr)                         # 2 signs with enough days on 2 coins
        self.assertIn("32 zasebna pada", hr)
        self.assertIn("premalo dana", hr)
        self.assertIn("Nije financijski savjet", hr)
        self.assertIn("Not financial advice", en)
        self.assertIn("No sign passed the check", en)
        self.assertEqual(hr.count("<table>"), 2)
        self.assertEqual(hr.count("<details class=mx>"), 1)
        self.assertNotIn("kupi", hr.lower())
        self.assertNotIn("buy", en.lower())
        self.assertIn("40. dan ovog pada", hr)
        self.assertIn(">nisko<", hr)                               # today's state of a sign, shown while in a fall

    def test_reliable_sign_and_no_dip_now(self):
        M = {"odb": {"coins": {"BTC": self.coin(robust=True, dip=False)}}}
        hr = MO.odb_html("hr", M)
        self.assertIn("Prošlo provjeru", hr)
        self.assertIn("u niskoj trećini", hr)                      # the low third bounced more often (60 % against 40 %)
        self.assertIn("n = 233", hr)
        self.assertIn("nije u padu", hr)
        self.assertNotIn(">nisko<", hr)                            # not in a fall: no "now" state of the signs
        self.assertNotIn("ETH", hr.split("<section", 1)[1].split("<p class=mnote>Izvori", 1)[0])

    def test_too_few_days(self):
        c = self.coin()
        c.update(share=None, n=60)
        hr = MO.odb_html("hr", {"odb": {"coins": {"BTC": c}}})
        self.assertIn("još premalo dana u padu (60", hr)

    def test_falls_plural(self):
        self.assertEqual(MO._falls(1, "hr"), "1 zaseban pad")
        self.assertEqual(MO._falls(22, "hr"), "22 zasebna pada")
        self.assertEqual(MO._falls(12, "hr"), "12 zasebnih padova")
        self.assertEqual(MO._falls(38, "hr"), "38 zasebnih padova")
        self.assertEqual(MO._falls(1, "en"), "1 separate fall")


if __name__ == "__main__":
    unittest.main()
