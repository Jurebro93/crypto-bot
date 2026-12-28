"""8.12. (revizija 7.12., paket "poslovi", stavka 2; CoinGecko 5.A), offline:

  job "veliki" made 5,096-5,369 candle requests a day; about 3,900 of them could never return a new bar, because
  veliki/store.fill remembered nothing between the 15-minute passes:
  - a token younger than the wanted span was asked for bars older than its first one on every pass;
  - a fallen token's pool that no longer trades was asked for bars newer than its last one on every pass.
  Now the last try and its result are remembered (fill_mem): an exhausted history is asked again only after
  BACK_RETRY_S, a quiet fallen pool at a growing interval (15 min doubling to a day), and the first new bar puts it
  back to the normal pace. The live list's forward requests do not change. A busy GeckoTerminal is not a try.

    python3 -m unittest tests.test_poslovi_svijece_offline
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from veliki import store, walk  # noqa: E402

H, D = 3600, 86400
NOW = 1_796_000_000 // D * D + 10 * H + 300      # 10:05 UTC
STEP = {"minute": 900, "hour": H, "day": D}


class Market:
    """A fake GeckoTerminal: a pool trades from `first` to `last` (None = still trading); one bar a step."""

    def __init__(self):
        self.pools, self.calls, self.now, self.busy, self.jobs = {}, [], NOW, False, []

    def add(self, pool, first, last=None):
        self.pools[pool] = [first, last]

    def __call__(self, pool, tf, agg, before, limit):
        self.calls.append((pool, tf, int(before)))
        try:
            from event_calendar import http
            self.jobs.append(http.cg_job())
        except Exception:  # noqa: BLE001
            self.jobs.append(None)
        if self.busy:
            return None
        step = STEP[tf] * agg
        first, last = self.pools[pool]
        last = self.now if last is None else min(last, self.now)
        hi = min(int(before) - 1, last) // step * step
        lo = max(-(-first // step) * step, hi - (limit - 1) * step)
        return [(ts, 1.0, 1.0, 1.0, 1.0, 10.0) for ts in range(lo, hi + 1, step)]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.con = store.connect(os.path.join(self.tmp.name, "veliki.db"))
        self.gt = Market()
        self._old = dict(store.FETCH)
        store.FETCH["gt"] = self.gt

    def tearDown(self):
        store.FETCH.clear()
        store.FETCH.update(self._old)
        self.con.close()
        self.tmp.cleanup()

    def passes(self, n, token, pool, table, every=900, t0=NOW, **kw):
        out = []
        for k in range(n):
            self.gt.now = t0 + k * every
            out.append(store.fill(self.con, token, pool, self.gt.now, 50, tables=(table,), **kw))
        return out


class Memory(Base):
    def test_young_live_token_is_not_asked_for_older_history_every_pass(self):
        self.gt.add("pY", NOW - 26 * D)                      # 26 days old, still trading (like QTC in the audit)
        self.assertEqual(self.passes(6, "Y", "pY", "c1d"), [2, 0, 0, 0, 0, 0])      # before: [2, 1, 1, 1, 1, 1]
        # 1h: the bar of the next hour is still read on the first pass of that hour (pass 4 = 11:05), as before
        self.assertEqual(self.passes(6, "Y", "pY", "c1h"), [2, 0, 0, 0, 1, 0])      # before: [2, 1, 1, 1, 2, 1]
        self.assertEqual(store.span(self.con, "c1h", "Y")[1], (NOW + H) // H * H)

    def test_exhausted_history_is_checked_again_after_a_week(self):
        self.gt.add("pY", NOW - 26 * D)
        self.passes(2, "Y", "pY", "c1d")
        lo0 = store.span(self.con, "c1d", "Y")[0]
        back = lambda calls: [c for c in calls if c[2] == lo0]   # noqa: E731 - the "older than my oldest" question
        self.assertEqual(len(back(self.gt.calls)), 1)
        self.passes(1, "Y", "pY", "c1d", t0=NOW + 6 * D)
        self.assertEqual(len(back(self.gt.calls)), 1)
        self.passes(1, "Y", "pY", "c1d", t0=NOW + store.BACK_RETRY_S + D)
        self.assertEqual(len(back(self.gt.calls)), 2)

    def test_dead_fallen_pool_backs_off_and_a_live_caller_does_not(self):
        self.gt.add("pD", NOW - 60 * D, NOW - 10 * D)        # last trade 10 days ago
        day = self.passes(96, "Dd", "pD", "c1d", quiet_cap_s=store.QUIET_CAP_S)     # one day of 15-minute passes
        self.assertEqual(day[0], 2)                           # the stored history + its exhausted older page
        self.assertEqual(sum(day), 9)                         # before: 2 a pass = 192 a day
        asked = [k * 15 for k, n in enumerate(day) if n]
        self.assertEqual(asked, [0, 15, 30, 60, 120, 240, 480, 960])   # the wait doubles from 15 min
        nxt = self.passes(96, "Dd", "pD", "c1d", t0=NOW + D, quiet_cap_s=store.QUIET_CAP_S)
        self.assertEqual(sum(nxt), 1)                         # then once a day
        # without quiet_cap_s (the live list, the midcap collector): the forward leg asks on every pass, as before
        self.gt.add("pL", NOW - 60 * D, NOW - 10 * D)
        self.assertEqual(self.passes(4, "Ll", "pL", "c1d"), [2, 1, 1, 1])

    def test_pool_that_trades_again_is_picked_up(self):
        self.gt.add("pD", NOW - 300 * D, NOW - 10 * D)
        self.passes(96, "Dd", "pD", "c1h", quiet_cap_s=store.QUIET_CAP_S)
        hi0 = store.span(self.con, "c1h", "Dd")[1]
        self.gt.pools["pD"][1] = None                         # it trades again from now on
        t1 = NOW + 2 * D
        got = self.passes(1, "Dd", "pD", "c1h", t0=t1, quiet_cap_s=store.QUIET_CAP_S)
        self.assertEqual(got, [1])                            # the daily try finds the new bars
        self.assertGreater(store.span(self.con, "c1h", "Dd")[1], hi0)
        self.assertEqual(self.con.execute("SELECT f_empty FROM fill_mem WHERE token='Dd' AND tbl='c1h'").fetchone()[0], 0)
        # and from then on it is read at the normal pace: the next hour's bar on the first pass of that hour
        self.assertEqual(self.passes(1, "Dd", "pD", "c1h", t0=t1 + H, quiet_cap_s=store.QUIET_CAP_S), [1])
        self.assertEqual(store.span(self.con, "c1h", "Dd")[1], (t1 + H) // H * H)

    def test_busy_geckoterminal_is_not_remembered_as_a_try(self):
        self.gt.add("pD", NOW - 60 * D, NOW - 10 * D)
        self.gt.busy = True
        self.assertEqual(self.passes(1, "Dd", "pD", "c1d", quiet_cap_s=store.QUIET_CAP_S), [1])
        self.assertIsNone(self.con.execute("SELECT 1 FROM fill_mem WHERE token='Dd'").fetchone())
        self.gt.busy = False
        self.assertEqual(self.passes(1, "Dd", "pD", "c1d", t0=NOW + 900, quiet_cap_s=store.QUIET_CAP_S), [2])

    def test_another_pool_starts_again(self):
        self.gt.add("pA", NOW - 26 * D)
        self.gt.add("pB", NOW - 100 * D)
        self.assertEqual(self.passes(2, "T", "pA", "c1d"), [2, 0])
        self.gt.now = NOW + 1800
        self.assertEqual(store.fill(self.con, "T", "pB", NOW + 1800, 50, tables=("c1d",)), 2)   # older bars exist now
        self.assertLess(store.span(self.con, "c1d", "T")[0], NOW - 90 * D)

    def test_database_without_the_table_still_fills(self):
        con = sqlite3.connect(os.path.join(self.tmp.name, "other.db"))    # e.g. midcap.db: its own schema
        con.execute("CREATE TABLE c1d (token TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY (token, ts))")
        self.gt.add("pY", NOW - 26 * D)
        try:
            self.assertEqual(store.fill(con, "Y", "pY", NOW, 50, tables=("c1d",)), 2)
            self.assertEqual(store.fill(con, "Y", "pY", NOW + 900, 50, tables=("c1d",)), 0)
        finally:
            con.close()

    def test_schema_is_additive(self):
        cols = [r[1] for r in self.con.execute("PRAGMA table_info(fill_mem)")]
        self.assertEqual(cols, ["token", "tbl", "pool", "f_tried", "f_empty", "b_tried", "b_done"])


BEFORE_AFTER = (153, 51)   # requests in two hours of passes for 3 live + 4 fallen tokens: (before, after)


@mock.patch.multiple(walk, SATNE_S=0, ISPALI_S=0)      # 28.12.: the pace of 8.12.; the slower one of today: tests/test_petina_offline.py
class TopUp(Base):
    def test_live_list_as_before_fallen_tokens_back_off_under_their_own_job(self):
        live = [{"mint": f"L{i}", "pool": f"pl{i}"} for i in range(3)]
        dead = [{"mint": f"F{i}", "pool": f"pf{i}", "dead": 1} for i in range(4)]
        for r in live:
            self.gt.add(r["pool"], NOW - 26 * D)
        for r in dead:
            self.gt.add(r["pool"], NOW - 60 * D, NOW - 10 * D)
        used = []
        for k in range(8):                                    # two hours of 15-minute passes
            self.gt.now = NOW + k * 900
            n0 = len(self.gt.calls)
            walk.top_up(self.con, live, dead, self.gt.now, 300, log=lambda _m: None, pass_s=60)
            used.append(len(self.gt.calls) - n0)
        # BEFORE_AFTER[0]: the same world on the code before this change (measured on the base commit 316c708)
        self.assertEqual(used[0], 3 * 4 + 4 * 2 + 4 * 1)      # as before: live 1h + 1d (2 each), fallen 1d (2), 1h (1)
        self.assertEqual(sum(used), BEFORE_AFTER[1])
        self.assertLess(BEFORE_AFTER[1], BEFORE_AFTER[0] / 2)
        jobs = {(c[0][:2], j) for c, j in zip(self.gt.calls, self.gt.jobs)}
        self.assertIn(("pf", walk.HIST_JOB), jobs)
        self.assertFalse([j for p, j in jobs if p == "pl" and j == walk.HIST_JOB])
        # the live tokens' hourly bar arrives in the first pass of the next hour
        for r in live:
            self.assertEqual(store.span(self.con, "c1h", r["mint"])[1], (NOW + 7 * 900) // H * H)


if __name__ == "__main__":
    unittest.main()
