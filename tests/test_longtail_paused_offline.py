"""8.12.2026 (owner: "Skupljaj samo ono što stranice čitaju"), without network: the hackathon collection stops filling
the tables nothing reads, each behind a switch that is off by default; what the pages read is requested as before;
the calls not made are spent on nothing else; no row is deleted; the morning report and the health line say what is
paused and never raise an alarm for it."""
import contextlib
import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
import unittest.mock as mock
from datetime import datetime, timezone

from longtail import deep, jobs, paused, store, wallets

ALL_ON = {"collect": {name: True for name in paused.SWITCHES}}
PAUSED_TABLES = ("seconds", "holders", "trending", "early_trades", "liq")
# 10.12. (Helius plan, Faza 0): with early_trades off a complete sniper read still keeps the first buy of each of its
# first 10 buyers (deep._gecko_first_buyers); only those rows, never the other trades
FIRST_BUYER_ROWS = "SELECT COUNT(*) FROM early_trades WHERE side = 'buy'"


def trade(tx, wallet, ts, kind="buy", usd=100.0):
    a = {"block_timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts)), "kind": kind, "tx_hash": tx,
         "tx_from_address": wallet, "volume_in_usd": str(usd)}
    if kind == "buy":
        a.update(from_token_address=deep.WSOL, from_token_amount="1", to_token_amount="1000")
    else:
        a.update(to_token_address=deep.WSOL, to_token_amount="1", from_token_amount="1000")
    return a


class API:
    """A Pro client without network. Every request is recorded in .paths and counted the way the real client does."""
    pro = True
    base = "https://example.invalid/onchain"

    def __init__(self, created=None, trades=None):
        self.calls, self.paths, self.on_call = 0, [], None
        self.created = created or {}     # pool -> creation time: its candles start there
        self.trades = trades or {}       # pool -> [trade attributes]

    def _hit(self, path):
        self.calls += 1
        self.paths.append(path)
        if self.on_call:
            self.on_call(path)

    def graduations(self, dex="pumpswap", pages=3, **_):
        self._hit("megafilter")
        return []

    def pools(self, addrs):
        if addrs:
            self._hit("/pools/multi")
        return []

    def get(self, path, **kw):
        self._hit(path)
        if path == "/key":
            return {"current_total_monthly_calls": 1000, "current_remaining_monthly_calls": 499000}
        if "/ohlcv/" in path:
            pool, tf = path.split("/pools/")[1].split("/")[0], path.rsplit("/", 1)[1]
            c, step = self.created.get(pool), {"second": 1, "minute": 60, "hour": 3600}[tf]
            rows = [[c + step * i, 5e-5, 6e-5, 4e-5, 5e-5, 100] for i in range(20)] if c else []
            return {"data": {"attributes": {"ohlcv_list": rows}}}
        if path.endswith("/trades"):
            pool = path.split("/pools/")[1].split("/")[0]
            return {"data": [{"attributes": a} for a in self.trades.get(pool, [])], "meta": {"next_cursor": None}}
        if path.endswith("/holders_chart"):
            return {"data": {"attributes": {"token_holders_list": [["2026-12-01T00:00:00Z", 10]]}}}
        if path.endswith("/top_traders"):
            return {"data": {"attributes": {"traders": [{"address": "W9", "realized_pnl_usd": "5"}]}}}
        if path.endswith("/trending_pools"):
            return {"data": [{"attributes": {"address": "TP", "name": "T / SOL", "fdv_usd": "1000"},
                              "relationships": {"base_token": {"data": {"id": "solana_Tpump"}}}}]}
        if path.endswith("/pools"):      # the main pool of a token
            return {"data": [{"attributes": {"address": "PX"}}]}
        return {"data": []}

    def asked(self, part):
        return [p for p in self.paths if part in p]


def add_pool(con, pool, created, seen=None, p0=5e-5, peak=None):
    con.execute("INSERT INTO pools (pool, token, dex, launchpad, created_ts, first_seen_ts, price0, fdv0, peak) "
                "VALUES (?,?,?,?,?,?,?,?,?)", (pool, pool + "pump", "pumpswap", "pump.fun", int(created),
                                                int(seen if seen is not None else created + 60), p0, p0 * 1e9, peak))


def count(con, table):
    return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def ledger(con):
    return {(r[0], r[1]): r[2] for r in con.execute("SELECT job, kind, SUM(n) FROM paused_calls GROUP BY job, kind")}


class Base(unittest.TestCase):
    def setUp(self):
        paused.use({})                    # the shipped default: every switch off
        self.addCleanup(paused.use, None)

    def new_db(self, name="s.db"):
        con = store.connect(os.path.join(tempfile.mkdtemp(), name))
        self.addCleanup(con.close)
        return con


class Switches(Base):
    def test_shipped_config_collects_none_of_them(self):
        """10.12. (Helius plan, Faza 0): holders is on again (hkanaliza reads it for holder_growth); the rest stay
        off."""
        with open(paused.PATH, encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertEqual({k: v for k, v in cfg["collect"].items() if k not in paused.LT2},
                         {name: name == "holders" for name in paused.SWITCHES})
        self.assertEqual(cfg["paused_since"], "2026-12-08")
        paused.use(None)                  # read the file itself
        for name in paused.SWITCHES:
            self.assertEqual(paused.on(name), name == "holders", name)

    def test_shipped_config_runs_the_lt2_jobs(self):
        """8.12. (Graduation Survival 2): the jobs that fill the new tracker tables have switches in the same block.
        They are on as shipped, except the one that is not built yet; they are not paused reads."""
        with open(paused.PATH, encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertEqual({k: v for k, v in cfg["collect"].items() if k in paused.LT2},
                         {"life": True, "crash": True, "creator": True, "capture": True, "cohort": True,
                          "dumpers": False, "sellers": True})
        self.assertIs(cfg["lt2_in_collector"], False)
        self.assertEqual(set(paused.LT2) & set(paused.SWITCHES), set())
        # the night pass of the sellers makes no CoinGecko call, so it is a switch but not a job of the slot
        self.assertEqual(set(jobs.LT2_JOBS) | {"sellers"}, set(paused.LT2))
        self.assertNotIn("sellers", jobs.LT2_JOBS)
        paused.use(None)
        self.assertEqual([n for n in paused.LT2 if paused.on(n)],
                         ["life", "crash", "creator", "capture", "cohort", "sellers"])
        self.assertFalse(paused.flag("lt2_in_collector"))
        self.assertEqual(paused.config()["collect"]["life"], True)

    def test_lt2_switches_follow_the_same_rule(self):
        for name in paused.LT2:                                  # the default of this class: an empty config
            self.assertFalse(paused.on(name), name)
        paused.use({"collect": {"life": True, "crash": "true", "creator": 1}, "lt2_in_collector": "yes"})
        self.assertTrue(paused.on("life"))
        self.assertFalse(paused.on("crash"))                     # only a JSON true turns one on
        self.assertFalse(paused.on("creator"))
        self.assertFalse(paused.flag("lt2_in_collector"))
        paused.use({"lt2_in_collector": True})
        self.assertTrue(paused.flag("lt2_in_collector"))
        self.assertFalse(paused.flag("collect"))
        self.assertFalse(paused.flag("no_such_key"))
        # they are not paused reads: the list of tables that are not filled and the owner's line do not change
        on = {"collect": {name: True for name in paused.LT2}}
        off = {"collect": {name: False for name in paused.LT2}}
        self.assertEqual(paused.tables(on), paused.tables(off))
        self.assertEqual(paused.status(cfg=on, db="/nonexistent/x.db")["names"],
                         paused.status(cfg=off, db="/nonexistent/x.db")["names"])
        self.assertEqual(paused.line(cfg=on, db="/nonexistent/x.db"), paused.line(cfg=off, db="/nonexistent/x.db"))

    def test_off_is_the_default_and_only_true_turns_one_on(self):
        for name in paused.SWITCHES:
            self.assertFalse(paused.on(name), name)
        paused.use({"collect": {"seconds": True, "holders": "true", "trending": 1, "unknown": True}})
        self.assertTrue(paused.on("seconds"))
        self.assertFalse(paused.on("holders"))       # a string is not a switch turned on
        self.assertFalse(paused.on("trending"))
        self.assertFalse(paused.on("unknown"))
        self.assertFalse(paused.on("top_traders"))   # one switch per writer: the others stay off
        paused.use({"collect": "broken"})
        self.assertFalse(paused.on("seconds"))

    def test_missing_or_broken_file_means_off(self):
        d = tempfile.mkdtemp()
        bad = os.path.join(d, "config.json")
        with open(bad, "w") as f:
            f.write("{not json")
        for p in (bad, os.path.join(d, "none.json")):
            with mock.patch.object(paused, "PATH", p):
                paused.use(None)
                self.assertEqual([n for n in (*paused.SWITCHES, *paused.LT2) if paused.on(n)], [], p)
                self.assertFalse(paused.flag("lt2_in_collector"))
        paused.use(None)

    def test_tables_lists_exactly_what_is_not_filled(self):
        self.assertEqual(paused.tables(), {
            ("survival.db", "seconds"), ("survival.db", "holders"), ("survival.db", "trending"),
            ("survival.db", "early_trades"), ("survival.db", "liq"), ("insajderi.db", "i2_cg_pnl"),
            ("insajderi.db", "i2_cg_tok"), ("insajderi.db", "i2_cg_wallet")})
        paused.use(ALL_ON)
        self.assertEqual(paused.tables(), set())

    def test_the_tables_pages_read_are_behind_no_switch(self):
        off = {t for _db, t in paused.tables()}
        for t in ("pools", "obs", "candles", "calls", "kv", "early", "snipers", "i2_trades", "i2_src"):
            self.assertNotIn(t, off)

    def test_schema_is_added_to_an_older_database_without_touching_it(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        con = store.connect(path)
        con.execute("DROP TABLE paused_calls")       # a database from before 8.12. (the test's own, empty tables)
        con.execute("DROP TABLE paused_seen")
        con.execute("INSERT INTO seconds (pool, n) VALUES ('X', 900)")
        con.execute("INSERT INTO early_trades VALUES ('X', 'tx', 'W', 1, 'buy', 1, 1, 1)")
        con.commit()
        con.close()
        con = store.connect(path)
        self.addCleanup(con.close)
        self.assertEqual(count(con, "paused_calls"), 0)
        self.assertEqual(count(con, "paused_seen"), 0)
        self.assertEqual(con.execute("SELECT n FROM seconds WHERE pool='X'").fetchone()[0], 900)   # still readable
        self.assertEqual(count(con, "early_trades"), 1)


class LiveReads(Base):
    """What live_deep, the trending step and the sniper read request and store for pools we saw being born."""

    def setUp(self):
        super().setUp()
        self.now = n = int(time.time())
        self.created = {"L1": n - 40 * 60, "L2": n - 7 * 3600, "L3": n - 30 * 3600}
        c = self.created["L1"]
        self.trades = {"L1": [trade("t5", "W9", c + 4000), trade("t4", "W1", c + 600, "sell"),
                              trade("t3", "W3", c + 400, usd=50), trade("t2", "W2", c + 20),
                              trade("t1", "W1", c + 10, usd=300)]}

    def _db(self):
        con = self.new_db()
        for pool, created in self.created.items():
            add_pool(con, pool, created)
        con.execute("INSERT INTO snipers (pool, n_trades) VALUES ('L2', 0), ('L3', 0)")   # read at their 35 minutes
        con.execute("INSERT INTO early (pool, src, n_min) VALUES ('L3', 'minute', 300)")
        con.commit()
        return con

    def test_live_pass_requests_only_what_pages_read(self):
        con, gk = self._db(), API(self.created, self.trades)
        jobs.live_deep(con, gk, self.now)
        self.assertEqual(gk.paths, ["/networks/solana/pools/L1/trades", "/networks/solana/pools/L2/ohlcv/minute"])
        self.assertEqual(gk.asked("/ohlcv/second") + gk.asked("/holders_chart"), [])
        self.assertEqual(con.execute("SELECT n_trades FROM snipers WHERE pool='L1'").fetchone()[0], 4)
        self.assertGreater(con.execute("SELECT n_min FROM early WHERE pool='L2'").fetchone()[0], 0)
        for t in PAUSED_TABLES:
            self.assertEqual(count(con, t), 3 if t == "early_trades" else 0, t)   # L1's 3 first buyers (Faza 0)
        self.assertEqual(con.execute(FIRST_BUYER_ROWS).fetchone()[0], 3)
        self.assertEqual(ledger(con), {("live", "seconds"): 1, ("live", "holders"): 1})
        jobs.live_deep(con, gk, self.now + 300)      # the next pass: nothing is counted twice, nothing is requested
        self.assertEqual(gk.calls, 2)
        self.assertEqual(ledger(con), {("live", "seconds"): 1, ("live", "holders"): 1})

    def test_switches_on_collect_as_before(self):
        paused.use(ALL_ON)
        con, gk = self._db(), API(self.created, self.trades)
        jobs.live_deep(con, gk, self.now)
        self.assertEqual(len(gk.asked("/pools/L1/ohlcv/second")), 1)
        self.assertEqual(len(gk.asked("/tokens/L3pump/holders_chart")), 1)
        self.assertEqual(gk.calls, 4)
        self.assertEqual(count(con, "seconds"), 1)
        self.assertEqual(count(con, "holders"), 1)
        self.assertEqual(count(con, "early_trades"), 4)
        self.assertEqual(ledger(con), {})

    def test_holders_backlog_is_read_a_few_a_pass(self):
        """10.12. (review): with holders back on, every young pool it passed over while paused is due at once; one
        live pass reads at most LIVE_HOLDERS of them (oldest first) and the next passes read the rest."""
        paused.use({"collect": {"holders": True}})
        con, n = self.new_db(), self.now
        for i in range(5):
            add_pool(con, f"H{i}", n - 2 * 86400 - i * 3600)
            con.execute("INSERT INTO snipers (pool, n_trades) VALUES (?, 0)", (f"H{i}",))
            con.execute("INSERT INTO early (pool, src, n_min) VALUES (?, 'minute', 300)", (f"H{i}",))
        con.commit()
        gk = API()
        with mock.patch.object(jobs, "LIVE_HOLDERS", 2):
            for k in range(3):
                jobs.live_deep(con, gk, n + 300 * k)
                self.assertEqual(count(con, "holders"), min(5, 2 * (k + 1)))
            jobs.live_deep(con, gk, n + 900)
        self.assertEqual([p.split("/tokens/")[1].split("pump")[0] for p in gk.asked("/holders_chart")],
                         ["H4", "H3", "H2", "H1", "H0"])
        self.assertEqual(gk.calls, 5)
        self.assertEqual(jobs.LIVE_HOLDERS, 20)

    def test_sniper_summary_is_the_same_without_storing_the_trades(self):
        got = {}
        for keep in (True, None):                    # None: the switch decides (off)
            con = self._db()
            kw = {} if keep is None else {"keep_trades": keep}
            deep.snipers(con, API(self.created, self.trades), "L1", **kw)
            got[keep] = (tuple(con.execute("SELECT * FROM snipers WHERE pool='L1'").fetchone()),
                         count(con, "early_trades"))
        self.assertEqual(got[True][0], got[None][0])
        self.assertEqual(got[None][0][1:3], (4, 3))                 # trades in the window, buyers
        self.assertAlmostEqual(got[None][0][5], 0.5)                # early buyers who sold within 30 min
        # the trades themselves: kept only when on; off, the first buy of each of the 3 first buyers (Faza 0)
        self.assertEqual((got[True][1], got[None][1]), (4, 3))

    def test_trending_snapshot_is_not_requested(self):
        con, gk = self._db(), API()
        self.assertFalse(jobs.trending_step(con, gk, self.now))
        self.assertEqual(gk.calls, 0)
        self.assertEqual(count(con, "trending"), 0)
        self.assertEqual(ledger(con), {("live", "trending"): 2})    # the two calls of one snapshot
        paused.use({"collect": {"trending": True}})
        self.assertTrue(jobs.trending_step(con, gk, self.now))
        self.assertEqual(gk.paths, ["/networks/solana/trending_pools"] * 2)
        self.assertEqual(count(con, "trending"), 2)
        self.assertEqual(ledger(con), {("live", "trending"): 2})

    def test_liquidity_events_stay_uncollected(self):
        con, gk = self._db(), API()
        deep.liq(con, gk, "L1")
        self.assertEqual((gk.calls, count(con, "liq")), (0, 0))
        paused.use({"collect": {"liq": True}})
        deep.liq(con, gk, "L1")
        self.assertEqual((gk.calls, count(con, "liq")), (1, 1))

    def test_collected_rows_stay_when_a_read_is_off(self):
        con = self._db()
        con.execute("INSERT INTO seconds (pool, n) VALUES ('OLD', 900)")
        con.execute("INSERT INTO holders (pool, at_grad) VALUES ('OLD', 77)")
        con.execute("INSERT INTO trending VALUES (1, 'trending_5m', 1, 'OLD', 'T', 'n', 1)")
        con.execute("INSERT INTO early_trades VALUES ('OLD', 'tx', 'W', 1, 'buy', 1, 1, 1)")
        con.commit()
        gk = API(self.created, self.trades)
        jobs.live_deep(con, gk, self.now)
        jobs.trending_step(con, gk, self.now)
        jobs.deep_hist_step(con, gk, max_calls=40, now=self.now)
        # early_trades: OLD's row stays; L1's 3 first buyers come with its sniper read (Faza 0)
        self.assertEqual([count(con, t) for t in ("seconds", "holders", "trending", "early_trades")], [1, 1, 1, 4])
        self.assertEqual(con.execute("SELECT COUNT(*) FROM early_trades WHERE pool='OLD'").fetchone()[0], 1)
        self.assertEqual(con.execute("SELECT at_grad FROM holders WHERE pool='OLD'").fetchone()[0], 77)


class DeepHistory(Base):
    def setUp(self):
        super().setUp()
        self.now = n = int(time.time())
        self.created = {"A": n - 40 * 86400, "B": n - 10 * 86400, "E": n - 90 * 86400}

    def _db(self):
        con, n = self.new_db(), self.now
        add_pool(con, "A", n - 40 * 86400, n - 30 * 86400)       # old, has its minute candles
        add_pool(con, "B", n - 10 * 86400, n - 2 * 86400)        # history, nothing yet
        add_pool(con, "C", n - 3 * 86400)                        # live: live_deep's job
        add_pool(con, "D", n - 60 * 86400, n - 30 * 86400, p0=1e-7)   # dust: not a graduation
        add_pool(con, "E", n - 90 * 86400, n - 30 * 86400)       # history, older than the trades window
        con.execute("INSERT INTO early (pool, src, n_min) VALUES ('A', 'minute', 300)")
        for pool in "ABCDE":                                     # paths already stored
            con.execute("INSERT INTO candles VALUES (?, -1, 0, 0, 0, 0, 0)", (pool,))
        con.commit()
        return con

    def test_step_reads_what_pages_read_and_only_notes_the_rest(self):
        con, gk, st = self._db(), API(self.created), {}
        used = jobs.deep_hist_step(con, gk, max_calls=40, now=self.now, out=st)
        self.assertEqual(sorted(p.split("/pools/")[1] for p in gk.paths),
                         ["B/ohlcv/minute", "B/trades", "E/ohlcv/minute"])
        self.assertEqual(used, 3)
        self.assertEqual(st["paused"], 6)            # second candles and holders of A, B, E: walked, not requested
        self.assertEqual({r[0] for r in con.execute("SELECT pool FROM early WHERE n_min > 0")}, {"A", "B", "E"})
        self.assertEqual({r[0] for r in con.execute("SELECT pool FROM snipers")}, {"B"})
        for t in PAUSED_TABLES:
            self.assertEqual(count(con, t), 0, t)
        self.assertEqual(ledger(con), {("deep_hist", "seconds"): 3, ("deep_hist", "holders"): 3})
        st = {}
        self.assertEqual(jobs.deep_hist_step(con, gk, max_calls=40, now=self.now + 60, out=st), 0)
        self.assertEqual(st["paused"], 0)            # noted once: not due again, not counted twice
        self.assertEqual(ledger(con), {("deep_hist", "seconds"): 3, ("deep_hist", "holders"): 3})

    def test_paused_reads_come_out_of_the_same_allowance(self):
        """Step by step the allowance goes exactly as when every read was made: a pool passed over takes one call
        of the step, so the reads the pages need are neither earlier nor more than before."""
        def run(cfg):
            paused.use(cfg)
            con, gk, steps = self._db(), API(self.created), []
            for i in range(4):
                st = {}
                used = jobs.deep_hist_step(con, gk, max_calls=3, now=self.now + i, out=st)
                steps.append((used, st["paused"]))
            return steps, gk.asked("/ohlcv/minute") + gk.asked("/trades"), gk.calls
        on_steps, on_reads, on_calls = run(ALL_ON)
        off_steps, off_reads, off_calls = run({})
        self.assertEqual(on_steps, [(3, 0), (3, 0), (3, 0), (0, 0)])
        self.assertEqual(off_steps, [(3, 0), (0, 3), (0, 3), (0, 0)])
        self.assertEqual(off_reads, on_reads)        # the same page-read requests
        self.assertEqual((on_calls, off_calls), (9, 3))

    def test_a_note_hides_a_pool_only_while_the_read_is_off(self):
        con = self._db()
        self.assertEqual(jobs.deep_due(con, "seconds", self.now), ["B", "A", "E"])
        paused.skip(con, "deep_hist", "seconds", "B", self.now)
        self.assertEqual(jobs.deep_due(con, "seconds", self.now, skip_noted=True), ["A", "E"])
        self.assertEqual(jobs.deep_due(con, "holders", self.now, skip_noted=True), ["B", "A", "E"])   # per kind
        self.assertEqual(jobs.deep_due(con, "seconds", self.now), ["B", "A", "E"])

    def test_switching_back_on_reads_again(self):
        con, gk = self._db(), API(self.created)
        jobs.deep_hist_step(con, gk, max_calls=40, now=self.now)
        self.assertEqual(gk.asked("/ohlcv/second") + gk.asked("/holders_chart"), [])
        paused.use({"collect": {"seconds": True, "holders": True}})
        st = {}
        used = jobs.deep_hist_step(con, gk, max_calls=40, now=self.now + 60, out=st)
        self.assertEqual((used, st["paused"]), (6, 0))
        self.assertEqual(len(gk.asked("/ohlcv/second")), 3)
        self.assertEqual(len(gk.asked("/holders_chart")), 3)
        self.assertEqual((count(con, "seconds"), count(con, "holders")), (3, 3))


class WalletStep(Base):
    def setUp(self):
        super().setUp()
        self.now = n = int(time.time())
        self.con = self.new_db()
        add_pool(self.con, "G1", n - 3 * 86400, p0=1.0, peak=1.6)     # graduations that reached 1.5x: candidates
        add_pool(self.con, "G2", n - 4 * 86400, p0=1.0, peak=2.0)
        add_pool(self.con, "G3", n - 4 * 86400, p0=1.0, peak=1.1)
        self.con.commit()
        self.icon = sqlite3.connect(":memory:")
        self.addCleanup(self.icon.close)
        self.icon.row_factory = sqlite3.Row
        self.icon.executescript(
            "CREATE TABLE i2_trades (mint TEXT, wallet TEXT, sig TEXT, ts INTEGER, slot INTEGER, side TEXT, sol REAL, "
            "tokens REAL, payer TEXT, tacct TEXT, PRIMARY KEY (sig, wallet, mint));"
            "CREATE TABLE i2_fetch (key TEXT PRIMARY KEY, ts INTEGER, credits INTEGER, n_tx INTEGER, complete INTEGER);"
            "CREATE TABLE i2_events (eid TEXT PRIMARY KEY, kind TEXT, token TEXT, t0 INTEGER, tier TEXT);")
        wallets.ensure(self.icon)
        self.icon.execute("INSERT INTO i2_events VALUES ('e1', 'jump', 'EV1', ?, 'pumpa2')", (n - 3600,))
        # collected before the pause: must stay exactly as it is
        self.icon.execute("INSERT INTO i2_cg_pnl (token, wallet, realized_usd, src) VALUES ('OLD', 'W0', 9, ?)",
                          (wallets.SRC,))
        self.icon.execute("INSERT INTO i2_cg_tok (token, why, winner, src) VALUES ('OLD', 'grad15', 1, ?)",
                          (wallets.SRC,))
        self.icon.execute("INSERT INTO i2_cg_wallet (wallet, n_tokens, src) VALUES ('WOLD', 7, ?)", (wallets.SRC,))
        self.icon.commit()
        self.trades = {"PX": [trade("s1", "W1", n - 1800)]}
        p = mock.patch.object(wallets, "_list_paths", return_value={})    # no MemeSonar lists in the test
        p.start()
        self.addCleanup(p.stop)
        wallets._LISTS.update(t=0.0, rows=[])

    def _cg(self):
        return [count(self.icon, t) for t in ("i2_cg_pnl", "i2_cg_tok", "i2_cg_wallet")]

    def test_the_shipped_config_asks_coingecko_for_no_pump_trades(self):
        """23.12.2026 (owner: "Da, prebaci na Helius"): the trades around pumps come from Helius."""
        with open(paused.PATH, encoding="utf-8") as f:
            paused.use(json.load(f))
        self.assertFalse(paused.flag("cg_pump_trades"))
        gk, st = API(trades=self.trades), {}
        self.assertEqual(jobs.wallet_step(self.con, self.icon, gk, self.now, max_calls=40, out=st), 0)
        self.assertEqual(gk.paths, [])
        self.assertEqual(st["paused"], 3)            # the pace of the first plan is kept as before
        self.assertEqual(count(self.icon, "i2_trades"), 0)

    def test_no_top_trader_call_and_the_pump_trades_still_run(self):
        paused.use({"cg_pump_trades": True})         # the way back: the CoinGecko read of the pump trades
        gk, st = API(trades=self.trades), {}
        used = jobs.wallet_step(self.con, self.icon, gk, self.now, max_calls=40, out=st)
        self.assertEqual(gk.asked("/top_traders"), [])
        self.assertEqual(st["paused"], 3)            # G1, G2 and the pump's token: walked, not requested
        self.assertEqual(ledger(self.con), {("wallet", "top_traders"): 3})
        self.assertEqual(self._cg(), [1, 1, 1])      # nothing written ...
        self.assertEqual(self.icon.execute("SELECT wallet, n_tokens FROM i2_cg_wallet").fetchall()[0][:], ("WOLD", 7))
        self.assertIsNone(self.icon.execute("SELECT 1 FROM i2_fetch WHERE key LIKE 'cgpnl:%'").fetchone())
        # ... and what the wallet analysis reads is collected as before: the trades around the pump, labelled
        self.assertEqual(gk.paths, ["/networks/solana/tokens/EV1/pools", "/networks/solana/pools/PX/trades"])
        self.assertEqual(used, 2)
        self.assertEqual(self.icon.execute("SELECT mint, wallet, sig FROM i2_trades").fetchall()[0][:],
                         ("EV1", "W1", "s1"))
        self.assertEqual(self.icon.execute("SELECT sig, src FROM i2_src").fetchall()[0][:], ("s1", wallets.SRC))
        st = {}
        self.assertEqual(jobs.wallet_step(self.con, self.icon, gk, self.now + 60, max_calls=40, out=st), 0)
        self.assertEqual(st["paused"], 0)            # noted once
        self.assertEqual(ledger(self.con), {("wallet", "top_traders"): 3})

    def test_passed_over_candidates_take_the_same_allowance(self):
        """With two calls allowed and three candidates due, the pump trades wait, as they did when the two calls
        were really made."""
        gk, st = API(trades=self.trades), {}
        self.assertEqual(jobs.wallet_step(self.con, self.icon, gk, self.now, max_calls=2, out=st), 0)
        self.assertEqual((st["paused"], gk.paths), (2, []))
        paused.use(ALL_ON)
        con2 = self.new_db()
        for r in self.con.execute("SELECT pool, created_ts, price0, peak FROM pools").fetchall():
            add_pool(con2, r[0], r[1], p0=r[2], peak=r[3])
        gk2, st2 = API(trades=self.trades), {}
        self.assertEqual(jobs.wallet_step(con2, self.icon, gk2, self.now, max_calls=2, out=st2), 2)
        self.assertEqual(st2["paused"], 0)
        self.assertEqual(len(gk2.asked("/top_traders")), 2)
        self.assertEqual(len(gk2.paths), 2)          # no pump trades in this step either

    def test_list_tokens_passed_over_come_due_at_their_usual_refresh(self):
        cands = [{"token": "M2", "why": "mover24"}, {"token": "G1", "why": "grad15"}, {"token": "M1", "why": "midcap"}]
        self.icon.execute("DELETE FROM i2_events")   # this test's own fixture
        seen = {t: self.now - 2 * 86400 for t in ("M2", "G1", "M1")}

        def due(now):
            return [c["token"] for c in wallets.due_candidates(self.icon, cands, now, 10, also_read=seen)]
        self.assertEqual(due(self.now), ["M2"])                       # a mover again after a day
        self.assertEqual(due(self.now + 2 * 86400), ["M2", "M1"])     # a list token after three; a graduation once
        self.assertEqual(len(wallets.due_candidates(self.icon, cands, self.now, 10)), 3)   # without notes: all due

    def test_switch_on_reads_top_traders_again(self):
        gk = API(trades=self.trades)
        jobs.wallet_step(self.con, self.icon, gk, self.now, max_calls=40)
        paused.use({"collect": {"top_traders": True}})
        st = {}
        jobs.wallet_step(self.con, self.icon, gk, self.now + 60, max_calls=40, out=st)
        self.assertEqual(len(gk.asked("/top_traders")), 3)
        self.assertEqual(st["paused"], 0)
        self.assertEqual(count(self.icon, "i2_cg_pnl"), 4)            # the old row and one per token read
        self.assertIsNotNone(wallets.kv(self.icon, "agg_ts"))          # the aggregate runs again


class Pacing(Base):
    """The calls not made are counted like calls made, so no job gets more because of them."""
    NOON_8 = datetime(2026, 12, 8, 12, tzinfo=timezone.utc).timestamp()

    def _db(self, calls, not_made=()):
        con = self.new_db("p.db")
        con.executemany("INSERT INTO calls VALUES (?,?,?)", calls)
        con.executemany("INSERT INTO paused_calls VALUES (?,?,?,?)", not_made)
        con.commit()

        class G:
            on_call = None
            calls = 0
        return jobs.Budget(con, G())

    def test_plan_gives_every_job_what_it_had(self):
        made = self._db([("2026-12-01", "live", 74_590), ("2026-12-07", "live", 7_600),
                         ("2026-12-08", "live", 3_000), ("2026-12-08", "deep_hist", 5_000),
                         ("2026-12-08", "wallet", 1_500)])
        off = self._db([("2026-12-01", "live", 74_590), ("2026-12-07", "live", 6_800),
                        ("2026-12-08", "live", 2_600), ("2026-12-08", "deep_hist", 2_000),
                        ("2026-12-08", "wallet", 300)],
                       [("2026-12-07", "live", "trending", 288), ("2026-12-07", "live", "seconds", 512),
                        ("2026-12-08", "live", "trending", 144), ("2026-12-08", "live", "holders", 256),
                        ("2026-12-08", "deep_hist", "holders", 3_000), ("2026-12-08", "wallet", "top_traders", 1_200)])
        a, b = made.plan(self.NOON_8), off.plan(self.NOON_8)
        for k in ("target", "rest", "hist", "deep_hist", "wallet"):
            self.assertEqual(b[k], a[k], k)
        self.assertGreater(a["deep_hist"], 0)
        self.assertEqual((a["spent"], a["paused"]), (9_500, 0))
        self.assertEqual((b["spent"], b["paused"]), (4_900, 4_600))   # really made / not made on purpose

    def test_target_does_not_grow_from_calls_not_made(self):
        made = self._db([("2026-12-01", "live", 74_590), ("2026-12-07", "live", 7_000),
                         ("2026-12-07", "deep_hist", 15_338)])
        off = self._db([("2026-12-01", "live", 74_590), ("2026-12-07", "live", 6_200),
                        ("2026-12-07", "deep_hist", 10_338)],
                       [("2026-12-07", "live", "trending", 800), ("2026-12-07", "deep_hist", "holders", 5_000)])
        self.assertEqual(made.target(self.NOON_8), 22_338)
        self.assertEqual(off.target(self.NOON_8), 22_338)             # not (499,000 - 91,128) / 18 = 22,660
        late = datetime(2026, 12, 28, 12, tzinfo=timezone.utc).timestamp()
        off2 = self._db([("2026-12-01", "live", 74_590)], [("2026-12-07", "deep_hist", "holders", 5_000)])
        self.assertEqual(off2.target(late), jobs.STOP_AT - 74_590 - 5_000)   # they stay unspent to the end

    def test_the_stop_counts_them_too(self):
        day = datetime(2026, 12, 20, 12, tzinfo=timezone.utc).timestamp()
        b = self._db([("2026-12-10", "live", jobs.STOP_AT - 1_000)], [("2026-12-09", "deep_hist", "seconds", 999)])
        self.assertFalse(b.stopped(day))
        b = self._db([("2026-12-10", "live", jobs.STOP_AT - 1_000)], [("2026-12-09", "deep_hist", "seconds", 1_000)])
        self.assertTrue(b.stopped(day))              # where the collection would have stopped with those calls made

    def test_bookkeeping_never_stops_the_collection(self):
        con = sqlite3.connect(":memory:")            # no ledger tables at all
        self.addCleanup(con.close)
        with contextlib.redirect_stdout(io.StringIO()):
            paused.note(con, "live", "trending", 2)
            self.assertFalse(paused.skip(con, "live", "seconds", "P"))
            self.assertEqual(paused.seen(con, "seconds"), {})
            self.assertEqual(paused.not_made(con, day="2026-12-08"), 0)

    def test_a_note_that_cannot_be_written_counts_nothing(self):
        """Without the note the same pool would come up on every pass, so no call is counted for it: the step then
        looks idle (the old pacing), the page-read requests are made as usual and nothing raises."""
        n = int(time.time())
        broken = ("CREATE TRIGGER no_note BEFORE INSERT ON paused_seen BEGIN SELECT RAISE(ABORT, 'full'); END",
                  "DROP TABLE paused_seen")          # the note cannot be written / cannot even be read
        for how in broken:
            con = self.new_db()
            add_pool(con, "B", n - 10 * 86400, n - 2 * 86400)        # history: sniper read and minute candles due
            add_pool(con, "L3", n - 30 * 3600)                       # live, 30 h old: (before 8.12.) holders
            con.execute("INSERT INTO candles VALUES ('B', -1, 0, 0, 0, 0, 0)")
            con.execute("INSERT INTO snipers (pool, n_trades) VALUES ('L3', 0)")
            con.execute("INSERT INTO early (pool, src, n_min) VALUES ('L3', 'minute', 300)")
            con.execute(how)                                         # on the test's own empty table
            con.commit()
            gk, st = API({"B": n - 10 * 86400}), {}
            with contextlib.redirect_stdout(io.StringIO()):
                jobs.live_deep(con, gk, n)
                used = jobs.deep_hist_step(con, gk, max_calls=40, now=n, out=st)
            self.assertEqual((used, st["paused"]), (2, 0), how)      # B's sniper read and minute candles, as usual
            self.assertEqual(gk.asked("/ohlcv/second") + gk.asked("/holders_chart"), [], how)
            self.assertEqual(count(con, "paused_calls"), 0, how)


class Stop(BaseException):
    pass


class Loop(Base):
    """One pass of the real loop (jobs.run) over a database where every kind of read is due."""

    def test_one_pass_requests_only_what_pages_read(self):
        d = tempfile.mkdtemp()
        env = {"LONGTAIL_DIR": os.path.join(d, "lt"), "INSAJDERI_DB": os.path.join(d, "insajderi.db"), "DATA_DIR": d,
               "LONGTAIL_OWN_FROM": "never"}
        n = int(time.time())
        gk = API({"L1": n - 40 * 60, "H1": n - 10 * 86400}, {"L1": [trade("t1", "W1", n - 40 * 60 + 10)]})
        logs = []
        wallets._LISTS.update(t=0.0, rows=[])
        from insajderi import store as istore
        opened = []                       # the loop never closes its two databases: the test does

        def tracked(real):
            def connect(*a, **kw):
                opened.append(real(*a, **kw))
                return opened[-1]
            return connect
        self.addCleanup(lambda: [c.close() for c in opened])
        with mock.patch.dict(os.environ, env), mock.patch("time.sleep", side_effect=Stop), \
                mock.patch("os.nice", create=True), mock.patch.object(jobs, "night", return_value=False), \
                mock.patch.object(wallets, "_list_paths", return_value={}), \
                mock.patch.object(store, "connect", tracked(store.connect)), \
                mock.patch.object(istore, "connect", tracked(istore.connect)):
            con = store.connect()
            add_pool(con, "L1", n - 40 * 60)                                       # live: sniper read is due
            add_pool(con, "H1", n - 10 * 86400, n - 2 * 86400, p0=1.0, peak=2.0)   # history: only paused reads due
            con.execute("INSERT INTO snipers (pool, n_trades) VALUES ('H1', 0)")
            con.execute("INSERT INTO early (pool, src, n_min) VALUES ('H1', 'minute', 300)")
            con.execute("INSERT INTO candles VALUES ('H1', -1, 0, 0, 0, 0, 0)")
            con.commit()
            con.close()
            with self.assertRaises(Stop):
                jobs.run(gk, None, log=lambda *a: logs.append(" ".join(str(x) for x in a)))
            con = store.connect()
            icon = sqlite3.connect(env["INSAJDERI_DB"])
        self.addCleanup(icon.close)
        self.assertEqual([x for x in logs if x.startswith("error:")], [])
        for part in ("trending_pools", "/ohlcv/second", "/holders_chart", "/top_traders"):
            self.assertEqual(gk.asked(part), [], part)
        self.assertEqual(len(gk.asked("/pools/L1/trades")), 1)       # what the page reads is still requested
        self.assertEqual(count(con, "snipers"), 2)
        for t in PAUSED_TABLES:
            self.assertEqual(count(con, t), 1 if t == "early_trades" else 0, t)   # L1's one first buyer (Faza 0)
        self.assertEqual(tuple(con.execute("SELECT src, status, n FROM fb_read WHERE pool='L1'").fetchone()), ("gecko", "ok", 1))
        self.assertEqual(count(icon, "i2_cg_pnl"), 0)
        self.assertEqual(ledger(con), {("live", "trending"): 2, ("live", "seconds"): 1, ("deep_hist", "seconds"): 1,
                                       ("deep_hist", "holders"): 1, ("wallet", "top_traders"): 1})
        # a step that only passed over paused reads used its share: nothing is handed to the other job
        idle = dict(con.execute("SELECT substr(key, 1, length(key) - 11), value FROM kv WHERE key LIKE 'idle:%'"))
        self.assertEqual(idle, {"idle:deep_hist": "0", "idle:wallet": "0"})
        # the hourly pace line (written before the two steps): the trending snapshot and L1's second candles
        self.assertTrue(any("not made on purpose 3," in x for x in logs), logs)


class Report(Base):
    NOW = datetime(2026, 12, 9, 6, tzinfo=timezone.utc).timestamp()

    def test_line_says_what_is_paused_and_since_when(self):
        line = paused.line(self.NOW, db=os.path.join(tempfile.mkdtemp(), "none.db"))
        self.assertIn("Long Tail: namjerno pauzirano od 8.12.2026.", line)
        for label in ("sekundne svijeće prvih 15 minuta", "broj holdera po bondanju", "trending poolovi",
                      "pojedinačni tradeovi prvih 30 minuta", "profit top tradera po tokenu"):
            self.assertIn(label, line)
        self.assertNotIn("likvidnost", line)         # never collected, so not "paused"
        self.assertIn("Dosad skupljeno ostaje u bazi.", line)
        self.assertNotIn("poziva", line)             # no database: the sentence without the number
        self.assertNotRegex(line, r"—|[a-z0-9]_[a-z0-9]|[A-Z]{2,}_")   # no dash, table or env names

    def test_line_counts_yesterdays_calls_not_made(self):
        path = os.path.join(tempfile.mkdtemp(), "survival.db")
        con = store.connect(path)
        paused.note(con, "live", "trending", 288, self.NOW - 86400)
        paused.note(con, "deep_hist", "holders", 1_200, self.NOW - 86400)
        paused.note(con, "deep_hist", "holders", 50, self.NOW)        # today: not in yesterday's number
        con.commit()
        con.close()
        self.assertIn("Jučer zbog toga nije napravljeno 1.488 poziva i nisu potrošeni drugdje.",
                      paused.line(self.NOW, db=path))

    def test_nothing_paused_no_line(self):
        paused.use(ALL_ON)
        self.assertEqual(paused.line(self.NOW), "")
        self.assertIsNone(paused.status(self.NOW))

    def test_morning_report_has_the_line_and_no_alarm_for_a_paused_table(self):
        from report import dnevni
        d = tempfile.mkdtemp()
        old = int(self.NOW - 10 * 86400)
        icon = sqlite3.connect(os.path.join(d, "insajderi.db"))
        icon.executescript("CREATE TABLE i2_cg_pnl (token TEXT, ts INTEGER);"
                           "CREATE TABLE i2_events (eid TEXT, t0 INTEGER);")
        icon.execute("INSERT INTO i2_cg_pnl VALUES ('T', ?)", (old,))
        icon.execute("INSERT INTO i2_events VALUES ('e', ?)", (old,))
        icon.commit()
        icon.close()
        src = (("Profit top tradera", "insajderi.db", "i2_cg_pnl", ("ts",), "/wallets", "redaka"),
               ("Skokovi", "insajderi.db", "i2_events", ("t0",), "/wallets", "skokova"),
               ("Sekundne svijeće", "survival.db", "seconds", ("ts",), "/wallets", "redaka"))
        with mock.patch.object(dnevni, "SOURCES", src), mock.patch.dict(os.environ, {"DATA_DIR": d, "LONGTAIL_DIR": d}):
            sv = dnevni.svjeze(int(self.NOW))
            paused.use(ALL_ON)
            sv_on = dnevni.svjeze(int(self.NOW))
        rows = {r["table"]: r for r in sv["rows"]}
        self.assertEqual({t: r["paused"] for t, r in rows.items()},
                         {"i2_cg_pnl": True, "i2_events": False, "seconds": True})
        self.assertIn("Long Tail: namjerno pauzirano od 8.12.2026.", sv["pauza"])
        bullets = " ".join(dnevni.ukratko({"svjeze": sv}, {}, int(self.NOW)))
        self.assertIn("Stari podaci", bullets)       # the table that should be fresh is still reported
        self.assertIn("Skokovi", bullets)
        self.assertNotIn("Profit top tradera", bullets)   # stale because paused: no alarm
        self.assertNotIn("Sekundne svijeće", bullets)     # missing because paused: no alarm
        self.assertNotIn("Nema baze ili tablice", bullets)
        html = dnevni.svjeze_html(sv, int(self.NOW))
        self.assertEqual(html.count("namjerno pauzirano</span>"), 2)
        self.assertEqual(html.count(f"color:{dnevni.R.BAD}"), 1)     # only the one that is really stale
        self.assertIn("Long Tail: namjerno pauzirano od 8.12.2026.", html)
        # with the switches on the same tables are expected to be fresh again
        bullets_on = " ".join(dnevni.ukratko({"svjeze": sv_on}, {}, int(self.NOW)))
        self.assertIn("Profit top tradera", bullets_on)
        self.assertIn("Nema baze ili tablice: Sekundne svijeće", bullets_on)
        self.assertEqual(sv_on["pauza"], "")

    def test_freshness_list_has_no_paused_table(self):
        from report import dnevni
        listed = {(db, table) for _label, db, table, *_rest in dnevni.SOURCES}
        self.assertEqual(listed & paused.tables(), set())

    def test_hourly_health_line_names_the_pause(self):
        from ops import health
        out = {}
        for tables in (True, False):
            buf = io.StringIO()
            with mock.patch.object(health.dbs, "files", return_value=[]), \
                    mock.patch.object(health.os, "walk", return_value=iter(())), contextlib.redirect_stdout(buf):
                health.line(tables=tables)
            out[tables] = buf.getvalue()
        self.assertIn("zdravlje: Long Tail: namjerno pauzirano od 8.12.2026.", out[True])
        self.assertNotIn("pauzirano", out[False])    # once an hour, not in every ten-minute line


if __name__ == "__main__":
    unittest.main()
