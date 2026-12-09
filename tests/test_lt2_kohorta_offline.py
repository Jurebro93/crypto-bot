"""8.12.2026 (owner: "gdje je nakon 30 dana, nakon 60 dana ... gdje je više podataka"), without network: the on-chain
list of pump.fun migrations (longtail/kohorta.py). A made-up chain (signatures of the migration account, their
transactions, pool accounts) answers the node requests; a made-up CoinGecko answers the candle reads. Checked here:
the node URL is never the money node, signatures are counted per UTC day and only successful ones, a day is written
only when its start is passed, a break is resumed from kv, a migration is told apart from everything else, a sample
day is published only when every check passes, pools we never found enter the store with the true first-seen time,
CoinGecko calls stay inside the step's share, and nothing in the module can remove or rewrite collected data."""
import base64
import calendar
import contextlib
import hashlib
import io
import os
import sqlite3
import tempfile
import time
import unittest
import unittest.mock as mock

from longtail import collect, kohorta as K, pumpcurve as PC, solana, store
from longtail.check import PUMPSWAP_PROGRAM

SYSTEM = "11111111111111111111111111111111"
H = 3600


def ts(day, hh=0, mm=0, ss=0):
    return calendar.timegm(time.strptime(day, "%Y-%m-%d")) + hh * H + mm * 60 + ss


def b58(name):
    return PC.b58encode(hashlib.sha256(name.encode()).digest())


def account(mint, owner=PUMPSWAP_PROGRAM):
    raw = b"\0" * 43 + PC.b58decode(mint) + PC.b58decode(collect.WSOL)
    return {"owner": owner, "executable": False, "data": [base64.b64encode(raw).decode(), "base64"]}


def bal(mint, owner, amount):
    return {"mint": mint, "owner": owner, "uiTokenAmount": {"amount": str(amount)}}


def tx(when, pool, mint, err=None, pump=True, swap=True, held=False, loaded=False, only_wsol=False):
    keys = ["sender" + pool[:4], K.ANCHOR, pool]
    progs = ([PC.PUMP_PROGRAM] if pump else []) + ([PUMPSWAP_PROGRAM] if swap else [])
    pre = [bal(mint, "curve" + mint[:4], 200)] + ([bal(mint, pool, 200)] if held else [])
    post = [bal(mint, "curve" + mint[:4], 0), bal(mint, pool, 200), bal(collect.WSOL, pool, 70)]
    if only_wsol:
        pre, post = [], [bal(collect.WSOL, pool, 70)]
    return {"blockTime": when, "version": 1,
            "meta": {"err": err, "preTokenBalances": pre, "postTokenBalances": post,
                     "loadedAddresses": {"writable": [], "readonly": progs if loaded else []}},
            "transaction": {"message": {"accountKeys": keys + ([] if loaded else progs)}}}


class World:
    """The node without network: .call(method, params) like longtail.solana.Rpc, every request recorded."""

    def __init__(self):
        self.sigs, self.txs, self.acc, self.lp, self.lp_sigs = [], {}, {}, {}, {}
        self.calls, self.log, self.silent, self.boom = 0, [], None, None

    def ev(self, when, kind="repeat", name=None, mint=None):
        sig = "S%05d" % len(self.sigs)
        name = name or sig
        pool, token = b58("pool:" + name), b58("mint:" + (mint or name))
        err = {"InstructionError": [4, {"Custom": 6040}]} if kind == "failed" else None
        self.sigs.append({"signature": sig, "blockTime": when, "err": err})
        self.txs[sig] = tx(when, pool, token, err=err, pump=kind != "nopump", held=kind == "repeat",
                           loaded=kind == "loaded", only_wsol=kind == "wsol")
        if kind in ("migr", "second", "loaded"):
            self.acc[pool] = account(token)
        elif kind == "badowner":
            self.acc[pool] = account(token, owner=SYSTEM)
        elif kind == "badmint":
            self.acc[pool] = account(b58("mint:someone else"))
        return pool, token, sig

    def other_pool(self, name, when, pump):
        """A pool of ours that the anchor's list does not have, with a creation transaction of its own."""
        pool, token = b58("pool:" + name), b58("mint:" + name)
        lp, sig = b58("lp:" + name), "C" + name
        self.lp[pool], self.lp_sigs[lp] = lp, [{"signature": "later" + name}, {"signature": sig}]
        self.txs[sig] = tx(when, pool, token, pump=pump)
        return pool, token

    def order(self):
        return sorted(self.sigs, key=lambda s: (-s["blockTime"], s["signature"]))

    def call(self, method, params):
        self.calls += 1
        self.log.append((method, params))
        if self.boom and self.boom(self):
            raise RuntimeError("node broke")
        if self.silent and self.silent(method, params):
            return None
        if method == "getSignaturesForAddress":
            addr, opts = params
            rows = self.order() if addr == K.ANCHOR else list(self.lp_sigs.get(addr, []))
            names = [r["signature"] for r in rows]
            if opts.get("before"):
                rows = rows[names.index(opts["before"]) + 1:]
            if opts.get("until") and opts["until"] in [r["signature"] for r in rows]:
                rows = rows[:[r["signature"] for r in rows].index(opts["until"])]
            return rows[:opts["limit"]]
        if method == "getTransaction":
            return self.txs.get(params[0])
        if method == "getMultipleAccounts":
            return {"value": [self.acc.get(p) for p in params[0]]}
        if method == "getAccountInfo":
            lp = self.lp.get(params[0])
            return {"value": {"data": [base64.b64encode(PC.b58decode(lp)).decode(), "base64"]} if lp else None}
        return None

    def count(self, method):
        return sum(1 for m, _ in self.log if m == method)


class Gk:
    """CoinGecko without network; counts like the real client (calls, on_call)."""
    pro = True

    def __init__(self):
        self.calls, self.paths, self.on_call, self.empty, self.names = 0, [], None, set(), {}

    def get(self, path, **params):
        self.calls += 1
        self.paths.append(path)
        if self.on_call:
            self.on_call(path)
        if "/pools/multi/" in path:
            return {"data": [{"attributes": {"address": p, "name": self.names.get(p, "TOK / SOL")},
                              "relationships": {}} for p in path.rsplit("/", 1)[1].split(",")]}
        pool = path.split("/")[-3]
        if pool in self.empty:
            return {"data": {"attributes": {"ohlcv_list": []}}}
        t0 = (params.get("before_timestamp") or 0) - (collect.HORIZON_H + 2) * H
        return {"data": {"attributes": {"ohlcv_list": [[t0 + H, 3e-5, 4e-5, 2e-5, 3e-5, 900.0],
                                                       [t0 + 2 * H, 3e-5, 3e-5, 1e-5, 1e-5, 100.0]]}}}

    def pools(self, addresses):
        out = []
        for i in range(0, len(addresses), 30):
            out += self.get("/networks/solana/pools/multi/" + ",".join(addresses[i:i + 30])).get("data") or []
        return out


class Deep:
    """Stands in for longtail.deep: one CoinGecko call per pool and an `early` row."""

    def __init__(self, with_src):
        self.seen = []
        if with_src:
            self.early = lambda con, gk, pool, dead_x=0.10, src="live", write_early=True: self._do(con, gk, pool, src)
        else:
            self.early = lambda con, gk, pool, dead_x=0.10: self._do(con, gk, pool, None)

    def _do(self, con, gk, pool, src):
        gk.get(f"/networks/solana/pools/{pool}/ohlcv/minute")
        self.seen.append((pool, src))
        con.execute("INSERT OR REPLACE INTO early (pool, src, n_min) VALUES (?, 'minute', 1)", (pool,))


NOW = ts("2026-12-08", 12)
DAYS = ("2026-12-01", "2026-12-03", "2026-12-05")


def tail_page(method, params):
    """The forward read's first request: the newest signatures."""
    return method == "getSignaturesForAddress" and params[1] == {"limit": K.TAIL_PAGE}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.con = store.connect(os.path.join(self.tmp.name, "survival.db"))
        self.addCleanup(self.con.close)
        K.ensure(self.con)
        self.w, self.gk, self.logs = World(), Gk(), []
        for name, value in (("rpc", lambda: self.w), ("SAMPLE_DAYS", DAYS), ("SIGS_FROM", "2026-11-28"),
                            ("_clock", lambda: 0.0)):       # a slow machine must not end a step early
            p = mock.patch.object(K, name, value)
            p.start()
            self.addCleanup(p.stop)

    def patch(self, **kw):
        for name, value in kw.items():
            p = mock.patch.object(K, name, value)
            p.start()
            self.addCleanup(p.stop)

    def step(self, now=NOW, max_calls=0):
        return K.step(self.con, self.gk, self.logs.append, now, max_calls)

    def kv(self, key):
        return K._kv(self.con, key)

    def rested(self, now):
        """The next moment a step may ask the node again: after the pause of the forward read and of the history."""
        return max(now + 1, int(self.kv("rpc_wait") or 0), int(self.kv("hist_wait") or 0))

    def counts(self, src):
        return {r[0]: r[1] for r in self.con.execute("SELECT day, n FROM capture_days WHERE src = ?", (src,))}

    def ours(self, pool, token, created, seen_after=60, name="OURS / SOL"):
        self.con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, "
                         "launchpad) VALUES (?,?,?,'pumpswap',?,?,?,?,'pump.fun')",
                         (pool, token, name, created, created + seen_after, 4e-5, 40_000.0))
        self.con.commit()

    def history(self):
        """26 Nov - 8 Dec noon: three successful and one failed anchor transaction a day; the sample days hold more."""
        truth = {}
        for d in range(26, 31):
            day = f"2026-11-{d:02d}"
            for hh in (2, 9, 16):
                self.w.ev(ts(day, hh))
            self.w.ev(ts(day, 20), "failed")
            truth[day] = 3
        for d in range(1, 9):
            day = f"2026-12-{d:02d}"
            hours = (2, 9) if d == 8 else (2, 9, 16)
            for hh in hours:
                self.w.ev(ts(day, hh, 30))
            self.w.ev(ts(day, 11 if d == 8 else 20), "failed")
            truth[day] = len(hours)
        return truth

    def sample_days(self):
        """The three sample days: 1 Dec has every kind of look-alike, 3 Dec two migrations, 5 Dec four."""
        w, out = self.w, {}
        d = DAYS[0]
        out["A1"] = w.ev(ts(d, 1), "migr", "A1")
        out["A2"] = w.ev(ts(d, 3), "migr", "A2")
        out["A3"] = w.ev(ts(d, 5), "loaded", "A3")           # programs come from a lookup table
        w.ev(ts(d, 5, 1), "repeat", "A3")                    # a second call for a token that already migrated
        w.ev(ts(d, 6), "failed", "A4")
        w.ev(ts(d, 7), "nopump", "A5")
        w.ev(ts(d, 8), "wsol", "A6")
        w.ev(ts(d, 10), "badowner", "A7")
        w.ev(ts(d, 11), "badmint", "A8")
        out["dup"] = w.ev(ts(d, 2, 59), "second", "A2bis", mint="A2")   # another pool of A2's mint, read after A2
        for k, name in enumerate(("B1", "B2")):
            out[name] = w.ev(ts(DAYS[1], 4 + k), "migr", name)
        for k in range(2):
            w.ev(ts(DAYS[1], 12 + k), "repeat", "B1")
        for k, name in enumerate(("C1", "C2", "C3", "C4")):
            out[name] = w.ev(ts(DAYS[2], 4 + k), "migr", name)
        return out

    def run_node(self, now=NOW, steps=200):
        """Node phases to the end: steps until the signatures and the sample days are settled."""
        for k in range(steps):
            self.step(now + k)
            if (self.kv("sigs_done") or self.kv("sigs_stopped")) and all(
                    self.kv("day_done:" + d) or self.kv("day_bad:" + d) for d in K.SAMPLE_DAYS):
                return k + 1
        self.fail("node phases did not finish: " + " | ".join(self.logs[-5:]))


class Basics(Base):
    def test_ensure_twice_keeps_rows_and_adds_only_its_tables(self):
        before = {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.con.execute("INSERT INTO chain_migr VALUES ('p','t','2026-12-01','s',1,0,2)")
        self.con.execute("INSERT INTO chain_cohort VALUES ('p','t','2026-12-01','s',1,0,2)")
        self.con.execute("INSERT INTO capture_days VALUES ('2026-12-01','sigs',7,2)")
        self.con.commit()
        K.ensure(self.con)
        K.ensure(self.con)
        for table in ("chain_migr", "chain_cohort", "capture_days"):
            self.assertEqual(self.con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 1, table)
        after = {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertEqual(after, before)
        cols = [r[1] for r in self.con.execute("PRAGMA table_info(chain_cohort)")]
        self.assertEqual(cols, ["pool", "token", "day", "sig", "created_ts", "ours", "read_ts"])
        self.assertEqual([r[1] for r in self.con.execute("PRAGMA table_info(chain_migr)")], cols)
        self.assertEqual([r[1] for r in self.con.execute("PRAGMA table_info(capture_days)")],
                         ["day", "src", "n", "read_ts"])

    def test_node_url_is_the_check_node_or_the_public_one_never_the_money_node(self):
        mock.patch.stopall()
        money = "https://money.invalid/rpc"
        with mock.patch.dict(os.environ, {"SOLANA_RPC_URL": money}):
            for value in (None, "", "   "):
                with mock.patch.dict(os.environ):
                    os.environ.pop("LONGTAIL_CHECK_RPC_URL", None)
                    if value is not None:
                        os.environ["LONGTAIL_CHECK_RPC_URL"] = value
                    r = K.rpc()
                    self.assertEqual(r.url, solana.DEFAULT_RPC, repr(value))
            with mock.patch.dict(os.environ, {"LONGTAIL_CHECK_RPC_URL": "https://check.invalid"}):
                self.assertEqual(K.rpc().url, "https://check.invalid")
            self.assertNotEqual(K.rpc().url, money)
            self.assertEqual(K.rpc().min_gap, 0.3)

    def test_source_cannot_remove_or_rewrite_and_never_names_the_money_node(self):
        with open(K.__file__, encoding="utf-8") as f:
            src = f.read()
        for word in ("DELETE", "DROP", "ALTER", "SOLANA_RPC_URL", "UPDATE "):
            self.assertNotIn(word, src.upper() if word != "SOLANA_RPC_URL" else src, word)
        self.assertNotIn("solana_rpc_url", src.lower())
        self.assertIn("from longtail.check import PUMPSWAP_PROGRAM", src)
        self.assertIn("PC.PUMP_PROGRAM", src)

    def test_constants_of_the_plan(self):
        mock.patch.stopall()
        self.assertEqual(len(K.SAMPLE_DAYS), 12)
        self.assertEqual(K.SAMPLE_DAYS[0], "2026-08-05")
        self.assertEqual(K.SAMPLE_DAYS[-1], "2026-11-10")
        weekdays = {time.gmtime(ts(d)).tm_wday for d in K.SAMPLE_DAYS}
        self.assertEqual(weekdays, set(range(7)))
        self.assertEqual(K.SIGS_FROM, "2025-09-01")
        self.assertEqual(time.strftime("%Y-%m-%d %H:%M", time.gmtime(K.POOLS_FROM_TS)), "2026-12-09 05:00")
        self.assertEqual((K.RPC_PER_STEP, K.RPC_SIGS_MAX, K.EMPTY_MAX, K.JOB), (60, 2000, 0.05, "cohort"))
        self.assertEqual(K.TX_OPTS["maxSupportedTransactionVersion"], 1)   # migrations are version 1 transactions
        self.assertEqual(len(PC.b58decode(K.ANCHOR)), 32)

    def test_no_anchor_means_idle_and_done(self):
        self.patch(ANCHOR=None)
        self.history()
        self.assertEqual(self.step(max_calls=50), 0)
        self.assertEqual((self.w.calls, self.gk.calls), (0, 0))
        self.assertTrue(K.done(self.con))
        self.assertIn("idle", K.status(self.con))

    def test_step_never_raises_and_returns_the_calls_made(self):
        K._set(self.con, "anchor_ok", 1)
        self.history()
        self.w.boom = lambda w: True
        self.assertEqual(self.step(max_calls=5), 0)
        self.assertTrue(any("RuntimeError" in line and "pause" in line for line in self.logs))   # read as no answer

        class Broken:
            calls = 0

            def pools(self, _a):
                self.calls += 2
                raise RuntimeError("CoinGecko unreachable")
        self.w.boom = None
        self.con.execute("INSERT INTO chain_migr VALUES ('p1','t1',?,'s',1,0,2)", (DAYS[0],))
        K._set(self.con, "day_done:" + DAYS[0], 1)
        K._set(self.con, "pools_go", 1)
        self.assertEqual(K.step(self.con, Broken(), self.logs.append, NOW, 5), 2)
        self.assertEqual(K.step(self.con, None, self.logs.append, NOW, 5), 0)

    def test_done_reads_a_missing_table_as_not_done_and_never_raises(self):
        bare = sqlite3.connect(":memory:")
        self.addCleanup(bare.close)
        self.assertFalse(K.done(bare))
        self.assertIsInstance(K.status(bare), str)


class Anchor(Base):
    def fresh(self, n=4, match=True):
        pools = []
        for k in range(1, n + 1):
            when = NOW - 600 * k
            pool, token, _sig = self.w.ev(when if match else when + 30, "migr", f"L{k}")
            self.w.ev(when + 1, "repeat", f"L{k}")
            self.ours(pool, token, when)
            pools.append(pool)
        return pools

    def test_three_fresh_pools_found_in_the_list_confirm_the_anchor(self):
        self.fresh()
        node = K._Node(self.w, 60)
        K._anchor_check(self.con, node, self.logs.append, NOW)
        self.assertEqual(self.kv("anchor_ok"), "1")
        self.assertEqual(self.w.count("getSignaturesForAddress"), 1)
        self.assertEqual(self.w.count("getTransaction"), 3)
        for method, params in self.w.log:
            if method == "getTransaction":
                self.assertEqual(params[1], {"encoding": "json", "maxSupportedTransactionVersion": 1})
            else:
                self.assertEqual(params, [K.ANCHOR, {"limit": K.TAIL_PAGE}])

    def test_pools_missing_from_the_list_switch_the_module_off_after_three_tries(self):
        self.fresh(match=False)
        for k in range(K.ANCHOR_TRIES):
            self.assertIsNone(self.kv("off"))
            self.step(NOW + k * K.ANCHOR_EVERY)
        self.assertIn("not confirmed", self.kv("off"))
        self.assertIsNone(self.kv("anchor_ok"))
        calls = self.w.calls
        self.assertEqual(self.step(NOW + 5 * K.ANCHOR_EVERY, max_calls=50), 0)
        self.assertEqual((self.w.calls, self.gk.calls), (calls, 0))
        self.assertTrue(K.done(self.con))
        self.assertIn("off: anchor matched 0 of 2", K.status(self.con))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM capture_days").fetchone()[0], 0)

    def test_one_pool_that_someone_else_made_does_not_speak_against_the_anchor(self):
        pools = self.fresh(n=5)
        odd, token = b58("pool:odd"), b58("mint:odd")
        self.ours(odd, token, NOW - 400)                      # the newest pool of ours has no migration in the list
        K._anchor_check(self.con, K._Node(self.w, 60), self.logs.append, NOW)
        self.assertEqual(self.kv("anchor_ok"), "1")
        self.assertIn("1 not found", self.logs[-1])
        self.assertEqual(len(pools), 5)

    def test_two_missing_pools_fail_the_try_at_once(self):
        self.fresh(n=5)
        for k in (1, 2):
            self.ours(b58(f"pool:odd{k}"), b58(f"mint:odd{k}"), NOW - 300 - k)
        K._anchor_check(self.con, K._Node(self.w, 60), self.logs.append, NOW)
        self.assertIsNone(self.kv("anchor_ok"))
        self.assertEqual(self.kv("anchor_tries"), "1")
        self.assertEqual(self.w.count("getTransaction"), 0)   # nothing at their second: no transaction to read

    def test_a_try_is_not_repeated_before_its_time(self):
        self.fresh(match=False)
        self.step(NOW)
        calls = self.w.calls
        self.step(NOW + 5)
        self.assertEqual(self.w.calls, calls)

    def test_no_answer_is_not_a_verdict(self):
        self.fresh()
        self.w.silent = lambda m, p: True
        self.step(NOW)
        self.assertIsNone(self.kv("off"))
        self.assertIsNone(self.kv("anchor_ok"))
        self.assertEqual(int(self.kv("rpc_wait")), NOW + K.WAIT_MIN)
        calls = self.w.calls
        self.step(NOW + K.WAIT_MIN - 1)          # the pause is kept: no request
        self.assertEqual(self.w.calls, calls)
        self.step(NOW + K.WAIT_MIN)              # second silence: the pause doubles
        self.assertEqual(int(self.kv("rpc_wait")), NOW + K.WAIT_MIN + 2 * K.WAIT_MIN)
        self.assertFalse(K.done(self.con))
        self.w.silent = None
        self.w.ev(ts("2026-11-27", 1))           # the list goes back past the first day asked for
        self.step(NOW + 4 * K.WAIT_MIN)
        self.assertEqual(self.kv("anchor_ok"), "1")
        self.assertEqual(self.kv("rpc_fail"), "0")

    def test_too_few_fresh_pools_waits_without_a_request(self):
        self.fresh(n=2)
        self.step(NOW)
        self.assertEqual(self.w.calls, 0)
        self.assertIsNone(self.kv("off"))
        self.assertEqual(int(self.kv("anchor_next")), NOW + K.ANCHOR_EVERY)

    def test_pools_found_late_or_too_old_are_not_used(self):
        for k in range(1, 4):
            pool, token, _ = self.w.ev(NOW - 600 * k, "migr", f"H{k}")
            self.ours(pool, token, NOW - 600 * k, seen_after=8 * H)       # history rows: found hours later
        for k in range(1, 4):
            pool, token, _ = self.w.ev(NOW - 3 * H - k, "migr", f"O{k}")
            self.ours(pool, token, NOW - 3 * H - k)                      # live, but older than the window
        self.step(NOW)
        self.assertEqual(self.w.calls, 0)


class Migration(unittest.TestCase):
    P, M = b58("pool:x"), b58("mint:x")

    def test_a_migration_names_the_new_pool(self):
        self.assertEqual(K.migration(tx(77, self.P, self.M)), {"token": self.M, "pool": self.P, "created_ts": 77})
        self.assertEqual(K.migration(tx(77, self.P, self.M, loaded=True))["pool"], self.P)

    def test_what_is_not_a_migration(self):
        self.assertIsNone(K.migration(None))
        self.assertIsNone(K.migration({}))
        self.assertIsNone(K.migration(tx(1, self.P, self.M, err={"InstructionError": [2, "IllegalOwner"]})))
        self.assertIsNone(K.migration(tx(1, self.P, self.M, pump=False)))
        self.assertIsNone(K.migration(tx(1, self.P, self.M, swap=False)))
        self.assertIsNone(K.migration(tx(1, self.P, self.M, only_wsol=True)))
        self.assertIsNone(K.migration(tx(1, self.P, self.M, held=True)))   # the pool held the token before: a repeat

    def test_the_shapes_measured_on_8_dec(self):
        """Trimmed from two real answers (public node, 8 Dec 2026, same token, one second apart): the migration is a
        version 1 transaction with the anchor as key 1; the repeat call a second later is version 0, takes PumpSwap
        and the anchor from a lookup table and changes no balance. Other accounts are replaced by placeholders."""
        pool, mint = "BVBHBmbzntHDGk1cZPBUYoKj6M7ea94MQwixzqJHVtBa", "EYLPihDZJD1P5nWGQexbhkTvNfJfVmr1qdgpcp1vpump"
        token22 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
        real = {"blockTime": 1796749868, "version": 1, "meta": {
            "err": None, "loadedAddresses": {"readonly": [], "writable": []},
            "preTokenBalances": [bal(mint, "curve", 202487874112630)],
            "postTokenBalances": [bal(mint, "curve", 0), bal(mint, pool, 202487874112630),
                                  bal(collect.WSOL, pool, 69257758358), bal(collect.WSOL, "fees", 17584505363)]},
            "transaction": {"message": {"accountKeys": [
                "sender", K.ANCHOR, collect.WSOL, "curve", "a4", "a5", pool, "a7", "a8", "a9", "a10", "a11", "a12",
                "a13", "a14", "a15", PC.PUMP_PROGRAM, "a17", mint, SYSTEM, PUMPSWAP_PROGRAM, "a21", token22]}}}
        self.assertEqual(K.migration(real), {"token": mint, "pool": pool, "created_ts": 1796749868})
        self.assertEqual(K._keys(real)[1], K.ANCHOR)
        same = [bal(mint, pool, 196989039973683), bal(collect.WSOL, pool, 71713743752),
                bal(collect.WSOL, "fees", 17584505363), bal(mint, "curve", 0)]
        repeat = {"blockTime": 1796749869, "version": 0, "meta": {
            "err": None, "preTokenBalances": same, "postTokenBalances": [dict(b) for b in same],
            "loadedAddresses": {"readonly": [SYSTEM, token22, PUMPSWAP_PROGRAM], "writable": [collect.WSOL, K.ANCHOR]}},
            "transaction": {"message": {"accountKeys": ["sender2", "b1", "b2", "curve", pool, PC.PUMP_PROGRAM, mint]}}}
        self.assertIsNone(K.migration(repeat))
        self.assertIn(K.ANCHOR, K._keys(repeat))
        w = World()
        raw = b"\xf1\x9a\x6d\x04\x11\xb1\x6d\xbc" + b"\0" * 35 + PC.b58decode(mint) + PC.b58decode(collect.WSOL)
        w.acc[pool] = {"owner": PUMPSWAP_PROGRAM, "space": 301, "data": [base64.b64encode(raw).decode(), "base64"]}
        w.acc[K.ANCHOR] = {"owner": SYSTEM, "space": 0, "data": ["", "base64"]}     # the anchor is a plain account
        got = K._verified(K._Node(w, 5), [{"pool": pool, "token": mint}, {"pool": K.ANCHOR, "token": mint}])
        self.assertEqual(got, [{"pool": pool, "token": mint}])

    def test_a_broken_answer_is_not_a_migration_and_never_an_error(self):
        t = tx(1, self.P, self.M)
        t["meta"]["postTokenBalances"] = [None] + t["meta"]["postTokenBalances"]
        t["meta"]["preTokenBalances"] = [None, 7] + t["meta"]["preTokenBalances"]
        t["transaction"]["message"]["accountKeys"] = [None, 5] + t["transaction"]["message"]["accountKeys"]
        self.assertEqual(K.migration(t)["pool"], self.P)             # the broken entries are passed over
        for odd in ("text", 5, [], {"meta": None}, {"meta": {"err": None}, "transaction": None}):
            self.assertIsNone(K.migration(odd))
            self.assertNotIn(PC.PUMP_PROGRAM, K._keys(odd))

    def test_keys_accept_both_json_shapes(self):
        t = tx(1, self.P, self.M)
        t["transaction"]["message"]["accountKeys"] = [{"pubkey": k} for k in t["transaction"]["message"]["accountKeys"]]
        self.assertEqual(K.migration(t)["pool"], self.P)

    def test_account_check(self):
        w = World()
        good = {"pool": self.P, "token": self.M}
        w.acc[self.P] = account(self.M)
        wrong_owner, wrong_mint, gone = b58("pool:o"), b58("pool:m"), b58("pool:g")
        w.acc[wrong_owner] = account(self.M, owner=SYSTEM)
        w.acc[wrong_mint] = account(b58("mint:y"))
        cands = [good, {"pool": wrong_owner, "token": self.M}, {"pool": wrong_mint, "token": self.M},
                 {"pool": gone, "token": self.M}]
        self.assertEqual(K._verified(K._Node(w, 10), cands), [good])
        self.assertEqual(w.log[0][1][1], {"encoding": "base64", "dataSlice": {"offset": 0, "length": 107}})
        w2 = World()
        for k in range(250):
            w2.acc[b58(f"pool:{k}")] = account(b58(f"mint:{k}"))
        many = [{"pool": b58(f"pool:{k}"), "token": b58(f"mint:{k}")} for k in range(250)]
        self.assertEqual(len(K._verified(K._Node(w2, 10), many)), 250)
        self.assertEqual(w2.calls, 3)


class Signatures(Base):
    def setUp(self):
        super().setUp()
        K._set(self.con, "anchor_ok", 1)
        self.truth = self.history()

    def expected(self):
        return {d: n for d, n in self.truth.items() if "2026-11-28" <= d < "2026-12-08"}

    def test_successful_transactions_per_day_back_to_the_first_day(self):
        self.patch(SIGS_PAGE=7, SIGS_PAGE_MIN=2, SAMPLE_DAYS=())
        self.step(NOW)
        self.assertEqual(self.kv("sigs_done"), "1")
        got = self.counts("sigs")
        self.assertEqual(got, self.expected())      # the day of the start point (8 Dec) is not over: not written
        self.assertNotIn("2026-12-08", got)
        self.assertEqual(self.kv("sigs_head"), "2026-12-08:2")   # 02:30 and 09:30; the start point is the failed 11:00
        self.assertNotIn("2026-11-27", got)         # before SIGS_FROM
        self.assertTrue(all(m == "getSignaturesForAddress" for m, _ in self.w.log))

    def test_a_day_is_written_only_after_its_start_is_passed_and_work_resumes_from_kv(self):
        self.patch(SIGS_PAGE=3, SIGS_PAGE_MIN=2, RPC_PER_STEP=2, SAMPLE_DAYS=())
        self.step(NOW)        # request 1 sets the start point, request 2 reads 3 signatures of 8 and 7 Dec
        self.assertEqual(self.counts("sigs"), {})
        self.assertEqual(self.kv("sigs_partial"), "2026-12-07:0")    # 7 Dec so far: only its failed transaction
        self.assertEqual(self.kv("sigs_head"), "2026-12-08:2")
        self.assertIsNone(self.kv("sigs_done"))
        self.assertFalse(K.done(self.con))
        steps = 1
        while not self.kv("sigs_done"):
            before = self.w.calls
            self.step(NOW + steps)
            self.assertLessEqual(self.w.calls - before, 2)
            steps += 1
            self.assertLess(steps, 60)
        self.assertEqual(self.counts("sigs"), self.expected())

    def test_a_break_in_the_middle_changes_nothing(self):
        self.patch(SIGS_PAGE=5, SIGS_PAGE_MIN=2, SAMPLE_DAYS=())
        hits = {"n": 0}

        def boom(w):
            hits["n"] += 1
            return hits["n"] in (3, 6)
        self.w.boom = boom
        real, fired = K._put_count, {"n": 0}

        def flaky(con, day, src, n, now):
            fired["n"] += 1
            if fired["n"] == 4:
                raise sqlite3.OperationalError("disk I/O error")
            return real(con, day, src, n, now)
        with mock.patch.object(K, "_put_count", flaky):
            now = NOW
            for k in range(12):
                self.step(now)
                now = self.rested(now)
        self.assertEqual(self.kv("sigs_done"), "1")
        self.assertEqual(self.counts("sigs"), self.expected())
        self.assertGreaterEqual(sum("RuntimeError" in line or "disk I/O" in line for line in self.logs), 3)

    def test_sample_days_get_the_signature_that_starts_them(self):
        self.patch(SIGS_PAGE=4, SIGS_PAGE_MIN=2, RPC_PER_STEP=3)
        while not self.kv("sigs_done"):
            self.step(NOW)
        order = self.w.order()
        for day in DAYS:
            first = next(i for i, s in enumerate(order) if K._day(s["blockTime"]) == day)
            self.assertEqual(self.kv("day_before:" + day), order[first - 1]["signature"], day)

    def test_a_busy_page_stops_the_paging_and_keeps_what_was_written(self):
        self.patch(SAMPLE_DAYS=())
        for k in range(2100):
            self.w.ev(ts("2026-12-04", 12) + k)
        self.step(NOW)
        self.assertIn("busy page at 2026-12-04", self.kv("sigs_stopped"))
        self.assertIsNone(self.kv("sigs_done"))
        self.assertEqual(self.counts("sigs"), {"2026-12-07": 3, "2026-12-06": 3, "2026-12-05": 3})
        calls = self.w.count("getSignaturesForAddress")
        self.step(NOW + 60)
        self.assertEqual(self.w.count("getSignaturesForAddress"), calls)   # stopped stays stopped
        self.assertTrue(K.done(self.con))                                   # no sample day is waiting

    def test_the_page_ceiling_stops_the_paging(self):
        self.patch(SIGS_PAGE=3, SIGS_PAGE_MIN=2, RPC_SIGS_MAX=4, SAMPLE_DAYS=())
        self.step(NOW)
        self.assertIn("4 pages read", self.kv("sigs_stopped"))
        self.assertEqual(self.kv("sigs_calls"), "4")
        self.assertEqual(self.counts("sigs"), {"2026-12-06": 3, "2026-12-07": 3})   # 5 Dec was still being counted

    def test_no_answer_for_older_pages_halves_the_page_then_stops_with_a_reason(self):
        self.patch(SIGS_PAGE=8, SIGS_PAGE_MIN=2)
        self.w.silent = lambda m, p: bool(p[1].get("before"))    # the node answers only its newest page
        now, waits = NOW, []
        for _ in range(12):
            self.step(now)
            if self.kv("sigs_stopped"):
                break
            waits.append(int(self.kv("hist_wait")) - now)
            now = int(self.kv("hist_wait"))
        self.assertIn("gave no answer", self.kv("sigs_stopped"))
        self.assertEqual(self.kv("sigs_page"), "2")
        self.assertEqual(waits[:4], [300, 600, 1200, 2400])
        self.assertEqual(self.counts("sigs"), {})
        self.step(now + 10 * H)
        for day in DAYS:                                          # nothing was reached: every sample day is left out
            self.assertIn("did not reach", self.kv("day_bad:" + day))
        self.assertTrue(K.done(self.con))
        self.assertIn("stopped: the public node gave no answer", K.status(self.con))

    def test_a_node_without_history_still_gives_whole_days_from_the_start_on(self):
        self.w.silent = lambda m, p: m == "getSignaturesForAddress" and bool(p[1].get("before"))
        now = NOW
        for _ in range(12):
            self.step(now)
            if self.kv("sigs_stopped"):
                break
            now = int(self.kv("hist_wait"))
        self.assertIsNone(self.kv("rpc_wait"))                       # the forward read never paused for it
        self.assertIn("gave no answer", self.kv("sigs_stopped"))
        self.assertLess(now, ts("2026-12-08", 16))                   # decided within a few hours
        for hh in (1, 5):
            self.w.ev(ts("2026-12-09", hh), "migr", f"new{hh}")
        self.w.ev(ts("2026-12-09", 9))
        self.w.ev(ts("2026-12-10", 0, 5))
        self.step(ts("2026-12-10", 0, 30))
        self.assertEqual(self.counts("sigs"), {"2026-12-09": 3})     # 8 Dec is known only in part: not written
        self.assertEqual(self.counts("migr"), {"2026-12-09": 2})
        self.assertEqual(self.counts("onchain"), {"2026-12-09": 2})
        self.assertTrue(K.done(self.con))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_cohort").fetchone()[0], 0)

    def test_forward_read_writes_the_following_days_and_joins_the_first_one(self):
        self.patch(SAMPLE_DAYS=())
        self.step(NOW)
        self.assertEqual(self.kv("sigs_done"), "1")
        for hh in (13, 15, 22):
            self.w.ev(ts("2026-12-08", hh))
        self.w.ev(ts("2026-12-08", 23), "failed")
        for hh in (1, 7, 8, 21):
            self.w.ev(ts("2026-12-09", hh))
        calls = self.w.calls
        self.step(NOW + 60)                                   # not due yet
        self.assertEqual(self.w.calls, calls)
        self.step(ts("2026-12-09", 22))
        got = self.counts("sigs")
        self.assertEqual(got["2026-12-08"], 2 + 3)            # 02:30 and 09:30 from the backfill side, three later
        self.assertNotIn("2026-12-09", got)                   # not over
        self.w.ev(ts("2026-12-10", 0, 5))
        self.step(ts("2026-12-10", 0, 30))
        self.assertEqual(self.counts("sigs")["2026-12-09"], 4)
        last = [p for m, p in self.w.log if m == "getSignaturesForAddress"][-1]
        self.assertEqual(last[1], {"limit": K.TAIL_PAGE})    # one small page that holds the last one seen

    def test_forward_read_goes_on_after_a_short_page(self):
        self.patch(SAMPLE_DAYS=())
        self.step(NOW)
        for day, hours in (("2026-12-08", (13, 15)), ("2026-12-09", (1, 7, 9))):
            for hh in hours:
                self.w.ev(ts(day, hh))
        self.w.ev(ts("2026-12-10", 0, 5))
        real = self.w.call
        self.w.call = lambda m, p: real(m, p)[:2] if tail_page(m, p) else real(m, p)   # less than asked comes back
        self.step(ts("2026-12-10", 0, 30))
        got = self.counts("sigs")
        self.assertEqual((got["2026-12-08"], got["2026-12-09"]), (2 + 2, 3))
        self.assertEqual(K._kvj(self.con, "tail")["fail"], 0)

    def test_forward_read_counts_nothing_until_it_reaches_the_last_one_seen(self):
        self.patch(SAMPLE_DAYS=(), TAIL_PAGE=2)
        self.step(NOW)
        for hh in (1, 7, 9):
            self.w.ev(ts("2026-12-09", hh))
        self.w.ev(ts("2026-12-10", 0, 5))
        real = self.w.call
        self.w.call = lambda m, p: [] if p[1].get("before") else real(m, p)   # the older part does not come
        self.step(ts("2026-12-10", 0, 30))
        self.assertNotIn("2026-12-09", self.counts("sigs"))
        self.assertEqual(K._kvj(self.con, "tail")["fail"], 1)
        self.w.call = real
        self.step(ts("2026-12-10", 1, 0))
        self.assertEqual(self.counts("sigs")["2026-12-09"], 3)

    def test_a_short_page_is_not_the_end_of_the_list(self):
        self.patch(SIGS_PAGE=6, SIGS_PAGE_MIN=2, SAMPLE_DAYS=())
        real, seen = self.w.call, {"n": 0}

        def short(method, params):
            res = real(method, params)
            if method == "getSignaturesForAddress" and params[1].get("before") and res:
                seen["n"] += 1
                if seen["n"] in (2, 5):
                    return res[:2]            # less than asked although older ones exist
            return res
        self.w.call = short
        self.step(NOW)
        self.assertEqual(self.kv("sigs_done"), "1")
        self.assertEqual(self.counts("sigs"), self.expected())

    def test_a_list_that_ends_is_asked_again_then_stops_and_its_last_day_is_not_counted(self):
        self.patch(SIGS_FROM="2026-11-01", SAMPLE_DAYS=("2026-11-26", "2026-11-20"))
        now, waits = NOW, 0
        for _ in range(8):
            self.step(now)
            if self.kv("sigs_stopped"):
                break
            now, waits = int(self.kv("hist_wait")), waits + 1
        self.assertIn("ends on 2026-11-26", self.kv("sigs_stopped"))
        self.assertEqual(waits, K.EMPTY_TRIES - 1)                  # an empty page is asked again before it counts
        got = self.counts("sigs")
        self.assertNotIn("2026-11-26", got)                          # maybe only a part of that day
        self.assertEqual(got["2026-11-27"], 3)
        for _ in range(8):
            self.step(now)
            now = self.rested(now)
        self.assertIn("ends inside this day", self.kv("day_bad:2026-11-26"))
        self.assertIn("did not reach", self.kv("day_bad:2026-11-20"))
        self.assertNotIn("2026-11-26", self.counts("migr"))
        self.assertTrue(K.done(self.con))

    def test_smaller_pages_use_their_share_of_the_ceiling(self):
        self.patch(SIGS_PAGE=4, SIGS_PAGE_MIN=2, RPC_SIGS_MAX=3, SAMPLE_DAYS=())
        K._set(self.con, "sigs_page", 2)
        self.step(NOW)
        self.assertIn("3 pages read", self.kv("sigs_stopped"))
        self.assertEqual(self.kv("sigs_calls"), "6")                # six half pages

    def test_forward_read_that_lost_its_place_starts_again_and_writes_no_half_day(self):
        self.patch(SAMPLE_DAYS=())
        self.step(NOW)
        self.w.ev(ts("2026-12-08", 15))
        self.w.ev(ts("2026-12-09", 3))
        self.w.silent = tail_page
        now = ts("2026-12-09", 4)
        for k in range(K.TAIL_FAILS_MAX):
            self.step(now + k * K.TAIL_EVERY)
        self.assertTrue(any("forward read lost" in line for line in self.logs))
        self.w.silent = None
        self.w.ev(ts("2026-12-09", 20))
        for hh in (2, 5):
            self.w.ev(ts("2026-12-10", hh))
        self.w.ev(ts("2026-12-11", 0, 1))
        self.step(ts("2026-12-11", 1))
        got = self.counts("sigs")
        self.assertNotIn("2026-12-08", got)
        self.assertNotIn("2026-12-09", got)
        self.assertEqual(got["2026-12-10"], 2)


class ForwardDays(Base):
    """The days after the start: every new anchor transaction is read once, a whole day gets its measured count."""

    def setUp(self):
        super().setUp()
        self.patch(SAMPLE_DAYS=())
        K._set(self.con, "anchor_ok", 1)
        self.history()
        self.step(NOW)                                        # start point 8 Dec, backfill done in the same step
        self.assertEqual(self.kv("sigs_done"), "1")
        self.read0 = self.w.count("getTransaction")

    def day(self, day, kinds):
        return [self.w.ev(ts(day, 1 + k), kind, f"{day}:{k}") for k, kind in enumerate(kinds)]

    def test_a_day_followed_from_its_first_second_gets_its_measured_count(self):
        self.w.ev(ts("2026-12-08", 15), "migr", "late on the first day")
        self.day("2026-12-09", ("migr", "repeat", "migr", "failed", "badowner", "nopump", "loaded", "wsol"))
        self.w.ev(ts("2026-12-09", 20), "second", "twin", mint="2026-12-09:0")   # another pool of a counted mint
        self.w.ev(ts("2026-12-10", 0, 5), "migr", "next")
        self.step(ts("2026-12-10", 0, 30))
        self.assertEqual(self.counts("migr"), {"2026-12-09": 3})     # 8 Dec was not followed from its start
        self.assertEqual(self.counts("sigs")["2026-12-09"], 8)       # the failed one is not counted
        asked = [p[0] for m, p in self.w.log if m == "getTransaction"]
        failed = {s["signature"] for s in self.w.sigs if s["err"]}
        first_day = {s["signature"] for s in self.w.sigs if s["blockTime"] < ts("2026-12-09")}
        self.assertEqual(len(asked), len(set(asked)))                # each transaction is read once
        self.assertFalse(set(asked) & (failed | first_day))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_migr").fetchone()[0], 0)   # a count, no list
        est = self.counts("onchain")                                 # and the estimate for the days without a count
        self.assertEqual(est["2026-12-07"], round(3 * 3 / 8))
        self.assertIn("days measured by the forward read: 1 (2026-12-09 to 2026-12-09)", K.status(self.con))
        self.assertTrue(K.done(self.con))
        self.w.ev(ts("2026-12-11", 0, 1))
        self.step(ts("2026-12-11", 0, 40))
        self.assertEqual(self.counts("migr"), {"2026-12-09": 3, "2026-12-10": 1})

    def test_reads_are_spread_over_steps_and_a_day_waits_until_all_of_it_is_read(self):
        self.patch(LIVE_PER_STEP=3)
        self.day("2026-12-09", ("migr",) * 8)
        self.w.ev(ts("2026-12-10", 0, 5))
        now = ts("2026-12-10", 0, 30)
        self.step(now)
        self.assertEqual(self.w.count("getTransaction") - self.read0, 3)
        self.assertEqual(self.counts("sigs")["2026-12-09"], 8)       # listed at once
        self.assertNotIn("2026-12-09", self.counts("migr"))          # but not counted from a part
        self.step(now + 5)
        self.assertNotIn("2026-12-09", self.counts("migr"))
        self.step(now + 10)
        self.assertEqual(self.counts("migr"), {"2026-12-09": 8})
        self.step(now + 15)                                          # the one transaction of 10 Dec
        self.assertEqual(self.w.count("getTransaction") - self.read0, 9)
        self.step(now + 20)
        self.assertEqual(self.w.count("getTransaction") - self.read0, 9)

    def test_a_transaction_that_cannot_be_read_leaves_its_day_without_a_count(self):
        pools = self.day("2026-12-09", ("migr", "migr", "migr"))
        self.day("2026-12-10", ("migr", "migr"))
        self.w.ev(ts("2026-12-11", 0, 5))
        gone = pools[1][2]
        self.w.silent = lambda m, p: m == "getTransaction" and p[0] == gone
        now = ts("2026-12-11", 0, 30)
        for k in range(K.TX_TRIES):
            self.step(now)
            self.assertEqual(self.counts("migr"), {} if k < K.TX_TRIES - 1 else {"2026-12-10": 2})
            if k < K.TX_TRIES - 1:
                self.assertEqual(self.kv("live_fail"), f"{gone}:{k + 1}")
                now = int(self.kv("rpc_wait"))                       # no answer: the node reads pause
        self.assertTrue(any("2026-12-09 has anchor transactions that were not read" in x for x in self.logs))
        self.assertEqual(self.counts("sigs")["2026-12-09"], 3)       # the raw count stays
        self.assertEqual(self.counts("onchain")["2026-12-09"], 3)    # estimated from 10 Dec: 2 of 2

    def test_a_queue_that_is_full_drops_the_count_of_that_day_not_the_step(self):
        self.patch(LIVE_Q_MAX=4, LIVE_PER_STEP=2)
        self.day("2026-12-09", ("migr",) * 6)
        self.day("2026-12-10", ("migr",) * 2)
        self.w.ev(ts("2026-12-11", 0, 5))
        now = ts("2026-12-11", 0, 30)
        for k in range(8):
            self.step(now + k)
        self.assertEqual(self.counts("sigs")["2026-12-09"], 6)
        self.assertEqual(self.counts("migr"), {})                    # 9 Dec lost two, 10 Dec never got in
        self.assertEqual(self.w.count("getTransaction"), self.read0)   # and what was queued of a lost day is not read
        self.assertEqual(K._kvj(self.con, "tail")["q"], [])
        self.day("2026-12-12", ("migr",))                            # 11 Dec began while the queue was full
        self.w.ev(ts("2026-12-13", 0, 5))
        for k in range(4):
            self.step(ts("2026-12-13", 0, 40) + k)
        self.assertEqual(self.counts("migr"), {"2026-12-12": 1})     # the first day listed whole counts again
        self.assertEqual(self.counts("sigs")["2026-12-11"], 1)

    def test_the_switch_stops_the_reads_the_signature_counts_go_on(self):
        K._set(self.con, "live_off", 1)
        self.day("2026-12-09", ("migr", "migr"))
        self.w.ev(ts("2026-12-10", 0, 5))
        self.step(ts("2026-12-10", 0, 30))
        self.assertEqual(self.w.count("getTransaction"), self.read0)
        self.assertEqual(self.counts("sigs")["2026-12-09"], 2)
        self.assertEqual(self.counts("migr"), {})
        st = K._kvj(self.con, "tail")
        self.assertEqual((st["q"], st["due"], st["mints"]), ([], [], {}))   # nothing piles up while it is off

    def test_a_day_read_only_in_part_because_of_the_switch_gets_no_count(self):
        self.day("2026-12-09", ("migr", "migr"))
        self.step(ts("2026-12-09", 4))                               # the morning is queued and read
        K._set(self.con, "live_off", 1)
        self.w.ev(ts("2026-12-09", 12), "migr", "noon")
        self.step(ts("2026-12-09", 13))                              # not queued
        K._set(self.con, "live_off", "")
        self.w.ev(ts("2026-12-09", 20), "migr", "evening")
        self.day("2026-12-10", ("migr",))
        self.w.ev(ts("2026-12-11", 0, 5))
        for k in range(3):
            self.step(ts("2026-12-11", 0, 30) + k)
        self.assertEqual(self.counts("migr"), {"2026-12-10": 1})     # 9 Dec would have been 3 of 4
        self.assertEqual(self.counts("sigs")["2026-12-09"], 4)

    def test_a_restart_of_the_forward_read_keeps_the_days_already_listed_whole(self):
        self.patch(LIVE_PER_STEP=1)
        self.day("2026-12-09", ("migr",) * 6)
        self.w.ev(ts("2026-12-10", 3), "migr", "half day")
        now = ts("2026-12-10", 4)
        self.step(now)                                               # 9 Dec listed, one of its six read
        self.w.ev(ts("2026-12-10", 6))
        self.w.silent = tail_page
        for k in range(1, K.TAIL_FAILS_MAX + 1):
            self.step(now + k * K.TAIL_EVERY)
        self.assertTrue(any("forward read lost" in line for line in self.logs))
        self.assertEqual(self.counts("migr"), {})                    # one of the six is read at the restart
        self.w.silent = None
        for k in range(6):
            self.step(now + 4 * K.TAIL_EVERY + k)
        self.assertEqual(self.counts("migr"), {"2026-12-09": 6})     # whole day kept; 10 Dec has a gap, no count
        self.w.ev(ts("2026-12-11", 2), "migr", "after")
        self.w.ev(ts("2026-12-12", 0, 5))
        for k in range(4):
            self.step(ts("2026-12-12", 0, 40) + k)
        self.assertEqual(self.counts("migr"), {"2026-12-09": 6, "2026-12-11": 1})
        self.assertNotIn("2026-12-10", self.counts("sigs"))


class SampleDays(Base):
    def setUp(self):
        super().setUp()
        K._set(self.con, "anchor_ok", 1)
        self.truth = self.history()
        self.p = self.sample_days()

    def test_only_real_migrations_are_listed_one_pool_per_mint(self):
        a1 = self.p["A1"]
        self.ours(a1[0], a1[1], ts(DAYS[0], 1), seen_after=30 * 24 * H)
        self.run_node()
        rows = {r[0]: tuple(r) for r in self.con.execute("SELECT * FROM chain_migr")}
        day1 = sorted(p for p, r in rows.items() if r[2] == DAYS[0])
        self.assertEqual(day1, sorted(self.p[k][0] for k in ("A1", "A2", "A3")))
        self.assertNotIn(self.p["dup"][0], rows)
        pool, token, sig = self.p["A2"]
        self.assertEqual(rows[pool][1:6], (token, DAYS[0], sig, ts(DAYS[0], 3), 0))
        self.assertEqual(rows[a1[0]][5], 1)                         # already ours when listed
        self.assertEqual(self.counts("migr"), {DAYS[0]: 3, DAYS[1]: 2, DAYS[2]: 4})
        sig_counts = self.counts("sigs")
        self.assertEqual(sig_counts[DAYS[0]], 3 + 9)                # failed ones are not counted
        self.assertEqual(self.counts("ours_missing"), {d: 0 for d in DAYS})
        self.assertEqual(self.counts("ours_other"), {d: 0 for d in DAYS})
        failed = [s["signature"] for s in self.w.sigs if s["err"]]
        asked = {p[0] for m, p in self.w.log if m == "getTransaction"}
        self.assertFalse(asked & set(failed))                       # a failed transaction is never read
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_cohort").fetchone()[0], 0)   # not yet published
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM pools").fetchone()[0], 1)          # nothing added

    def test_small_steps_give_the_same_list_and_never_exceed_the_share(self):
        self.patch(RPC_PER_STEP=4, SIGS_PAGE=6, SIGS_PAGE_MIN=2)
        k = 0
        while not all(self.kv("day_done:" + d) for d in DAYS):
            before = self.w.calls
            self.step(NOW + k)
            self.assertLessEqual(self.w.calls - before, 4)
            k += 1
            self.assertLess(k, 400)
        self.assertEqual(self.counts("migr"), {DAYS[0]: 3, DAYS[1]: 2, DAYS[2]: 4})
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_migr").fetchone()[0], 9)

    def test_a_day_page_without_an_answer_is_asked_smaller_and_the_list_is_the_same(self):
        self.patch(SIGS_PAGE=16, SIGS_PAGE_MIN=2)
        self.step(NOW)                                         # the signatures per day, all pages answered
        self.assertEqual(self.kv("sigs_done"), "1")
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('cohort:day_done:" + DAYS[0] + "', '')")
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('cohort:day_pos:" + DAYS[0] + "', '')")
        self.con.commit()
        big = []
        self.w.silent = lambda m, p: m == "getSignaturesForAddress" and p[1]["limit"] > 4 and not big.append(1)
        now = NOW + 10
        for _ in range(40):
            self.step(now)
            now = self.rested(now)
            if all(self.kv("day_done:" + d) for d in DAYS):
                break
        self.assertTrue(big)
        self.assertEqual(self.counts("migr"), {DAYS[0]: 3, DAYS[1]: 2, DAYS[2]: 4})
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_migr").fetchone()[0], 9)

    def test_a_step_stops_asking_when_its_time_is_up(self):
        clock = {"t": 1000.0}

        def call(method, params, real=self.w.call):
            clock["t"] += 10                                   # every request takes ten seconds
            return real(method, params)
        self.w.call = call
        self.patch(_clock=lambda: clock["t"])
        before = self.w.calls
        self.step(NOW)
        self.assertLessEqual(self.w.calls - before, K.STEP_SECONDS // 10 + 2)   # + the request that stores the work
        self.assertGreater(self.w.calls - before, 2)
        self.run_node(NOW + 1)                                 # and the work still ends with the same list
        self.assertEqual(self.counts("migr"), {DAYS[0]: 3, DAYS[1]: 2, DAYS[2]: 4})

    def test_default_share_is_sixty_requests_a_step(self):
        for k in range(40):
            self.w.ev(ts(DAYS[1], 14) + k * 60, "migr", f"X{k}")
            self.w.ev(ts(DAYS[2], 14) + k * 60, "migr", f"Y{k}")
        seen = []
        for k in range(10):
            before = self.w.calls
            self.step(NOW + k)
            seen.append(self.w.calls - before)
        self.assertLessEqual(max(seen), 60)
        self.assertEqual(max(seen), 60)

    def test_a_day_over_the_ceiling_is_left_out(self):
        self.patch(DAY_TX_MAX=8)                    # 1 Dec has 12 successful anchor transactions, the others 7
        self.run_node()
        self.assertIn("too many", self.kv("day_bad:" + DAYS[0]))
        self.assertIsNone(self.kv("day_done:" + DAYS[0]))
        self.assertNotIn(DAYS[0], self.counts("migr"))
        self.assertEqual(self.kv("day_done:" + DAYS[1]) is not None, True)
        self.assertIn("left out: too many", K.status(self.con))

    def test_a_transaction_that_cannot_be_read_makes_the_day_incomplete(self):
        lost = self.p["B2"][2]
        self.w.silent = lambda m, p: m == "getTransaction" and p[0] == lost
        now = NOW
        for _ in range(12):
            self.step(now)
            now = self.rested(now)
        self.assertIn("1 anchor transactions could not be read", self.kv("day_bad:" + DAYS[1]))
        self.assertNotIn(DAYS[1], self.counts("migr"))
        self.assertEqual(self.w.count("getTransaction") - len({p[0] for m, p in self.w.log if m == "getTransaction"}),
                         K.TX_TRIES - 1)                           # asked three times, then given up
        self.assertEqual(self.counts("migr"), {DAYS[0]: 3, DAYS[2]: 4})

    def test_our_pools_must_be_on_the_list(self):
        d = DAYS[1]
        miss = self.w.other_pool("M1", ts(d, 6), pump=True)       # a pump.fun migration the list does not have
        other = self.w.other_pool("O1", ts(d, 7), pump=False)     # someone else made this pool
        edge1 = self.w.other_pool("E1", ts(d, 0, 4), pump=True)   # within 5 minutes of midnight: not judged
        edge2 = self.w.other_pool("E2", ts(d, 23, 56), pump=True)
        for (pool, token), when in ((miss, ts(d, 6)), (other, ts(d, 7)), (edge1, ts(d, 0, 4)), (edge2, ts(d, 23, 56))):
            self.ours(pool, token, when, seen_after=20 * 24 * H)
        self.run_node()
        self.assertEqual(self.counts("ours_missing"), {DAYS[0]: 0, d: 1, DAYS[2]: 0})
        self.assertEqual(self.counts("ours_other"), {DAYS[0]: 0, d: 1, DAYS[2]: 0})
        self.assertEqual(self.w.count("getAccountInfo"), 2)
        slices = [p[1]["dataSlice"] for m, p in self.w.log if m == "getAccountInfo"]
        self.assertEqual(slices, [{"offset": 107, "length": 32}] * 2)
        read = [p[0] for m, p in self.w.log if m == "getTransaction"]
        self.assertIn("CM1", read)                                 # the oldest signature of the LP mint
        self.assertNotIn("laterM1", read)
        self.assertTrue(any("is not on the chain list" in line for line in self.logs))
        K._set(self.con, "pools_go", 1)
        for k in range(6):
            self.step(NOW + 1000 + k, max_calls=50)
        self.assertIn("1 pump.fun pools of ours are not on the chain list", self.kv("day_bad:" + d))
        days = {r[0] for r in self.con.execute("SELECT DISTINCT day FROM chain_cohort")}
        self.assertEqual(days, {DAYS[0], DAYS[2]})                 # the day with a hole is not called complete

    def test_a_creation_that_cannot_be_read_counts_as_missing_after_three_tries(self):
        d = DAYS[0]
        pool, token = self.w.other_pool("Q1", ts(d, 6), pump=False)
        self.ours(pool, token, ts(d, 6), seen_after=20 * 24 * H)
        self.w.silent = lambda m, p: m == "getAccountInfo"
        now = NOW
        for _ in range(12):
            self.step(now)
            now = self.rested(now)
        self.assertEqual(self.w.count("getAccountInfo"), K.TX_TRIES)
        self.assertEqual((self.counts("ours_missing")[d], self.counts("ours_other")[d]), (1, 0))
        self.assertTrue(any("its creation could not be read" in line for line in self.logs))
        self.assertEqual(self.counts("migr"), {DAYS[0]: 3, DAYS[1]: 2, DAYS[2]: 4})   # the days after it are read

    def test_a_pool_whose_first_transaction_is_out_of_reach_counts_as_missing(self):
        d = DAYS[1]
        pool, token = self.w.other_pool("Q2", ts(d, 6), pump=False)
        self.w.lp_sigs[self.w.lp[pool]] = [{"signature": "n%d" % k} for k in range(999)] + [{"signature": "CQ2"}]
        self.ours(pool, token, ts(d, 6), seen_after=20 * 24 * H)
        self.run_node()
        self.assertEqual((self.counts("ours_missing")[d], self.counts("ours_other")[d]), (1, 0))
        self.assertNotIn("CQ2", [p[0] for m, p in self.w.log if m == "getTransaction"])

    def test_more_than_twenty_unlisted_pools_count_as_missing_without_reading_them(self):
        self.patch(SUBSET_MAX=2)
        d = DAYS[2]
        for k in range(5):
            pool, token = self.w.other_pool(f"Z{k}", ts(d, 10 + k), pump=False)
            self.ours(pool, token, ts(d, 10 + k), seen_after=9 * 24 * H)
        self.run_node()
        self.assertEqual(self.counts("ours_other")[d], 2)
        self.assertEqual(self.counts("ours_missing")[d], 3)
        self.assertEqual(self.w.count("getAccountInfo"), 2)


class Estimates(Base):
    def put(self, sigs, migr):
        for day, n in sigs.items():
            self.con.execute("INSERT OR REPLACE INTO capture_days VALUES (?,'sigs',?,1)", (day, n))
        for day, n in migr.items():
            self.con.execute("INSERT OR REPLACE INTO capture_days VALUES (?,'migr',?,1)", (day, n))
            K._set(self.con, "day_done:" + day, 1)
        self.con.commit()

    def test_estimate_uses_the_three_nearest_sample_days(self):
        days = ("2026-08-05", "2026-08-13", "2026-09-02", "2026-11-01")
        self.patch(SAMPLE_DAYS=days)
        self.put({"2026-08-05": 1000, "2026-08-13": 1000, "2026-09-02": 1000, "2026-11-01": 1000,
                  "2026-08-10": 900, "2026-12-01": 600, "2025-10-01": 300},
                 {"2026-08-05": 400, "2026-08-13": 500, "2026-09-02": 400, "2026-11-01": 800})
        K._estimates(self.con, self.logs.append, NOW)
        got = self.counts("onchain")
        self.assertEqual(got["2026-08-10"], 390)      # 900 x mean(0.4, 0.5, 0.4): Aug 5, Aug 13, Sep 2
        self.assertEqual(got["2026-12-01"], 340)      # 600 x mean(0.8, 0.4, 0.5): Nov 1, Sep 2, Aug 13
        self.assertEqual(got["2025-10-01"], 130)      # 300 x mean(0.4, 0.5, 0.4)
        self.assertEqual(len(got), 7)                                                 # every day with a count
        self.assertEqual(self.counts("migr")["2026-08-05"], 400)                      # the measured value stays
        self.assertIn("2026-11-01 0.800", self.kv("ratio_warn"))                      # against a median of 0.45
        self.assertNotIn("2026-08-13", self.kv("ratio_warn"))
        self.assertTrue(any("off by more than a third" in line for line in self.logs))
        self.assertIn("warning", K.status(self.con))

    def test_no_warning_when_the_days_agree_and_no_estimate_without_a_sample_day(self):
        K._estimates(self.con, self.logs.append, NOW)
        self.assertEqual(self.counts("onchain"), {})
        self.put({d: 1000 for d in DAYS} | {"2026-12-02": 500}, {DAYS[0]: 400, DAYS[1]: 410, DAYS[2]: 380})
        K._estimates(self.con, self.logs.append, NOW)
        self.assertIsNone(self.kv("ratio_warn"))
        self.assertEqual(self.counts("onchain")["2026-12-02"], round(500 * (0.4 + 0.41 + 0.38) / 3))
        self.con.execute("INSERT INTO capture_days VALUES ('2026-12-06','sigs',200,1)")   # a new day arrives later
        K._estimates(self.con, self.logs.append, NOW)
        self.assertEqual(self.counts("onchain")["2026-12-06"], round(200 * (0.4 + 0.41 + 0.38) / 3))

    def test_a_listed_day_without_done_flag_is_not_a_ratio(self):
        self.con.execute("INSERT INTO capture_days VALUES (?,'sigs',100,1)", (DAYS[0],))
        self.con.execute("INSERT INTO capture_days VALUES (?,'migr',40,1)", (DAYS[0],))
        K._estimates(self.con, self.logs.append, NOW)
        self.assertEqual(self.counts("onchain"), {})


class CoinGecko(Base):
    def setUp(self):
        super().setUp()
        K._set(self.con, "anchor_ok", 1)
        K._set(self.con, "sigs_done", 1)
        self.patch(POOLS_FROM_TS=NOW + 10 * H)
        self.deep = Deep(with_src=True)
        self.patch(_deep=lambda: self.deep)

    def listed(self, day, n, ours=0, tag=None):
        out = []
        for k in range(n):
            name = f"{tag or day}-{ours}-{k}"
            pool, token = b58("pool:" + name), b58("mint:" + name)
            self.con.execute("INSERT INTO chain_migr VALUES (?,?,?,?,?,?,?)",
                             (pool, token, day, "sig" + name, ts(day, 1) + k, ours, NOW - 5))
            if ours:
                self.ours(pool, token, ts(day, 1) + k, seen_after=40 * 24 * H)
                self.con.execute("INSERT INTO candles VALUES (?,?,1,1,1,1,1)", (pool, ts(day, 2)))
                self.con.execute("INSERT INTO candles VALUES (?,-1,0,0,0,0,0)", (pool,))
            out.append(pool)
        K._set(self.con, "day_done:" + day, NOW - 5)
        self.con.execute("INSERT OR REPLACE INTO kv VALUES (?, '')", ("cohort:day_bad:" + day,))
        self.con.execute("INSERT OR REPLACE INTO capture_days VALUES (?,'migr',"
                         "(SELECT COUNT(*) FROM chain_migr WHERE day = ?),1)", (day, day))
        self.con.execute("INSERT OR IGNORE INTO capture_days VALUES (?,'ours_missing',0,1)", (day,))
        self.con.commit()
        return out

    def test_nothing_is_read_or_added_before_the_pages_are_live(self):
        self.listed(DAYS[0], 3)
        self.assertEqual(self.step(NOW, max_calls=50), 0)
        self.assertEqual(self.gk.calls, 0)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM pools").fetchone()[0], 0)
        self.assertFalse(K.done(self.con))
        self.assertIn("CoinGecko reads: waiting for 2026-12-08 22:00 UTC", K.status(self.con, now=NOW))
        self.assertIn("CoinGecko reads: open", K.status(self.con, now=NOW + 10 * H))

    def test_a_zero_in_the_switch_holds_the_reads_past_the_time(self):
        self.listed(DAYS[0], 2)
        K._set(self.con, "pools_go", 0)
        late = NOW + 11 * H                                          # after the default time: the pages are late
        self.assertEqual(self.step(late, max_calls=50), 0)
        self.assertEqual((self.gk.calls, self.con.execute("SELECT COUNT(*) FROM pools").fetchone()[0]), (0, 0))
        self.assertIn("CoinGecko reads: held by the switch", K.status(self.con, now=late))
        K._set(self.con, "pools_go", 1)
        self.assertEqual(self.step(late + 1, max_calls=50), 1 + 2 + 2)
        self.assertEqual(self.con.execute("SELECT MIN(first_seen_ts) FROM pools").fetchone()[0], late + 1)

    def test_the_switch_or_the_time_opens_the_reads(self):
        self.listed(DAYS[0], 2)
        K._set(self.con, "pools_go", 1)
        self.assertEqual(self.step(NOW, max_calls=50), 1 + 2 + 2)    # names, two hourly paths, two minute reads
        self.listed(DAYS[1], 1)
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('cohort:pools_go', '')")
        self.assertEqual(self.step(NOW + 60, max_calls=50), 0)
        self.assertEqual(self.step(NOW + 10 * H, max_calls=50), 3)

    def test_an_added_pool_is_true_about_when_we_saw_it(self):
        pools = self.listed(DAYS[0], 2)
        self.gk.names[pools[0]] = "CAT / SOL"
        K._set(self.con, "pools_go", 1)
        seen = []
        self.gk.on_call = seen.append
        used = self.step(NOW, max_calls=50)
        self.assertEqual(used, self.gk.calls)
        self.assertEqual(len(seen), used)                            # every request went through the budget hook
        r = self.con.execute("SELECT * FROM pools WHERE pool = ?", (pools[0],)).fetchone()
        created = ts(DAYS[0], 1)
        self.assertEqual((r["token"], r["name"], r["dex"], r["launchpad"]),
                         (b58(f"mint:{DAYS[0]}-0-0"), "CAT / SOL", "pumpswap", "pump.fun"))
        self.assertEqual((r["created_ts"], r["first_seen_ts"]), (created, NOW))
        self.assertGreater(r["first_seen_ts"] - r["created_ts"], 168 * H)    # never "young", never "found live"
        self.assertAlmostEqual(r["price0"], 3e-5)
        self.assertAlmostEqual(r["fdv0"], 30_000.0)
        self.assertAlmostEqual(r["peak"], 4e-5)
        candles = [tuple(c) for c in self.con.execute("SELECT ts, o FROM candles WHERE pool = ? ORDER BY ts",
                                                      (pools[0],))]
        self.assertEqual(candles, [(-1, 0.0), (created + H, 3e-5), (created + 2 * H, 3e-5)])
        hour = [p for p in self.gk.paths if p.endswith("/ohlcv/hour")]
        self.assertEqual(len(hour), 2)
        self.assertEqual(self.gk.paths[0], "/networks/solana/pools/multi/" + ",".join(pools))
        self.assertEqual(sorted(p for p, _ in self.deep.seen), sorted(pools))

    def test_hourly_read_is_exactly_the_collectors(self):
        pools = self.listed(DAYS[0], 1)
        K._set(self.con, "pools_go", 1)
        asked = {}
        real = self.gk.get

        def get(path, **params):
            asked[path] = params
            return real(path, **params)
        self.gk.get = get
        self.step(NOW, max_calls=50)
        p = asked[f"/networks/solana/pools/{pools[0]}/ohlcv/hour"]
        self.assertEqual((p["limit"], p["before_timestamp"], p["aggregate"]),
                         (collect.HORIZON_H + 2, ts(DAYS[0], 1) + (collect.HORIZON_H + 2) * H, 1))

    def test_an_existing_pool_is_never_overwritten(self):
        pools = self.listed(DAYS[0], 1)
        token = b58(f"mint:{DAYS[0]}-0-0")
        self.ours(pools[0], token, 123, name="KEEP / SOL")           # it got into the store another way meanwhile
        K._set(self.con, "pools_go", 1)
        self.step(NOW, max_calls=50)
        r = self.con.execute("SELECT name, created_ts, first_seen_ts, price0 FROM pools WHERE pool = ?",
                             (pools[0],)).fetchone()
        self.assertEqual(tuple(r), ("KEEP / SOL", 123, 183, 4e-5))
        self.assertFalse(any("/pools/multi/" in p for p in self.gk.paths))   # no name needed
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM candles WHERE pool = ?", (pools[0],)).fetchone()[0], 3)

    def test_calls_stay_inside_the_share_and_the_return_value_is_the_count(self):
        self.listed(DAYS[0], 40)
        K._set(self.con, "pools_go", 1)
        total = 0
        for k, share in enumerate((0, 1, 2, 7, 7, 31, 100, 100, 100)):
            before = self.gk.calls
            used = self.step(NOW + k, max_calls=share)
            self.assertEqual(used, self.gk.calls - before)
            self.assertLessEqual(used, share)
            total += used
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM pools").fetchone()[0], 40)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM early").fetchone()[0], 40)
        self.assertEqual(sum(p.endswith("/ohlcv/hour") for p in self.gk.paths), 40)   # one hourly read per pool
        self.assertEqual(self.step(NOW + 99, max_calls=100), 0)                      # nothing left to read
        self.assertTrue(K.done(self.con))

    def test_probe_three_of_five_empty_stops_coingecko_for_good(self):
        pools = self.listed(DAYS[0], 8)
        self.gk.empty = set(pools[:2]) | {pools[4]}
        K._set(self.con, "pools_go", 1)
        used = self.step(NOW, max_calls=50)
        self.assertEqual(used, 1 + 5)
        self.assertIn("3 of the first 5", self.kv("cg_off"))
        self.assertEqual(self.step(NOW + 2 * H, max_calls=50), 0)
        self.assertEqual(self.gk.calls, 6)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_cohort").fetchone()[0], 0)
        self.assertTrue(K.done(self.con))                           # the counts stay; nothing more will come
        self.assertIn("stopped: 3 of the first 5", K.status(self.con))

    def test_two_of_five_empty_goes_on(self):
        pools = self.listed(DAYS[0], 8)
        self.gk.empty = set(pools[:2])
        K._set(self.con, "pools_go", 1)
        self.step(NOW, max_calls=50)
        self.assertIsNone(self.kv("cg_off"))
        self.assertEqual(self.kv("probe"), "5:2")
        self.assertEqual(sum(p.endswith("/ohlcv/hour") for p in self.gk.paths), 8)

    def test_an_empty_answer_is_asked_again_after_an_hour_then_marked_and_counted(self):
        pools = self.listed(DAYS[0], 30)
        self.gk.empty = {pools[0]}
        K._set(self.con, "pools_go", 1)
        self.step(NOW, max_calls=100)
        marker = lambda p: self.con.execute("SELECT COUNT(*) FROM candles WHERE pool = ? AND ts = -1",  # noqa: E731
                                            (p,)).fetchone()[0]
        self.assertEqual(marker(pools[0]), 0)                        # no marker yet
        self.assertEqual(int(self.kv("empty:" + pools[0])), NOW)
        self.assertEqual(marker(pools[1]), 1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_cohort").fetchone()[0], 0)   # one read is open
        hour = lambda: sum(p.endswith(pools[0] + "/ohlcv/hour") for p in self.gk.paths)  # noqa: E731
        self.step(NOW + H - 1, max_calls=100)
        self.assertEqual(hour(), 1)                                  # not before an hour has passed
        self.step(NOW + H, max_calls=100)
        self.assertEqual(hour(), 2)
        self.assertEqual(marker(pools[0]), 1)
        self.assertEqual(self.counts("cg_empty"), {DAYS[0]: 1})
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_cohort").fetchone()[0], 30)  # 1 of 30 <= 5 %
        self.step(NOW + 3 * H, max_calls=100)
        self.assertEqual(hour(), 2)                                  # never a third time
        self.assertNotIn(pools[0], [p for p, _ in self.deep.seen])   # no minute read without a price

    def test_an_answer_on_the_second_try_is_stored(self):
        pools = self.listed(DAYS[0], 20)
        self.gk.empty = {pools[0]}
        K._set(self.con, "pools_go", 1)
        self.step(NOW, max_calls=100)
        self.gk.empty = set()
        self.step(NOW + H, max_calls=100)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM candles WHERE pool = ?", (pools[0],)).fetchone()[0], 3)
        self.assertEqual(self.counts("cg_empty"), {DAYS[0]: 0})

    def test_a_pool_coingecko_refuses_is_given_up_after_three_tries_an_outage_concludes_nothing(self):
        import urllib.error
        pools = self.listed(DAYS[0], 25)
        K._set(self.con, "pools_go", 1)
        real, state = self.gk.get, {"mode": "refuse"}

        def get(path, **params):
            if path.endswith("/ohlcv/hour") and pools[0] in path and state["mode"] == "refuse":
                self.gk.calls += 1
                raise urllib.error.HTTPError(path, 400, "Bad Request", None, None)
            if path.endswith("/ohlcv/hour") and state["mode"] == "down":
                self.gk.calls += 1
                raise urllib.error.HTTPError(path, 503, "Unavailable", None, None)
            return real(path, **params)
        self.gk.get = get
        marker = lambda p: self.con.execute("SELECT COUNT(*) FROM candles WHERE pool = ? AND ts = -1",  # noqa: E731
                                            (p,)).fetchone()[0]
        self.step(NOW, max_calls=200)
        self.assertEqual(marker(pools[0]), 0)
        self.assertEqual(sum(marker(p) for p in pools), 24)          # the others are not held up
        state["mode"] = "down"
        more = self.listed(DAYS[1], 3)
        now = NOW
        for k in range(1, 4):
            now += K.CG_WAIT + 1
            self.step(now, max_calls=200)
        self.assertEqual(sum(marker(p) for p in more + pools[:1]), 0)    # an outage marks nothing
        state["mode"] = "refuse"
        self.step(now + K.CG_WAIT + 1, max_calls=200)
        self.step(now + K.CG_WAIT + 2, max_calls=200)
        self.assertEqual(marker(pools[0]), 1)                        # refused three times: counted like an empty answer
        self.assertEqual(self.counts("cg_empty")[DAYS[0]], 1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_cohort").fetchone()[0], 25 + 3)

    def test_minute_read_with_and_without_the_new_keyword(self):
        mine = self.listed(DAYS[0], 1, ours=1)
        K._set(self.con, "pools_go", 1)
        self.assertEqual(self.step(NOW, max_calls=10), 1)
        self.assertEqual(self.deep.seen, [(mine[0], "reread")])
        old = Deep(with_src=False)
        self.patch(_deep=lambda: old)
        other = self.listed(DAYS[1], 1, ours=1)
        self.assertEqual(self.step(NOW + 1, max_calls=10), 1)
        self.assertEqual(old.seen, [(other[0], None)])
        self.assertEqual(self.step(NOW + 2, max_calls=10), 0)        # a pool with an `early` row is not read again

    def test_a_minute_read_that_keeps_failing_is_given_up_after_three_tries(self):
        self.listed(DAYS[0], 2, ours=1)
        K._set(self.con, "pools_go", 1)

        class Bad:
            n = 0

            def early(self, con, gk, pool):
                Bad.n += 1
                raise ValueError("bad candle")
        self.patch(_deep=lambda: Bad())
        for k in range(5):
            self.step(NOW + k, max_calls=10)
        self.assertEqual(Bad.n, 6)
        self.assertTrue(K.done(self.con))

    def test_real_deep_module_is_accepted(self):
        from longtail import deep
        self.patch(_deep=lambda: deep)
        fn = K._early_fn()
        self.assertTrue(callable(fn))

    def test_days_left_out_are_not_read(self):
        self.listed(DAYS[0], 3)
        K._set(self.con, "day_bad:" + DAYS[0], "2 pump.fun pools of ours are not on the chain list")
        K._set(self.con, "pools_go", 1)
        self.assertEqual(self.step(NOW, max_calls=50), 0)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM pools").fetchone()[0], 0)


class Publish(Base):
    def setUp(self):
        super().setUp()
        K._set(self.con, "anchor_ok", 1)
        K._set(self.con, "sigs_done", 1)
        K._set(self.con, "pools_go", 1)
        self.patch(_deep=lambda: Deep(with_src=True))
        self.cg = CoinGecko.listed.__get__(self)
        self.ours_row = Base.ours.__get__(self)

    def test_a_day_is_published_only_when_every_check_passes(self):
        good = self.cg(DAYS[0], 20) + self.cg(DAYS[0], 2, ours=1)
        holes = self.cg(DAYS[1], 10)
        self.gk.empty = {holes[0]}                                  # 1 of 10 without candles: over 5 %
        self.cg(DAYS[2], 4)
        self.con.execute("INSERT OR REPLACE INTO capture_days VALUES (?,'ours_missing',1,1)", (DAYS[2],))
        for k in range(4):
            self.step(NOW + k * H, max_calls=200)
        rows = [tuple(r) for r in self.con.execute("SELECT * FROM chain_cohort ORDER BY pool")]
        want = [tuple(r) for r in self.con.execute("SELECT * FROM chain_migr WHERE day = ? ORDER BY pool", (DAYS[0],))]
        self.assertEqual(rows, want)
        self.assertEqual(len(rows), len(good))
        self.assertEqual(sorted(r[5] for r in rows), [0] * 20 + [1] * 2)
        self.assertIn("1 of 10 pools have no CoinGecko candles", self.kv("day_bad:" + DAYS[1]))
        self.assertIn("1 pump.fun pools of ours are not on the chain list", self.kv("day_bad:" + DAYS[2]))
        self.assertEqual(self.counts("cg_empty"), {DAYS[0]: 0, DAYS[1]: 1})
        self.assertTrue(K.done(self.con))
        text = K.status(self.con)
        self.assertIn(f"{DAYS[0]}", text)
        self.assertIn("published list: 22 pools on 1 days", text)
        self.assertIn("left out: 1 of 10 pools have no CoinGecko candles", text)
        self.assertEqual(sum("left out" in line for line in self.logs), 2)     # each reason is logged once
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_migr").fetchone()[0], 36)   # staging stays

    def test_publishing_twice_adds_nothing(self):
        self.cg(DAYS[0], 3)
        for k in range(3):
            self.step(NOW + k, max_calls=50)
        n = self.con.execute("SELECT COUNT(*) FROM chain_cohort").fetchone()[0]
        self.assertEqual(n, 3)
        K._publish(self.con, self.logs.append, NOW + 9)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_cohort").fetchone()[0], 3)

    def test_done_in_each_state(self):
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('cohort:sigs_done', '')")
        self.assertFalse(K.done(self.con))                           # signatures still paging
        K._set(self.con, "sigs_stopped", "busy page")
        self.assertFalse(K.done(self.con))                           # sample days not settled
        for d in DAYS[1:]:
            K._set(self.con, "day_bad:" + d, "the signature paging did not reach this day")
        self.assertFalse(K.done(self.con))
        self.cg(DAYS[0], 2)
        self.assertFalse(K.done(self.con))                           # listed, CoinGecko reads open
        self.step(NOW, max_calls=3)
        self.assertFalse(K.done(self.con))                           # published needs the minute reads too
        self.step(NOW + 1, max_calls=50)
        self.assertTrue(K.done(self.con))
        K._set(self.con, "off", "anchor not confirmed")
        self.assertTrue(K.done(self.con))


class Pauses(Base):
    """9 Dec 2026, review: what one part cannot read must not stop the parts that can, and nothing is asked again in
    every pass of the collector's loop."""

    def setUp(self):
        super().setUp()
        K._set(self.con, "anchor_ok", 1)

    def test_history_without_an_answer_does_not_stop_the_forward_read(self):
        """The public node answered only the newest hours of the list (measured 8 Dec). The backfill then rests longer
        each time; the forward read must go on every half hour, or it loses its place and the day it was counting."""
        self.patch(SIGS_PAGE=8, SIGS_PAGE_MIN=2, SAMPLE_DAYS=())
        self.history()
        self.w.silent = lambda m, p: (m == "getSignaturesForAddress" and bool(p[1].get("before"))
                                      and p[1]["limit"] <= 8)      # the backfill's pages; the forward read asks 100
        now = NOW
        for _ in range(4):                                           # four backfill pages without an answer
            self.step(now)
            now = int(self.kv("hist_wait"))
        self.step(now)
        self.assertGreater(int(self.kv("hist_wait")) - now, K.TAIL_EVERY)   # the history now rests longer than that
        self.assertIsNone(self.kv("rpc_wait"))
        for hh in (1, 5):
            self.w.ev(ts("2026-12-09", hh), "migr", f"new{hh}")
        self.w.ev(ts("2026-12-10", 0, 5))
        asked = self.w.count("getSignaturesForAddress")
        self.step(now + K.TAIL_EVERY + 60)                           # inside the history's pause
        self.assertEqual(self.w.count("getSignaturesForAddress"), asked + 1)   # the forward read's page, no backfill
        self.assertEqual(self.counts("sigs"), {"2026-12-09": 2})
        self.assertEqual(self.counts("migr"), {"2026-12-09": 2})
        self.assertIn("history reads paused until", K.status(self.con, now + K.TAIL_EVERY + 60))

    def test_an_error_the_client_lets_through_reads_as_no_answer_and_is_not_repeated_in_every_pass(self):
        self.history()
        self.w.boom = lambda w: True                                 # e.g. the far end closed the connection
        self.step(NOW)
        self.assertEqual(self.w.calls, 1)
        self.assertEqual(int(self.kv("rpc_wait")), NOW + K.WAIT_MIN)
        for k in range(1, 20):
            self.step(NOW + 5 * k)                                   # the collector's loop comes back every few seconds
        self.assertEqual(self.w.calls, 1)
        self.assertEqual(len(self.logs), 1)
        self.w.boom = None
        self.step(NOW + K.WAIT_MIN)
        self.assertEqual(self.kv("rpc_fail"), "0")
        self.assertEqual(self.kv("sigs_done"), "1")

    def test_an_answer_nobody_foresaw_rests_the_history_and_is_not_read_again_in_every_pass(self):
        """One transaction the code cannot digest used to be read again in every pass, with every request before it."""
        self.patch(SAMPLE_DAYS=())
        self.history()
        with mock.patch.object(K, "_sigs", side_effect=KeyError("blockTime")):
            self.step(NOW)
            asked = self.w.calls
            self.assertEqual(int(self.kv("hist_wait")), NOW + K.WAIT_MIN)
            self.assertIsNone(self.kv("rpc_wait"))
            for k in range(1, 20):
                self.step(NOW + 5 * k)
            self.assertEqual(self.w.calls, asked)
            self.assertEqual(sum("KeyError" in line for line in self.logs), 1)
        self.step(NOW + K.WAIT_MIN)
        self.assertEqual(self.kv("sigs_done"), "1")

    def test_a_database_error_is_logged_and_is_not_a_node_pause(self):
        self.patch(SAMPLE_DAYS=())
        self.history()
        with mock.patch.object(K, "_sigs", side_effect=sqlite3.OperationalError("database is locked")):
            self.step(NOW)
        self.assertIsNone(self.kv("hist_wait"))
        self.assertIsNone(self.kv("hist_fail"))
        self.assertTrue(any("database is locked" in line for line in self.logs))
        self.step(NOW + 5)
        self.assertEqual(self.kv("sigs_done"), "1")

    def test_the_forward_read_rests_an_hour_at_most_the_history_longer(self):
        self.history()
        self.step(NOW)                                               # start point and backfill
        self.w.ev(ts("2026-12-08", 13))
        self.w.silent = lambda m, p: True
        now, waits = NOW + K.TAIL_EVERY, []
        for _ in range(8):
            self.step(now)
            waits.append(int(self.kv("rpc_wait")) - now)
            now = max(int(self.kv("rpc_wait")), now + K.TAIL_EVERY)  # the forward read's own half hour, or the pause
        self.assertEqual(waits, [300, 600, 1200, 2400, 3600, 3600, 3600, 3600])
        self.assertLess(K.RECENT_WAIT_MAX, K.WAIT_MAX)

    def test_a_gap_too_long_for_one_step_is_a_failed_try_not_a_read_repeated_in_every_pass(self):
        """After a long stop the forward read needs more pages than one step may ask for. It used to start again
        from the top in every pass, with nothing else ever read."""
        self.patch(SAMPLE_DAYS=(), TAIL_PAGE=2)
        self.history()
        self.step(NOW)
        for k in range(40):
            self.w.ev(ts("2026-12-08", 13) + 60 * k)
        clock = {"t": 0.0}

        class Slow:                                                  # ten seconds a request: three fit into a step
            calls = 0

            def call(inner, method, params):
                clock["t"] += 10
                return self.w.call(method, params)
        self.patch(rpc=lambda: Slow(), _clock=lambda: clock["t"])
        now = NOW + K.TAIL_EVERY
        self.step(now)
        first = self.w.count("getSignaturesForAddress")
        tail = K._kvj(self.con, "tail")
        self.assertEqual((tail["fail"], tail["ts"]), (1, now))
        self.step(now + 5)
        self.assertEqual(self.w.count("getSignaturesForAddress"), first)     # not again before its time
        for k in range(1, K.TAIL_FAILS_MAX):
            self.step(now + k * K.TAIL_EVERY)
        self.assertTrue(any("forward read lost" in line for line in self.logs))
        self.assertEqual(K._kvj(self.con, "tail")["fail"], 0)

    def test_done_does_not_wait_for_a_node_that_gives_no_answer(self):
        """The collector keeps its CoinGecko share for this module while done() is False. A node that is out of reach
        must not hold it for good; the first answer makes done() False again."""
        self.history()
        self.w.silent = lambda m, p: True
        now = NOW
        for k in range(K.QUIET_FAILS):
            self.assertFalse(K.done(self.con), k)
            self.step(now)
            now = int(self.kv("rpc_wait"))
        self.assertGreater(now - NOW, 3600)                          # over an hour without an answer
        self.assertTrue(K.done(self.con))
        self.w.silent = None
        self.patch(SIGS_PAGE=4, SIGS_PAGE_MIN=2, RPC_PER_STEP=2)     # the node answers again, the backfill is long
        self.step(now)
        self.assertEqual(self.kv("rpc_fail"), "0")
        self.assertIsNone(self.kv("sigs_done"))
        self.assertFalse(K.done(self.con))

    def test_done_still_waits_for_candles_of_a_listed_day_while_the_node_is_quiet(self):
        K._set(self.con, "sigs_done", 1)
        K._set(self.con, "hist_fail", K.QUIET_FAILS)
        for d in DAYS[1:]:
            K._set(self.con, "day_bad:" + d, "x")
        self.assertTrue(K.done(self.con))                            # 1 Dec is not listed: only the node could list it
        self.con.execute("INSERT INTO chain_migr VALUES ('p1','t1',?,'s',1,0,2)", (DAYS[0],))
        K._set(self.con, "day_done:" + DAYS[0], 1)
        self.assertFalse(K.done(self.con))                           # listed: its candles are CoinGecko's to give

    def test_a_burst_on_a_small_page_is_not_a_busy_account(self):
        self.patch(SAMPLE_DAYS=())
        self.history()
        for k in range(300):                                         # 300 transactions inside five minutes
            self.w.ev(ts("2026-12-04", 12) + k)
        K._set(self.con, "sigs_page", 100)                           # the page was halved earlier
        for k in range(8):
            self.step(NOW + k)
        self.assertIsNone(self.kv("sigs_stopped"))
        self.assertEqual(self.kv("sigs_done"), "1")
        self.assertEqual(self.counts("sigs")["2026-12-04"], 3 + 300)


class Outage(Base):
    """9 Dec 2026, review: CoinGecko not answering rests the reads; it is not asked again in every pass and no pool
    is given up for it."""

    def setUp(self):
        super().setUp()
        K._set(self.con, "anchor_ok", 1)
        K._set(self.con, "sigs_done", 1)
        K._set(self.con, "pools_go", 1)
        self.deep = Deep(with_src=True)
        self.patch(_deep=lambda: self.deep)
        self.down = False
        real = self.gk.get

        def get(path, **params):
            if self.down:
                self.gk.calls += 5                                   # the client's five tries, then it gives up
                raise RuntimeError("CoinGecko unreachable: " + path)
            return real(path, **params)
        self.gk.get = get

    def listed(self, day, n, ours=0):
        out = []
        for k in range(n):
            pool, token = b58(f"pool:{day}-{ours}-{k}"), b58(f"mint:{day}-{ours}-{k}")
            self.con.execute("INSERT INTO chain_migr VALUES (?,?,?,?,?,?,?)",
                             (pool, token, day, "sig", ts(day, 1) + k, ours, NOW - 5))
            if ours:
                self.ours(pool, token, ts(day, 1) + k, seen_after=40 * 24 * H)
                self.con.execute("INSERT INTO candles VALUES (?,?,1,1,1,1,1)", (pool, ts(day, 2)))
                self.con.execute("INSERT INTO candles VALUES (?,-1,0,0,0,0,0)", (pool,))
            out.append(pool)
        K._set(self.con, "day_done:" + day, NOW - 5)
        self.con.execute("INSERT OR REPLACE INTO capture_days VALUES (?,'ours_missing',0,1)", (day,))
        self.con.commit()
        return out

    def test_hourly_reads_rest_after_an_outage_and_go_on_after_it(self):
        pools = self.listed(DAYS[0], 6)
        self.down = True
        self.assertEqual(self.step(NOW, max_calls=40), 5)            # the names request
        self.assertEqual(int(self.kv("cg_wait")), NOW + K.CG_WAIT)
        for k in range(1, 30):
            self.assertEqual(self.step(NOW + 10 * k, max_calls=40), 0)   # not asked again in every pass
        self.assertEqual(sum("CoinGecko reads pause" in line for line in self.logs), 1)
        self.assertIn("paused after an error", K.status(self.con, NOW + 60))
        self.down = False
        self.step(NOW + K.CG_WAIT, max_calls=40)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM candles WHERE ts = -1").fetchone()[0], 6)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_cohort").fetchone()[0], 6)
        self.assertEqual(len(pools), 6)

    def test_an_outage_during_the_minute_reads_gives_up_no_pool(self):
        pools = self.listed(DAYS[0], 12, ours=1)
        self.down, now, used = True, NOW, []
        for k in range(8):                                           # over an hour of outage, a try every ten minutes
            used.append(self.step(now, max_calls=40))
            now += K.CG_WAIT + 1
        self.assertEqual(used, [5] * 8)                              # one read a try, not the whole share
        self.assertEqual(self.deep.seen, [])
        self.assertEqual(len(K._minute_due(self.con, [DAYS[0]])), 12)    # every pool is still to be read
        self.assertFalse(K.done(self.con))
        self.down = False
        self.step(now, max_calls=40)
        self.assertEqual(sorted(p for p, _src in self.deep.seen), sorted(pools))
        self.assertTrue(K.done(self.con) or K.SAMPLE_DAYS[1:] != ())

    def marked(self, pool):
        return self.con.execute("SELECT COUNT(*) FROM candles WHERE pool = ? AND ts = -1", (pool,)).fetchone()[0]

    def test_one_pool_that_never_answers_does_not_hold_up_the_others(self):
        pools = self.listed(DAYS[0], 30)
        real = self.gk.get

        def get(path, **params):
            if pools[0] in path and path.endswith("/ohlcv/hour"):
                self.gk.calls += 5
                raise RuntimeError("CoinGecko unreachable: " + path)
            return real(path, **params)
        self.gk.get = get
        now = NOW
        for k in range(3):
            self.step(now, max_calls=40)
            now += K.CG_WAIT + 1
        self.assertEqual(sum(self.marked(p) for p in pools[1:]), 29)     # the others are read
        self.assertEqual(self.marked(pools[0]), 0)
        while now < NOW + 2 * K.ERR_APART:                           # its tries count once an hour
            self.step(now, max_calls=40)
            self.assertEqual(self.marked(pools[0]), 0)
            now += K.CG_WAIT + 1
        self.step(now, max_calls=40)
        self.assertEqual(self.marked(pools[0]), 1)                   # three tries over two hours: like an empty answer
        self.assertEqual(self.kv("hour_err:" + pools[0]), "3")
        self.assertEqual(self.counts("cg_empty")[DAYS[0]], 1)

    def test_an_outage_gives_up_not_even_the_last_pool_in_the_line(self):
        """With one pool left every try of an outage falls on it; three tries ten minutes apart gave it up."""
        hourly = self.listed(DAYS[0], 1)[0]
        minute = self.listed(DAYS[1], 1, ours=1)[0]
        self.con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, launchpad) VALUES "
                         "(?, 'mint', '', 'pumpswap', ?, ?, 'pump.fun')", (hourly, ts(DAYS[0], 1), NOW - 5))
        self.con.commit()                                            # its name was read in an earlier pass
        self.down, now = True, NOW
        while now < NOW + 2 * K.ERR_APART - K.CG_WAIT:               # close to two hours without an answer
            self.step(now, max_calls=40)
            now += K.CG_WAIT + 1
        self.assertEqual(self.marked(hourly), 0)
        self.down = False
        self.step(now, max_calls=40)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM candles WHERE pool = ? AND ts > 0",
                                          (hourly,)).fetchone()[0], 2)
        self.assertEqual(self.counts("cg_empty").get(DAYS[0], 0), 0)
        self.assertIn(minute, [p for p, _src in self.deep.seen])     # and the minute read was not given up either

    def test_an_outage_during_the_minute_reads_of_one_pool_does_not_give_it_up(self):
        minute = self.listed(DAYS[0], 1, ours=1)[0]
        self.down, now = True, NOW
        while now < NOW + 2 * K.ERR_APART - K.CG_WAIT:
            self.assertEqual(self.step(now, max_calls=40), 5)
            self.assertEqual(K._minute_due(self.con, [DAYS[0]]), [minute])
            now += K.CG_WAIT + 1
        self.down = False
        self.step(now, max_calls=40)
        self.assertEqual(self.deep.seen, [(minute, "reread")])

    def test_a_refused_key_gives_up_no_pool(self):
        """401 or 403 says nothing about the pool: thirty pools a pass were counted as refused, three passes gave
        them all up."""
        import urllib.error
        pools = self.listed(DAYS[0], 6)
        real, refuse = self.gk.get, [True]

        def get(path, **params):
            if refuse[0] and path.endswith("/ohlcv/hour"):
                self.gk.calls += 1
                raise urllib.error.HTTPError(path, 401, "Unauthorized", None, None)
            return real(path, **params)
        self.gk.get = get
        now, used = NOW, []
        for k in range(6):
            used.append(self.step(now + 5 * k, max_calls=40))
        self.assertEqual(used, [2, 0, 0, 0, 0, 0])                   # the names and one read, then the reads rest
        for k in range(1, 7):
            self.step(now + (K.CG_WAIT + 1) * k, max_calls=40)
        self.assertEqual(sum(self.marked(p) for p in pools), 0)
        refuse[0] = False
        self.step(now + (K.CG_WAIT + 1) * 7, max_calls=40)
        self.assertEqual(sum(self.marked(p) for p in pools), 6)
        self.assertEqual(self.counts("cg_empty").get(DAYS[0], 0), 0)

    def test_names_that_are_refused_do_not_hold_up_the_candles(self):
        import urllib.error
        pools = self.listed(DAYS[0], 3)
        real = self.gk.get

        def get(path, **params):
            if "/pools/multi/" in path:
                self.gk.calls += 1
                raise urllib.error.HTTPError(path, 400, "Bad Request", None, None)
            return real(path, **params)
        self.gk.get = get
        self.step(NOW, max_calls=40)
        rows = self.con.execute("SELECT name FROM pools WHERE pool IN (?,?,?)", pools).fetchall()
        self.assertEqual([r[0] for r in rows], ["", "", ""])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM candles WHERE ts = -1").fetchone()[0], 3)
        self.assertIsNone(self.kv("cg_wait"))


class Flow(Base):
    def test_from_nothing_to_a_published_day(self):
        self.history()
        p = self.sample_days()
        for k in range(1, 5):                                        # fresh live pools for the anchor check
            when = NOW - 700 * k
            pool, token, _ = self.w.ev(when, "migr", f"L{k}")
            self.ours(pool, token, when)
        a1 = p["A1"]
        self.ours(a1[0], a1[1], ts(DAYS[0], 1), seen_after=30 * 24 * H)
        self.con.execute("INSERT INTO candles VALUES (?,?,1,1,1,1,1)", (a1[0], ts(DAYS[0], 2)))
        self.patch(_deep=lambda: Deep(with_src=True), POOLS_FROM_TS=NOW + 300)
        total, k = 0, 0
        while not K.done(self.con):
            total += self.step(NOW + 60 * k, max_calls=25)
            k += 1
            self.assertLess(k, 100)
        self.assertEqual(total, self.gk.calls)
        self.assertEqual(self.kv("anchor_ok"), "1")
        self.assertEqual({r[0] for r in self.con.execute("SELECT DISTINCT day FROM chain_cohort")}, set(DAYS))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_cohort").fetchone()[0], 9)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chain_cohort WHERE ours = 1").fetchone()[0], 1)
        added = self.con.execute("SELECT COUNT(*), MIN(first_seen_ts) FROM pools WHERE pool IN "
                                 "(SELECT pool FROM chain_cohort WHERE ours = 0)").fetchone()
        self.assertEqual(added[0], 8)
        self.assertGreaterEqual(added[1], NOW + 300)                 # none before the pages are live
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM early").fetchone()[0], 9)
        onchain = self.counts("onchain")
        self.assertEqual(onchain["2026-11-29"], round(3 * (3 / 12 + 2 / 7 + 4 / 7) / 3))
        self.assertEqual(self.counts("migr"), {DAYS[0]: 3, DAYS[1]: 2, DAYS[2]: 4})
        for line in K.status(self.con).splitlines():
            self.assertNotIn("Traceback", line)
        self.assertIn("published list: 9 pools on 3 days", K.status(self.con))
        calls = (self.w.calls, self.gk.calls)
        self.step(NOW + 60 * k + 5, max_calls=25)                    # done: only the forward read when due
        self.assertEqual((self.w.calls, self.gk.calls), calls)

    def test_status_command_is_read_only(self):
        K._set(self.con, "anchor_ok", 1)
        self.con.commit()
        path = os.path.join(self.tmp.name, "survival.db")
        size, mtime = os.path.getsize(path), os.path.getmtime(path)
        out = io.StringIO()
        with mock.patch.object(store, "path", lambda: path), contextlib.redirect_stdout(out):
            self.assertEqual(K.main(["--status"]), 0)
        self.assertIn("anchor", out.getvalue())
        self.assertIn("confirmed", out.getvalue())
        self.assertEqual((os.path.getsize(path), os.path.getmtime(path)), (size, mtime))
        self.assertEqual(self.w.calls, 0)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(K.main([]), 2)
        missing = os.path.join(self.tmp.name, "none.db")
        with mock.patch.object(store, "path", lambda: missing), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(K.main(["--status"]), 0)
        self.assertFalse(os.path.exists(missing))


if __name__ == "__main__":
    unittest.main()
