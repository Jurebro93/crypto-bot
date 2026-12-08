"""Graduation Survival 2, collection (8.12.2026), without network: the new tables, the rug flag from the minute read,
the token's creator and the wallet check by Solana RPC, the day candles after day 7, the capture check, and the place
of all of them in the collector's budget and loop. A fake CoinGecko client and a fake RPC stand in for the network."""
import base64
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import types
import unittest
import unittest.mock as mock
from datetime import datetime, timezone

from longtail import deep, paused, pumpcurve, store

DAY = 86400
LT2_ON = {"collect": {"life": True, "crash": True, "creator": True, "capture": True, "cohort": True}}


def iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


class API:
    """A Pro client without network: every request is recorded in .paths and counted the way the real client does.
    minute / day / hour: {pool: [[ts, o, h, l, c, v], ...]} (or a callable(before) for day candles); listed: {dex:
    [pool JSON]} for megafilter; fail: paths (substring) that raise."""
    pro = True
    base = "https://example.invalid/onchain"

    def __init__(self, minute=None, day=None, hour=None, listed=None, fail=()):
        self.calls, self.paths, self.kw, self.on_call = 0, [], [], None
        self.minute, self.day, self.hour = minute or {}, day or {}, hour or {}
        self.listed, self.fail = listed or {}, set(fail)

    def _hit(self, path, **kw):
        self.calls += 1
        self.paths.append(path)
        self.kw.append(kw)
        if self.on_call:
            self.on_call(path)
        for f in self.fail:
            if f in path:
                raise RuntimeError("CoinGecko unreachable: " + path)

    def graduations(self, dex="pumpswap", pages=3, created_hour_min=None, created_hour_max=None):
        self._hit("megafilter:" + dex, pages=pages, hmin=created_hour_min, hmax=created_hour_max)
        rows = self.listed.get(dex, [])
        return rows(created_hour_min, created_hour_max) if callable(rows) else list(rows)

    def pools(self, addrs):
        if addrs:
            self._hit("/pools/multi")
        return []

    def get(self, path, **kw):
        self._hit(path, **kw)
        if path == "/key":
            return {"current_total_monthly_calls": 1000, "current_remaining_monthly_calls": 499000}
        if "/ohlcv/" in path:
            pool, tf = path.split("/pools/")[1].split("/")[0], path.rsplit("/", 1)[1]
            src = {"minute": self.minute, "day": self.day, "hour": self.hour}.get(tf, {}).get(pool, [])
            rows = src(kw.get("before_timestamp")) if callable(src) else src
            before = kw.get("before_timestamp")
            if before is not None and not callable(src):
                rows = [r for r in rows if r[0] < before]
            return {"data": {"attributes": {"ohlcv_list": list(reversed(rows))[:kw.get("limit") or 1000]}}}
        return {"data": []}

    def asked(self, part):
        return [p for p in self.paths if part in p]


def add_pool(con, pool, created, seen=None, p0=5e-5, fdv0="p0", lp="pump.fun", dex="pumpswap", token=None):
    token = token if token is not None else pool + "pump"
    con.execute("INSERT INTO pools (pool, token, name, dex, launchpad, created_ts, first_seen_ts, price0, fdv0) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (pool, token, pool + " / SOL", dex, lp, int(created), int(seen if seen is not None else created + 60),
                 p0, (p0 * 1e9 if p0 else None) if fdv0 == "p0" else fdv0))


def count(con, table, where="1=1"):
    return con.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]


class Base(unittest.TestCase):
    def setUp(self):
        paused.use(LT2_ON)
        self.addCleanup(paused.use, None)
        getattr(deep, "_CRASH_ERR", {}).clear()

    def new_db(self, name="s.db"):
        con = store.connect(os.path.join(tempfile.mkdtemp(), name))
        self.addCleanup(con.close)
        return con


# ---------- item 1: the tables ----------------------------------------------------------------------------------------

NEW_TABLES = {
    "daily": ["pool", "ts", "o", "h", "l", "c", "v"],
    "life": ["pool", "read_ts", "first_ts", "last_ts", "n", "pages", "status", "next_ts"],
    "crash": ["pool", "read_ts", "src", "n_min", "crash", "crash_min", "pre_x", "bottom_x", "after_x", "peak_x", "sens"],
    "creators": ["token", "src", "creator", "pda", "read_ts"],
    "wallet_kind": ["wallet", "owner", "executable", "read_ts"],
    "capture": ["hour_ts", "dex", "read_ts", "ours", "found", "ours_found", "extra", "ours_alive7", "alive7_found"],
    "crash_sellers": ["pool", "wallet", "win", "usd", "n", "src"],
    "seller_stats": ["wallet", "pools_sold", "rugs_window", "usd_window", "first_ts", "last_ts", "read_ts"],
}
PKS = {"daily": ["pool", "ts"], "life": ["pool"], "crash": ["pool"], "creators": ["token", "src"],
       "wallet_kind": ["wallet"], "capture": ["hour_ts", "dex", "read_ts"],
       "crash_sellers": ["pool", "wallet", "win"], "seller_stats": ["wallet"]}


class Schema(Base):
    def test_new_tables_have_exactly_the_agreed_columns_and_keys(self):
        con = self.new_db()
        for table, cols in NEW_TABLES.items():
            info = con.execute(f"PRAGMA table_info({table})").fetchall()
            self.assertEqual([r[1] for r in info], cols, table)
            pk = [r[1] for r in sorted((r for r in info if r[5]), key=lambda r: r[5])]
            self.assertEqual(pk, PKS[table], table)
        idx = con.execute("SELECT tbl_name, sql FROM sqlite_master WHERE type='index' AND name='creators_creator'").fetchone()
        self.assertEqual(idx[0], "creators")
        self.assertIn("(creator)", idx[1].replace(" ", "").replace("creators(", "("))
        plan = " ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN SELECT token FROM creators WHERE creator='W'"))
        self.assertIn("creators_creator", plan)          # the check page's lookup uses the index
        for other in ("chain_migr", "chain_cohort", "capture_days"):     # lane E creates its own tables
            self.assertIsNone(con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (other,)).fetchone(), other)

    def test_an_old_database_keeps_every_row_and_only_gains_empty_tables(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        con = store.connect(path)
        for t in NEW_TABLES:                              # a database from before this change (the test's own tables)
            con.execute(f"DROP TABLE {t}")
        n = int(time.time())
        add_pool(con, "A", n - 9 * DAY)
        con.execute("INSERT INTO obs (pool, ts, age_h, price) VALUES ('A', ?, 1.0, 5e-5)", (n,))
        con.execute("INSERT INTO candles VALUES ('A', ?, 1, 2, 0.5, 1.5, 900)", (n - 9 * DAY,))
        con.execute("INSERT INTO candles VALUES ('A', -1, 0, 0, 0, 0, 0)")
        con.execute("INSERT INTO early VALUES ('A', 'minute', 300, 12.5, 2.0, 4.0, 0.05, 9000.0, 0.06)")
        con.execute("INSERT INTO snipers (pool, n_trades) VALUES ('A', 7)")
        con.execute("INSERT INTO early_trades VALUES ('A', 'tx', 'W', 1, 'sell', 60, 1, 1)")
        con.execute("INSERT INTO calls VALUES ('2026-12-08', 'live', 5)")
        con.execute("INSERT INTO kv VALUES ('hist:pumpswap:ts', '1')")
        con.commit()
        tables = ("pools", "obs", "candles", "early", "snipers", "early_trades", "calls", "kv")
        before = {t: [tuple(r) for r in con.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in tables}
        con.close()
        for _ in range(2):                                # connect() twice
            con = store.connect(path)
            after = {t: [tuple(r) for r in con.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in tables}
            self.assertEqual(after, before)
            for t in NEW_TABLES:
                self.assertEqual(count(con, t), 0, t)
            con.close()

    def test_rows_of_the_new_tables_survive_a_reconnect(self):
        path = os.path.join(tempfile.mkdtemp(), "n.db")
        con = store.connect(path)
        con.execute("INSERT INTO daily VALUES ('A', 86400, 1, 2, 0.5, 1.5, 900)")
        con.execute("INSERT INTO creators VALUES ('Tpump', 'curve', 'W', 0, 5)")
        con.execute("INSERT INTO crash (pool, read_ts, src, n_min) VALUES ('A', 5, 'live', 0)")
        con.commit()
        con.close()
        con = store.connect(path)
        self.addCleanup(con.close)
        self.assertEqual([count(con, t) for t in ("daily", "creators", "crash")], [1, 1, 1])

    def test_schema_has_no_statement_that_removes_or_rewrites(self):
        sql = (store.SCHEMA + store.CANDLES + store.EXTRA).upper()
        for word in ("DROP ", "DELETE ", "ALTER ", "UPDATE "):
            self.assertNotIn(word, sql, word)


# ---------- item 3: the rug flag is collected -------------------------------------------------------------------------

def minutes(created, seq):
    """[(minute, o, h, l, c)] -> minute candles starting 30 s before `created`."""
    return [[created - 30 + 60 * m, o, h, lo, c, 500.0] for m, o, h, lo, c in seq]


def rug_shape(created, p0=5e-5, at=12):
    seq = [(m, p0, p0, p0, p0) for m in range(at)] + [(at, p0, p0, p0 * 0.04, p0 * 0.05)]
    return minutes(created, seq + [(m, p0 * 0.05, p0 * 0.05, p0 * 0.04, p0 * 0.05) for m in range(at + 1, at + 20)])


def calm_shape(created, p0=5e-5):
    return minutes(created, [(m, p0, p0 * 1.1, p0 * 0.9, p0) for m in range(60)])


class EarlyWritesCrash(Base):
    def test_one_minute_call_fills_early_and_crash(self):
        con, n = self.new_db(), int(time.time())
        add_pool(con, "R", n - 7 * 3600)
        add_pool(con, "K", n - 7 * 3600)
        add_pool(con, "E", n - 7 * 3600)
        gk = API(minute={"R": rug_shape(n - 7 * 3600), "K": calm_shape(n - 7 * 3600)})
        for pool in ("R", "K", "E"):
            deep.early(con, gk, pool)
        self.assertEqual(gk.calls, 3)                                  # the rug flag costs no call of its own
        self.assertEqual(len(gk.asked("/ohlcv/minute")), 3)
        r = con.execute("SELECT * FROM crash WHERE pool='R'").fetchone()
        self.assertEqual((r["src"], r["n_min"], r["crash"]), ("live", 32, 1))
        self.assertAlmostEqual(r["crash_min"], 11.5)
        self.assertAlmostEqual(r["pre_x"], 1.0)
        self.assertAlmostEqual(r["bottom_x"], 0.04)
        self.assertEqual(r["sens"], "70/5:1,90/5:1,80/3:1,80/10:1")
        self.assertGreater(r["read_ts"], n - 5)
        k = con.execute("SELECT * FROM crash WHERE pool='K'").fetchone()
        self.assertEqual((k["n_min"], k["crash"], k["crash_min"], k["pre_x"]), (60, 0, None, None))
        self.assertAlmostEqual(k["peak_x"], 1.1)
        e = con.execute("SELECT * FROM crash WHERE pool='E'").fetchone()   # no candles: a row that says so
        self.assertEqual((e["n_min"], e["crash"], e["sens"]), (0, None, None))
        # the early rows are what they were before this change
        self.assertEqual(con.execute("SELECT n_min FROM early WHERE pool='E'").fetchone()[0], 0)
        er = con.execute("SELECT * FROM early WHERE pool='R'").fetchone()
        self.assertEqual((er["src"], er["n_min"]), ("minute", 32))
        self.assertAlmostEqual(er["death_min"], 11.5)
        self.assertAlmostEqual(er["min_x_6h"], 0.04)

    def test_early_is_stored_even_when_the_crash_row_cannot_be(self):
        con, n = self.new_db(), int(time.time())
        add_pool(con, "R", n - 7 * 3600)
        con.execute("DROP TABLE crash")                               # the test's own empty table
        gk = API(minute={"R": rug_shape(n - 7 * 3600)})
        deep._CRASH_WARNED.clear()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            deep.early(con, gk, "R")
            deep.early(con, gk, "R")
        self.assertEqual(count(con, "early", "n_min = 32"), 1)
        self.assertEqual(out.getvalue().count("longtail crash row"), 1)     # one line, not one per pool

    def test_the_live_pass_and_the_history_step_write_the_flag(self):
        from longtail import jobs
        paused.use({})                                                # the lt2 jobs off: only today's reads
        con, n = self.new_db(), int(time.time())
        add_pool(con, "L", n - 7 * 3600)                              # live, 7 h old: its minute read is due
        add_pool(con, "H", n - 10 * DAY, n - 2 * DAY)                 # history
        con.execute("INSERT INTO snipers (pool, n_trades) VALUES ('L', 0)")
        con.execute("INSERT INTO candles VALUES ('H', -1, 0, 0, 0, 0, 0)")
        con.commit()
        gk = API(minute={"L": rug_shape(n - 7 * 3600), "H": calm_shape(n - 10 * DAY)})
        jobs._FIN["t"] = 0.0
        jobs.live_deep(con, gk, n)
        jobs.deep_hist_step(con, gk, max_calls=40, now=n)
        self.assertEqual(len(gk.asked("/ohlcv/minute")), 2)
        self.assertEqual({r["pool"]: (r["src"], r["crash"]) for r in con.execute("SELECT * FROM crash")},
                         {"L": ("live", 1), "H": ("live", 0)})


class CrashStep(Base):
    def _db(self):
        con, n = self.new_db(), int(time.time())
        for i, pool in enumerate(("P1", "P2", "P3", "P4")):           # P4 is the newest
            add_pool(con, pool, n - (40 - i) * DAY, n - 30 * DAY)
            con.execute("INSERT INTO early VALUES (?, 'minute', 300, 12.5, 2.0, 4.0, 0.05, 9000.0, 0.06)", (pool,))
        add_pool(con, "NOMIN", n - 20 * DAY, n - 19 * DAY)
        con.execute("INSERT INTO early (pool, src, n_min) VALUES ('NOMIN', 'minute', 0)")   # never had minutes
        add_pool(con, "BIG", n - 20 * DAY, n - 19 * DAY, p0=1e-3)     # 1M $ at the start: not a graduation
        con.execute("INSERT INTO early VALUES ('BIG', 'minute', 300, NULL, 2.0, 4.0, 0.5, 9000.0, 0.9)")
        add_pool(con, "NOLP", n - 20 * DAY, n - 19 * DAY, lp=None)
        con.execute("INSERT INTO early VALUES ('NOLP', 'minute', 300, NULL, 2.0, 4.0, 0.5, 9000.0, 0.9)")
        add_pool(con, "NOEARLY", n - 20 * DAY, n - 19 * DAY)
        con.commit()
        return con, n

    def test_rereads_newest_first_and_writes_only_crash(self):
        con, n = self._db()
        gk = API(minute={"P4": rug_shape(n - 37 * DAY), "P3": calm_shape(n - 38 * DAY)})    # P2, P1: no minutes left
        before = [tuple(r) for r in con.execute("SELECT * FROM early ORDER BY pool")]
        self.assertEqual(deep.crash_due(con, limit=10), ["P4", "P3", "P2", "P1"])
        self.assertEqual(deep.crash_pending(con), 4)
        used = deep.crash_step(con, gk, max_calls=2)
        self.assertEqual(used, 2)
        self.assertEqual([p.split("/pools/")[1].split("/")[0] for p in gk.paths], ["P4", "P3"])
        self.assertEqual(gk.kw[0]["before_timestamp"], n - 37 * DAY + 6 * 3600 + 60)
        self.assertEqual(gk.kw[0]["limit"], 361)
        used = deep.crash_step(con, gk, max_calls=40)
        self.assertEqual(used, 2)                                     # P2 and P1; nothing else is due
        rows = {r["pool"]: (r["src"], r["n_min"], r["crash"]) for r in con.execute("SELECT * FROM crash")}
        self.assertEqual(rows, {"P4": ("reread", 32, 1), "P3": ("reread", 60, 0), "P2": ("reread", 0, None),
                                "P1": ("reread", 0, None)})
        self.assertEqual([tuple(r) for r in con.execute("SELECT * FROM early ORDER BY pool")], before)   # untouched
        # nothing is retried: the pools without minutes have their row
        self.assertEqual(deep.crash_step(con, gk, max_calls=40), 0)
        self.assertEqual(gk.calls, 4)
        self.assertEqual(deep.crash_pending(con), 0)

    def test_a_pool_with_a_flag_from_the_live_read_is_not_read_again(self):
        con, n = self._db()
        con.execute("INSERT INTO crash (pool, read_ts, src, n_min, crash) VALUES ('P4', 1, 'live', 300, 0)")
        gk = API()
        deep.crash_step(con, gk, max_calls=1)
        self.assertEqual(gk.asked("/pools/P4/"), [])
        self.assertEqual(len(gk.asked("/pools/P3/")), 1)

    def test_a_failing_pool_waits_then_gets_a_row_and_the_others_go_on(self):
        con, n = self._db()
        gk = API(minute={"P3": calm_shape(n - 38 * DAY)}, fail=["/pools/P4/"])
        with self.assertRaises(RuntimeError):
            deep.crash_step(con, gk, max_calls=40, now=n)
        self.assertEqual(count(con, "crash"), 0)
        deep.crash_step(con, gk, max_calls=1, now=n + 60)             # P4 waits: the step goes on with P3
        self.assertEqual([r[0] for r in con.execute("SELECT pool FROM crash")], ["P3"])
        self.assertEqual(len(gk.asked("/pools/P4/")), 1)
        for k in (1, 2):                                              # an hour later it is tried again
            with self.assertRaises(RuntimeError):
                deep.crash_step(con, gk, max_calls=1, now=n + k * deep.CRASH_WAIT_S + 1)
        self.assertEqual(len(gk.asked("/pools/P4/")), 3)
        r = con.execute("SELECT src, n_min, crash FROM crash WHERE pool='P4'").fetchone()
        self.assertEqual(tuple(r), ("reread", 0, None))               # third failure: noted, never asked again
        deep.crash_step(con, gk, max_calls=40, now=n + 3 * deep.CRASH_WAIT_S)
        self.assertEqual(len(gk.asked("/pools/P4/")), 3)
        self.assertEqual(deep.crash_pending(con), 0)


if __name__ == "__main__":
    unittest.main()
