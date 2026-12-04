"""Macro situation (makrosit/, ui/makrosit.py), offline: every source parsed from fixture JSON / CSV (tests/fixtures/makro,
real answers trimmed on 4.12.2026; Binance and Bybit are blocked from the sandbox, their answers below are written by
hand from the public API documentation), a failing source, the CoinGecko fallback, liquidation paging, the schedule,
stale data, the interpretation (low / normal / high, EN and HR), the page with and without data, no thresholds or
formulas on the page, the indexing switch, and (when node + Playwright are there) 372 / 1280 px without overflow."""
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
    "premiumIndex?symbol=BTCUSDT": {"symbol": "BTCUSDT", "markPrice": "51034.10", "indexPrice": "51040.00",
                                    "lastFundingRate": "0.00003300", "nextFundingTime": 1796371200000,
                                    "time": 1796370815000},
    "premiumIndex?symbol=SOLUSDT": {"symbol": "SOLUSDT", "markPrice": "67.20", "lastFundingRate": "0.00010000"},
    "openInterestHist?symbol=BTCUSDT": [{"symbol": "BTCUSDT", "sumOpenInterest": "120000",
                                         "sumOpenInterestValue": str(6.1e9 + i * 1e7),
                                         "timestamp": (NOW - (30 - i) * D) * 1000} for i in range(30)],
    "openInterestHist?symbol=SOLUSDT": [{"symbol": "SOLUSDT", "sumOpenInterestValue": "687535460.31",
                                         "timestamp": (NOW - D) * 1000}],
    "globalLongShortAccountRatio": [{"symbol": "BTCUSDT", "longShortRatio": str(1.5 + i / 100), "longAccount": "0.6",
                                     "shortAccount": "0.4", "timestamp": (NOW - (30 - i) * D) * 1000}
                                    for i in range(30)],
}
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
            for k, v in BINANCE.items():
                if k in url:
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
        self.assertEqual(len(bn["oi"]["BTC"]), 30)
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
        self.assertGreater(len(cb["hist"]), 20)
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
                         [(int(time.mktime(time.strptime("2026-11-27", "%Y-%m-%d"))) - time.timezone, 123.9)])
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
                self.assertTrue(c["now"] and c["means"] and c["what"])
                texts[lang] = c["now"]
            self.assertNotEqual(texts["en"], texts["hr"])
        en = T.card_funding(self.M(funding={"BTC": {"okx": 0.0003}}, funding_hist={"BTC": hist}), "en")["now"]
        self.assertIn("than on most days in the last month", en)
        hr = T.card_funding(self.M(funding={"BTC": {"okx": 0.0003}}, funding_hist={"BTC": hist}), "hr")["now"]
        self.assertIn("nego većinu dana u zadnjih mjesec dana", hr)
        # without history: words without a comparison window ("than usual"), never a number
        c = T.card_funding(self.M(funding={"BTC": {"okx": 0.0009}}, funding_hist={}), "en")
        self.assertEqual(c["level"], "high")
        self.assertIn("than usual", c["now"])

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
        self.assertEqual(c["now"], T.NOHIST["en"])
        self.assertEqual(T.card_dom(self.M(dom={"now": 55.0, "hist": []}), "hr")["now"], T.TX["hr"]["dom"]["now"][None])

    def test_memes_heat(self):
        mm = {k: {"funding_h": 0.0001, "oi_usd": 1e6 * (i + 1), "chg24": 0.1, "oi_prev": 1e6}
              for i, k in enumerate(("WIF", "kBONK", "POPCAT", "FARTCOIN"))}
        c = T.card_memes(self.M(memes=mm), "en")
        self.assertEqual(c["level"], "high")
        self.assertIn("BONK", c["now"])
        self.assertEqual({r["heat"] for r in c["rows"]}, {"hot"})
        mm = {k: {**v, "funding_h": 0.0000125} for k, v in mm.items()}
        self.assertEqual(T.card_memes(self.M(memes=mm), "hr")["level"], "normal")
        mm = {k: {**v, "funding_h": -0.00002} for k, v in mm.items()}
        self.assertEqual(T.card_memes(self.M(memes=mm), "en")["level"], "neg")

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
        self.assertEqual(s["reasons"], [])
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
            for k in ("funding", "memes", "oi", "ls", "cbp", "dvol", "stable", "fng", "dom", "dxy", "us10y", "spx"):
                self.assertIn(f"id={k}>", html, k)
            self.assertIn("class=msp", html)                       # sparklines
            self.assertNotIn("<script src", html)                   # no external JS
            main = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html.split("<main", 1)[1], flags=re.S)
            text = re.sub(r"<[^>]+>", " ", main)
            for bad in LEAKS:
                self.assertNotIn(bad, text, bad)
            self.assertNotIn("$0.00", text)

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
