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


if __name__ == "__main__":
    unittest.main()
