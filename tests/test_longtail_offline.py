"""Long Tail survival tracker without network: death rule, Kaplan-Meier, collector bookkeeping."""
import os
import tempfile
import time
import unittest
import unittest.mock

from longtail import analyze, collect, store


def pool_json(addr, token, price, liq, vol24=10_000, created="2026-12-01T00:00:00Z", dex="pumpswap"):
    return {"attributes": {"address": addr, "name": "T / SOL", "pool_created_at": created,
                           "base_token_price_usd": str(price), "fdv_usd": str(price * 1e9), "reserve_in_usd": str(liq),
                           "volume_usd": {"h1": "1", "h24": str(vol24)},
                           "transactions": {"h1": {"buys": 1, "sells": 1}, "h24": {"buys": 5, "sells": 5}}},
            "relationships": {"base_token": {"data": {"id": "solana_" + token}},
                              "quote_token": {"data": {"id": "solana_" + collect.WSOL}},
                              "dex": {"data": {"id": dex}}}}


class FakeGecko:
    pro = False
    calls = 0

    def __init__(self, new, state):
        self.new, self.state = new, state

    def graduations(self, pages=3, **_):
        return self.new

    def pools(self, addrs):
        return [self.state[a] for a in addrs if a in self.state]


class T(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "s.db")
        self.con = store.connect(self.db)

    def test_fate_price_and_volume_rules(self):
        self.assertEqual(analyze.fate(1.0, [(1, 0.5, 9e3), (2, 0.09, 9e3)])[0], 2)          # -91 %: dead
        self.assertEqual(analyze.fate(1.0, [(10, 0.5, 100)])[0], None)                       # low volume, < 24 h
        self.assertEqual(analyze.fate(1.0, [(25, 0.5, 100)])[0], 25)                         # low volume after day 1
        ev, last, peak = analyze.fate(1.0, [(1, 3.0, 9e3), (30, 1.2, 9e3)])
        self.assertEqual((ev, last, peak), (None, 30, 3.0))

    def test_km_censoring(self):
        res, _ = analyze.km([(2, 2), (None, 30), (None, 200), (50, 50)])
        self.assertAlmostEqual(res[1]["survival"], 1.0)
        self.assertAlmostEqual(res[6]["survival"], 0.75)
        self.assertAlmostEqual(res[72]["survival"], 0.375)   # 1 death of 2 at risk at 50 h
        self.assertEqual(res[72]["at_risk"], 1)

    def test_discover_filters_and_refresh_marks_gone(self):
        good = pool_json("P1", "Aaapump", 1e-4, 20_000)
        dust = pool_json("P2", "Bbbpump", 1e-8, 10)
        other = pool_json("P3", "Ccc", 1e-5, 20_000)
        gk = FakeGecko([good, dust, other], {})
        now = 1_796_100_000
        self.assertEqual(collect.discover(self.con, gk, None, now=now), 1)
        self.assertEqual(collect.discover(self.con, gk, None, now=now + 60), 0)   # same pool again: no duplicate
        gk.state = {}   # pool vanished
        collect.refresh(self.con, gk, now=now + 3600)
        row = self.con.execute("SELECT price, liq FROM obs WHERE pool='P1' ORDER BY ts DESC").fetchone()
        self.assertEqual((row["price"], row["liq"]), (0, 0))
        s = analyze.summary(self.con)
        self.assertEqual(s["n"], 1)
        self.assertEqual(s["pools"][0]["event"] is not None, True)

    def test_due_cadence(self):
        now = 1_796_100_000
        self.con.execute("INSERT INTO pools (pool, created_ts, last_ts) VALUES ('young', ?, ?)", (now - 3600, now - 300))
        self.con.execute("INSERT INTO pools (pool, created_ts, last_ts) VALUES ('mid', ?, ?)", (now - 30 * 3600, now - 4000))
        self.con.execute("INSERT INTO pools (pool, created_ts, last_ts) VALUES ('old', ?, ?)", (now - 900 * 3600, 0))
        self.assertEqual(sorted(collect.due(self.con, now)), ["mid"])


if __name__ == "__main__":
    unittest.main()


class Wallets(unittest.TestCase):
    def test_trade_row_and_labels(self):
        import sqlite3
        from longtail import deep, wallets
        a = {"block_timestamp": "2026-12-01T00:00:00Z", "kind": "buy", "tx_hash": "S1", "tx_from_address": "W1",
             "from_token_address": deep.WSOL, "from_token_amount": "0.5", "to_token_amount": "1000",
             "volume_in_usd": "36"}
        tx, w, ts, side, usd, sol, tok = deep.trade_row(a, "Mpump")
        self.assertEqual((tx, w, side, sol, tok), ("S1", "W1", "buy", 0.5, 1000.0))
        icon = sqlite3.connect(":memory:")
        icon.executescript("CREATE TABLE i2_trades (mint TEXT, wallet TEXT, sig TEXT, ts INTEGER, slot INTEGER, side TEXT,"
                           " sol REAL, tokens REAL, payer TEXT, tacct TEXT, PRIMARY KEY (sig, wallet, mint));"
                           "CREATE TABLE i2_fetch (key TEXT PRIMARY KEY, ts INTEGER, credits INTEGER, n_tx INTEGER, "
                           "complete INTEGER);")
        wallets.ensure(icon)
        icon.execute("INSERT INTO i2_trades VALUES ('Mpump','W0','S0',1,1,'buy',1,1,NULL,NULL)")   # a Helius row

        class G:   # fake: main pool + one page holding the Helius trade again and a new one
            calls = 0

            def get(self, path, **kw):
                if path.endswith("/pools"):
                    return {"data": [{"attributes": {"address": "P"}}]}
                b = dict(a, tx_hash="S0", tx_from_address="W0")
                return {"data": [{"attributes": a}, {"attributes": b}], "meta": {"next_cursor": None}}
        added, complete = wallets.event_trades(icon, G(), "e1", "Mpump", 1_796_000_000)
        self.assertEqual((added, complete), (1, True))
        self.assertEqual(icon.execute("SELECT sig, src FROM i2_src").fetchall(), [("S1", "cg_hackathon")])


# ---------- 7.12.: history spin, deep history, pacing, wallet aggregate ------------------------------------------------

class FakeAPI:
    """A Pro client without network: megafilter pages from `grads` ({dex: [pool json]}), candles from `ohlcv`."""
    pro = True

    def __init__(self, grads=None, ohlcv=None, trades=None):
        self.grads, self.ohlcv, self.trades = grads or {}, ohlcv or {}, trades or []
        self.calls = 0
        self.on_call = None
        self.paths = []

    def graduations(self, dex="pumpswap", pages=3, **_):
        self.calls += 1
        return list(self.grads.get(dex, []))

    def get(self, path, **kw):
        self.calls += 1
        self.paths.append(path)
        if "/ohlcv/" in path:
            tf = path.rsplit("/", 1)[1]
            return {"data": {"attributes": {"ohlcv_list": self.ohlcv.get(tf, [])}}}
        if path.endswith("/trades"):
            return {"data": self.trades, "meta": {"next_cursor": None}}
        if path.endswith("/holders_chart"):
            return {"data": {"attributes": {"token_holders_list": []}}}
        if path.endswith("/top_traders"):
            return {"data": {"attributes": {"traders": []}}}
        return {"data": []}


class History(unittest.TestCase):
    def setUp(self):
        from longtail import jobs
        self.jobs = jobs
        self.con = store.connect(os.path.join(tempfile.mkdtemp(), "h.db"))
        self.now = 1_796_100_000

    def test_finished_history_does_not_spin(self):
        J = self.jobs
        for dex in J.DEXES:
            store.kv_set(self.con, f"hist:{dex}:done", 1)
        gk, logs = FakeAPI(), []
        self.assertTrue(J.hist_done(self.con, self.now))
        for _ in range(50):
            self.assertFalse(J.hist_step(self.con, gk, None, logs.append, self.now))
        self.assertEqual(gk.calls, 0)
        self.assertEqual(len(logs), 1)                   # once a night, not dozens of times a second
        self.assertFalse(J.hist_step(self.con, gk, None, logs.append, self.now + 86400))
        self.assertEqual(len(logs), 2)                   # the next night logs once again

    def test_start_date_reached_counts_as_finished(self):
        J = self.jobs
        since = J._since_ts()
        for dex in J.DEXES:
            store.kv_set(self.con, f"hist:{dex}:ts", since - 10)
        self.assertTrue(J.hist_done(self.con, self.now))

    def test_dex_without_graduations_is_marked_finished(self):
        J = self.jobs
        old = J.HIST_EMPTY_DAYS
        J.HIST_EMPTY_DAYS = 1
        try:
            hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.now - 168 * 3600 - 600))
            gk = FakeAPI(grads={"pumpswap": [pool_json("PP", "Xpump", 1e-4, 20_000, created=hour_ago)]})
            logs = []
            for _ in range(3 * 30):
                J.hist_step(self.con, gk, None, logs.append, self.now)
            # pump.fun found a graduation in its first hour (streak reset), then 24 empty hours; the others: 24 empty
            for dex in J.DEXES:
                self.assertEqual(store.kv_get(self.con, f"hist:{dex}:done"), "1", dex)
            self.assertFalse(J.hist_step(self.con, gk, None, logs.append, self.now))
            self.assertTrue(any("finished" in x for x in logs))
            n = self.con.execute("SELECT COUNT(*) FROM pools WHERE pool='PP'").fetchone()[0]
            self.assertEqual(n, 1)
            # absolute timestamps: the next night continues from the oldest hour covered, no re-walk, no gap
            ts = float(store.kv_get(self.con, "hist:raydium:ts"))
            self.assertLess(ts, self.now - 168 * 3600 - 23 * 3600)
        finally:
            J.HIST_EMPTY_DAYS = old

    def test_default_since_is_pumpswap_start(self):
        import importlib
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LONGTAIL_HIST_SINCE", None)
            os.environ.pop("LONGTAIL_STOP_AT", None)
            J = importlib.reload(self.jobs)
            self.assertEqual(J.HIST_SINCE, "2025-03-15")
            self.assertEqual(J.STOP_AT, 499000)
            self.assertEqual(J.HIST_NIGHT, 25000)
            os.environ["LONGTAIL_HIST_SINCE"] = "2025-06-01"
            self.assertEqual(importlib.reload(self.jobs).HIST_SINCE, "2025-06-01")
            os.environ.pop("LONGTAIL_HIST_SINCE")
            importlib.reload(self.jobs)


class DeepHistory(unittest.TestCase):
    def setUp(self):
        from longtail import jobs
        self.J = jobs
        self.con = store.connect(os.path.join(tempfile.mkdtemp(), "d.db"))
        self.now = 1_796_100_000
        ins = ("INSERT INTO pools (pool, token, dex, launchpad, created_ts, first_seen_ts, price0, fdv0) "
               "VALUES (?,?,?,?,?,?,?,?)")
        n = self.now
        rows = [("A", "Apump", n - 40 * 86400, n - 30 * 86400, 5e-5),       # old, has its minute candles
                ("B", "Bpump", n - 10 * 86400, n - 2 * 86400, 5e-5),        # history, nothing yet
                ("C", "Cpump", n - 3 * 86400, n - 3 * 86400 + 60, 5e-5),    # live (seen being born): live_deep's job
                ("D", "Dpump", n - 60 * 86400, n - 30 * 86400, 1e-7),       # dust: not a graduation
                ("E", "Epump", n - 90 * 86400, n - 30 * 86400, 5e-5)]       # history, 90 days old
        for pool, tok, created, seen, p0 in rows:
            self.con.execute(ins, (pool, tok, "pumpswap", "pump.fun", created, seen, p0, p0 * 1e9))
        self.con.execute("INSERT INTO early (pool, src, n_min) VALUES ('A', 'minute', 300)")
        for pool in ("A", "B", "C", "D", "E"):   # paths already stored
            self.con.execute("INSERT INTO candles VALUES (?, -1, 0, 0, 0, 0, 0)", (pool,))
        self.con.commit()

    def test_due_only_missing_historical_pools_newest_first(self):
        self.assertEqual(self.J.deep_due(self.con, "early", self.now), ["B", "E"])
        self.assertEqual(self.J.deep_due(self.con, "snipers", self.now, max_age_d=29.5), ["B"])
        self.assertEqual(self.J.deep_due(self.con, "holders", self.now), ["B", "A", "E"])

    def test_step_reads_and_stores(self):
        B = self.now - 10 * 86400
        gk = FakeAPI(ohlcv={"minute": [[B + 60 * i, 5e-5, 6e-5, 4e-5, 5e-5, 100] for i in range(360)],
                            "second": [[B + i, 5e-5, 6e-5, 4e-5, 5e-5, 10] for i in range(900)]})
        used = self.J.deep_hist_step(self.con, gk, max_calls=40, now=self.now)
        self.assertGreater(used, 0)
        got = {r[0] for r in self.con.execute("SELECT pool FROM early WHERE n_min > 0")}
        self.assertEqual(got, {"A", "B", "E"})
        self.assertIsNone(self.con.execute("SELECT 1 FROM early WHERE pool IN ('C', 'D')").fetchone())
        sn = {r[0] for r in self.con.execute("SELECT pool FROM snipers")}
        self.assertEqual(sn, {"B"})                      # E is older than the trades API's 30 days
        self.assertTrue(any("/trades" in p for p in gk.paths))
        self.assertEqual(self.J.deep_hist_step(self.con, gk, max_calls=40, now=self.now), 0)   # nothing left: idle

    def test_guard_learns_age_limit(self):
        g = self.J.Guard(self.con, "seconds")
        for i in range(self.J.Guard.RUN):
            g.note(39 + i, False)
        self.assertEqual(g.max_age_d(), 39)
        self.assertEqual(self.J.deep_due(self.con, "seconds", self.now, max_age_d=g.max_age_d()), ["B"])

    def test_trades_period(self):
        from longtail import deep
        n = self.now
        self.assertEqual(deep.trades_period(n - 3600, n), "1d")
        self.assertEqual(deep.trades_period(n - 3 * 86400, n), "7d")
        self.assertEqual(deep.trades_period(n - 20 * 86400, n), "30d")
        self.assertIsNone(deep.trades_period(n - 40 * 86400, n))


class Pacing(unittest.TestCase):
    def setUp(self):
        from longtail import jobs
        self.J = jobs
        self.con = store.connect(os.path.join(tempfile.mkdtemp(), "p.db"))

    def _calls(self, day, job, n):
        self.con.execute("INSERT INTO calls VALUES (?,?,?)", (day, job, n))
        self.con.commit()

    def test_day_target(self):
        from datetime import date
        end = date(2026, 12, 25)
        self.assertEqual(self.J.day_target(424_410, date(2026, 12, 7), end), 22_338)   # 19 days incl. both ends
        self.assertEqual(self.J.day_target(10_000, date(2026, 12, 25), end), 10_000)   # the last day: all of it
        self.assertEqual(self.J.day_target(7_000, date(2026, 12, 27), end), 7_000)     # after: whatever is left
        self.assertEqual(self.J.day_target(0, date(2026, 12, 7), end), 0)
        self.assertEqual(self.J.day_target(-5, date(2026, 12, 7), end), 0)

    def test_split_rest(self):
        self.assertEqual(self.J.split_rest(10_000, {}, {}), {"deep_hist": 7500, "wallet": 2500})
        c = self.J.split_rest(10_000, {"wallet": 300}, {"wallet": True})
        self.assertEqual(c["deep_hist"], 9700)            # the wallets' unused share goes to deep history
        c = self.J.split_rest(10_000, {"deep_hist": 1000}, {"deep_hist": True})
        self.assertEqual(c["wallet"], 9000)

    def _budget(self):
        class G:
            on_call = None
            calls = 0
        return self.J.Budget(self.con, G())

    def test_plan_priority_and_spread(self):
        from datetime import datetime, timezone
        self._calls("2026-12-01", "live", 74_590)
        noon = datetime(2026, 12, 7, 12, tzinfo=timezone.utc).timestamp()
        self._calls("2026-12-07", "live", 3_000)
        b = self._budget()
        p = b.plan(noon, hist_done=False)
        self.assertEqual(p["target"], 22_338)
        self.assertEqual(store.kv_get(self.con, "pace:target:2026-12-07"), "22338")   # shown on the API page
        rest = 22_338 - 7_000                         # live first (yesterday unknown: the live estimate)
        self.assertEqual(p["rest"], rest)
        frac = (12 * 3600 + 3600) / 86400
        self.assertEqual(p["deep_hist"], int(int(rest * 0.75) * frac))
        self.assertEqual(p["wallet"], int(int(rest * 0.25) * frac))
        night = datetime(2026, 12, 7, 1, tzinfo=timezone.utc).timestamp()    # 02:00 in Zagreb: history's window
        q = b.plan(night, hist_done=False)
        self.assertGreater(q["hist"], 0)
        self.assertLessEqual(q["hist"], self.J.HIST_NIGHT)
        self.assertEqual(q["rest"], 22_338 - 7_000 - q["hist"])             # history before deep_hist / wallets
        self.assertGreaterEqual(q["rest"], self.J.REST_MIN)
        r = b.plan(night, hist_done=True)                                   # history finished: its share is free
        self.assertEqual(r["hist"], 0)
        self.assertEqual(r["rest"], 22_338 - 7_000)

    def test_behind_target_grows_and_stop(self):
        from datetime import datetime, timezone
        self._calls("2026-12-01", "live", 74_590)
        b = self._budget()
        t1 = b.plan(datetime(2026, 12, 7, 12, tzinfo=timezone.utc).timestamp())["target"]
        t2 = b.plan(datetime(2026, 12, 8, 12, tzinfo=timezone.utc).timestamp())["target"]
        self.assertGreater(t2, t1)                    # nothing spent on the 7th: the 8th's target grows
        late = datetime(2026, 12, 28, 12, tzinfo=timezone.utc).timestamp()
        self.assertEqual(b.plan(late)["target"], self.J.STOP_AT - 74_590)   # after 25.12.: whatever is left
        b.used_month, b.remaining, b._ours_at_check = 400_000, 900, b._ours_month(late)
        self.assertTrue(b.stopped(late))              # /key: the limit is near
        b.remaining = 50_000
        self.assertFalse(b.stopped(late))
        b.used_month = self.J.STOP_AT
        self.assertTrue(b.stopped(late))


class WalletAggregate(unittest.TestCase):
    def setUp(self):
        import sqlite3
        from longtail import wallets
        self.W = wallets
        self.icon = sqlite3.connect(":memory:")
        self.icon.executescript(
            "CREATE TABLE i2_trades (mint TEXT, wallet TEXT, sig TEXT, ts INTEGER, slot INTEGER, side TEXT, sol REAL, "
            "tokens REAL, payer TEXT, tacct TEXT, PRIMARY KEY (sig, wallet, mint));"
            "CREATE TABLE i2_fetch (key TEXT PRIMARY KEY, ts INTEGER, credits INTEGER, n_tx INTEGER, complete INTEGER);")
        wallets.ensure(self.icon)

    def _pnl(self, tok, w, real, buy, sell, nsell=1):
        self.icon.execute("INSERT INTO i2_cg_pnl VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (tok, w, real, 0, 100, 200, 1, nsell, buy, sell, 0, 1, self.W.SRC))

    def test_across_tokens(self):
        W = self.W
        for tok, ref, peak in (("T1", 1.0, 5.0), ("T2", 2.0, 10.0)):
            W.note_token(self.icon, {"token": tok, "why": "grad15", "ref": ref, "peak": peak}, 100)
        W.note_token(self.icon, {"token": "T3", "why": "midcap"}, 100)
        self._pnl("T1", "EARLY", 400, 1.2, 4.5)     # early, sold into the pump
        self._pnl("T2", "EARLY", 300, 2.5, 9.0)
        self._pnl("T3", "EARLY", -50, 1.0, 0.9)
        self._pnl("T1", "LATE", -100, 4.0, 2.0)     # bought near the top
        self._pnl("T2", "LATE", 20, 6.0, 7.5)
        self._pnl("T2", "HODL", 0, 2.1, None, 0)    # early but never sold
        for i, (m, side, ts) in enumerate((("T1", "buy", 0), ("T1", "sell", 7200), ("T2", "buy", 0),
                                           ("T2", "sell", 3600 * 4))):
            self.icon.execute("INSERT INTO i2_trades VALUES (?,?,?,?,0,?,1,1,NULL,NULL)", (m, "EARLY", f"s{i}", ts, side))
        self.assertEqual(W.aggregate(self.icon, 1000), 3)
        rows = {r[0]: r for r in self.icon.execute("SELECT * FROM i2_cg_wallet")}
        e = rows["EARLY"]
        self.assertEqual(e[1:6], (3, 2, 2, 2, 650.0))   # tokens, winners, early winners, sold into, realized
        self.assertEqual(e[6], 3.0)                      # median hold of 2 h and 4 h
        self.assertEqual(rows["LATE"][3:5], (0, 0))
        self.assertEqual(rows["HODL"][3:5], (1, 0))
        top = W.top_wallets(self.icon, min_early=2)
        self.assertEqual([r["wallet"] for r in top], ["EARLY"])

    def test_candidates_and_refresh(self):
        import sqlite3
        W = self.W
        d = tempfile.mkdtemp()
        mid, vel = os.path.join(d, "midcap.db"), os.path.join(d, "veliki.db")
        m = sqlite3.connect(mid)
        m.executescript("CREATE TABLE tokens (mint TEXT PRIMARY KEY, id INTEGER, member INTEGER, vol24 REAL);"
                        "CREATE TABLE snap (id INTEGER, ts INTEGER, c24 REAL);")
        now = 1_796_100_000
        m.executemany("INSERT INTO tokens VALUES (?,?,?,?)", [("M1", 1, 1, 9), ("M2", 2, 1, 5), ("M3", 3, 0, 1)])
        m.executemany("INSERT INTO snap VALUES (?,?,?)", [(2, now - 3600, 80), (1, now - 3600, 10), (3, now - 90000, 200)])
        m.commit()
        m.close()
        v = sqlite3.connect(vel)
        v.executescript("CREATE TABLE tokens (mint TEXT PRIMARY KEY, rank INTEGER); INSERT INTO tokens VALUES ('V1', 1);")
        v.close()
        con = store.connect(os.path.join(d, "s.db"))
        con.execute("INSERT INTO pools (pool, token, created_ts, price0, peak) VALUES ('P', 'G1', ?, 1, 1.6)",
                    (now - 3 * 86400,))
        con.execute("INSERT INTO pools (pool, token, created_ts, price0, peak) VALUES ('Q', 'G2', ?, 1, 1.2)",
                    (now - 3 * 86400,))
        con.commit()
        c = W.candidates(con, now, paths={"midcap": mid, "veliki": vel})
        self.assertEqual([(x["token"], x["why"]) for x in c],
                         [("M2", "mover24"), ("G1", "grad15"), ("M1", "midcap"), ("V1", "veliki")])
        due = W.due_candidates(self.icon, c, now, limit=10)
        self.assertEqual(len(due), 4)
        self.icon.executemany("INSERT INTO i2_fetch VALUES (?,?,0,0,1)",
                              [(f"cgpnl:{t}", now - 2 * 86400) for t in ("M2", "G1", "M1", "V1")])
        due = [x["token"] for x in W.due_candidates(self.icon, c, now, limit=10)]
        self.assertEqual(due, ["M2"])                 # a mover again after a day; lists after 3 days; G1 once
        due = [x["token"] for x in W.due_candidates(self.icon, c, now + 2 * 86400, limit=10)]
        self.assertEqual(due, ["M2", "M1", "V1"])
