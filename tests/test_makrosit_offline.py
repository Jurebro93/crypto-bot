"""Macro situation (makrosit/, ui/makrosit.py), offline: every source parsed from fixture JSON / CSV (tests/fixtures/makro,
real answers trimmed on 4.12.2026; Binance and Bybit are blocked from the sandbox, their answers below are written by
hand from the public API documentation), a failing source, the CoinGecko fallback, liquidation paging, the schedule,
stale data, the interpretation (low / normal / high, EN and HR), the page with and without data, no thresholds or
formulas on the page, the indexing switch, and (when node + Playwright are there) 372 / 1280 px without overflow."""
import calendar
import io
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
import unittest.mock
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import oklade  # noqa: E402
from makrosit import collect as C  # noqa: E402
from makrosit import hlsvijece as _HL  # noqa: E402
from makrosit import odbijanje as _OD  # noqa: E402
from makrosit import tumac as T  # noqa: E402
from ui import makrosit as U  # noqa: E402
from tests import prekidaci  # noqa: E402

def setUpModule():
    """28.12.: these tests speak of the blocks as they were before a word of makrosit/izvori.json was flipped; the new ones have tests of their own. So they do not run with the real file."""
    global _STANJE
    _STANJE = prekidaci.sve(novo=("signali",))
    _STANJE.start()


def tearDownModule():
    _STANJE.stop()

_OD.B = 40   # 18.12.: the bounce measurement runs inside every full pass of these tests; few resamples keep them fast
_HL.GAP, _HL.PER_MIN = 0, 10 ** 9   # 28.12.: nobody answers here, so nobody is waited for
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


# 17.12. (makrosit/likvkarta.py, makrosit/novac.py): made-up answers in the real shapes
def bn_klines_1h():
    """fapi /fapi/v1/klines 1h: the 48 hours up to NOW (the last one still open)."""
    end = NOW // H * H
    return [[(end - (47 - i) * H) * 1000, "50000", "50300", "49700", str(50000 + 10 * i), "1", 0, "1", 1, "1", "1", "0"]
            for i in range(48)]


def bn_klines_1h_spot():
    """23.12. (makrosit/btcminuta.py): spot /api/v3/klines 1h, ten quiet days up to NOW."""
    end = NOW // H * H
    return [[(end - (239 - i) * H) * 1000, "50000", "50300", "49700", "50000", "10", 0, "1", 1, "5", "1", "0"]
            for i in range(240)]


def h6_csv():
    """The Federal Reserve H.6 download (seriescolumn layout): M2 from 2013-07 to 2026-10, billions."""
    rows = ['"Series Description","M2; Not seasonally adjusted","M2; Seasonally adjusted"', '"Unit:","Currency","Currency"',
            '"Multiplier:","1e+09","1e+09"', '"Currency:","USD","USD"', '"Unique Identifier: ","H6/H6_M2/M2_N.M","H6/H6_M2/M2.M"',
            '"Time Period","M2_N.M","M2.M"']
    y, m, v = 2013, 7, 10700.0
    while (y, m) <= (2026, 10):
        rows.append(f"{y:04d}-{m:02d},{v - 5:.1f},{v:.1f}")
        v *= 1.005
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return "\n".join(rows) + "\n"


def ecb_csv():
    rows = ["KEY,FREQ,REF_AREA,TIME_PERIOD,OBS_VALUE"]
    y, m, v = 2013, 1, 9800000.0
    while (y, m) <= (2026, 10):
        rows.append(f"BSI.M.U2,M,U2,{y:04d}-{m:02d},{v:.0f}")
        v *= 1.004
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return "\n".join(rows) + "\n"


def bitstamp(url):
    start = int(re.search(r"start=(\d+)", url).group(1))
    days = [start + i * D for i in range(1000) if start + i * D < NOW]
    return {"data": {"pair": "BTC/USD", "ohlc": [{"timestamp": str(t), "close": f"{500 + (t - 1388534400) / D * 40:.2f}"}
                                                  for t in days]}}


# 18.12. (makrosit/odbijanje.py; the exchange since 28.12.): daily candles since a start time, with falls and recoveries, and Fear
# & Greed
def hl_candles_1d(body):
    import math
    a, b = (int(body["req"][k]) // 1000 for k in ("startTime", "endTime"))
    if body["req"]["interval"] != "1d":
        return []
    out = []
    for t in range(-(-a // D) * D, b + 1, D):
        k = t // D
        c = 30000 * (1 + 0.35 * math.sin(k / 23.0) + 0.1 * math.sin(k / 5.0))
        out.append({"t": t * 1000, "T": (t + D) * 1000 - 1, "s": body["req"]["coin"], "i": "1d", "o": f"{c * 0.99:.2f}", "h": f"{c * 1.03:.2f}",
                    "l": f"{c * 0.97:.2f}", "c": f"{c:.2f}", "v": f"{3e4 * (1 + 0.5 * math.sin(k / 3.0)):.0f}", "n": 100})
    return out


def fng_all():
    return {"name": "Fear and Greed Index", "data": [{"value": str(20 + (i * 7) % 60), "timestamp": str(NOW // D * D - i * D)}
                                                      for i in range(2600)]}


class Net:
    """collect._get replacement: URL -> fixture bytes; `down` hosts raise, every URL is recorded."""

    def __init__(self, down=(), liq_pages=None):
        self.down, self.seen, self.liq_pages, self.hl = set(down), [], liq_pages, []      # hl: what the exchange was asked

    def __call__(self, url, body=None, headers=None, timeout=10):
        self.seen.append(url)
        for host, code in (("fapi.binance.com", 451), ("api.bybit.com", 403), ("hyperliquid", 500), ("okx.com", 503),
                           ("fred.stlouisfed", 500), ("deribit", 500), ("llama.fi", 500), ("coinbase", 500)):
            if host in url and host in self.down:
                raise urllib.error.HTTPError(url, code, "blocked", {}, None)
        if "/fapi/v1/klines" in url:
            return json.dumps(bn_klines_1h()).encode()
        if "interval=1h&limit=1000" in url:
            return json.dumps(bn_klines_1h_spot()).encode()
        if "alternative.me" in url and "limit=0" in url:
            return json.dumps(fng_all()).encode()
        if "data.binance.vision/data/" in url:   # the public archive (likvkarta): not published in this test
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if "federalreserve.gov" in url:
            return h6_csv().encode()
        if "ecb.europa.eu" in url:
            return ecb_csv().encode()
        if "bitstamp.net" in url:
            return json.dumps(bitstamp(url)).encode()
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
            self.hl.append(body or {})
            if body and body.get("type") == "meta":          # 28.12.: the nightly keeper of the measured past
                return json.dumps({"universe": [{"name": x} for x in ("BTC", "ETH", "SOL", "WIF", "kBONK", "PENGU", "TRUMP")]}).encode()
            if body and body.get("type") == "candleSnapshot" and body["req"]["interval"] == "1d" and body["req"]["coin"] in ("BTC", "ETH"):
                return json.dumps(hl_candles_1d(body)).encode()
            if body and body.get("type") == "fundingHistory":
                return json.dumps(hl_funding_history(body)).encode()
            if body and body.get("type") in ("meta", "candleSnapshot", "l2Book"):          # 28.12.: signs, volume by price and the order book of this exchange
                from tests import test_hlknjiga_offline as TK, test_hlsignali_offline as TH
                return json.dumps(TK.knjiga(body["coin"]) if body["type"] == "l2Book" else TH.Burza()(body)).encode()
            if body and body.get("type") == "clearinghouseState":
                return json.dumps(hl_state(body["user"])).encode()
            return fx("hyperliquid.json")
        if "fapi.binance.com/fapi/v1/depth" in url:
            return json.dumps(BN_FUT_DEPTH).encode()
        for part, name in (("binance.vision/api/v3/depth", "book_binance.json"), ("books-full", "book_okx.json"),
                           ("SOL-USD/book", "book_coinbase.json"), ("kraken.com", "book_kraken.json")):
            if part in url:
                return fx(name)
        if "coinbase.com" in url:
            return fx("cb_min.json" if "granularity=60" in url else "cb_candles.json" if "candles" in url else "cb.json")
        if url.endswith("/ticker/price"):       # 25.12.: every pair at once (makrosit/top30.py)
            return json.dumps([{"symbol": s + "USDT", "price": "10"} for s in TOP]).encode()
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
            return json.dumps({"result": option_book("ETH" if "currency=ETH" in url else "BTC")}).encode()
        raise AssertionError(f"neočekivan URL {url}")


def hl_state(user):
    """clearinghouseState: the real answer of 5.12. (tests/fixtures/makro/hl_clearinghouse.json) plus, per address, a
    made-up meme position in the same shape (a long on WIF and a short on FARTCOIN)."""
    d = json.loads(fx("hl_clearinghouse.json"))
    i = int(user[-2:], 16) % 7 + 1
    d["assetPositions"] += [
        {"type": "oneWay", "position": {"coin": "WIF", "szi": str(100000 * i), "entryPx": "0.9", "positionValue":
         str(80000.0 * i), "liquidationPx": str(0.8 - 0.01 * i), "leverage": {"type": "cross", "value": 5}}},
        {"type": "oneWay", "position": {"coin": "FARTCOIN", "szi": str(-50000 * i), "entryPx": "0.5",
         "positionValue": str(30000.0 * i), "liquidationPx": "0.66", "leverage": {"type": "isolated", "value": 10}}},
        {"type": "oneWay", "position": {"coin": "kPEPE", "szi": "-10", "entryPx": "0.01", "positionValue": "12",
         "liquidationPx": None, "leverage": {"type": "cross", "value": 3}}}]
    return d


# Binance futures depth (blocked from the sandbox; shape from the API documentation, prices near the spot fixture)
BN_FUT_DEPTH = {"lastUpdateId": 1027024, "E": 1796370815000, "T": 1796370815000,
                "bids": [[f"{55.50 - i * 0.01:.2f}", "400.0"] for i in range(200)] + [["52.00", "90000"]],
                "asks": [[f"{55.53 + i * 0.01:.2f}", "350.0"] for i in range(200)] + [["58.00", "80000"]]}


def option_book(cur):
    """A Deribit book summary in the real shape: two expiries after NOW (a weekly Friday 11 Dec and the monthly
    25 Dec, both 08:00 UTC), strikes around the price; the weekly is built so its max pain is the middle strike."""
    base = 50000.0 if cur == "BTC" else 1700.0
    step = base * 0.02
    out = []
    for code, mult in (("11DEC26", 1.0), ("25DEC26", 3.0), ("27NOV26", 1.0)):
        for j in range(-3, 4):
            k = base + j * step
            out.append({"instrument_name": f"{cur}-{code}-{int(k)}-C", "open_interest": mult * (10 + 4 * max(0, j)),
                        "estimated_delivery_price": base * 1.01, "underlying_price": base})
            out.append({"instrument_name": f"{cur}-{code}-{int(k)}-P", "open_interest": mult * (10 + 4 * max(0, -j)),
                        "estimated_delivery_price": base * 1.01, "underlying_price": base})
    return out


def cg_volume(ex):
    """CoinGecko /exchanges/<id>/volume_chart?days=90: one point a day at 00:00 UTC, the volume in BTC as a string."""
    day = NOW // D * D
    return [[(day - i * D) * 1000, str(100000.0 + (i % 7) * 5000 + len(ex))] for i in range(90, -1, -1)]


TOP = ["BTC"] + [f"T{i}" for i in range(34)]
TOP30_CG = "/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=120&page=1&price_change_percentage=7d,30d,200d"


def _cg(path):
    if path.startswith("/coins/markets"):       # 25.12.: the 30 largest coins (makrosit/top30.py)
        return [{"id": s, "symbol": s, "name": s, "current_price": 10, "market_cap": 1e9 - i,
                 "price_change_percentage_7d_in_currency": 5, "price_change_percentage_30d_in_currency": 5, "total_volume": 1e9}
                for i, s in enumerate(TOP)]
    if "market_cap_chart" in path:   # 17.12. (makrosit/novac.mcap_backfill)
        day = NOW // D * D
        return {"market_cap_chart": {"market_cap": [[(day - i * D) * 1000, 2.0e12 + i * 1e9] for i in range(365, -1, -1)]}}
    if "/volume_chart" in path:
        return cg_volume(path.split("/")[2])
    if path.startswith("/derivatives?"):        # 28.12. (makrosit/cgburze.py): the real rows of Bitcoin, also under the names of the other two, traded just now
        return [{**x, "coin_id": c, "last_traded_at": NOW - 60} for c in ("bitcoin", "ethereum", "solana")
                for x in json.loads(fx("cg_derivatives.json")) if x["coin_id"] == "bitcoin"]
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
        from makrosit import kitovi as KT
        from makrosit import korelacije as KR
        self._lb, self._kt_pace, self._kr = KT._lb_stream, KT.PACE_S, (KR.load_market, KR.load_influencers)
        from makrosit import vijesti as VI
        from tests import test_vijesti_offline as TV   # 25.12.: the official news, from its own saved feeds
        p = unittest.mock.patch.object(VI, "_http", TV.Net())
        p.start()
        self.addCleanup(p.stop)
        KT._lb_stream = lambda: io.BytesIO(fx("hl_leaderboard.json"))
        KT.PACE_S = 0
        KR.load_market = lambda now, path=None: self._kr[0](now, self.mdb)
        KR.load_influencers = lambda now, days=KR.DAYS, path=None: ({}, {}, 0)

    def tearDown(self):
        C._get, C.cg = self._get, self._cgf
        from makrosit import kitovi as KT
        from makrosit import korelacije as KR
        KT._lb_stream, KT.PACE_S = self._lb, self._kt_pace
        KR.load_market, KR.load_influencers = self._kr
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
            if C.off(src):
                self.assertNotIn(src, res)           # 28.12.: the map of estimated liquidations is not collected any more
                continue
            self.assertEqual(res.get(src), "ok", (src, res))
        self.assertNotIn("cg_deriv", res)            # Binance and Bybit worked: no CoinGecko fallback call
        from makrosit import oklade
        self.assertEqual(self.cg_calls, [oklade.PATH, "/global", TOP30_CG] + [f"/coins/{x}/market_chart?vs_currency=usd&days=365&interval=daily" for x in ("tether", "usd-coin")]
                         + [TOP30_CG] + [f"/exchanges/{x}/volume_chart?days=90" for x in C.CG_EXCHANGES]
                         + ["/global/market_cap_chart?vs_currency=usd&days=365"])   # 17.12.: weekly at most
        con = C.connect(self.db)
        _ts, kt = C.latest(con, "hl_kitovi")                                  # whales: 6 leaderboard rows read
        self.assertEqual(kt["n_accounts"], 6)
        self.assertIn("WIF", kt["coins"])
        self.assertNotIn("kPEPE", kt["coins"])                                # dust positions left out
        _ts, zd = C.latest(con, "zidovi")
        self.assertEqual(set(zd["ex"]), {"binance", "binance_f", "okx", "coinbase", "kraken"})
        _ts, de = C.latest(con, "deribit")
        self.assertEqual(sorted(de["maxpain"]), ["BTC", "ETH"])
        _ts, cv = C.latest(con, "cg_vol")
        self.assertEqual(len(cv["binance"]), 90)
        _ts, kr = C.latest(con, "korel")
        self.assertIn("inf|btc_f3", kr["pairs"])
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
        self.assertEqual({k for k in fr if not k.startswith("_")}, set(C.FRED))
        self.assertEqual(fr["_izvori"], {s: "fred" for s in C.FRED})
        self.assertNotIn("_dolar", fr)                                      # the real index: no proxy marker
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

    # ---- 6.12.: FRED times out from Frankfurt: short timeout, 24 h skip, free fallbacks under the same keys ----

    class FallbackNet(Net):
        """FRED times out (like from Frankfurt); the fallbacks answer from fixtures unless listed in `bad`."""

        def __init__(self, bad=(), fred="timeout"):
            super().__init__()
            self.bad, self.fred, self.timeouts = set(bad), fred, []

        def __call__(self, url, body=None, headers=None, timeout=10):
            self.seen.append(url)
            self.timeouts.append(timeout)
            if "fred.stlouisfed" in url:
                if self.fred == "timeout":
                    raise TimeoutError("timed out")
                if self.fred == "urltimeout":
                    raise urllib.error.URLError(TimeoutError("timed out"))
                return super().__call__(url, body, headers, timeout)
            for part, name in (("home.treasury.gov", "riznica"), ("newyorkfed", "nyfed"), ("yahoo", "yahoo"),
                               ("stooq", "stooq"), ("data-api.ecb", "ecb"), ("frankfurter", "frankfurter")):
                if part in url and name in self.bad:
                    raise TimeoutError("timed out") if name == "stooq" else urllib.error.HTTPError(url, 503, "x", {},
                                                                                                    None)
            if "home.treasury.gov" in url:
                return fx("treasury_2025.csv" if "/2025/" in url else "treasury_2026.csv")
            if "newyorkfed" in url:
                return fx("nyfed_effr.json")
            if "yahoo" in url:
                return fx("yahoo_spx.json")
            if "stooq" in url:
                return (b"Date,Open,High,Low,Close,Volume\n2026-12-02,6800,6850,6790,6840.5,1\n"
                        b"2026-12-03,6840,6900,6830,6890.25,1\n")
            if "data-api.ecb" in url:
                return fx("ecb_eurusd.csv")
            if "frankfurter" in url:
                return fx("frankfurter_usd.json")
            return super().__call__(url, body, headers, timeout)

    def setUp(self):
        super().setUp()
        C._FRED_SKIP_MEM.clear()

    def test_fallback_parsers(self):
        d3 = calendar.timegm(time.strptime("2026-12-03", "%Y-%m-%d"))
        t = C.parse_treasury(fx("treasury_2026.csv").decode())
        self.assertEqual(t[-1], (d3, 5.08))                                  # "10 Yr", MM/DD/YYYY, oldest first
        self.assertEqual(len(t), 60)
        self.assertEqual(C.parse_treasury('Date,"1 Mo","10 Yr"\n12/03/2026,4.29,\n12/02/2026,4.3,5.07\n'),
                         [(d3 - D, 5.07)])                                   # an empty cell skipped
        with self.assertRaises(ValueError):
            C.parse_treasury("<html>blocked</html>")
        with self.assertRaises(ValueError):
            C.parse_treasury("Date,1 Mo\n12/03/2026,4.29\n")
        n = C.parse_nyfed(json.loads(fx("nyfed_effr.json")))
        self.assertEqual(n[-1], (d3, 3.89))
        self.assertGreater(len(n), 40)
        self.assertEqual(n, sorted(n))
        y = C.parse_yahoo(json.loads(fx("yahoo_spx.json")))
        self.assertGreater(len(y), 50)
        self.assertTrue(all(t % D == 0 and 1000 < v < 20000 for t, v in y))  # UTC days, index points
        self.assertEqual(C.parse_yahoo({"chart": {"result": None}}), [])
        self.assertEqual(C.parse_stooq("Date,Open,High,Low,Close,Volume\n2026-12-03,1,2,0.5,6890.25,9\n"),
                         [(d3, 6890.25)])
        with self.assertRaises(ValueError):
            C.parse_stooq("<!DOCTYPE html><noscript>This site requires JavaScript</noscript>")
        e = C.parse_ecb(fx("ecb_eurusd.csv").decode())
        d4 = d3 + D
        self.assertEqual(e[-1][0], d4)
        self.assertAlmostEqual(e[-1][1], 1 / 1.0801, places=6)              # inverted: euros per dollar
        self.assertEqual(len(e), 60)
        with self.assertRaises(ValueError):
            C.parse_ecb("<html></html>")
        f = C.parse_frankfurter(json.loads(fx("frankfurter_usd.json")))
        self.assertEqual(f[-1][0], d4)
        self.assertAlmostEqual(f[-1][1], e[-1][1], places=4)                 # the same ECB rate, already USD-based
        # rising = a stronger dollar: fewer dollars per euro -> more euros per dollar
        up = C.parse_ecb("KEY,TIME_PERIOD,OBS_VALUE\nx,2026-12-01,1.20\nx,2026-12-02,1.10\n")
        self.assertLess(up[0][1], up[1][1])

    def test_fred_timeout_uses_fallbacks_and_skips_a_day(self):
        net = self.FallbackNet()
        C._get = net
        con = C.connect(self.db)
        out = C.src_fred(NOW, con)
        self.assertEqual(out["_izvori"], {"DGS10": "riznica", "DTWEXBGS": "ecb", "SP500": "yahoo", "DFF": "nyfed"})
        self.assertEqual(out["_dolar"], "eur")
        self.assertNotIn("_errs", out)
        for s in C.FRED:
            self.assertTrue(out[s], s)
            self.assertTrue(all(t >= NOW - 100 * D for t, _v in out[s]))
        self.assertEqual(sum(1 for u in net.seen if "fred.stlouisfed" in u), 1)   # one timeout, then no more FRED
        self.assertLessEqual(max(net.timeouts), C.FB_TIMEOUT)
        self.assertEqual(net.timeouts[0], C.FRED_TIMEOUT)
        self.assertEqual(int(con.execute("SELECT v FROM kv WHERE k='fred_skip_until'").fetchone()[0]),
                         NOW + C.FRED_SKIP)
        self.assertEqual(C.fred_log(out), "DGS10 riznica, dolar ECB, SP500 Yahoo, DFF njujorški Fed")
        # the next day's run within 24 h: FRED not touched at all
        net2 = self.FallbackNet(fred="ok")
        C._get = net2
        out2 = C.src_fred(NOW + 20 * H, con)
        self.assertFalse([u for u in net2.seen if "fred.stlouisfed" in u])
        self.assertEqual(out2["_izvori"]["DGS10"], "riznica")
        # after 24 h FRED is tried first again and, answering, is used (the real dollar index, no proxy marker)
        out3 = C.src_fred(NOW + C.FRED_SKIP + 60, con)
        self.assertEqual(out3["_izvori"], {s: "fred" for s in C.FRED})
        self.assertNotIn("_dolar", out3)
        con.close()

    def test_fred_urlerror_timeout_and_second_fallbacks(self):
        net = self.FallbackNet(bad={"yahoo", "ecb"}, fred="urltimeout")
        C._get = net
        out = C.src_fred(NOW)                                                 # no database: the skip kept in memory
        self.assertEqual(out["_izvori"]["SP500"], "stooq")
        self.assertEqual(out["_izvori"]["DTWEXBGS"], "frankfurter")
        self.assertEqual(out["_dolar"], "eur")
        self.assertEqual(out["SP500"][-1][1], 6890.25)
        self.assertEqual(C._FRED_SKIP_MEM["until"], NOW + C.FRED_SKIP)
        # everything down: the error names each series and each source tried
        C._get = self.FallbackNet(bad={"riznica", "nyfed", "yahoo", "stooq", "ecb", "frankfurter"})
        with self.assertRaises(ValueError) as e:
            C.src_fred(NOW)
        msg = str(e.exception)
        self.assertIn("DGS10 FRED preskočen / riznica HTTPError 503", msg)
        self.assertIn("stooq TimeoutError", msg)
        # one series missing keeps the others, with the reason in _errs
        C._get = self.FallbackNet(bad={"yahoo", "stooq"})
        out = C.src_fred(NOW)
        self.assertNotIn("SP500", out)
        self.assertTrue(out["DGS10"])
        self.assertTrue(any(x.startswith("SP500") for x in out["_errs"]))

    def test_fred_html_is_not_a_timeout(self):
        class Blocked(self.FallbackNet):
            def __call__(self, url, body=None, headers=None, timeout=10):
                if "fred.stlouisfed" in url:
                    self.seen.append(url)
                    return b"<html>Access denied</html>"
                return super().__call__(url, body, headers, timeout)
        net = Blocked()
        C._get = net
        out = C.src_fred(NOW)
        self.assertEqual(out["_izvori"]["DGS10"], "riznica")
        self.assertEqual(sum(1 for u in net.seen if "fred.stlouisfed" in u), 8)   # CSV + text for each, no skip
        self.assertNotIn("until", C._FRED_SKIP_MEM)

    def test_fred_time_budget(self):
        clock = [0.0]

        class Slow(self.FallbackNet):
            def __call__(self, url, body=None, headers=None, timeout=10):
                self.timeouts.append(timeout)
                clock[0] += timeout                                           # every call hangs to its timeout
                raise TimeoutError("timed out")
        net = Slow()
        C._get = net
        with self.assertRaises(ValueError) as e:
            C.src_fred(NOW, clock=lambda: clock[0])
        self.assertLessEqual(clock[0], C.FRED_BUDGET + 1)                    # the whole source stays in ~60 s
        self.assertIn("NemaVremena", str(e.exception))                      # the calls past the budget not made
        self.assertLessEqual(max(net.timeouts), C.FB_TIMEOUT)

    def test_fallback_row_feeds_cards_oznake_and_log(self):
        logs = []
        C._get = self.FallbackNet()
        con = C.connect(self.db)
        C.tick(con, now=NOW, night=True, only=["fred"], log=logs.append)
        con.close()
        self.assertIn("fred ok (DGS10 riznica, dolar ECB, SP500 Yahoo, DFF njujorški Fed)", logs[0])
        M = T.snapshot(NOW + 60, self.db, self.mdb)
        self.assertEqual(M.get("fred_dolar"), "eur")
        cs = {lang: T.cards(M, lang) for lang in ("en", "hr")}
        for lang in ("en", "hr"):
            for k in ("dxy", "us10y", "spx", "ff"):
                self.assertIn(k, cs[lang], (lang, k))
        self.assertEqual(cs["hr"]["dxy"]["title"], "Dolar prema euru")
        self.assertIn("eura za dolar, ECB", cs["hr"]["dxy"]["sub"])
        self.assertEqual(cs["en"]["dxy"]["title"], "US dollar against the euro")
        self.assertIn("euros per dollar, ECB", cs["en"]["dxy"]["sub"])
        self.assertNotIn("široki indeks", cs["hr"]["dxy"]["sub"])
        self.assertTrue(re.match(r"0,9\d\d$", cs["hr"]["dxy"]["value"]), cs["hr"]["dxy"]["value"])
        self.assertEqual(cs["en"]["dxy"]["charts"][0]["fmt"], "num3")
        self.assertIn("5.08%", cs["en"]["us10y"]["value"])
        from makrosit import oznake as OZ
        OZ._CACHE.clear()
        s = OZ.snapshot(NOW + H, self.db)                                    # the next hour (asof = its start)
        for key in ("m_usd", "m_10y", "m_spx"):
            self.assertIn(s[key], ("raste", "pada", "ravno"), (key, s))
        self.assertGreater(s["raw"]["dtwexbgs_5d"], 0)                       # the dollar strengthened vs the euro
        self.assertEqual(s["raw"]["dff"], 3.89)
        OZ._CACHE.clear()

    def test_proxy_card_direction_and_real_label(self):
        base = [(NOW - (31 - i) * D, 0.86) for i in range(31)]
        for last, lv in ((0.90, "high"), (0.86, "normal"), (0.83, "low")):     # more euros per dollar = stronger
            s = base + [(NOW, last)]
            for lang in ("en", "hr"):
                M = {"now": NOW, "fred": {"DTWEXBGS": s}, "fred_dolar": "eur"}
                self.assertEqual(T.card_fred(M, lang, "dxy")["level"], lv)
        c = T.card_fred({"now": NOW, "fred": {"DTWEXBGS": [(NOW, 121.3)]}}, "hr", "dxy")
        self.assertEqual(c["title"], "Indeks američkog dolara")                # the real index keeps its name
        self.assertIn("trgovinskih partnera", c["what"])
        self.assertNotIn("proxy", c)

    def test_korelacije_archive_keeps_proxy_apart(self):
        from makrosit import korelacije as KR
        con = C.connect(self.db)
        C._store(con, "fred", NOW - 2 * D, {"DTWEXBGS": [(NOW - 3 * D, 120.0), (NOW - 2 * D, 121.0)],
                                            "_izvori": {"DTWEXBGS": "fred"}})
        C._store(con, "fred", NOW, {"DTWEXBGS": [(NOW - D, 0.92), (NOW, 0.93)], "_dolar": "eur",
                                    "_izvori": {"DTWEXBGS": "ecb"}})
        con.executescript(KR.SCHEMA)
        KR._archive(con, "dxy_lvl", [(NOW - 3 * D, 120.0), (NOW - 2 * D, 121.0)])
        arch = KR.load_makro(con, NOW)
        con.close()
        self.assertIn("dxy_eur_lvl", arch)
        self.assertAlmostEqual(arch["dxy_eur_lvl"][NOW // D * D], 93.0)
        dxy = {**KR.diff_prev(arch["dxy_eur_lvl"]), **KR.diff_prev(arch["dxy_lvl"])}
        self.assertEqual(sorted(round(v, 6) for v in dxy.values()), [1.0, 1.0])  # no jump across the two sources

    def test_backfill_runs_once(self):
        net = Net()
        self.collect(net)
        n1 = sum(1 for u in net.seen if "fundingRate?symbol" in u)
        self.assertEqual(n1, 3)                                  # BTC, ETH, SOL once
        # without those of the measured past: the bounce study's two answers of candles and its funding from 2023 on
        # (makrosit/odbijanje.py), and the nightly keeper of the candles (makrosit/hlsvijece.py)
        own = [b for b in net.hl if b.get("type") in ("candleSnapshot", "meta") or b.get("type") == "fundingHistory" and (
            b["startTime"] < (NOW - 100 * D) * 1000 or b["startTime"] > (NOW - D) * 1000)]
        self.assertLessEqual(sum(b["type"] == "candleSnapshot" for b in own), 2 + _HL.NIGHT + 12 + 1 + 2)       # + the signs, the contract on US stocks, Bitcoin's card
        hl_hist = len(net.hl) - len(own)
        # metaAndAssetCtxs + one history per coin + clearinghouseState of the 6 whale accounts (hl_kitovi) + 25.12. the
        # SOL order book (zidovi)
        # 28.12.: + three books (knjiga)
        self.assertEqual(hl_hist, 1 + len(C.MAJORS + C.MEMES) + 6 + 1 + 3)
        net2 = Net()
        for i in range(1, 4):                                    # later hourly passes: no backfill again
            self.collect(net2, now=NOW + i * H)
        self.assertEqual(sum(1 for u in net2.seen if "fundingRate?symbol" in u), 0)
        self.assertEqual(sum(1 for u in net2.seen if "granularity=86400" in u), 0)
        self.assertTrue(all("limit=2" in u for u in net2.seen if "openInterestHist" in u and "period=1h" not in u))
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
        lo, sh = con.execute("SELECT SUM(long_usd), SUM(short_usd) FROM liq_h").fetchone()
        self.assertAlmostEqual(lo, 60 * 10 * 0.01 * 50000)
        self.assertEqual(sh, 0.0)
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
        os.environ.update(LONGTAIL_CG_KEY="secret-test-key", LONGTAIL_OWN_FROM="never")
        try:
            self.collect()
        finally:
            os.environ.pop("LONGTAIL_CG_KEY", None)
            os.environ.pop("LONGTAIL_OWN_FROM", None)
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

    def test_digital_dollars_are_counted_and_nobody_says_whose_money_it_is(self):
        """28.12. (check): "new money is coming into crypto" and "money is leaving crypto" stood here, the kind of claim that was taken out everywhere else. The first sentence is also the
        answer of the row "Ulazi li novac" on Makro, so it has its subject."""
        for chg, hr, en in ((.05, "Digitalnih dolara (stablecoina) više je nego prije mjesec dana. Na Solani ih je više.", "There are more digital dollars (stablecoins) than a month ago. On Solana there are more of them."),
                            (0.0, "Digitalnih dolara (stablecoina) otprilike je koliko i prije mjesec dana. Na Solani ih je otprilike jednako.", "There are about as many digital dollars (stablecoins) as a month ago."),
                            (-.04, "Digitalnih dolara (stablecoina) manje je nego prije mjesec dana. Na Solani ih je manje.", "There are fewer digital dollars (stablecoins) than a month ago.")):
            tot = self.hist([1e11] * 30 + [1e11 * (1 + chg)])
            for lang, w in (("hr", hr), ("en", en)):
                self.assertTrue(T.card_stable(self.M(stable={"total": tot, "solana": tot}), lang)["now"].startswith(w))
        for lang, bad in (("hr", ("novi novac", "novac izlazi", "novac ulazi", "priljev", "odljev")), ("en", ("new money", "leaving", "inflow", "outflow"))):
            for w in bad:
                self.assertNotIn(w, json.dumps(T.TX[lang]["stable"], ensure_ascii=False).lower())

    def test_no_history_says_so(self):
        c = T.card_ls(self.M(ls=self.hist([1.2, 1.3])), "en")
        self.assertIsNone(c["level"])
        self.assertIn("History is still being collected", c["note"])
        self.assertIsNone(T.card_dom(self.M(dom={"now": 55.0, "hist": []}), "hr")["level"])

    def test_nobody_pays_is_on_neither_side(self):
        """28.12., seen in real readings: a coin whose fee is exactly zero stood under "longs pay", so the picture had one more than the sentence; the same for one exchange."""
        coins = {k: {"f8": v, "hist": []} for k, v in (("BTC", .0001), ("SOL", .00005), ("WIF", 0.0), ("kPEPE", -.0004), ("DOGE", 1e-6))}
        for lang, nitko in (("hr", "Sada ne plaća nitko: WIF."), ("en", "Nobody pays on WIF right now.")):
            c = T.card_fcoins(self.M(coins=coins), lang)
            r = c["charts"][0]["rows"]
            self.assertEqual((c["value"], sum(x["tag"] == "long" for x in r), sum(x["tag"] == "short" for x in r)), ("3 / 5", 3, 1))
            self.assertIn(nitko, c["now"])
            self.assertNotIn("WIF", [x["l"] for x in r])
        self.assertEqual(T.card_fcoins(self.M(coins={k: {"f8": 0.0, "hist": []} for k in coins}), "hr")["charts"], [])
        c = T.card_funding(self.M(funding={"BTC": {"bybit": 0.0, "binance": .0001}, "SOL": {}}), "hr")
        self.assertEqual([x["l"] for x in c["charts"][-1]["rows"]], ["Binance · BTC"])

    def test_a_small_fee_is_told_as_a_fee_and_not_as_people(self):
        """28.12. (check): "a few more people want to bet on a rise" stood under +0.0053 %. A small positive fee is the one the exchanges set for a market in which neither side leads
        (0.01 % for 8 hours); in 695 of 732 such hours the contract was cheaper than Bitcoin itself, so the sellers were the keener side. Nobody counts people either."""
        self.assertAlmostEqual(T.NEUTRAL, .0001)                                         # the number in the sentence
        baza = {"hr": "Kad nijedna strana nije jača, naknada je oko 0,01\u00a0% na 8 sati; ", "en": "When neither side is stronger, the fee is about 0.01% per 8 hours; "}
        for v, hr, en in ((.000053, "sada je manja.", "now it is lower."), (.0001, "toliko je i sada.", "that is what it is now."), (.0002, "sada je veća.", "now it is higher."),
                          (.00001, "sada je manja.", "now it is lower."), (-.00001, "sada je manja.", "now it is lower.")):
            for lang, sad in (("hr", hr), ("en", en)):
                c = T.card_funding(self.M(funding={"BTC": {"okx": v, "binance": v}}), lang)
                self.assertTrue(c["line"].endswith(baza[lang] + sad), (v, c["line"]))
                self.assertNotIn({"hr": "neobičnog", "en": "unusual"}[lang], c["means"])        # "nothing unusual" stood under "lower than on most days"
        for v in (.0004, -.0001):
            for lang in ("hr", "en"):
                self.assertNotIn(baza[lang][:20], T.card_funding(self.M(funding={"BTC": {"okx": v, "binance": v}}), lang)["now"])
        self.assertIn("Više od toga znači da je traženija oklada na rast, a manje, pogotovo ispod nule, da je traženija oklada na pad.", T.TX["hr"]["funding"]["what"])
        self.assertIn("More than that means that bets on a rise are more in demand; less, above all below zero, that bets on a fall are.", T.TX["en"]["funding"]["what"])
        for lang, rijeci in (("hr", ("ljudi", "gomila")), ("en", ("people", "crowd"))):
            t = json.dumps([T.TX[lang]["funding"], T.TX[lang]["fcoins"], T.STATE[lang], T.SAMO[lang], list(T.REASON[lang].values())], ensure_ascii=False).lower()
            for w in rijeci:
                self.assertNotIn(w, t)

    def test_the_fee_of_a_market_in_which_nobody_leads_is_never_a_sign(self):
        """28.12.: after a month of cheaper days the base itself is "higher than on most days", and the first screen said that many people bet on a rise: on 7 of 44 days up to 28 Dec,
        each time with the contract cheaper than Bitcoin. The comparison is still told, on the card."""
        past = self.hist([.00003 + (i % 9) * 5e-6 for i in range(90)], 8 * H)
        for v, lv, st, hr, en in ((.0001, "normal", "calm", "Mirno", "Calm"), (.00015, "high", "overheated", "Skuplje oklade na rast", "Bets on a rise cost more")):
            m = self.M(funding={"BTC": {"okx": v, "binance": v}}, funding_hist={"BTC": past}, fng=[(NOW // D * D, 50, "Neutral")], dom={"now": 55.0, "hist": []})
            for lang, ime in (("hr", hr), ("en", en)):
                cs = T.cards(m, lang)
                self.assertEqual(cs["funding"]["level"], lv)
                self.assertIn({"hr": "naknada je veća nego većinu dana", "en": "the fee is higher than on most days"}[lang], cs["funding"]["now"])
                s = T.summary(m, lang, cs)
                self.assertEqual((s["state"], s["label"]), (st, ime))
        self.assertTrue(s["text"].startswith("On one large exchange those who bet on a rise in Bitcoin pay more than usual."), s["text"])
        self.assertEqual(s["reasons"], [])                                               # the text has told it: no list under it

    def test_how_meme_coins_fared_is_told_with_the_usual_share(self):
        """Recounted on 28.12. from the daily closes of the exchange we read: 24 of 31 days, and on all 1,331 days 718, which is 17 of 31."""
        self.assertIn("Na 31 dan kad je Bitcoin pao barem 5\u00a0%, DOGE, PEPE i SHIB zajedno prošli su lošije od njega 24 puta; inače je to oko 17 od 31 dana", T.TX["hr"]["funding"]["means"]["hot"])
        self.assertIn("On the 31 days when Bitcoin fell at least 5%, DOGE, PEPE and SHIB together did worse than it 24 times; usually that is about 17 of 31", T.TX["en"]["funding"]["means"]["hot"])

    def test_the_older_block_names_no_exchange_of_ours_and_says_whose_past_it_is(self):
        """28.12.: until the second step the page adds up four exchanges, and the past is one's. The one we read ourselves is "one more"; the others stand by name."""
        m = self.M(funding={"BTC": {"okx": .00005, "binance": .00009, "hyperliquid": .0001}, "SOL": {"hyperliquid": .0001}}, funding_hist={"BTC": self.hist([.00008 + (i % 9) * 1e-6 for i in range(90)], 8 * H)},
                   funding_daily={"BTC": self.hist([.00008] * 30)}, oi_hist={"BTC": self.hist([2e9 + i * 1e7 for i in range(31)])}, oi_now={"BTC": {"okx": 2e9, "binance": 4e9, "hyperliquid": 1e9}})
        for lang, imena, zbroj, crta, naknada, oklade, samo in (
                ("hr", ["Binance · BTC", "OKX · BTC", "Još jedna · BTC", "Još jedna · SOL"], "Binance, OKX i još jedna velika burza zajedno", "Bitcoin na jednoj velikoj burzi, dnevni prosjek po 8 sati",
                 "Na jednoj velikoj burzi naknada je manja nego većinu dana", "Na jednoj velikoj burzi +3 % u tjedan dana. Ondje je to više nego većinu dana", "To je samo jedna velika burza"),
                ("en", ["Binance · BTC", "OKX · BTC", "One more · BTC", "One more · SOL"], "Binance, OKX and one more large exchange together", "Bitcoin on one large exchange, daily average per 8 hours",
                 "On one large exchange the fee is lower than on most days", "On one large exchange, +3% in a week. There that is more than on most days", "That is only one large exchange")):
            f, o = T.card_funding(m, lang), T.card_oi(m, lang)
            self.assertEqual([r["l"] for r in f["charts"][1]["rows"]], imena)
            self.assertEqual((f["charts"][0]["cap"], o["sub"], len(o["charts"][1]["rows"])), (crta, zbroj, 3))
            self.assertIn(naknada, f["now"])
            self.assertIn(oklade, o["now"])
            self.assertTrue(o["means"].startswith(samo))
            self.assertNotIn("Hyperliquid", json.dumps([f, o], ensure_ascii=False))
        sam = {**m, "funding": {"BTC": {"hyperliquid": .0001}, "SOL": {"hyperliquid": .0001}}, "oi_now": {"BTC": {"hyperliquid": 1e9}}}
        f, o = T.card_funding(sam, "hr"), T.card_oi(sam, "hr")                              # the others are late: no average, no list of one, not "one more"
        self.assertEqual((f["sub"], o["sub"]), ("jedna velika burza, po 8 sati", "jedna velika burza"))
        self.assertEqual([x["t"] for x in f["charts"]], ["line"])
        self.assertNotIn("nego većinu dana", f["now"])                                      # the stored past is another exchange's

    def test_one_bet_is_not_many(self):
        """28.12. (check): "many of their bets" stood over a single one of 12,000 dollars. A pile at one price is nearly always one or two."""
        from makrosit import dodaci
        for n, hr, en in ((1, "Oko 0,7000 $ (-8,0 % od cijene) propala bi jedna njihova oklada na rast za WIF.", "Around $0.7000 (-8.0% from the price) one of their bets on a rise of WIF would fail."),
                          (3, "od cijene) propale bi 3 njihove oklade na rast za WIF.", "from the price) 3 of their bets on a rise of WIF would fail."),
                          (12, "od cijene) propalo bi 12 njihovih oklada na rast za WIF.", "from the price) 12 of their bets on a rise of WIF would fail."),
                          (21, "od cijene) propala bi 21 njihova oklada na rast za WIF.", "from the price) 21 of their bets on a rise of WIF would fail."),
                          (None, "od cijene) propala bi najveća hrpa njihovih oklada na rast za WIF.", "from the price) the largest pile of their bets on a rise of WIF would fail.")):
            for lang, w in (("hr", hr), ("en", en)):
                c = dodaci.card_kitovi(self.M(kitovi={"n_accounts": 9, "top": [], "coins": {"WIF": {"long_usd": 12e3, "short_usd": 0.0, "cl_long": {"px": .7, "usd": 12e3, "n": n, "dist": -.08}}}}), lang)
                self.assertIn(w, c["now"])
        self.assertIn("njihova oklada na pad za WIF", dodaci.card_kitovi(self.M(kitovi={"coins": {"WIF": {"long_usd": 0, "short_usd": 5e3, "cl_short": {"px": .9, "usd": 5e3, "n": 1, "dist": .1}}}}), "hr")["now"])

    def test_none_is_up_and_what_is_not_known_is_left_out(self):
        m = self.M(memes={k: {"oi_usd": 1e6, "chg24": -.03, "oi_prev": 1e6} for k in ("DOGE", "kPEPE", "WIF")}, stable={"total": [(NOW, 238e9)], "solana": []}, stable_dva=1)
        hr, en = T.cards(m, "hr"), T.cards(m, "en")
        self.assertIn("nijedan od 3 meme coina nije u plusu", hr["memes"]["line"])
        self.assertIn("none of the 3 meme coins is up", en["memes"]["line"])
        self.assertEqual((hr["stable"]["line"], hr["stable"]["sub"]), ("USDT-a i USDC-a ukupno ima 238 mlrd. $.", "stanje 4.12."))      # no "– u 30 dana · na Solani –"
        self.assertEqual(en["stable"]["line"], "There are $238B of USDT and USDC in all.")

    def test_the_exchange_we_read_has_no_name_in_the_texts(self):
        """28.12. (decided): in the texts it is "one large exchange". Its name stands in the public page's line of sources and where the numbers of several exchanges stand side by side."""
        from makrosit import dodaci
        from ui import makro_likv, makro_odb, makro_signali, makro_top30, vijestistr
        self.assertIs(dodaci.TX, T.TX)                                                    # the whales and the other added cards are in it too
        def tekstovi(x, put=""):
            if isinstance(x, dict):
                for k, v in x.items():
                    yield from tekstovi(v, f"{put}.{k}")
            elif isinstance(x, (list, tuple)):
                for v in x:
                    yield from tekstovi(v, put)
            elif isinstance(x, str):
                yield put, x
        nade = {f"{m.__name__.split('.')[-1]}{p}" for m, t in ((T, T.TX), (T, T.STATE), (T, T.REASON), (makro_signali, makro_signali.TX), (makro_top30, makro_top30.TX),
                                                             (makro_odb, makro_odb.TX), (makro_likv, makro_likv.TX), (vijestistr, vijestistr.T)) for p, x in tekstovi(t) if "yperliquid" in x}
        self.assertEqual(nade, {f"{m}.{lang}.{k}" for lang in ("hr", "en") for m, k in (("makro_signali", "src"), ("makro_odb", "src"))})

    def test_a_card_says_what_was_read(self):
        """28.12., cards that stay with the new sources: no reason for a move, no advice, no frightening, nothing about meme coins that nobody measured."""
        from makrosit import dodaci
        self.assertIs(dodaci.TX, T.TX)                                                    # the texts of the whales, the walls and the day's move are put in by it
        bad = {"hr": ("zato što", "zbog", " jer ", "u panici", "najopasnij", "stradaju", "vjetar u leđa", "altcoin sez", "novac ide", "podloga koja", "ne jurite", "držite manje", "najgore prođu"),
               "en": ("because", "due to", "in panic", "most dangerous", "suffer", "tailwind", "altcoin seasons", "money is moving", "backdrop meme", "do not chase", "keep positions", "worst of it")}
        for lang, rijeci in bad.items():
            for k in ("funding", "fcoins", "memes", "oi", "stable", "fng", "dom", "spx", "kitovi", "zidovi", "pomak"):
                t = json.dumps(T.TX[lang][k], ensure_ascii=False).lower()
                for w in rijeci:
                    self.assertNotIn(w, t, (lang, k))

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
        self.assertIn("ondje je oklada na pad traženija", c["now"])       # 28.12.: what the fee shows, not how many people bet nor what "can potentially" follow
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
            self.assertEqual((s["text"].split(". ")[0], s["reasons"]), ({       # 28.12.: two of its signs in the sentence, none listed under it a second time
                "en": "On one large exchange those who bet on a rise in Bitcoin pay more than usual, and more small traders than usual bet on a rise",
                "hr": "Na jednoj velikoj burzi oni koji se klade na rast Bitcoina plaćaju više nego inače, a na rast se kladi više malih tradera nego inače"}[lang], []))
        self.assertIn("higher than 24 hours ago", T.summary(hot, "en")["paragraph"])
        self.assertIn("više nego prije 24 sata", T.summary(hot, "hr")["paragraph"])
        fear = self.M(funding={"BTC": {"okx": -0.0001}}, funding_hist={"BTC": hist},
                      fng=[(NOW // D * D, 10, "Extreme Fear")], ls=self.hist([1.5] * 31))
        self.assertEqual(T.summary(fear, "en")["state"], "washed")
        # 28.12.: "leverage washed out" needs a low open interest; a low fear index alone is only fear, also when more is bet than usual
        def karta(lv):
            return {"level": lv, "line": "x"}
        for oi, hr, en in (("low", "Strah, manje oklada nego inače", "Fear, fewer bets than usual"), ("normal", "Strah na tržištu", "Fear in the market"), ("high", "Strah na tržištu", "Fear in the market")):
            cs = {"fng": karta("low"), "funding": karta("normal"), "oi": karta(oi), "ls": karta("normal")}
            for lang, w in (("hr", hr), ("en", en)):
                s = T.summary({"btc": {}}, lang, cs)
                self.assertEqual((s["state"], s["label"]), ("washed", w))
                self.assertEqual("posuđenim novcem" in s["text"] or "borrowed money" in s["text"], oi == "low")
        # 28.12.: the same state is also reached without fear (few open bets, a lower fee, shorts that pay); then no word about fear. And a lower fee is told as a fee: when more bets are
        # open than usual (third row) there are also more on a rise, and "fewer people bet on a rise" stood above the card that said so
        for fng, oi, fund, hr, en in (("normal", "low", "low", "Manje oklada nego inače", "Fewer bets than usual"),
                                      ("normal", "normal", "low", "Niža naknada za oklade na rast", "A lower fee for bets on a rise"),
                                      ("normal", "high", "low", "Niža naknada za oklade na rast", "A lower fee for bets on a rise"),
                                      ("normal", "high", "neg", "Plaćaju oni koji se klade na pad", "Those who bet on a fall pay"),
                                      ("low", "low", "low", "Strah, manje oklada nego inače", "Fear, fewer bets than usual")):
            cs = {"fng": karta(fng), "funding": karta(fund), "oi": karta(oi), "ls": karta("low")}
            for lang, w in (("hr", hr), ("en", en)):
                s = T.summary({"btc": {}}, lang, cs)
                self.assertEqual((s["state"], s["label"]), ("washed", w))
                self.assertEqual(any(x in s["text"].lower() for x in ("strah", "fear")), fng == "low", s["text"])
                self.assertEqual("manje je nego" in s["text"] or "ewer bets" in s["text"], oi == "low", s["text"])
                if fng != "low":                                                            # seen on the screen: the text said a sign, and the list under it said it once more
                    self.assertEqual(s["reasons"], [])
        s = T.summary({"btc": {}}, "hr", {"fng": karta("normal"), "funding": karta("low"), "oi": karta("high"), "fcoins": karta("neg")})
        self.assertEqual((s["text"], s["reasons"]), ("Oni koji se klade na rast Bitcoina plaćaju manje nego inače, a na nekoliko meme coina plaćaju oni koji se klade na pad. "
                                                     "Iz toga se ne može pouzdano reći kamo cijena ide.", []))
        s = T.summary({"btc": {}}, "en", {"fng": karta("normal"), "funding": karta("neg"), "oi": karta("low"), "fcoins": karta("neg")})      # the sign of the name first, two in all
        self.assertEqual((s["label"], s["text"].split(". ")[0]), ("Fewer bets than usual", "Fewer bets with borrowed money are open than usual, and those who bet on a fall in Bitcoin pay those who bet on a rise"))
        s = T.summary({"btc": {}}, "hr", {"fng": karta("normal"), "fcoins": karta("neg"), "ls": karta("low")})        # nothing about Bitcoin's fee was read
        self.assertEqual((s["label"], s["text"].split(".")[0]), ("Plaćaju oni koji se klade na pad", "Na nekoliko meme coina plaćaju oni koji se klade na pad, a na jednoj velikoj burzi na pad se kladi "
                                                                                                     "više malih tradera nego inače"))
        # the other side of it: a higher fee is a fee too, and many bets are many only when the open ones were counted
        for znak, hr, en in (({"funding": "high"}, "Skuplje oklade na rast", "Bets on a rise cost more"), ({"funding": "high", "oi": "high"}, "Puno oklada na rast", "Many bets on a rise"),
                             ({"fcoins": "high", "fng": "high"}, "Puno rizika na tržištu", "A lot of risk in the market"), ({"oi": "high", "fng": "high"}, "Puno rizika na tržištu", "A lot of risk in the market")):
            cs = {**{k: karta("normal") for k in ("fng", "funding", "oi")}, **{k: karta(v) for k, v in znak.items()}}
            for lang, w in (("hr", hr), ("en", en)):
                s = T.summary({"btc": {}}, lang, cs)
                self.assertEqual((s["state"], s["label"]), ("overheated", w))
                self.assertEqual("više je nego inače" in s["text"] or "are open than usual" in s["text"], znak == {"funding": "high", "oi": "high"}, s["text"])
        for znak, hr, en in (({"dxy": "high", "dom": "high"}, "Pritisak izvan kripta", "Pressure from outside crypto"),
                             ({"spx": "low", "stable": "low"}, "Pritisak izvan kripta", "Pressure from outside crypto"),
                             ({"dom": "high", "stable": "low", "dxy": "normal"}, "Oprez na tržištu", "A cautious market")):
            cs = {**{k: karta(v) for k, v in znak.items()}, "fng": karta("normal")}
            for lang, w in (("hr", hr), ("en", en)):
                s = T.summary({"btc": {}}, lang, cs)
                self.assertEqual((s["state"], s["label"], len(s["reasons"])), ("riskoff", w, 2))
                self.assertEqual("izvan" in s["text"] or "outside" in s["text"], hr == "Pritisak izvan kripta")
        from ui import makrosit
        for w in ("forced selling is mostly done", "wait for buyers", "prisilne prodaje su uglavnom", "da se kupci vrate"):
            self.assertNotIn(w, json.dumps([makrosit.T, makrosit.EDU], ensure_ascii=False))    # the same claim, lower on the page
        # 25.12.: the state says what happened, never that a bottom is near or what to do (the page itself says a bottom
        # cannot be told)
        for lang, says, never in (("en", "That does not reliably tell where the price goes next.",
                                   ("ottom", "behind us", "wait for", "meme coin")),
                                  ("hr", "Iz toga se ne može pouzdano reći kamo cijena ide.",
                                   ("dno", "iza nas", "pričekajte", "meme coin"))):
            s = T.summary(fear, lang)
            self.assertTrue(s["paragraph"].endswith(says), s["paragraph"])
            for w in never:
                self.assertNotIn(w, s["paragraph"])
        calm = self.M(funding={"BTC": {"okx": 0.00009}}, funding_hist={"BTC": hist},
                      fng=[(NOW // D * D, 50, "Neutral")], ls=self.hist([1.0 + (i % 7) / 10 for i in range(31)]))
        s = T.summary(calm, "hr")
        self.assertEqual(s["state"], "calm")
        self.assertTrue(1 <= len(s["reasons"]) <= 3)      # the calm readings themselves
        # 28.12.: a state says what was read: nothing about meme coins that nobody measured, nor where money goes, nor who is selling
        for lang, bad in (("en", ("eme coin", "money is moving", "are selling", "riskiest", "crowded", "usual care", "often end")),
                          ("hr", ("eme coin", "novac ide", "prodaju", "najrizičnij", "prenapučen", "oprez", "često završ"))):
            for w in bad:
                self.assertNotIn(w, json.dumps(T.STATE[lang], ensure_ascii=False))
                self.assertNotIn(w, json.dumps([x for (k, _lv), x in T.REASON[lang].items() if k != "fcoins"], ensure_ascii=False))
        self.assertEqual(set(T.REASON["en"]), set(T.REASON["hr"]))
        self.assertIsNone(T.summary(self.M(), "en"))   # too little data: no state at all

    def test_formats(self):
        self.assertEqual(T.pct(0.000046, "en", 4), "+0.0046%")
        self.assertEqual(T.pct(0.000046, "hr", 4), "+0,0046 %")
        self.assertEqual(T.pct(-0.00001, "en", 1), "+0.0%")
        self.assertEqual(T.usd(13.6e9, "en"), "$13.6B")
        self.assertEqual(T.usd(13.6e9, "hr"), "13,6 mlrd. $")
        for v, hr, en in ((999.94e6, "999,9 mil. $", "$999.9M"), (999.97e6, "1,0 mlrd. $", "$1.0B"), (-999.97e6, "-1,0 mlrd. $", "-$1.0B"), (999_400, "999 tis. $", "$999k"),
                          (999_600, "1,0 mil. $", "$1.0M"), (999.4, "999 $", "$999"), (999.6, "1 tis. $", "$1k")):
            self.assertEqual((T.usd(v, "hr"), T.usd(v, "en")), (hr, en))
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
            for k in ("funding", "fcoins", "memes", "oi", "ls", "cbp", "dvol", "stable", "fng", "dom", "dxy",
                      "us10y", "spx", "ff"):
                self.assertIn(f"id={k}>", html, k)
            # 8.12. (audit 7.12., proposal 11): the static line / column charts are no longer drawn; each is one line
            # with its numbers (tests/test_makrosit_trziste_offline.py checks the four-tab chart that replaces them)
            self.assertEqual(html.count("class=lc>"), 0)
            self.assertGreaterEqual(html.count("<p class=mfact>"), 10)
            self.assertIn("class=ms-dr", html)                     # diverging bars (funding per coin)
            self.assertNotIn("id=liq>", html)                     # 28.12.: the sums per exchange are gone
            self.assertIn("class=sc>", html)                       # the Fear & Greed scale
            self.assertIn(U.T[lang]["explain"], html)               # the clearly marked expander
            # + the correlations, the bounces, 25.12. the signs and "who pushes the price"
            self.assertEqual(html.count("<details class=mx>"), len(cs) + 4)
            self.assertIn("id=g-znak", html)
            self.assertIn("id=g-gura", html)
            self.assertIn("id=g-odb", html)
            self.assertEqual(html.count("id=g-likv>"), 1)           # 28.12.: what accounts publish, in place of the map
            self.assertEqual(html.count("<section class='msc lq'>"), 2)
            self.assertNotIn("lkv", html)
            self.assertEqual(html.count("<details class=edu>"), 7)  # "How the market really works"
            self.assertIn(U.T[lang]["g_edu"], html)
            self.assertIn(U.T[lang]["today"], html)
            self.assertLess(len(html.encode()), 250_000)
            self.assertNotIn("<script src", html)                   # no external JS
            main = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html.split("<main", 1)[1], flags=re.S)
            text = re.sub(r"<[^>]+>", " ", main)
            for bad in LEAKS:
                self.assertNotIn(bad, text, bad)
            self.assertNotRegex(text, r"\$0\.00(?!\d)")                 # 28.12.: a coin may cost $0.0015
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
            self.assertEqual(set(cs), {"funding", "fcoins", "memes", "oi", "ls", "cbp", "dvol", "stable",
                                       "fng", "dom", "dxy", "us10y", "spx", "ff", "kitovi", "zidovi"})
            for k, c in cs.items():
                self.assertTrue(c["line"] and c["what"] and c["now"] and c["means"], k)
            for k in ("funding", "oi", "ls", "cbp", "dvol", "stable", "dxy", "spx"):
                self.assertTrue(any(x["t"] in ("line", "cols") and len(x["pts"]) >= 20 for x in cs[k]["charts"]), k)
            self.assertTrue(cs["dom"]["note"])        # one reading of dominance: history still being collected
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
        for k in ("funding", "memes", "oi", "ls", "cbp"):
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
                self.assertEqual(r["wide_open"], [], r)        # 8.12.: with "More" open nothing sticks out either
                self.assertTrue(r["more"], r)


# ---------- 5.12.: max pain, whales, websockets, walls, correlations ------------------------------------------------------

class TestMaxPain(unittest.TestCase):
    def test_hand_computed(self):
        # pain(90) = puts 2x10 + 1x20 = 40; pain(100) = call 1x10 + put 1x10 = 20; pain(110) = calls 1x20 + 2x10 = 40
        self.assertEqual(C.max_pain({90: (1, 4), 100: (2, 2), 110: (5, 1)}), (100, 20))
        self.assertEqual(C.max_pain({100: (0, 3)}), (100, 0))
        self.assertIsNone(C.max_pain({100: (0, 0)}))

    def test_expiries_weekly_and_monthly(self):
        mp = C.options_maxpain(option_book("BTC"), NOW)
        self.assertEqual([e["kind"] for e in mp["exp"]], ["weekly", "monthly"])     # the past 27 Nov is left out
        self.assertEqual(time.strftime("%Y-%m-%d %H", time.gmtime(mp["exp"][0]["ts"])), "2026-12-11 08")
        self.assertEqual(time.strftime("%Y-%m-%d", time.gmtime(mp["exp"][1]["ts"])), "2026-12-25")
        self.assertEqual(mp["exp"][0]["strike"], 50000.0)                         # symmetric book: the middle strike
        self.assertAlmostEqual(mp["index"], 50500.0)
        # an expiry within the hour is not "next"
        self.assertEqual(C.options_maxpain(option_book("BTC"), calendar.timegm((2026, 12, 11, 7, 30, 0)))["exp"][0]
                         ["kind"], "monthly")


class TestKitovi(unittest.TestCase):
    def test_leaderboard_stream_any_chunk(self):
        from makrosit import kitovi as K
        raw = fx("hl_leaderboard.json")
        rows = json.loads(raw)["leaderboardRows"]
        by_val = [r["ethAddress"] for r in sorted(rows, key=lambda r: -float(r["accountValue"]))]
        for chunk in (37, 500, 1 << 18):
            got = K.leaderboard_top(io.BytesIO(raw), top_value=2, top_volume=2, n_max=4, chunk=chunk)
            self.assertEqual(got[:2], by_val[:2], chunk)
            self.assertEqual(len(got), 4)
            self.assertEqual(len(set(got)), 4)

    def test_positions_and_distance(self):
        from makrosit import kitovi as K
        pos = K.positions(hl_state("0x00000000000000000000000000000000000000a1"), "0xabc")
        coins = {p["coin"] for p in pos}
        self.assertIn("WIF", coins)
        self.assertNotIn("XRP", coins)        # not a tracked coin
        self.assertNotIn("kPEPE", coins)      # 12 $: dust
        wif = next(p for p in pos if p["coin"] == "WIF")
        self.assertEqual(wif["side"], "long")
        self.assertAlmostEqual(wif["mark"], 0.8)                           # positionValue / |szi|
        self.assertAlmostEqual(K.liq_distance(wif), 0.79 / 0.8 - 1)          # 0xa1: i = 1, liq 0.79
        self.assertIsNone(K.liq_distance({"liq": None, "mark": 1.0}))

    def test_aggregate_clusters(self):
        from makrosit import kitovi as K
        mk = lambda side, usd, liq: {"coin": "WIF", "side": side, "usd": usd, "liq": liq, "mark": 1.0, "entry": 1.0,
                                     "lev": 5, "addr": "0x" + "1" * 40}
        ag = K.aggregate([mk("long", 100e3, 0.90), mk("long", 300e3, 0.905), mk("long", 50e3, 0.70),
                          mk("short", 80e3, 1.2), mk("long", 10e3, 1.1)], 3)   # a long liquidated ABOVE: skipped
        w = ag["coins"]["WIF"]
        self.assertEqual((w["n_long"], w["n_short"]), (4, 1))
        self.assertAlmostEqual(w["cl_long"]["px"], (100e3 * 0.90 + 300e3 * 0.905) / 400e3)
        self.assertAlmostEqual(w["cl_long"]["usd"], 400e3)
        self.assertLess(w["cl_long"]["dist"], 0)
        self.assertAlmostEqual(w["cl_short"]["px"], 1.2)
        self.assertEqual(ag["top"][0]["addr"], "0x1111…1111")


class FakeSock:
    def __init__(self, chunks):
        self.chunks, self.sent = list(chunks), []

    def recv(self, n):
        if not self.chunks:
            return b""
        c = self.chunks.pop(0)
        if isinstance(c, Exception):
            raise c
        return c

    def sendall(self, b):
        self.sent.append(bytes(b))

    def close(self):
        pass


class TestWebsocket(unittest.TestCase):
    def test_frames_roundtrip(self):
        from makrosit import wsliq as W
        for n in (0, 5, 125, 126, 300, 65535, 65536, 70000):
            data = bytes(range(256)) * (n // 256 + 1)
            data = data[:n]
            f = W.encode_frame(data, W.OP_BIN, mask=True, mask_key=b"\x01\x02\x03\x04")
            fin, op, payload, used = W.decode_frame(bytearray(f))
            self.assertEqual((fin, op, payload, used), (True, W.OP_BIN, data, len(f)), n)
            self.assertIsNone(W.decode_frame(bytearray(f[:-1])) if n else None)
        f = W.encode_frame("hi", mask=False)
        self.assertEqual(f, b"\x81\x02hi")
        self.assertEqual(W.encode_frame("hi", mask_key=b"\0\0\0\0")[:2], b"\x81\x82")   # the mask bit is set
        with self.assertRaises(W.FrameError):
            W.decode_frame(bytearray(b"\x89\x7e\x00\xff" + b"x" * 255))               # a ping of 255 bytes

    def test_handshake_ping_fragments_close(self):
        from makrosit import wsliq as W
        state = {}

        def factory(url, timeout):
            s = FakeSock([])
            orig = s.sendall

            def sendall(b):
                orig(b)
                if b.startswith(b"GET "):
                    key = re.search(rb"Sec-WebSocket-Key: (\S+)", b).group(1).decode()
                    s.chunks += [b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n",
                                 f"Connection: Upgrade\r\nSec-WebSocket-Accept: {W.accept_key(key)}\r\n\r\n".encode()
                                 + W.encode_frame(b"p1", W.OP_PING, mask=False)
                                 + W.encode_frame("hel", W.OP_TEXT, mask=False, fin=False),
                                 W.encode_frame("lo", W.OP_CONT, mask=False),
                                 W.encode_frame(b"\x03\xe8", W.OP_CLOSE, mask=False)]
            s.sendall = sendall
            state["s"] = s
            return s
        ws = W.WS("wss://stream.example/ws", sock_factory=factory)
        self.assertIn(b"GET /ws HTTP/1.1", state["s"].sent[0])
        self.assertEqual(ws.recv(), "hello")                                   # two fragments, a ping in between
        pong = W.decode_frame(bytearray(state["s"].sent[1]))
        self.assertEqual(pong[1:3], (W.OP_PONG, b"p1"))                       # the ping answered
        self.assertTrue(state["s"].sent[1][1] & 0x80)                         # client frames are masked
        with self.assertRaises(ConnectionError):
            ws.recv()                                                          # the close frame

    def test_bad_accept_refused(self):
        from makrosit import wsliq as W

        def factory(url, timeout):
            return FakeSock([b"HTTP/1.1 101 OK\r\nSec-WebSocket-Accept: wrong\r\n\r\n"])
        with self.assertRaises(ConnectionError):
            W.WS("wss://x/ws", sock_factory=factory)

    def test_parsers_sides(self):
        from makrosit import wsliq as W
        # Binance !forceOrder@arr (docs shape): SELL = a long was liquidated
        bn = {"e": "forceOrder", "E": 1796370815123, "o": {"s": "1000PEPEUSDT", "S": "SELL", "o": "LIMIT", "f": "IOC",
              "q": "100000", "p": "0.0101", "ap": "0.0100", "X": "FILLED", "l": "100000", "z": "100000",
              "T": 1796370815000}}
        self.assertEqual(W.parse_binance(json.dumps(bn)), [(1796370815, "PEPE", "long", 1000.0)])
        bn["o"].update(S="BUY", s="XYZUSDT")
        self.assertEqual(W.parse_binance(bn)[0][1:3], ("OTHER", "short"))
        # Bybit allLiquidation (the real message of 5.12.): S "Buy" = a long was liquidated
        by = {"topic": "allLiquidation.BTCUSDT", "type": "snapshot", "ts": 1796482461257,
              "data": [{"T": 1796482460806, "s": "BTCUSDT", "S": "Buy", "v": "0.005", "p": "42873.90"},
                       {"T": 1796482460906, "s": "BTCUSDT", "S": "Sell", "v": "1", "p": "43000"}]}
        ev = W.parse_bybit(json.dumps(by))
        self.assertEqual([(c, s) for _t, c, s, _u in ev], [("BTC", "long"), ("BTC", "short")])
        self.assertAlmostEqual(ev[0][3], 0.005 * 42873.90)
        self.assertEqual(W.parse_bybit('{"success":true,"op":"subscribe"}'), [])
        self.assertEqual(len(W.bybit_subscribe()), 2)                                    # 15 topics, 10 per request

    def test_hourly_sums_and_flush(self):
        from makrosit import wsliq as W
        tmp = tempfile.mkdtemp()
        try:
            con = C.connect(os.path.join(tmp, "m.db"))
            agg = W.HourAgg("binance")
            h = NOW // H * H
            agg.add([(h + 5, "BTC", "long", 100.0), (h + 50, "BTC", "short", 40.0), (h + 60, "BTC", "long", 500.0),
                     (h + H + 1, "SOL", "long", 7.0), (h + 2, "BTC", "long", -3.0), (h + 3, "BTC", "long", 1e12)])
            agg.connected(h + H - 100, h + H + 50)
            s, cov = agg.take()
            self.assertEqual(s[(h, "BTC")], [600.0, 40.0, 3, 500.0, "long"])   # broken numbers left out
            self.assertEqual(cov, {h: 100.0, h + H: 50.0})
            self.assertEqual(agg.take(), ({}, {}))                               # emptied: memory stays flat
            W.flush(con, "binance", s, cov)
            W.flush(con, "binance", {(h, "BTC"): [10.0, 0.0, 1, 900.0, "short"]}, {h: 3600.0})
            r = con.execute("SELECT long_usd, short_usd, n, max_usd, max_side FROM liq_x WHERE hour=? AND coin='BTC'",
                            (h,)).fetchone()
            self.assertEqual(r, (610.0, 40.0, 4, 900.0, "short"))
            self.assertEqual(con.execute("SELECT secs FROM liq_cov WHERE hour=?", (h,)).fetchone()[0], 3600.0)
            con.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_reconnect_with_backoff(self):
        from makrosit import wsliq as W

        class Stop:
            def __init__(self):
                self.waits = []

            def is_set(self):
                return False

            def wait(self, s):
                self.waits.append(s)

        msgs = [json.dumps({"topic": "allLiquidation.SOLUSDT", "data": [{"T": NOW * 1000, "s": "SOLUSDT",
                                                                          "S": "Sell", "v": "2", "p": "50"}]})]

        class Conn:
            n = 0

            def __init__(self, url):
                Conn.n += 1
                if Conn.n <= 2:
                    raise ConnectionError("odbijeno")
                self.q, self.sent = list(msgs), []

            def send(self, m, *a):
                self.sent.append(m)

            def recv(self):
                if self.q:
                    return self.q.pop(0)
                raise ConnectionError("veza zatvorena")

            def ping(self):
                pass

            def close(self):
                pass
        agg, stop = W.HourAgg("bybit"), Stop()
        clock = iter(range(0, 10000, 1)).__next__
        W.listen("bybit", agg, stop, connect=Conn, log=None, clock=lambda: float(clock()), max_conns=3)
        self.assertEqual(Conn.n, 3)
        self.assertEqual(len(stop.waits), 3)
        self.assertLess(stop.waits[0], stop.waits[1])                     # 1 s, then 2 s (+ jitter)
        s, _cov = agg.take()
        self.assertEqual(s[(NOW // H * H, "SOL")][:3], [0.0, 100.0, 1])     # Sell = a short was liquidated
        b = W.Backoff(rnd=lambda: 0.0)
        self.assertEqual([b.next() for _ in range(11)][-3:], [256.0, 300.0, 300.0])
        b.reset()
        self.assertEqual(b.next(), 1.0)


class TestZidovi(unittest.TestCase):
    def test_walls(self):
        from makrosit import zidovi as Z
        self.assertEqual(Z.nice_step(0.22), 0.2)
        self.assertEqual(Z.nice_step(4.1), 5)
        books = {"a": ([(99.9, 10), (95.1, 1000), (80, 5000)], [(100.1, 10), (104.9, 500)]),
                 "b": ([(99.8, 10), (95.05, 500)], [(100.2, 10), (104.95, 100), (130, 9999)])}
        w = Z.walls(books, n=2)
        self.assertAlmostEqual(w["mid"], 100.0)
        self.assertEqual(w["step"], 0.5)
        self.assertAlmostEqual(w["bid"][0]["usd"], 95.1 * 1000 + 95.05 * 500)      # both exchanges in one bin
        self.assertEqual(w["bid"][0]["top_ex"], "a")
        self.assertLess(w["bid"][0]["dist"], -0.04)
        self.assertGreater(w["ask"][0]["dist"], 0.04)
        self.assertTrue(all(abs(x["dist"]) <= 0.1 for x in w["bid"] + w["ask"]))   # 80 and 130: outside +-10 %
        self.assertAlmostEqual(w["depth"]["bid"]["2"], 99.9 * 10 + 99.8 * 10)
        self.assertIsNone(Z.walls({"a": ([], [])}))

    def test_parse_books(self):
        from makrosit import zidovi as Z
        for ex, name in (("binance", "book_binance.json"), ("okx", "book_okx.json"),
                         ("coinbase", "book_coinbase.json"), ("kraken", "book_kraken.json")):
            b, a = Z.parse_book(ex, json.loads(fx(name)))
            self.assertGreater(len(b), 50, ex)
            self.assertLess(max(p for p, _q in b), min(p for p, _q in a), ex)
        with self.assertRaises(ValueError):
            Z.parse_book("okx", {"code": "51000", "data": []})


class TestKorelacije(unittest.TestCase):
    def series(self, n, f, seed=1):
        import random
        rnd = random.Random(seed)
        return {i * D: f(i, rnd) for i in range(n)}

    def test_spearman_and_ranks(self):
        from makrosit import korelacije as K
        self.assertEqual(K.ranks([10, 20, 20, 5]), [2.0, 3.5, 3.5, 1.0])
        self.assertAlmostEqual(K.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(K.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)
        self.assertIsNone(K.spearman([1, 1, 1], [1, 2, 3]))

    def test_known_sign_and_too_few(self):
        from makrosit import korelacije as K
        x = self.series(120, lambda i, r: r.gauss(0, 1))
        y_pos = {d: 0.8 * v + 0.3 * __import__("random").Random(d).gauss(0, 1) for d, v in x.items()}
        y_neg = {d: -v for d, v in y_pos.items()}
        p = K.pair_stats(x, y_pos, b=300)
        self.assertTrue(p["robust"])
        self.assertGreater(p["rho"], 0.5)
        self.assertGreater(p["lo"], 0)
        q = K.pair_stats(x, y_neg, b=300)
        self.assertTrue(q["robust"])
        self.assertLess(q["rho"], -0.5)
        few = K.pair_stats({d: v for d, v in list(x.items())[:K.MIN_N - 1]}, y_pos, b=50)
        self.assertEqual((few["rho"], few["robust"], few["n"]), (None, False, K.MIN_N - 1))
        noise = K.pair_stats(x, self.series(120, lambda i, r: r.gauss(0, 1), seed=99), b=300)
        self.assertFalse(noise["robust"])

    def test_unstable_halves_not_robust(self):
        from makrosit import korelacije as K
        x = self.series(100, lambda i, r: r.gauss(0, 1))
        y = {d: (v if d < 50 * D else -v) * 3 + 0.01 for d, v in x.items()}   # the link flips half way
        self.assertFalse(K.pair_stats(x, y, b=200)["robust"])

    def test_no_future_leakage(self):
        from makrosit import korelacije as K
        btc = {i * D: 100.0 + i for i in range(60)}
        mk = {"btc": btc, "sol": dict(btc), "fng": {d: 50.0 for d in btc}, "memevol": {d: 1e8 + d for d in btc}}
        rows1, cols1, _ = K.build(NOW, mk, {}, {d: 0.1 for d in btc}, {})
        later = dict(btc)
        for d in later:
            if d > 40 * D:
                later[d] *= 3        # a different future
        rows2, cols2, _ = K.build(NOW, {**mk, "btc": later, "sol": later}, {}, {d: 0.1 for d in btc}, {})
        for k in rows1:
            self.assertEqual({d: v for d, v in rows1[k].items() if d <= 40 * D},
                             {d: v for d, v in rows2[k].items() if d <= 40 * D}, k)
        for k in ("btc0", "btc_p3"):        # same-day / past returns: known by the end of day d
            self.assertEqual({d: v for d, v in cols1[k].items() if d <= 40 * D},
                             {d: v for d, v in cols2[k].items() if d <= 40 * D}, k)
        self.assertNotEqual(cols1["btc_f3"][39 * D], cols2["btc_f3"][39 * D])  # the forward target does change
        self.assertNotIn(59 * D, cols1["btc_f3"])                              # no target without 3 future closes
        # the contrarian tags use only the mood's own past: changing later days never re-tags an earlier one
        inf = self.series(80, lambda i, r: r.gauss(0, 1))
        fwd = {d: 0.0 for d in inf}
        a = K.contrarian(inf, fwd, b=10)
        inf2 = {d: (v if d <= 50 * D else v + 100) for d, v in inf.items()}
        b = K.contrarian({d: v for d, v in inf2.items() if d <= 50 * D}, fwd, b=10)
        c = K.contrarian({d: v for d, v in inf.items() if d <= 50 * D}, fwd, b=10)
        self.assertEqual(b, c)
        self.assertGreaterEqual(a["n_ext"], b["n_ext"])

    def test_contrarian_finds_weaker_returns(self):
        from makrosit import korelacije as K
        inf = self.series(160, lambda i, r: r.gauss(0, 1), seed=5)
        fwd = {d: (-0.05 if v > 0.9 else 0.01) + 0.002 * ((d // D) % 3) for d, v in inf.items()}
        out = K.contrarian(inf, fwd, b=300)
        self.assertTrue(out["robust"])
        self.assertLess(out["diff"], 0)

    def test_mood_days_from_calls(self):
        from makrosit import korelacije as K
        day = 20 * D
        calls = [{"id": i, "asset": "BTC", "handle": f"h{i}", "ts": day + 100 + i, "direction": "up" if i < 6 else
                  "down", "conditional": 0, "withdraws": None, "promo": 0, "unclear": 0, "confidence": "high"}
                 for i in range(8)]
        calls.append({**calls[0], "id": 99, "ts": day + D + 5, "direction": "down"})   # the next day: not in day 20
        inf, inf_w = K.mood_days(calls, [], [day, day + D], 5)
        self.assertAlmostEqual(inf[day], (6 - 2) / 8)
        self.assertNotIn(day + D, inf)                                          # one account: too few
        self.assertAlmostEqual(inf_w[day], (6 - 2) / 8)                         # no outcomes: equal weights

    def test_view_and_page_section(self):
        from makrosit import dodaci, korelacije as K
        pairs = {f"{r}|{c}": {"n": 10, "rho": None, "robust": False} for r in K.ROWS for c in K.COLS
                 if (r, c) not in K.SAME}
        M = {"now": NOW, "korel": {"pairs": pairs, "concl": [], "inf_days": 10, "inf_last": NOW - 30 * D}}
        v = dodaci.korel_view(M, "hr", infl_public=False)
        self.assertIn("premalo podataka", " ".join(v["notes"]).lower())
        self.assertTrue(any("ne prikupljaju" in n for n in v["notes"]))         # honest about the stopped feed
        self.assertNotIn("/hr/makro-influenceri", [h for h, _n in v["links"]])   # their pages are off
        self.assertIn("/hr/makro-influenceri", [h for h, _n in dodaci.korel_view(M, "hr", True)["links"]])
        pairs["inf|btc_f3"] = {"n": 64, "rho": -0.41, "robust": True, "strong": True}
        M["korel"]["concl"] = [{"key": "inf|btc_f3", "sign": -1, "n": 64, "strong": True},
                               {"key": "contra", "sign": -1, "n": 70, "strong": False}]
        for lang, want in (("hr", "Kad su makro influenceri bili optimističniji, Bitcoin je u iduća 3 dana češće išao slabije (na 64 dana, dosta pouzdano)"),
                           ("en", "When the macro influencers were more bullish, Bitcoin more often did worse over the next 3 days (64 days, fairly reliable)")):
            html = U.korel_html(lang, M)
            self.assertIn(want, html)
            self.assertIn("kc kok", html)                                       # the one reliable square coloured
            self.assertEqual(html.count("kc gr"), 0)
            text = re.sub(r"<[^>]+>", " ", html)
            for bad in ("MIN_N", "0.35", "99 %", "99%", "bootstrap", "ALPHA", "Spearman"):
                self.assertNotIn(bad, text, bad)
        self.assertEqual(U.korel_html("hr", {"now": NOW}), "")
        for lang, sada in (("hr", r"\b(raste|pada|ide|jača)\b"), ("en", r"\b(rises|falls|does|grows|strengthens|is|are)\b")):      # 28.12.: a count of the past, never a rule
            t = dodaci.KOR[lang]
            for w in [*t["when"].values(), *(x for e in t["eff"].values() for x in e)]:
                self.assertNotRegex(w, sada)


def esc_(s):
    from ui.html import esc
    return esc(s)


if __name__ == "__main__":
    unittest.main()
