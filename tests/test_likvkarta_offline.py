"""Liquidation heat map (makrosit/likvkarta.py), money supply (makrosit/novac.py) and their page parts
(ui/makro_likv.py), offline: the position book, the hour alignment of the open interest change, the map's shape, the
Binance archive files (parsed from in-memory zips), which files are asked for and what a missing one does, the live
reading, the history test on a synthetic price path, the H.6 / ECB / FRED / Bitstamp parsers, the lag test on a series
built to lead Bitcoin by one month, the correlation helpers (m2_inf, load_liq) and the page with and without data."""
import calendar
import io
import json
import math
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C  # noqa: E402
from makrosit import korelacije as K  # noqa: E402
from makrosit import likvkarta as L  # noqa: E402
from makrosit import novac as N  # noqa: E402
from ui import makro_likv as ML  # noqa: E402

H, D = 3600, 86400
NOW = calendar.timegm((2026, 12, 17, 10, 20, 0))


def zipped(name, text):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(name, text)
    return b.getvalue()


def walk(n, seed=7, start=50000.0, t0=None):
    """n hours of a random walk with open interest that rises and falls: [(hour, oi, ls, o, h, l, c)]."""
    rnd = random.Random(seed)
    t0 = t0 if t0 is not None else (NOW // H - n) * H
    rows, px, oi = [], start, 5e9
    for i in range(n):
        o = px
        c = o * math.exp(rnd.gauss(0, 0.006))
        h, lo = max(o, c) * (1 + abs(rnd.gauss(0, 0.002))), min(o, c) * (1 - abs(rnd.gauss(0, 0.002)))
        oi = max(1e9, oi * math.exp(rnd.gauss(0.0005, 0.01)))
        rows.append((t0 + i * H, oi, 1.0 + rnd.random(), o, h, lo, c))
        px = c
    return rows


class BookTest(unittest.TestCase):
    def test_levels_cross_and_scale(self):
        b = L.Book()
        b.add(100.0, 1000.0, 0.5)
        lv = b.levels()
        self.assertEqual(len(lv), 2 * len(L.LEV))
        self.assertAlmostEqual(sum(u for _p, u, _s in lv), 1000.0)
        self.assertTrue(all(p < 100 for p, _u, s in lv if s < 0))
        self.assertTrue(all(p > 100 for p, _u, s in lv if s > 0))
        # 100x long at 99.5 and 100x short at 100.5 are the only levels a 99..101 candle reaches
        gone = b.cross(101.0, 99.0)
        self.assertAlmostEqual(gone, 1000 * 0.5 * 0.10 * 2)
        self.assertAlmostEqual(sum(u for _p, u, _s in b.levels()), 900.0)
        b.scale(0.5)
        self.assertAlmostEqual(sum(u for _p, u, _s in b.levels()), 450.0)
        b.scale(1.5)   # never grows
        self.assertAlmostEqual(sum(u for _p, u, _s in b.levels()), 450.0)

    def test_all_long_or_all_short(self):
        b = L.Book()
        b.add(100.0, 10.0, 1.0)
        self.assertTrue(all(s < 0 for _p, _u, s in b.levels()))
        b = L.Book()
        b.add(100.0, 10.0, 0.0)
        self.assertTrue(all(s > 0 for _p, _u, s in b.levels()))

    def test_scale_renormalises_before_underflow(self):
        b = L.Book()
        b.add(100.0, 1.0, 0.5)
        for _i in range(40):
            b.scale(0.4)
        tot = sum(u for _p, u, _s in b.levels())
        self.assertGreater(tot, 0)
        self.assertAlmostEqual(tot, 0.4 ** 40, delta=1e-20)

    def test_step_alignment(self):
        """The open interest rise from prev to row opens at prev's typical price; a fall shrinks the rest."""
        b = L.Book()
        prev = (0, 1000.0, 1.0, 100.0, 101.0, 99.0, 100.0)
        row = (H, 2000.0, 1.0, 100.0, 100.2, 99.9, 100.0)
        L.step(b, None, prev)
        self.assertEqual(b.levels(), [])
        L.step(b, prev, row)
        lv = b.levels()
        self.assertAlmostEqual(sum(u for _p, u, _s in lv), 1000.0)
        typical = (101.0 + 99.0 + 100.0) / 3
        self.assertAlmostEqual(max(p for p, _u, s in lv if s < 0), typical * (1 - 1 / 100 + L.MM))
        row2 = (2 * H, 1000.0, 1.0, 100.0, 100.1, 99.95, 100.0)
        L.step(b, row, row2)
        self.assertAlmostEqual(sum(u for _p, u, _s in b.levels()), 500.0)

    def test_fall_does_not_close_twice(self):
        """What the candle already liquidated counts toward the next open interest fall."""
        b = L.Book()
        r0 = (0, 1000.0, 1.0, 100.0, 100.0, 100.0, 100.0)
        r1 = (H, 2000.0, 1.0, 100.0, 100.0, 100.0, 100.0)
        L.step(b, None, r0)
        L.step(b, r0, r1)                                      # 1000 USD of positions
        r2 = (2 * H, 2000.0, 1.0, 100.0, 101.0, 99.0, 100.0)   # the candle liquidates the 100x levels: 100 USD
        L.step(b, r1, r2)
        self.assertAlmostEqual(b.gone, 100.0)
        r3 = (3 * H, 1900.0, 1.0, 100.0, 100.0, 100.0, 100.0)  # open interest fell by exactly what was liquidated
        L.step(b, r2, r3)
        self.assertAlmostEqual(sum(u for _p, u, _s in b.levels()), 900.0)


class MapTest(unittest.TestCase):
    def test_window_shapes(self):
        rows = walk(800)
        price = rows[-1][6]
        for key, hours, per in L.WINDOWS:
            m = L.window_map(rows, "BTC", hours, per)
            cols = hours // per
            self.assertEqual(len(m["m"]), L.N_ROWS, key)
            self.assertTrue(all(len(r) == cols for r in m["m"]), key)
            self.assertEqual(len(m["t"]), cols)
            self.assertEqual(len(m["px"]), cols)
            self.assertEqual(m["n_h"], hours)
            self.assertTrue(set("".join(m["m"])) <= set(L.Q))
            self.assertIn("z", "".join(m["m"]))   # the largest cell is the top of the scale
            self.assertAlmostEqual(m["lo"], price * (1 - L.RANGE["BTC"]))
            self.assertTrue(all(p > price and d > 0 for p, _u, d in m["up"]))
            self.assertTrue(all(p < price and d < 0 for p, _u, d in m["dn"]))
            self.assertLessEqual(len(m["up"]), 3)
            if m["imb"] is not None:
                self.assertTrue(-1 <= m["imb"] <= 1)
        self.assertIsNone(L.window_map(rows[:2], "BTC", 24, 1))

    def test_imbalance(self):
        lv = [(105.0, 300.0, 1), (95.0, 100.0, -1), (130.0, 999.0, 1)]   # the last is outside the range
        self.assertAlmostEqual(L.imbalance(lv, 100.0, 0.08), (300 - 100) / 400)
        self.assertIsNone(L.imbalance([], 100.0, 0.08))

    def test_maps_and_stored(self):
        con = sqlite3.connect(":memory:")
        con.executescript(C.SCHEMA)   # the kv table
        L.ensure(con)
        for coin, seed in (("BTC", 1), ("SOL", 2)):
            rows = walk(300, seed=seed, start=50000.0 if coin == "BTC" else 150.0)
            L.put_oi(con, coin, [(r[0], r[1], r[2]) for r in rows])
            L.put_k(con, coin, [(r[0], *r[3:]) for r in rows])
        mp = L.maps(con, NOW)
        self.assertEqual(set(mp["coins"]), {"BTC", "SOL"})
        self.assertEqual(set(mp["coins"]["BTC"]["win"]), {"24h", "7d", "30d"})
        self.assertLess(len(json.dumps(mp)), 200_000)


class ArchiveTest(unittest.TestCase):
    METRICS = ("create_time,symbol,sum_open_interest,sum_open_interest_value,count_toptrader_long_short_ratio,"
               "sum_toptrader_long_short_ratio,count_long_short_ratio,sum_taker_long_short_vol_ratio\n"
               "2026-12-15 00:00:00,BTCUSDT,90000,4500000000,1.5,1.4,1.8,0.9\n"
               "2026-12-15 00:05:00,BTCUSDT,90010,4501000000,1.5,1.4,1.8,0.9\n"
               "2026-12-15 01:00:00,BTCUSDT,91000,4600000000,1.5,1.4,1.7,0.9\n")

    def test_parse_metrics_keeps_the_hours(self):
        pts = L.parse_metrics(zipped("BTCUSDT-metrics-2026-12-15.csv", self.METRICS))
        t0 = calendar.timegm((2026, 12, 15, 0, 0, 0))
        self.assertEqual(pts, [(t0, 4.5e9, 1.8), (t0 + H, 4.6e9, 1.7)])

    def test_parse_klines_header_and_microseconds(self):
        t0 = calendar.timegm((2026, 11, 1, 0, 0, 0))
        text = ("open_time,open,high,low,close,volume,close_time\n"
                f"{t0 * 1000},50000,50500,49800,50200,10,{t0 * 1000 + 3599999}\n"
                f"{(t0 + H) * 1000000},50200,50300,50100,50150,9,0\n")
        self.assertEqual(L.parse_klines(zipped("k.csv", text)),
                         [(t0, 50000.0, 50500.0, 49800.0, 50200.0), (t0 + H, 50200.0, 50300.0, 50100.0, 50150.0)])

    def test_wanted(self):
        w = L.wanted(NOW, back_d=60)
        names = [x[0] for x in w]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("m:BTCUSDT:2026-12-16", names)
        self.assertNotIn("m:BTCUSDT:2026-12-17", names)            # today is not finished
        self.assertIn("k:SOLUSDT:2026-12-16", names)               # daily klines of this month
        self.assertIn("k:SOLUSDT:2026-11-02", names)               # ... and of the last (its monthly file may be late)
        self.assertNotIn("k:SOLUSDT:2026-10-30", names)
        self.assertIn("km:BTCUSDT:2026-11", names)
        self.assertIn("km:BTCUSDT:2026-10", names)
        self.assertNotIn("km:BTCUSDT:2026-12", names)              # the running month has no monthly file
        self.assertLess(names.index("m:BTCUSDT:2026-12-16"), names.index("m:BTCUSDT:2026-11-20"))  # newest first
        self.assertTrue(all(u.startswith(L.ARCH) and u.endswith(".zip") for _n, u, _k, _c in w))

    def test_backfill(self):
        con = sqlite3.connect(":memory:")
        L.ensure(con)
        asked = []

        def get(url):
            asked.append(url)
            if "metrics-2026-12-16" in url or "metrics-2026-11-01" in url:
                raise urllib.error.HTTPError(url, 404, "nf", {}, None)
            if "metrics" in url:
                ds = url.rsplit("metrics-", 1)[1][:10]
                return zipped("m.csv", self.METRICS.replace("2026-12-15", ds))
            raise OSError("timeout")

        r = L.backfill(con, NOW, get=get, max_files=500)
        self.assertGreater(r["files"], 0)
        st = dict(con.execute("SELECT name, ok FROM lk_files"))
        self.assertEqual(st.get("m:BTCUSDT:2026-11-01"), 0)       # an old missing file is never asked again
        self.assertNotIn("m:BTCUSDT:2026-12-16", st)               # a recent one is tried again later
        self.assertNotIn("k:BTCUSDT:2026-12-16", st)               # a timeout is tried again
        self.assertEqual(st.get("m:BTCUSDT:2026-12-15"), 1)
        n = len(asked)
        L.backfill(con, NOW, get=get, max_files=5)
        self.assertEqual(len(asked) - n, 5)
        self.assertFalse(any("metrics-2026-12-15" in u for u in asked[n:]))
        oi = con.execute("SELECT COUNT(*) FROM lk_h WHERE sym = 'BTC' AND oi IS NOT NULL").fetchone()[0]
        self.assertGreater(oi, 100)

    def test_live_keeps_finished_candles(self):
        con = sqlite3.connect(":memory:")
        h0 = NOW // H * H

        def get(url):
            if "openInterestHist" in url:
                return [{"timestamp": (h0 - k * H) * 1000, "sumOpenInterestValue": str(5e9 + k)} for k in range(3)]
            if "globalLongShortAccountRatio" in url:
                return [{"timestamp": (h0 - k * H) * 1000, "longShortRatio": "1.5"} for k in range(3)]
            if "SOLUSDT" in url:
                raise OSError("451")
            return [[(h0 - k * H) * 1000, "1", "2", "0.5", "1.5", "0", 0] for k in range(3)]

        errs = L.live(con, NOW, get=get)
        self.assertEqual(len(errs), 1)
        self.assertTrue(errs[0].startswith("SOL"))
        hours = [r[0] for r in L.load(con, "BTC")]
        self.assertEqual(hours, [h0 - 2 * H, h0 - H])               # the running hour's candle is left out
        self.assertEqual(L.load(con, "BTC")[-1][1:3], (5e9 + 1, 1.5))


class HistoryTest(unittest.TestCase):
    def test_samples_and_test(self):
        rows = walk(L.TEST_WINDOW_H + 600, seed=3)
        ss = L.samples(rows, "BTC")
        self.assertTrue(ss)
        self.assertTrue(all(s["t"] % (L.TEST_STEP_H * H) == 0 for s in ss))
        for s in ss:
            if s["p_big"] is not None:
                self.assertTrue(0 <= s["p_big"] <= 1)
            self.assertIn(s["hit"], (1, -1, 0, None))
        r = L.test(rows, "BTC", b=60)
        self.assertGreaterEqual(r["n"], L.TEST_MIN)
        for k in ("share", "expected", "diff", "lo", "hi", "h1", "h2"):
            self.assertIn(k, r)
        self.assertLessEqual(r["lo"], r["diff"])
        self.assertGreaterEqual(r["hi"], r["diff"])
        self.assertIsInstance(r["robust"], bool)
        self.assertIn("rho", r["imb_f24"])
        self.assertTrue(all(d % D == 0 for d, _v in r["daily_imb"]))

    def test_gap_skips_samples(self):
        rows = walk(L.TEST_WINDOW_H + 100, seed=4)
        cut = len(rows) - 50
        gapped = rows[:cut - 10] + rows[cut:]
        a, b = L.samples(rows, "BTC"), L.samples(gapped, "BTC")
        self.assertLess(len(b), len(a))
        times = {s["t"] for s in b}
        gap0, gap1 = rows[cut - 10][0], rows[cut][0]
        self.assertFalse(any(t - L.TEST_WINDOW_H * H < gap1 and t > gap0 for t in times))

    def test_few(self):
        r = L.test(walk(L.TEST_WINDOW_H + 20), "BTC", b=10)
        self.assertNotIn("share", r)
        self.assertFalse(r["robust"])

    def test_sources(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        con = C.connect(os.path.join(tmp, "m.db"))
        L.ensure(con)
        rows = walk(400, seed=5)
        L.put_oi(con, "BTC", [(r[0], r[1], r[2]) for r in rows])
        L.put_k(con, "BTC", [(r[0], *r[3:]) for r in rows])
        with mock.patch.object(C, "_json", side_effect=OSError("blocked")), \
                mock.patch.object(C, "_get", side_effect=OSError("blocked")):
            out = L.src_likv(NOW, con)
        self.assertEqual(set(out["coins"]), {"BTC"})
        self.assertEqual(len(out["errs"]), 2)
        self.assertEqual(out["backfill"]["files"], 0)
        self.assertEqual(L.stored_map(con)["coins"]["BTC"]["price"], rows[-1][6])
        t = L.src_likv_test(NOW, con)
        self.assertEqual(t["hours"], {"BTC": 400, "SOL": 0})
        empty = C.connect(os.path.join(tmp, "e.db"))
        with mock.patch.object(C, "_json", side_effect=OSError("blocked")), \
                mock.patch.object(C, "_get", side_effect=OSError("blocked")):
            with self.assertRaises(ValueError):
                L.src_likv(NOW, empty)


# ---------- money supply ---------------------------------------------------------------------------------------------

H6 = ('"Series Description","M1; Not seasonally adjusted","M2; Seasonally adjusted"\n'
      '"Unit:","Currency:_Mil","Currency:_Bil"\n'
      '"Multiplier:","1000000","1000000000"\n'
      '"Currency:","USD","USD"\n'
      '"Unique Identifier: ","H6/H6/M1.N","H6/H6/M2.M"\n'
      '"Time Period","M1.N","M2.M"\n'
      '2026-09,18000.1,23400.5\n2026-10,18100.2,23533.0\n2026-11,ND,ND\n')
ECB = ("KEY,FREQ,REF_AREA,TIME_PERIOD,OBS_VALUE\n"
       "BSI.M.U2.Y.V.M30.X.1.U2.2300.Z01.E,M,U2,2026-09,17700000.5\n"
       "BSI.M.U2.Y.V.M30.X.1.U2.2300.Z01.E,M,U2,2026-10,17760000\n")
FRED = "observation_date,M2SL\n2026-09-01,23400.5\n2026-10-01,23533\n"


def months(n, start=(2014, 1)):
    y, m = start
    out = []
    for _i in range(n):
        out.append(calendar.timegm((y, m, 1, 0, 0, 0)))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


class MoneyTest(unittest.TestCase):
    def test_parsers(self):
        m9, m10 = calendar.timegm((2026, 9, 1, 0, 0, 0)), calendar.timegm((2026, 10, 1, 0, 0, 0))
        self.assertEqual(N.parse_h6(H6), [(m9, 23400.5e9), (m10, 23533.0e9)])
        self.assertEqual(N.parse_ecb(ECB), [(m9, 17700000.5e6), (m10, 17760000e6)])
        self.assertEqual(N.parse_fred(FRED), [(m9, 23400.5e9), (m10, 23533e9)])
        with self.assertRaises(ValueError):
            N.parse_h6("nothing here\n")

    def test_btc_months_pages_and_drops_the_running_month(self):
        calls = []

        def get(url):
            start = int(url.rsplit("start=", 1)[1])
            calls.append(start)
            days = [start + k * D for k in range(1000) if start + k * D < NOW]
            return {"data": {"ohlc": [{"timestamp": str(t), "close": str(100 + (t - N.BTC_FROM) / D)} for t in days]}}

        bt = N.btc_months(get, NOW)
        self.assertGreaterEqual(len(calls), 5)
        last = max(bt)
        self.assertEqual(last, calendar.timegm((2026, 11, 1, 0, 0, 0)))
        nov30 = calendar.timegm((2026, 11, 30, 0, 0, 0))
        self.assertAlmostEqual(bt[last], 100 + (nov30 - N.BTC_FROM) / D)

    def test_lag_found(self):
        """Bitcoin's return copies the money supply's change one month later: lag 1 is the reliable one."""
        rnd = random.Random(11)
        ms = months(150)
        money, btc = {}, {}
        v, p = 1e13, 1000.0
        ch = {}
        for i, m in enumerate(ms):
            c = rnd.gauss(0.005, 0.01)
            v *= math.exp(c)
            money[m] = v
            ch[m] = c
            if i:
                p *= math.exp(10 * ch[ms[i - 1]] + rnd.gauss(0, 0.01))
            btc[m] = p
        st = N.lag_stats(money, btc, b=200)
        self.assertEqual(set(st), {"0", "1", "2", "3"})
        self.assertTrue(st["1"]["robust"])
        self.assertGreater(st["1"]["rho"], 0.8)
        self.assertGreaterEqual(st["1"]["n"], N.MIN_MONTHS)
        self.assertEqual(st["1"]["first"], calendar.timegm((2015, 1, 1, 0, 0, 0)))
        self.assertFalse(st["0"]["robust"] and st["0"]["rho"] > 0.8)
        row = {"m2": sorted(money.items()), "test": {"m2": st}}
        v = N.view(row)
        self.assertEqual(v["m2"]["best"], 1)
        self.assertEqual(v["m2"]["last"], ms[-1])
        self.assertIsNotNone(v["m2"]["yoy"])
        self.assertNotIn("m3", v)
        self.assertIsNone(N.view(None))

    def test_short_series_says_nothing(self):
        ms = months(20, start=(2025, 1))
        st = N.lag_stats({m: 1e13 + i for i, m in enumerate(ms)}, {m: 100.0 + i for i, m in enumerate(ms)}, b=10)
        self.assertTrue(all(x["rho"] is None and not x["robust"] for x in st.values()))

    def test_src_novac(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        con = C.connect(os.path.join(tmp, "m.db"))

        def text(url):
            if "federalreserve" in url:
                raise OSError("timeout")
            return FRED if "fred" in url else ECB

        def js(url):
            start = int(url.rsplit("start=", 1)[1])
            days = [start + k * D for k in range(1000) if start + k * D < NOW]
            return {"data": {"ohlc": [{"timestamp": str(t), "close": "100"} for t in days]}}

        chart = {"market_cap_chart": {"market_cap": [[(NOW - k * D) * 1000, 3e12 + k] for k in range(5)]}}
        with mock.patch.object(C, "cg", return_value=chart) as cg:
            out = N.src_novac(NOW, con, get_text=text, get_json=js)
            self.assertEqual(out["m2_src"], "fred")
            self.assertTrue(out["errs"][0].startswith("M2 Fed"))
            self.assertEqual(len(out["m3"]), 2)
            self.assertEqual(out["mcap"], 4)                       # today is not a finished day
            again = N.src_novac(NOW + D, con, get_text=text, get_json=js)
            self.assertEqual(again["mcap"], "kasnije")              # at most once a week
            self.assertEqual(cg.call_count, 1)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM kor_d WHERE key = 'mcap_lvl'").fetchone()[0], 4)
        self.assertIsNone(N.src_novac(NOW, None, get_text=text, get_json=js)["mcap"])
        with self.assertRaises(ValueError):
            N.src_novac(NOW, None, get_text=lambda u: (_ for _ in ()).throw(OSError("down")), get_json=js)


class CorrelationTest(unittest.TestCase):
    def test_m2_inf(self):
        ms = months(14, start=(2025, 9))
        money = {m: 2e13 * (1 + 0.004 * i) for i, m in enumerate(ms)}
        inf = {}
        for i, m in enumerate(ms):
            for k in range(20):
                inf[m + k * D] = (i % 3) - 1.0
        few = K.m2_inf({d: v for d, v in inf.items() if d < ms[6]}, money)
        self.assertIsNone(few["rho"])
        self.assertLess(few["n"], K.M2_INF_MIN)
        full = K.m2_inf(inf, money)
        self.assertGreaterEqual(full["n"], K.M2_INF_MIN)
        sparse = K.m2_inf({d: v for d, v in inf.items() if (d - ms[0]) // D % 30 < 5}, money)
        self.assertEqual(sparse["n"], 0)                          # months with too few days of mood do not count

    def test_load_liq(self):
        con = C.connect(":memory:")
        self.assertEqual(K.load_liq(con), {})
        data = {"tests": {"BTC": {"daily_imb": [[NOW // D * D - D, 0.25], [NOW // D * D, None]]}}}
        con.execute("INSERT INTO snap VALUES ('likv_test', ?, 1, ?, NULL)", (NOW, json.dumps(data)))
        self.assertEqual(K.load_liq(con), {NOW // D * D - D: 0.25})


# ---------- the page ---------------------------------------------------------------------------------------------------

class PageTest(unittest.TestCase):
    def setUp(self):
        con = sqlite3.connect(":memory:")
        con.executescript(C.SCHEMA)
        L.ensure(con)
        rows = walk(800, seed=9)
        L.put_oi(con, "BTC", [(r[0], r[1], r[2]) for r in rows])
        L.put_k(con, "BTC", [(r[0], *r[3:]) for r in rows])
        self.map = L.maps(con, NOW)
        self.test = {"tests": {"BTC": L.test(rows, "BTC", b=40), "SOL": {"n": 12, "robust": False}}}

    def test_empty(self):
        for lang in ("en", "hr"):
            self.assertEqual(ML.likv_html(lang, {}), "")
            self.assertEqual(ML.money_tabs(lang, {}), [])
            self.assertEqual(ML.money_lines(lang, {}), [])

    def test_heat_map_section(self):
        M = {"likv": self.map, "likv_test": self.test,
             "kitovi": {"coins": {"BTC": {"cl_long": {"px": 45000, "dist": -0.08, "n": 4},
                                          "cl_short": {"px": 56000, "dist": 0.1, "n": 2}}}}}
        for lang in ("en", "hr"):
            h = ML.likv_html(lang, M)
            self.assertIn("id=lkv-c", h)
            self.assertIn("id=g-likv", h)
            self.assertEqual(h.count("<div class=lks"), 3)          # BTC only: three periods
            self.assertEqual(h.count(" hidden>"), 2)                  # only the default view shows
            self.assertIn("data-k='BTC|7d'>", h)
            self.assertIn("Hyperliquid", h)
            self.assertNotIn("data-c=SOL", h)
            raw = h.split("<script type=application/json id=lkv-d>", 1)[1].split("</script>", 1)[0]
            cfg = json.loads(raw)
            self.assertEqual(cfg["k"], "BTC|7d")
            self.assertEqual(set(cfg["d"]), {"BTC|24h", "BTC|7d", "BTC|30d"})
            past = ML.past_lines(lang, M)
            self.assertEqual(len(past), 2)
            self.assertIn("n = ", past[0])
            self.assertIn(str(L.TEST_MIN), past[1])

    def test_words_match_the_colours(self):
        """25.12.: the text said "the brighter a band" while the map and its legend go darker for more."""
        import re
        ramp = json.loads(re.search(r"RAMP=(\[\[.*?\]\])", ML.JS).group(1))
        light = [sum(c) for c in ramp]
        self.assertEqual(light, sorted(light, reverse=True))     # more = darker
        for lang, says in (("en", "The darker a band, the more positions"),
                           ("hr", "Što je pojas tamniji, procjena tamo stavlja više pozicija")):
            self.assertIn(says, ML.TX[lang]["intro"])

    def test_money(self):
        ms = months(150)
        row = {"m2": [(m, 1e13 * (1.004 ** i)) for i, m in enumerate(ms)],
               "m3": [(m, 1.2e13 * (1.003 ** i)) for i, m in enumerate(ms)],
               "test": {"m2": {str(k): {"n": 140, "rho": 0.05, "robust": False, "first": ms[12]} for k in range(4)},
                        "m3": {str(k): {"n": 140, "rho": 0.4 if k == 2 else 0.01, "robust": k == 2,
                                        "first": ms[12]} for k in range(4)}}}
        M = {"novac": row}
        for lang in ("en", "hr"):
            tabs = ML.money_tabs(lang, M)
            self.assertEqual([t["key"] for t in tabs], ["m2", "m3"])
            self.assertEqual(len(tabs[0]["series"][0]["data"]), ML.SHOW_MONTHS)
            self.assertTrue(all(m >= N.TEST_FROM for m, _v in tabs[0]["series"][0]["data"]))
            lines = ML.money_lines(lang, M, {"m2_inf": {"n": 4, "rho": None}})
            self.assertEqual(len(lines), 3)
            self.assertIn("140", lines[0])
            self.assertNotEqual(lines[0], lines[1])                   # m3 has a reliable lag, m2 not
            self.assertIn(str(K.M2_INF_MIN), lines[2])


if __name__ == "__main__":
    unittest.main()
