"""21.12. (val 2, back end, integration), offline: the scheduler against what the sibling packages really built.

  - the wave-2 entries are exactly dubina (kvaliteta/dubina.py prolaz, once a day at 00:40 Zagreb) and popis
    (run_holderi.py popis, every 60 min inside the night window), after the jobs that ran before; each command file
    is in the tree and knows the word it is started with;
  - the holder count as shipped starts no process, and the job itself reads the same two switches as the gate;
  - the packages without a scheduler job (the webhook's night step, the weekly X depth decision) run inside the
    existing KOL night round only and have no entry of their own; start.sh names none of the new jobs;
  - every switch of wave 2 that changes what an existing job reads ships off (only a JSON true turns it on);
  - the count's own text says the cadence the scheduler really uses.

Files are read as text or imported; nothing is run, no network, no file is written. The last class (21.12., the
failure drill) is the exception: it calls the rotation's useful() on empty paths and one insajderi night pass in a
temp folder, to pin that a failing wave-2 addition never becomes an error of the job it was added to.

    python3 -m unittest tests.test_val2_back_offline
"""
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402


def _read(rel):
    with open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


def _cfg(rel):
    return json.loads(_read(rel))


class Entries(unittest.TestCase):
    def test_the_two_entries_are_the_jobs_the_packages_built(self):
        self.assertEqual(run_sched.val2_jobs()[:2], [
            ("dubina", run_sched.daily_local, (["kvaliteta/dubina.py", "prolaz"], 0, True, 40)),
            ("popis", run_sched.every, (["run_holderi.py", "popis"], 60.0, True, True)),
        ])
        new = run_sched.val2_jobs()
        self.assertEqual(run_sched.JOBS[-len(new):], new)                          # after the old jobs, nothing between
        # 21.12.: the entries of the five features follow (tests/test_znacajke_spoj_offline)
        self.assertEqual([n for n, *_ in run_sched.VAL2][:2], ["dubina", "popis"])
        for _name, _fn, args, need in run_sched.VAL2:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *args[0][0].split("/"))), args[0][0])
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *need.split("/"))), need)

    def test_each_command_file_knows_its_word(self):
        self.assertRegex(_read("kvaliteta/dubina.py"), r'add_parser\("prolaz"')
        runner = _read("run_holderi.py")
        self.assertRegex(runner, r'if cmd == "popis":\s*(#[^\n]*)?\n\s+from holderi import popis\n\s+return popis\.prolaz\(')
        self.assertNotIn('__name__ == "__main__"', _read("holderi/popis.py"))      # a module only, never run by its path

    def test_the_shipped_holder_count_is_on_and_published_and_both_sides_read_the_same_switches(self):
        p = _cfg("holderi/config.json")["popis"]
        self.assertIs(p["ukljuceno"], True)        # 21.12.: the owner turned the count on; publication stays off
        self.assertIs(p["objavi"], True)        # 22.12.: publication on (owner)
        self.assertFalse(run_sched.popis_off([sys.executable, os.path.join(ROOT, "run_holderi.py"), "popis"]))
        self.assertFalse(run_sched.popis_off([sys.executable, os.path.join(ROOT, "run_holderi.py"), "popis-stanje"]))
        from holderi import popis
        c = popis.config()
        self.assertEqual((c["ukljuceno"], c["objavi"]), (True, True))
        self.assertIn('if not cfg["ukljuceno"] and not cfg["objavi"]:', _read("holderi/popis.py"))

    def test_the_count_names_the_cadence_the_scheduler_uses(self):
        minutes = [a[1] for n, _f, a, _need in run_sched.VAL2 if n == "popis"][0]
        m = re.search(r"the scheduler calls it every (\d+) minutes in the night window", _read("holderi/popis.py"))
        self.assertIsNotNone(m)
        self.assertEqual(float(m.group(1)), minutes)

    def test_the_night_only_entry_is_the_only_one_that_can_spend_and_it_is_night_only(self):
        by = {n: a for n, _f, a, _need in run_sched.VAL2}
        self.assertEqual(by["popis"][2:], (True, True))                            # light, night window only
        self.assertEqual(by["dubina"][1:], (0, True, 40))                          # light, before the window opens
        src = _read("kvaliteta/dubina.py")
        for word in ("urllib", "requests", "http.client", "socket"):               # the day job makes no request
            self.assertNotRegex(src, r"^\s*(import|from)\s+%s\b" % re.escape(word), word)


class NoJobOfTheirOwn(unittest.TestCase):
    def test_the_webhook_step_and_the_x_decision_run_inside_the_kol_night_round(self):
        import run_kol
        self.assertIn("cmd_dubina_x", run_kol.NIGHT_STEPS)
        self.assertLess(run_kol.NIGHT_STEPS.index("cmd_dubina_x"), run_kol.NIGHT_STEPS.index("cmd_score"))
        for steps in (run_kol.DAY_STEPS, run_kol.WALLET_DAY_STEPS, run_kol.WALLET_NIGHT_STEPS):
            self.assertNotIn("cmd_dubina_x", steps)
        self.assertIn("cmd_rotacija", run_kol.NIGHT_STEPS)
        self.assertIn("cmd_rotacija", run_kol.WALLET_NIGHT_STEPS)
        for steps in (run_kol.DAY_STEPS, run_kol.WALLET_DAY_STEPS):
            self.assertNotIn("cmd_rotacija", steps)
        self.assertRegex(_read("kol/rotacija.py"), r"vezani\.noc\(con, cfg, now, p, log\)")
        self.assertIn('return {"status": "izvan_noci"}', _read("kol/vezani.py"))  # the step checks the night itself

    def test_no_scheduler_entry_and_no_start_line_for_them(self):
        flat = " ".join(" ".join(map(str, j[2][0])) for j in run_sched.JOBS)
        for word in ("vezani", "dubina_x", "dubina-x", "heliusnoc", "holderi/popis.py"):
            self.assertNotIn(word, flat, word)
        sh = _read("start.sh")
        for word in ("kvaliteta/dubina", "run_holderi.py popis", "dubina-x", "vezani"):
            self.assertNotIn(word, sh, word)


class ShippedOff(unittest.TestCase):
    """What an existing paid job reads changes only behind a switch that ships false (finding 0-R1)."""

    def test_the_reordering_and_seat_switches_ship_false(self):
        kol = _cfg("kol/config.json")
        self.assertIs(_cfg("insajderi/config.json")["helius_duboki_prvi"], False)
        self.assertIs(kol["dubina_x"]["moc_duboki_prvi"], False)
        self.assertIs(kol["chain"]["dubina"]["primijeni"], False)
        self.assertIs(kol["chain"]["dubina"]["kolicina"], False)
        self.assertIs(kol["xhook"]["samo_praceni"], False)
        self.assertIs(kol["discover"]["trazenje_novih"], True)                     # today's behaviour is "search on"
        self.assertEqual(kol["chain"]["max_wallets"], 450)
        self.assertEqual(kol["dubina_x"]["primijeni_od"], "2026-12-23")

    def test_the_code_defaults_agree_with_the_shipped_files(self):
        from kol import dubina_x, vezani
        from veliki import moc
        self.assertIs(vezani.DEFAULT["primijeni"], False)
        self.assertIs(vezani.DEFAULT["kolicina"], False)
        self.assertEqual(_cfg("kol/config.json")["chain"]["dubina"], vezani.DEFAULT)
        self.assertIs(dubina_x.DEFAULT["moc_duboki_prvi"], False)
        self.assertIs(moc.duboki_prvi(), False)
        self.assertIs(moc.duboki_prvi(os.path.join(ROOT, "nema", "takve.json")), False)


class ANewStepThatFailsIsNotAnErrorOfTheOldJob(unittest.TestCase):
    """21.12. (failure drill): kol/rotacija.night catches only SourceError around the returns, the weekly rotation
    and the transfer batch, and insajderi/run books its i2_runs row after the count for the log line. So neither
    addition may raise anything the old code did not raise."""

    def test_useful_is_as_before_when_the_ties_cannot_be_read_or_the_module_is_missing(self):
        from unittest import mock
        from kol import rotacija, vezani
        before = rotacija.useful({}, ["w1", "w2"], 0)
        self.assertEqual(before, {})
        for err in (RuntimeError("x"), ValueError("bad record"), KeyError("ts")):
            with mock.patch.object(vezani, "korisni", side_effect=err):
                self.assertEqual(rotacija.useful({}, ["w1", "w2"], 0), before)
        with mock.patch.dict(sys.modules, {"kol.vezani": None}):   # the file is not there / cannot be imported
            self.assertEqual(rotacija.useful({}, ["w1", "w2"], 0), before)
        # an unreadable source stays what it was: the rotation does not judge on a hole in the data
        with mock.patch.object(vezani, "korisni", side_effect=rotacija.SourceError("kol.db")):
            with self.assertRaises(rotacija.SourceError):
                rotacija.useful({}, ["w1"], 0)
        with mock.patch.object(vezani, "korisni", return_value={"w2": "trgovao tokenom dubokog skupa"}):
            self.assertEqual(rotacija.useful({}, ["w1", "w2"], 0), {"w2": "trgovao tokenom dubokog skupa"})

    def test_the_night_pass_books_its_run_when_the_waiting_count_fails(self):
        from unittest import mock
        from insajderi import run
        from tests import test_insajderi_noc_helius_offline as T

        class Noc(T.Base):
            def runTest(self):
                pass
        t = Noc()
        t.setUp()
        try:
            with mock.patch.object(run, "_ceka", side_effect=RuntimeError("drill")):
                t.go("night", helius_samo_noc=True)
            kind, _credits, detail = t.last_run()
            self.assertEqual(kind, "night")
            self.assertNotIn("ceka", detail)
            self.assertIn("pumpe_kr", detail)
            self.assertTrue(any(line.startswith("Helius po razredu") or "Helius po razredu" in line for line in t.lines))
            self.assertFalse(any("čeka:" in line for line in t.lines))
            t.go("night", helius_samo_noc=True)   # and unpatched the count is there as before
        finally:
            t.doCleanups()


if __name__ == "__main__":
    unittest.main()
