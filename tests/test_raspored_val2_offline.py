"""14.12. (val 2, raspored), offline: the two scheduler entries wave 2 adds and the no-start gate of the holder count.

  - run_sched.VAL2 starts with exactly dubina (kvaliteta/dubina.py prolaz, once a day at 00:40 Zagreb) and popis
    (run_holderi.py popis, every 60 min inside 01-06 Zagreb), both light; an entry is scheduled only when its file is
    in the tree (val2_jobs), so a lane that is not merged leaves no thread and no process (the entries of 21.12. that
    follow them: tests/test_znacajke_spoj_offline);
  - the jobs that ran before are the first entries, in the same order, untouched; an error in the new entries
    leaves them as they were;
  - dubina is always due before the night window opens, in winter and in summer time;
  - popis starts no process while its switch (holderi/config.json "popis"."ukljuceno") is not a JSON true; a config
    that cannot be read starts the process as before, and no other command is touched by the gate;
  - the other no-start gates leave both commands alone; the process registry knows both;
  - a script the scheduler starts by a path inside a folder must not share that folder with a file named like a
    standard-library module (the reason popis goes through run_holderi.py);
  - the contract with the two job files (skipped while a file is not in the tree).

No network, no sleeping, temp files only; the repository's sched_state.json and holderi/config.json are never written.

    python3 -m unittest tests.test_raspored_val2_offline
"""
import datetime as dt
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402
from ops import cpuguard, heavy  # noqa: E402

UTC = dt.timezone.utc
# the schedule as it is on origin/main (the names and their order must not change). 21.12.: main 680984e has two more
# jobs than b5c0169 had (nalazi 15.12., bubblemaps 16.12.), so the old jobs are 23 and the wave-2 ones follow them
OLD = ["exits_rb", "market", "usage", "makrosit", "makrosit_ws", "makrosit_racuni", "makrosit_usporedba", "makrosit_tok", "trziste", "zapis", "raspon", "web", "events",
       "evreport", "trosak", "kriticar", "kriticar_dan", "kriticar_dubinski", "kriticar_trziste", "tocnost",
       "tokenstranice", "osobe", "hkanaliza", "helius", "nalazi", "bubblemaps"]
N_OLD = len(OLD)
DUBINA_FILE, POPIS_FILE = "kvaliteta/dubina.py", "holderi/popis.py"
POPIS_ARGS = ["run_holderi.py", "popis"]


def utc(y, m, d, hh=0, mm=0):
    return dt.datetime(y, m, d, hh, mm, tzinfo=UTC)


def touch(root, rel, text=""):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def popis_cmd():
    """The command exactly as run_sched.run builds it for the popis entry."""
    return [sys.executable, os.path.join(run_sched.ROOT, POPIS_ARGS[0]), *POPIS_ARGS[1:]]


def dubina_cmd():
    return [sys.executable, os.path.join(run_sched.ROOT, "kvaliteta/dubina.py"), "prolaz"]


class Entries(unittest.TestCase):
    def test_1_val2_starts_with_exactly_the_two_entries(self):
        self.assertEqual([e[0] for e in run_sched.VAL2][:2], ["dubina", "popis"])
        name, fn, args, need = run_sched.VAL2[0]
        self.assertIs(fn, run_sched.daily_local)
        self.assertEqual(args, (["kvaliteta/dubina.py", "prolaz"], 0, True, 40))     # 00:40 Zagreb, light
        self.assertEqual(need, DUBINA_FILE)
        name, fn, args, need = run_sched.VAL2[1]
        self.assertIs(fn, run_sched.every)
        self.assertEqual(args, (POPIS_ARGS, 60.0, True, True))                       # every 60 min, light, night only
        self.assertEqual(need, POPIS_FILE)
        for _name, _fn, args, _need in run_sched.VAL2:
            self.assertIs(args[2], True)                                             # light: no heavy lane is taken
        # popis is started through its runner, never by a path inside holderi/ (holderi/signal.py, test 10)
        self.assertNotIn("/", run_sched.VAL2[1][2][0][0])

    def test_2_an_entry_is_scheduled_only_with_its_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_sched.val2_jobs(root=tmp), [])                      # neither lane merged: nothing new
            touch(tmp, DUBINA_FILE)
            self.assertEqual([j[0] for j in run_sched.val2_jobs(root=tmp)], ["dubina"])
            touch(tmp, POPIS_FILE)
            got = run_sched.val2_jobs(root=tmp)
            self.assertEqual([j[0] for j in got], ["dubina", "popis"])               # both, in the order of VAL2
            for job in got:
                self.assertEqual(len(job), 3)                                        # (name, fn, args) like JOBS
            self.assertEqual(got, [e[:3] for e in run_sched.VAL2[:2]])
            os.remove(os.path.join(tmp, "kvaliteta", "dubina.py"))                   # the holder count alone
            self.assertEqual([j[0] for j in run_sched.val2_jobs(root=tmp)], ["popis"])
            own = [("a", run_sched.every, (["x.py"], 1.0, True), "nema.py"),
                   ("b", run_sched.every, (["y.py"], 1.0, True), POPIS_FILE)]
            self.assertEqual(run_sched.val2_jobs(root=tmp, jobs=own), [own[1][:3]])

    def test_3_the_old_jobs_come_first_unchanged_and_the_new_ones_follow(self):
        names = [j[0] for j in run_sched.JOBS]
        self.assertEqual(names[:N_OLD], OLD)
        self.assertEqual(run_sched.JOBS[N_OLD:], run_sched.val2_jobs())
        self.assertEqual(len(names), len(set(names)))                                # no name twice
        for job in run_sched.JOBS:
            self.assertEqual(len(job), 3, job[0])                                    # main() unpacks three names
            name, fn, args = job
            self.assertTrue(callable(fn), name)
            self.assertIsInstance(args[0], list, name)
            self.assertTrue(os.path.exists(os.path.join(ROOT, args[0][0])), name)    # never a job without its script
        doc = run_sched.__doc__
        self.assertIn("\n  dubina  kvaliteta/dubina.py prolaz", doc)
        self.assertIn("\n  popis   run_holderi.py popis  every 60 min inside 01-06 Zagreb", doc)
        self.assertIn("popis_off", doc)

    def test_3b_with_both_files_the_schedule_has_two_more_jobs(self):
        """The merged tree, tried on a copy of the scheduler next to two empty job files: the old jobs, then the two."""
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(os.path.join(ROOT, "run_sched.py"), os.path.join(tmp, "run_sched.py"))
            code = "import run_sched; print(len(run_sched.JOBS), [j[0] for j in run_sched.JOBS][%d:])" % N_OLD
            env = {k: v for k, v in os.environ.items() if k != "DATA_DIR"}
            r = subprocess.run([sys.executable, "-c", code], cwd=tmp, capture_output=True, text=True, env=env)
            self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, f"{N_OLD} []", ""))
            touch(tmp, DUBINA_FILE)
            touch(tmp, POPIS_FILE)
            r = subprocess.run([sys.executable, "-c", code], cwd=tmp, capture_output=True, text=True, env=env)
            self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, f"{N_OLD + 2} ['dubina', 'popis']", ""))

    def test_12_the_scheduler_imports_cleanly(self):
        r = subprocess.run([sys.executable, "-c", "import run_sched"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")                                               # no "val2:" line, no warning
        self.assertEqual(r.stdout, "")

    def test_13_an_error_in_the_new_entries_leaves_the_old_jobs_as_they_were(self):
        code = ("import os\n"
                "real = os.path.exists\n"
                "def exists(p):\n"
                "    if str(p).endswith(('dubina.py', 'popis.py')):\n"
                "        raise OSError('proba')\n"
                "    return real(p)\n"
                "os.path.exists = exists\n"
                "import run_sched\n"
                "print([j[0] for j in run_sched.JOBS])\n")
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), str(OLD))                                 # the old jobs, nothing lost
        self.assertEqual(r.stderr.strip(), "val2: OSError: proba")                   # one line says why


class Order(unittest.TestCase):
    def test_4_dubina_is_due_before_the_night_window_in_both_seasons(self):
        due = run_sched.local_due
        self.assertIsNone(due(0, None, utc(2026, 12, 15, 23, 39), minute=40))                    # 00:39 CET
        self.assertEqual(due(0, None, utc(2026, 12, 15, 23, 40), minute=40), "2026-12-16")       # 00:40 CET
        self.assertIsNone(due(0, "2026-12-16", utc(2026, 12, 16, 9, 0), minute=40))              # done for today
        self.assertIsNone(due(0, None, utc(2027, 6, 15, 22, 39), minute=40))                     # 00:39 CEST
        self.assertEqual(due(0, None, utc(2027, 6, 15, 22, 40), minute=40), "2027-06-16")        # 00:40 CEST
        with mock.patch.object(heavy, "NIGHT", "1-6"):
            winter = (utc(2026, 12, 15, 23, 40), utc(2026, 12, 16, 0, 0), utc(2026, 12, 16, 4, 59),
                      utc(2026, 12, 16, 5, 0))
            summer = (utc(2027, 6, 15, 22, 40), utc(2027, 6, 15, 23, 0), utc(2027, 6, 16, 3, 59),
                      utc(2027, 6, 16, 4, 0))
            for at_0040, at_0100, at_0559, at_0600 in (winter, summer):
                self.assertFalse(heavy.night_now(at_0040))       # dubina runs outside the window (light, a second)
                self.assertTrue(heavy.night_now(at_0100))        # the first popis start can only come after it
                self.assertTrue(heavy.night_now(at_0559))
                self.assertFalse(heavy.night_now(at_0600))       # and none after 06:00


class DubinaLoop(unittest.TestCase):
    """The dubina entry through daily_local with its own arguments (the clock fixed, nothing sleeps)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._state = run_sched.STATE
        run_sched.STATE = os.path.join(self.tmp.name, "sched_state.json")

    def tearDown(self):
        run_sched.STATE = self._state
        self.tmp.cleanup()

    def loop(self, now, codes, checks):
        runs, sleeps, asked = [], [], []
        real = run_sched.local_due

        def run(name, args, light=False):
            runs.append((name, list(args), light))
            return codes[min(len(runs), len(codes)) - 1]

        def sleep(s):
            sleeps.append(s)
            if len(sleeps) >= checks:
                raise KeyboardInterrupt

        def due(hour, last, now_=None, tz=run_sched.WEB_TZ, minute=0):
            asked.append((hour, minute))
            return real(hour, last, now, tz, minute)

        args = run_sched.VAL2[0][2]
        with mock.patch.object(run_sched, "run", side_effect=run), mock.patch("builtins.print") as pr, \
                mock.patch.object(run_sched.time, "sleep", side_effect=sleep), \
                mock.patch.object(run_sched, "local_due", side_effect=due):
            with self.assertRaises(KeyboardInterrupt):
                run_sched.daily_local("dubina", *args)
        self.assertEqual(set(asked), {(0, 40)})
        return runs, sleeps, [c.args[0] for c in pr.call_args_list]

    def test_not_before_0040_then_once_a_day(self):
        delay = run_sched.LIGHT_START_DELAY_S
        runs, sleeps, _ = self.loop(utc(2026, 12, 15, 23, 39), [0], 2)                # 00:39 Zagreb
        self.assertEqual((runs, sleeps), ([], [delay, 300]))
        self.assertIsNone(run_sched._last_day("dubina"))
        runs, sleeps, _ = self.loop(utc(2026, 12, 15, 23, 40), [0], 4)                # 00:40 Zagreb
        self.assertEqual(runs, [("dubina", ["kvaliteta/dubina.py", "prolaz"], True)])   # once, light (no heavy lane)
        self.assertEqual(sleeps, [delay, 300, 300, 300])
        self.assertEqual(run_sched._last_day("dubina"), "2026-12-16")
        runs, _, _ = self.loop(utc(2026, 12, 16, 12, 0), [0], 3)                      # a restart by day: not again
        self.assertEqual(runs, [])

    def test_a_failed_pass_is_retried_twice_then_left_for_tomorrow(self):
        runs, sleeps, lines = self.loop(utc(2026, 12, 15, 23, 40), [1], 6)
        self.assertEqual(len(runs), run_sched.LOCAL_TRIES)
        self.assertEqual(sleeps.count(run_sched.LOCAL_RETRY_S), run_sched.LOCAL_TRIES - 1)
        self.assertEqual(run_sched._last_day("dubina"), "2026-12-16")
        self.assertEqual(lines, [f"dubina: {run_sched.LOCAL_TRIES} neuspjela pokušaja, sljedeći put sutra"])
        with open(run_sched.STATE, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"dubina": "2026-12-16"})                  # one more key, nothing else


class PopisLoop(unittest.TestCase):
    def loop(self, night):
        runs, sleeps = [], []

        def run(name, args, light=False):
            runs.append((name, list(args), light))
            return 0

        def sleep(s):
            sleeps.append(s)
            if len(sleeps) >= 2:
                raise KeyboardInterrupt

        args = run_sched.VAL2[1][2]
        with mock.patch.object(run_sched, "run", side_effect=run), \
                mock.patch.object(run_sched, "night_ok", return_value=night) as nk, \
                mock.patch.object(run_sched.time, "sleep", side_effect=sleep):
            with self.assertRaises(KeyboardInterrupt):
                run_sched.every("popis", *args)
        nk.assert_called_with(True)                                                  # the entry is a night job
        return runs, sleeps

    def test_5_nothing_outside_the_night_and_hourly_inside_it(self):
        delay = run_sched.LIGHT_START_DELAY_S
        self.assertEqual(self.loop(False), ([], [delay, 300]))                       # by day: no start, a look in 5 min
        runs, sleeps = self.loop(True)
        self.assertEqual(runs, [("popis", POPIS_ARGS, True)])                        # one start, light
        self.assertEqual(sleeps, [delay, 3600.0])                                    # the next one an hour later

    def night(self, start, hours=12, lasts_s=0.0, restart=None):
        """The real loop with the real night check on a fake clock that only sleeps move: the Zagreb times of the
        starts between `start` (UTC, the scheduler's start) and `hours` later. `restart`: a UTC time at which the
        scheduler is started again (a deploy or a crash inside the window)."""
        z = ZoneInfo(heavy.NIGHT_TZ)
        starts = []
        real = heavy.night_now

        class Stop(Exception):
            pass

        def one(begin, end):
            clock = [begin]

            def sleep(s):
                clock[0] += dt.timedelta(seconds=s)
                if clock[0] >= end:
                    raise Stop

            def run(name, args, light=False):
                starts.append(clock[0].astimezone(z).strftime("%H:%M%z"))
                clock[0] += dt.timedelta(seconds=lasts_s)
                return 0

            with mock.patch.object(run_sched, "run", side_effect=run), \
                    mock.patch.object(run_sched.time, "sleep", side_effect=sleep), \
                    mock.patch.object(heavy, "NIGHT", "1-6"), \
                    mock.patch.object(heavy, "night_now", side_effect=lambda now=None: real(clock[0])):
                with self.assertRaises(Stop):
                    run_sched.every("popis", *run_sched.VAL2[1][2])

        end = start + dt.timedelta(hours=hours)
        if restart is None:
            one(start, end)
        else:
            one(start, restart)
            one(restart, end)
        return starts

    def test_5b_starts_of_a_night_on_a_fake_clock(self):
        """21.12. (review): the scheduler itself does not cap the starts of a night. A normal night has 5, the night
        the clocks go back 6, every restart inside the window adds one; the job's own caps bound the spend."""
        self.assertEqual(run_sched.VAL2[1][2][1], 60.0)
        winter = self.night(utc(2026, 12, 21, 20, 0))                                # 21:00 Zagreb
        self.assertEqual(winter, ["01:03+0100", "02:03+0100", "03:03+0100", "04:03+0100", "05:03+0100"])
        summer = self.night(utc(2027, 7, 1, 20, 0))                                  # 22:00 Zagreb
        self.assertEqual(summer, ["01:03+0200", "02:03+0200", "03:03+0200", "04:03+0200", "05:03+0200"])
        back = self.night(utc(2027, 10, 30, 20, 0))                                  # 31.10.2027: 02:00-03:00 twice
        self.assertEqual(back, ["01:03+0200", "02:03+0200", "02:03+0100", "03:03+0100", "04:03+0100", "05:03+0100"])
        forward = self.night(utc(2027, 3, 27, 20, 0))                                # 28.3.2027: no 02:00-03:00
        self.assertEqual(forward, ["01:03+0100", "03:03+0200", "04:03+0200", "05:03+0200"])
        for starts in (winter, summer, back, forward):
            self.assertTrue(all("01:00" <= s[:5] < "06:00" for s in starts), starts)   # none before 01, none from 06

    def test_5b_the_edges_of_the_window(self):
        self.assertEqual(self.night(utc(2026, 12, 21, 23, 57), 8),                   # the first look at 01:00:00
                         ["01:00+0100", "02:00+0100", "03:00+0100", "04:00+0100", "05:00+0100"])
        last = utc(2026, 12, 22, 4, 56) + dt.timedelta(seconds=59)                   # the first look at 05:59:59
        self.assertEqual(self.night(last, 4), ["05:59+0100"])
        self.assertEqual(self.night(utc(2026, 12, 22, 4, 57), 4), [])                # the first look at 06:00:00
        self.assertEqual(self.night(utc(2026, 12, 21, 20, 0), lasts_s=3000),         # a run of 50 minutes
                         ["01:03+0100", "02:53+0100", "04:43+0100"])

    def test_5b_a_restart_inside_the_window_adds_one_start(self):
        """`every` keeps no state (brief 15.1): a scheduler started again at 03:10 starts the count at 03:13 whatever
        ran at 03:03. Bounded by the job's caps, not by the schedule."""
        starts = self.night(utc(2026, 12, 21, 20, 0), restart=utc(2026, 12, 22, 2, 10))
        self.assertEqual(starts, ["01:03+0100", "02:03+0100", "03:03+0100", "03:13+0100", "04:13+0100", "05:13+0100"])

    def test_5c_the_real_night_check_reads_the_zagreb_window(self):
        with mock.patch.object(heavy, "NIGHT", "1-6"):
            with mock.patch.object(heavy, "night_now", wraps=heavy.night_now) as nn:
                self.assertEqual(run_sched.night_ok(True), heavy.night_now())
                self.assertTrue(nn.called)


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = os.path.join(self.tmp.name, "config.json")
        self.missing = os.path.join(self.tmp.name, "nema", "config.json")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, value):
        """value: a Python object written as JSON, or raw text when given as bytes."""
        with open(self.cfg, "wb") as f:
            f.write(value if isinstance(value, bytes) else json.dumps(value).encode("utf-8"))
        return self.cfg

    def test_6_only_a_json_true_turns_the_count_on(self):
        cmd = popis_cmd()
        self.assertTrue(run_sched.popis_off(cmd, path=self.write({"popis": {"ukljuceno": False}})))
        on = {"popis": {"ukljuceno": True, "objavi": False}}
        self.assertFalse(run_sched.popis_off(cmd, path=self.write(on)))
        # 21.12. (review): the job also has work with the count off and publication on (holderi/popis.py copies the
        # finished counts of its ledger to the page table, no network), so that state starts the process too
        for cfg in ({"popis": {"objavi": True}}, {"popis": {"ukljuceno": False, "objavi": True}},
                    {"popis": {"ukljuceno": True, "objavi": True}}, {"popis": {"ukljuceno": 1, "objavi": True}}):
            self.assertIs(run_sched.popis_off(cmd, path=self.write(cfg)), False, cfg)
        for cfg in ({}, {"every_s": 600}, {"popis": {}}, {"popis": {"objavi": False}},       # the key is missing
                    {"popis": {"ukljuceno": False, "objavi": False}}, {"popis": {"objavi": 1}},
                    {"popis": {"objavi": "da"}}, {"popis": {"objavi": "true"}}, {"popis": {"objavi": None}},
                    {"objavi": True}, {"popis": {"ukljuceno": 1}}, {"popis": {"ukljuceno": "da"}},
                    {"popis": {"ukljuceno": "true"}},
                    {"popis": {"ukljuceno": None}}, {"popis": None}, {"popis": []}, {"popis": "x"}, {"popis": 5},
                    {"popis": True}, [], [{"popis": {"ukljuceno": True}}], None, 5, "x"):
            self.assertIs(run_sched.popis_off(cmd, path=self.write(cfg)), True, cfg)         # off, and never raises
        self.assertTrue(run_sched.popis_off(["", "run_holderi.py", "popis"], path=self.write({})))   # a bare name
        with mock.patch.object(run_sched, "POPIS_CFG", self.write({"popis": {"ukljuceno": True}})):
            self.assertFalse(run_sched.popis_off(cmd))                               # the default path is POPIS_CFG
        with mock.patch.object(run_sched, "POPIS_CFG", self.write({"popis": {"ukljuceno": False}})):
            self.assertTrue(run_sched.popis_off(cmd))

    def test_6b_a_file_that_cannot_be_read_raises(self):
        cmd = popis_cmd()
        with self.assertRaises(OSError):
            run_sched.popis_off(cmd, path=self.missing)
        with self.assertRaises(ValueError):
            run_sched.popis_off(cmd, path=self.write(b'{"popis": {"ukljuceno": tr'))
        with self.assertRaises(ValueError):
            run_sched.popis_off(cmd, path=self.write(b""))

    def test_6c_other_commands_are_answered_before_the_file_is_opened(self):
        py, root = sys.executable, run_sched.ROOT
        def at(*words):
            return [py, os.path.join(root, words[0]), *words[1:]]

        others = (at("run_holderi.py", "pass"), at("run_holderi.py"), at("run_critic.py", "trades"),
                  at("run_market.py", "collect"), at("kvaliteta/dubina.py", "prolaz"), at("popis.py", "popis"),
                  [py, "popis"], [py], [])
        with mock.patch.object(run_sched, "POPIS_CFG", self.missing), \
                mock.patch("builtins.open", side_effect=AssertionError("the gate opened a file")):
            for cmd in others:
                self.assertIs(run_sched.popis_off(cmd), False, cmd)
            for job in run_sched.JOBS[:N_OLD]:                      # none of the old jobs ever reaches the file
                args = job[2][0]
                self.assertIs(run_sched.popis_off(at(*args)), False, job[0])

    def test_the_gate_reads_the_file_the_job_reads(self):
        self.assertEqual(run_sched.POPIS_CFG, os.path.join(ROOT, "holderi", "config.json"))
        with open(run_sched.POPIS_CFG, encoding="utf-8") as f:
            self.assertIsInstance(json.load(f), dict)            # there and parses (its values are not ours)


class RunGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = os.path.join(self.tmp.name, "config.json")

    def tearDown(self):
        self.tmp.cleanup()

    def spawned(self, args, cfg, light=True, rc=0):
        """(exit code run() gave, light starts, heavy starts, the light command) with the count's config at `cfg`."""
        with mock.patch("subprocess.run") as sr, mock.patch("ops.heavy.run") as hr, \
                mock.patch.object(run_sched, "POPIS_CFG", cfg), \
                mock.patch.dict(os.environ, {"FOKUS_MIDCAP_FORCE": "1"}):
            sr.return_value.returncode = rc
            hr.return_value.returncode = rc
            err = io.StringIO()
            with mock.patch.object(sys, "stderr", err):
                code = run_sched.run("popis", args, light=light)
        return code, sr.call_count, hr.call_count, (sr.call_args, err.getvalue())

    def write(self, text):
        with open(self.cfg, "w", encoding="utf-8") as f:
            f.write(text)
        return self.cfg

    def test_7_switch_off_no_process(self):
        for text in ('{"popis": {"ukljuceno": false}}', '{"every_s": 600}', '{"popis": {"ukljuceno": 1}}', '[]',
                     '{"popis": {"ukljuceno": false, "objavi": false}}', '{"popis": {"objavi": 1}}'):
            code, light, hvy, _ = self.spawned(POPIS_ARGS, self.write(text))
            self.assertEqual((code, light, hvy), (0, 0, 0), text)                    # nothing starts

    def test_7_switch_on_one_light_process(self):
        code, light, hvy, (call, err) = self.spawned(POPIS_ARGS, self.write('{"popis": {"ukljuceno": true}}'))
        self.assertEqual((code, light, hvy), (0, 1, 0))                              # no heavy lane
        self.assertEqual(call.args[0], popis_cmd())
        self.assertEqual(call.kwargs, {"cwd": run_sched.ROOT})
        self.assertEqual(err, "")
        code, light, hvy, (_, err) = self.spawned(POPIS_ARGS, self.cfg, rc=3)        # a failed run says so, as any job
        self.assertEqual((code, light, hvy), (3, 1, 0))
        self.assertEqual(err, "popis: izlaz 3\n")

    def test_7_publication_alone_starts_the_process(self):
        """21.12. (review): count off, publication on: the job publishes what its ledger holds (no Helius call), so
        the scheduler must start it."""
        cfg = self.write('{"popis": {"ukljuceno": false, "objavi": true}}')
        code, light, hvy, (call, err) = self.spawned(POPIS_ARGS, cfg)
        self.assertEqual((code, light, hvy), (0, 1, 0))
        self.assertEqual(call.args[0], popis_cmd())
        self.assertEqual(err, "")

    def test_7_unreadable_config_starts_the_process_as_before(self):
        missing = os.path.join(self.tmp.name, "nema", "config.json")
        self.assertEqual(self.spawned(POPIS_ARGS, missing)[:3], (0, 1, 0))           # the job's own check decides
        self.assertEqual(self.spawned(POPIS_ARGS, self.write('{"popis": '))[:3], (0, 1, 0))
        with mock.patch.object(run_sched, "popis_off", side_effect=RuntimeError("proba")):
            self.assertEqual(self.spawned(POPIS_ARGS, self.cfg)[:3], (0, 1, 0))      # whatever the gate does

    def test_7_other_jobs_are_not_touched(self):
        missing = os.path.join(self.tmp.name, "nema", "config.json")
        off = self.write('{"popis": {"ukljuceno": false}}')
        for cfg in (missing, off):
            self.assertEqual(self.spawned(["run_holderi.py", "pass"], cfg)[:3], (0, 1, 0))
            self.assertEqual(self.spawned(["run_market.py", "collect"], cfg)[:3], (0, 1, 0))
            self.assertEqual(self.spawned(["kvaliteta/dubina.py", "prolaz"], cfg)[:3], (0, 1, 0))
            self.assertEqual(self.spawned(["run_osobe.py", "noc"], cfg, light=False)[:3], (0, 0, 1))   # heavy

    def test_8_the_other_gates_leave_both_commands_alone(self):
        from ops import drustveni, fokus
        with mock.patch.dict(os.environ, {"FOKUS_MIDCAP_FORCE": "1"}):
            for cmd in (dubina_cmd(), popis_cmd()):
                self.assertFalse(fokus.skip_cmd(cmd), cmd)                           # not a microcap job
                self.assertIsNone(fokus.off_key(cmd), cmd)
                self.assertFalse(drustveni.skip_cmd(cmd), cmd)                       # not a social job
                self.assertIsNone(drustveni.job_of(cmd), cmd)
                self.assertFalse(run_sched.kriticar_off(cmd), cmd)                   # not a critic job


class Registry(unittest.TestCase):
    def test_9_both_commands_are_on_the_process_list(self):
        name, rank, why = cpuguard.classify(["python3", "kvaliteta/dubina.py", "prolaz"])
        self.assertEqual((name, rank), ("dubina", cpuguard.JOBS))                    # may be paused, like raspon
        self.assertNotEqual(why, cpuguard.OTHER_WHY)
        self.assertEqual(cpuguard.classify(dubina_cmd())[0], "dubina")               # the path the scheduler uses
        self.assertEqual(cpuguard.classify(["python3", "kvaliteta/dubina.py", "status"])[0], "dubina")
        name, rank, why = cpuguard.classify(["python3", "run_holderi.py", "popis"])
        self.assertEqual((name, rank), ("holderi", cpuguard.JOBS))
        self.assertNotEqual(why, cpuguard.OTHER_WHY)
        self.assertEqual(cpuguard.classify(popis_cmd())[0], "holderi")
        # the rows above it keep their answers
        self.assertEqual(cpuguard.classify(["python3", "raspon/posao.py", "prolaz"])[0], "raspon")
        self.assertEqual(cpuguard.classify(["python3", "run_sched.py"])[:2], ("sched", cpuguard.PROTECTED))
        self.assertEqual(len([p for p in cpuguard.PROCESSES if p[0] == "dubina"]), 1)

    def test_10_a_job_script_in_a_folder_has_no_neighbour_named_like_the_standard_library(self):
        """python3 folder/script.py puts the folder first on sys.path: a neighbour called signal.py or json.py would be
        imported instead of the standard module. holderi/ has signal.py, so popis is started through run_holderi.py."""
        scripts = [j[2][0][0] for j in run_sched.JOBS] + [e[2][0][0] for e in run_sched.VAL2]
        folders = sorted({os.path.dirname(s) for s in scripts if "/" in s})
        self.assertIn("kvaliteta", folders)
        self.assertNotIn("holderi", folders)
        checked = 0
        for folder in folders:
            path = os.path.join(ROOT, folder)
            if not os.path.isdir(path):
                continue
            checked += 1
            bad = sorted(f for f in os.listdir(path) if f.endswith(".py") and f[:-3] in sys.stdlib_module_names)
            self.assertEqual(bad, [], folder)
        self.assertGreaterEqual(checked, 3)
        self.assertIn("signal", sys.stdlib_module_names)          # the check itself can see the case it is for
        self.assertTrue(os.path.exists(os.path.join(ROOT, "holderi", "signal.py")))


def _read(rel):
    with open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


class Contract(unittest.TestCase):
    """Test 11: what the two entries need from the job files of the other lanes. The files are read as text, never
    imported or run. Each test is skipped while its file is not in the tree."""

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, *POPIS_FILE.split("/"))), "holderi/popis.py not in tree")
    def test_11a_the_holder_count_and_the_gate_read_the_same_switch(self):
        cfg = json.loads(_read("holderi/config.json"))
        self.assertIsInstance(cfg.get("popis"), dict)
        self.assertIsInstance(cfg["popis"].get("ukljuceno"), bool)       # a JSON true or false; which is the owner's
        self.assertIsInstance(cfg["popis"].get("objavi"), bool)          # the second switch the gate reads (21.12.)
        self.assertIn("ukljuceno", _read(POPIS_FILE))
        self.assertIn("objavi", _read(POPIS_FILE))
        self.assertIn('"popis"', _read("run_holderi.py"))                # the runner knows the word the entry passes
        self.assertEqual([j[0] for j in run_sched.JOBS if j[2][0] == POPIS_ARGS], ["popis"])

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, *DUBINA_FILE.split("/"))), "kvaliteta/dubina.py not in tree")
    def test_11b_the_deep_set_job_knows_its_word(self):
        self.assertIn('"prolaz"', _read(DUBINA_FILE))
        self.assertEqual([j[0] for j in run_sched.JOBS if j[2][0] == ["kvaliteta/dubina.py", "prolaz"]], ["dubina"])


if __name__ == "__main__":
    unittest.main()
