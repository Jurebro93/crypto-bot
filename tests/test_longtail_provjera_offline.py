"""longtail/provjera.py (8.12.2026, H5/H16): read-only counts on the tracker database. Exact counts, the database is not
changed, no pool or token string in the output, a missing database exits non-zero with one line, n_auth and
n_rpc_holders are separate, and a pasted copy run as a script from another folder prints the same."""
import contextlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from test_longtailui_offline import NOW, build_db  # noqa: E402
from longtail import provjera as P  # noqa: E402
from ui import longtailpub as L  # noqa: E402


def _stable(res):
    """The result without the disk's free space, which other processes move between two runs."""
    res["disk"].pop("free_bytes")
    res["disk"].pop("total_bytes")
    return res


def _run(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = P.main(argv, now=NOW)
    return code, buf.getvalue()


class Provjera(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.db = os.path.join(cls.dir, "survival.db")
        build_db(cls.db)
        con = sqlite3.connect(cls.db)
        con.row_factory = sqlite3.Row
        fates = {r["pool"]: r for r in L.pool_fates(con)}
        pump = sorted(p for p, r in fates.items() if r["launchpad"] == "pump.fun")
        bonk = sorted(p for p, r in fates.items() if r["launchpad"] == "letsbonk")
        # pump.fun: 3 RPC rows (one with mint authority still set), 2 CoinGecko rows with authority read,
        # 1 CoinGecko row without authority, 1 other source; letsbonk: 1 RPC row with freeze authority
        upd = [(pump[0], 0, 0, "rpc@graduation"), (pump[1], 1, 0, "rpc@graduation"), (pump[2], 0, 0, "rpc@graduation"),
               (pump[3], 0, 0, "coingecko@graduation"), (pump[4], 0, 1, "coingecko@graduation"),
               (pump[5], None, None, "coingecko@graduation"), (pump[6], None, None, "rpc@late"),
               (bonk[0], 0, 1, "rpc@graduation")]
        for pool, m, f, src in upd:
            con.execute("UPDATE pools SET mint_auth=?, freeze_auth=?, holders_src=? WHERE pool=?", (m, f, src, pool))
        cls.rpc_ts = sorted(fates[p]["created_ts"] for p in (pump[0], pump[1], pump[2]))
        # a pool that is not a graduation (FDV above the cap) with RPC reads does not count
        con.execute("UPDATE pools SET fdv0=900000, mint_auth=1, holders_src='rpc@graduation' WHERE pool=?", (pump[7],))
        con.commit()
        cls.fates = L.pool_fates(con)
        cls.strings = [s for r in con.execute("SELECT pool, token FROM pools") for s in r]
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def res(self):
        code, out = _run(["--db", self.db, "--json"])
        self.assertEqual(code, 0)
        return json.loads(out)

    def test_counts_exact(self):
        r = self.res()
        n_pump = sum(f["launchpad"] == "pump.fun" for f in self.fates)
        self.assertEqual(r["total"]["graduations"], len(self.fates))
        pf = r["launchpads"]["pump.fun"]
        self.assertEqual(pf["graduations"], n_pump)
        self.assertEqual((pf["src_rpc"], pf["src_coingecko"], pf["src_other"], pf["src_null"]), (3, 3, 1, n_pump - 7))
        self.assertEqual((pf["n_auth"], pf["n_rpc_holders"], pf["overlap"]), (5, 3, 3))
        self.assertEqual((pf["auth_set_in_n_auth"], pf["auth_set_in_rpc"]), (2, 1))
        self.assertEqual((pf["rpc_first"], pf["rpc_last"]), (P._day(self.rpc_ts[0]), P._day(self.rpc_ts[-1])))
        lb = r["launchpads"]["letsbonk"]
        self.assertEqual((lb["n_auth"], lb["n_rpc_holders"], lb["auth_set_in_rpc"]), (1, 1, 1))
        self.assertEqual((r["total"]["n_auth"], r["total"]["n_rpc_holders"], r["total"]["overlap"]), (6, 4, 4))
        for lp in ("pump.fun", "letsbonk", "bags"):   # the month cohorts add up to the page's graduations
            self.assertEqual(sum(m["graduations"] for m in r["months"] if m["launchpad"] == lp),
                             sum(f["launchpad"] == lp for f in self.fates))
        self.assertEqual(r["disk"]["rows"]["pools"], 250)
        self.assertIn("free_bytes", r["disk"])

    def test_n_auth_and_rpc_holders_separate(self):
        r = self.res()
        pf = r["launchpads"]["pump.fun"]
        self.assertNotEqual(pf["n_auth"], pf["n_rpc_holders"])   # CoinGecko rows with authority count in n_auth only
        code, out = _run(["--db", self.db])
        self.assertIn("n_auth (mint_auth read from RPC): 6", out)
        self.assertIn("n_rpc_holders (holders_src=rpc@graduation): 4", out)

    def test_same_graduations_as_analyze_paths(self):
        from longtail import analyze as A
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        keys = A.paths(con)
        lps = {p: L._launchpad(row) for p, (row, _p0, _pts) in keys.items()}
        con.close()
        r = self.res()
        self.assertEqual(r["total"]["graduations"], len(keys))
        for lp in ("pump.fun", "letsbonk", "bags"):
            self.assertEqual(r["launchpads"][lp]["graduations"], sum(v == lp for v in lps.values()))
        self.assertEqual(r["no_created_ts"], 0)

    def test_month_medians_and_days(self):
        import statistics
        r = self.res()
        today = P._day(NOW)
        per_day = {}
        for f in self.fates:
            k = (f["launchpad"], P._day(f["created_ts"]))
            per_day[k] = per_day.get(k, 0) + 1
        con = sqlite3.connect(self.db)
        # the live collector's pools (first seen within an hour of creation), graduations only
        first = con.execute("SELECT MIN(first_seen_ts) FROM pools WHERE launchpad='pump.fun' AND fdv0 <= 500000 "
                            "AND first_seen_ts - created_ts < 3600").fetchone()[0]
        con.close()
        pf = r["launchpads"]["pump.fun"]
        self.assertEqual(pf["live_start"], P._day(first))
        live = [n for (lp, d), n in per_day.items() if lp == "pump.fun" and P._day(first) < d < today]
        self.assertEqual(pf["live_median_per_day"], round(float(statistics.median(live)), 1))
        for m in r["months"]:
            days = [n for (lp, d), n in per_day.items() if lp == m["launchpad"] and d[:7] == m["month"] and d < today]
            self.assertEqual(m["days_with_any"], len(days))
            self.assertEqual(m["median_per_day"], round(float(statistics.median(days)), 1) if days else None)
        nov = [m for m in r["months"] if m["month"] == "2025-11"]
        dec = [m for m in r["months"] if m["month"] == "2025-12"]
        self.assertTrue(nov and dec)
        self.assertTrue(all(m["days_total"] == 30 for m in nov))   # November is over on 2 Dec
        self.assertTrue(all(m["days_total"] == 1 for m in dec))    # 1 Dec only: 2 Dec (today) is left out
        # every one of the last 60 days is listed, also the empty ones (a gap in the history shows as zeros)
        self.assertEqual([d["day"] for d in r["days"]], [P._day(NOW - k * 86400) for k in range(59, -1, -1)])
        self.assertTrue(any(not any(v for k, v in d.items() if k != "day") for d in r["days"]))
        for d in r["days"]:
            for lp in ("pump.fun", "letsbonk", "bags"):
                self.assertEqual(d[lp], per_day.get((lp, d["day"]), 0))

    def test_short_chunks_give_the_same_counts(self):
        whole = _stable(self.res())
        old = P.CHUNK
        P.CHUNK = 7   # many short statements instead of one: the collector can commit in between
        try:
            self.assertEqual(_stable(self.res()), whole)
        finally:
            P.CHUNK = old

    def test_slow_row_count_falls_back_to_max_rowid(self):
        class Slow:
            """A connection whose COUNT(*) is stopped, as one running past COUNT_CAP_S is."""
            def __init__(self, con):
                self.con = con

            def interrupt(self):
                pass

            def execute(self, sql, *a):
                if sql.startswith("SELECT COUNT(*)"):
                    raise sqlite3.OperationalError("interrupted")
                return self.con.execute(sql, *a)

        con = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)
        try:
            k = P.disk(Slow(con), self.db)
            n_sn = con.execute("SELECT MAX(rowid) FROM snipers").fetchone()[0]
        finally:
            con.close()
        self.assertEqual(k["rows"]["pools"], 250)   # no row was ever deleted: max(rowid) is the count
        self.assertEqual(k["rows"]["snipers"], n_sn)
        self.assertEqual(k["rows_upper_bound"], list(P.TABLES))
        self.assertEqual(self.res()["disk"]["rows_upper_bound"], [])   # a quick count is exact
        old = P.COUNT_CAP_S
        try:   # the real timer: a cap long enough never stops a count and leaves no interrupt behind
            P.COUNT_CAP_S = 60
            con = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)
            self.assertEqual(P._count(con, "pools"), (250, False))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM pools").fetchone()[0], 250)
            con.close()
        finally:
            P.COUNT_CAP_S = old

    def _n_pools(self):
        con = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)
        try:
            return con.execute("SELECT COUNT(*) FROM pools").fetchone()[0]
        finally:
            con.close()

    def test_read_only(self):
        st, n0 = os.stat(self.db), self._n_pools()
        before = sorted(os.listdir(self.dir))
        _run(["--db", self.db])
        _run(["--db", self.db, "--json"])
        st2 = os.stat(self.db)
        self.assertEqual((st.st_size, st.st_mtime_ns), (st2.st_size, st2.st_mtime_ns))
        self.assertEqual(self._n_pools(), n0)
        self.assertEqual(sorted(os.listdir(self.dir)), before)   # no cache, journal or new file left behind

    def test_no_pool_or_token_in_output(self):
        for argv in (["--db", self.db], ["--db", self.db, "--json"]):
            out = _run(argv)[1]
            for s in self.strings:
                if s:
                    self.assertNotIn(s, out)

    def test_missing_database(self):
        code, out = _run(["--db", os.path.join(self.dir, "nema.db")])
        self.assertNotEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "nema.db")))

    def test_busy_database(self):
        db = os.path.join(self.dir, "busy.db")
        shutil.copy(self.db, db)
        w = sqlite3.connect(db, isolation_level=None)
        w.execute("BEGIN EXCLUSIVE")
        try:
            import unittest.mock as mock
            real = sqlite3.connect
            with mock.patch.object(P.sqlite3, "connect", lambda *a, **k: real(*a, **{**k, "timeout": 0.1})):
                code, out = _run(["--db", db])
        finally:
            w.rollback()
            w.close()
        self.assertNotEqual(code, 0)
        self.assertEqual(out.strip(), "busy, try again")

    def test_pasted_copy_as_script(self):
        def same(out):
            return _stable(json.loads(out))

        other = tempfile.mkdtemp()
        try:
            copy = os.path.join(other, "provjera.py")
            shutil.copy(os.path.join(ROOT, "longtail", "provjera.py"), copy)
            env = {**os.environ, "PYTHONPATH": ROOT}
            a = subprocess.run([sys.executable, copy, "--db", self.db, "--json"], cwd=other, env=env,
                               capture_output=True, text=True, timeout=120)
            b = subprocess.run([sys.executable, "-m", "longtail.provjera", "--db", self.db, "--json"], cwd=ROOT,
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(a.returncode, 0, a.stderr)
            self.assertEqual(b.returncode, 0, b.stderr)
            self.assertEqual(same(a.stdout), same(b.stdout))
            # the owner's way: a copy in /tmp, run from the app directory without PYTHONPATH
            env2 = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            c = subprocess.run([sys.executable, copy, "--db", self.db, "--json"], cwd=ROOT, env=env2,
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(c.returncode, 0, c.stderr)
            self.assertEqual(same(c.stdout), same(b.stdout))
            d = subprocess.run([sys.executable, copy, "--db", self.db], cwd=ROOT, env=env2,
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(d.returncode, 0, d.stderr)
            self.assertIn("n_rpc_holders (holders_src=rpc@graduation): 4", d.stdout)
        finally:
            shutil.rmtree(other, ignore_errors=True)



class Lt2Counts(unittest.TestCase):
    """Item 9 (9.12.2026): the Graduation Survival 2 tables, counted read-only, with no address in the output."""
    SYS = P.SYSTEM_PROGRAM

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.db = os.path.join(cls.dir, "survival.db")
        build_db(cls.db, counts={"pump.fun": 12, "letsbonk": 4})
        con = sqlite3.connect(cls.db)
        day = P._day(NOW)
        ex = con.executemany
        ex("INSERT INTO life (pool, read_ts, status) VALUES (?, ?, ?)",
           [("LIFEPOOL1", NOW, "alive"), ("LIFEPOOL2", NOW, "alive"), ("LIFEPOOL3", NOW, "dead"),
            ("LIFEPOOL4", NOW, "partial"), ("LIFEPOOL5", NOW, None)])
        ex("INSERT INTO crash (pool, read_ts, src, n_min, crash, crash_min) VALUES (?, ?, 'live', ?, ?, ?)",
           [("CRASHPOOL1", NOW, 0, None, None), ("CRASHPOOL2", NOW, 300, 0, None), ("CRASHPOOL3", NOW, 280, 0, None),
            ("CRASHPOOL4", NOW, 300, 1, 12), ("CRASHPOOL5", NOW, 300, 1, 40)])
        ex("INSERT INTO creators VALUES (?, ?, ?, ?, ?)",
           [("TOKENAAAA1", "curve", "WALLETAAAA1", 0, NOW), ("TOKENAAAA1", "gt", "WALLETAAAA1", 0, NOW),
            ("TOKENBBBB2", "curve", "PDAADDRESS1", 1, NOW), ("TOKENCCCC3", "curve", "", 0, NOW),
            ("TOKENDDDD4", "gt", "WALLETAAAA1", 0, NOW), ("TOKENEEEE5", "gt", "", 0, NOW),
            ("TOKENFFFF6", "curve", "WALLETBBBB2", 0, NOW)])
        ex("INSERT INTO wallet_kind VALUES (?, ?, ?, ?)",
           [("WALLETAAAA1", cls.SYS, 0, NOW), ("WALLETBBBB2", cls.SYS, 0, NOW), ("WALLETCCCC3", "", 0, NOW),
            ("WALLETDDDD4", "invalid", 0, NOW), ("WALLETEEEE5", "TOKENPROGRAMX", 1, NOW)])
        ex("INSERT INTO crash_sellers VALUES (?, ?, ?, ?, ?, 'early')",
           [("CRASHPOOL4", "SELLERAAAA1", "crash", 900.0, 3), ("CRASHPOOL4", "SELLERBBBB2", "crash", 60.0, 1),
            ("CRASHPOOL6", "SELLERAAAA1", "crash", 75.0, 1), ("CRASHPOOL4", "WALLETAAAA1", "dev30", 10.0, 2)])
        ex("INSERT INTO seller_stats VALUES (?, ?, ?, ?, ?, ?, ?)",
           [("SELLERAAAA1", 3, 2, 975.0, NOW - 86400, NOW, NOW), ("SELLERBBBB2", 2, 1, 60.0, NOW, NOW, NOW),
            ("SELLERCCCC3", 1, 0, 0.0, NOW, NOW, NOW)])
        ex("INSERT INTO capture (hour_ts, dex, read_ts, ours, found, ours_found, extra, ours_alive7, alive7_found) "
           "VALUES (?, ?, ?, 1, 1, 1, 0, 0, 0)",
           [(NOW - 86400 * 2, "pumpswap", NOW), (NOW - 86400 * 2, "raydium", NOW), (NOW - 86400, "pumpswap", NOW),
            (NOW - 86400, "raydium", NOW)])
        con.execute("CREATE TABLE chain_cohort (pool TEXT PRIMARY KEY)")      # the cohort module's table, when there
        ex("INSERT INTO chain_cohort VALUES (?)", [("COHORTPOOL1",), ("COHORTPOOL2",)])
        ex("INSERT OR REPLACE INTO kv VALUES (?, ?)",
           [("sellers:last", json.dumps({"ts": NOW, "pools": 5, "rugs": 1, "wallets": 3, "note": "WALLETAAAA1"})),
            ("sellers:night", day), ("lt2:backfill_done", "0")])
        ex("INSERT OR REPLACE INTO calls VALUES (?, ?, ?)",
           [(day, "life", 3), (day, "creator", 5), (day, "hist", 7), (P._day(NOW - 86400), "crash", 9)])
        con.commit()
        con.close()
        cls.strings = ["LIFEPOOL", "CRASHPOOL", "TOKEN", "WALLET", "PDAADDRESS", "SELLER", "COHORTPOOL", cls.SYS]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def res(self):
        code, out = _run(["--db", self.db, "--json"])
        self.assertEqual(code, 0)
        return json.loads(out)["lt2"]

    def test_counts_exact(self):
        g = self.res()
        self.assertEqual(g["rows"], {"daily": 0, "life": 5, "crash": 5, "creators": 7, "wallet_kind": 5, "capture": 4,
                                     "crash_sellers": 4, "seller_stats": 3, "chain_cohort": 2, "capture_days": None})
        self.assertEqual(g["life_status"], {"alive": 2, "dead": 1, "none": 1, "partial": 1})
        self.assertEqual(g["crash"], {"rows": 5, "read": 4, "no_minutes": 1, "no_rug": 2, "rugs": 2,
                                      "rugs_by_minute_29": 1})
        self.assertEqual(g["creators"], {"curve": {"tokens": 4, "with_creator": 3, "pda": 1},
                                         "gt": {"tokens": 3, "with_creator": 2, "pda": 0}})
        # the page's creator: A and D by gt (one wallet), F by curve; B's curve creator is a PDA
        self.assertEqual((g["creators_with_2_or_more"], g["creators_tokens_named"]), (1, 3))
        self.assertFalse(g["gt_pass_stopped"])
        self.assertEqual(g["wallet_kind"], {"system_program": 2, "no_account": 1, "invalid": 1, "other_owner": 1,
                                            "executable": 1})
        self.assertEqual(g["crash_sellers"], {"crash/early": {"pools": 2, "rows": 3},
                                              "dev30/early": {"pools": 1, "rows": 1}})
        self.assertEqual(g["seller_stats"], {"wallets": 3, "rugs_window_1_or_more": 2, "rugs_window_2_or_more": 1,
                                             "pools_sold_2_or_more": 2})
        self.assertEqual(g["capture"], {"hours": 2, "dexes": 2, "first_hour": P._day(NOW - 86400 * 2),
                                        "last_hour": P._day(NOW - 86400)})
        self.assertEqual(g["sellers_last"], {"ts": NOW, "pools": 5, "rugs": 1, "wallets": 3})   # numbers only
        self.assertEqual((g["sellers_night"], g["backfill_done"]), (P._day(NOW), "0"))
        self.assertEqual(g["calls_today"], {"creator": 5, "life": 3})
        self.assertEqual(g["rows_upper_bound"], [])

    def test_text_and_no_address(self):
        code, out = _run(["--db", self.db])
        self.assertEqual(code, 0)
        self.assertIn("Graduation Survival 2 collection", out)
        self.assertIn("crash: rows 5, read 4, no_minutes 1, no_rug 2, rugs 2, rugs_by_minute_29 1", out)
        self.assertIn("creators: curve: 4 tokens, 3 with a creator, 1 PDA; gt: 3 tokens, 2 with a creator, 0 PDA; "
                      "creators with 2 or more graduations: 1", out)
        self.assertIn("wallet owners: system_program 2, no_account 1, invalid 1, other_owner 1, executable 1", out)
        self.assertIn("crash_sellers: crash/early: 2 pools, 3 rows; dev30/early: 1 pools, 1 rows", out)
        self.assertIn("GT creator pass stopped: no", out)
        for o in (out, _run(["--db", self.db, "--json"])[1]):
            for s in self.strings:
                self.assertNotIn(s, o)

    def test_read_only(self):
        st = os.stat(self.db)
        before = sorted(os.listdir(self.dir))
        _run(["--db", self.db])
        st2 = os.stat(self.db)
        self.assertEqual((st.st_size, st.st_mtime_ns), (st2.st_size, st2.st_mtime_ns))
        self.assertEqual(sorted(os.listdir(self.dir)), before)

    def test_an_older_database_without_the_tables(self):
        db = os.path.join(self.dir, "old.db")
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT)")
        con.execute("INSERT INTO kv VALUES ('creator:gt_stopped', '1 x')")
        con.commit()
        g = P.lt2(con, NOW)
        con.close()
        self.assertEqual(set(g["rows"].values()), {None})
        self.assertTrue(g["gt_pass_stopped"])
        self.assertEqual((g["sellers_last"], g["calls_today"]), (None, None))
        self.assertFalse({"life_status", "crash", "creators", "wallet_kind", "seller_stats"} & set(g))
        self.assertIn("rows: daily=-", "\n".join(P.lt2_text(g)))

    def test_a_slow_statement_gives_none(self):
        class Slow:
            def __init__(self, con):
                self.con = con

            def interrupt(self):
                pass

            def execute(self, sql, *a):
                if "GROUP BY" in sql or sql.startswith("SELECT COUNT(*), SUM"):
                    raise sqlite3.OperationalError("interrupted")
                return self.con.execute(sql, *a)

        con = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)
        try:
            g = P.lt2(Slow(con), NOW)
        finally:
            con.close()
        self.assertEqual((g["life_status"], g["crash"], g["creators"], g["crash_sellers"]), (None, None, None, None))
        self.assertEqual(g["rows"]["life"], 5)
        self.assertTrue(P.lt2_text(g))


if __name__ == "__main__":
    unittest.main()
