"""Macro situation (makrosit/, ui/makrosit.py), offline: every source parsed from fixture JSON / CSV (tests/fixtures/makro,
real answers trimmed on 4.12.2026; Binance and Bybit are blocked from the sandbox, their answers below are written by
hand from the public API documentation), a failing source, the CoinGecko fallback, liquidation paging, the schedule,
stale data, the interpretation (low / normal / high, EN and HR), the page with and without data, no thresholds or
formulas on the page, the indexing switch, and (when node + Playwright are there) 372 / 1280 px without overflow."""
import calendar
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C  # noqa: E402
from makrosit import tumac as T  # noqa: E402
from ui import makrosit as U  # noqa: E402

FX = os.path.join(ROOT, "tests", "fixtures", "makro")
NOW = 1796370815   # 2026-12-04 07:53 UTC, when the fixtures were read
H, D = 3600, 86400

# hand-written from the API docs (shape only; the sandbox cannot reach these hosts)
BINANCE = {
    "premiumIndex": [{"symbol": "BTCUSDT", "markPrice": "51034.10", "indexPrice": "51040.00",
                      "lastFundingRate": "0.00003300", "nextFundingTime": 1796371200000, "time": 1796370815000},
                     {"symbol": "ETHUSDT", "markPrice": "1700.1", "lastFundingRate": "-0.00002000"},
                     {"symbol": "SOLUSDT", "markPrice": "67.20", "lastFundingRate": "0.00010000"},
                     {"symbol": "XRPUSDT", "markPrice": "0.5", "lastFundingRate": "0.0001"}],
    "openInterestHist?symbol=BTCUSDT": [{"symbol": "BTCUSDT", "sumOpenInterest": "120000",
                                         "sumOpenInterestValue": str(6.1e9 + i * 1e7),
                                         "timestamp": (NOW - (30 - i) * D) * 1000} for i in range(30)],
    "openInterestHist?symbol=SOLUSDT": [{"symbol": "SOLUSDT", "sumOpenInterestValue": "687535460.31",
                                         "timestamp": (NOW - D) * 1000}],
    "globalLongShortAccountRatio": [{"symbol": "BTCUSDT", "longShortRatio": str(1.5 + i / 100), "longAccount": "0.6",
                                     "shortAccount": "0.4", "timestamp": (NOW - (30 - i) * D) * 1000}
                                    for i in range(30)],
    "fundingRate?symbol=": [{"symbol": "BTCUSDT", "fundingRate": str(0.00005 + (i % 9) * 0.00001),
                             "fundingTime": (NOW - (90 - i) * 8 * H) * 1000} for i in range(90)],
}


def hl_funding_history(body):
    """Hyperliquid fundingHistory (hourly; the real shape, values made up)."""
    start = int(body["startTime"]) // 1000
    return [{"coin": body["coin"], "fundingRate": str(0.0000125 + (i % 5) * 0.000002), "premium": "0",
             "time": (start + i * H) * 1000} for i in range(0, (NOW - start) // H, 1)][-500:]


BYBIT = {c: {"retCode": 0, "retMsg": "OK", "result": {"category": "linear", "list": [
    {"symbol": f"{c}USDT", "fundingRate": "0.0000189" if c == "BTC" else "0.0001", "openInterest": "1",
     "openInterestValue": "1947937383.88" if c == "BTC" else "183697407.47", "markPrice": "1"}]}} for c in ("BTC", "SOL")}


def fx(name):
    with open(os.path.join(FX, name), "rb") as f:
        return f.read()


class Net:
    """collect._get replacement: URL -> fixture bytes; `down` hosts raise, every URL is recorded."""

    def __init__(self, down=(), liq_pages=None):
        self.down, self.seen, self.liq_pages = set(down), [], liq_pages

    def __call__(self, url, body=None, headers=None, timeout=10):
        self.seen.append(url)
        for host, code in (("fapi.binance.com", 451), ("api.bybit.com", 403), ("hyperliquid", 500), ("okx.com", 503),
                           ("fred.stlouisfed", 500), ("deribit", 500), ("llama.fi", 500), ("coinbase", 500)):
            if host in url and host in self.down:
                raise urllib.error.HTTPError(url, code, "blocked", {}, None)
        if "fapi.binance.com" in url:
            if url.endswith("/fapi/v1/premiumIndex"):
                return json.dumps(BINANCE["premiumIndex"]).encode()
            for k, v in BINANCE.items():
                if k in url and k != "premiumIndex":
                    return json.dumps(v).encode()
        if "api.bybit.com" in url:
            return json.dumps(BYBIT["BTC" if "BTCUSDT" in url else "SOL"]).encode()
        if "okx.com" in url:
            if "liquidation-orders" in url:
                if self.liq_pages is not None:
                    fam = "BTC-USDT" if "BTC-USDT" in url else "SOL-USDT"
                    return json.dumps(self.liq_pages(fam, url)).encode()
                return fx("okx_liq.json" if "BTC-USDT" in url else "okx_liq_sol.json")
            for part, name in (("funding-rate-history?instId=BTC", "okx_fh_btc.json"),
                               ("funding-rate-history?instId=SOL", "okx_fh_sol.json"),
                               ("funding-rate?instId=BTC", "okx_fr_btc.json"),
                               ("funding-rate?instId=SOL", "okx_fr_sol.json"),
                               ("open-interest-volume?ccy=BTC", "okx_oiv_btc.json"),
                               ("open-interest-volume?ccy=SOL", "okx_oiv_sol.json"),
                               ("long-short-account-ratio", "okx_ls.json")):
                if part in url:
                    return fx(name)
        if "hyperliquid" in url:
            if body and body.get("type") == "fundingHistory":
                return json.dumps(hl_funding_history(body)).encode()
            return fx("hyperliquid.json")
        if "coinbase.com" in url:
            return fx("cb_min.json" if "granularity=60" in url else "cb_candles.json" if "candles" in url else "cb.json")
        if "binance.vision" in url:
            return fx("bn_min.json" if "interval=1m" in url else "bn_klines.json" if "klines" in url else "bnspot.json")
        if "fredgraph" in url:
            sid = re.search(r"id=([A-Z0-9]+)", url).group(1)
            return fx(f"fred_{sid}.csv")
        if "stablecoincharts/all" in url:
            return fx("stable_all.json")
        if "stablecoincharts/Solana" in url:
            return fx("stable_sol.json")
        if "get_volatility_index_data" in url:
            return fx("dvol.json")
        if "get_book_summary_by_currency" in url:
            return fx("deribit_options.json")
        raise AssertionError(f"neočekivan URL {url}")


def _cg(path):
    return json.loads(fx("cg_derivatives.json" if path == "/derivatives" else "cg_global.json"))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "makro_sit.db")
        self.mdb = os.path.join(self.tmp, "market.db")
        self._get, self._cgf = C._get, C.cg
        self.cg_calls = []
        C.cg = lambda p: (self.cg_calls.append(p), _cg(p))[1]
        self.env = {k: os.environ.get(k) for k in ("MAKRO_INDEX",)}
        os.environ.pop("MAKRO_INDEX", None)

    def tearDown(self):
        C._get, C.cg = self._get, self._cgf
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def collect(self, net=None, now=NOW, only=None, night=True):
        C._get = net or Net()
        con = C.connect(self.db)
        try:
            return C.tick(con, now=now, night=night, only=only, log=None)
        finally:
            con.close()

    def market(self, values=(20, 22, 25, 30, 18)):
        from market import store as mstore
        con = mstore.connect(self.mdb)
        day = NOW // D * D
        for i, v in enumerate(reversed(values)):
            lab = "Extreme Fear" if v <= 25 else "Fear" if v < 45 else "Neutral" if v < 55 else "Greed"
            con.execute("INSERT INTO fng VALUES (?,?,?,?,?)", (day - i * D, v, lab, day - i * D, NOW))
        con.commit()
        con.close()


class TestSources(Base):
    def test_all_sources_parse(self):
        res = self.collect()
        for src in C.SOURCES:
            self.assertEqual(res.get(src), "ok", (src, res))
        self.assertNotIn("cg_deriv", res)            # Binance and Bybit worked: no CoinGecko fallback call
        self.assertEqual(self.cg_calls, ["/global"])
        con = C.connect(self.db)
        _ts, bn = C.latest(con, "binance")
        self.assertAlmostEqual(bn["funding"]["BTC"], 0.000033)
        self.assertAlmostEqual(bn["funding"]["ETH"], -0.00002)                # one premiumIndex call for every coin
        self.assertTrue(bn["oi"]["BTC"])
        _ts, okx = C.latest(con, "okx")
        self.assertAlmostEqual(okx["funding"]["BTC"], 0.0000553786733857)
        self.assertGreater(len(okx["ls"]), 25)
        _ts, hl = C.latest(con, "hyperliquid")
        self.assertIn("WIF", hl)
        self.assertAlmostEqual(hl["BTC"]["funding_h"], 0.0000125)
        _ts, fr = C.latest(con, "fred")
        self.assertEqual(set(fr), set(C.FRED))
        self.assertTrue(all(isinstance(v, float) for _t, v in fr["DTWEXBGS"]))   # empty FRED cells skipped
        _ts, de = C.latest(con, "deribit")
        self.assertGreater(de["putcall"], 0)
        _ts, cb = C.latest(con, "coinbase")
        self.assertLess(abs(cb["premium"]), 0.01)
        _ts, bf = C.latest(con, "povijest")                                  # the one-off backfill
        self.assertGreater(len(bf["cbp"]), 20)
        self.assertGreater(len(bf["bn_fund"]["BTC"]), 25)
        self.assertEqual(len(bf["bn_oi"]["BTC"]), 30)
        self.assertGreater(len(bf["hl_fund"]["WIF"]), 15)
        self.assertEqual(set(bf["hl_fund"]), set(C.MAJORS + C.MEMES))
        con.close()

    def test_failing_source_and_fallback(self):
        res = self.collect(Net(down={"fapi.binance.com", "api.bybit.com", "hyperliquid"}))
        self.assertTrue(res["binance"].startswith("HTTPError 451"))
        self.assertTrue(res["bybit"].startswith("HTTPError 403"))
        self.assertTrue(res["hyperliquid"].startswith("HTTPError"))
        self.assertEqual(res["okx"], "ok")
        self.assertEqual(res["cg_deriv"], "ok")
        self.assertEqual(self.cg_calls.count("/derivatives"), 1)
        con = C.connect(self.db)
        _ts, cgd = C.latest(con, "cg_deriv")
        self.assertAlmostEqual(cgd["binance"]["BTC"]["funding"], 0.00004591)   # CoinGecko gives percent
        self.assertIn("bybit", cgd)
        con.close()
        M = T.snapshot(NOW + 60, self.db, self.mdb)
        self.assertIn("binance", M["funding"]["BTC"])                        # the fallback fills Binance
        self.assertNotIn("hyperliquid", M["funding"]["BTC"])
        self.assertNotIn("memes", M)
        # the next hourly pass: at most one fallback call an hour
        self.collect(Net(down={"fapi.binance.com", "api.bybit.com"}), now=NOW + 1200, only=["binance", "bybit"])
        self.assertEqual(self.cg_calls.count("/derivatives"), 1)

    def test_parsers(self):
        self.assertEqual(C.parse_fred("observation_date,X\n2026-11-26,\n2026-11-27,123.9\n2026-11-28,.\n"),
                         [(calendar.timegm(time.strptime("2026-11-27", "%Y-%m-%d")), 123.9)])
        self.assertEqual(C.parse_putcall([{"instrument_name": "BTC-X-1-P", "open_interest": 30},
                                          {"instrument_name": "BTC-X-1-C", "open_interest": 60}]), 0.5)
        ev = C.liq_events(json.loads(fx("okx_liq.json"))["data"])
        self.assertEqual(len(ev), 30)
        self.assertTrue(all(side in ("long", "short") and usd > 0 for _t, side, usd in ev))
        sz = float(json.loads(fx("okx_liq.json"))["data"][0]["details"][0]["sz"])
        px = float(json.loads(fx("okx_liq.json"))["data"][0]["details"][0]["bkPx"])
        self.assertAlmostEqual(ev[0][2], sz * 0.01 * px)                      # contracts x 0.01 BTC x price
        g = C.parse_cg_global(json.loads(fx("cg_global.json")))
        self.assertTrue(40 < g["btc_dom"] < 70)
        p = C.minute_premium(json.loads(fx("cb_min.json")), json.loads(fx("bn_min.json")))
        self.assertIsNotNone(p)
        self.assertIsNone(C.minute_premium([], []))
        hl = C.parse_hyperliquid(json.loads(fx("hyperliquid.json")))
        self.assertAlmostEqual(hl["WIF"]["oi_usd"], 14676722.0 * 0.13767, places=0)

    def test_fred_parse_variants(self):
        day = calendar.timegm(time.strptime("2026-11-27", "%Y-%m-%d"))
        for text in ("observation_date,DGS10\n2026-11-27,4.12\n2026-11-28,.\n",
                     "\ufeffDATE,DGS10\r\n2026-11-27,4.12\r\n2026-11-28,\r\n",
                     '"observation_date","DGS10"\n"2026-11-27","4.12"\n"2026-11-28","#N/A"\n',
                     "Title: 10-Year\nSeries ID: DGS10\n\nDATE        VALUE\n2026-11-27   4.12\n2026-11-28   .\n"):
            self.assertEqual(C.parse_fred(text), [(day, 4.12)], text)
        with self.assertRaises(ValueError):
            C.parse_fred("<!DOCTYPE html><html>blocked</html>")
        self.assertEqual(C.parse_fred(""), [])

    def test_fred_fallback_and_error_text(self):
        class FredNet(Net):
            def __init__(self, csv_bad, txt_bad):
                super().__init__()
                self.csv_bad, self.txt_bad = csv_bad, txt_bad

            def __call__(self, url, body=None, headers=None, timeout=10):
                self.seen.append(url)
                if "fredgraph" in url and self.csv_bad:
                    return b"<html>Access denied</html>"
                if "/data/" in url:
                    if self.txt_bad:
                        raise urllib.error.HTTPError(url, 403, "x", {}, None)
                    sid = re.search(r"/data/([A-Z0-9]+)\.txt", url).group(1)
                    return fx(f"fred_{sid}.csv")
                return super().__call__(url, body, headers, timeout)
        C._get = FredNet(True, False)
        out = C.src_fred(NOW)                                   # CSV refused: the plain-text copy instead
        self.assertTrue(out["DGS10"])
        C._get = FredNet(True, True)
        with self.assertRaises(ValueError) as e:
            C.src_fred(NOW)
        self.assertIn("DGS10", str(e.exception))
        self.assertIn("HTML", str(e.exception))
        self.assertIn("HTTPError 403", str(e.exception))
        res = self.collect(FredNet(True, True), only=["fred"])
        self.assertTrue(res["fred"].startswith("ValueError: DGS10"), res)   # the log says why, not only the type

    def test_backfill_runs_once(self):
        net = Net()
        self.collect(net)
        n1 = sum(1 for u in net.seen if "fundingRate?symbol" in u)
        self.assertEqual(n1, 3)                                  # BTC, ETH, SOL once
        hl_hist = sum(1 for u in net.seen if "hyperliquid" in u)
        self.assertEqual(hl_hist, 1 + len(C.MAJORS + C.MEMES) + 0)   # metaAndAssetCtxs + one history per coin
        net2 = Net()
        for i in range(1, 4):                                    # later hourly passes: no backfill again
            self.collect(net2, now=NOW + i * H)
        self.assertEqual(sum(1 for u in net2.seen if "fundingRate?symbol" in u), 0)
        self.assertEqual(sum(1 for u in net2.seen if "granularity=86400" in u), 0)
        self.assertTrue(all("limit=2" in u for u in net2.seen if "openInterestHist" in u))
        # a failed backfill is retried, but not every hour
        os.remove(self.db)
        down = Net(down={"fapi.binance.com", "hyperliquid", "coinbase"})
        res = self.collect(down)
        self.assertNotEqual(res["povijest"], "ok")
        con = C.connect(self.db)
        self.assertFalse(C.due(con, "povijest", NOW + H))
        self.assertTrue(C.due(con, "povijest", NOW + C.BACKFILL_RETRY))
        con.close()

    def test_liquidation_paging(self):
        calls = {"n": 0}
        base = NOW * 1000

        def pages(fam, url):
            calls["n"] += 1
            after = re.search(r"after=(\d+)", url)
            top = int(after.group(1)) - 1 if after else base
            det = [{"bkPx": "50000", "sz": "10", "posSide": "long", "side": "sell", "ts": str(top - i * 60000)}
                   for i in range(100)] if fam == "BTC-USDT" else []
            return {"code": "0", "data": [{"instFamily": fam, "instId": fam + "-SWAP", "details": det}] if det else []}
        r = self.collect(Net(liq_pages=pages), only=["okx_liq"])
        self.assertEqual(r["okx_liq"], "ok")
        con = C.connect(self.db)
        n1 = con.execute("SELECT SUM(n) FROM liq_h").fetchone()[0]
        self.assertEqual(n1, 60)   # first run: only the last hour (1 event a minute)
        con.close()
        r = self.collect(Net(liq_pages=pages), now=NOW + 60, only=["okx_liq"])   # the same events again: not counted
        con = C.connect(self.db)
        self.assertEqual(con.execute("SELECT SUM(n) FROM liq_h").fetchone()[0], 60)
        s = C.liq_sums(con, NOW)
        self.assertAlmostEqual(s["h24"]["long"], 60 * 10 * 0.01 * 50000)
        self.assertEqual(s["h24"]["short"], 0.0)
        con.close()

    def test_schedule(self):
        con = C.connect(self.db)
        self.assertTrue(C.due(con, "fred", NOW, night=False))                 # never fetched: at once
        C._store(con, "fred", NOW, {"DGS10": []})
        self.assertFalse(C.due(con, "fred", NOW + 21 * H, night=False))       # daily: only in the night window
        self.assertTrue(C.due(con, "fred", NOW + 21 * H, night=True))
        self.assertFalse(C.due(con, "fred", NOW + 5 * H, night=True))
        C._store(con, "okx", NOW, {})
        self.assertFalse(C.due(con, "okx", NOW + 30 * 60))
        self.assertTrue(C.due(con, "okx", NOW + 55 * 60))
        C._store(con, "cg_global", NOW, {})
        self.assertFalse(C.due(con, "cg_global", NOW + 3 * H))
        con.close()

    def test_no_key_or_secret_in_rows(self):
        os.environ["LONGTAIL_CG_KEY"] = "secret-test-key"
        try:
            self.collect()
        finally:
            os.environ.pop("LONGTAIL_CG_KEY", None)
        con = sqlite3.connect(self.db)
        dump = " ".join(str(r) for r in con.execute("SELECT * FROM snap"))
        con.close()
        self.assertNotIn("secret-test-key", dump)


class TestInterpretation(unittest.TestCase):
    def M(self, **kw):
        base = {"now": NOW, "status": {}, "fng": []}
        base.update(kw)
        return base

    def hist(self, vals, step=D):
        return [(NOW - (len(vals) - i) * step, v) for i, v in enumerate(vals)]

    def test_funding_levels(self):
        hist = self.hist([0.00005 + (i % 10) * 0.00001 for i in range(90)], 8 * H)
        for cur, lv in ((0.0003, "high"), (0.00009, "normal"), (0.00001, "low"), (-0.0001, "neg")):
            texts = {}
            for lang in ("en", "hr"):
                M = self.M(funding={"BTC": {"okx": cur, "binance": cur}, "SOL": {"okx": 0.0001}},
                           funding_hist={"BTC": hist, "SOL": hist})
                c = T.card_funding(M, lang)
                self.assertEqual(c["level"], lv)
                self.assertTrue(c["now"] and c["means"] and c["what"] and c["line"])
                texts[lang] = c["now"]
            self.assertNotEqual(texts["en"], texts["hr"])
        en = T.card_funding(self.M(funding={"BTC": {"okx": 0.0003}}, funding_hist={"BTC": hist}), "en")
        self.assertIn("than on most days in the last month", en["now"])
        self.assertIn("longs pay shorts", en["line"])
        hr = T.card_funding(self.M(funding={"BTC": {"okx": 0.0003}}, funding_hist={"BTC": hist}), "hr")["now"]
        self.assertIn("nego većinu dana u zadnjih mjesec dana", hr)
        neg = T.card_funding(self.M(funding={"BTC": {"okx": -0.0001}}), "hr")
        self.assertIn("shortovi plaćaju longovima", neg["line"])
        self.assertIn("short squeeze", neg["line"])

    def test_one_reading_reads_the_value_itself(self):
        """Without history: the current value in words (sign / size), no comparison with past days, and the honest
        note that history is still being collected."""
        c = T.card_funding(self.M(funding={"BTC": {"okx": 0.0009}}, funding_hist={}), "en")
        self.assertEqual(c["level"], "high")
        self.assertIn("long squeeze", c["line"])
        self.assertNotIn("most days", c["now"])
        self.assertIn("History is still being collected", c["note"])
        c = T.card_ls(self.M(ls=self.hist([1.2, 1.3])), "hr")
        self.assertIsNone(c["level"])
        self.assertIn("gomila je nagnuta prema longu", c["line"])
        self.assertNotIn("većinu dana", c["now"])
        self.assertIn("Povijest se tek skuplja (od ", c["note"])
        c = T.card_cbp(self.M(cbp={"now": -0.001, "hist": []}), "en")
        self.assertIn("cheaper on Coinbase", c["line"])
        self.assertTrue(c["note"])
        c = T.card_dom(self.M(dom={"now": 55.0, "hist": [(NOW, 55.0)], "since": NOW}), "hr")
        self.assertIn("55,0 %", c["line"])
        self.assertIn("od 4.12.", c["note"])
        c = T.card_fred(self.M(fred={"DFF": [(NOW - D, 3.9)]}), "en", "ff")
        self.assertIsNotNone(c)                     # one reading is enough for a card
        self.assertIn("3.90%", c["line"])
        c = T.card_liq(self.M(liq={"h24": {"long": 3e6, "short": 1e6, "hours": 1}, "days": [], "since": NOW - H}),
                       "en")
        self.assertIn("rise", c["line"])
        self.assertIn("the last hour only", c["note"])
        self.assertEqual(c["charts"][0]["t"], "stack")
        # with enough history the comparison appears and the note goes
        c = T.card_ls(self.M(ls=self.hist([1.0 + (i % 7) / 10 for i in range(30)] + [3.0])), "hr")
        self.assertIn("većinu dana", c["now"])
        self.assertEqual(c["note"], "")

    def test_ranked_cards_low_normal_high(self):
        base = [1.0 + (i % 7) / 10 for i in range(30)]
        for cur, lv in ((3.0, "high"), (1.3, "normal"), (0.5, "low")):
            for lang in ("en", "hr"):
                c = T.card_ls(self.M(ls=self.hist(base + [cur])), lang)
                self.assertEqual(c["level"], lv, (cur, lang))
                c = T.card_dvol(self.M(dvol={"hist": self.hist([40 + v * 10 for v in base] + [40 + cur * 10]),
                                             "putcall": 1.2}), lang)
                self.assertEqual(c["level"], lv)
                c = T.card_oi(self.M(oi_hist={"BTC": self.hist([v * 1e9 for v in base] + [cur * 1e9])},
                                     oi_now={"BTC": {"okx": cur * 1e9}}), lang)
                self.assertEqual(c["level"], lv)

    def test_fng_stable_tradfi(self):
        for v, lv in ((12, "low"), (50, "normal"), (88, "high")):
            for lang in ("en", "hr"):
                c = T.card_fng(self.M(fng=[(NOW // D * D, v, "Fear")]), lang)
                self.assertEqual(c["level"], lv)
        for chg, lv in ((0.05, "high"), (0.0, "normal"), (-0.04, "low")):
            tot = self.hist([1e11] * 30 + [1e11 * (1 + chg)])
            for lang in ("en", "hr"):
                self.assertEqual(T.card_stable(self.M(stable={"total": tot, "solana": tot}), lang)["level"], lv)
        for chg, lv in ((0.03, "high"), (0.0, "normal"), (-0.03, "low")):
            s = self.hist([100.0] * 30 + [100 * (1 + chg)])
            for lang in ("en", "hr"):
                c = T.card_fred(self.M(fred={"DTWEXBGS": s}), lang, "dxy")
                self.assertEqual(c["level"], lv)
                self.assertTrue(c["means"])

    def test_no_history_says_so(self):
        c = T.card_ls(self.M(ls=self.hist([1.2, 1.3])), "en")
        self.assertIsNone(c["level"])
        self.assertIn("History is still being collected", c["note"])
        self.assertIsNone(T.card_dom(self.M(dom={"now": 55.0, "hist": []}), "hr")["level"])

    def test_memes_heat(self):
        coins = {k: {"f8": 0.0008, "hist": []} for k in ("BTC", "WIF", "kBONK", "POPCAT", "FARTCOIN")}
        c = T.card_fcoins(self.M(coins=coins), "en")
        self.assertEqual(c["level"], "high")
        self.assertIn("BONK", c["now"])
        self.assertEqual({r["tag"] for r in c["charts"][0]["rows"]}, {"long"})
        coins = {k: {"f8": 0.0001, "hist": []} for k in coins}
        self.assertEqual(T.card_fcoins(self.M(coins=coins), "hr")["level"], "normal")
        coins = {k: {"f8": -0.0002, "hist": []} for k in coins}
        c = T.card_fcoins(self.M(coins=coins), "hr")
        self.assertEqual(c["level"], "neg")
        self.assertIn("plaćaju shortovi", c["charts"][0]["tags"]["short"])
        self.assertIn("short squeeze", c["now"])
        # a coin far above its own past days is marked, only with that history
        hist = [(NOW - (20 - i) * D, 0.0001) for i in range(20)]
        coins = {k: {"f8": 0.0001, "hist": hist} for k in ("BTC", "SOL", "ETH")}
        coins["WIF"] = {"f8": 0.0004, "hist": hist}
        c = T.card_fcoins(self.M(coins=coins), "en")
        self.assertEqual([r["l"] for r in c["charts"][0]["rows"] if r["mark"]], ["WIF"])
        self.assertIn("own recent days: WIF", c["now"])
        mm = {k: {"oi_usd": 1e6 * (i + 1), "chg24": 0.1 - i * 0.1, "oi_prev": 1e6}
              for i, k in enumerate(("WIF", "kBONK", "POPCAT"))}
        c = T.card_memes(self.M(memes=mm), "hr")
        self.assertEqual(c["charts"][0]["rows"][0]["l"], "POPCAT")

    def test_summary_states(self):
        hist = self.hist([0.00005 + (i % 10) * 0.00001 for i in range(90)], 8 * H)
        hot = self.M(funding={"BTC": {"okx": 0.0004}}, funding_hist={"BTC": hist},
                     ls=self.hist([1.0 + (i % 7) / 10 for i in range(30)] + [3.0]),
                     fng=[(NOW // D * D, 85, "Extreme Greed")], btc={"price": 51000.0, "chg24": 0.04})
        for lang in ("en", "hr"):
            s = T.summary(hot, lang)
            self.assertEqual(s["state"], "overheated")
            self.assertTrue(2 <= len(s["reasons"]) <= 3)
        self.assertIn("higher than 24 hours ago", T.summary(hot, "en")["paragraph"])
        self.assertIn("više nego prije 24 sata", T.summary(hot, "hr")["paragraph"])
        fear = self.M(funding={"BTC": {"okx": -0.0001}}, funding_hist={"BTC": hist},
                      fng=[(NOW // D * D, 10, "Extreme Fear")], ls=self.hist([1.5] * 31))
        self.assertEqual(T.summary(fear, "en")["state"], "washed")
        calm = self.M(funding={"BTC": {"okx": 0.00009}}, funding_hist={"BTC": hist},
                      fng=[(NOW // D * D, 50, "Neutral")], ls=self.hist([1.0 + (i % 7) / 10 for i in range(31)]))
        s = T.summary(calm, "hr")
        self.assertEqual(s["state"], "calm")
        self.assertTrue(1 <= len(s["reasons"]) <= 3)      # the calm readings themselves
        self.assertIsNone(T.summary(self.M(), "en"))   # too little data: no state at all

    def test_formats(self):
        self.assertEqual(T.pct(0.000046, "en", 4), "+0.0046%")
        self.assertEqual(T.pct(0.000046, "hr", 4), "+0,0046 %")
        self.assertEqual(T.pct(-0.00001, "en", 1), "+0.0%")
        self.assertEqual(T.usd(13.6e9, "en"), "$13.6B")
        self.assertEqual(T.usd(13.6e9, "hr"), "13,6 mlrd. $")
        self.assertEqual(T.price(51034.2, "hr"), "51.034 $")
        self.assertEqual(T.hours_txt(3, "hr"), "zadnja 3 sata")
        self.assertEqual(T.hours_txt(7, "hr"), "zadnjih 7 sati")


LEAKS = ("MEME_HOT", "ABS_FUND", "HL_BASE", "LV =", "percentile", "threshold", "prag", "rank(", "MAKRO_INDEX",
         "LONGTAIL", "COINGECKO_API", "api key", "x-cg-pro", "Render", "makro_sit.db", "0.0003", "0.00025", "0.00002",
         "80 %", "80%", "20th", "80th", "2.4 ×", "weight", "težin")


class TestPage(Base):
    def full(self):
        self.collect()
        self.market()
        out = {}
        for lang in ("en", "hr"):
            M = T.snapshot(NOW + 120, self.db, self.mdb)
            cs = T.cards(M, lang)
            out[lang] = (M, cs, T.summary(M, lang, cs))
        return out

    def page(self, lang, d):
        M, cs, sm = d[lang]
        return U.page(lang, {"M": M, lang: (cs, sm)})

    def test_page_with_data(self):
        d = self.full()
        for lang in ("en", "hr"):
            html = self.page(lang, d)
            M, cs, sm = d[lang]
            self.assertGreaterEqual(len(cs), 12, sorted(cs))
            self.assertIn('"@type": "FAQPage"', html)
            self.assertIn('<meta name=robots content="noindex,follow">', html)
            self.assertIn(U.T[lang]["nfa"], html)
            self.assertIn(U.T[lang]["upd"].split("{")[0], html)
            for href, _n in U.LINKS[lang]:
                self.assertIn(f"href={href}>", html)
            self.assertIn(esc_(sm["label"]), html)
            for k in ("funding", "fcoins", "memes", "oi", "ls", "liq", "cbp", "dvol", "stable", "fng", "dom", "dxy",
                      "us10y", "spx", "ff"):
                self.assertIn(f"id={k}>", html, k)
            self.assertGreaterEqual(html.count("class=lc>"), 10)    # line / column charts with axis labels
            self.assertIn("class=ms-dr", html)                     # diverging bars (funding per coin)
            self.assertIn("class=sb>", html)                       # long / short stacked bar
            self.assertIn("class=sc>", html)                       # the Fear & Greed scale
            self.assertIn(U.T[lang]["explain"], html)               # the clearly marked expander
            self.assertEqual(html.count("<details class=mx>"), len(cs))
            self.assertEqual(html.count("<details class=edu>"), 7)  # "How the market really works"
            self.assertIn(U.T[lang]["g_edu"], html)
            self.assertIn(U.T[lang]["today"], html)
            self.assertLess(len(html.encode()), 250_000)
            self.assertNotIn("<script src", html)                   # no external JS
            main = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html.split("<main", 1)[1], flags=re.S)
            text = re.sub(r"<[^>]+>", " ", main)
            for bad in LEAKS:
                self.assertNotIn(bad, text, bad)
            self.assertNotIn("$0.00", text)
        self.assertIn("plaćaju longovi", self.page("hr", d).lower())
        self.assertIn("longs pay", self.page("en", d).lower())

    def test_one_reading_db_shows_every_card(self):
        """A fresh database with ONE pass (the first hour after a deploy): every source with a reading has its card,
        with a chart where the source gives history (backfill) and the honest note where it does not."""
        self.collect()
        self.market()
        M = T.snapshot(NOW + 60, self.db, self.mdb)
        for lang in ("en", "hr"):
            cs = T.cards(M, lang)
            self.assertEqual(set(cs), {"funding", "fcoins", "memes", "oi", "ls", "liq", "cbp", "dvol", "stable",
                                       "fng", "dom", "dxy", "us10y", "spx", "ff"})
            for k, c in cs.items():
                self.assertTrue(c["line"] and c["what"] and c["now"] and c["means"], k)
            for k in ("funding", "oi", "ls", "cbp", "dvol", "stable", "dxy", "spx"):
                self.assertTrue(any(x["t"] in ("line", "cols") and len(x["pts"]) >= 20 for x in cs[k]["charts"]), k)
            self.assertTrue(cs["dom"]["note"])        # one reading of dominance: history still being collected
            self.assertTrue(cs["liq"]["note"])
            self.assertIsNotNone(T.summary(M, lang, cs))
        html = U.page("hr", {"M": M, "hr": (T.cards(M, "hr"), T.summary(M, "hr"))})
        self.assertIn("Povijest se tek skuplja (od 4.12.)", html)
        self.assertNotIn(U.T["hr"]["nodata"], html)

    def test_empty_db_file_before_first_reading(self):
        """start.sh touches makro_sit.db before the first pass: an empty file is "no data yet", the page says the
        data is being collected (also when Fear & Greed, read elsewhere, is there), and the reading is not cached."""
        open(self.db, "w").close()
        self.market()
        M = T.snapshot(NOW, self.db, self.mdb)
        self.assertTrue(M.get("no_db"))
        cs = T.cards(M, "en")
        self.assertEqual(set(cs), {"fng"})
        html = U.page("en", {"M": M, "en": (cs, T.summary(M, "en", cs))})
        self.assertIn(U.T["en"]["nodata"], html)
        old = C.DB
        try:
            C.DB = self.db
            T._C.update(t=0.0, v=None, ver=None)
            v1 = T.load(NOW)
            self.assertTrue(v1["M"].get("no_db"))
            self.collect()                                # the first pass writes the file
            v2 = T.load(NOW + 60)
            self.assertIn("funding", v2["en"][0])         # not the cached empty reading
        finally:
            C.DB = old
            T._C.update(t=0.0, v=None, ver=None)
        from ui import public
        self.assertLessEqual(public._ttl("/hr/makro-situacija"), 300)

    def test_escaping(self):
        d = self.full()
        M, cs, sm = d["en"]
        cs = dict(cs)
        cs["oi"] = {**cs["oi"], "title": "<script>x</script>", "line": "a & b <i>", "note": "\"'><b>"}
        cs["fcoins"] = {**cs["fcoins"], "charts": [{**cs["fcoins"]["charts"][0], "rows": [
            {"l": "<img src=x>", "v": 0.001, "tag": "long", "mark": True}]}]}
        html = U.page("en", {"M": M, "en": (cs, sm)})
        self.assertNotIn("<script>x</script>", html)
        self.assertNotIn("<img src=x>", html)
        self.assertNotIn("<i>", html.split("id=oi>", 1)[1][:3000])
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", html)

    def test_page_without_data(self):
        for lang in ("en", "hr"):
            M = T.snapshot(NOW, os.path.join(self.tmp, "none.db"), os.path.join(self.tmp, "none_m.db"))
            cs = T.cards(M, lang)
            self.assertEqual(cs, {})
            html = U.page(lang, {"M": M, lang: (cs, T.summary(M, lang, cs))})
            self.assertIn(U.T[lang]["nodata"].split(".")[0], html)
            self.assertNotIn("class=msc", html)
            self.assertIn("FAQPage", html)

    def test_stale_source_not_shown(self):
        self.collect()
        self.market()
        later = NOW + 3 * H   # hourly sources older than 2 x their refresh: stale
        M = T.snapshot(later, self.db, self.mdb)
        cs = T.cards(M, "en")
        for k in ("funding", "memes", "oi", "ls", "cbp", "liq"):
            self.assertNotIn(k, cs)
        self.assertIn("stable", cs)      # daily: still fresh
        html = U.page("en", {"M": M, "en": (cs, T.summary(M, "en", cs))})
        self.assertIn("Not shown right now", html)
        self.assertIn("Coinbase premium", html.split("Not shown right now", 1)[1][:600])

    def test_fng_stale(self):
        self.collect()
        self.market()
        M = T.snapshot(NOW + 4 * D, self.db, self.mdb)
        self.assertTrue(M.get("fng_stale"))
        self.assertNotIn("fng", T.cards(M, "en"))

    def test_indexing_switch(self):
        from ui import public
        self.assertEqual(U.robots_lines(), "")
        self.assertEqual(U.urls(), [])
        self.assertNotIn("macro-situation", public.robots())
        self.assertNotIn("macro-situation", public.sitemap())
        self.assertFalse(public._makrosit_indexed("/macro-situation"))
        os.environ["MAKRO_INDEX"] = "1"
        self.assertIn("Allow: /macro-situation$", U.robots_lines())
        self.assertIn("Allow: /hr/makro-situacija$", public.robots())
        self.assertEqual(U.urls(), [("/macro-situation", "/hr/makro-situacija", "0.8")])
        self.assertIn("/hr/makro-situacija</loc>", public.sitemap())
        self.assertTrue(public._makrosit_indexed("/macro-situation"))
        d = self.full()
        self.assertNotIn("noindex", self.page("en", d).split("</head>")[0])

    def test_routes_and_nav(self):
        self.assertTrue(U.is_public("/macro-situation") and U.is_public("/hr/makro-situacija"))
        self.assertIsNotNone(U.public_route("/hr/makro-situacija/"))
        self.assertIsNone(U.public_route("/macro"))
        from ui import sitenav
        hrefs = [h for _k, _l, _h, _d, rows in sitenav.menu("en") for h, _n, _d2 in rows]
        self.assertIn("/macro-situation", hrefs)
        hrefs = [h for _k, _l, _h, _d, rows in sitenav.menu("hr") for h, _n, _d2 in rows]
        self.assertIn("/hr/makro-situacija", hrefs)
        import run_ui
        self.assertTrue(run_ui.PUBLIC_PATH.match("/macro-situation"))
        self.assertTrue(run_ui.PUBLIC_PATH.match("/hr/makro-situacija"))
        import run_sched
        self.assertIn("makrosit", [j[0] for j in run_sched.JOBS])

    @unittest.skipUnless(shutil.which("node"), "node nije instaliran")
    def test_browser_372_1280(self):
        d = self.full()
        for lang in ("en", "hr"):
            path = os.path.join(self.tmp, f"{lang}.html")
            with open(path, "w") as f:
                f.write(self.page(lang, d))
            p = subprocess.run(["node", os.path.join(ROOT, "tests", "makro_playwright.js"), path], capture_output=True,
                               text=True, timeout=120, cwd=ROOT)
            if p.returncode and "Cannot find module" in p.stderr:
                self.skipTest("playwright nije instaliran")
            self.assertEqual(p.returncode, 0, p.stderr[-500:])
            for r in json.loads(p.stdout.strip().splitlines()[-1]):
                self.assertEqual(r["scroll"], r["vw"], r)
                self.assertEqual(r["wide"], [], r)
                self.assertEqual(r["errors"], [], r)
                self.assertGreaterEqual(r["cards"], 12)


def esc_(s):
    from ui.html import esc
    return esc(s)


if __name__ == "__main__":
    unittest.main()
