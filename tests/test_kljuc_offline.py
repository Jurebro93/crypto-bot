"""22.12. (lane K): the graduation tracker changes from the hackathon CoinGecko key to MemeSonar's own key.
Offline: a fake CoinGecko, a fake Solana node, the real day file in a temporary folder.

  python3 -m unittest tests.test_kljuc_offline
"""
import contextlib
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
import urllib.error
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from event_calendar import http as H  # noqa: E402
from longtail import paused  # noqa: E402
from longtail import check, collect, creators, gecko as G, jobs, kljuc, kohorta as K, lanac, life, lt2  # noqa: E402
from longtail import prvi, store, vlastiti as V, wallets  # noqa: E402

HACK_KEY, OWN_KEY = "hack-test-key", "own-test-key"
CUT = int(datetime(2026, 12, 31, 23, tzinfo=timezone.utc).timestamp())
ENV = ("LONGTAIL_CG_KEY", "COINGECKO_API_KEY", "COINGECKO_DEMO", "LONGTAIL_USE_MAIN_KEY", "LONGTAIL_OWN_FROM",
       "MAKRO_HACKATHON_KEY", "CG_DAILY_CALLS", "CG_TRACKER_DAY", "CG_RESERVE", "LONGTAIL_CHECK_RPC_URL")


def utc(*a):
    return int(datetime(*a, tzinfo=timezone.utc).timestamp())


class Cg:
    """CoinGecko: answers by path, remembers (path, key) of every request."""

    def __init__(self, clock):
        self.clock, self.log, self.price, self.liq, self.code, self.hidden = clock, [], {}, {}, {}, set()

    def __call__(self, req, timeout=None):
        url = req.full_url
        key = req.get_header("X-cg-pro-api-key")
        path = url.split("/api/v3")[-1] if "coingecko" in url else "FREE" + url
        self.log.append((path, key))
        code = self.code.get(key)
        if code:
            raise urllib.error.HTTPError(url, code, "no", {}, io.BytesIO(b'{"status":{"error_code":10002}}'))
        if path == "/key":
            return io.BytesIO(b'{"plan":"Analyst","current_total_monthly_calls":10}')
        if "/pools/multi/" in path:
            out = [self.pool(p) for p in path.split("/multi/")[1].split("?")[0].split(",") if p not in self.hidden]
            return io.BytesIO(json.dumps({"data": out}).encode())
        if "/ohlcv/" in path:
            before = int(re.search(r"before_timestamp=(\d+)", path).group(1)) if "before_timestamp" in path else self.clock()
            step = 60 if "/minute" in path else 3600 if "/hour" in path else 86400
            n = 361 if step == 60 else 171 if step == 3600 else 9
            top = int(before) // step * step
            rows = [[top - i * step, 3e-5, 3e-5, 3e-5, 3e-5, 900.0] for i in range(1, n)]
            return io.BytesIO(json.dumps({"data": {"attributes": {"ohlcv_list": rows}}}).encode())
        return io.BytesIO(b'{"data": []}')

    def pool(self, p):
        x = self.price.get(p, 3e-5)
        return {"attributes": {"address": p, "name": p + " / SOL", "pool_created_at": None, "base_token_price_usd": str(x),
                               "fdv_usd": str(x * 1e9), "reserve_in_usd": str(self.liq.get(p, 12000)),
                               "volume_usd": {"h1": "5000", "h24": "90000"}, "transactions": {}},
                "relationships": {"base_token": {"data": {"id": "solana_" + token(p)}},
                                  "quote_token": {"data": {"id": "solana_" + collect.WSOL}},
                                  "dex": {"data": {"id": "pumpswap"}}}}

    def paths(self, part):
        return [p for p, _k in self.log if part in p]


def token(pool):
    return "T" + pool + "pump"


class Node:
    """Solana: a list of (signature, time, pool or None); the pool accounts are checked by a patched _verified."""

    def __init__(self):
        self.sigs, self.dead, self.unread, self.calls = [], False, set(), 0

    def add(self, sig, ts, pool=None):
        self.sigs.append((sig, ts, pool))
        self.sigs.sort(key=lambda s: -s[1])

    def call(self, method, params):
        self.calls += 1
        if self.dead:
            return None
        if method == "getSignaturesForAddress":
            if params[0] != K.ANCHOR:
                return []
            rows, opts = [s for s in self.sigs if s[1] <= time.time() - 13], params[1]     # finalized
            if opts.get("before"):
                i = [s[0] for s in rows].index(opts["before"])
                rows = rows[i + 1:]
            return [{"signature": s, "blockTime": t, "err": None} for s, t, _p in rows[:opts["limit"]]]
        if method == "getTransaction":
            if params[0] in self.unread:
                return None
            return {"sig": params[0], "row": next(s for s in self.sigs if s[0] == params[0])}
        return None


def fake_migration(tx):
    _s, ts, pool = tx["row"]
    return {"token": token(pool), "pool": pool, "created_ts": ts} if pool else None


class Base(unittest.TestCase):
    NOW = CUT + 3600 * 24 * 4 + 1800

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = self.NOW
        env = mock.patch.dict(os.environ, {"DATA_DIR": self.tmp.name, "LONGTAIL_DIR": self.tmp.name + "/lt"})
        env.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(env.stop)
        for k in ENV:
            os.environ.pop(k, None)
        os.environ["COINGECKO_API_KEY"] = OWN_KEY
        self.cg, self.node = Cg(lambda: self.t), Node()
        self.node.add("old", self.NOW - 30 * 86400)
        for p in (mock.patch.object(time, "time", lambda: self.t), mock.patch.object(time, "sleep", lambda s: None),
                  mock.patch.object(H, "_now", lambda: self.t), mock.patch.object(H, "_pace_shared", lambda u: None),
                  mock.patch.object(H, "_gate", lambda *a: [0, 0, 0]),
                  mock.patch.object(K, "migration", fake_migration),
                  mock.patch.object(K, "_verified", lambda node, c: list(c)),
                  mock.patch.object(lanac, "_sol", lambda tx, pool: 85.0),
                  mock.patch.object(creators, "step", lambda *a, **k: {"rpc": 0, "more": False, "ok": True})):
            p.start()
            self.addCleanup(p.stop)
        life._C.update(t=0.0, list=None)
        self.said = []

    def day(self, **jobs_):
        """The shared day file as the other jobs left it."""
        n = sum(jobs_.values())
        with open(H._cg_day_file(), "w") as f:
            json.dump({"day": H._day(self.t), "n": n, "jobs": jobs_, "free": {}, "e429": {}, "last429": 0,
                       "prev": self.prev}, f)

    prev = {"day": "x", "n": 0, "prio": 0}

    def own(self):
        con = store.connect(self.tmp.name + "/s.db")
        self.addCleanup(con.close)
        self.gk = G.Gecko(opener=self.cg)
        self.con = con
        return V.Own(con, self.gk, self.node, None, None, lambda *a: self.said.append(" ".join(map(str, a))))

    def run_for(self, own, seconds, step=60):
        end = self.t + seconds
        while self.t < end:
            own.step(self.t)
            self.t += step

    def q(self, sql, *a):
        return self.con.execute(sql, a).fetchall()

    def used(self):
        return H._cg_read(self.t)["jobs"].get("bondanja", 0)


class Choice(Base):
    """Which key: by date, when it is missing, when it is refused; the old one never after the date."""

    def test_the_date_changes_a_running_client(self):
        os.environ["LONGTAIL_CG_KEY"] = HACK_KEY
        self.t = CUT - 5
        g = G.Gecko(opener=self.cg)
        self.assertEqual((g.key, g.own, g.pro), (HACK_KEY, "", True))
        g.pools(["A"])
        self.t = CUT + 1
        g.pools(["A"])
        self.assertEqual([k for _p, k in self.cg.log], [HACK_KEY, OWN_KEY])
        self.assertFalse(g.pro)
        self.assertEqual(H._cg_read(self.t)["jobs"], {"bondanja": 1})   # the first call is not in our day file

    def test_never_the_old_key_after_the_date(self):
        os.environ.update(LONGTAIL_CG_KEY=HACK_KEY, MAKRO_HACKATHON_KEY="1")
        self.t = CUT + 10
        self.assertEqual(kljuc.hackathon_key(), "")
        from makrosit import collect as MC
        self.assertEqual(MC._longtail_ok(), (False, ""))
        del os.environ["COINGECKO_API_KEY"]
        self.assertEqual(kljuc.pick()[0], kljuc.NONE)

    def test_a_deleted_key_moves_to_the_own_one_before_the_date(self):
        self.t = CUT - 86400
        self.assertEqual(kljuc.pick(), (kljuc.OWN, OWN_KEY, "missing"))

    def test_a_broken_date_is_the_built_in_one_and_never_is_never(self):
        os.environ["LONGTAIL_OWN_FROM"] = "31.12."
        self.assertEqual(kljuc.own_from(), CUT)
        os.environ.update(LONGTAIL_OWN_FROM="never", LONGTAIL_CG_KEY=HACK_KEY)
        self.assertEqual(kljuc.pick()[0], kljuc.HACK)

    def test_a_refused_key_is_noted_and_the_own_one_answers(self):
        os.environ["LONGTAIL_CG_KEY"] = HACK_KEY
        self.t = CUT - 86400
        g = G.Gecko(opener=self.cg)
        self.cg.code[HACK_KEY] = 401
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(len(g.pools(["A"])), 1)
        self.assertEqual([k for _p, k in self.cg.log], [HACK_KEY, HACK_KEY, OWN_KEY])   # the read, /key, the read again
        self.assertNotIn(HACK_KEY, out.getvalue())
        self.assertEqual(kljuc.pick()[2], "refused")
        with open(kljuc._file()) as f:
            self.assertNotIn(HACK_KEY, f.read())
        os.environ["LONGTAIL_CG_KEY"] = "a-new-key"          # a new key is not the refused one
        self.assertEqual(kljuc.pick()[0], kljuc.HACK)

    def test_one_refused_endpoint_is_not_a_refused_key(self):
        os.environ["LONGTAIL_CG_KEY"] = HACK_KEY
        self.t = CUT - 86400
        real = self.cg.__call__

        def opener(req, timeout=None):
            if "/info" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(b'{"error_code":10005}'))
            return real(req, timeout)
        with self.assertRaises(urllib.error.HTTPError):
            G.Gecko(opener=opener).token_info("T")
        self.assertIsNone(kljuc.refused())

    def test_the_token_check_reads_free_when_the_day_has_no_room(self):
        seen = []

        def fetch(req, timeout):
            seen.append(req.full_url)
            return contextlib.closing(io.BytesIO(b'{"data": []}'))
        os.environ["CG_DAILY_CALLS"] = "0"
        check._cg(fetch, "/x", {}, 5)
        os.environ["CG_DAILY_CALLS"] = "3000"
        check._cg(fetch, "/x", {}, 5)
        self.assertTrue(seen[0].startswith(G.PUBLIC) and seen[1].startswith(G.PRO), seen)
        self.assertEqual(H._cg_read(self.t)["jobs"], {"provjera": 1})


# 28.12.: these three hold the order among the jobs on the whole key, so they run without the memecoins' part of it (CG_MEME_UDIO=1, the way
# back). The same days with the part on: tests/test_petina_offline.py
@mock.patch.dict(os.environ, {"CG_MEME_UDIO": "1"})
class Budget(Base):
    """The own key's day: a hard part, the live jobs first, the month never passed."""

    def test_the_hard_part_of_a_day(self):
        os.environ["CG_DAILY_CALLS"] = "6000"
        self.t = utc(2027, 1, 5, 23, 30)
        ok = sum(H.cg_take_strict("bondanja")[0] for _ in range(1300))
        self.assertEqual(ok, 1000)
        os.environ["CG_DAILY_CALLS"] = "900"       # a small day: never more than a third
        self.assertEqual(H.cg_tracker_cap(H.cg_cap()), 300)
        os.environ.update(CG_DAILY_CALLS="6000", CG_TRACKER_DAY="5000")     # the env cannot raise it
        self.assertEqual(H.cg_tracker_cap(H.cg_cap()), 1000)

    def test_the_others_leave_the_trackers_part_only_while_it_runs(self):
        os.environ["CG_DAILY_CALLS"] = "2400"
        self.t = utc(2027, 1, 5, 11, 30)

        def midcap(**state):
            self.day()
            H._cg_update(lambda st: st.update(state))
            n = 0
            while H._cg_take(job="midcap"):
                n += 1
            return n
        self.assertEqual(midcap(), 1150)                            # as on origin/main: half an hour's share is left
        self.assertAlmostEqual(midcap(hold=self.t), 1150 - 67, delta=1)       # two hours of its 800 wait for a quiet one
        self.assertAlmostEqual(midcap(hold=self.t, late=self.t - 60), 1150 - 434, delta=1)   # all, when it was refused
        self.assertTrue(H.cg_take_strict("bondanja")[0])            # and the tracker still gets its calls
        self.assertEqual(midcap(hold=self.t - 3 * 3600), 1150)      # it stopped: nothing waits for it

    def test_the_month_stops_it(self):
        self.t = utc(2027, 1, 20, 12)
        H._cg_account_save({"ts": self.t, "tried": self.t, "credit": 100000, "used": 95500, "remaining": 4500,
                            "day": H._day(self.t), "n_at": 0})
        self.assertEqual(H.cg_take_strict("bondanja"), (False, "dnevni dio bondanja"))
        with self.assertRaises(G.NoCredit):
            G.Gecko(opener=self.cg).pools(["A"])
        self.assertEqual(self.cg.log, [])           # nothing sent, not even to the free API

    def test_a_new_month_and_a_new_day_start_from_zero(self):
        self.t = utc(2026, 12, 31, 23, 59)
        H._cg_account_save({"ts": self.t, "tried": self.t, "credit": 100000, "used": 99000, "remaining": 1000,
                            "day": H._day(self.t), "n_at": 0})
        self.assertEqual(H.cg_cap(), 0)
        self.day(veliki=1800, midcap=700)
        self.t += 120
        self.assertEqual(H.cg_cap(), 3000)          # last month's reading says nothing about this one
        st = H._cg_read()
        self.assertEqual((st["n"], st["prev"]), (0, {"day": "2026-12-31", "n": 2500, "prio": 1800}))

    def test_an_unwritable_counter_means_no_call(self):
        with mock.patch.object(H, "_cg_update", lambda *a, **k: None):
            self.assertFalse(H.cg_take_strict("bondanja")[0])

    def test_first_prices_keep_their_room(self):
        os.environ["CG_DAILY_CALLS"] = "3000"
        self.prev = {"day": "x", "n": 3000, "prio": 1500}
        self.t = utc(2027, 1, 5, 11, 30)
        o = self.own()
        self.day()
        for n, ok in ((250, True), (270, False)):       # half of what 472 expected first prices leave of 1000
            self.con.execute("INSERT OR REPLACE INTO own_calls VALUES ('2027-01-05', 'minute', ?)", (n,))
            self.assertEqual((o.room("life", self.t), o.room("read", self.t)), (ok, True))

    def test_the_trackers_part_waits_for_it_from_the_first_minute(self):
        """Very busy live jobs the day before and hungry other jobs that come first in every hour."""
        os.environ["CG_DAILY_CALLS"] = "3000"
        self.prev = {"day": "x", "n": 3000, "prio": 2700}
        t0 = self.t = utc(2027, 1, 5)
        o = self.own()
        self.day()
        live = 0
        for m in range(0, 1440, 5):
            self.t = t0 + m * 60
            while live < 2700 * (m + 1) / 1440 and H._cg_take(job="veliki"):
                live += 1
            while H._cg_take(job="midcap"):
                pass
            for _ in range(5):
                if o.room("read", self.t):
                    H.cg_take_strict("bondanja")
        self.assertGreater(self.used(), 200)
        self.assertGreaterEqual(live, 2690)             # and the live jobs lose nothing to either

    def test_a_december_day_says_its_real_part(self):
        os.environ["CG_DAILY_CALLS"] = "1400"           # the month nearly used: a third of a small day, not 1,000
        self.own()
        self.assertIn("at most 466 requests today", " ".join(self.said))


def main_allow(st, job, now, cap):
    """cg_allow as it is on origin/main (ae4210b), copied: nothing may change while the tracker does not run."""
    n = st["n"]
    if job in H.CG_NEVER:
        return False, "samo besplatni GeckoTerminal"
    if n >= cap:
        return False, "dnevni strop"
    if job == "masovno":
        if not H.zagreb_night(now):
            return False, "masovno danju ide na besplatni GeckoTerminal"
        if st["jobs"].get("masovno", 0) >= 1000:
            return False, "masovno: noćni strop ključa"
    limit = H.allowance(cap, now)
    if job in H.CG_BACKFILL:
        limit -= cap / 24
    elif job not in H.CG_PRIORITY:
        limit -= cap / 24 * 0.5
    return (False, "satni dio potrošen") if n >= limit else (True, "")


def even(a_day):
    return lambda m: a_day * m / 1440


def hourly_burst(a_day, at=0):
    """The whole hour's calls in five minutes, from minute `at` of the hour on."""
    return lambda m: a_day / 24 * (m // 60 + min(1, max(0, m % 60 - at) / 5))


@mock.patch.dict(os.environ, {"CG_MEME_UDIO": "1"})
class Sharing(unittest.TestCase):
    """Who gets the day: 1 the live jobs, 2 the tracker up to its part, 3 the others, who always ask and ask first."""
    D0 = utc(2027, 1, 5)

    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for k in ENV + ("CG_BACKFILL_RESERVE",):
            os.environ.pop(k, None)

    def play(self, live, cap=3100, prev=None, tracker=lambda m: 9999, runs=True, order="otl", others=lambda m: 9999):
        """One day by the minute. live(m): calls the live jobs have wanted by minute m. Returns the calls made; "lost" =
        live calls refused."""
        st = H._cg_blank("x")
        st.update(hold=self.D0 - 60 if runs else 0, prev={} if prev is None else {"day": "w", "n": 1, "prio": prev})
        out = {"live": 0, "tracker": 0, "others": 0, "lost": 0, "by_hour": []}
        job = {"l": ("live", "veliki"), "t": ("tracker", "bondanja"), "o": ("others", "midcap")}

        def take(who, now):
            name, j = job[who]
            ok = (H._tracker_asks(st, now, cap) if who == "t" else H.cg_allow(st, j, now, cap))[0]
            if ok:
                st["n"] += 1
                st["jobs"][j] = st["jobs"].get(j, 0) + 1
                out[name] += 1
            return ok
        asked = 0
        for m in range(1440):
            now = self.D0 + m * 60 + 30
            for who in order:
                if who == "l":
                    while asked < int(live(m + 1) + 1e-6):
                        asked += 1
                        out["lost"] += not take("l", now)
                    continue
                k = (tracker if who == "t" else others)(m) if who == "o" or runs else 0
                while k > 0 and take(who, now):
                    k -= 1
            if m % 60 == 59:
                out["by_hour"].append((out["live"], out["tracker"], out["others"]))
        self.assertLessEqual(st["n"], cap)
        return out

    def test_yesterday_decides_nothing(self):
        """The four cases of the final check (before: the tracker got 412, 255, 1,000 and the live jobs 1,192)."""
        for today, others in ((864, 1100), (1440, 550)):
            seen = set()
            for prev in (None, 0, 864, 1500, 2200, 3100):
                for order in ("otl", "tol", "lot"):
                    r = self.play(even(today), prev=prev, order=order)
                    self.assertEqual((r["live"], r["lost"], r["tracker"]), (today, 0, 1000), (today, prev, order))
                    self.assertGreater(r["others"], others)         # the rest of the day is theirs, almost all of it
                    seen.add((order, r["others"]))
            self.assertEqual(len(seen), 3)                          # one result an order, whatever yesterday was

    def test_live_calls_in_bursts(self):
        for a_day in (864, 1440, 1500):
            for at in (0, 30, 54):
                r = self.play(hourly_burst(a_day, at))
                self.assertEqual((r["lost"], r["tracker"]), (0, 1000), (a_day, at))

    def test_a_very_busy_live_day_comes_first(self):
        r = self.play(even(2200))
        self.assertEqual(r["lost"], 0)
        self.assertGreater(r["tracker"], 800)       # 900 are left, less what always stays for a live job at the end
        r = self.play(even(3090))
        self.assertLess(r["lost"], 45)              # the whole budget: one or two calls an hour (on origin/main: half of it)

    def test_room_the_live_jobs_leave_flows_back_the_same_day(self):
        r = self.play(lambda m: min(600, m * 100 / 60), prev=2700)      # busy until six, then silent
        self.assertEqual((r["lost"], r["tracker"]), (0, 1000))
        self.assertGreater(r["others"], 1400)
        half = r["by_hour"][11][2]
        self.assertGreater(half, 300)                                   # not only at the end of the day

    def test_room_the_tracker_leaves_flows_back_the_same_day(self):
        for asks in (0, 5, 20):         # calls an hour
            r = self.play(even(864), tracker=lambda m: int(m % 60 < asks))
            self.assertAlmostEqual(r["tracker"], 24 * asks, delta=1)
            self.assertGreaterEqual(sum(r[k] for k in ("live", "tracker", "others")), 3100 - 65 - 84)
        self.assertEqual(self.play(even(864), runs=False)["others"], 2208)      # as on origin/main

    def test_a_refused_tracker_catches_up(self):
        """Six hours in which the live jobs take everything, then an ordinary day."""
        r = self.play(lambda m: min(m, 360) * 129 / 60 + max(0, m - 360) * 36 / 60)
        self.assertLess(r["by_hour"][5][1], 20)
        self.assertEqual(r["tracker"], 1000)
        self.assertLess(r["lost"], 15)

    def test_the_lines_lie_inside_each_other(self):
        """For any state of the day: the others are never answered where the tracker below its line is refused, nor the
        tracker where a live job is; and a live job is answered exactly as on origin/main."""
        import random
        rnd = random.Random(7)
        for _ in range(20000):
            cap = rnd.choice((0, 300, 1400, 3100, 6000))
            now = self.D0 + rnd.randrange(86400)
            top = H.allowance(cap, now)
            t = rnd.randrange(1200)
            st = {"n": max(0, int(top - rnd.uniform(-20, cap / 8 + 5))), "jobs": {"bondanja": t}, "hold": now - 60,
                  "late": rnd.choice((0, now - 60))}
            live, tr, oth = (H.cg_allow(st, j, now, cap)[0] for j in ("veliki", "bondanja", "midcap"))
            self.assertEqual(live, main_allow(st, "veliki", now, cap)[0])
            own = H.cg_tracker_cap(cap)
            if oth:
                self.assertTrue(tr or t >= H._tracker_line(own, now), (st, cap))
                self.assertTrue(main_allow(st, "midcap", now, cap)[0])
            if tr:
                self.assertTrue(live and main_allow(st, "midcap", now, cap)[0])

    def test_without_the_tracker_every_answer_is_the_old_one(self):
        for job in H.CG_PRIORITY + H.CG_BACKFILL + H.CG_NEVER + ("midcap", "bnb", "kol", "dugo", "graf", "valovi", "python"):
            for hour in range(24):
                for minute in (0, 29, 59):
                    now = self.D0 + hour * 3600 + minute * 60
                    for cap in (0, 100, 3100):
                        for n in sorted({0, cap, *(int(cap * h / 48) + d for h in range(0, 49, 3) for d in (-1, 0, 1))}):
                            for hold in (0, now - H.TRACKER_SIGN_S):
                                st = {"n": n, "jobs": {"masovno": n}, "hold": hold, "late": hold}
                                self.assertEqual(H.cg_allow(st, job, now, cap), main_allow(st, job, now, cap))


@mock.patch.dict(os.environ, {"CG_MEME_UDIO": "1"})
class Month(Base):
    """The change and the whole of January through the real day file and the real /key arithmetic, all jobs asking."""
    LIVE = (("veliki", .5), ("minute", .3), ("scan", .15), ("momentum", .05))
    OTHERS = ("midcap", "bnb", "kol", "dugo", "hype", "holderi", "velikipovijest")      # "makro" is a live job since 28.12.

    def test_the_change_a_week_and_the_month(self):
        import random
        rnd, spent, rows = random.Random(3), {12: 91000, 1: 0}, []
        os.environ["LONGTAIL_CG_KEY"] = HACK_KEY
        self.t = utc(2026, 12, 30)
        while self.t < utc(2027, 2, 1):
            d0, month = self.t, time.gmtime(self.t).tm_mon
            week = d0 < utc(2027, 1, 8)
            want = rnd.choice((864, 1440, 1500, 2200))
            asked, lost, made = 0, 0, {}
            for m in range(0, 1440, 10 if week else 30):
                self.t = now = d0 + m * 60 + 20
                part = m + (10 if week else 30)
                if m % 360 == 0:            # /key every six hours, as CoinGecko would answer
                    n0 = H._cg_read()["n"]
                    H._cg_account_save({"ts": now, "tried": now, "credit": 100000, "used": spent[month] + n0,
                                        "remaining": 100000 - spent[month] - n0, "day": H._day(now), "n_at": n0})
                for job in rnd.sample(self.OTHERS, len(self.OTHERS)):
                    for _ in range(rnd.randrange(30, 90)):
                        if not H._cg_take(job=job):
                            break
                for _ in range(2):
                    H.cg_take_strict("valovi")
                if kljuc.is_own(now):       # the collector: asks for room, then takes
                    for _ in range(24 if week else 60):
                        if not (H.cg_tracker_room(now)[2] and H.cg_take_strict("bondanja")[0]):
                            break
                while asked < want * part / 1440:
                    asked += 1
                    lost += not H._cg_take(job=rnd.choices([j for j, _ in self.LIVE], [w for _, w in self.LIVE])[0])
            st, cap = H._cg_read(), H.cg_cap()
            made = st["jobs"]
            spent[month] += st["n"]
            rows.append((time.strftime("%d.%m.", time.gmtime(d0)), cap, want, lost, made.get("bondanja", 0),
                         st["n"] - H._prio_n(st) - made.get("bondanja", 0), st["n"]))
            self.assertLessEqual(st["n"], cap)
            self.assertLessEqual(made.get("valovi", 0), 100)
            self.t = d0 + 86400
        if os.environ.get("KLJUC_TABLE"):
            print("\nday, budget, live wanted, live refused, tracker, others, all", *rows, sep="\n")
        self.assertEqual(rows[0][4], 0)                             # 30 December: the old key, nothing of ours
        for day, cap, want, lost, tr, others, _n in rows[2:]:
            self.assertEqual(lost, 0, day)
            self.assertGreaterEqual(tr, min(1000, cap - want - cap / 48 - 12) - 1, day)
            self.assertGreaterEqual(others, min(300, cap - want - 1000), day)       # 2,200 and 1,000 fill the day
        self.assertLessEqual(spent[1], 95000)                       # and the five per cent reserve is still there
        self.assertLessEqual(spent[12], 95000)


class Pages(Base):
    """The two plans on the public pages and in the owner's cost table: never one sum."""

    def fill(self):
        o = self.own()
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('own:since', ?)", (str(CUT),))
        self.con.executemany("INSERT INTO calls VALUES (?,?,?)", [("2026-12-30", "live", 9000), ("2026-12-31", "live", 8000),
                                                                  ("2027-01-01", "live", 700), ("2027-01-02", "life", 50)])
        self.con.execute("INSERT INTO own_calls VALUES ('2026-12-31', 'read', 30)")
        self.con.execute("INSERT INTO own_calls VALUES ('2027-01-01', 'read', 700)")
        self.con.execute("INSERT INTO kv VALUES ('key_usage', ?)", (json.dumps(
            {"plan": "Analyst", "monthly_call_credit": 500000, "current_total_monthly_calls": 400000,
             "current_remaining_monthly_calls": 100000}),))
        self.con.commit()
        return o

    def test_the_usage_page_keeps_the_plans_apart(self):
        from ui import longtailpub as L
        self.fill()
        with mock.patch.object(L, "db_path", lambda: self.tmp.name + "/s.db"):
            u, html = L.usage(), L.api_page()
            note = L.own_note("en"), L.own_note("hr")
        self.assertEqual(u["plans"], ({"2026-12": 16970}, {"2026-12": 30, "2027-01": 750}))
        self.assertIn("16,970", html)
        self.assertIn("780", html)
        self.assertIn("1 Jan 2027", html)
        self.assertNotRegex(html, r"used this month|remaining this month|LONGTAIL_|COINGECKO_|hackathon|OWN_FROM")
        self.assertIn("1 Jan 2027", note[0])
        self.assertIn("manjem paketu", note[1])
        self.assertNotRegex(" ".join(note), r"(?i)siguran|kupi|prodaj")

    def test_the_cost_table_counts_the_own_calls_once(self):
        from usage import troskovi
        self.fill()
        r = troskovi.hackathon(utc(2027, 1, 3), self.tmp.name + "/s.db")
        self.assertEqual(r, {"dani": {"2026-12-30": 9000, "2026-12-31": 7970}, "mjesec_racun": None})

    def test_the_texts_of_the_first_plan_end_with_it(self):
        from ui import longtailpub as L
        gone = ("we check it by reading the list again", "to provjeravamo tako", "is served first and never waits",
                "loaded at night.</p>", "Always served first", "is being measured", "još mjerimo")
        x = {"capture": {"alive7_still_listed": 1, "dead7_still_listed": 1, "alive7": 1, "dead7": 1}}

        def texts():
            with mock.patch.object(L, "db_path", lambda: self.tmp.name + "/s.db"):
                return [L.api_page()] + [str(L._method2(g, {}, x, None)) for g in ("en", "hr")]
        o = self.fill()
        api, en, hr = texts()
        for g in gone:
            self.assertNotIn(g, api + en + hr)
        self.assertIn("Until 1 Jan 2027 the live collector", api)
        self.assertIn("behind MemeSonar's live jobs", api)
        self.assertRegex(en, r"until 1 Jan 2027 we checked it by reading the list again")
        self.assertIn("smo to provjeravali tako", hr)
        o.con.execute("DELETE FROM kv WHERE key='own:since'")         # before the change: as today
        o.con.commit()
        api, en, hr = texts()
        for t, g in ((en, gone[0]), (hr, gone[1]), (api, gone[2]), (api, gone[4]), (en, gone[5]), (hr, gone[6])):
            self.assertIn(g, t)


class Collect(Base):
    """The collection itself: every graduation, first prices, re-reads, candles, gaps."""

    def test_a_week_of_one_graduation(self):
        o = self.own()
        t0 = self.t
        self.node.add("s1", t0 + 20, "P1")
        self.node.add("s2", t0 + 30)                # an anchor transaction that is no migration
        self.run_for(o, 120)
        r = self.q("SELECT * FROM pools")[0]
        self.assertEqual((r["pool"], r["created_ts"], r["launchpad"], r["fdv0"]), ("P1", t0 + 20, "pump.fun", 3e4))
        self.assertLess(r["first_seen_ts"] - r["created_ts"], 60)
        self.run_for(o, 3 * 86400, 60)
        ages = [x[0] for x in self.q("SELECT age_h FROM obs ORDER BY ts")]
        self.assertGreaterEqual(sum(a < 24 for a in ages), 25)
        self.assertEqual(self.q("SELECT n_min FROM early")[0][0] > 0, True)
        self.run_for(o, 5 * 86400 + 7200, 300)
        ages = [x[0] for x in self.q("SELECT age_h FROM obs ORDER BY ts")]
        self.assertGreaterEqual(ages[-1], 168)
        f = lt2.fates(self.con)[0]
        self.assertTrue(f["event"] is None and f["known_h"] >= 168 and f["fin"] and f["alive_h"], f)
        self.assertEqual({k for _p, k in self.cg.log}, {OWN_KEY})
        self.assertEqual(self.cg.paths("FREE") + self.cg.paths("megafilter") + self.cg.paths("top_holders"), [])
        n = self.q("SELECT SUM(n) FROM calls")[0][0]
        self.assertEqual(n, len(self.cg.log))       # each request is counted once on the page's counter

    def test_dead_ones_are_kept_and_not_read_again(self):
        o = self.own()
        self.node.add("s1", self.t + 10, "D1")
        self.run_for(o, 120)
        self.cg.price["D1"] = 1e-6
        self.run_for(o, 1200)
        self.assertIsNotNone(self.q("SELECT dead_ts FROM own_state")[0][0])
        n = self.q("SELECT COUNT(*) FROM obs")[0][0]
        self.run_for(o, 7200)
        self.assertEqual(self.q("SELECT COUNT(*) FROM obs")[0][0], n)
        self.assertLess(lt2.fates(self.con)[0]["event"], 1)

    def test_no_new_graduation_no_request(self):
        o = self.own()
        self.run_for(o, 3600)
        self.assertEqual(self.cg.log, [])

    def test_a_restart_gap_loses_nobody_and_prices_come_from_the_candles(self):
        o = self.own()
        self.node.add("s0", self.t + 5, "P0")
        self.run_for(o, 120)
        t1 = self.t
        for i in range(130):                        # five hours away: more than one page of a minute's read
            self.node.add(f"g{i}", t1 + 100 + i * 130, f"G{i}")
        self.t = t1 + 5 * 3600
        o2 = V.Own(self.con, self.gk, self.node, None, None, lambda *a: None)
        self.run_for(o2, 1800)
        self.assertEqual(self.q("SELECT COUNT(*) FROM pools")[0][0], 131)
        self.assertEqual(self.q("SELECT COUNT(*) FROM own_new WHERE state='late'")[0][0], 129 if self.q(
            "SELECT price0 FROM pools WHERE pool='G129'")[0][0] else 130)
        self.assertIsNone(self.q("SELECT price0 FROM pools WHERE pool='G0'")[0][0])
        self.run_for(o2, 7 * 3600)
        self.assertEqual(self.q("SELECT price0, fdv0 FROM pools WHERE pool='G0'")[0][0], 3e-5)
        self.assertEqual(self.q("SELECT COUNT(*) FROM pools WHERE price0 IS NULL")[0][0], 0)
        f = {x["pool"]: x for x in lt2.fates(self.con)}
        self.assertGreater(f["G0"]["entry_h"], 4)   # counted from the age at which we saw it, not from its start

    def test_a_late_and_drained_one_is_not_dropped_by_its_result(self):
        o = self.own()
        self.node.add("s", self.t - 400, "L1")
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('chain:last', ?)", (json.dumps({"sig": None, "ts": self.t - 900}),))
        self.cg.liq["L1"], self.cg.price["L1"] = 40, 1e-7
        self.run_for(o, 120)
        self.assertEqual(self.q("SELECT state FROM own_new")[0][0], "late")

    def test_the_change_goes_on_from_the_last_known_graduation(self):
        self.t = CUT + 20
        con = store.connect(self.tmp.name + "/s.db")
        con.execute("INSERT INTO pools (pool, token, dex, launchpad, created_ts, first_seen_ts, price0, fdv0) VALUES "
                    "('OLD', 'Toldpump', 'pumpswap', 'pump.fun', ?, ?, 3e-5, 30000)", (CUT - 1800, CUT - 1790))
        con.execute("INSERT INTO obs VALUES ('OLD', ?, 0.01, 3e-5, 30000, 9000, 1, 1, 1, 1)", (CUT - 1790,))
        con.commit()
        con.close()
        o = self.own()
        self.node.add("a", CUT - 1000, "MISSED")
        self.run_for(o, 300)
        self.assertEqual({r[0] for r in self.q("SELECT pool FROM pools")}, {"OLD", "MISSED"})
        self.assertGreater(self.q("SELECT COUNT(*) FROM obs WHERE pool='OLD'")[0][0], 1)   # and OLD is read on

    def test_a_node_without_answers_keeps_the_place(self):
        o = self.own()
        self.run_for(o, 120)
        self.node.dead = True
        self.node.add("a", self.t + 5, "P1")
        self.run_for(o, 600)
        self.assertEqual(self.q("SELECT COUNT(*) FROM pools")[0][0], 0)
        self.node.dead = False
        self.run_for(o, 180)
        self.assertEqual(self.q("SELECT COUNT(*) FROM pools")[0][0], 1)

    def test_an_unread_transaction_is_asked_again_and_a_lost_one_costs_the_days_count(self):
        o = self.own()
        self.t = (self.t // 86400 + 1) * 86400 + 30
        self.run_for(o, 60)
        self.node.add("a", self.t + 5, "P1")
        self.node.add("b", self.t + 6, "P2")
        self.node.unread = {"a", "b"}
        self.run_for(o, 300)
        self.node.unread = {"b"}
        self.run_for(o, 3600)
        self.assertEqual([r[0] for r in self.q("SELECT pool FROM pools")], ["P1"])
        self.run_for(o, 40 * 3600, 300)
        d = K._day(self.t - 40 * 3600)
        self.assertEqual(store.kv_get(self.con, "chain:hole:" + d), "1")
        self.assertEqual(self.q("SELECT * FROM capture_days WHERE src='migr' AND day=?", d), [])

    def test_whole_days_get_their_count(self):
        o = self.own()
        self.run_for(o, 60)
        d0 = (self.t // 86400 + 1) * 86400
        for i in range(5):
            self.node.add(f"x{i}", d0 + 100 + i * 4000, f"X{i}")
        self.node.add("next", d0 + 86400 + 60, "Y")
        self.run_for(o, d0 + 86400 + 4000 - self.t, 60)
        self.assertEqual(self.q("SELECT n FROM capture_days WHERE src='migr' AND day=?", K._day(d0))[0][0], 5)

    def test_a_death_is_booked_as_an_hourly_path_books_it(self):
        o = self.own()
        c = self.t // 3600 * 3600 + 1200                # 20 minutes past an hour
        for pool, created in (("NEW", c), ("BEFORE", c - 30 * 86400)):
            self.con.execute("INSERT INTO pools (pool, token, launchpad, dex, created_ts, first_seen_ts, price0, fdv0) "
                             "VALUES (?,?, 'pump.fun', 'pumpswap', ?, ?, 3e-5, 30000)", (pool, pool, created, created))
            self.con.execute("INSERT INTO obs (pool, ts, age_h, price, vol_h24, fdv) VALUES (?,?,?,1e-7,1,100)",
                             (pool, created + 600, 600 / 3600))
        f = {x["pool"]: x["event"] for x in lt2.fates(self.con)}
        self.assertAlmostEqual(f["NEW"], 40 / 60)
        self.assertAlmostEqual(f["BEFORE"], 10 / 60)    # nothing already measured changes
        del o

    def test_the_hourly_part_is_random_and_does_not_look_at_the_result(self):
        self.assertAlmostEqual(sum(V.sampled(f"pool{i}") for i in range(4000)) / 4000, 0.6, delta=0.03)
        o = self.own()
        c = self.t - 171 * 3600 + 86400 * 9
        for i in range(60):
            self.con.execute("INSERT INTO pools (pool, token, launchpad, dex, created_ts, first_seen_ts, price0, fdv0) "
                             "VALUES (?,?, 'pump.fun', 'pumpswap', ?, ?, 3e-5, 30000)", (f"H{i}", f"h{i}pump", c, c + 20))
        self.t += 9 * 86400
        due = [r["pool"] for r in o.hourly_due(self.t)]
        self.assertEqual(set(due), {f"H{i}" for i in range(60) if V.sampled(f"H{i}")})
        self.assertEqual(due, sorted(due, key=V.rank))

    def test_a_busy_day_stays_inside_the_part(self):
        os.environ["CG_DAILY_CALLS"] = "3000"
        self.t = utc(2027, 1, 6, 0, 0)
        o = self.own()
        self.run_for(o, 60)
        t0 = self.t
        for i in range(800):                        # nearly twice a usual day
            self.node.add(f"b{i}", t0 + i * 100, f"B{i}")
            self.cg.price[f"B{i}"] = 3e-5 if i % 4 else 1e-5
        self.run_for(o, 86400 - 300)
        self.assertLessEqual(self.used(), 1000)
        self.assertEqual(self.used(), len(self.cg.log))
        self.assertEqual(self.q("SELECT COUNT(*) FROM pools")[0][0], 800 - sum(
            1 for i in range(800) if t0 + i * 100 >= self.t - 60))
        # the late ones, and the quarter first seen under a graduation's range, wait for their minutes: none is lost
        self.run_for(o, 2 * 86400, 300)
        self.assertEqual(self.q("SELECT COUNT(*) FROM pools WHERE price0 IS NULL")[0][0], 0)

    def test_first_buyers_from_the_node(self):
        o = self.own()
        c = self.t - 600
        self.con.execute("INSERT INTO pools (pool, token, launchpad, dex, created_ts, first_seen_ts, price0, fdv0) VALUES "
                         "('F', 'fpump', 'pump.fun', 'pumpswap', ?, ?, 3e-5, 30000)", (c, c + 20))

        class Rpc:
            def call(self, method, params):
                if method == "getSignaturesForAddress":
                    return [{"signature": f"q{i}", "blockTime": c + i, "err": None} for i in range(30, 0, -1)]
                return {"i": int(params[0][1:])}

        def trades(txs, mint, pool, created):
            i = txs[0]["i"]
            return [(f"q{i}", f"W{i // 2}", c + i, "buy", 1.0, 1.0, 5.0)]
        f = prvi.First(self.con, Rpc())
        with mock.patch.object(prvi.F, "trades_of", trades):
            self.assertTrue(f.slice(self.t))
        self.assertEqual(tuple(self.q("SELECT src, status, n, credits FROM fb_read")[0]), ("chain", "ok", 10, 0))
        self.assertEqual(self.q("SELECT COUNT(*) FROM early_trades WHERE usd IS NULL")[0][0], 10)
        self.assertFalse(f.slice(self.t))
        del o

    def test_the_loop_changes_over_and_a_dead_end_is_quiet(self):
        con = store.connect(self.tmp.name + "/s.db")
        self.addCleanup(con.close)
        g = G.Gecko(opener=self.cg)
        with mock.patch.object(K, "rpc", lambda: self.node), mock.patch.object(jobs.Lt2, "sellers", lambda *a: False):
            own = jobs.run_own(con, g, jobs.Lt2(con, g, jobs.Budget(con, g), print), None, lambda *a: None, passes=3)
        self.assertEqual((type(own).__name__, store.kv_get(con, "own:why")), ("Own", "date"))

    def test_a_price_without_its_liquidity_yet_is_a_graduation(self):
        o, t0, real = self.own(), self.t, self.cg.pool

        def pool(p):
            d = real(p)
            if self.t < t0 + 97:
                d["attributes"]["reserve_in_usd"] = None if p == "P1" else "0.0"
            return d
        self.cg.pool = pool
        self.node.add("s1", t0 + 20, "P1")
        self.node.add("s2", t0 + 21, "P2")
        self.run_for(o, 180)
        self.assertEqual([tuple(r) for r in self.q("SELECT pool, state FROM own_new ORDER BY pool")],
                         [("P1", "in"), ("P2", "in")])
        self.assertEqual([tuple(r) for r in self.q("SELECT price0, fdv0 FROM pools")], [(3e-5, 3e4)] * 2)

    def test_a_pool_drained_before_its_first_reading_counts_as_a_death(self):
        o, t0 = self.own(), self.t // 60 * 60 + 60
        self.t = t0
        self.node.add("s", t0 + 20, "D1")
        self.cg.liq["D1"], self.cg.price["D1"] = 40, 1e-7
        self.run_for(o, 180)
        self.assertEqual([tuple(r) for r in self.q("SELECT price0, fdv0 FROM pools")], [(None, None)])

        def candles(gk, pool, tf, agg, limit=0, before=None):      # its first minute opened at the graduation price
            return [[t0, 3e-5, 3e-5, 1e-7, 1e-7, 9000.0]] + [[t0 + i * 60, 1e-7, 1e-7, 1e-7, 1e-7, 1.0] for i in range(1, 60)]
        with mock.patch.object(G, "ohlcv", candles):
            self.run_for(o, 7 * 3600)
        self.assertEqual(tuple(self.q("SELECT price0, fdv0 FROM pools")[0]), (3e-5, 3e-5 * 1e9))
        f = lt2.fates(self.con)
        self.assertEqual([x["pool"] for x in f], ["D1"])
        self.assertLessEqual(f[0]["event"], 1)

    def test_a_dust_migration_costs_no_request(self):
        o = self.own()
        self.node.add("s", self.t + 20, "X1")
        with mock.patch.object(lanac, "_sol", lambda tx, pool: 0.6):
            self.run_for(o, 600)
        self.assertEqual(self.q("SELECT state FROM own_new")[0][0], "small")
        self.assertEqual((self.cg.log, self.q("SELECT COUNT(*) FROM pools")[0][0]), ([], 0))

    def test_an_unknown_amount_of_sol_waits_for_the_liquidity(self):
        o = self.own()
        self.node.add("s", self.t + 20, "U1")
        self.cg.liq["U1"] = ""
        with mock.patch.object(lanac, "_sol", lambda tx, pool: None):
            self.run_for(o, 180)
        self.assertEqual(self.q("SELECT state FROM own_new")[0][0], "wait")
        self.cg.liq["U1"] = 12000
        self.run_for(o, 900)
        self.assertEqual(self.q("SELECT COUNT(*) FROM pools")[0][0], 1)


class Wallets(Base):
    """The trades around midcap pumps on the shared day: pages paid for are never thrown away."""

    def setUp(self):
        super().setUp()
        os.environ["CG_DAILY_CALLS"] = "3000"
        self.t = utc(2027, 1, 6)
        self.o = self.own()
        self.icon = sqlite3.connect(":memory:")
        self.icon.row_factory = sqlite3.Row
        self.addCleanup(self.icon.close)
        self.icon.executescript(
            "CREATE TABLE i2_trades (mint TEXT, wallet TEXT, sig TEXT, ts INTEGER, slot INTEGER, side TEXT, sol REAL, "
            "tokens REAL, payer TEXT, tacct TEXT, PRIMARY KEY (sig, wallet, mint));"
            "CREATE TABLE i2_fetch (key TEXT PRIMARY KEY, ts INTEGER, credits INTEGER, n_tx INTEGER, complete INTEGER);"
            "CREATE TABLE i2_events (eid TEXT PRIMARY KEY, kind TEXT, token TEXT, t0 INTEGER, tier TEXT);")
        wallets.ensure(self.icon)
        paused.use({"cg_pump_trades": True})     # 23.12.: off as shipped (Helius reads them); this class tests the way back
        self.addCleanup(paused.use, None)
        self.o.icon, self.asked, self.pages, self.bad = self.icon, [], 25, None
        self.o.wgk = G.Gecko(key=OWN_KEY, demo=False, own=V.WALLET_JOB, opener=self.opener)
        p = mock.patch.object(wallets, "candidates", lambda *a, **k: [])
        p.start()
        self.addCleanup(p.stop)

    def opener(self, req, timeout=None):
        url = req.full_url
        if "/trades" not in url:
            self.asked.append("pool")
            return io.BytesIO(b'{"data": [{"attributes": {"address": "PX"}}]}')
        m = re.search(r"cursor=(\d+)", url)
        i = int(m.group(1)) if m else 0
        self.asked.append(i)
        if self.bad and self.bad[0] == i:
            raise urllib.error.HTTPError(url, self.bad[1], "no", {}, io.BytesIO(b"{}"))
        ts = datetime.fromtimestamp(self.t - 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        a = {"block_timestamp": ts, "kind": "buy", "tx_hash": f"S{i}", "tx_from_address": f"W{i}",
             "from_token_address": collect.WSOL, "from_token_amount": "0.5", "to_token_amount": "1000", "volume_in_usd": "36"}
        return io.BytesIO(json.dumps({"data": [{"attributes": a}], "meta": {
            "next_cursor": str(i + 1) if i + 1 < self.pages else None}}).encode())

    def event(self, eid, ago=3600):
        self.icon.execute("INSERT INTO i2_events VALUES (?, 'jump', ?, ?, 'pumpa2')", (eid, "T" + eid, self.t - ago))

    def spend(self, slots, hours):
        """`slots` free slots an hour, a pass every five minutes."""
        def allow(st, job, now, cap=None, night=None):
            return st["jobs"].get(job, 0) < slots * ((now - self.t0) // 3600 + 1), "satni dio potrošen"
        self.t0 = self.t
        with mock.patch.object(H, "cg_allow", allow):
            for _ in range(int(hours * 12)):
                self.o._try("wallets", self.t, self.o.wallets)
                self.t += 300

    def test_off_as_shipped_makes_no_call(self):
        paused.use({})
        self.event("a")
        self.spend(1000, 2)
        self.assertEqual(self.asked, [])
        self.assertEqual(H._cg_read()["jobs"], {})

    def test_a_refusal_in_the_middle_keeps_the_pages_and_goes_on(self):
        self.event("a")
        self.spend(12, 1)
        self.assertEqual(self.icon.execute("SELECT COUNT(*) FROM i2_trades").fetchone()[0], 11)
        self.assertEqual(self.icon.execute("SELECT COUNT(*) FROM i2_fetch").fetchone()[0], 0)
        self.event("b", ago=60)                     # a newer pump does not push the started one aside
        self.spend(30, 1)                           # 18 more: the rest of a, then b
        self.assertEqual(self.asked[:26], ["pool"] + list(range(25)))         # each page once
        self.assertEqual(tuple(self.icon.execute("SELECT key, n_tx FROM i2_fetch").fetchone()), ("cg:a", 25))
        self.assertEqual(self.icon.execute("SELECT COUNT(*) FROM i2_src WHERE mint='Ta'").fetchone()[0], 25)

    def test_never_more_than_its_day(self):
        for i in range(20):
            self.event(f"e{i}", ago=3600 + i)
        self.pages = 7
        self.spend(1000, 20)
        self.assertEqual(len(self.asked), V.WALLET_DAY)
        self.assertEqual(H._cg_read()["jobs"], {V.WALLET_JOB: V.WALLET_DAY})
        self.assertEqual(self.icon.execute("SELECT COUNT(*) FROM i2_fetch").fetchone()[0], 12)     # 8 calls each

    def test_a_page_that_never_answers_ends_that_event(self):
        self.event("a")
        self.pages, self.bad = 9, (3, 400)
        self.spend(1000, 3)
        self.assertEqual([tuple(r) for r in self.icon.execute("SELECT key, n_tx, complete FROM i2_fetch")], [("cg:a", 3, 0)])
        self.assertEqual(self.icon.execute("SELECT COUNT(*) FROM i2_cg_kv").fetchone()[0], 0)

    def test_a_refused_key_ends_no_event(self):
        self.event("a")
        self.bad = (0, 401)
        self.spend(1000, 3)
        self.assertEqual(self.icon.execute("SELECT COUNT(*) FROM i2_fetch").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
