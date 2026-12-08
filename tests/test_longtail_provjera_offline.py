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

    def test_month_medians_and_days(self):
        r = self.res()
        self.assertTrue(r["launchpads"]["pump.fun"]["live_start"])
        self.assertIsNotNone(r["launchpads"]["pump.fun"]["live_median_per_day"])
        self.assertTrue(all(m["days_with_any"] >= 0 for m in r["months"]))
        days = {d["day"]: d for d in r["days"]}
        for f in self.fates:
            if NOW - f["created_ts"] < 59 * 86400:
                self.assertIn(P._day(f["created_ts"]), days)

    def test_read_only(self):
        st, n0 = os.stat(self.db), sqlite3.connect(self.db).execute("SELECT COUNT(*) FROM pools").fetchone()[0]
        before = sorted(os.listdir(self.dir))
        _run(["--db", self.db])
        _run(["--db", self.db, "--json"])
        st2 = os.stat(self.db)
        self.assertEqual((st.st_size, st.st_mtime_ns), (st2.st_size, st2.st_mtime_ns))
        self.assertEqual(sqlite3.connect(self.db).execute("SELECT COUNT(*) FROM pools").fetchone()[0], n0)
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
            ja, jb = json.loads(a.stdout), json.loads(b.stdout)
            for j in (ja, jb):   # 8.12. (integration): free space moves whenever anything else writes to the disk
                j.get("disk", {}).pop("free_bytes", None)
            self.assertEqual(ja, jb)
            # the owner's way: a copy in /tmp, run from the app directory without PYTHONPATH
            env2 = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            c = subprocess.run([sys.executable, copy, "--db", self.db, "--json"], cwd=ROOT, env=env2,
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(c.returncode, 0, c.stderr)
            jc = json.loads(c.stdout)
            jc.get("disk", {}).pop("free_bytes", None)
            self.assertEqual(jc, jb)
        finally:
            shutil.rmtree(other, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
