"""Two lanes for the heavy-job lock (8.12., revizija, prijedlog 12), offline, temp lock files only:

  - memory-heavy and unknown jobs stay in lane a (the old lock file): two of them never run together
  - the listed short jobs go to lane b and run while a lane-a job holds its lock
  - a lane-b job waits while the server has too little free memory
  - a night job that gets the lock after the night window does not start

    python3 -m unittest tests.test_noc_heavy_offline
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ops import heavy  # noqa: E402

PY = sys.executable


class Lanes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(heavy, "LOCK", os.path.join(self.tmp.name, "heavy.lock"))
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_lane_of(self):
        b = [[PY, "-m", "rugfilter.archive"], [PY, "/app/run_exits.py", "rollback"], [PY, "run_kol.py", "once"],
             [PY, "/app/run_kol.py", "--verbose", "once"], [PY, "run_calendar.py", "--days", "14"]]
        a = [[PY, "run_wallets.py", "kopirljivost", "--night"], [PY, "run_osobe.py", "noc"],
             [PY, "run_insajderi.py", "night"], [PY, "run_wallets.py", "kopija", "--night"], [PY, "run_dugo.py", "once"],
             [PY, "-m", "ops.health", "--hourly"], [PY, "run_wallets.py", "povijest", "--kind", "night"],
             [PY, "run_exits.py", "fit"], [PY, "run_nepoznat.py"], [],
             [PY, "run_kol.py", "backfill", "--budget", "5", "--winners", "300"]]   # review: the long paid backfill
        for x in b:
            self.assertEqual(heavy.lane_of(x), "b", x)
        for x in a:
            self.assertEqual(heavy.lane_of(x), "a", x)
        self.assertEqual(heavy.lane_path("a"), heavy.LOCK)   # lane a is the old lock: Python callers are unchanged

    def test_two_lane_a_jobs_never_together_lane_b_runs_beside(self):
        with heavy.slot(wait=0, label="kopirljivost") as got:
            self.assertTrue(got)
            with heavy.slot(wait=0, label="osobe") as got2:          # the same lane: busy
                self.assertFalse(got2)
            with mock.patch.object(heavy, "mem_available_mb", return_value=1500.0):
                with heavy.slot(wait=0, label="rug arhiva", lane="b") as got3:   # the other lane: free
                    self.assertTrue(got3)
                    self.assertIn("rug arhiva", heavy.holder("b"))
        self.assertIn("kopirljivost", heavy.holder("a"))

    def test_lane_b_waits_for_free_memory(self):
        with mock.patch.object(heavy, "mem_available_mb", return_value=100.0):
            t = time.time()
            with heavy.slot(wait=0, label="kol", lane="b") as got:
                self.assertFalse(got)
            self.assertLess(time.time() - t, 2)
        with mock.patch.object(heavy, "mem_available_mb", return_value=None):   # unreadable: no hold
            with heavy.slot(wait=0, label="kol", lane="b") as got:
                self.assertTrue(got)

    def test_run_takes_the_job_lane_in_a_real_subprocess(self):
        """A lane-a job holds its lock in another process; a lane-b command runs at once, a lane-a one does not."""
        holder = subprocess.Popen([PY, "-c", "import sys, time; sys.path.insert(0, %r); from ops import heavy; "
                                   "heavy.LOCK = %r\nwith heavy.slot(label='dugi posao'):\n    print('ok', flush=True); "
                                   "time.sleep(30)" % (ROOT, heavy.LOCK)], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "ok")
            with mock.patch.object(heavy, "mem_available_mb", return_value=1500.0):
                r = heavy.run([PY, "-c", "print(1)", "run_kol.py"], lane="b", wait=5, capture_output=True)
            self.assertIsNotNone(r)
            self.assertEqual(r.returncode, 0)
            self.assertIsNone(heavy.run([PY, "-c", "print(1)"], lane="a", wait=1))
        finally:
            holder.kill()
            holder.wait()

    def test_night_job_after_the_window_does_not_start(self):
        ran = []
        with mock.patch.object(heavy, "night_now", return_value=False), \
                mock.patch.object(heavy.subprocess, "run", side_effect=lambda *a, **k: ran.append(a)):
            r = heavy.run([PY, "run_wallets.py", "kopirljivost", "--night"], night=True)
        self.assertEqual((r.returncode, ran), (0, []))
        with mock.patch.object(heavy, "night_now", return_value=True), \
                mock.patch.object(heavy.subprocess, "run", side_effect=lambda *a, **k: ran.append(a) or
                                  subprocess.CompletedProcess(a, 0)):
            heavy.run([PY, "run_wallets.py", "kopirljivost", "--night"], night=True)
        self.assertEqual(len(ran), 1)

    def test_main_lane_flag(self):
        seen = {}

        def fake_run(argv, priority=False, lane=None, night=False):
            seen.update(lane=lane, night=night, argv=argv)
            return subprocess.CompletedProcess(argv, 0)
        with mock.patch.object(heavy, "run", fake_run), mock.patch("ops.fokus.skip_cmd", return_value=False), \
                mock.patch("ops.drustveni.skip_cmd", return_value=False), \
                mock.patch.object(heavy, "wait_for_night", lambda *_a: None):
            self.assertEqual(heavy.main(["--night", "--lane", "b", "run_x.py", "go"]), 0)
        self.assertEqual((seen["lane"], seen["night"], seen["argv"][1:]), ("b", True, ["run_x.py", "go"]))


class UiLockMessage(unittest.TestCase):
    """8.12. (noc handover): a page build that finds the lock busy names the lane-b holder too."""

    def test_busy_message_names_both_lanes(self):
        import contextlib
        import run_ui

        @contextlib.contextmanager
        def busy(**_k):
            yield False
        seen = {}
        with mock.patch.object(heavy, "slot", busy), \
                mock.patch.object(heavy, "holder", lambda lane="a": {"a": "osobe", "b": "run_kol.py once"}[lane]), \
                mock.patch("ops.health.container_free_mb", return_value=10.0), \
                mock.patch.object(run_ui, "_last_copy", lambda path, why: seen.setdefault("why", why) and (503, b"")):
            run_ui.build_in_child("/pregled")
        self.assertIn("brava zauzeta (osobe; traka b: run_kol.py once)", seen["why"])


if __name__ == "__main__":
    unittest.main()
