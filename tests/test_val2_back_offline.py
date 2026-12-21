"""21.12. (val 2, back end, integration), offline: the scheduler against what the sibling packages really built.

  - the wave-2 entries are exactly dubina (kvaliteta/dubina.py prolaz, once a day at 00:40 Zagreb) and popis
    (run_holderi.py popis, every 60 min inside the night window), after the jobs that ran before; each command file
    is in the tree and knows the word it is started with;
  - the holder count as shipped starts no process, and the job itself reads the same two switches as the gate;
  - the packages without a scheduler job (the webhook's night step, the weekly X depth decision) run inside the
    existing KOL night round only and have no entry of their own; start.sh names none of the new jobs;
  - every switch of wave 2 that changes what an existing job reads ships off (only a JSON true turns it on);
  - the count's own text says the cadence the scheduler really uses.

Files are read as text or imported; nothing is run, no network, no file is written.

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
        self.assertEqual(run_sched.val2_jobs(), [
            ("dubina", run_sched.daily_local, (["kvaliteta/dubina.py", "prolaz"], 0, True, 40)),
            ("popis", run_sched.every, (["run_holderi.py", "popis"], 60.0, True, True)),
        ])
        self.assertEqual(run_sched.JOBS[-2:], run_sched.val2_jobs())               # after the old jobs, nothing between
        self.assertEqual([n for n, *_ in run_sched.VAL2], ["dubina", "popis"])     # and no third entry
        for _name, _fn, args, need in run_sched.VAL2:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *args[0][0].split("/"))), args[0][0])
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *need.split("/"))), need)

    def test_each_command_file_knows_its_word(self):
        self.assertRegex(_read("kvaliteta/dubina.py"), r'add_parser\("prolaz"')
        runner = _read("run_holderi.py")
        self.assertRegex(runner, r'if cmd == "popis":\s*(#[^\n]*)?\n\s+from holderi import popis\n\s+return popis\.prolaz\(')
        self.assertNotIn('__name__ == "__main__"', _read("holderi/popis.py"))      # a module only, never run by its path

    def test_the_shipped_holder_count_starts_no_process_and_both_sides_read_the_same_switches(self):
        p = _cfg("holderi/config.json")["popis"]
        self.assertIs(p["ukljuceno"], False)
        self.assertIs(p["objavi"], False)
        self.assertTrue(run_sched.popis_off([sys.executable, os.path.join(ROOT, "run_holderi.py"), "popis"]))
        self.assertFalse(run_sched.popis_off([sys.executable, os.path.join(ROOT, "run_holderi.py"), "popis-stanje"]))
        from holderi import popis
        c = popis.config()
        self.assertEqual((c["ukljuceno"], c["objavi"]), (False, False))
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


if __name__ == "__main__":
    unittest.main()
