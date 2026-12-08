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
        self.key = {"current_total_monthly_calls": 1000, "current_remaining_monthly_calls": 499000}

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
        rows = self.listed.get(dex, [])
        rows = rows(created_hour_min, created_hour_max) if callable(rows) else list(rows)
        for page in range(pages):      # one request per page of 20, and the empty page that ends the list
            self._hit("megafilter:" + dex, pages=pages, hmin=created_hour_min, hmax=created_hour_max, page=page + 1)
            if not rows[page * 20:(page + 1) * 20]:
                break
        return rows[:pages * 20]

    def pools(self, addrs):
        if addrs:
            self._hit("/pools/multi")
        return []

    def get(self, path, **kw):
        self._hit(path, **kw)
        if path == "/key":
            return dict(self.key)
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


# ---------- item 4: the creator and the wallet check ------------------------------------------------------------------

import hashlib  # noqa: E402

from longtail import creators  # noqa: E402

PUMP_PROGRAM = pumpcurve.PUMP_PROGRAM
SYSTEM = "11111111111111111111111111111111"


def wallet(seed):
    """A base58 address on the ed25519 curve (an ordinary wallet), made from a seed without any key."""
    i = 0
    while True:
        b = hashlib.sha256(f"{seed}:{i}".encode()).digest()
        if pumpcurve.on_curve(b):
            return pumpcurve.b58encode(b)
        i += 1


def mint(seed):
    """A 32-byte base58 address that ends in "pump", like a pump.fun mint."""
    i = 0
    while True:
        s = pumpcurve.b58encode(hashlib.sha256(f"m{seed}:{i}".encode()).digest())
        cand = s[:-4] + "pump"
        try:
            if len(pumpcurve.b58decode(cand)) == 32:
                return cand
        except ValueError:
            pass
        i += 1


def curve_account(creator_b58, complete=1, length=206):
    """A bonding-curve account as on chain: discriminator, five u64, complete, creator, padding."""
    raw = pumpcurve.CURVE_DISC + bytes(40) + bytes([complete]) + pumpcurve.b58decode(creator_b58)
    return raw + bytes(length - len(raw))


class FakeRpc:
    """getMultipleAccounts without network: accounts = {address: bytes or account dict}; a missing address is null."""

    def __init__(self, accounts=None, fail=False):
        self.accounts, self.fail, self.calls, self.seen = accounts or {}, fail, 0, []

    def call(self, method, params):
        self.calls += 1
        self.seen.append((method, params))
        if self.fail:
            return None
        keys, opts = params
        sl = opts.get("dataSlice") or {}
        out = []
        for k in keys:
            acc = self.accounts.get(k)
            if acc is None:
                out.append(None)
                continue
            if isinstance(acc, (bytes, bytearray)):
                acc = {"data": bytes(acc), "owner": PUMP_PROGRAM, "executable": False}
            data = acc.get("data", b"")[sl.get("offset", 0):sl.get("offset", 0) + sl.get("length", 10 ** 9)]
            out.append({"data": [base64.b64encode(data).decode(), "base64"], "owner": acc.get("owner"),
                        "executable": acc.get("executable", False), "lamports": 1, "space": len(acc.get("data", b""))})
        return {"context": {"slot": 1}, "value": out}


class CurveCreator(unittest.TestCase):
    def test_full_account_and_slice_give_the_same_creator(self):
        w = wallet("dev")
        for length in (206, 166, 151):
            acc = curve_account(w, length=length)
            self.assertEqual(pumpcurve.curve_creator(acc), (w, False), length)
            self.assertEqual(pumpcurve.curve_creator(acc[48:81]), (w, False), length)
        self.assertEqual(len(curve_account(w)[48:81]), 33)
        self.assertEqual(pumpcurve.parse_curve(curve_account(w)), "complete")       # the old reader is unchanged
        self.assertEqual(pumpcurve.curve_creator(bytearray(curve_account(w))), (w, False))

    def test_a_program_derived_creator_is_flagged(self):
        pda = pumpcurve.find_pda([b"fee-share", b"x"], PUMP_PROGRAM)[0]
        self.assertEqual(pumpcurve.curve_creator(curve_account(pda)), (pda, True))
        self.assertEqual(pumpcurve.curve_creator(curve_account(pda)[48:81]), (pda, True))

    def test_none_when_too_short_empty_or_not_bytes(self):
        w = wallet("dev")
        acc = curve_account(w)
        for raw in (b"", None, acc[:80], acc[:49], acc[48:80], bytes(206), bytes(33), "text", 5, [1, 2]):
            self.assertEqual(pumpcurve.curve_creator(raw), (None, False), repr(raw)[:30])


class CreatorRpc(Base):
    def _db(self, n_tokens, now):
        con = self.new_db()
        toks = []
        for i in range(n_tokens):
            t = mint(i)
            toks.append(t)
            add_pool(con, f"P{i}", now - 5 * DAY - i, token=t)
        con.commit()
        return con, toks

    def test_curve_pass_reads_100_tokens_per_call_with_the_slice(self):
        now = int(time.time())
        con, toks = self._db(205, now)
        devs = [wallet(f"d{i % 50}") for i in range(205)]
        pda = pumpcurve.find_pda([b"fee", b"1"], PUMP_PROGRAM)[0]
        devs[3] = pda
        accounts = {pumpcurve.curve_address(t): curve_account(d) for t, d in zip(toks, devs)}
        del accounts[pumpcurve.curve_address(toks[7])]                 # no curve account at all
        accounts[pumpcurve.curve_address(toks[8])] = curve_account(wallet("x"))[:49] + bytes(157)   # creator all zero
        rpc = FakeRpc(accounts)
        calls, more, ok = creators.curve_pass(con, rpc, now, max_calls=2)
        self.assertEqual((calls, more, ok), (2, True, True))
        self.assertEqual(count(con, "creators"), 200)
        calls, more, ok = creators.curve_pass(con, rpc, now, max_calls=10)
        self.assertEqual((calls, more, ok), (1, False, True))
        self.assertEqual(rpc.calls, 3)
        self.assertEqual([len(p[0]) for _m, p in rpc.seen], [100, 100, 5])
        for method, (keys, opts) in rpc.seen:
            self.assertEqual(method, "getMultipleAccounts")
            self.assertEqual(opts, {"encoding": "base64", "dataSlice": {"offset": 48, "length": 33}})
        self.assertEqual(rpc.seen[0][1][0][0], pumpcurve.curve_address(toks[0]))    # newest first, the curve address
        rows = {r["token"]: (r["src"], r["creator"], r["pda"]) for r in con.execute("SELECT * FROM creators")}
        self.assertEqual(len(rows), 205)
        self.assertEqual(rows[toks[0]], ("curve", devs[0], 0))
        self.assertEqual(rows[toks[3]], ("curve", pda, 1))
        self.assertEqual(rows[toks[7]], ("curve", "", 0))
        self.assertEqual(rows[toks[8]], ("curve", "", 0))
        self.assertEqual(creators.curve_pass(con, rpc, now), (0, False, True))      # nothing is asked twice
        self.assertEqual(creators.pending(con, now), 0)

    def test_only_pump_fun_graduations_old_enough_are_read(self):
        now = int(time.time())
        con = self.new_db()
        t_ok, t_young, t_big, t_nofdv, t_bonk = mint("a"), mint("b"), mint("c"), mint("d"), mint("e")
        add_pool(con, "OK", now - DAY, token=t_ok)
        add_pool(con, "OK2", now - 2 * DAY, token=t_ok)                # a second pool of the same token: one read
        add_pool(con, "YOUNG", now - 300, token=t_young)               # 5 minutes old: not yet
        add_pool(con, "BIG", now - DAY, token=t_big, p0=1e-3)          # 1M $ at the start: not a graduation
        add_pool(con, "NOFDV", now - DAY, token=t_nofdv, p0=None)      # history without its path yet
        add_pool(con, "BONK", now - DAY, token=t_bonk[:-4] + "bonk", lp="letsbonk", dex="raydium")
        add_pool(con, "ODD", now - DAY, token="not-base58-0OIlpump")   # cannot be an address: noted, not asked
        con.commit()
        rpc = FakeRpc({pumpcurve.curve_address(t_ok): curve_account(wallet("dev"))})
        self.assertEqual(creators.curve_pass(con, rpc, now), (1, False, True))
        self.assertEqual(rpc.seen[0][1][0], [pumpcurve.curve_address(t_ok)])
        self.assertEqual({r[0]: r[1] for r in con.execute("SELECT token, creator FROM creators")},
                         {t_ok: wallet("dev"), "not-base58-0OIlpump": ""})
        add = creators.curve_pass(con, rpc, now + 600)                 # ten minutes later the young one is read
        self.assertEqual(add[0], 1)
        self.assertEqual(rpc.seen[1][1][0], [pumpcurve.curve_address(t_young)])

    def test_a_node_that_does_not_answer_writes_nothing(self):
        now = int(time.time())
        con, _toks = self._db(3, now)
        self.assertEqual(creators.curve_pass(con, FakeRpc(fail=True), now, max_calls=5), (1, True, False))
        self.assertEqual(count(con, "creators"), 0)
        self.assertEqual(creators.step(con, FakeRpc(fail=True), now), {"rpc": 1, "more": True, "ok": False})

    def test_wallet_check_for_creators_with_two_graduations(self):
        now = int(time.time())
        con = self.new_db()
        twice, once, gone, prog, pda_w = wallet("twice"), wallet("once"), wallet("gone"), wallet("prog"), \
            pumpcurve.find_pda([b"fee", b"2"], PUMP_PROGRAM)[0]
        gt_dev = wallet("gt")
        rows = [("T1pump", "curve", twice, 0), ("T2pump", "curve", twice, 0), ("T3pump", "curve", once, 0),
                ("T4pump", "curve", gone, 0), ("T5pump", "curve", gone, 0), ("T6pump", "curve", prog, 0),
                ("T7pump", "curve", prog, 0), ("T8pump", "curve", pda_w, 1), ("T9pump", "curve", pda_w, 1),
                # CoinGecko's developer wins over the curve creator; an empty 'gt' answer does not
                ("T8pump", "gt", gt_dev, 0), ("T9pump", "gt", gt_dev, 0), ("T1pump", "gt", "", 0),
                ("TApump", "curve", "", 0), ("TBpump", "curve", "", 0)]
        con.executemany("INSERT INTO creators VALUES (?,?,?,?,?)", [r + (now,) for r in rows])
        con.commit()
        self.assertEqual(creators.preferred(con)["T8pump"], gt_dev)
        self.assertEqual(creators.preferred(con)["T1pump"], twice)
        self.assertNotIn("TApump", creators.preferred(con))
        self.assertEqual(creators.kind_due(con, now), sorted([twice, gone, prog, gt_dev]))
        rpc = FakeRpc({twice: {"owner": SYSTEM, "executable": False},
                       prog: {"owner": "BPFLoaderUpgradeab1e11111111111111111111111", "executable": True},
                       gt_dev: {"owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", "executable": False}})
        self.assertEqual(creators.step(con, rpc, now), {"rpc": 1, "more": False, "ok": True})
        method, (keys, opts) = rpc.seen[0]
        self.assertEqual(method, "getMultipleAccounts")
        self.assertEqual(opts, {"encoding": "base64", "dataSlice": {"offset": 0, "length": 0}})
        self.assertEqual(sorted(keys), sorted([twice, gone, prog, gt_dev]))
        kinds = {r["wallet"]: (r["owner"], r["executable"]) for r in con.execute("SELECT * FROM wallet_kind")}
        self.assertEqual(kinds, {twice: (SYSTEM, 0), gone: ("", 0),
                                 prog: ("BPFLoaderUpgradeab1e11111111111111111111111", 1),
                                 gt_dev: ("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", 0)})
        self.assertEqual(creators.kind_due(con, now + DAY), [])                    # checked: not again for a week
        self.assertEqual(creators.kind_due(con, now + 8 * DAY), sorted([twice, gone, prog, gt_dev]))
        self.assertEqual(creators.step(con, rpc, now + DAY), {"rpc": 0, "more": False, "ok": True})

    def test_wallet_check_batches_of_100_and_a_bad_address_costs_no_call(self):
        now = int(time.time())
        con = self.new_db()
        ws = [wallet(f"w{i}") for i in range(150)]
        rpc = FakeRpc({w: {"owner": SYSTEM} for w in ws})
        self.assertEqual(creators.kind_pass(con, rpc, ws + ["not an address"], now), (2, 0, True))
        self.assertEqual([len(p[0]) for _m, p in rpc.seen], [100, 50])
        self.assertEqual(count(con, "wallet_kind", f"owner = '{SYSTEM}'"), 150)
        self.assertEqual(count(con, "wallet_kind", "owner = 'invalid'"), 1)
        self.assertEqual(creators.kind_pass(con, FakeRpc(fail=True), [wallet("z")], now), (1, 1, False))

    def test_the_real_money_rpc_is_never_used(self):
        seen = []

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"value": [None]}}).encode()

        def opener(req, timeout=None):
            seen.append(req.full_url)
            return Resp()
        from longtail.solana import DEFAULT_RPC
        with mock.patch.dict(os.environ, {"SOLANA_RPC_URL": "https://real-money.invalid/rpc"}), \
                mock.patch("time.sleep"):
            os.environ.pop("LONGTAIL_CHECK_RPC_URL", None)
            r = creators.rpc(opener=opener)
            self.assertEqual(r.url, DEFAULT_RPC)
            r.call("getMultipleAccounts", [[wallet("a")], {}])
            with mock.patch.dict(os.environ, {"LONGTAIL_CHECK_RPC_URL": "https://check.invalid/rpc"}):
                r2 = creators.rpc(opener=opener)
                self.assertEqual(r2.url, "https://check.invalid/rpc")
                r2.call("getMultipleAccounts", [[wallet("a")], {}])
            with mock.patch.dict(os.environ, {"LONGTAIL_CHECK_RPC_URL": "  "}):
                self.assertEqual(creators.rpc(opener=opener).url, DEFAULT_RPC)
        self.assertEqual(seen, [DEFAULT_RPC, "https://check.invalid/rpc"])
        self.assertNotIn("real-money", " ".join(seen))
        with open(creators.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn('environ.get("SOLANA_RPC_URL")', src)
        self.assertNotIn("environ['SOLANA_RPC_URL']", src)


# ---------- item 5: day candles ---------------------------------------------------------------------------------------

from longtail import life  # noqa: E402

NOW = int(datetime(2026, 12, 9, 12, tzinfo=timezone.utc).timestamp())
DAY0 = NOW // DAY * DAY                      # the start of the current UTC day


def hourly_path(con, pool, created, alive=True, hours=168, p0=5e-5):
    """A finalized hourly path: alive to the end, or dead (price under 10 % of the start) from hour 30 on."""
    for h in range(hours):
        price = p0 if (alive or h < 30) else p0 * 0.05
        con.execute("INSERT INTO candles VALUES (?,?,?,?,?,?,?)",
                    (pool, int(created) // 3600 * 3600 + 3600 * h, price, price, price, price, 400.0))
    con.execute("INSERT INTO candles VALUES (?, -1, 0, 0, 0, 0, 0)", (pool,))


def day_candles(first_day, last_day, close=5e-5, vol=2000.0, skip=()):
    return [[d, close, close, close, close, vol] for d in range(first_day, last_day + 1, DAY) if d not in skip]


class LifeBase(Base):
    def setUp(self):
        super().setUp()
        life._C.update(t=0.0, list=None)
        self.addCleanup(life._C.update, t=0.0, list=None)


class LifeCandidates(LifeBase):
    def test_only_graduations_alive_at_the_end_of_the_hourly_path(self):
        con = self.new_db()
        add_pool(con, "ALIVE", NOW - 20 * DAY)
        hourly_path(con, "ALIVE", NOW - 20 * DAY)
        add_pool(con, "DEAD", NOW - 20 * DAY)
        hourly_path(con, "DEAD", NOW - 20 * DAY, alive=False)
        add_pool(con, "QUIET", NOW - 20 * DAY)                         # stops trading on day 2: no candle after
        hourly_path(con, "QUIET", NOW - 20 * DAY, hours=40)            # today's rule reads it as alive: included
        add_pool(con, "YOUNG", NOW - 7.5 * DAY)                        # under 8 days: not yet
        hourly_path(con, "YOUNG", NOW - 7.5 * DAY)
        add_pool(con, "NOPATH", NOW - 20 * DAY)                        # not finalized
        add_pool(con, "MARKER", NOW - 20 * DAY)                        # finalized, but no candle at all
        con.execute("INSERT INTO candles VALUES ('MARKER', -1, 0, 0, 0, 0, 0)")
        add_pool(con, "BIG", NOW - 20 * DAY, p0=1e-3)                  # 1M $ at the start: not a graduation
        hourly_path(con, "BIG", NOW - 20 * DAY, p0=1e-3)
        add_pool(con, "NOLP", NOW - 20 * DAY, lp=None, dex="orca")     # no launchpad
        hourly_path(con, "NOLP", NOW - 20 * DAY)
        add_pool(con, "HIST", NOW - 20 * DAY, p0=None)                 # history: the price comes from the first candle
        hourly_path(con, "HIST", NOW - 20 * DAY)
        con.commit()
        self.assertEqual(sorted(c[0] for c in life.candidates(con, NOW)), ["ALIVE", "HIST", "QUIET"])
        self.assertEqual(dict((c[0], c[2]) for c in life.candidates(con, NOW))["HIST"], 5e-5)
        self.assertIsNone(life.pending(con))                           # no list yet: the backfill is not done
        self.assertEqual(life.refresh(con, NOW), 3)
        self.assertEqual(life.pending(con), 3)
        self.assertTrue(life.alive7(con, con.execute("SELECT * FROM pools WHERE pool='ALIVE'").fetchone()))
        self.assertFalse(life.alive7(con, con.execute("SELECT * FROM pools WHERE pool='DEAD'").fetchone()))
        self.assertFalse(life.alive7(con, con.execute("SELECT * FROM pools WHERE pool='NOPATH'").fetchone()))

    def test_order_early_found_and_chain_pools_first(self):
        con = self.new_db()
        spec = (("LIVE", 30, 30 * DAY - 60),        # found a minute after creation
                ("WEEK", 60, 53 * DAY),             # found 7 days after creation
                ("LATE1", 200, 60 * DAY),           # found 140 days after creation
                ("LATE2", 150, 50 * DAY),           # found 100 days after creation
                ("CHAIN", 120, 5 * DAY),            # found 115 days late, but in the on-chain sample
                ("M80", 100, 20 * DAY))             # found 80 days after creation
        for pool, age_d, seen_ago in spec:
            add_pool(con, pool, NOW - age_d * DAY, NOW - seen_ago)
            hourly_path(con, pool, NOW - age_d * DAY)
        con.commit()
        # seen early first (earliest-found first), then the rest, newest first
        self.assertEqual([c[0] for c in life.candidates(con, NOW)], ["LIVE", "WEEK", "M80", "CHAIN", "LATE2", "LATE1"])
        con.execute("CREATE TABLE chain_cohort (pool TEXT PRIMARY KEY, token TEXT, day TEXT, sig TEXT, "
                    "created_ts INTEGER, ours INTEGER, read_ts INTEGER)")       # lane E's table, when it exists
        con.execute("INSERT INTO chain_cohort (pool) VALUES ('CHAIN')")
        con.commit()
        self.assertEqual([c[0] for c in life.candidates(con, NOW)], ["CHAIN", "LIVE", "WEEK", "M80", "LATE2", "LATE1"])


class LifeRead(LifeBase):
    def _one(self, created, day=None, **kw):
        con = self.new_db()
        add_pool(con, "A", created)
        hourly_path(con, "A", created)
        con.commit()
        return con, API(day={"A": day} if day is not None else {}, **kw)

    def test_one_call_stores_the_whole_life(self):
        created = NOW - 20 * DAY - 3600
        d0 = created // DAY * DAY
        con, gk = self._one(created, day_candles(d0, DAY0, skip=(d0 + 5 * DAY, d0 + 6 * DAY)))
        self.assertEqual(life.step(con, gk, NOW, max_calls=40), 1)
        self.assertEqual(gk.paths, ["/networks/solana/pools/A/ohlcv/day"])
        self.assertEqual((gk.kw[0]["limit"], gk.kw[0]["aggregate"], gk.kw[0].get("before_timestamp")), (1000, 1, None))
        row = con.execute("SELECT * FROM life WHERE pool='A'").fetchone()
        self.assertEqual((row["status"], row["pages"], row["read_ts"], row["first_ts"], row["last_ts"]),
                         ("ok", 1, NOW, d0, DAY0))
        self.assertEqual(row["n"], count(con, "daily", "pool='A'"))
        self.assertEqual(row["n"], 21 - 2)                             # days without a trade have no candle
        self.assertEqual(count(con, "daily", f"ts = {d0 + 5 * DAY}"), 0)
        self.assertEqual(life.step(con, gk, NOW, max_calls=40), 0)     # read: not again now
        self.assertEqual(life.pending(con), 0)

    def test_pages_back_whenever_the_first_candle_is_late(self):
        created = NOW - 300 * DAY
        d0 = created // DAY * DAY
        cut = DAY0 - 183 * DAY
        con, gk = self._one(created, lambda before: day_candles(cut, DAY0) if before is None
                            else day_candles(d0, before - DAY))
        self.assertEqual(life.step(con, gk, NOW), 2)
        self.assertEqual([k.get("before_timestamp") for k in gk.kw], [None, cut])
        row = con.execute("SELECT * FROM life WHERE pool='A'").fetchone()
        self.assertEqual((row["status"], row["pages"], row["first_ts"], row["n"]), ("ok", 2, d0, 301))
        self.assertEqual(count(con, "daily"), 301)

    def test_partial_after_three_calls(self):
        created = NOW - 700 * DAY

        def answer(before):                                            # each page reaches only 100 days further back
            end = DAY0 if before is None else before - DAY
            return day_candles(end - 99 * DAY, end)
        con, gk = self._one(created, answer)
        self.assertEqual(life.step(con, gk, NOW), 3)
        row = con.execute("SELECT * FROM life WHERE pool='A'").fetchone()
        self.assertEqual((row["status"], row["pages"], row["n"]), ("partial", 3, 300))
        self.assertEqual(life.step(con, gk, NOW), 0)                   # a status row: not asked again and again

    def test_partial_when_a_page_brings_nothing_older(self):
        created = NOW - 250 * DAY
        cut = DAY0 - 100 * DAY
        con, gk = self._one(created, lambda before: day_candles(cut, DAY0) if before is None else [])
        self.assertEqual(life.step(con, gk, NOW), 2)
        self.assertEqual(con.execute("SELECT status, pages FROM life").fetchone()[:], ("partial", 2))
        # an inclusive before_timestamp that returns the same oldest candle again: no third call
        con, gk = self._one(created, lambda before: day_candles(cut, DAY0) if before is None else day_candles(cut, cut))
        self.assertEqual(life.step(con, gk, NOW), 2)
        self.assertEqual(con.execute("SELECT status, pages FROM life").fetchone()[:], ("partial", 2))

    def test_empty_answer_is_a_status_too(self):
        con, gk = self._one(NOW - 20 * DAY, [])
        self.assertEqual(life.step(con, gk, NOW), 1)
        row = con.execute("SELECT * FROM life").fetchone()
        self.assertEqual((row["status"], row["n"], row["first_ts"], row["next_ts"]), ("empty", 0, None, None))
        self.assertEqual(life.step(con, gk, NOW), 0)

    def test_an_error_is_noted_retried_after_a_day_three_times_at_most(self):
        con, gk = self._one(NOW - 20 * DAY, fail=["/pools/A/ohlcv/day"])
        for k in range(3):
            t = NOW + k * (DAY + 60)
            with self.assertRaises(RuntimeError):
                life.step(con, gk, t)
            row = con.execute("SELECT * FROM life").fetchone()
            self.assertEqual(row["status"], "error")
            self.assertEqual(row["next_ts"], None if k == 2 else t + DAY)
            self.assertEqual(life.step(con, gk, t + 3600), 0)          # not before its day has passed
        self.assertEqual(gk.calls, 3)
        self.assertEqual(life.step(con, gk, NOW + 30 * DAY), 0)        # three failures: left alone

    def test_reads_in_order_and_stops_at_the_allowance(self):
        con = self.new_db()
        for i in range(5):
            add_pool(con, f"P{i}", NOW - (20 + i) * DAY)
            hourly_path(con, f"P{i}", NOW - (20 + i) * DAY)
        con.commit()
        gk = API(day={f"P{i}": day_candles(DAY0 - (20 + i) * DAY, DAY0) for i in range(5)})
        self.assertEqual(life.step(con, gk, NOW, max_calls=2), 2)
        self.assertEqual([p.split("/pools/")[1].split("/")[0] for p in gk.paths], ["P0", "P1"])
        self.assertEqual(life.pending(con), 3)
        self.assertEqual(life.step(con, gk, NOW, max_calls=40), 3)
        self.assertEqual(life.pending(con), 0)


class LifeSchedule(LifeBase):
    def test_next_read(self):
        c = NOW - 20 * DAY
        self.assertIsNone(life.next_read(c, NOW, alive=False))
        self.assertEqual(life.next_read(c, NOW, True), NOW + 7 * DAY)             # a week at the latest
        c = NOW - 28 * DAY
        self.assertEqual(life.next_read(c, NOW, True), c + 31 * DAY)              # the 30-day point + 1 day
        c = NOW - 58 * DAY - 3600
        self.assertEqual(life.next_read(c, NOW, True), c + 61 * DAY)
        c = NOW - 88 * DAY
        self.assertEqual(life.next_read(c, NOW, True), c + 91 * DAY)
        self.assertIsNone(life.next_read(NOW - 91 * DAY - 60, NOW, True))         # never after day 92
        self.assertIsNone(life.next_read(NOW - 400 * DAY, NOW, True))

    def test_alive_in_days_reads_the_last_complete_day(self):
        y = DAY0 - DAY
        mk = lambda close, vol: {y: [y, close, close, close, close, vol]}  # noqa: E731
        self.assertTrue(life.alive_in_days(mk(5e-5, 500.0), 5e-5, NOW))
        self.assertFalse(life.alive_in_days(mk(5e-5, 499.0), 5e-5, NOW))          # too little volume
        self.assertFalse(life.alive_in_days(mk(5e-6, 9000.0), 5e-5, NOW))         # at 10 % of the start
        self.assertFalse(life.alive_in_days({}, 5e-5, NOW))                       # no candle: no trade
        today_only = {DAY0: [DAY0, 5e-5, 5e-5, 5e-5, 5e-5, 9000.0]}
        self.assertFalse(life.alive_in_days(today_only, 5e-5, NOW))               # today is not complete

    def test_alive_pool_is_read_again_and_a_dead_one_is_not(self):
        con = self.new_db()
        ca, cd = NOW - 28 * DAY, NOW - 28 * DAY - 7
        for pool, created in (("ALIVE", ca), ("DEADDAY", cd)):
            add_pool(con, pool, created)
            hourly_path(con, pool, created)
        con.commit()
        gk = API(day={"ALIVE": day_candles(ca // DAY * DAY, DAY0 + 40 * DAY),
                      "DEADDAY": day_candles(cd // DAY * DAY, DAY0 - 10 * DAY)})   # no trade for 10 days
        self.assertEqual(life.step(con, gk, NOW), 2)
        nxt = dict(con.execute("SELECT pool, next_ts FROM life"))
        self.assertEqual(nxt, {"ALIVE": ca + 31 * DAY, "DEADDAY": None})
        self.assertEqual(life.step(con, gk, ca + 31 * DAY - 60), 0)               # not before its time
        self.assertEqual(life.step(con, gk, ca + 31 * DAY + 60), 1)
        self.assertEqual(gk.asked("/pools/ALIVE/")[1:], ["/networks/solana/pools/ALIVE/ohlcv/day"])
        row = con.execute("SELECT * FROM life WHERE pool='ALIVE'").fetchone()
        self.assertEqual(row["read_ts"], ca + 31 * DAY + 60)
        self.assertEqual(row["next_ts"], ca + 31 * DAY + 60 + 7 * DAY)             # then weekly to the next point
        self.assertEqual(len(gk.asked("/pools/DEADDAY/")), 1)


# ---------- item 8: how complete the list is --------------------------------------------------------------------------

from longtail import capture  # noqa: E402

HOUR = 3600
WSOL = "So11111111111111111111111111111111111111112"
H1 = capture.SINCE_TS + 3 * DAY + 5 * HOUR          # 4 Dec 2026 05:00 UTC: 5 days and 6 hours before NOW


def listed_pool(pool, created, dex="pumpswap", token=None, quote=WSOL):
    token = token if token is not None else pool + {"pumpswap": "pump", "raydium": "bonk"}.get(dex, "BAGS")
    rel = lambda v: {"data": {"id": v}}  # noqa: E731
    return {"attributes": {"address": pool, "name": pool + " / SOL", "pool_created_at": iso(created),
                           "reserve_in_usd": "100"},
            "relationships": {"base_token": rel("solana_" + token), "quote_token": rel("solana_" + quote),
                              "dex": rel(dex)}}


class Capture(LifeBase):
    def _db(self):
        con = self.new_db()
        for pool, alive in (("A", True), ("B", True), ("C", False)):       # found live, 7-day path stored
            add_pool(con, pool, H1 + 600)
            hourly_path(con, pool, H1 + 600, alive=alive)
        add_pool(con, "D", H1 + 900)                                       # found live, path not stored yet
        add_pool(con, "E", H1 + 1200, seen=H1 + 2 * DAY)                   # came with the history read: not "ours"
        hourly_path(con, "E", H1 + 1200)
        add_pool(con, "PREV", H1 - 10 * HOUR + 5, seen=H1 - 8 * HOUR)      # an hour nobody watched live
        add_pool(con, "OLD", capture.SINCE_TS - 600)                       # before 1 Dec
        add_pool(con, "YOUNG", NOW - 20 * HOUR)                            # not a day old yet
        con.commit()
        return con

    def _listed(self):
        return {"pumpswap": [listed_pool("X", H1 + 30), listed_pool("E", H1 + 1200), listed_pool("D", H1 + 900),
                             listed_pool("C", H1 + 600), listed_pool("A", H1 + 600),
                             listed_pool("BEFORE", H1 - 5),                # in the 2-hour window, not in this hour
                             listed_pool("AFTER", H1 + HOUR),
                             listed_pool("NOTLP", H1 + 40, token="NOTLPxyz"),     # not a launchpad mint
                             listed_pool("USDC", H1 + 50, quote="EPjFWdd5")],     # not quoted in SOL
                "raydium": [listed_pool("RB", H1 + 70, dex="raydium")]}

    def test_stage_by_age_of_the_hour(self):
        self.assertEqual([capture.stage(a) for a in (DAY - 1, DAY, 7 * DAY + 3 * HOUR - 1, 7 * DAY + 3 * HOUR,
                                                     30 * DAY - 1, 30 * DAY)], [0, 1, 1, 2, 2, 3])

    def test_watched_hours_and_what_is_due(self):
        con = self._db()
        self.assertEqual(capture.watched_hours(con, NOW), [H1])      # not PREV (found late), OLD, YOUNG
        self.assertEqual(capture.due(con, NOW), [(H1, "pumpswap", 1), (H1, "raydium", 1), (H1, "meteora-damm-v2", 1)])
        self.assertEqual(capture.pending(con, NOW), 3)
        self.assertEqual(capture.due(con, H1 + HOUR + DAY - 1), [])  # the hour is not a day old

    def test_counts_of_one_read(self):
        con, now = self._db(), NOW + 1234
        gk = API(listed=self._listed())
        row = capture.read(con, gk, H1, "pumpswap", now)
        self.assertEqual(row, {"hour_ts": H1, "dex": "pumpswap", "read_ts": now, "ours": 4, "found": 5,
                               "ours_found": 3, "extra": 2, "ours_alive7": 2, "alive7_found": 1})
        self.assertEqual(dict(con.execute("SELECT * FROM capture").fetchone()), row)
        # one list request and the empty page that ends it; a 2-hour window that holds the whole clock hour
        self.assertEqual(gk.paths, ["megafilter:pumpswap"] * 2)
        hmin, hmax = gk.kw[0]["hmin"], gk.kw[0]["hmax"]
        self.assertEqual((hmin, hmax, gk.kw[0]["pages"]), (126, 128, capture.PAGES))
        self.assertLessEqual(now - hmax * HOUR, H1)
        self.assertGreaterEqual(now - hmin * HOUR, H1 + HOUR)

    def test_step_reads_every_dex_once_then_again_after_7_and_30_days(self):
        con = self._db()
        gk = API(listed=self._listed())
        used = capture.step(con, gk, NOW, max_calls=40)
        self.assertEqual(used, 5)                                   # 2 + 2 + 1 (nothing listed on the third DEX)
        rows = {r["dex"]: (r["ours"], r["found"], r["extra"]) for r in con.execute("SELECT * FROM capture")}
        self.assertEqual(rows, {"pumpswap": (4, 5, 2), "raydium": (0, 1, 1), "meteora-damm-v2": (0, 0, 0)})
        self.assertEqual(capture.step(con, gk, NOW + 3600), 0)      # read once
        self.assertEqual(capture.pending(con, NOW + 3600), 0)
        week = H1 + HOUR + 7 * DAY + 3 * HOUR
        mine = lambda t: [d for d in capture.due(con, t) if d[0] == H1]  # noqa: E731  (YOUNG's hour comes due too)
        self.assertEqual(mine(week - 1), [])
        self.assertEqual([d[2] for d in mine(week)], [2, 2, 2])
        gk.listed["pumpswap"] = [listed_pool("A", H1 + 600)]        # a week on the list keeps only the survivor
        capture.step(con, gk, week)
        month = H1 + HOUR + 30 * DAY
        self.assertEqual(mine(month - 1), [])
        capture.step(con, gk, month)
        self.assertEqual(mine(month + 400 * DAY), [])               # three reads, then never again
        got = con.execute("SELECT read_ts, ours, found, ours_found, ours_alive7, alive7_found FROM capture "
                          "WHERE dex='pumpswap' AND hour_ts=? ORDER BY read_ts", (H1,)).fetchall()
        self.assertEqual([tuple(r) for r in got], [(NOW, 4, 5, 3, 2, 1), (week, 4, 1, 1, 2, 1), (month, 4, 1, 1, 2, 1)])
        self.assertEqual(count(con, "capture", f"hour_ts = {H1}"), 9)

    def test_step_stops_at_the_allowance(self):
        con = self._db()
        gk = API(listed=self._listed())
        self.assertEqual(capture.step(con, gk, NOW, max_calls=2), 2)
        self.assertEqual(count(con, "capture"), 1)
        self.assertEqual(capture.step(con, gk, NOW, max_calls=0), 0)

    def test_a_full_answer_asks_the_older_hour_again(self):
        con = self._db()
        crowd = [listed_pool(f"N{i}", H1 + HOUR + 10 + i) for i in range(20 * capture.PAGES)]   # the newer hour: full

        def listed(hmin, hmax):
            return crowd if hmax - hmin == 2 else [listed_pool("A", H1 + 600), listed_pool("X", H1 + 30)]
        gk = API(listed={"pumpswap": listed})
        row = capture.read(con, gk, H1, "pumpswap", NOW)
        self.assertEqual((row["found"], row["ours_found"], row["extra"]), (2, 1, 1))
        self.assertEqual([(k["hmin"], k["hmax"]) for k in gk.kw],
                         [(126, 128)] * capture.PAGES + [(127, 128)] * 2)

    def test_a_failing_read_is_given_up_after_three_tries(self):
        con = self._db()
        gk = API(listed=self._listed(), fail=["megafilter:pumpswap"])
        for i in range(capture.ERR_TRIES):
            with self.assertRaises(RuntimeError):
                capture.step(con, gk, NOW + i)
        self.assertEqual(count(con, "capture"), 0)
        self.assertEqual([d[1] for d in capture.due(con, NOW)], ["raydium", "meteora-damm-v2"])
        self.assertEqual(capture.step(con, gk, NOW + 9), 3)          # the other DEXes go on
        self.assertEqual(gk.asked("megafilter:pumpswap"), ["megafilter:pumpswap"] * capture.ERR_TRIES)

    def test_backlog_leaves_out_reads_that_just_became_due(self):
        con = self._db()
        first_due = H1 + HOUR + DAY
        self.assertEqual(capture.pending(con, first_due), 3)
        self.assertEqual(capture.backlog(con, first_due + capture.FRESH_S - 1), 0)
        self.assertEqual(capture.backlog(con, first_due + capture.FRESH_S), 3)



if __name__ == "__main__":
    unittest.main()
