"""8.12. revizija, prijedlog 12 (noćni poslovi): "database is locked" in the insajderi2 night pass.

The pass is a batch job: it waits out another writer of insajderi.db instead of dying after the live loops' 60 s, and
the Long Tail aggregate (the minutes-long writer of the same file) no longer holds the write lock through its
per-wallet loop. The concurrency test runs the whole offline pass while another connection keeps writing."""
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from insajderi import run, store  # noqa: E402
from longtail import wallets as ltw  # noqa: E402
from tests.test_insajderi2_offline import build_world, cfg, t0_of  # noqa: E402


class PassWaitsForWriters(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p, self.ch = build_world(self.tmp.name)
        self.now = t0_of(6) + 2 * 86400

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self):
        return run.run("once", now=self.now, cfg=cfg(), credits=100_000, fetch=self.ch.fetch, log=lambda m: None,
                       **self.p)

    def test_pass_connection_waits_longer_than_the_loops(self):
        seen = []
        real = store.connect

        def spy(*a, **k):
            con = real(*a, **k)
            seen.append(con.execute("PRAGMA busy_timeout").fetchone()[0])
            return con
        with mock.patch.object(store, "connect", spy):
            self._run()
        self.assertTrue(seen)
        self.assertGreaterEqual(seen[0], 300_000)                  # the pass waits minutes, not 60 s
        self.assertEqual(real(self.p["insajderi_db"]).execute("PRAGMA busy_timeout").fetchone()[0], 60_000)

    def test_pass_finishes_while_another_loop_writes(self):
        path = self.p["insajderi_db"]
        c0 = store.connect(path)
        c0.execute("PRAGMA journal_mode=WAL")                      # as in production (ops/dbs.startup)
        c0.execute("CREATE TABLE IF NOT EXISTS t_other (i INTEGER)")
        c0.commit()
        c0.close()
        stop, wrote, errors = threading.Event(), [], []

        def writer():                                              # the Long Tail / live loop: short write bursts
            w = sqlite3.connect(path, timeout=30)
            i = 0
            while not stop.is_set():
                try:
                    w.execute("BEGIN IMMEDIATE")
                    w.execute("INSERT INTO t_other VALUES (?)", (i,))
                    time.sleep(0.15)                               # holds the write lock
                    w.commit()
                    wrote.append(i)
                    i += 1
                except sqlite3.OperationalError as e:
                    errors.append(str(e))
                time.sleep(0.01)
            w.close()
        th = threading.Thread(target=writer, daemon=True)
        th.start()
        try:
            with mock.patch.object(store, "PASS_BUSY_S", 30):
                s = self._run()
        finally:
            stop.set()
            th.join(10)
        self.assertEqual(s["call_events"], 6)                      # the pass completed its work
        self.assertGreater(len(wrote), 0)
        self.assertEqual(errors, [])
        n = sqlite3.connect(path).execute("SELECT COUNT(*) FROM t_other").fetchone()[0]
        self.assertEqual(n, len(wrote))                            # every write of the other loop landed


class _Proxy:
    """A connection that lets the test act just before a given statement runs."""

    def __init__(self, con, needle, hook):
        self.con, self.needle, self.hook = con, needle, hook

    def execute(self, sql, *a):
        if self.needle in sql:
            self.hook()
        return self.con.execute(sql, *a)

    def __getattr__(self, k):
        return getattr(self.con, k)


class AggregateReleasesLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "insajderi.db")
        con = store.connect(self.path)
        con.execute("PRAGMA journal_mode=WAL")
        ltw.ensure(con)
        con.execute("INSERT INTO i2_cg_tok VALUES ('T', 'test', 1.0, 10.0, 1, 0, ?)", (ltw.SRC,))
        for k in range(5):
            w = f"W{k}"
            con.execute("INSERT INTO i2_cg_pnl VALUES ('T', ?, 100, 0, 10, 110, 1, 1, 1.1, 8.0, 0, 0, ?)", (w, ltw.SRC))
            con.execute("INSERT INTO i2_trades VALUES ('T', ?, ?, 1000, 1, 'buy', 1, 1, NULL, NULL)", (w, f"b{k}"))
            con.execute("INSERT INTO i2_trades VALUES ('T', ?, ?, ?, 2, 'sell', 1, 1, NULL, NULL)",
                        (w, f"s{k}", 1000 + 3600 * (k + 1)))
        con.commit()
        con.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_other_writer_gets_in_during_the_per_wallet_loop(self):
        other = sqlite3.connect(self.path, timeout=0)              # no wait at all: a held lock fails at once
        other.execute("CREATE TABLE IF NOT EXISTS t_other (i INTEGER)")
        other.commit()
        got, errs = [], []

        def hook():
            try:
                other.execute("INSERT INTO t_other VALUES (1)")
                other.commit()
                got.append(1)
            except sqlite3.OperationalError as e:
                errs.append(str(e))
                other.rollback()
        icon = sqlite3.connect(self.path, timeout=0)
        n = ltw.aggregate(_Proxy(icon, "FROM i2_trades WHERE wallet=?", hook), now=5000)
        self.assertEqual(n, 5)
        self.assertEqual(errs, [])
        self.assertEqual(len(got), 5)                              # one write slot before every wallet
        holds = sorted(h for (h,) in icon.execute("SELECT median_hold_h FROM i2_cg_wallet"))
        self.assertEqual(holds, [1.0, 2.0, 3.0, 4.0, 5.0])         # the result is unchanged


if __name__ == "__main__":
    unittest.main()
