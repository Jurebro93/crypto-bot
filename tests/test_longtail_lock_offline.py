"""10.12.2026 (lock), without network: on 9.12. the tracker's collector ended 39 times with "database is locked". The
web process's long read of survival.db (rollback journal) held a SHARED lock, the collector's COMMIT waited its busy
timeout and failed, and the final commit of its loop, outside the try, ended the process and rolled back the pass.
Here: the failure reproduced in the rollback journal; the tracker's own file switched to WAL (by connect and at
start-up), where a reader with an open cursor never holds the commit back; and the loop surviving a locked commit."""
import contextlib
import io
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock as mock

from longtail import collect, jobs, store
from ops import dbs, disk

ROWS = 3000


def fill(con):
    con.executemany("INSERT INTO candles VALUES (?,?,1,1,1,1,1)", [(f"P{i % 30:02d}", i) for i in range(ROWS)])
    con.commit()


def mode(path):
    c = sqlite3.connect(path)
    try:
        return c.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        c.close()


def ro(path, timeout=0.2):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=timeout)


def calls(path):
    c = ro(path, timeout=5)
    try:
        return c.execute("SELECT COALESCE(SUM(n), 0) FROM calls").fetchone()[0]
    finally:
        c.close()


def count_call(con, job="live"):   # what Budget._count does before every request
    con.execute("INSERT INTO calls VALUES (?,?,1) ON CONFLICT(day, job) DO UPDATE SET n = n + 1", ("2026-12-09", job))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ltlock")
        self.addCleanup(shutil.rmtree, self.dir, True)
        env = mock.patch.dict(os.environ, {"LONGTAIL_DIR": os.path.join(self.dir, "lt"), "LONGTAIL_DB": "",
                                           "LONGTAIL_OWN_FROM": "never"})
        env.start()
        self.addCleanup(env.stop)
        self.path = store.path()
        self.opened = []

    def tearDown(self):
        for c in self.opened:
            try:
                c.close()
            except sqlite3.Error:
                pass

    def keep(self, con):
        self.opened.append(con)
        return con

    def reading(self):
        """A mode=ro reader in the middle of a long statement (the tracker's refresh streaming the candles)."""
        r = self.keep(ro(self.path))
        cur = r.execute("SELECT pool, ts FROM candles ORDER BY pool, ts")
        self.assertIsNotNone(cur.fetchone())
        return r, cur


class RollbackJournal(Base):
    def test_a_reader_holds_the_commit_back_and_then_every_new_reader(self):
        """The 9.12. failure: a database given by path keeps the rollback journal (as the old tracker file did)."""
        con = self.keep(store.connect(self.path))
        fill(con)
        self.assertEqual(mode(self.path), "delete")
        r, cur = self.reading()
        w = self.keep(store.connect(self.path))
        w.execute("PRAGMA busy_timeout=200")
        count_call(w)                                    # the write itself starts (RESERVED)
        with self.assertRaises(sqlite3.OperationalError) as e:
            w.commit()                                   # COMMIT waits for the reader's SHARED lock, then fails
        self.assertIn("locked", str(e.exception))
        self.assertTrue(w.in_transaction)                # nothing lost yet: the transaction is still open
        with self.assertRaises(sqlite3.OperationalError):   # and no new reader can start (the writer holds PENDING)
            self.keep(ro(self.path)).execute("SELECT COUNT(*) FROM pools").fetchone()
        self.assertEqual(len(cur.fetchall()), ROWS - 1)
        r.close()
        w.commit()                                       # the same transaction commits once the reader is gone
        self.assertEqual(calls(self.path), 1)


class Wal(Base):
    def test_connect_switches_the_trackers_file_and_a_reader_never_holds_the_commit_back(self):
        con = self.keep(store.connect())
        self.assertEqual(mode(self.path), "wal")
        self.assertEqual(con.execute("PRAGMA journal_size_limit").fetchone()[0], store.WAL_LIMIT)
        fill(con)
        r, cur = self.reading()
        w = self.keep(store.connect())
        w.execute("PRAGMA busy_timeout=200")
        count_call(w)
        t = time.time()
        w.commit()                                       # under a 200 ms busy timeout: it would raise if it waited
        self.assertLess(time.time() - t, 1.0)
        count_call(w)                                    # a write in progress does not hold a new reader back
        self.assertEqual(calls(self.path), 1)
        self.assertEqual(len(cur.fetchall()), ROWS - 1)  # the old reader finishes its own snapshot
        r.close()
        w.commit()
        self.assertEqual(calls(self.path), 2)

    def test_a_busy_file_is_left_for_a_later_connect(self):
        fill(self.keep(store.connect(self.path)))       # the file as it was: rollback journal
        r, cur = self.reading()
        out = io.StringIO()
        with mock.patch.object(store, "WAL_WAIT_S", 0.1), contextlib.redirect_stdout(out):
            t = time.time()
            con = self.keep(store.connect())             # never raises, never waits the full 60 s
        self.assertLess(time.time() - t, 5)
        self.assertIn("not in WAL yet", out.getvalue())
        self.assertEqual(con.execute("PRAGMA busy_timeout").fetchone()[0], 60000)
        cur.fetchall()
        r.close()
        self.assertEqual(mode(self.path), "delete")
        self.keep(store.connect())
        self.assertEqual(mode(self.path), "wal")

    def test_a_database_given_by_path_keeps_its_journal(self):
        """The judges' sample (longtail_sample/) and the test databases: no -wal/-shm next to a file that is copied."""
        p = os.path.join(self.dir, "sample", "survival.db")
        os.makedirs(os.path.dirname(p))
        fill(self.keep(store.connect(p)))
        self.assertEqual(mode(p), "delete")
        self.assertEqual(sorted(os.listdir(os.path.dirname(p))), ["survival.db"])

    def test_start_up_switches_only_the_journal(self):
        data = os.path.join(self.dir, "data")
        os.makedirs(data)
        with mock.patch.object(disk, "DATA_DIR", data), mock.patch.dict(os.environ, {"LONGTAIL_DIR": ""}):
            self.assertIsNone(dbs.longtail_wal())                       # no file: nothing is created
            self.assertFalse(os.path.exists(os.path.join(data, "longtail_data")))
            p = os.path.join(data, "longtail_data", "survival.db")
            os.makedirs(os.path.dirname(p))
            con = store.connect(p)
            fill(con)
            con.close()
            self.assertEqual(mode(p), "delete")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                dbs.startup()
            self.assertIn("survival.db journal wal", out.getvalue())
            self.assertEqual(mode(p), "wal")
            self.assertNotIn(p, dbs.files())        # no daily VACUUM of the big file (hourly compact)
            c = sqlite3.connect(p)
            self.assertEqual(c.execute("PRAGMA auto_vacuum").fetchone()[0], 0)
            c.close()


class Stop(BaseException):
    pass


class FakeBudget:
    def __init__(self, con, gk):
        self.con, self.job = con, "live"

    def check(self):
        pass

    def stopped(self):
        return False

    def set_idle(self, *a, **kw):
        pass

    def night_used(self):
        return 0

    def plan(self, now, hist_done=True):
        return {"target": 0, "spent": 0, "paused": 0, "hist": 0, "deep_hist": 0, "wallet": 0, "lt2": 0}


class FakeLt2:
    def __init__(self, *a):
        pass

    def turn(self, now, n):
        return False

    def sellers(self, now):
        return False

    def flag(self, now):
        pass

    def cache(self, now):
        pass

    def idle(self, now):
        return True


class Loop(Base):
    """The real jobs.run loop with its steps stubbed: the first pass counts three calls, as discovery does."""

    def run_loop(self, con, on_sleep):
        logs = []
        sleeps = []

        real_sleep, me = time.sleep, threading.get_ident()

        def sleep(_s):
            if threading.get_ident() != me:   # a background thread of another test module sleeps for real
                return real_sleep(_s)
            sleeps.append(_s)
            on_sleep(len(sleeps))

        def discover(con_, *_a, **_kw):
            count_call(con_)
            return 0
        with mock.patch("time.sleep", side_effect=sleep), mock.patch("os.nice", create=True), \
                mock.patch.object(store, "WAL_WAIT_S", 0.1), mock.patch.object(store, "connect", return_value=con), mock.patch.object(jobs, "Budget", FakeBudget), \
                mock.patch.object(jobs, "Lt2", FakeLt2), mock.patch.dict(sys.modules, {"insajderi": None}), \
                mock.patch.object(collect, "discover", side_effect=discover), \
                mock.patch.object(collect, "refresh"), mock.patch.object(collect, "finalize"), \
                mock.patch.object(jobs, "live_deep"), mock.patch.object(jobs, "trending_step"), \
                mock.patch.object(jobs, "hist_done", return_value=True), \
                mock.patch.object(jobs, "night", return_value=False), \
                mock.patch.object(jobs.P, "on", return_value=False), self.assertRaises(Stop):
            jobs.run(None, None, log=lambda *a: logs.append(" ".join(str(x) for x in a)))
        return logs

    def test_a_locked_final_commit_keeps_the_pass_and_says_so_once(self):
        """Rollback journal (the file before the switch): the reader holds the commit back for two passes."""
        fill(self.keep(store.connect(self.path)))
        r, cur = self.reading()
        w = self.keep(store.connect(self.path))
        w.execute("PRAGMA busy_timeout=200")

        def on_sleep(n):
            if n == 2:              # the reader ends after the second locked pass
                cur.fetchall()
                r.close()
            if n == 3:
                raise Stop
        logs = self.run_loop(w, on_sleep)
        locked = [x for x in logs if x.startswith("commit:")]
        self.assertEqual(len(locked), 2, logs)
        self.assertIn("database is locked", locked[0])
        self.assertIn("written again after 2 locked tries", locked[1])
        self.assertEqual([x for x in logs if x.startswith("error:")], [])
        self.assertEqual(calls(self.path), 3)       # the first pass's counted calls were not rolled back

    def test_in_wal_the_reader_does_not_hold_the_loop_back(self):
        fill(self.keep(store.connect()))
        _r, cur = self.reading()
        w = self.keep(store.connect())
        w.execute("PRAGMA busy_timeout=200")

        def on_sleep(n):
            raise Stop
        t = time.time()
        logs = self.run_loop(w, on_sleep)
        self.assertLess(time.time() - t, 2)
        self.assertEqual([x for x in logs if x.startswith(("commit:", "error:"))], [])
        self.assertEqual(calls(self.path), 3)       # visible while the reader is still in its statement
        self.assertEqual(len(cur.fetchall()), ROWS - 1)

    def test_a_busy_switch_is_tried_again_by_the_loop(self):
        """connect() found the file busy (rollback journal kept): the loop switches it once the reader is gone."""
        w = self.keep(store.connect(self.path))     # given by path: connect() leaves the journal as it is
        fill(w)
        self.assertEqual(w.execute("PRAGMA journal_mode").fetchone()[0], "delete")

        def on_sleep(n):
            raise Stop
        logs = self.run_loop(w, on_sleep)
        self.assertEqual(w.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertIn("survival.db: journal wal", logs)
        self.assertEqual(calls(self.path), 3)

    def test_any_other_commit_error_still_ends_the_loop(self):
        con = self.keep(store.connect())

        class Broken:
            def __getattr__(self, name):
                return getattr(con, name)

            def commit(self):
                raise sqlite3.OperationalError("disk I/O error")
        with self.assertRaises(sqlite3.OperationalError) as e:
            self.run_loop(Broken(), lambda n: None)
        self.assertIn("disk I/O error", str(e.exception))


if __name__ == "__main__":
    unittest.main()
