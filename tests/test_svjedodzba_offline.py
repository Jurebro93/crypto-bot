"""21.12. (značajke, svjedodzba): the influencer report card. What happened to a token 1 hour, 1 day and 7 days after
an account's first call, and the dated, sourced "listed by Bubblemaps" fact.

Step 0: the night job's name never gets the paid CoinGecko key. Step 1: kol/tjedan.py (the 7-day measurement, its own
small file, free GeckoTerminal only). Step 2: ui/svjedodzba.py (helpers, card, column, mark). Steps 3 and 4: the public
and the app profile. No network, no key, no AI call.

    python3 -m unittest tests.test_svjedodzba_offline
"""
import os
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from event_calendar import http  # noqa: E402
from kol import store as kstore, tjedan as T  # noqa: E402
from ui import kolstats as KS, svjedodzba as S  # noqa: E402
from veliki import store as vstore  # noqa: E402

GT = "https://api.geckoterminal.com/api/v2/networks/solana/pools/P1/ohlcv/hour?aggregate=1&limit=1000"
DAY0 = 1797724800   # 2026-12-20 00:00 UTC
NOW = DAY0 + 3600    # 02:00 in Zagreb: inside the night window
D, H = 86400, 3600


def tok(name):
    return (name + "x" * 44)[:44]


def call(con, tid, token, handle, ts, p0=1.0, r1=0.1, r24=-0.2, mx=0.3, pre=0.0, src="kol_timeline", mcap=100000,
         bad=None, kind="call"):
    con.execute("INSERT INTO calls (tweet_id, token, symbol, handle, ts, kind, source, p0, r1h, r24h, max24, pre2h, "
                "bad, mcap0, url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (tid, token, token[:5], handle, ts, kind, src, p0, r1, r24, mx, pre, bad, mcap,
                 f"https://x.com/{handle}/status/{tid}"))


def pair(con, token, pool="auto"):
    con.execute("INSERT OR REPLACE INTO tokens (token, pair) VALUES (?, ?)",
                (token, ("P" + token[:8]) if pool == "auto" else pool))


def dexpair(token, pool, usd, chain="solana"):
    """A DexScreener pair in which `token` is the base token (the side GeckoTerminal's candles price)."""
    return {"chainId": chain, "pairAddress": pool, "baseToken": {"address": token},
            "quoteToken": {"address": "So11111111111111111111111111111111111111112"}, "liquidity": {"usd": usd}}


def hourly(first, last, close=2.0, vol=500.0):
    """Hourly candles with starts first..last (inclusive), oldest first."""
    first -= first % H
    return [(t, close, close, close, close, vol) for t in range(first, last + 1, H)]


def _cg_allow_before(st, job, now, cap=None, night=None):
    """cg_allow as it was on origin/main (7444c7f), copied: the edit may add a refusal for CG_NEVER and nothing else."""
    cap = http.cg_cap(now) if cap is None else cap
    n = st.get("n", 0)
    if n >= cap:
        return False, "dnevni strop"
    if job == "masovno":
        night = http.zagreb_night(now) if night is None else night
        if not night:
            return False, "masovno danju ide na besplatni GeckoTerminal"
        if (st.get("jobs") or {}).get("masovno", 0) >= int(http._env_f("CG_MASOVNO_NIGHT", 1000)):
            return False, "masovno: noćni strop ključa"
    limit = http.allowance(cap, now)
    if job in http.CG_BACKFILL:
        limit -= cap / 24 * max(http._env_f("CG_BACKFILL_RESERVE", 1.0), http._env_f("CG_RESERVE", 0.5))
    elif job not in http.CG_PRIORITY:
        limit -= cap / 24 * http._env_f("CG_RESERVE", 0.5)
    if n >= limit:
        return False, "satni dio potrošen"
    return True, ""


class BezPlacenogPoziva(unittest.TestCase):
    """Step 0: job "svjedodzba" stays on the keyless GeckoTerminal in every state of the day's budget."""

    ENV = ("COINGECKO_API_KEY", "COINGECKO_DEMO", "CG_GAP", "CG_DAILY_CALLS", "DATA_DIR", "CG_JOB", "CG_RESERVE",
           "CG_BACKFILL_RESERVE", "CG_MASOVNO_NIGHT")

    def setUp(self):
        self._env = {k: os.environ.get(k) for k in self.ENV}
        for k in self._env:
            os.environ.pop(k, None)
        self._tmp = tempfile.TemporaryDirectory()
        self._gate = http.GATE_DIR
        http.GATE_DIR = self._tmp.name
        self.now = DAY0 + 23 * 3600 + 1800   # 23:30 UTC: the whole day's budget is open
        self._p = mock.patch.object(http, "_now", return_value=self.now)
        self._p.start()
        http.set_cg_job("svjedodzba")

    def tearDown(self):
        self._p.stop()
        http.set_cg_job(None)
        http.GATE_DIR = self._gate
        self._tmp.cleanup()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_job_is_refused_in_every_state_of_the_day(self):
        os.environ["COINGECKO_API_KEY"] = "CG-test"
        for hour in (0, 1, 3, 12, 23):
            for n in (0, 1, 100, 2999, 3000, 10**6):
                for cap in (None, 0, 1, 3000, 10**7):
                    for night in (None, True, False):
                        st = {"day": "x", "n": n, "jobs": {"svjedodzba": n}, "free": {}}
                        got = http.cg_allow(st, "svjedodzba", DAY0 + hour * 3600, cap, night)
                        self.assertEqual(got, (False, "samo besplatni GeckoTerminal"))

    def test_route_and_gate_stay_keyless_with_a_key_set(self):
        os.environ["COINGECKO_API_KEY"] = "CG-test"
        for demo in (None, "1"):
            if demo:
                os.environ["COINGECKO_DEMO"] = demo
            url, headers = http._cg_route(GT, {"A": "b"})
            self.assertEqual(url, GT)
            self.assertEqual(headers, {"A": "b"})
            self.assertEqual(http.cg_key(), "")
            self.assertEqual(http._shared(GT)[0], "geckoterminal.com")   # the slow shared gate, not the paid one
        self.assertFalse(http._cg_take())
        st = http.cg_status()
        self.assertEqual(st["n"], 0)                       # nothing spent from the day's budget
        self.assertEqual(st["jobs"], {})
        self.assertEqual(st["free"], {"svjedodzba": 2})    # and the free calls are counted under the job

    def test_the_request_that_leaves_get_json_is_the_keyless_one(self):
        os.environ["COINGECKO_API_KEY"] = "CG-test"
        seen = []

        def fetch(req, timeout, retries=None):
            seen.append((req.full_url, dict(req.header_items())))
            return {"ok": 1}
        with mock.patch.object(http, "_fetch", fetch), mock.patch.object(http, "CACHE_DIR", self._tmp.name):
            self.assertEqual(http.get_json(GT, ttl=0), {"ok": 1})
            http.set_cg_job("minute")                      # the same URL for a live job does go to the key
            http.get_json(GT + "&x=1", ttl=0)
        self.assertEqual(seen[0][0], GT)
        self.assertFalse([k for k in seen[0][1] if "cg-" in k.lower()])
        self.assertTrue(seen[1][0].startswith("https://pro-api.coingecko.com/"))

    @mock.patch.dict(os.environ, {"CG_MEME_UDIO": "1"})      # 28.12.: without the memecoins' part of the key
    def test_every_other_job_is_answered_as_before(self):
        jobs = ("minute", "veliki", "range", "momentum", "scan", "masovno", "velikipovijest", "kolfill",
                "tokenstatus", "kol", "midcap", "dugo", "holderi", "graf", "python", "svjedodzba2", "", None)
        n_checked = 0
        for reserve in (None, "0", "2"):
            if reserve is None:
                os.environ.pop("CG_RESERVE", None)
            else:
                os.environ["CG_RESERVE"] = reserve
            for job in jobs:
                for hour in (0, 2, 11, 23):
                    for n in (0, 60, 124, 125, 1500, 2999, 3000):
                        for mas in (0, 999, 1000):
                            for cap in (None, 3000, 100):
                                for night in (None, True, False):
                                    st = {"day": "x", "n": n, "jobs": {"masovno": mas}, "free": {}}
                                    now = DAY0 + hour * 3600 + 5
                                    self.assertEqual(http.cg_allow(dict(st), job, now, cap, night),
                                                     _cg_allow_before(dict(st), job, now, cap, night),
                                                     (job, hour, n, mas, cap, night))
                                    n_checked += 1
        self.assertGreater(n_checked, 10000)
        self.assertEqual(http.CG_NEVER, ("svjedodzba",))
        self.assertFalse(set(http.CG_NEVER) & (set(http.CG_PRIORITY) | set(http.CG_BACKFILL)))


class Posao(unittest.TestCase):
    """Step 1: kol/tjedan.py. A synthetic kol.db in a temp dir; candles, pool lookups and the clock are stubbed."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.kol = os.path.join(self._tmp.name, "kol.db")
        self.s7 = os.path.join(self._tmp.name, "svjedodzba.db")
        self.con = kstore.connect(self.kol)
        self._env = {k: os.environ.pop(k, None) for k in ("SVJEDODZBA_7D_NOC", "COINGECKO_API_KEY", "KOL_DB")}
        os.environ["SVJEDODZBA_7D_NOC"] = "100"                           # as the owner turns it on; shipped off
        self._gate = http.GATE_DIR
        http.GATE_DIR = os.path.join(self._tmp.name, "gate")
        self.asked, self.pools_asked, self.gecko_asked = [], [], []
        self.candles = {}          # pool -> candles | None | callable(before)
        self.dex = {}              # token -> [pair dicts] | an exception (DexScreener down)
        self.gecko = {}            # token -> address | None (GeckoTerminal gave no answer)
        self._fetch = dict(vstore.FETCH)

        def gt(pool, tf, agg, before, limit):
            self.asked.append((pool, tf, agg, before, limit))
            got = self.candles.get(pool, [])
            got = got(before) if callable(got) else got
            return None if got is None else [c for c in got if c[0] < before][-limit:]
        vstore.FETCH["gt"] = gt
        from dexscreener import client
        from kol import measure

        def pairs(chain, token):
            self.pools_asked.append(token)
            got = self.dex.get(token, [])
            if isinstance(got, Exception):
                raise got
            return got

        def gpools(token):
            self.gecko_asked.append(token)
            if token not in self.gecko:
                return []
            return None if self.gecko[token] is None else [(self.gecko[token], 0.0)]

        def old_reader(token):
            raise AssertionError("kol.measure.gecko_pool cannot tell busy from unknown: the job reads the list itself")
        self.gecko_pools = T.gecko_pools                                  # the real reader, for its own test
        self._ps = [mock.patch.object(client, "token_pairs", pairs), mock.patch.object(T, "gecko_pools", gpools),
                    mock.patch.object(measure, "gecko_pool", old_reader), mock.patch.object(kstore, "DB", self.kol)]
        for p in self._ps:
            p.start()
        self.slept = []

    def tearDown(self):
        for p in self._ps:
            p.stop()
        vstore.FETCH.clear()
        vstore.FETCH.update(self._fetch)
        http.GATE_DIR = self._gate
        http.set_cg_job(None)
        self.con.close()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._tmp.cleanup()

    def run_job(self, now=NOW):
        self.con.commit()
        logs = []
        noc = T.job(now=now, log=logs.append, sleep=self.slept.append, clock=lambda: now, kol_path=self.kol,
                    path=self.s7)
        self.logs = logs
        return noc

    def rows(self):
        import sqlite3
        if not os.path.exists(self.s7):
            return {}
        con = sqlite3.connect(self.s7)
        try:
            return {(h, t): (ts, r, st, pool, tries, dalje) for h, t, ts, r, st, pool, tries, dalje in
                    con.execute("SELECT handle, token, ts, r7d, stanje, pool, tries, dalje_ts FROM call7")}
        finally:
            con.close()

    def one(self, handle="ana", name="AAA", age=10, **kw):
        t = tok(name)
        ts = NOW - age * D
        call(self.con, f"{handle}-{name}", t, handle, ts, **kw)
        pair(self.con, t)
        return t, ts

    # -- the work list -------------------------------------------------------------------------------------------------
    def test_work_list_is_the_clean_calls_older_than_7_days_of_x_accounts(self):
        c = self.con
        good, ts = self.one("ana", "GOOD")
        young, _ = self.one("ana", "YOUNG", age=6)                       # not 7 days old yet
        edge, _ = self.one("ana", "EDGE", age=7)                         # 7 days but not 7 days + 1 hour
        late, _ = self.one("ana", "LATE", pre=1.5)                       # the price had already doubled
        call(c, "late2", late, "ana", NOW - 9 * D)                       # ... and a later repeat cannot stand in
        rep, rts = self.one("ana", "REP", age=12)
        call(c, "rep2", rep, "ana", NOW - 11 * D)                        # a repeat: only the first call counts
        self.one("ana", "DUST", mcap=11000)                              # under the site floor
        self.one("ana", "BIAS", src="kol_win")                           # found through a winner search
        self.one("ana", "UNM", mx=None)                                  # never measured
        self.one("botko", "BOT")
        c.execute("INSERT INTO kols (handle, bot) VALUES ('botko', 1)")
        self.one("tg:kanal", "TG")
        self.one("w:wallet", "WAL")
        for t in (good, rep):
            self.candles["P" + t[:8]] = hourly(NOW - 40 * D, NOW)
        self.candles["P" + young[:8]] = self.candles["P" + edge[:8]] = hourly(NOW - 40 * D, NOW)
        noc = self.run_job()
        self.assertEqual(set(self.rows()), {("ana", good), ("ana", rep)})
        self.assertEqual(self.rows()[("ana", rep)][0], rts)
        self.assertEqual(noc.req, 2)
        # the same definition as every public number: the clean calls of the page, cut at 7 days + 1 hour
        clean = {x["token"] for x in KS.clean_calls(c, "ana", now=NOW) if x["ts"] < NOW - 7 * D - H}
        self.assertEqual(clean, {good, rep})

    def test_shipped_off_the_job_asks_nothing(self):
        t, _ = self.one()
        self.candles["P" + t[:8]] = hourly(NOW - 30 * D, NOW)
        for v in (None, "", "x"):                                        # nothing set, empty, not a number
            os.environ.pop("SVJEDODZBA_7D_NOC", None)
            if v is not None:
                os.environ["SVJEDODZBA_7D_NOC"] = v
            self.assertEqual(T.cap(), 0)
            self.assertIsNone(self.run_job())
        self.assertEqual((self.asked, self.pools_asked, os.path.exists(self.s7)), ([], [], False))

    def test_prvi_accounts_come_first_and_the_cap_holds(self):
        for i in range(5):
            for j in range(3):
                self.one("velik", f"V{i}{j}", age=10 + i)                # more call rows than anyone
        a, _ = self.one("GGMCRYPTO", "GGM")
        b, _ = self.one("TortillasTown", "TOR")
        for t in self.con.execute("SELECT token FROM tokens").fetchall():
            self.candles["P" + t[0][:8]] = hourly(NOW - 30 * D, NOW)
        os.environ["SVJEDODZBA_7D_NOC"] = "3"
        noc = self.run_job()
        self.assertEqual(noc.req, 3)
        self.assertEqual(len(self.asked), 3)
        self.assertEqual([p for p, *_ in self.asked][:2], ["P" + a[:8], "P" + b[:8]])
        self.assertEqual(len(self.rows()), 3)
        self.assertIn("još čeka poziva 14", "".join(self.logs))
        os.environ["SVJEDODZBA_7D_NOC"] = "0"                            # 0 = the job does nothing
        before = len(self.asked)
        self.assertIsNone(self.run_job())
        self.assertEqual(len(self.asked), before)

    def test_covered_accounts_keep_their_card_before_prvi(self):
        old, _ = self.one("mali", "OLD", age=20)
        self.candles["P" + old[:8]] = hourly(NOW - 40 * D, NOW)
        self.run_job()                                                    # mali is now fully covered
        new, _ = self.one("mali", "NEW", age=8)                           # a new call became 7 days old
        g, _ = self.one("GGMCRYPTO", "GGM")
        self.candles["P" + new[:8]] = self.candles["P" + g[:8]] = hourly(NOW - 40 * D, NOW)
        del self.asked[:]
        self.run_job()
        self.assertEqual([p for p, *_ in self.asked], ["P" + new[:8], "P" + g[:8]])

    def test_one_request_serves_two_accounts_of_one_token(self):
        t, ts = self.one("ana", "SHARED", age=12, p0=1.0)
        call(self.con, "b1", t, "bruno", ts + 2 * D, p0=4.0)
        self.candles["P" + t[:8]] = (hourly(NOW - 30 * D, ts + 7 * D - H, close=2.0)
                                     + hourly(ts + 7 * D, NOW, close=6.0))
        noc = self.run_job()
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.asked[0][1:3], ("hour", 1))
        self.assertEqual(self.asked[0][3], ts + 2 * D + 7 * D + H)        # before = the latest due mark + 1 h
        r = self.rows()
        self.assertAlmostEqual(r[("ana", t)][1], 1.0)                     # 2.0 / 1.0 - 1
        self.assertAlmostEqual(r[("bruno", t)][1], 0.5)                   # 6.0 / 4.0 - 1
        self.assertEqual(noc.n["ok"], 2)

    # -- the rule ------------------------------------------------------------------------------------------------------
    def test_r7d_reads_the_last_candle_closed_at_the_mark_never_a_later_one(self):
        t, ts = self.one(p0=2.0)
        mark = ts + 7 * D
        m0 = mark - mark % H
        cs = hourly(m0 - 30 * H, m0 - 2 * H, close=3.0)
        cs += [(m0 - H, 3, 3, 3, 5.0, 500.0)]                             # closes exactly at the mark: usable
        cs += [(m0, 9, 9, 9, 50.0, 500.0), (m0 + H, 9, 9, 9, 99.0, 500.0)]   # open at / after the mark: never
        self.candles["P" + t[:8]] = cs
        self.run_job()
        ts_, r, st, pool, tries, dalje = self.rows()[("ana", t)]
        self.assertEqual((ts_, st, pool, tries, dalje), (ts, "ok", "P" + t[:8], 0, None))
        self.assertAlmostEqual(r, 1.5)
        self.assertEqual(T.ocijeni([(m0 - H + 1, 1, 1, 1, 7.0, 500.0)], m0, 1.0), ("bez_cijene", None))
        self.assertEqual(T.ocijeni([(m0 - H, 1, 1, 1, 7.0, 500.0)], m0, 1.0), ("ok", 6.0))

    def test_silent_day_or_thin_volume_is_not_traded(self):
        a, ts = self.one("ana", "SILENT")
        b, _ = self.one("ana", "THIN")
        mark = ts + 7 * D
        self.candles["P" + a[:8]] = hourly(mark - 20 * D, mark - 2 * D)              # last trade 2 days before
        self.candles["P" + b[:8]] = hourly(mark - 20 * D, mark + D, vol=1.0)         # 24 x 1 $ in the day window
        noc = self.run_job()
        for t in (a, b):
            self.assertEqual(self.rows()[("ana", t)][1:3], (None, "bez_trgovanja"))
        self.assertEqual(sorted(self.pools_asked), sorted([a, b]))        # the other pool was looked for first
        self.assertEqual(noc.low_vol, 1)
        self.assertEqual(noc.n["bez_trgovanja"], 2)

    def test_stored_pool_silent_and_another_pool_trading_is_ok(self):
        t, ts = self.one(p0=1.0)
        mark = ts + 7 * D
        self.candles["P" + t[:8]] = hourly(mark - 20 * D, mark - 3 * D)
        self.dex[t] = [dexpair(t, "P" + t[:8], 9e6), dexpair(t, "SMALL", 10), dexpair(t, "DEEP", 5000)]
        self.candles["DEEP"] = hourly(mark - 5 * D, mark + D, close=1.25)
        noc = self.run_job()
        ts_, r, st, pool, tries, dalje = self.rows()[("ana", t)]
        self.assertEqual((st, pool), ("ok", "DEEP"))
        self.assertAlmostEqual(r, 0.25)
        self.assertEqual((noc.second, noc.second_ok, noc.req), (1, 1, 2))
        self.assertEqual(self.gecko_asked, [])                            # DexScreener knew the pools

    def test_gecko_pool_is_asked_only_when_dexscreener_knows_nothing_and_is_counted(self):
        t, ts = self.one(p0=1.0)
        self.con.execute("UPDATE tokens SET pair = NULL WHERE token = ?", (t,))
        self.gecko[t] = "GP"
        self.candles["GP"] = hourly(ts, NOW, close=0.5)
        noc = self.run_job()
        self.assertEqual(self.gecko_asked, [t])
        self.assertEqual(noc.req, 2)                                      # the pool lookup and its candles
        self.assertEqual(self.rows()[("ana", t)][2:4], ("ok", "GP"))

    def test_empty_answer_is_no_price_three_tries_three_days_apart(self):
        t, ts = self.one()
        self.candles["P" + t[:8]] = []
        self.run_job()
        self.assertEqual(self.rows()[("ana", t)], (ts, None, "bez_cijene", "P" + t[:8], 1, NOW + 3 * D))
        n = len(self.asked)
        self.run_job(NOW + D)                                             # before dalje_ts: not asked again
        self.assertEqual(len(self.asked), n)
        self.run_job(NOW + 3 * D)
        self.run_job(NOW + 6 * D)
        self.assertEqual(self.rows()[("ana", t)][4], 3)
        n = len(self.asked)
        self.run_job(NOW + 30 * D)                                        # after 3 tries it stays as it is
        self.assertEqual(len(self.asked), n)
        self.assertEqual(self.rows()[("ana", t)][2], "bez_cijene")

    def test_a_later_try_that_finds_a_price_replaces_no_price(self):
        t, ts = self.one()
        self.candles["P" + t[:8]] = []
        self.run_job()
        self.candles["P" + t[:8]] = hourly(ts, NOW + 9 * D, close=3.0)
        self.run_job(NOW + 3 * D)
        self.assertEqual(self.rows()[("ana", t)][1:3], (2.0, "ok"))
        self.assertEqual(self.rows()[("ana", t)][4:], (0, None))

    def test_busy_writes_nothing_and_the_third_in_a_row_ends_the_night(self):
        ts = []
        for i in range(5):
            t, _ = self.one("ana", f"B{i}", age=10 + i)
            self.candles["P" + t[:8]] = None
            ts.append(t)
        noc = self.run_job()
        self.assertEqual(len(self.asked), 3)
        self.assertEqual(self.rows(), {})
        self.assertEqual((noc.none, noc.n["bez_cijene"]), (3, 0))
        self.assertIn("zauzet", noc.why)
        self.candles["P" + ts[0][:8]] = hourly(NOW - 30 * D, NOW)        # an answer in between resets the count
        del self.asked[:]
        noc = self.run_job()
        self.assertEqual(len(self.asked), 4)
        self.assertEqual(len(self.rows()), 1)

    def test_full_answer_later_than_the_mark_writes_nothing_and_asks_for_that_call(self):
        t, ts = self.one("ana", "DENSE", age=60, p0=1.0)
        call(self.con, "b1", t, "bruno", NOW - 8 * D, p0=1.0)
        fill, _ = self.one("ana", "FILL", age=9)                         # no candles: its request and its pool lookup
        self.candles["P" + t[:8]] = hourly(NOW - 80 * D, NOW, close=4.0)  # leave one request of the night's three, and
        os.environ["SVJEDODZBA_7D_NOC"] = "3"                            # both accounts are read whole (2 tokens < 3)
        noc = self.run_job()
        self.assertEqual(set(self.rows()), {("ana", fill), ("bruno", t)})   # 1000 candles do not reach ana's mark
        self.assertEqual(noc.n["ponovi"], 1)
        os.environ["SVJEDODZBA_7D_NOC"] = "5"
        self.run_job()
        self.assertEqual(self.asked[-1][3], ts + 7 * D + H)               # ana's own request
        self.assertEqual(self.rows()[("ana", t)][1:3], (3.0, "ok"))
        self.assertEqual(T.ocijeni(hourly(NOW - 10 * D, NOW)[:5], NOW - 30 * D, 1.0, limit=5), ("ponovi", None))
        self.assertEqual(T.ocijeni(hourly(NOW - 10 * D, NOW)[:5], NOW - 30 * D, 1.0), ("bez_cijene", None))

    def test_a_newer_call_of_another_account_does_not_move_the_shared_request_out_of_reach(self):
        t, ts = self.one("GGMCRYPTO", "DENSE", age=60, p0=1.0)
        call(self.con, "n1", t, "novi", NOW - 8 * D, p0=1.0)             # 52 days later: one answer cannot hold both
        call(self.con, "b1", t, "blizu", ts + 5 * H, p0=2.0)             # a few hours later: the same answer serves it
        self.candles["P" + t[:8]] = hourly(NOW - 80 * D, NOW, close=4.0)
        os.environ["SVJEDODZBA_7D_NOC"] = "1"                            # GGMCRYPTO lists the token, the others ride
        noc = self.run_job()
        self.assertEqual([a[3] for a in self.asked], [ts + 5 * H + 7 * D + H])
        r = self.rows()
        self.assertEqual(set(r), {("GGMCRYPTO", t), ("blizu", t)})        # the listed account is measured tonight
        self.assertEqual((r[("GGMCRYPTO", t)][1:3], r[("blizu", t)][1:3]), ((3.0, "ok"), (1.0, "ok")))
        self.assertEqual((noc.req, noc.n["ok"], noc.n["ponovi"]), (1, 2, 1))
        self.assertEqual(T.shared_before([{"ts": 5}, {"ts": 9}]), 9 + 7 * D + H)   # no attached call: the latest mark
        self.run_job(NOW + D)                                            # GGMCRYPTO is covered; novi's own turn
        self.assertEqual(self.rows()[("novi", t)][1:3], (3.0, "ok"))

    def test_first_call_changed_updates_the_row_to_the_new_post(self):
        t, ts = self.one(age=12, p0=1.0)
        call(self.con, "second", t, "ana", ts + D, p0=4.0)
        self.candles["P" + t[:8]] = hourly(NOW - 30 * D, NOW, close=2.0)
        self.run_job()
        self.assertEqual(self.rows()[("ana", t)][:2], (ts, 1.0))
        self.con.execute("UPDATE calls SET bad = 'x' WHERE tweet_id = 'ana-AAA'")   # the first post is thrown out
        self.run_job()
        self.assertEqual(self.rows()[("ana", t)][:3], (ts + D, -0.5, "ok"))
        self.assertEqual(len(self.rows()), 1)

    def test_kol_db_is_never_written_and_a_second_run_is_a_no_op(self):
        import hashlib

        def digest():
            with open(self.kol, "rb") as f:
                return hashlib.sha256(f.read()).hexdigest()
        for i in range(4):
            t, ts = self.one("ana", f"K{i}", age=9 + i)
            self.candles["P" + t[:8]] = hourly(NOW - 30 * D, NOW) if i % 2 else []
        self.con.commit()
        dump = list(self.con.execute("SELECT * FROM calls ORDER BY tweet_id"))
        self.con.close()
        before = digest()
        quiet = dict(now=NOW, log=lambda *_: None, sleep=self.slept.append, clock=lambda: NOW, kol_path=self.kol,
                     path=self.s7)
        T.job(**quiet)
        self.assertEqual(digest(), before)                                # byte for byte
        rows, n = self.rows(), len(self.asked)
        self.assertEqual(len(rows), 4)
        T.job(**quiet)
        self.assertEqual((self.rows(), len(self.asked)), (rows, n))       # a second run asks and writes nothing
        self.assertEqual(digest(), before)
        self.assertEqual(sorted(f for f in os.listdir(self._tmp.name) if f.endswith(".db")),
                         ["kol.db", "svjedodzba.db"])
        self.con = kstore.connect(self.kol)
        self.assertEqual(list(self.con.execute("SELECT * FROM calls ORDER BY tweet_id")), dump)

    # -- review round 1 ------------------------------------------------------------------------------------------------
    def direct(self, answers):
        """The job's own GeckoTerminal candle requests, without the candle stub: answers = {pool: candles | an HTTP
        status | an exception}. Requests are noted in self.asked in the stub's form."""
        from kol import measure
        vstore.FETCH.pop("gt", None)

        def fetch(req, timeout, retries=None):
            url = req.full_url
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            pool = url.split("/pools/")[1].split("/")[0]
            before, limit = int(q["before_timestamp"]), int(q["limit"])
            self.asked.append((pool, "hour", int(q["aggregate"]), before, limit))
            self.sent.append((url, dict(req.header_items())))
            got = answers.get(pool, [])
            if isinstance(got, int):
                raise urllib.error.HTTPError(url, got, "x", {}, None)
            if isinstance(got, Exception):
                raise got
            rows = [list(c) for c in got if c[0] < before][-limit:]
            return {"data": {"attributes": {"ohlcv_list": rows[::-1]}}}   # GeckoTerminal answers newest first
        self.sent = []
        for p in (mock.patch.object(http, "_fetch", fetch), mock.patch.object(measure, "_GT", mock.Mock()),
                  mock.patch.object(http, "CACHE_DIR", os.path.join(self._tmp.name, "cache"))):
            p.start()
            self.addCleanup(p.stop)

    def test_a_pool_geckoterminal_does_not_know_is_no_price_not_busy(self):
        gone = [self.one("GGMCRYPTO", f"GONE{i}", age=10 + i)[0] for i in range(3)]    # first in the night's order
        good = [self.one("GGMCRYPTO", f"GOOD{i}", age=20 + i)[0] for i in range(4)]
        other = [self.one("EarlyChad_", f"EC{i}", age=10 + i)[0] for i in range(3)]
        answers = {"P" + t[:8]: 404 for t in gone}
        answers.update({"P" + t[:8]: hourly(NOW - 40 * D, NOW) for t in good + other})
        self.direct(answers)
        noc = self.run_job()
        rows = self.rows()
        self.assertEqual([p for p, *_ in self.asked][:3], ["P" + t[:8] for t in gone])
        for t in gone:                                                    # "no candles", asked again in 3 days
            self.assertEqual(rows[("GGMCRYPTO", t)][2:], ("bez_cijene", "P" + t[:8], 1, NOW + 3 * D))
        self.assertEqual(sorted(k for k, v in rows.items() if v[2] == "ok"),
                         sorted([("GGMCRYPTO", t) for t in good] + [("EarlyChad_", t) for t in other]))
        self.assertEqual((noc.none, noc.why), (0, ""))
        self.assertEqual((len(self.asked), noc.req), (10, 13))            # 10 candle requests + 3 pool lookups
        self.assertEqual(self.gecko_asked, gone)                          # the other pool was looked for before the state
        for url, headers in self.sent:                                    # the keyless host, the helper's own request
            self.assertTrue(url.startswith("https://api.geckoterminal.com/api/v2/networks/solana/pools/P"))
            self.assertIn("/ohlcv/hour?aggregate=1&before_timestamp=", url)
            self.assertTrue(url.endswith("&limit=1000&currency=usd"))
            self.assertFalse([k for k in headers if "cg-" in k.lower()])
        n = len(self.asked)
        self.run_job()                                                    # nothing is due before the 3 days are over
        self.assertEqual(len(self.asked), n)

    def test_only_a_refusal_or_no_answer_counts_as_busy(self):
        ts = [self.one("ana", f"S{i}", age=10 + i)[0] for i in range(6)]
        codes = (400, 422, 429, 503, OSError("timed out"), 403)
        self.direct({"P" + t[:8]: c for t, c in zip(ts, codes)})
        noc = self.run_job()
        rows = self.rows()
        self.assertEqual(sorted(rows), sorted(("ana", t) for t in ts[:2]))   # 400 and 422: the pool has no candles
        self.assertEqual({v[2] for v in rows.values()}, {"bez_cijene"})
        self.assertEqual(len(self.asked), 5)                              # 429, 503, time-out: busy, the third ends it
        self.assertEqual(noc.none, 3)
        self.assertIn("zauzet", noc.why)
        held = mock.patch.object(http, "reserved_by_other", lambda url: 100.0)
        with held:                                                        # another job's reservation inside get_json
            self.assertIsNone(T.ohlcv("PX", NOW))

    def test_tokens_that_got_no_answer_go_last_the_next_night(self):
        busy = [self.one("ana", f"BZ{i}", age=10 + i)[0] for i in range(3)]
        good = [self.one("ana", f"OK{i}", age=20 + i)[0] for i in range(2)]
        for t in busy:
            self.candles["P" + t[:8]] = None
        for t in good:
            self.candles["P" + t[:8]] = hourly(NOW - 40 * D, NOW)
        self.run_job()
        self.assertEqual(([p for p, *_ in self.asked], self.rows()), (["P" + t[:8] for t in busy], {}))
        del self.asked[:]
        noc = self.run_job(NOW + D)                                       # the same three no longer lead the night
        self.assertEqual([p for p, *_ in self.asked][:2], ["P" + t[:8] for t in good])
        self.assertEqual(sorted(self.rows()), sorted(("ana", t) for t in good))
        self.assertEqual(len(self.asked), 5)
        self.assertIn("zauzet", noc.why)
        for t in busy:                                                    # an answer clears the mark
            self.candles["P" + t[:8]] = hourly(NOW - 40 * D, NOW + 2 * D)
        self.run_job(NOW + 2 * D)
        self.assertEqual(len(self.rows()), 5)
        import sqlite3
        con = sqlite3.connect(self.s7)
        self.addCleanup(con.close)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM zauzeto").fetchone()[0], 0)
        os.environ["SVJEDODZBA_7D_NOC"] = "1"                             # the cap ending a night is not "no answer"
        for i in range(2):
            t, _ = self.one("ana", f"CAP{i}", age=10 + i)
            self.candles["P" + t[:8]] = hourly(NOW - 40 * D, NOW + 3 * D)
        self.run_job(NOW + 2 * D)
        self.assertEqual((len(self.rows()), con.execute("SELECT COUNT(*) FROM zauzeto").fetchone()[0]), (6, 0))

    def test_a_pool_where_the_token_is_the_quote_is_never_read(self):
        t, ts = self.one(p0=0.001)
        mark = ts + 7 * D
        self.candles["P" + t[:8]] = hourly(mark - 20 * D, mark - 3 * D)   # the stored pool went silent
        quote = dexpair(tok("OTHER"), "QUOTEPOOL", 9e6)
        quote["quoteToken"] = {"address": t}                              # the called token is the QUOTE here
        self.dex[t] = [quote, dexpair(t, "BSC", 8e6, chain="bsc")]
        self.candles["QUOTEPOOL"] = self.candles["BSC"] = hourly(mark - 5 * D, mark + D, close=150.0)
        noc = self.run_job()
        self.assertEqual(self.rows()[("ana", t)], (ts, None, "bez_trgovanja", "P" + t[:8], 0, None))
        self.assertEqual([p for p, *_ in self.asked], ["P" + t[:8]])      # another coin's price is never asked for
        self.assertEqual((noc.n["ok"], noc.second_ok), (0, 0))
        self.dex[t] = [quote, dexpair(t, "DEEP", 50)]                     # a base-side pool, even a shallow one, is read
        self.candles["DEEP"] = hourly(mark - 5 * D, mark + D, close=0.002)
        u, _ = self.one("ana", "BBB", p0=0.001)
        self.dex[u] = [dexpair(u, "P" + u[:8], 9e6), dict(quote, pairAddress="Q2"), dexpair(u, "DEEP2", 50)]
        self.candles["P" + u[:8]] = hourly(mark - 20 * D, mark - 3 * D)
        self.candles["DEEP2"] = hourly(mark - 5 * D, mark + D, close=0.002)
        self.run_job()
        self.assertEqual(self.rows()[("ana", u)][2:4], ("ok", "DEEP2"))
        self.assertAlmostEqual(self.rows()[("ana", u)][1], 1.0)

    def test_geckoterminal_pool_list_keeps_base_side_pools_and_tells_no_answer_from_none(self):
        from kol import measure
        t = tok("GEK")

        def item(addr, base, usd):
            return {"attributes": {"address": addr, "reserve_in_usd": str(usd)},
                    "relationships": {"base_token": {"data": {"id": "solana_" + base, "type": "token"}},
                                      "quote_token": {"data": {"id": "solana_" + tok("SOL"), "type": "token"}}}}
        seen = []

        def answer(got):
            def get_json(url, params=None, **kw):
                seen.append((url, kw.get("retries")))
                if isinstance(got, Exception):
                    raise got
                return got
            return mock.patch.object(http, "get_json", get_json)
        err = lambda code: urllib.error.HTTPError("u", code, "x", {}, None)  # noqa: E731
        with mock.patch.object(measure, "_GT", mock.Mock()):
            with answer({"data": [item("Q", tok("OTHER"), 9e6), item("B1", t, 50), item("B2", t, 700),
                                  {"attributes": {"address": "NOREL", "reserve_in_usd": "1"}}]}):
                self.assertEqual(self.gecko_pools(t), [("B1", 50.0), ("B2", 700.0)])   # never the quote-side pool
            self.assertEqual(seen, [(f"https://api.geckoterminal.com/api/v2/networks/solana/tokens/{t}/pools", 0)])
            for got, want in (({"data": []}, []), ({}, []), (err(404), []), (None, None), (err(429), None),
                              (err(503), None), (OSError("timed out"), None)):
                with answer(got):
                    self.assertEqual(self.gecko_pools(t), want, got)

    def test_a_failed_pool_lookup_writes_nothing_and_is_asked_again(self):
        t, ts = self.one(p0=1.0)
        mark = ts + 7 * D
        self.candles["P" + t[:8]] = hourly(mark - 20 * D, mark - 3 * D)   # silent at the mark
        self.dex[t] = OSError("DexScreener down")
        self.gecko[t] = None                                              # and GeckoTerminal's list gave no answer
        noc = self.run_job()
        self.assertEqual(self.rows(), {})                                 # no pool was checked: nothing is final
        self.assertEqual((noc.n["ponovi"], noc.n["bez_trgovanja"], noc.lookup_fail, noc.none), (1, 0, 1, 1))
        self.assertIn("drugi pool nije provjeren (bez odgovora) za 1 token", "".join(self.logs))
        self.dex[t] = [dexpair(t, "P" + t[:8], 9e6), dexpair(t, "DEEP", 5000)]
        self.candles["DEEP"] = hourly(mark - 5 * D, mark + D, close=1.25)
        self.run_job(NOW + D)
        self.assertEqual(self.rows()[("ana", t)][2:4], ("ok", "DEEP"))
        self.assertAlmostEqual(self.rows()[("ana", t)][1], 0.25)
        u, uts = self.one("ana", "BBB", p0=1.0)                           # DexScreener down, GeckoTerminal ANSWERS: no pool
        self.candles["P" + u[:8]] = hourly(mark - 20 * D, mark - 3 * D)
        self.dex[u] = OSError("DexScreener down")
        self.run_job(NOW + D)
        self.assertEqual(self.rows()[("ana", u)], (uts, None, "bez_trgovanja", "P" + u[:8], 0, None))

    def test_the_file_lies_beside_the_real_kol_db_behind_a_link(self):
        data, repo = os.path.join(self._tmp.name, "var_data"), os.path.join(self._tmp.name, "repo")
        os.makedirs(data)
        os.makedirs(repo)
        open(os.path.join(data, "kol.db"), "w").close()
        link = os.path.join(repo, "kol.db")
        os.symlink(os.path.join(data, "kol.db"), link)                    # as start.sh links it into the repository
        want = os.path.join(os.path.realpath(data), "svjedodzba.db")
        with mock.patch.object(kstore, "DB", link):
            self.assertEqual(T.db_path(), want)
            T.connect().close()
        self.assertEqual((os.listdir(repo), sorted(os.listdir(data))), (["kol.db"], ["kol.db", "svjedodzba.db"]))
        with mock.patch.dict(os.environ, {"KOL_DB": link}):
            self.assertEqual(T.db_path(), want)
            page = S._db()                                                # the pages read the same file
            self.addCleanup(page.close)
            self.assertEqual(os.path.realpath(page.execute("PRAGMA database_list").fetchone()[2]), want)

    def test_other_callers_of_a_listed_token_are_read_by_that_token_only(self):
        t, ts = self.one("GGMCRYPTO", "POP", age=12)
        for i in range(6):
            call(self.con, f"o{i}", t, f"drugi{i}", ts + (i + 1) * H, p0=2.0 + i)
            call(self.con, f"o{i}r", t, f"drugi{i}", ts + D)             # a repeat: not the first call
            for j in range(5):
                self.one(f"drugi{i}", f"D{i}{j}", age=13 + j)
        call(self.con, "late", t, "kasni", ts + H, pre=1.5)               # not a clean call
        call(self.con, "bot", t, "botko", ts + H)
        self.con.execute("INSERT INTO kols (handle, bot) VALUES ('botko', 1)")
        call(self.con, "tg", t, "tg:kanal", ts + H)
        self.con.commit()
        s7, ro, read = T.connect(self.s7), T.kol_ro(self.kol), []
        self.addCleanup(s7.close)
        self.addCleanup(ro.close)
        s7.execute("INSERT INTO call7 (handle, token, ts, r7d, stanje) VALUES ('drugi5', ?, ?, 0.1, 'ok')",
                   (t, ts + 6 * H))                                       # already measured: not due
        real = T.clean_old
        with mock.patch.object(T, "clean_old", lambda con, h, end: (read.append(h), real(con, h, end))[1]):
            work, st = T.worklist(ro, s7, NOW, 1)
        self.assertEqual(list(work), [t])
        self.assertEqual(sorted(c["handle"] for c in work[t]), ["GGMCRYPTO"] + [f"drugi{i}" for i in range(5)])
        self.assertEqual(read, ["drugi5", "GGMCRYPTO"])                   # order(): accounts with rows, then the list;
        #                                                                   no other caller's whole list was read or kept
        self.assertEqual((st["read"], st["extra"]), (1, 5))
        for c in work[t]:
            self.assertEqual(c["token"], t)
            same = [x for x in real(ro, c["handle"], NOW - 7 * D - H) if x["token"] == t]
            self.assertEqual([(x["ts"], x["p0"], x["r24h"], x["source"]) for x in same],
                             [(c["ts"], c["p0"], c["r24h"], c["source"])])   # the same clean first call as the full read
            self.assertEqual(c["tries"], 0)
        self.candles["P" + t[:8]] = hourly(NOW - 40 * D, NOW, close=4.0)
        os.environ["SVJEDODZBA_7D_NOC"] = "1"
        s7.commit()
        noc = self.run_job()
        self.assertEqual((noc.req, noc.n["ok"]), (1, 6))                  # one request served all six
        self.assertAlmostEqual(self.rows()[("drugi0", t)][1], 1.0)        # 4.0 / 2.0 - 1

    def test_old_callers_of_a_popular_token_do_not_take_the_first_accounts_night(self):
        pop, ts = self.one("GGMCRYPTO", "POP", age=8)                    # the newest call: the first token of the night
        mine = [pop] + [self.one("GGMCRYPTO", f"G{j}", age=9 + j)[0] for j in range(5)]
        for i in range(150):                                             # 150 other accounts called it long before:
            call(self.con, f"s{i}", pop, f"stari{i}", NOW - (60 + i) * D, p0=2.0)   # outside the shared 1,000 hours
        for t in mine:
            self.candles["P" + t[:8]] = hourly(NOW - 300 * D, NOW + 2 * D, close=4.0)
        os.environ["SVJEDODZBA_7D_NOC"] = "6"
        noc = self.run_job()
        r = self.rows()
        self.assertEqual({t for h, t in r if h == "GGMCRYPTO"}, set(mine))   # every token of the first account
        self.assertEqual((noc.req, noc.done, noc.n["ok"], noc.n["ponovi"]), (6, 6, 6, 150))
        self.assertEqual([p for p, *_ in self.asked], ["P" + t[:8] for t in mine])   # one request a token, no more
        self.assertEqual([h for h, t in r if h != "GGMCRYPTO"], [])     # nothing written for a call nobody measured
        del self.asked[:]
        noc = self.run_job(NOW + D)                                      # GGMCRYPTO is covered: their own turn
        self.assertEqual(noc.req, 6)
        r = self.rows()
        own = sorted(h for h, t in r if h != "GGMCRYPTO")
        self.assertEqual(len(own), 46)                                   # 41 inside the shared 1,000 hours of the
        #                                                                   latest of them, then one request each
        for h in own:
            self.assertEqual(r[(h, pop)][1:3], (1.0, "ok"))              # 4.0 / 2.0 - 1

    def test_a_call_without_a_call_price_is_measured_once_it_has_one(self):
        t, ts = self.one(p0=None)
        self.candles["P" + t[:8]] = hourly(NOW - 30 * D, NOW, close=2.0)
        self.run_job()
        self.assertEqual(self.rows()[("ana", t)][:3], (ts, None, "bez_cijene"))   # a row, so the account can be covered
        self.run_job()
        self.run_job(NOW + 3 * D)
        self.run_job(NOW + 30 * D)
        self.assertEqual(self.asked, [])                                  # no request while the call has no price
        self.con.execute("UPDATE calls SET p0 = 1.0 WHERE token = ?", (t,))
        self.run_job(NOW + 30 * D)
        self.assertEqual(self.rows()[("ana", t)][:3], (ts, 1.0, "ok"))
        self.assertEqual(len(self.asked), 1)

    # -- the window and the neighbours ---------------------------------------------------------------------------------
    def test_outside_the_night_nothing_is_requested(self):
        t, _ = self.one()
        self.candles["P" + t[:8]] = hourly(NOW - 30 * D, NOW)
        for now in (DAY0 - 1, DAY0 + 5 * H, DAY0 + 6 * H, DAY0 + 12 * H, DAY0 + 22 * H):   # Zagreb 00:59, 06, 07, 13, 23
            self.assertIsNone(self.run_job(now))
        self.assertEqual((self.asked, self.rows()), ([], {}))
        self.assertFalse(os.path.exists(self.s7))

    def test_the_night_ending_mid_run_stops_before_the_next_request(self):
        for i in range(3):
            t, _ = self.one("ana", f"N{i}", age=10 + i)
            self.candles["P" + t[:8]] = hourly(NOW - 30 * D, NOW)
        self.con.commit()
        clock = iter([NOW])                                               # the second request would be at 07:00
        noc = T.job(now=NOW, log=lambda *_: None, sleep=self.slept.append, clock=lambda: next(clock, NOW + 5 * 3600),
                    kol_path=self.kol, path=self.s7)
        self.assertEqual((len(self.asked), len(self.rows())), (1, 1))
        self.assertIn("izvan", noc.why)

    def test_it_waits_while_another_job_holds_the_host(self):
        t, _ = self.one()
        self.candles["P" + t[:8]] = hourly(NOW - 30 * D, NOW)
        held = [2]

        def reserved(url):
            held[0] -= 1
            return 100.0 if held[0] >= 0 else 0.0
        with mock.patch.object(http, "reserved_by_other", reserved), mock.patch.object(http, "cooling", lambda u: 0.0):
            self.run_job()
        self.assertEqual(self.slept, [30, 30])
        self.assertEqual(len(self.rows()), 1)

    def test_the_job_names_itself_for_the_free_path_and_restores_the_shared_settings(self):
        t, _ = self.one()
        self.candles["P" + t[:8]] = hourly(NOW - 30 * D, NOW)
        seen = []
        keep = vstore.FETCH["gt"]

        def gt(*a):
            seen.append((http.cg_job(), vstore.GT_TRIES, vstore.DEADLINE[0] > 0))
            return keep(*a)
        vstore.FETCH["gt"] = gt
        tries = vstore.GT_TRIES
        self.run_job()
        self.assertEqual(seen, [("svjedodzba", 1, True)])
        self.assertIn(http.cg_job(), http.CG_NEVER)
        self.assertEqual((vstore.GT_TRIES, vstore.DEADLINE[0]), (tries, 0.0))

    def test_night_log_and_popis_hold_no_address_and_no_key_name(self):
        t, ts = self.one("GGMCRYPTO", "LOG", age=12, r24=None)
        u, _ = self.one("GGMCRYPTO", "LOG2", age=8)
        self.candles["P" + t[:8]] = hourly(NOW - 30 * D, NOW)
        self.candles["P" + u[:8]] = hourly(NOW - 30 * D, NOW)
        noc = self.run_job()
        text = "\n".join(self.logs)
        self.assertEqual(noc.fill24, 1)                                   # counted only: calls.r24h stays NULL
        self.assertEqual(self.con.execute("SELECT r24h FROM calls WHERE token = ?", (t,)).fetchone()[0], None)
        out = []
        got = T.popis(now=NOW, log=out.append, kol_path=self.kol, path=self.s7)
        self.assertEqual(got[0], ("GGMCRYPTO", 1, 2, True))
        self.assertEqual([g[0] for g in got], list(T.PRVI))
        text += "\n".join(out)
        for bad in ("COINGECKO", "API_KEY", "SVJEDODZBA_", t, t[:8], "P" + t[:8]):
            self.assertNotIn(bad, text)
        self.assertIn("izmjereno 2", text)
        self.assertIn("kol_timeline 2", text)


def cc(name, age, r1=0.1, r24=-0.2, **kw):
    """A clean call as ui/kolstats.clean_calls returns it."""
    return dict({"ts": NOW - age * D, "token": tok(name), "symbol": name, "url": None, "mcap0": 1e5, "r1h": r1,
                 "r24h": r24, "max24": 0.3, "r6h": None, "vol_lift": None, "views": None, "deleted_ts": None}, **kw)


def c7_of(clean, states):
    """{token: (ts, r7d, stanje)} for calls by name: a number = 'ok', 'q' = not traded, 'x' = no price."""
    by = {c["symbol"]: c for c in clean}
    out = {}
    for name, v in states.items():
        c = by[name]
        out[c["token"]] = ((c["ts"], None, "bez_trgovanja") if v == "q" else (c["ts"], None, "bez_cijene") if v == "x"
                           else (c["ts"], v, "ok"))
    return out


WALLET = __import__("re").compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


class Kartica(unittest.TestCase):
    """Step 2: ui/svjedodzba.py. Pure functions over the clean calls and the 7-day rows."""

    ENV = ("SVJEDODZBA_JAVNO", "SVJEDODZBA_OZNAKA", "SVJEDODZBA_OZNAKA_BEZ")

    def setUp(self):
        self._env = {k: os.environ.pop(k, None) for k in self.ENV}
        self.clean = [cc("YOUNG", 3, r1=0.5, r24=0.5), cc("A", 8, r1=0.2, r24=0.1), cc("B", 10, r1=-0.1, r24=None),
                      cc("C", 12, r1=None, r24=-0.5), cc("E", 15, r1=0.0, r24=0.3), cc("F", 20, r1=0.3, r24=0.3),
                      cc("G", 30, r1=0.3, r24=-0.3)]
        self.c7 = c7_of(self.clean, {"A": 0.5, "B": -0.2, "C": "q", "E": "x", "F": 0.0, "G": 2.0})

    def tearDown(self):
        for k, v in self._env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_three_sentences_count_the_same_calls(self):
        k = S.counts(self.clean, self.c7, NOW)
        self.assertEqual(k["n"], 6)                                       # YOUNG is in no sentence
        self.assertEqual(k["r1"], (3, 2, 1))                              # 0.0 is "lower" (not higher), None no price
        self.assertEqual(k["r24"], (3, 2, 1))
        self.assertEqual(k["r7"], (2, 2, 1, 1))
        for key in ("r1", "r24", "r7"):
            self.assertEqual(sum(k[key]), k["n"])
        self.assertEqual((k["d1"], k["d2"]), (NOW - 30 * D, NOW - 8 * D))
        for lang in ("en", "hr"):
            html = S.card(self.clean, self.c7, 9, lang, NOW)
            self.assertNotIn("%", html)
            self.assertNotIn("<table", html)
            self.assertNotIn("YOUNG", html)
        en = S.card(self.clean, self.c7, 9, "en", NOW)
        self.assertIn("<h2 class=s id=card>Report card: 1 hour, 1 day and 7 days after the call</h2>", en)
        self.assertIn("6 tokens this account called from 2026-11-20 to 2026-12-12, one call per token. Compared with "
                      "the price at the call, before trading cost.", en)
        self.assertIn("After 1 hour: 3 higher, 2 lower, 1 without a price.", en)
        self.assertIn("After 1 day: 3 higher, 2 lower, 1 without a price.", en)
        self.assertIn("After 7 days: 2 higher, 2 lower, 1 not traded, 1 without a price.", en)
        self.assertIn("In that period the account called 9 tokens. 6 are counted here.", en)
        self.assertIn("Past measurements, not a forecast. Not financial advice.", en)
        self.assertNotIn("The list does not say", en)
        hr = S.card(self.clean, self.c7, 9, "hr", NOW, marked=True)
        self.assertIn("Nakon 7 dana: 2 skuplje, 2 jeftinije, 1 se nije trgovalo, 1 bez cijene.", hr)
        self.assertIn("Popis ne govori da je ijedan ovdje prikazani poziv bio plaćen.", hr)
        self.assertIn("Mjerenja iz prošlosti, ne prognoza. Nije financijski savjet.", hr)

    def test_seven_day_higher_equals_the_positive_cells_of_the_column(self):
        k = S.counts(self.clean, self.c7, NOW)
        cells = [S.col7(c, self.c7, "en", NOW) for c in self.clean if c["ts"] <= NOW - 7 * D]
        self.assertEqual(sum(1 for x in cells if "class='n pos'" in x), k["r7"][0])
        self.assertEqual(sum(1 for x in cells if "not traded" in x), k["r7"][2])
        self.assertEqual(sum(1 for x in cells if ">–<" in x), k["r7"][3])
        self.assertEqual(S.col7(self.clean[1], self.c7, "en", NOW), "<td class='n pos'>+50%</td>")
        self.assertEqual(S.col7(self.clean[2], self.c7, "hr", NOW), "<td class='n neg'>-20%</td>")
        self.assertEqual(S.col7(self.clean[3], self.c7, "hr", NOW), "<td class='n mut'>nije se trgovalo</td>")
        self.assertEqual(S.col7(self.clean[0], self.c7, "en", NOW), "<td class='n mut'>not yet</td>")
        self.assertEqual(S.col7(self.clean[0], self.c7, "hr", NOW), "<td class='n mut'>još ne</td>")
        self.assertEqual(S.col7(self.clean[1], {}, "en", NOW), "<td class='n mut'>measuring</td>")
        moved = {self.clean[1]["token"]: (self.clean[1]["ts"] + 60, 0.5, "ok")}    # the row measured another post
        self.assertEqual(S.col7(self.clean[1], moved, "hr", NOW), "<td class='n mut'>mjeri se</td>")
        line = S.line(self.clean, self.c7, "en", NOW)
        self.assertEqual(line, "<p class=mut>A week after the call: 2 of 6 tokens priced higher, 1 not traded. "
                               "<a href=#card style='color:var(--acc);font-weight:600'>Details</a></p>")
        self.assertIn("Tjedan dana nakon poziva: 2 od 6 tokena skuplje, 1 se nije trgovalo. "
                      "<a href=#card style='color:var(--acc);font-weight:600'>Detalji</a>",
                      S.line(self.clean, self.c7, "hr", NOW))

    def test_one_token_reads_as_one_token_and_the_others_only_when_there_are_others(self):
        one = [cc("A", 10)]
        c7 = c7_of(one, {"A": 0.5})
        en, hr = S.card(one, c7, 1, "en", NOW), S.card(one, c7, 1, "hr", NOW)
        self.assertIn("<p class=mut>1 token this account called from 2026-12-10 to 2026-12-10, one call per token. "
                      "Compared with the price at the call, before trading cost.</p>", en)
        self.assertIn("<p class=mut>In that period the account called 1 token. 1 is counted here.</p>", en)
        self.assertIn("A week after the call: 1 of 1 token priced higher, 0 not traded.", S.line(one, c7, "en", NOW))
        self.assertIn("<p class=mut>1 token koji je račun pozvao od 2026-12-10 do 2026-12-10, jedan poziv po tokenu. "
                      "Uspoređeno s cijenom kod poziva, prije troška trgovanja.</p>", hr)
        self.assertIn("<p class=mut>U tom je razdoblju račun pozvao 1 token. Ovdje je ubrojen 1.</p>", hr)
        self.assertIn("Tjedan dana nakon poziva: 1 od 1 tokena skuplje, 0 se nije trgovalo.", S.line(one, c7, "hr", NOW))
        for html in (en, hr):
            self.assertNotIn("tokens", html)
            self.assertNotIn("The others", html)
            self.assertNotIn("Ostali", html)
        many = [cc(f"A{i}", 10 + i) for i in range(21)]
        c7 = c7_of(many, {f"A{i}": 0.5 for i in range(21)})
        hr, en = S.card(many, c7, 31, "hr", NOW), S.card(many, c7, 31, "en", NOW)
        self.assertIn("<p class=mut>21 token koji je račun pozvao od ", hr)
        self.assertIn("<p class=mut>U tom je razdoblju račun pozvao 31 token. Ovdje je ubrojen 21. Ostali nemaju "
                      "izmjerenu cijenu ili su objavljeni nakon što se cijena već udvostručila.</p>", hr)
        self.assertIn("<p class=mut>21 tokens this account called from ", en)
        self.assertIn("<p class=mut>In that period the account called 31 tokens. 21 are counted here. The others had "
                      "no measured price or were posted after the price had already doubled.</p>", en)
        self.assertIn("21 of 21 tokens priced higher", S.line(many, c7, "en", NOW))
        eleven = many[:11]
        c7 = c7_of(eleven, {f"A{i}": 0.5 for i in range(11)})
        hr, en = S.card(eleven, c7, 11, "hr", NOW), S.card(eleven, c7, 12, "en", NOW)
        self.assertIn("<p class=mut>11 tokena koje je račun pozvao od ", hr)   # 11 is not a "1"
        self.assertIn("<p class=mut>U tom je razdoblju račun pozvao 11 tokena. Ovdje ih je ubrojeno 11.</p>", hr)
        self.assertIn("called 12 tokens. 11 are counted here. The others had", en)
        self.assertIn("called 6 tokens. 6 are counted here.</p>", S.card(self.clean, self.c7, 6, "en", NOW))

    def test_one_uncovered_old_call_means_no_card_and_no_line(self):
        c7 = dict(self.c7)
        del c7[tok("E")]                                                  # 15 days old, no row
        self.assertFalse(S.covered(self.clean, c7, NOW))
        self.assertIsNone(S.counts(self.clean, c7, NOW))
        self.assertEqual(S.line(self.clean, c7, "en", NOW), "")
        self.assertEqual(S.card(self.clean, c7, 9, "en", NOW),
                         "<h2 class=s id=card>Report card: 1 hour, 1 day and 7 days after the call</h2>"
                         "<p class=mut>No call older than 7 days with a measured price yet.</p>")
        self.assertIn("Još nema poziva starijeg od 7 dana s izmjerenom cijenom.", S.card(self.clean, c7, 9, "hr", NOW))
        c7 = dict(self.c7)
        del c7[tok("A")]                                                  # 8 days old: the job still has a day
        self.assertTrue(S.covered(self.clean, c7, NOW))
        self.assertEqual(S.counts(self.clean, c7, NOW)["n"], 5)
        c7[tok("G")] = (self.clean[-1]["ts"] - 5, 1.0, "ok")              # a row of another post does not cover
        self.assertFalse(S.covered(self.clean, c7, NOW))
        self.assertFalse(S.covered([cc("YOUNG", 3)], {}, NOW))            # nothing old enough: no card
        self.assertEqual(S.COVER_S, T.COVER_S)

    def test_two_calls_get_counts_and_no_percent(self):
        clean = [cc("A", 10, r1=0.4, r24=0.2), cc("B", 11, r1=-0.4, r24=-0.2)]
        html = S.card(clean, c7_of(clean, {"A": 1.5, "B": "q"}), 2, "en", NOW)
        self.assertIn("After 7 days: 1 higher, 0 lower, 1 not traded, 0 without a price.", html)
        self.assertIn("2 tokens this account called", html)
        self.assertNotIn("%", html)

    def test_listed_and_fact(self):
        from kol import shillers
        from research import bubblemaps
        on = bubblemaps.listed()
        self.assertIn("cookerflips", on)
        self.assertEqual(S.listed("cookerflips"), ("2026-12-15", "https://x.com/bubblemaps/status/2132883434989404544"))
        self.assertEqual(S.listed("CookerFlips"), S.listed("cookerflips"))
        self.assertEqual(S.listed("@COOKERFLIPS"), S.listed("cookerflips"))
        private = [h for e in shillers.entries() if e.get("sheet") != bubblemaps.SHEET for h in e.get("x", [])
                   if h.lower() not in on]
        self.assertTrue(private)                                          # the owner's own sheets
        for h in private:
            self.assertIsNone(S.listed(h))
            self.assertEqual((S.fact(h, "en"), S.mark(h, "hr")), ("", ""))
        self.assertIsNone(S.listed(""))
        self.assertIsNone(S.listed("nobody_at_all_1"))
        self.assertEqual(S.fact("CookerFlips", "en"), "Listed by Bubblemaps on 15 Dec 2026.")
        self.assertEqual(S.fact("CookerFlips", "hr"), "Na popisu Bubblemapsa od 15.12.2026.")
        self.assertEqual(
            S.mark("CookerFlips", "en"),
            "<p class=mut>Bubblemaps listed this account on 15 Dec 2026 among accounts they say were paid repeatedly "
            "by one source. Their finding, not our measurement. <a href=\"https://x.com/bubblemaps/status/"
            "2132883434989404544\" style='color:var(--acc);font-weight:600' target=_blank rel=\"nofollow noopener\">Their post ↗</a></p>")
        self.assertIn("Bubblemaps je 15.12.2026. ovaj račun stavio na popis računa koje je, kako navode, isti izvor "
                      "plaćao više puta. To je njihov nalaz, a ne naše mjerenje. <a ", S.mark("cookerflips", "hr"))
        notes = {str(e.get(k)) for e in shillers.entries() for k in ("note", "price") if e.get(k)}
        for h in on:
            for lang in ("en", "hr"):
                out = S.mark(h, lang) + S.fact(h, lang)
                self.assertNotIn("$", out)
                self.assertFalse(WALLET.search(out))
                self.assertFalse([n for n in notes if len(n) > 3 and n in out])
                for word in ("scam", "shill", "prevar", "plaćeni shill"):
                    self.assertNotIn(word, out.lower())
        os.environ["SVJEDODZBA_OZNAKA_BEZ"] = "someone, @CookerFlips"
        self.assertIsNone(S.listed("cookerflips"))
        self.assertEqual((S.fact("cookerflips", "en"), S.mark("CookerFlips", "en")), ("", ""))
        self.assertIsNotNone(S.listed("dior100x"))

    def test_switch_values(self):
        self.assertFalse(S.javno("GGMCRYPTO"))
        self.assertEqual(S.oznaka(), "")
        for v in ("1", "sve", "all", "*", ""):                            # there is no "all" value
            os.environ["SVJEDODZBA_JAVNO"] = v
            self.assertFalse(S.javno("GGMCRYPTO"))
        os.environ["SVJEDODZBA_JAVNO"] = " ggmcrypto, @EarlyChad_ ,"
        self.assertTrue(S.javno("GGMCRYPTO") and S.javno("earlychad_"))
        self.assertFalse(S.javno("SOLORACLE8s") or S.javno(""))
        for v, want in (("app", "app"), (" JAVNO ", "javno"), ("1", ""), ("da", ""), ("public", "")):
            os.environ["SVJEDODZBA_OZNAKA"] = v
            self.assertEqual(S.oznaka(), want)

    def test_missing_file_or_table_gives_empty_and_rows_are_read_back(self):
        import sqlite3
        keep = mock.patch.dict(os.environ)                                # another module may have left KOL_DB set
        keep.start()
        self.addCleanup(keep.stop)
        os.environ.pop("KOL_DB", None)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(kstore, "DB", os.path.join(tmp, "kol.db")):
            self.assertEqual((S.seven("ana"), S.seven_by_token(tok("A"))), ({}, []))      # no file
            sqlite3.connect(os.path.join(tmp, "svjedodzba.db")).close()
            self.assertEqual((S.seven("ana"), S.seven_by_token(tok("A"))), ({}, []))      # an empty file
            con = sqlite3.connect(os.path.join(tmp, "svjedodzba.db"))
            con.execute("CREATE TABLE other (x)")
            con.commit()
            self.assertEqual((S.seven("ana"), S.seven_by_token(tok("A"))), ({}, []))      # no table
            con.close()
            s7 = T.connect(os.path.join(tmp, "svjedodzba.db"))
            s7.execute("INSERT INTO call7 (handle, token, ts, r7d, stanje) VALUES ('ana', ?, 5, 0.25, 'ok')", (tok("A"),))
            s7.execute("INSERT INTO call7 (handle, token, ts, r7d, stanje) VALUES ('bruno', ?, 9, NULL, 'bez_cijene')",
                       (tok("A"),))
            s7.commit()
            s7.close()
            self.assertEqual(S.seven("ana"), {tok("A"): (5, 0.25, "ok")})
            self.assertEqual(S.seven("nobody"), {})
            self.assertEqual(S.seven_by_token(tok("A")), [("ana", 5, 0.25, "ok"), ("bruno", 9, None, "bez_cijene")])
        self.assertEqual(S.card([], {}, None, "en", NOW).count("<p"), 1)
        self.assertEqual(S.line([], {}, "hr", NOW), "")

    def test_every_singular_and_plural_form_of_the_app_card_has_its_english_pair(self):
        # ui/i18n never cuts a sentence after a digit, so "Ovdje je ubrojen 21. Ostali ..." is ONE segment: every
        # combination of singular / plural called, singular / plural counted, with and without "the others"
        bad = {}
        for n in list(range(1, 33)) + [101, 111, 121]:
            clean = [cc(f"A{i}", 10 + i) for i in range(n)]
            c7 = c7_of(clean, {f"A{i}": 0.5 for i in range(n)})
            for called in [None] + list(range(n, n + 33)) + [n + 100, n + 110, n + 120]:
                html = S.card(clean, c7, called, "hr", NOW, app=True)
                missing, out = english(html)
                for m in missing:
                    bad.setdefault(m, (n, called))
                if not missing:
                    for hr in ("Ovdje", "Ostali", "pozvao", "koji je", "koje je"):
                        self.assertNotIn(hr, out, (n, called))
        self.assertEqual(bad, {})                # a missing segment would be sent to the paid translation
        clean = [cc(f"A{i}", 10 + i) for i in range(21)]
        c7 = c7_of(clean, {f"A{i}": 0.5 for i in range(21)})
        out = english(S.card(clean, c7, 22, "hr", NOW, app=True))[1]
        self.assertIn("In that period the account called 22 tokens. Counted here: 21. The others had no measured "
                      "price or were posted after the price had already doubled.", out)
        out = english(S.card(clean[:2], c7, 21, "hr", NOW, app=True))[1]
        self.assertIn("Tokens the account called in that period: 21. 2 are counted here. The others had no measured "
                      "price or were posted after the price had already doubled.", out)


def site_db(path):
    """ana: 12 clean calls (3 to 25 days old) + one late call; bruno: 5 clean calls; CookerFlips (on the Bubblemaps
    list): 4 clean calls. All three have a public profile."""
    import json
    con = kstore.connect(path)
    for i in range(12):
        call(con, f"a{i}", tok(f"AN{i:02d}"), "ana", NOW - (3 + 2 * i) * D, r1=0.1 if i % 3 else -0.1,
             r24=None if i == 5 else (0.4 if i % 2 else -0.4), mx=0.5)
    call(con, "alate", tok("ALATE"), "ana", NOW - 14 * D, pre=2.0)
    for i in range(5):
        call(con, f"b{i}", tok(f"BR{i:02d}"), "bruno", NOW - (9 + i) * D)
    for i in range(4):
        call(con, f"c{i}", tok(f"CF{i:02d}"), "CookerFlips", NOW - (10 + i) * D, r24=0.2)
    con.executemany("INSERT INTO kols (handle, name, followers, score, stats, bot) VALUES (?,?,?,?,?,0)",
                    [(h, h.title(), 5000, sc, json.dumps({"measured": m, "hit_rate": 0.5, "med_max24": 0.5,
                                                          "rug_rate": 0.0}))
                     for h, sc, m in (("ana", 60, 12), ("bruno", 50, 5), ("CookerFlips", 40, 4))])
    con.commit()
    return con


def fill7(path, con, handle, skip=()):
    """A 7-day row for every clean call of the handle that is 7 days old: +50 %, -20 %, not traded, no price in turn."""
    s7 = T.connect(path)
    n = 0
    for i, c in enumerate(reversed(KS.clean_calls(con, handle, now=NOW))):
        if c["ts"] > NOW - 7 * D or c["token"] in skip:
            continue
        r, st = ((0.5, "ok"), (-0.2, "ok"), (None, "bez_trgovanja"), (None, "bez_cijene"))[i % 4]
        s7.execute("INSERT OR REPLACE INTO call7 (handle, token, ts, r7d, stanje, pool) VALUES (?,?,?,?,?,'P')",
                   (handle, c["token"], c["ts"], r, st))
        n += 1
    s7.commit()
    s7.close()
    return n


class _Stranice(unittest.TestCase):
    ENV = ("SVJEDODZBA_JAVNO", "SVJEDODZBA_OZNAKA", "SVJEDODZBA_OZNAKA_BEZ", "KOL_DB", "RENDER_EXTERNAL_URL",
           "MINUTE_DB", "MOC_DB")

    def setUp(self):
        from ui import javniteret, kolsummary, public
        self.public = public
        self._tmp = tempfile.TemporaryDirectory()
        self.kol = os.path.join(self._tmp.name, "kol.db")
        self.s7 = os.path.join(self._tmp.name, "svjedodzba.db")
        self._env = {k: os.environ.pop(k, None) for k in self.ENV}
        os.environ["KOL_DB"] = self.kol
        os.environ["RENDER_EXTERNAL_URL"] = "https://example.com"
        os.environ["MINUTE_DB"] = os.path.join(self._tmp.name, "minute.db")
        os.environ["MOC_DB"] = os.path.join(self._tmp.name, "moc.db")
        self._kdb = mock.patch.object(kstore, "DB", self.kol)
        self._kdb.start()
        self.con = site_db(self.kol)
        self._clock = mock.patch.object(time, "time", lambda: float(NOW))    # frozen clock
        self._clock.start()
        self._forget = lambda: (public._cache.clear(), KS._BASE.clear(), kolsummary._VCACHE.clear(),
                                javniteret.forget())
        self._forget()

    def tearDown(self):
        self._clock.stop()
        self._kdb.stop()
        self.con.close()
        for k, v in self._env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        self._forget()
        self._tmp.cleanup()


class JavniProfil(_Stranice):
    """Step 3: ui/public.profile(). Off = byte for byte as before; on = only the named profile's body changes."""

    def page(self, handle, lang="en"):
        self._forget()
        return self.public.profile(handle, lang)

    def pages(self):
        return {(h, lang): self.page(h, lang) for h in ("ana", "bruno", "CookerFlips") for lang in ("en", "hr")}

    def test_switches_unset_nothing_runs_and_the_pages_are_as_without_the_file(self):
        before = self.pages()
        self.assertTrue(all(before.values()))
        for h in ("ana", "bruno", "CookerFlips"):
            fill7(self.s7, self.con, h)
        boom = mock.Mock(side_effect=AssertionError("ui/svjedodzba must not run with the switches unset"))
        names = [n for n in dir(S) if callable(getattr(S, n)) and getattr(getattr(S, n), "__module__", "") == S.__name__]
        self.assertGreaterEqual(len(names), 12)
        with mock.patch.multiple(S, **{n: boom for n in names}):
            self.assertEqual(self.pages(), before)
        boom.assert_not_called()
        for env in ("SVJEDODZBA_JAVNO", "SVJEDODZBA_OZNAKA"):                # an empty value is unset too
            os.environ[env] = ""
        with mock.patch.multiple(S, **{n: boom for n in names}):
            self.assertEqual(self.pages(), before)
        os.environ["SVJEDODZBA_OZNAKA"] = "app"                              # the app's value changes no public page
        os.environ["SVJEDODZBA_JAVNO"] = "1"                                 # and "1" names no handle
        self.assertEqual(self.pages(), before)
        self.assertEqual((len(self.public.L["en"]["ccols"]), len(self.public.L["hr"]["ccols"])), (7, 7))
        self.assertNotIn(">7 d<", "".join(before.values()))
        self.assertNotIn("Bubblemaps", "".join(before.values()))

    def test_a_named_handle_changes_only_that_profile(self):
        before = self.pages()
        n = fill7(self.s7, self.con, "ana")
        fill7(self.s7, self.con, "bruno")
        os.environ["SVJEDODZBA_JAVNO"] = "ANA"
        after = self.pages()
        for key in before:
            if key[0] != "ana":
                self.assertEqual(after[key], before[key], key)
        en, hr = after[("ana", "en")], after[("ana", "hr")]
        self.assertNotEqual(en, before[("ana", "en")])
        self.assertEqual(n, 10)                                              # 12 clean calls, 2 younger than 7 days
        # the card sits directly before the calls table, inside "More"
        card = "<h2 class=s id=card>Report card: 1 hour, 1 day and 7 days after the call</h2>"
        self.assertEqual(en.count(card), 1)
        self.assertLess(en.index("<details class=fp-more id=more>"), en.index(card))
        self.assertLess(en.index(card), en.index("<h2 class=s id=calls>"))
        between = en[en.index(card):en.index("<h2 class=s id=calls>")]
        self.assertIn("10 tokens this account called from 2026-11-25 to 2026-12-13, one call per token.", between)
        self.assertIn("After 1 hour: 7 higher, 3 lower, 0 without a price.", between)
        self.assertIn("After 1 day: 4 higher, 5 lower, 1 without a price.", between)
        self.assertIn("After 7 days: 3 higher, 3 lower, 2 not traded, 2 without a price.", between)
        self.assertIn("In that period the account called 11 tokens. 10 are counted here.", between)   # + the late one
        self.assertNotIn("%", between)
        self.assertIn("<h2 class=s id=card>Svjedodžba: 1 sat, 1 dan i 7 dana nakon poziva</h2>", hr)
        self.assertIn("Nakon 7 dana: 3 skuplje, 3 jeftinije, 2 se nije trgovalo, 2 bez cijene.", hr)
        # the first-screen line: after the verdict block, before the chart, linking to the card
        line = ("<p class=mut>A week after the call: 3 of 10 tokens priced higher, 2 not traded. "
                "<a href=#card style='color:var(--acc);font-weight:600'>Details</a></p>")
        self.assertEqual(en.count(line), 1)
        self.assertLess(en.index("<div class=fp id=follow>"), en.index(line))
        self.assertLess(en.index(line), en.index("<details class=fp-more id=more>"))
        self.assertEqual(before[("ana", "en")], en.replace(line, "").replace(between, "").replace(
            '<a href="#card">report card</a> · ', "").replace("More: report card, ", "More: ").replace(
            self._head(en), self._head(before[("ana", "en")])).replace(
            self._body(en), self._body(before[("ana", "en")])))
        self.assertIn('<a href="#card">svjedodžba</a> · ', hr)
        # the table: 8 header cells, 5 of them right-aligned, the 7 d cell right after the 24 h cell
        self.assertEqual(self._head(en), "<th>Date</th><th>Token</th><th class=n>Market cap</th><th class=n>1 h</th>"
                                         "<th class=n>24 h</th><th class=n>7 d</th><th class=n>24h peak</th><th>Post</th>")
        self.assertIn("<th class=n>7 d</th><th class=n>Vrh 24 h</th>", hr)
        rows = self._body(en).split("</tr>")[:-1]
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(r.count("<td") == 8 for r in rows))
        cells = [r.split("<td")[6] for r in rows]                            # newest first
        self.assertEqual(sum("not yet" in c for c in cells), 2)
        self.assertEqual(sum("+50%" in c for c in cells), 3)
        self.assertEqual(sum("not traded" in c for c in cells), 2)
        self.assertEqual(sum(">–<" in c for c in cells), 2)
        self.assertEqual(sum("pos" in c for c in cells), 3)                  # = "3 higher" of the 7-day sentence
        old_rows = self._body(before[("ana", "en")]).split("</tr>")[:-1]
        for new, old in zip(rows, old_rows):                                 # every other cell is unchanged
            cut = new.split("<td")
            self.assertEqual("<td".join(cut[:6] + cut[7:]), old)

    def _table(self, html):
        t = html[html.index("<h2 class=s id=calls>"):]
        return t[t.index("<table>"):t.index("</table>")]

    def _head(self, html):
        t = self._table(html)
        return t[t.index("<tr>") + 4:t.index("</tr>")]

    def _body(self, html):
        t = self._table(html)
        return t[t.index("<tbody>") + 7:t.index("</tbody>")]

    def test_called_counts_only_first_calls_inside_the_printed_period(self):
        d1 = NOW - 25 * D                                                    # ana's oldest clean call, 01:00 UTC
        call(self.con, "pre1", tok("PRE1"), "ana", d1 - 10 * H, pre=2.0)     # the calendar day BEFORE the period
        call(self.con, "pre2", tok("PRE2"), "ana", d1 - 20 * H, mx=None, r24=None, r1=None)
        call(self.con, "bias", tok("BIAS"), "ana", d1 + 3 * D, src="kol_win")   # found afterwards through a winner search
        call(self.con, "unm", tok("UNM"), "ana", d1 + 2 * D, mx=None, r24=None, r1=None)   # inside, never measured
        call(self.con, "post", tok("POST"), "ana", NOW - 7 * D + H, pre=3.0)    # after the last counted call (d2)
        self.con.commit()
        fill7(self.s7, self.con, "ana")
        clean = KS.clean_calls(self.con, "ana", now=NOW)
        k = S.counts(clean, S.seven("ana"), NOW)
        self.assertEqual((k["n"], k["d1"], k["d2"]), (10, d1, NOW - 7 * D))
        self.assertEqual(S.called(self.con, "ana", clean, S.seven("ana"), NOW), 12)   # 10 + the late one + UNM
        os.environ["SVJEDODZBA_JAVNO"] = "ana"
        en = self.page("ana", "en")
        self.assertIn("10 tokens this account called from 2026-11-25 to 2026-12-13, one call per token.", en)
        self.assertIn("In that period the account called 12 tokens. 10 are counted here. The others had no measured "
                      "price or were posted after the price had already doubled.", en)

    def test_not_covered_yet_shows_one_sentence_and_no_line(self):
        fill7(self.s7, self.con, "ana", skip=(tok("AN10"),))                 # a 23-day-old call has no row yet
        os.environ["SVJEDODZBA_JAVNO"] = "ana"
        en = self.page("ana")
        self.assertIn("<h2 class=s id=card>Report card: 1 hour, 1 day and 7 days after the call</h2>"
                      "<p class=mut>No call older than 7 days with a measured price yet.</p><h2 class=s id=calls>", en)
        self.assertNotIn("A week after the call", en)
        self.assertEqual(en.count(">measuring<"), 1)
        os.remove(self.s7)                                                   # named, but the night job never ran
        en = self.page("ana")
        self.assertIn("No call older than 7 days with a measured price yet.", en)
        self.assertEqual(en.count(">measuring<"), 10)

    def test_title_canonical_robots_and_json_ld_do_not_change(self):
        import re
        before = self.pages()
        for h in ("ana", "CookerFlips"):
            fill7(self.s7, self.con, h)
        os.environ["SVJEDODZBA_JAVNO"] = "ana,cookerflips"
        os.environ["SVJEDODZBA_OZNAKA"] = "javno"
        after = self.pages()

        def meta(html):
            head = html[:html.index("</head>")]
            return (head, re.findall(r"<script type=\"application/ld\+json\">.*?</script>", html, re.S),
                    re.findall(r"<meta name=\"?robots[^>]*>", html), re.findall(r"<link rel=\"?canonical[^>]*>", html),
                    re.findall(r"<title>.*?</title>", html, re.S))
        for key in before:
            self.assertEqual(meta(after[key]), meta(before[key]), key)
        self.assertNotEqual(after[("CookerFlips", "en")], before[("CookerFlips", "en")])
        self.assertIn("noindex", before[("CookerFlips", "en")][:before[("CookerFlips", "en")].index("</head>")])
        self.assertEqual(after[("bruno", "hr")], before[("bruno", "hr")])
        for key in before:                                                   # no new address-shaped string
            self.assertEqual(set(WALLET.findall(after[key])), set(WALLET.findall(before[key])), key)

    def test_mark_only_with_javno_and_only_on_a_listed_profile(self):
        before = self.pages()
        mark_en = S.mark("CookerFlips", "en")
        self.assertTrue(mark_en)
        os.environ["SVJEDODZBA_OZNAKA"] = "javno"
        after = self.pages()
        for key in before:
            if key[0] != "CookerFlips":
                self.assertEqual(after[key], before[key], key)
        en = after[("CookerFlips", "en")]
        self.assertEqual(en.replace(mark_en, ""), before[("CookerFlips", "en")])    # one paragraph, nothing else
        self.assertLess(en.index("<div class=fp id=follow>"), en.index(mark_en))    # below the verdict
        self.assertLess(en.index(mark_en), en.index("<details class=fp-more id=more>"))
        self.assertIn("Bubblemaps je 15.12.2026. ovaj račun stavio na popis", after[("CookerFlips", "hr")])
        self.assertNotIn("id=card", en)                                      # independent of the card switch
        os.environ["SVJEDODZBA_OZNAKA_BEZ"] = "cookerflips"
        self.assertEqual(self.pages(), before)
        del os.environ["SVJEDODZBA_OZNAKA_BEZ"]
        fill7(self.s7, self.con, "CookerFlips")
        os.environ["SVJEDODZBA_JAVNO"] = "CookerFlips"
        en = self.page("CookerFlips")
        self.assertIn("<p class=mut>The list does not say that any single call shown here was paid.</p>"
                      "<p class=mut>Past measurements, not a forecast. Not financial advice.</p><h2 class=s id=calls>", en)
        self.assertLess(en.index("A week after the call"), en.index(mark_en))       # line, then the mark, then the chart
        os.environ["SVJEDODZBA_OZNAKA"] = "app"
        en = self.page("CookerFlips")
        self.assertNotIn("Bubblemaps", en)
        self.assertNotIn("The list does not say", en)
        self.assertIn("id=card", en)

    def test_an_error_in_the_block_leaves_the_page_as_it_was(self):
        before = self.page("ana")
        fill7(self.s7, self.con, "ana")
        os.environ["SVJEDODZBA_JAVNO"] = "ana"
        with mock.patch.object(S, "card", side_effect=RuntimeError("x")):
            self.assertEqual(self.page("ana"), before)


def english(html):
    """(segments ui/i18n_en.json does not have, the English page): an English walk with the automatic translation
    switched off, so a segment that would need a paid AI call in production shows up as missing
    (tests/test_kolprati_offline.english)."""
    from ui import i18n
    missing = []
    i18n._load()
    tok_ = i18n.LANG.set("en")
    try:
        with mock.patch.object(i18n, "_auto", {}), \
                mock.patch.object(i18n, "_queue", lambda k, label=False: missing.append(k)):
            names = i18n._NAMES.set(i18n._names_rx(html))
            out = i18n._walk(html)
            i18n._NAMES.reset(names)
    finally:
        i18n.LANG.reset(tok_)
    return missing, out


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class AppProfil(_Stranice):
    """Step 4: ui/kol.profile(). The card for a covered account (no switch), the mark only when switched on."""

    def page(self, handle):
        from ui import kol as ukol
        self._forget()
        with mock.patch("ui.kol.ap_follows", return_value={}):
            return ukol.kol_page(handle, {})[1]

    def test_without_the_file_and_the_switch_the_app_profile_is_as_it_was(self):
        before = {h: self.page(h) for h in ("ana", "CookerFlips")}
        for html in before.values():
            self.assertNotIn("Svjedodžba", html)
            self.assertNotIn("Bubblemaps", html)
        fill7(self.s7, self.con, "ana", skip=(tok("AN10"),))                 # rows, but one old call is not measured
        self.assertEqual({h: self.page(h) for h in before}, before)          # not covered: no card, nothing else
        os.environ["SVJEDODZBA_JAVNO"] = "ana,CookerFlips"                   # the public switch is not the app's
        self.assertEqual({h: self.page(h) for h in before}, before)

    def test_card_for_a_covered_account_inside_vise_before_the_numbers(self):
        before = self.page("ana")
        fill7(self.s7, self.con, "ana")
        html = self.page("ana")
        head = '<h2 class="ms-h2 nosec"><span>Svjedodžba: 1 sat, 1 dan i 7 dana nakon poziva</span></h2>'
        self.assertEqual(html.count(head), 1)
        card = html[html.index(head):html.index("Mjerenja iz prošlosti, ne prognoza. Nije financijski savjet.</p>") + 64]
        self.assertEqual(html.replace(card, ""), before)                     # one block, nothing else moved
        fold = html.index("<details class=kl-vise id=ostalo>")
        self.assertLess(fold, html.index(head))
        self.assertLess(html.index("</summary>", fold), html.index(head))
        self.assertIn("<p class=ms-hint>10 tokena koje je račun pozvao od 2026-11-25 do 2026-12-13, jedan poziv po "
                      "tokenu. Uspoređeno s cijenom kod poziva, prije troška trgovanja.</p>"
                      "<p>Nakon 1 sata: 7 skuplje, 3 jeftinije, 0 bez cijene.</p>"
                      "<p>Nakon 1 dana: 4 skuplje, 5 jeftinije, 1 bez cijene.</p>"
                      "<p>Nakon 7 dana: 3 skuplje, 3 jeftinije, 2 se nije trgovalo, 2 bez cijene.</p>", card)
        self.assertIn("U tom je razdoblju račun pozvao 11 tokena. Ovdje ih je ubrojeno 10.", card)
        self.assertNotIn("%", card)
        self.assertNotIn("adm-only", card)                                   # every role that opens the page sees it
        self.assertNotIn("Popis ne govori", card)
        self.assertFalse(WALLET.search(card))

    def test_no_fold_no_card(self):
        from ui import kolprati as KP
        fill7(self.s7, self.con, "ana")
        self.assertIn("Svjedodžba", self.page("ana"))
        with mock.patch.object(KP, "detail", side_effect=RuntimeError("x")):   # the branch without the first screen
            html = self.page("ana")
        self.assertNotIn("kl-vise id=ostalo", html)
        self.assertNotIn("Svjedodžba", html)

    def test_mark_for_app_and_javno_absent_when_unset(self):
        before = self.page("CookerFlips")
        mark = S.mark("CookerFlips", "hr", cls="ms-hint")
        self.assertTrue(mark.startswith("<p class=ms-hint>Bubblemaps je 15.12.2026. ovaj račun stavio na popis"))
        for v in ("app", "javno"):
            os.environ["SVJEDODZBA_OZNAKA"] = v
            html = self.page("CookerFlips")
            self.assertEqual(html.replace(mark, ""), before, v)
            self.assertLess(html.index("kl-dh"), html.index(mark))           # under the header, above everything else
            self.assertLess(html.index(mark), html.index("id=pracenje"))
            self.assertEqual(self.page("ana").count("Bubblemaps"), 0)        # never on an unlisted account
        for v in ("", "1", "da"):
            os.environ["SVJEDODZBA_OZNAKA"] = v
            self.assertEqual(self.page("CookerFlips"), before, v)
        os.environ["SVJEDODZBA_OZNAKA"] = "app"
        os.environ["SVJEDODZBA_OZNAKA_BEZ"] = "CookerFlips"
        self.assertEqual(self.page("CookerFlips"), before)
        del os.environ["SVJEDODZBA_OZNAKA_BEZ"]
        fill7(self.s7, self.con, "CookerFlips")
        html = self.page("CookerFlips")
        self.assertIn("<p class=ms-hint>Popis ne govori da je ijedan ovdje prikazani poziv bio plaćen.</p>", html)
        for word in ("plaćeni shill", "prevarant", "scam"):                  # the fact and its source, no label
            self.assertNotIn(word, html[html.index("kl-dh"):html.index("id=pracenje")])

    def test_every_app_sentence_has_its_english_pair(self):
        import json
        with open(os.path.join(ROOT, "ui", "i18n_en.json"), encoding="utf-8") as f:
            raw = f.read()
        self.assertEqual(raw, json.dumps(json.loads(raw), ensure_ascii=False) + "\n")   # still one line
        base = {h: set(english(self.page(h))[0]) for h in ("ana", "CookerFlips")}
        fill7(self.s7, self.con, "ana")
        fill7(self.s7, self.con, "CookerFlips")
        os.environ["SVJEDODZBA_OZNAKA"] = "app"
        for h in ("ana", "CookerFlips"):
            missing, out = english(self.page(h))
            self.assertEqual(sorted(set(missing) - base[h]), [], h)          # nothing new would need a paid call
        self.assertIn("Report card: 1 hour, 1 day and 7 days after the call", out)
        self.assertIn("4 tokens this account called from 2026-12-07 to 2026-12-10, one call per token. Compared with "
                      "the price at the call, before trading cost.", out)
        self.assertIn("After 1 hour: 4 higher, 0 lower, 0 without a price.", out)
        self.assertIn("After 7 days: 1 higher, 1 lower, 1 not traded, 1 without a price.", out)
        self.assertIn("Not traded means almost nobody traded the token in the day before the 7-day mark", out)
        self.assertIn("In that period the account called 4 tokens. 4 are counted here.", out)
        self.assertIn("Past measurements, not a forecast. Not financial advice.", out)
        self.assertIn("Bubblemaps listed this account on 15.12.2026 among accounts they say were paid repeatedly by "
                      "one source. Their finding, not our measurement.", out)   # the app's English keeps the app's date
        self.assertIn(">Their post ↗</a>", out)
        self.assertIn("The list does not say that any single call shown here was paid.", out)
        for hr in ("Svjedodžba", "skuplje", "Njihova objava", "Popis ne govori"):
            self.assertNotIn(hr, out)
        self.assertNotIn("The others", out)                                  # CookerFlips: 4 called, 4 counted
        missing, out = english(self.page("ana"))                             # 11 called, 10 counted
        self.assertIn("In that period the account called 11 tokens. 10 are counted here. The others had no measured "
                      "price or were posted after the price had already doubled.", out)

    def test_an_account_with_one_call_reads_in_english_without_a_paid_translation(self):
        import json
        call(self.con, "s0", tok("SOLO"), "solo", NOW - 10 * D)
        self.con.execute("INSERT INTO kols (handle, name, followers, score, stats, bot) VALUES (?,?,?,?,?,0)",
                         ("solo", "Solo", 5000, 30, json.dumps({"measured": 1, "hit_rate": 1.0, "med_max24": 0.3,
                                                                 "rug_rate": 0.0})))
        self.con.commit()
        base = set(english(self.page("solo"))[0])
        self.assertEqual(fill7(self.s7, self.con, "solo"), 1)
        hr = self.page("solo")
        self.assertIn("<p class=ms-hint>1 token koji je račun pozvao od 2026-12-10 do 2026-12-10, jedan poziv po "
                      "tokenu. Uspoređeno s cijenom kod poziva, prije troška trgovanja.</p>", hr)
        self.assertIn("<p class=ms-hint>U tom je razdoblju račun pozvao 1 token. Ovdje je ubrojen 1.</p>", hr)
        missing, out = english(hr)
        self.assertEqual(sorted(set(missing) - base), [])
        self.assertIn("Tokens this account called from 2026-12-10 to 2026-12-10: 1, one call per token. Compared with "
                      "the price at the call, before trading cost.", out)
        self.assertIn("Tokens the account called in that period: 1. Counted here: 1.", out)   # right for 1 and for 21
        for word in ("tokens. ", "1 tokens", "1 are", "The others", "Ostali", "koji je"):
            self.assertNotIn(word, out[out.index("Report card"):out.index("Past measurements")])


if __name__ == "__main__":
    unittest.main()
