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
from longtail import gecko as G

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

    def __init__(self, minute=None, day=None, hour=None, listed=None, fail=(), info=None):
        self.calls, self.paths, self.kw, self.on_call = 0, [], [], None
        self.minute, self.day, self.hour = minute or {}, day or {}, hour or {}
        self.listed, self.fail = listed or {}, set(fail)
        self.info = info or {}     # token -> the whole /info answer (dict) or an exception to raise; else a 404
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
        if path.startswith("/networks/solana/tokens/") and path.endswith("/info"):
            ans = self.info.get(path.split("/")[4])
            if isinstance(ans, BaseException):
                raise ans
            if ans is not None:
                return ans
        return {"data": []}            # what the real client returns for a 404

    token_info = G.Gecko.token_info    # the real parsing on top of the fake get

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
        env = mock.patch.dict(os.environ, {"LONGTAIL_OWN_FROM": "never"})    # the loop of the first key
        env.start()
        self.addCleanup(env.stop)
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

    def test_no_read_starts_in_the_last_minutes_of_a_clock_hour(self):
        con = self._db()
        gk = API(listed=self._listed())
        edge = NOW + HOUR - capture.EDGE_S
        self.assertEqual([capture.window_safe(t) for t in (NOW, edge - 1, edge, NOW + HOUR - 1, NOW + HOUR)],
                         [True, True, False, False, True])
        self.assertEqual(capture.step(con, gk, edge), 0)
        self.assertEqual(capture.step(con, gk, NOW + HOUR - 1), 0)
        self.assertEqual((gk.calls, count(con, "capture"), capture.pending(con, edge)), (0, 0, 3))    # still due
        self.assertEqual(capture.step(con, gk, NOW + HOUR), 5)      # the next hour has begun: everything is read
        self.assertEqual(count(con, "capture"), 3)

    def test_a_step_that_runs_into_the_last_minutes_stops_there(self):
        con = self._db()
        gk = API(listed=self._listed())
        clock = [1000.0]
        gk.on_call = lambda path: clock.__setitem__(0, clock[0] + 6)         # every request takes 6 seconds
        with mock.patch.object(capture.time, "monotonic", side_effect=lambda: clock[0]):
            used = capture.step(con, gk, NOW + HOUR - capture.EDGE_S - 10)
        self.assertEqual((used, count(con, "capture")), (2, 1))              # the first read, not the second

    def test_a_request_that_arrives_late_never_loses_the_first_pools_of_the_hour(self):
        """The list counts "hours ago" from its own clock at the moment a request arrives; the pass took `now`
        earlier. Whenever a read is made, the pools of the hour's first and last seconds are in its answer."""
        lag = 240                                                    # the request arrives 4 minutes after `now`
        made = {"FIRST": H1 + 5, "MID": H1 + 1800, "LAST": H1 + HOUR - 5}
        last_safe = HOUR - capture.EDGE_S - 1
        for frac in (0, 900, 3000, last_safe, last_safe + 1, 3400, 3500, 3599):
            con, now = self.new_db(), H1 + 27 * HOUR + frac
            for pool, created in made.items():
                add_pool(con, pool, created)
            con.commit()

            def listed(hmin, hmax, server=now + lag):
                return [listed_pool(p, c) for p, c in made.items() if server - hmax * HOUR <= c <= server - hmin * HOUR]
            gk = API(listed={"pumpswap": listed})
            used = capture.step(con, gk, now, max_calls=2)
            rows = [tuple(r) for r in con.execute("SELECT ours, found, ours_found FROM capture WHERE dex='pumpswap'")]
            if frac <= last_safe:
                self.assertEqual((used, rows), (2, [(3, 3, 3)]), frac)
            else:                                                    # too close to the whole hour: no read, no row
                self.assertEqual((used, rows), (0, []), frac)


# ---------- item 7: the budget and the loop ---------------------------------------------------------------------------

from longtail import creators as creators_mod  # noqa: E402
from longtail import jobs  # noqa: E402

NOON7 = datetime(2026, 12, 7, 12, tzinfo=timezone.utc).timestamp()
NIGHT7 = datetime(2026, 12, 7, 1, tzinfo=timezone.utc).timestamp()      # 02:00 in Zagreb: history's window
FRAC = (12 * 3600 + 3600) / 86400                                       # the share of the day gone at noon, plus 1 h
TGT = 22_338                                                            # the day target of 7 Dec in this fixture
ALL_OFF = {"collect": {}}


class Counter:
    """A client that only counts."""
    on_call, calls = None, 0


class PlanLt2(Base):
    def setUp(self):
        super().setUp()
        self.con = self.new_db()
        self.calls("2026-12-01", "live", 74_590)
        self.calls("2026-12-07", "live", 3_000)
        self.b = jobs.Budget(self.con, Counter())
        self.b.set_idle("lt2", NOON7, idle=False)                   # what the loop reports while the jobs are reading

    def calls(self, day, job, n):
        self.con.execute("INSERT INTO calls VALUES (?,?,?) ON CONFLICT(day, job) DO UPDATE SET n = n + excluded.n",
                         (day, job, n))
        self.con.commit()

    def test_the_limits_are_the_ones_before(self):
        self.assertEqual((jobs.STOP_AT, jobs.RESERVE, jobs.REST_MIN, jobs.HIST_NIGHT, jobs.LIVE_DAY, jobs.BATCH),
                         (499_000, 1_000, 4_000, 25_000, 7_000, 40))
        self.assertEqual((jobs.LT2_DAY, jobs.LT2_DAILY, jobs.LT2_FLAG), (30_000, 1_500, "lt2:backfill_done"))
        self.assertEqual(jobs.LT2_JOBS, ("life", "crash", "creator", "capture", "cohort", "dumpers"))

    def test_every_switch_off_is_the_plan_of_before(self):
        paused.use(ALL_OFF)
        p = self.b.plan(NOON7)
        rest = TGT - 7_000
        self.assertEqual((p["target"], p["lt2"], p["rest"]), (TGT, 0, rest))
        self.assertEqual((p["deep_hist"], p["wallet"]), (int(int(rest * 0.75) * FRAC), int(int(rest * 0.25) * FRAC)))
        q = self.b.plan(NIGHT7)
        self.assertEqual(q["hist"], TGT - 7_000 - jobs.REST_MIN)
        self.assertEqual(q["rest"], jobs.REST_MIN)
        self.assertEqual(count(self.con, "paused_calls"), 0)        # an lt2 job that is off is not a paused read

    def test_lt2_comes_first_and_history_gets_what_is_left(self):
        slot = TGT - 7_000 - jobs.REST_MIN                          # 11,338: all there is above live and the floor
        p = self.b.plan(NOON7)
        self.assertEqual((p["lt2"], p["rest"]), (slot, jobs.REST_MIN))
        self.assertEqual((p["deep_hist"], p["wallet"]), (int(3_000 * FRAC), int(1_000 * FRAC)))
        q = self.b.plan(NIGHT7)
        self.assertEqual((q["lt2"], q["hist"], q["rest"]), (slot, 0, jobs.REST_MIN))
        self.assertNotIn("live", p)                                 # live is never limited by the plan
        with mock.patch.object(jobs, "LT2_DAY", 5_000):             # a smaller slot: history is reduced by exactly it
            q = self.b.plan(NIGHT7)
            self.assertEqual((q["lt2"], q["hist"]), (5_000, slot - 5_000))
            self.assertEqual(q["rest"], jobs.REST_MIN)
        paused.use({"collect": {"capture": True}})                  # one job on is enough for the slot
        self.assertEqual(self.b.plan(NOON7)["lt2"], slot)

    def test_the_slot_is_not_spread_and_counts_its_own_jobs(self):
        slot = TGT - 7_000 - jobs.REST_MIN
        early = datetime(2026, 12, 7, 0, 10, tzinfo=timezone.utc).timestamp()
        self.assertEqual(self.b.plan(early)["lt2"], slot)           # back to back from the first minute of the day
        for job, n in (("life", 3_000), ("crash", 1_000), ("capture", 200), ("cohort", 50), ("creator", 5)):
            self.calls("2026-12-07", job, n)
        p = self.b.plan(NOON7)
        self.assertEqual(p["lt2"], slot - 4_255)
        self.assertEqual(p["rest"], jobs.REST_MIN)                  # they are the slot, not "other"
        self.calls("2026-12-07", "meta", 38)                        # other calls come off the slot
        self.assertEqual(self.b.plan(NOON7)["lt2"], slot - 38 - 4_255)

    def test_a_backfill_day_may_end_above_its_target(self):
        self.calls("2026-12-07", "hist", 9_000)                     # spent before the new jobs started that day
        self.calls("2026-12-07", "deep_hist", 5_000)
        p = self.b.plan(NOON7)
        self.assertEqual(p["lt2"], TGT - 7_000 - jobs.REST_MIN)     # what the others spent is not taken off it
        self.assertGreater(p["spent"] + p["lt2"], p["target"])
        self.assertEqual((p["deep_hist"], p["wallet"]), (0, 0))
        self.calls("2026-12-07", "life", 30_000)                    # never more than the slot
        self.assertEqual(self.b.plan(NOON7)["lt2"], 0)

    def test_after_the_backfill_a_small_allowance_spread_over_the_day(self):
        store.kv_set(self.con, jobs.LT2_FLAG, "1")
        p = self.b.plan(NOON7)
        self.assertEqual(p["lt2"], int(1_500 * FRAC))
        self.assertEqual(p["rest"], TGT - 7_000 - 1_500)
        self.assertEqual(self.b.plan(NIGHT7)["hist"], TGT - 7_000 - 1_500 - jobs.REST_MIN)
        self.calls("2026-12-07", "life", 100)
        self.assertEqual(self.b.plan(NOON7)["lt2"], int(1_500 * FRAC) - 100)
        store.kv_set(self.con, jobs.LT2_FLAG, "0")                  # opened again: the fixed slot is back
        self.assertEqual(self.b.plan(NOON7)["lt2"], TGT - 7_000 - jobs.REST_MIN - 100)

    def test_live_goes_first_and_nothing_is_left_below_the_floor(self):
        self.calls("2026-12-06", "live", 15_000)                    # a busy yesterday: the live estimate grows
        b = jobs.Budget(self.con, Counter())
        p = b.plan(NOON7)
        tgt = p["target"]
        self.assertEqual(p["lt2"], tgt - 15_000 - jobs.REST_MIN)
        self.calls("2026-12-07", "live", 30_000)                    # live took everything: lt2 gets nothing
        self.assertEqual(b.plan(NOON7)["lt2"], 0)

    def test_nothing_is_held_back_before_the_loop_reports(self):
        con = self.new_db("fresh.db")
        con.execute("INSERT INTO calls VALUES ('2026-12-01', 'live', 74590), ('2026-12-07', 'live', 3000)")
        p = jobs.Budget(con, Counter()).plan(NOON7)
        self.assertEqual((p["lt2"], p["rest"]), (TGT - 7_000 - jobs.REST_MIN, TGT - 7_000))

    def test_an_idle_slot_is_not_held_back_from_the_others(self):
        slot = TGT - 7_000 - jobs.REST_MIN
        self.b.set_idle("lt2", NOON7, idle=True)
        p = self.b.plan(NOON7)
        self.assertEqual((p["lt2"], p["rest"]), (slot, TGT - 7_000))        # the jobs keep their allowance
        self.assertEqual(self.b.plan(NIGHT7)["hist"], slot)
        self.calls("2026-12-07", "crash", 700)
        self.assertEqual(self.b.plan(NOON7)["rest"], TGT - 7_000 - 700)     # what they did spend still counts
        self.b.set_idle("lt2", NOON7, idle=False)
        self.assertEqual(self.b.plan(NOON7)["rest"], jobs.REST_MIN)

    def test_the_stop_is_where_it_was(self):
        late = datetime(2026, 12, 20, 12, tzinfo=timezone.utc).timestamp()
        self.b.used_month, self.b.remaining, self.b._ours_at_check = 400_000, 900, self.b._ours_month(late)
        self.assertTrue(self.b.stopped(late))
        self.b.remaining = 50_000
        self.assertFalse(self.b.stopped(late))
        self.b.used_month = jobs.STOP_AT
        self.assertTrue(self.b.stopped(late))

    def test_a_refused_call_is_not_counted(self):
        self.b.job, self.b.deny = "cohort", True
        with self.assertRaises(RuntimeError):
            self.b._count("/x")
        self.assertEqual(count(self.con, "calls", "job='cohort'"), 0)
        self.b.deny = False
        self.b._count("/x")
        self.assertEqual(count(self.con, "calls", "job='cohort'"), 1)


_ABSENT = object()


class Lt2Base(LifeBase):
    def setUp(self):
        super().setUp()
        jobs._OPT.clear()
        self.addCleanup(jobs._OPT.clear)
        creators._GT_FAILS.clear()           # the GT pass notes failed tokens per process: none from another test
        self.addCleanup(creators._GT_FAILS.clear)
        # The other lanes' modules are in the tree now: every test here starts with both of them absent (None in
        # sys.modules makes an import fail as "not found"), a test that needs one puts a stand-in in, and whatever
        # was in sys.modules before is put back afterwards, so later test classes see the real modules again.
        for name in ("longtail.kohorta", "longtail.lt2"):
            self.addCleanup(self._restore_module, name, sys.modules.get(name, _ABSENT))
            sys.modules[name] = None
        self.con, self.logs = self.new_db(), []
        self.log = lambda *a: self.logs.append(" ".join(str(x) for x in a))

    @staticmethod
    def _restore_module(name, was):
        if was is _ABSENT:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = was

    def world(self, **fail):
        """One thing due for every job: CR waits for its rug flag, LF for its day candles, hour H1 for the capture
        check, token of CT for its creator (curve and CoinGecko; the other three tokens are not addresses, so their
        curve row is empty and CoinGecko answers 404 for them)."""
        con = self.con
        add_pool(con, "CR", NOW - 40 * DAY, NOW - 30 * DAY)
        con.execute("INSERT INTO early VALUES ('CR', 'minute', 300, 12.5, 2.0, 4.0, 0.05, 9000.0, 0.06)")
        add_pool(con, "LF", NOW - 20 * DAY)
        hourly_path(con, "LF", NOW - 20 * DAY)
        add_pool(con, "CP", H1 + 600)
        self.tok = mint("t1")
        add_pool(con, "CT", NOW - 2 * DAY, seen=NOW - DAY, token=self.tok)
        con.commit()
        gk = API(minute={"CR": rug_shape(NOW - 40 * DAY)},
                 day={"LF": day_candles((NOW - 20 * DAY) // DAY * DAY, DAY0)},
                 listed={"pumpswap": [listed_pool("CP", H1 + 600)]},
                 info={self.tok: {"data": {"attributes": {"developer_address": wallet("dev")}}}}, **fail)
        rpc = FakeRpc({pumpcurve.curve_address(self.tok): curve_account(wallet("dev"))})
        b = jobs.Budget(con, gk)
        return gk, rpc, b, jobs.Lt2(con, gk, b, self.log, rpc=rpc)

    def ledger(self):
        return dict(self.con.execute("SELECT job, SUM(n) FROM calls GROUP BY job"))

    def cohort(self, **over):
        """A stand-in for the other lane's module."""
        m = types.ModuleType("longtail.kohorta")
        m.seen = []
        m.ensure = lambda con: m.seen.append("ensure")
        m.done = lambda con: False

        def step(con, gk, log, now, max_calls):
            m.seen.append(("step", max_calls))
            gk.get("/onchain/sample")
            return 1
        m.step = step
        for k, v in over.items():
            setattr(m, k, v)
        sys.modules["longtail.kohorta"] = m
        return m


class Lt2Turn(Lt2Base):
    def test_one_turn_runs_every_job_under_its_own_name(self):
        gk, rpc, b, lt2 = self.world()
        b.job = "live"
        self.assertTrue(lt2.turn(NOW, 100))
        # the curve read is RPC only; the GT pass comes last and is counted as "creator"
        self.assertEqual(self.ledger(), {"capture": 4, "life": 1, "crash": 1, "creator": 4})
        self.assertEqual([p.split("/pools/")[-1] for p in gk.paths],
                         ["megafilter:pumpswap"] * 2 + ["megafilter:raydium", "megafilter:meteora-damm-v2",
                                                        "LF/ohlcv/day", "CR/ohlcv/minute"]
                         + [f"/networks/solana/tokens/{t}/info" for t in ("CPpump", "LFpump", "CRpump", self.tok)])
        self.assertEqual(b.job, "live")                              # the name is handed back
        self.assertEqual(rpc.calls, 1)
        self.assertEqual(count(self.con, "creators", "src='curve' AND creator != ''"), 1)
        gt = [tuple(r) for r in self.con.execute("SELECT token, creator, pda FROM creators WHERE src = 'gt' AND "
                                                 "creator != ''")]
        self.assertEqual(gt, [(self.tok, wallet("dev"), 0)])
        self.assertEqual(count(self.con, "creators", "src='gt'"), 4)
        self.assertEqual((count(self.con, "capture"), count(self.con, "life"), count(self.con, "crash")), (3, 1, 1))
        self.assertEqual(self.logs, [])
        self.assertFalse(lt2.turn(NOW + 5, 100))                     # nothing is due: nothing is asked
        self.assertEqual((gk.calls, rpc.calls), (10, 1))

    def test_the_allowance_is_shared_in_order(self):
        gk, rpc, b, lt2 = self.world()
        lt2.turn(NOW, 3)
        self.assertEqual(self.ledger(), {"capture": 3})              # capture took it all: life and crash wait
        lt2.turn(NOW + 1, 2)
        self.assertEqual(self.ledger(), {"capture": 4, "life": 1})
        self.assertEqual(self.ledger(), {"capture": 4, "life": 1})  # crash and the GT pass wait
        lt2.turn(NOW + 2, 40)
        self.assertEqual(self.ledger(), {"capture": 4, "life": 1, "crash": 1, "creator": 4})

    def test_without_allowance_only_the_free_rpc_read_runs(self):
        gk, rpc, b, lt2 = self.world()
        self.assertTrue(lt2.turn(NOW, 0))
        self.assertEqual((gk.calls, rpc.calls, self.ledger()), (0, 1, {}))

    def test_a_job_that_is_switched_off_is_idle(self):
        gk, rpc, b, lt2 = self.world()
        paused.use({"collect": {"crash": True}})
        lt2.turn(NOW, 100)
        self.assertEqual((self.ledger(), rpc.calls), ({"crash": 1}, 0))
        paused.use(ALL_OFF)
        self.assertFalse(lt2.turn(NOW + 1000, 100))
        self.assertEqual(gk.calls, 1)
        self.assertEqual(count(self.con, "paused_calls"), 0)

    def test_a_failing_step_is_logged_once_waits_and_the_others_go_on(self):
        gk, rpc, b, lt2 = self.world(fail=["megafilter:pumpswap"])
        self.assertTrue(lt2.turn(NOW, 100))
        self.assertEqual(self.ledger(), {"capture": 1, "life": 1, "crash": 1, "creator": 4})
        self.assertEqual(len(self.logs), 1)
        self.assertIn("lt2 capture:", self.logs[0])
        self.assertEqual(b.job, "live")
        lt2.turn(NOW + jobs.LT2_COOL_S - 1, 100)                     # still waiting
        self.assertEqual(self.ledger()["capture"], 1)
        lt2.turn(NOW + jobs.LT2_COOL_S, 100)                         # asked again; the same line is not repeated
        self.assertEqual(self.ledger()["capture"], 2)
        self.assertEqual(len(self.logs), 1)

    def test_a_node_that_does_not_answer_makes_the_creator_job_wait(self):
        gk, rpc, b, lt2 = self.world()
        rpc.fail = True
        lt2.turn(NOW, 0)
        lt2.turn(NOW + 30, 0)
        self.assertEqual(rpc.calls, 1)
        self.assertIn("lt2 creator:", self.logs[0])
        rpc.fail = False
        lt2.turn(NOW + jobs.LT2_COOL_S, 0)
        self.assertEqual(count(self.con, "creators", "creator != ''"), 1)

    def test_a_slow_turn_starts_one_step_and_the_next_turn_goes_on_from_there(self):
        gk, rpc, b, lt2 = self.world()
        with mock.patch.object(jobs, "LT2_PASS_S", -1):              # every turn is "slow"
            lt2.turn(NOW, 100)
            self.assertEqual(self.ledger(), {"capture": 4})
            lt2.turn(NOW + 1, 100)
            self.assertEqual(self.ledger(), {"capture": 4, "life": 1})
            lt2.turn(NOW + 2, 100)
            self.assertEqual(self.ledger(), {"capture": 4, "life": 1, "crash": 1})
            lt2.turn(NOW + 3, 100)
            self.assertEqual(self.ledger(), {"capture": 4, "life": 1, "crash": 1, "creator": 4})

    def test_capture_has_a_daily_share_of_the_slot(self):
        gk, rpc, b, lt2 = self.world()

        class At(datetime):                                          # the counter's clock stands at the fixture's NOW
            @classmethod
            def now(cls, tz=None):
                return datetime.fromtimestamp(NOW, tz)
        day = time.strftime("%Y-%m-%d", time.gmtime(NOW))
        self.con.execute("INSERT INTO calls VALUES (?, 'capture', ?)", (day, jobs.LT2_CAPTURE_DAY - 2))
        with mock.patch.object(jobs, "datetime", At):
            lt2.turn(NOW, 100)
            led = self.ledger()
            self.assertEqual(led["capture"], jobs.LT2_CAPTURE_DAY)   # the 2 calls it had left, no more
            self.assertEqual((led["life"], led["crash"]), (1, 1))
            lt2.wait = {}
            lt2.turn(NOW + 1, 100)
            self.assertEqual(self.ledger()["capture"], jobs.LT2_CAPTURE_DAY)
            lt2.turn(NOW + DAY, 100)                                 # the next UTC day it goes on
            self.assertEqual(self.ledger()["capture"], jobs.LT2_CAPTURE_DAY + 2)
        self.assertEqual(jobs.LT2_CAPTURE_DAY, 1_500)

    def test_idle_only_after_a_while_without_a_read(self):
        gk, rpc, b, lt2 = self.world()
        lt2.last_read = NOW - 5000
        self.assertTrue(lt2.idle(NOW))
        lt2.turn(NOW, 100)
        self.assertFalse(lt2.idle(NOW + jobs.LT2_IDLE_S))
        self.assertTrue(lt2.idle(NOW + jobs.LT2_IDLE_S + 1))

    def test_the_candidate_list_is_built_once_after_a_start_then_at_night(self):
        gk, rpc, b, lt2 = self.world()
        with mock.patch.object(jobs, "night", return_value=False), \
                mock.patch.object(life, "refresh", wraps=life.refresh) as refresh:
            lt2.once("life", NOW, 40)                                # by day, right after a start
            lt2.once("life", NOW + 30 * 3600, 40)                    # the list is old, but it is not night
            self.assertEqual(refresh.call_count, 1)
        with mock.patch.object(jobs, "night", return_value=True), \
                mock.patch.object(life, "refresh", wraps=life.refresh) as refresh:
            lt2.once("life", NOW + 30 * 3600, 40)
            lt2.once("life", NOW + 31 * 3600, 40)                    # fresh again: not rebuilt
            self.assertEqual(refresh.call_count, 1)


class CohortHook(Lt2Base):
    def test_absent_module_is_skipped_without_a_word(self):
        gk, rpc, b, lt2 = self.world()
        self.assertIsNone(jobs._opt("longtail.kohorta", self.log))
        lt2.turn(NOW, 100)
        self.assertEqual(self.logs, [])
        self.assertNotIn("cohort", self.ledger())
        self.assertEqual(lt2.backlog(NOW)[1], False)

    def test_the_module_is_called_as_job_cohort_after_ensure(self):
        gk, rpc, b, lt2 = self.world()
        m = self.cohort()
        lt2.turn(NOW, 30)
        lt2.turn(NOW + 1, 7)
        lt2.turn(NOW + 2, 500)
        # what the jobs before it left of the allowance (30 - 6), then all of a small one, then never above BATCH
        self.assertEqual(m.seen, ["ensure", ("step", 24), ("step", 7), ("step", jobs.BATCH)])
        self.assertEqual(self.ledger()["cohort"], 3)
        self.assertEqual(lt2.backlog(NOW)[1], True)

    def test_without_allowance_its_step_runs_but_a_call_is_refused(self):
        gk, rpc, b, lt2 = self.world()
        m = self.cohort()
        lt2.turn(NOW, 0)
        self.assertEqual(m.seen, ["ensure", ("step", 0)])
        self.assertNotIn("cohort", self.ledger())                    # refused before it was counted or sent
        self.assertTrue(any("no call allowance left for cohort" in x for x in self.logs), self.logs)
        self.assertFalse(b.deny)
        free = self.cohort(step=lambda con, gk, log, now, max_calls: 0)     # a step that only reads the chain
        jobs._OPT.clear()
        lt2.cohort_ready, lt2.wait = False, {}
        lt2.turn(NOW + 1, 0)
        self.assertEqual(free.seen, ["ensure"])
        self.assertEqual(len(self.logs), 1)

    def test_a_raising_module_is_logged_once_and_the_loop_goes_on(self):
        gk, rpc, b, lt2 = self.world()

        def boom(*a):
            raise ValueError("cohort broke")
        self.cohort(step=boom)
        self.assertTrue(lt2.turn(NOW, 100))
        self.assertEqual(self.ledger(), {"capture": 4, "life": 1, "crash": 1, "creator": 4})
        lt2.turn(NOW + jobs.LT2_COOL_S + 1, 100)
        self.assertEqual([x for x in self.logs if "cohort broke" in x].__len__(), 1)
        self.assertEqual(b.job, "live")

    def test_a_module_that_cannot_be_imported_is_logged_once(self):
        gk, rpc, b, lt2 = self.world()
        with mock.patch.object(jobs.importlib, "import_module", side_effect=SyntaxError("bad file")):
            self.assertIsNone(jobs._opt("longtail.kohorta", self.log))
            self.assertIsNone(jobs._opt("longtail.kohorta", self.log))
        self.assertEqual(len(self.logs), 1)
        self.assertIn("longtail.kohorta not loaded", self.logs[0])

    def test_switched_off_the_module_is_not_called(self):
        gk, rpc, b, lt2 = self.world()
        m = self.cohort()
        paused.use({"collect": {"crash": True}})
        lt2.turn(NOW, 100)
        self.assertEqual(m.seen, [])
        self.assertEqual(lt2.backlog(NOW)[1], False)


class BackfillFlag(Lt2Base):
    def test_set_when_nothing_is_due_and_not_before(self):
        gk, rpc, b, lt2 = self.world()
        self.assertIsNone(lt2.flag(NOW))                             # the day-candle list does not exist yet
        self.assertEqual(lt2.backlog(NOW)[0], {"crash": 1, "life": None, "capture": 3, "creator": 4})
        lt2.turn(NOW, 100)
        self.assertEqual(lt2.backlog(NOW)[0], {"crash": 0, "life": 0, "capture": 0, "creator": 0})
        self.assertEqual(lt2.flag(NOW), "1")
        self.assertEqual(store.kv_get(self.con, jobs.LT2_FLAG), "1")
        self.assertEqual(len([x for x in self.logs if "backfill done" in x]), 1)
        lt2.flag(NOW + 3600)
        self.assertEqual(len(self.logs), 1)                          # said once

    def test_a_small_new_backlog_keeps_it_a_large_one_opens_it_again(self):
        gk, rpc, b, lt2 = self.world()
        lt2.turn(NOW, 100)
        lt2.flag(NOW)
        for i in range(3):
            add_pool(self.con, f"N{i}", NOW - 40 * DAY, NOW - 30 * DAY)
            self.con.execute("INSERT INTO early VALUES (?, 'minute', 300, 12.5, 2.0, 4.0, 0.05, 9000.0, 0.06)",
                             (f"N{i}",))
        self.assertEqual(lt2.flag(NOW), "1")
        with mock.patch.object(jobs, "LT2_DAILY", 2):
            self.assertEqual(lt2.flag(NOW), "0")
        self.assertTrue(any("open again" in x for x in self.logs))

    def test_the_cohort_step_keeps_it_open_until_it_is_done(self):
        gk, rpc, b, lt2 = self.world()
        m = self.cohort()
        lt2.turn(NOW, 100)
        self.assertNotEqual(lt2.flag(NOW), "1")
        m.done = lambda con: True
        self.assertEqual(lt2.flag(NOW), "1")
        m.done = lambda con: False                                   # e.g. a new sample day was added
        self.assertEqual(lt2.flag(NOW), "0")

    def test_a_job_that_is_off_is_not_waited_for(self):
        gk, rpc, b, lt2 = self.world()
        paused.use({"collect": {"capture": True}})
        lt2.turn(NOW, 100)
        self.assertEqual(lt2.backlog(NOW)[0], {"capture": 0})
        self.assertEqual(lt2.flag(NOW), "1")

    def test_with_every_job_off_the_flag_is_left_as_it_is(self):
        gk, rpc, b, lt2 = self.world()
        paused.use(ALL_OFF)
        self.assertIsNone(lt2.flag(NOW))                             # nothing is measured: nothing is "done"
        self.assertEqual((count(self.con, "kv", "key LIKE 'lt2:%'"), self.logs), (0, []))
        store.kv_set(self.con, jobs.LT2_FLAG, "0")                   # what an earlier run left stays
        self.assertEqual(lt2.flag(NOW + 3600), "0")
        self.assertEqual(self.logs, [])


class RealModules(unittest.TestCase):
    """The calls jobs.py makes into the other lanes' modules fit the real modules' signatures."""

    def test_cohort_and_lt2_take_the_calls_jobs_makes(self):
        import inspect
        from longtail import kohorta, lt2
        con, gk, log, now = object(), object(), print, 0
        inspect.signature(kohorta.ensure).bind(con)
        inspect.signature(kohorta.step).bind(con, gk, log, now, 5)
        inspect.signature(kohorta.done).bind(con)
        inspect.signature(lt2.write_cache).bind(con, now)

    def test_the_real_modules_are_found_by_the_loader(self):
        jobs._OPT.clear()
        self.addCleanup(jobs._OPT.clear)
        logs = []
        for name, attrs in (("longtail.kohorta", ("ensure", "step", "done")), ("longtail.lt2", ("write_cache",))):
            m = jobs._opt(name, logs.append)
            self.assertIsNotNone(m, name)
            for a in attrs:
                self.assertTrue(callable(getattr(m, a, None)), (name, a))
        self.assertEqual(logs, [])


class CacheHook(Lt2Base):
    def _module(self, fn):
        m = types.ModuleType("longtail.lt2")
        m.write_cache = fn
        sys.modules["longtail.lt2"] = m

    def test_off_by_default_even_when_the_module_is_there(self):
        gk, rpc, b, lt2 = self.world()
        seen = []
        self._module(lambda con, now: seen.append(now))
        self.assertFalse(lt2.cache(NOW))                             # this class runs with the lt2 switches only
        paused.use(None)                                             # the shipped file
        self.assertFalse(lt2.cache(NOW))
        self.assertEqual(seen, [])

    def test_on_it_calls_write_cache_and_survives_its_error(self):
        gk, rpc, b, lt2 = self.world()
        seen = []
        self._module(lambda con, now: seen.append(now))
        paused.use({**LT2_ON, "lt2_in_collector": True})
        self.assertTrue(lt2.cache(NOW))
        self.assertEqual(seen, [NOW])

        def boom(con, now):
            raise ValueError("cache broke")
        sys.modules["longtail.lt2"].write_cache = boom
        self.assertFalse(lt2.cache(NOW))
        self.assertFalse(lt2.cache(NOW))
        self.assertEqual(len(self.logs), 1)

    def test_on_without_the_module_nothing_happens(self):
        gk, rpc, b, lt2 = self.world()
        paused.use({**LT2_ON, "lt2_in_collector": True})
        self.assertFalse(lt2.cache(NOW))
        self.assertEqual(self.logs, [])


class Lt2Once(Lt2Base):
    def run_once(self, what, gk, rpc=None, **kw):
        with mock.patch.object(creators_mod, "rpc", return_value=rpc or FakeRpc()) as made:
            out = jobs.lt2_once(what, gk, log=self.log, con=self.con, now=NOW, **kw)
        return out, made

    def test_one_step_counted_like_in_the_loop(self):
        gk, rpc, b, lt2 = self.world()
        out, _ = self.run_once("crash", gk, limit=5)
        self.assertEqual(out, 1)
        self.assertEqual(self.ledger(), {"meta": 1, "crash": 1})     # the /key reading, then the step
        self.assertEqual(count(self.con, "crash"), 1)
        out, _ = self.run_once("capture", gk, limit=2)
        self.assertEqual((out, self.ledger()["capture"]), (2, 2))
        out, _ = self.run_once("life", gk)
        self.assertEqual((out, self.ledger()["life"]), (1, 1))

    def test_limit_zero_makes_no_coingecko_call(self):
        # review SEAM-E-C-1: --limit 0 is "no paid call", not the default batch
        gk, rpc, b, lt2 = self.world()
        before = gk.calls
        out, _ = self.run_once("crash", gk, limit=0)
        self.assertEqual(gk.calls - before, 1)                      # only the /key reading of the budget
        self.assertEqual(count(self.con, "crash"), 0)
        self.assertNotIn("crash", self.ledger())

    def test_capture_by_hand_just_before_a_whole_hour_says_why_nothing_ran(self):
        gk, rpc, b, lt2 = self.world()
        out = jobs.lt2_once("capture", gk, log=self.log, con=self.con, now=NOW + HOUR - 60)
        self.assertEqual((out, gk.asked("megafilter")), (0, []))
        self.assertTrue(any("after the whole hour" in x for x in self.logs), self.logs)
        self.logs.clear()
        out = jobs.lt2_once("capture", gk, log=self.log, con=self.con, now=NOW + HOUR)
        self.assertEqual(out, 4)
        self.assertFalse(any("after the whole hour" in x for x in self.logs), self.logs)

    def test_creators_uses_its_own_rpc_client(self):
        gk, rpc, b, lt2 = self.world()
        out, made = self.run_once("creators", gk, rpc=rpc)
        self.assertEqual((out, rpc.calls, made.call_count), (4, 1, 1))     # then the GT pass: 1 call a token
        self.assertEqual(count(self.con, "creators", "creator != ''"), 2)      # curve and gt of CT
        self.assertEqual(self.ledger(), {"meta": 1, "creator": 4})
        self.assertTrue(any("CoinGecko calls 4, Solana RPC calls 1" in x for x in self.logs), self.logs)

    def test_nothing_runs_at_the_stop(self):
        gk, rpc, b, lt2 = self.world()
        gk.key = {"current_total_monthly_calls": 498_500, "current_remaining_monthly_calls": jobs.RESERVE}
        out, _ = self.run_once("crash", gk)
        self.assertIsNone(out)
        self.assertEqual(gk.asked("/ohlcv/"), [])
        gk.key = {"current_total_monthly_calls": jobs.STOP_AT, "current_remaining_monthly_calls": 50_000}
        out, _ = self.run_once("life", gk)
        self.assertIsNone(out)
        self.assertEqual(gk.asked("/ohlcv/"), [])

    def test_steps_that_are_not_there_say_so(self):
        gk, rpc, b, lt2 = self.world()
        for what, part in (("cohort", "kohorta.py is not in this version"), ("nonsense", "unknown step")):
            out, _ = self.run_once(what, gk)
            self.assertIsNone(out, what)
            self.assertTrue(any(part in x for x in self.logs), (what, self.logs))
        self.assertEqual(gk.asked("/ohlcv/") + gk.asked("megafilter"), [])

    def test_a_switch_that_is_off_is_said_and_the_step_still_runs(self):
        gk, rpc, b, lt2 = self.world()
        paused.use(ALL_OFF)
        out, _ = self.run_once("crash", gk)
        self.assertEqual(out, 1)
        self.assertTrue(any("switch is off" in x for x in self.logs))

    def test_the_command_line_names_the_steps(self):
        import run_longtail
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["run_longtail.py", "lt2"]), contextlib.redirect_stdout(out):
            self.assertEqual(run_longtail.main(), 2)
        self.assertIn("life | crash | creators | capture | sellers | cohort", out.getvalue())
        seen = []
        with mock.patch.object(sys, "argv", ["run_longtail.py", "lt2", "crash", "--limit", "5"]), \
                mock.patch.object(jobs, "lt2_once", side_effect=lambda *a, **kw: seen.append((a[0], kw)) or 3), \
                mock.patch.object(run_longtail, "Gecko", return_value=Counter()), contextlib.redirect_stdout(out):
            self.assertEqual(run_longtail.main(), 0)
        self.assertEqual(seen, [("crash", {"limit": 5})])


class Stop(BaseException):
    pass


class LoopPass(Lt2Base):
    """One pass of the real loop with the lt2 jobs on."""

    def one_pass(self, gk, rpc, night=False):
        con = self.con
        # the pass runs at the real clock: without the wait before a whole hour (it has its own tests in Capture)
        with mock.patch("time.sleep", side_effect=Stop), mock.patch("os.nice", create=True), \
                mock.patch.object(capture, "EDGE_S", 0), \
                mock.patch.object(jobs, "night", return_value=night), \
                mock.patch.object(jobs.store, "connect", return_value=con), \
                mock.patch.object(creators_mod, "rpc", return_value=rpc), \
                mock.patch.dict(sys.modules, {"insajderi": None}), \
                mock.patch.object(jobs, "hist_done", return_value=True):
            with self.assertRaises(Stop):
                jobs.run(gk, None, log=self.log)

    def test_the_new_jobs_run_after_the_live_steps_and_the_loop_is_whole(self):
        gk, rpc, _b, _lt2 = self.world()
        self.one_pass(gk, rpc)
        self.assertEqual([x for x in self.logs if "error" in x and "insajderi" not in x], [], self.logs)
        led = self.ledger()
        self.assertEqual((led["capture"], led["life"], led["crash"]), (4, 1, 1))
        self.assertGreaterEqual(led["live"], 1)
        first_new = min(i for i, p in enumerate(gk.paths) if "ohlcv/day" in p or gk.kw[i].get("hmin") is not None)
        live = [i for i, p in enumerate(gk.paths) if p.startswith("megafilter") and gk.kw[i].get("hmin") is None]
        self.assertTrue(live and max(live) < first_new)              # live discovery was asked first
        self.assertTrue(any("lt2 " in x and "left now" in x for x in self.logs), self.logs)      # the pace line
        self.assertEqual(rpc.calls, 1)
        self.assertEqual(store.kv_get(self.con, f"idle:lt2:{time.strftime('%Y-%m-%d', time.gmtime())}"), "0")

    def test_a_broken_step_module_does_not_stop_the_pass(self):
        gk, rpc, _b, _lt2 = self.world()

        def boom(*a, **kw):
            raise sqlite3.OperationalError("disk I/O error")
        with mock.patch.object(life, "step", side_effect=boom), mock.patch.object(capture, "step", side_effect=boom):
            self.one_pass(gk, rpc)
        led = self.ledger()
        self.assertEqual(led.get("crash"), 1)
        self.assertGreaterEqual(led["live"], 1)
        self.assertEqual(len([x for x in self.logs if x.startswith("lt2 ") and "disk I/O" in x]), 2)
        self.assertEqual([x for x in self.logs if x.startswith("error:")], [])

    def test_with_every_switch_off_the_pass_asks_nothing_new(self):
        gk, rpc, _b, _lt2 = self.world()
        paused.use(ALL_OFF)
        self.one_pass(gk, rpc)
        led = self.ledger()
        self.assertEqual({j: n for j, n in led.items() if j in jobs.LT2_JOBS}, {})
        self.assertEqual(rpc.calls, 0)
        self.assertEqual(count(self.con, "kv", "key LIKE 'idle:lt2:%'"), 0)
        self.assertEqual(count(self.con, "kv", "key LIKE 'lt2:%'"), 0)             # no "backfill done" either
        self.assertEqual([x for x in self.logs if x.startswith("lt2")], [])
        self.assertEqual((count(self.con, "life"), count(self.con, "capture"), count(self.con, "creators")), (0, 0, 0))



# ---------- item 6: who sold right before a rug (the night pass) ------------------------------------------------------

from longtail import sellers  # noqa: E402

NIGHT10 = int(datetime(2026, 12, 10, 1, 30, tzinfo=timezone.utc).timestamp())     # 02:30 in Zagreb
T0 = NOW - 10 * DAY                                                                # creation of the fixture's pools


def sell(con, pool, w, minute, usd, side="sell", created=T0):
    """One stored trade of the first 30 minutes, `minute` minutes after the pool's creation."""
    ts = int(created + minute * 60)
    con.execute("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                (pool, f"tx:{pool}:{w}:{ts}:{side}:{usd}:{con.total_changes}", w, ts, side, usd, None, 1.0))


def snipe(con, pool, complete=1):
    con.execute("INSERT INTO snipers (pool, n_trades, complete) VALUES (?, 0, ?)", (pool, complete))


def flag(con, pool, rug, crash_min=None, n_min=300):
    con.execute("INSERT INTO crash (pool, read_ts, src, n_min, crash, crash_min) VALUES (?,?,?,?,?,?)",
                (pool, NOW, "live", n_min, rug if n_min else None, crash_min))


def graduation(con, pool, created=T0, rug=None, crash_min=None, complete=1, n_min=300, **kw):
    add_pool(con, pool, created, **kw)
    snipe(con, pool, complete)
    if rug is not None:
        flag(con, pool, rug, crash_min, n_min)


def table(con, name):
    return sorted(tuple(r) for r in con.execute(f"SELECT * FROM {name}"))


class SellersBase(Base):
    def stats(self, con):
        return {r["wallet"]: (r["pools_sold"], r["rugs_window"], r["usd_window"], r["first_ts"], r["last_ts"])
                for r in con.execute("SELECT * FROM seller_stats")}

    def cs(self, con, win=None):
        sql = "SELECT pool, wallet, win, usd, n, src FROM crash_sellers" + (" WHERE win = ?" if win else "")
        return sorted(tuple(r) for r in con.execute(sql, (win,) if win else ()))

    def run_pass(self, con, now=NIGHT10):
        logs = []
        sellers.run(con, now, logs.append)
        return logs


class SellersWindows(SellersBase):
    def test_the_window_is_the_five_minutes_before_the_crash_minute_and_that_minute(self):
        con = self.new_db()
        graduation(con, "R29", rug=1, crash_min=29)
        for w, minute in (("EARLY", 23.99), ("START", 24), ("MID", 27), ("LAST", 29.99), ("AFTER", 30)):
            sell(con, "R29", w, minute, 100)
        graduation(con, "R30", created=T0 + 3600, rug=1, crash_min=30)       # its window ends after the 30 minutes
        sell(con, "R30", "START", 26, 100, created=T0 + 3600)
        con.commit()
        self.run_pass(con)
        self.assertEqual(self.cs(con, "crash"), [("R29", "LAST", "crash", 100.0, 1, "early"),
                                                 ("R29", "MID", "crash", 100.0, 1, "early"),
                                                 ("R29", "START", "crash", 100.0, 1, "early")])
        st = self.stats(con)
        self.assertEqual(st["START"], (1, 1, 100.0, T0, T0))                # R30 is not observable: not counted
        self.assertEqual(st["EARLY"], (1, 0, 0.0, T0, T0))                  # sold in R29, not in its window
        self.assertEqual(st["AFTER"], (1, 0, 0.0, T0, T0))

    def test_top_ten_by_usd_with_at_least_fifty_dollars_and_a_sum_per_wallet(self):
        con = self.new_db()
        graduation(con, "R", rug=1, crash_min=12)
        for i in range(12):
            sell(con, "R", f"W{i:02d}", 10, 60 + i)
        sell(con, "R", "SPLIT", 8, 30)
        sell(con, "R", "SPLIT", 11, 30)                                      # two sells of 30: 60 in the window
        sell(con, "R", "DUST", 10, 49.99)
        sell(con, "R", "BUYER", 10, 5000, side="buy")                        # a buy is not a sale
        con.commit()
        self.run_pass(con)
        rows = self.cs(con, "crash")
        self.assertEqual(len(rows), sellers.TOP)
        self.assertEqual({r[1] for r in rows}, {f"W{i:02d}" for i in range(2, 12)})
        self.assertNotIn("DUST", self.stats(con))
        self.assertNotIn("BUYER", self.stats(con))
        self.assertEqual(self.stats(con)["SPLIT"], (1, 1, 60.0, T0, T0))     # in seller_stats, not in the top 10

    def test_the_creator_sells_of_the_first_30_minutes(self):
        con = self.new_db()
        dev, gt_dev = wallet("dev"), wallet("gt-dev")
        graduation(con, "R", rug=1, crash_min=40, token="TOKpump")          # a late rug: no window, but dev30 counts
        graduation(con, "N", created=T0 + 7200, rug=0, token="TOK2pump")
        con.executemany("INSERT INTO creators VALUES (?,?,?,?,?)",
                        [("TOKpump", "curve", dev, 0, NOW), ("TOK2pump", "gt", gt_dev, 0, NOW),
                         ("TOK2pump", "curve", "", 0, NOW)])
        sell(con, "R", dev, 1, 10)
        sell(con, "R", dev, 2, 15)
        sell(con, "R", dev, 31, 1000)                                        # after the 30 minutes
        sell(con, "N", gt_dev, 3, 7, created=T0 + 7200)
        sell(con, "N", dev, 3, 500, created=T0 + 7200)                       # the other token's creator
        con.commit()
        self.run_pass(con)
        self.assertEqual(self.cs(con, "dev30"), [("N", gt_dev, "dev30", 7.0, 1, "early"),
                                                 ("R", dev, "dev30", 25.0, 2, "early")])
        self.assertEqual(self.cs(con, "crash"), [])


class SellersStats(SellersBase):
    def test_only_tokens_with_an_observable_window_count(self):
        con = self.new_db()
        cases = (("A", dict(rug=0)), ("B", dict(rug=1, crash_min=10)), ("C", dict(rug=1, crash_min=40)),
                 ("D", dict()), ("E", dict(rug=1, crash_min=10, n_min=0)), ("F", dict(rug=0, complete=0)),
                 ("G", dict(rug=0, fdv0=900_000)))
        for i, (pool, kw) in enumerate(cases):
            graduation(con, pool, created=T0 + i * 3600, **kw)
            sell(con, pool, "W", 9, 100, created=T0 + i * 3600)
            sell(con, pool, "SMALL", 9, 30, created=T0 + i * 3600)
        con.commit()
        logs = self.run_pass(con)
        self.assertEqual(self.stats(con), {"W": (2, 1, 100.0, T0, T0 + 3600)})
        self.assertEqual(self.cs(con), [("B", "W", "crash", 100.0, 1, "early")])
        last = sellers.last(con)
        self.assertEqual((last["pools"], last["observable"], last["rugs"], last["wallets"]), (5, 2, 1, 1))
        self.assertEqual(len(logs), 1)
        self.assertIn("2 of them with an observable window (1 rugs)", logs[0])

    def test_the_same_data_gives_the_same_rows(self):
        con = self.new_db()
        graduation(con, "A", rug=0)
        graduation(con, "B", created=T0 + 3600, rug=1, crash_min=5)
        for pool, c in (("A", T0), ("B", T0 + 3600)):
            for i in range(5):
                sell(con, pool, f"W{i}", i + 1, 50 + 10 * i, created=c)
        con.commit()
        self.run_pass(con)
        first = (table(con, "seller_stats"), table(con, "crash_sellers"))
        self.run_pass(con)
        self.assertEqual((table(con, "seller_stats"), table(con, "crash_sellers")), first)
        self.assertEqual(self.stats(con)["W4"], (2, 1, 90.0, T0, T0 + 3600))

    def test_once_a_night_and_only_when_something_changed(self):
        con = self.new_db()
        graduation(con, "A", rug=0)
        sell(con, "A", "W", 3, 100)
        con.commit()
        self.assertTrue(sellers.due(con, NIGHT10))
        self.run_pass(con)
        self.assertFalse(sellers.due(con, NIGHT10 + 3600))                   # done tonight
        self.assertFalse(sellers.due(con, NIGHT10 + DAY))                    # the next night: nothing new
        graduation(con, "B", created=T0 + 3600, rug=1, crash_min=3)          # a pool got its rug flag
        sell(con, "B", "W", 2, 80, created=T0 + 3600)
        con.commit()
        self.assertFalse(sellers.due(con, NIGHT10 + 3600))                   # still the same night
        self.assertTrue(sellers.due(con, NIGHT10 + DAY))
        self.run_pass(con, NIGHT10 + DAY)
        self.assertEqual(self.stats(con)["W"], (2, 1, 80.0, T0, T0 + 3600))

    def test_slices_out_of_order_rows_and_small_chunks_give_the_same_result(self):
        def build():
            con = self.new_db()
            graduation(con, "A", rug=1, crash_min=8)
            graduation(con, "B", created=T0 + 3600, rug=0)
            for i in range(30):                                              # A, B, A, B ...: written out of order
                pool, c = (("A", T0), ("B", T0 + 3600))[i % 2]
                sell(con, pool, f"W{i % 7}", 3 + i % 10, 20 + i, created=c)
                sell(con, pool, f"W{i % 7}", 1, 5, side="buy", created=c)
            con.commit()
            return con
        one = build()
        self.run_pass(one)
        sliced = build()
        with mock.patch.object(sellers, "RANGE_ROWS", 3), mock.patch.object(sellers, "SCAN_ROWS", 4), \
                mock.patch.object(sellers, "WRITE_ROWS", 1):
            p = sellers.Pass(sliced, NIGHT10, lambda *_: None)
            steps = 0
            while not p.step(0):
                steps += 1
        self.assertGreater(steps, 20)
        self.assertEqual(table(sliced, "seller_stats"), table(one, "seller_stats"))
        self.assertEqual(table(sliced, "crash_sellers"), table(one, "crash_sellers"))
        self.assertTrue(table(one, "seller_stats"))

    def test_no_lock_is_held_between_two_slices_and_no_index_is_added(self):
        con = self.new_db()
        path = con.execute("PRAGMA database_list").fetchone()[2]
        graduation(con, "A", rug=0)
        for i in range(20):
            sell(con, "A", f"W{i}", 2, 100)
        con.commit()
        before = table(con, "sqlite_master")
        other = sqlite3.connect(path, timeout=0)
        self.addCleanup(other.close)
        with mock.patch.object(sellers, "RANGE_ROWS", 2), mock.patch.object(sellers, "SCAN_ROWS", 2), \
                mock.patch.object(sellers, "WRITE_ROWS", 2):
            p = sellers.Pass(con, NIGHT10, lambda *_: None)
            done, n = False, 0
            while not done:
                done = p.step(0)
                other.execute("INSERT OR REPLACE INTO kv VALUES ('probe', ?)", (str(n),))   # the collector commits
                other.commit()
                n += 1
        self.assertGreater(n, 10)
        self.assertEqual([r for r in table(con, "sqlite_master") if r[0] == "index"],
                         [r for r in before if r[0] == "index"])
        self.assertEqual(len(self.stats(con)), 20)

    def test_an_empty_or_old_database(self):
        con = self.new_db()
        self.run_pass(con)
        self.assertEqual((count(con, "seller_stats"), count(con, "crash_sellers")), (0, 0))
        self.assertEqual(sellers.last(con)["pools"], 0)
        self.assertFalse(sellers.due(con, NIGHT10 + 60))


class SellersWalletCheck(SellersBase):
    def test_wallets_that_sold_before_two_rugs_get_the_wallet_check(self):
        con = self.new_db()
        two, one = wallet("two"), wallet("one")
        for i in range(3):
            c = T0 + i * 3600
            graduation(con, f"R{i}", created=c, rug=1, crash_min=6)
            sell(con, f"R{i}", two if i < 2 else one, 4, 100, created=c)
        con.commit()
        self.run_pass(con)
        self.assertEqual(creators.kind_due(con, NOW), [two])
        rpc = FakeRpc({two: {"data": b"", "owner": SYSTEM, "executable": False}})
        creators.kind_pass(con, rpc, creators.kind_due(con, NOW), NOW)
        self.assertEqual(con.execute("SELECT owner FROM wallet_kind WHERE wallet=?", (two,)).fetchone()[0], SYSTEM)
        self.assertEqual(creators.kind_due(con, NOW), [])


class SellersInTheLoop(Lt2Base):
    def setUp(self):
        super().setUp()
        graduation(self.con, "RS", rug=1, crash_min=6)
        sell(self.con, "RS", "W", 4, 100)
        self.con.commit()

    def lt2(self):
        gk = API()
        b = jobs.Budget(self.con, gk)
        b.job = "live"
        lt2 = jobs.Lt2(self.con, gk, b, self.log)
        self.addCleanup(lambda: lt2.sell and lt2.sell.close())               # a pass a test leaves unfinished
        return gk, b, lt2

    def test_only_at_night_and_only_with_its_switch(self):
        gk, b, lt2 = self.lt2()
        with mock.patch.object(jobs, "night", return_value=False):
            self.assertFalse(lt2.sellers(NIGHT10))
        paused.use({"collect": {**LT2_ON["collect"], "sellers": False}})
        with mock.patch.object(jobs, "night", return_value=True):
            self.assertFalse(lt2.sellers(NIGHT10))
        self.assertEqual(count(self.con, "seller_stats"), 0)
        paused.use({"collect": {"sellers": True}})
        with mock.patch.object(jobs, "night", return_value=True):
            n = 0
            while lt2.sellers(NIGHT10 + n):
                n += 1
            self.assertGreater(n, 1)
            self.assertEqual(count(self.con, "seller_stats"), 1)
            self.assertFalse(lt2.sellers(NIGHT10 + n + 1))                   # done tonight: it waits
            lt2.wait = {}
            self.assertFalse(lt2.sellers(NIGHT10 + 3600))                    # and nothing is due
        self.assertEqual((gk.calls, b.job, b.deny), (0, "live", False))
        self.assertEqual(count(self.con, "calls"), 0)
        self.assertEqual(len([x for x in self.logs if x.startswith("sellers:")]), 1)

    def test_no_coingecko_call_can_be_made_in_the_pass(self):
        gk, b, lt2 = self.lt2()
        paused.use({"collect": {"sellers": True}})

        def greedy(*a, **kw):
            gk.get("/networks/solana/pools/RS/trades")
            return True
        with mock.patch.object(jobs, "night", return_value=True), mock.patch.object(sellers.Pass, "step", greedy):
            self.assertFalse(lt2.sellers(NIGHT10))
        self.assertEqual(count(self.con, "calls"), 0)                        # refused before it was counted
        self.assertTrue(any("lt2 sellers:" in x and "no call allowance" in x for x in self.logs), self.logs)
        self.assertIsNone(lt2.sell)
        self.assertEqual(b.deny, False)

    def test_a_failing_pass_is_dropped_logged_once_and_waits(self):
        gk, b, lt2 = self.lt2()
        paused.use({"collect": {"sellers": True}})
        with mock.patch.object(jobs, "night", return_value=True), \
                mock.patch.object(sellers.Pass, "_scan", side_effect=sqlite3.OperationalError("disk I/O error")):
            for i in range(5):
                lt2.sellers(NIGHT10 + i)
            self.assertIsNone(lt2.sell)
            self.assertEqual(len([x for x in self.logs if "disk I/O" in x]), 1)
            lt2.sellers(NIGHT10 + jobs.LT2_COOL_S + 10)
            self.assertEqual(len([x for x in self.logs if "disk I/O" in x]), 1)
        self.assertEqual(count(self.con, "seller_stats"), 0)

    def test_a_pass_the_night_window_cuts_is_dropped(self):
        gk, b, lt2 = self.lt2()
        paused.use({"collect": {"sellers": True}})
        with mock.patch.object(jobs, "night", return_value=True):
            lt2.sellers(NIGHT10)
            lt2.sellers(NIGHT10 + 1)
        self.assertIsNotNone(lt2.sell)
        with mock.patch.object(jobs, "night", return_value=False):
            self.assertFalse(lt2.sellers(NIGHT10 + 5 * 3600))
        self.assertIsNone(lt2.sell)
        self.assertTrue(any("starts again next night" in x for x in self.logs), self.logs)
        self.assertEqual(count(self.con, "seller_stats"), 0)

    def test_by_hand_the_whole_pass_runs_with_no_call(self):
        gk = API()
        with mock.patch.object(jobs, "night", return_value=False):
            out = jobs.lt2_once("sellers", gk, log=self.log, con=self.con, now=NOW)
        self.assertEqual((out, gk.calls, count(self.con, "calls")), (0, 0, 0))
        self.assertEqual(count(self.con, "seller_stats"), 1)
        self.assertTrue(any("outside 01-06 CET" in x for x in self.logs), self.logs)
        self.assertTrue(any("CoinGecko calls 0" in x for x in self.logs), self.logs)


class SellersLoopPass(LoopPass):
    def test_at_night_the_loop_works_on_the_pass_and_the_jobs_go_on(self):
        gk, rpc, _b, _lt2 = self.world()
        graduation(self.con, "RS", rug=1, crash_min=6)
        sell(self.con, "RS", "W", 4, 100)
        self.con.commit()
        with mock.patch.object(sellers, "SLICE_S", 60):
            self.one_pass(gk, rpc, night=True)
        self.assertEqual([x for x in self.logs if "error" in x and "insajderi" not in x], [], self.logs)
        led = self.ledger()
        self.assertEqual((led["capture"], led["life"], led["crash"]), (4, 1, 1))
        self.assertNotIn("sellers", led)
        lt2_pass = [x for x in self.logs if x.startswith("sellers:")]
        self.assertEqual(lt2_pass, [])                                       # one slice only: the plan
        self.assertEqual(count(self.con, "seller_stats"), 0)



# ---------- item 4c: the GT creator pass ------------------------------------------------------------------------------

import urllib.error  # noqa: E402


def off_curve(seed):
    """A base58 address that is not on the ed25519 curve (a program-derived account)."""
    i = 0
    while True:
        b = hashlib.sha256(f"pda{seed}:{i}".encode()).digest()
        if not pumpcurve.on_curve(b):
            return pumpcurve.b58encode(b)
        i += 1


def info(dev, **more):
    return {"data": {"id": "solana_x", "type": "token", "attributes": {"developer_address": dev, **more}}}


class GtInfo(unittest.TestCase):
    def test_token_info_reads_the_attributes(self):
        gk = API(info={"T": info("D", name="x")})
        self.assertEqual(gk.token_info("T"), {"developer_address": "D", "name": "x"})
        self.assertEqual(gk.paths, ["/networks/solana/tokens/T/info"])
        self.assertIsNone(gk.token_info("U"))                        # 404: the client answers {"data": []}
        gk.info["V"] = {"data": {"id": "solana_V"}}
        self.assertEqual(gk.token_info("V"), {})                     # a data object without attributes
        gk.info["W"] = {"data": {"attributes": {"name": "w"}}}
        self.assertNotIn("developer_address", gk.token_info("W"))
        self.assertEqual(gk.calls, 4)


class GtPass(Base):
    def setUp(self):
        super().setUp()
        creators._GT_FAILS.clear()
        self.addCleanup(creators._GT_FAILS.clear)
        self.con, self.logs = self.new_db(), []

    def grad(self, pool, age_h, lp="pump.fun", token=None, curve=None, **kw):
        """A graduation age_h hours old; curve: (creator, pda) of its 'curve' row, or None for no row."""
        token = token or mint(pool)
        add_pool(self.con, pool, NOW - age_h * HOUR, lp=lp, token=token, **kw)
        if curve is not None:
            self.con.execute("INSERT INTO creators VALUES (?, 'curve', ?, ?, ?)", (token, curve[0], curve[1], NOW))
        self.con.commit()
        return token

    def step(self, gk, max_calls=40, now=NOW):
        return creators.gt_step(self.con, gk, now, max_calls, log=self.logs.append)

    def gt(self):
        return {r[0]: (r[1], r[2]) for r in self.con.execute("SELECT token, creator, pda FROM creators WHERE src='gt'")}

    def test_the_order_curve_without_a_person_then_letsbonk_then_bags_then_the_rest(self):
        t = {
            "rest_new": self.grad("R1", 1, curve=(wallet("r1"), 0)),
            "rest_old": self.grad("R2", 50),                                   # no curve row yet
            "pda_old": self.grad("P1", 40, curve=(off_curve("p1"), 1)),
            "nosuffix": self.grad("P2", 30, token=wallet("nosuffix")),         # pump.fun without the suffix
            "empty_new": self.grad("P3", 3, curve=("", 0)),
            "bonk_old": self.grad("B1", 20, lp="letsbonk", dex="raydium", token=wallet("b1") + "bonk"),
            "bonk_new": self.grad("B2", 2, lp="letsbonk", dex="raydium", token=wallet("b2") + "bonk"),
            "bags": self.grad("G1", 60, lp="bags", dex="meteora-damm-v2", token=wallet("g1") + "BAGS"),
        }
        self.grad("X1", 5, lp=None)                                            # not a launchpad graduation
        self.grad("Y1", 5, fdv0=600_000)                                       # above the graduation range
        self.grad("Z1", 0.1)                                                   # 6 minutes old: not yet
        order = ["empty_new", "nosuffix", "pda_old", "bonk_new", "bonk_old", "bags", "rest_new", "rest_old"]
        self.assertEqual(creators.gt_due(self.con, NOW, 100), [t[k] for k in order])
        gk = API()
        r = self.step(gk, max_calls=3)
        self.assertEqual(r, {"calls": 3, "more": True, "stopped": False})
        self.assertEqual(gk.paths, [f"/networks/solana/tokens/{t[k]}/info" for k in order[:3]])
        r = self.step(gk)
        self.assertEqual((r["calls"], r["more"], gk.calls), (5, False, 8))
        self.assertEqual([p.split("/")[4] for p in gk.paths], [t[k] for k in order])
        self.assertEqual(self.step(gk)["calls"], 0)                            # every token has its row
        self.assertEqual(self.step(gk, now=NOW + HOUR)["calls"], 1)            # Z1 is old enough now

    def test_rows_address_pda_null_and_unknown(self):
        a = self.grad("A", 5)
        b = self.grad("B", 4)
        c = self.grad("C", 3)
        d = self.grad("D", 2)
        e = self.grad("E", 1)
        gk = API(info={a: info(wallet("dev")), b: info(off_curve("fee")), c: info(None), e: info("not an address")})
        r = self.step(gk)                                                     # d: 404
        self.assertEqual(r, {"calls": 5, "more": False, "stopped": False})
        self.assertEqual(self.gt(), {a: (wallet("dev"), 0), b: (off_curve("fee"), 1), c: ("", 0), d: ("", 0),
                                     e: ("", 0)})
        self.assertEqual(self.logs, [])
        self.assertEqual(creators.preferred(self.con), {a: wallet("dev"), b: off_curve("fee")})

    def test_an_answer_without_the_field_stops_the_pass_for_good(self):
        a, b, c = self.grad("A", 3), self.grad("B", 2), self.grad("C", 1)
        gk = API(info={c: info(wallet("c")), b: {"data": {"attributes": {"name": "b"}}}, a: info(wallet("a"))})
        r = self.step(gk)
        self.assertEqual(r, {"calls": 2, "more": False, "stopped": True})
        self.assertEqual(self.gt(), {c: (wallet("c"), 0)})                    # the answer before it is kept
        self.assertTrue(creators.gt_stopped(self.con))
        self.assertTrue(store.kv_get(self.con, creators.GT_STOP_KEY).endswith(b))
        self.assertEqual(len(self.logs), 1)
        self.assertIn("no developer_address", self.logs[0])
        self.assertEqual((self.step(gk), gk.calls), ({"calls": 0, "more": False, "stopped": True}, 2))
        self.assertEqual(creators.gt_pending(self.con, NOW), 0)               # it no longer holds the backfill
        self.assertEqual(len(self.logs), 1)
        store.kv_set(self.con, creators.GT_STOP_KEY, "0")                     # switched back on by hand
        self.assertEqual(creators.gt_pending(self.con, NOW), 2)

    def test_failures_keep_what_was_read_and_no_token_is_asked_forever(self):
        a, b, c = self.grad("A", 3), self.grad("B", 2), self.grad("C", 1)
        gk = API(info={c: info(wallet("c")), b: RuntimeError("CoinGecko unreachable")})
        with self.assertRaises(RuntimeError):
            self.step(gk)
        self.assertEqual(self.gt(), {c: (wallet("c"), 0)})                    # c was read before b failed
        gk.info[a] = ValueError("not JSON")
        with self.assertRaises(ValueError):                                   # b waits, so a is asked now
            self.step(gk)
        self.assertEqual(len(gk.asked(b)), 1)
        self.assertEqual(creators.gt_due(self.con, NOW), [])                 # both wait; the pass has nothing now
        gk.info[b] = urllib.error.HTTPError("u", 400, "bad", {}, None)       # CoinGecko does not take the address
        wait = creators.GT_WAIT_S
        with self.assertRaises(ValueError):
            self.step(gk, now=NOW + wait + 1)                                 # b (newer): ''; a fails a second time
        self.assertEqual(self.gt()[b], ("", 0))
        self.assertNotIn(a, self.gt())
        r = self.step(gk, now=NOW + 2 * wait + 2)                             # the third failure: creator ''
        self.assertEqual((r["more"], self.gt()[a]), (False, ("", 0)))
        self.assertEqual(creators.gt_pending(self.con, NOW + 3 * wait), 0)
        d = self.grad("D", 0.5, token=c[:-5] + "Dpump")
        gk.info[d] = urllib.error.HTTPError("u", 401, "key", {}, None)       # the key, not the token
        with self.assertRaises(urllib.error.HTTPError):
            self.step(gk)
        self.assertEqual(creators.gt_due(self.con, NOW), [d])                 # not held back: asked again next time

    def test_one_token_that_keeps_failing_does_not_hold_up_the_others(self):
        x, y, z = self.grad("X", 1), self.grad("Y", 2), self.grad("Z", 3)     # x is the newest: asked first
        gk = API(info={x: RuntimeError("CoinGecko unreachable"), y: info(wallet("y")), z: info(wallet("z"))})
        with self.assertRaises(RuntimeError):
            self.step(gk)
        r = self.step(gk, now=NOW + jobs.LT2_COOL_S)                          # the loop comes back after its wait
        self.assertEqual((r["calls"], r["more"]), (2, False))
        self.assertEqual(sorted(self.gt()), sorted([y, z]))
        self.assertEqual(creators.gt_pending(self.con, NOW + jobs.LT2_COOL_S), 1)   # x still holds the backfill

    def test_a_retried_call_counts_against_the_step(self):
        for i in range(5):
            self.grad(f"T{i}", i + 1)
        sent = []

        class Answer(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout=30):
            sent.append(req.full_url)
            if len(sent) % 2:                                                 # every token: one 429, then the answer
                raise urllib.error.HTTPError(req.full_url, 429, "slow down", {}, io.BytesIO())
            return Answer(json.dumps(info(None)).encode())
        gk = G.Gecko(key="test", opener=opener, min_gap=0)
        with mock.patch.object(G.time, "sleep"):
            r = self.step(gk, max_calls=4)
        self.assertEqual((r["calls"], len(sent), gk.calls, len(self.gt())), (4, 4, 4, 2))

    def test_a_refused_call_writes_nothing(self):
        a = self.grad("A", 3)
        gk = API(info={a: info(wallet("a"))})
        b = jobs.Budget(self.con, gk)
        b.deny, b.job = True, "creator"
        with self.assertRaises(RuntimeError):
            self.step(gk)
        self.assertEqual((self.gt(), count(self.con, "calls")), ({}, 0))

    def test_pending_counts_tokens_older_than_an_hour(self):
        self.grad("A", 3)
        self.grad("B", 0.5)
        self.grad("C", 0.1)
        self.assertEqual(creators.gt_pending(self.con, NOW), 1)
        self.assertEqual(len(creators.gt_due(self.con, NOW)), 2)

    def test_new_gt_creators_with_two_graduations_get_the_wallet_check(self):
        dev = wallet("serial")
        a = self.grad("A", 3, token=wallet("a1") + "bonk", lp="letsbonk", dex="raydium")
        b = self.grad("B", 2, token=wallet("b1") + "bonk", lp="letsbonk", dex="raydium")
        self.assertEqual(creators.kind_due(self.con, NOW), [])
        self.step(API(info={a: info(dev), b: info(dev)}))
        self.assertEqual(creators.kind_due(self.con, NOW), [dev])


class GtInTheLoop(Lt2Base):
    def test_the_gt_pass_has_its_own_wait_and_the_creator_switch(self):
        gk, rpc, b, lt2 = self.world()
        paused.use({"collect": {"creator": True}})
        self.assertTrue(lt2.turn(NOW, 100))
        self.assertEqual((self.ledger(), rpc.calls), ({"creator": 4}, 1))
        self.assertGreaterEqual(lt2.wait["creator_gt"], NOW + 600)            # nothing left: asked again later
        paused.use({"collect": {"crash": True}})
        with mock.patch.object(creators_mod, "gt_step", side_effect=AssertionError("must not run")):
            lt2.turn(NOW + DAY, 100)                                          # switched off with "creator"

    def test_a_failing_gt_pass_waits_and_the_rpc_pass_goes_on(self):
        gk, rpc, b, lt2 = self.world(fail=["/info"])
        lt2.turn(NOW, 100)
        self.assertEqual(self.ledger()["creator"], 1)
        self.assertEqual(len([x for x in self.logs if x.startswith("lt2 creator_gt:")]), 1)
        self.assertEqual(lt2.wait["creator_gt"], NOW + jobs.LT2_COOL_S)
        self.assertEqual((rpc.calls, count(self.con, "creators", "src='curve'")), (1, 4))   # the RPC pass ran
        self.assertEqual(b.job, "live")

    def test_by_hand_a_stopped_pass_says_so(self):
        gk, rpc, b, lt2 = self.world()
        store.kv_set(self.con, creators.GT_STOP_KEY, "1 x")
        with mock.patch.object(creators_mod, "rpc", return_value=rpc):
            out = jobs.lt2_once("creators", gk, log=self.log, con=self.con, now=NOW)
        self.assertEqual((out, self.ledger()), (0, {"meta": 1}))
        self.assertTrue(any("GT pass is stopped" in x for x in self.logs), self.logs)


if __name__ == "__main__":
    unittest.main()
