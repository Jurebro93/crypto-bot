"""8.12. (revizija 7.12., paket "poslovi", stavke 4 i 5), offline:

  - start.sh no longer starts the 22 loops of the retired microcap / Autopilot jobs (all of them OFF jobs of the
    owner's focus switch since 15.11.: about 5,400 processes a day that started and ended at once); every other
    command of the start list is still there and the file is valid bash;
  - run_sched no longer schedules their nine jobs; the safety rollback of the exit rules stays;
  - the OpenAI critic: its four scheduled jobs start a process only while the owner's switch is on (457 starts a day
    that only answered "isključen"), and the watcher process runs only while it is on. The switch is not changed;
  - the night calendar loop and the SimianX loop are behind their own switches, off by default;
  - the BNB loop no longer sits inside the INSAJDERI_INCR switch (INSAJDERI_INCR=0 stopped BNB too).

The blocks of start.sh are run by bash itself with python3 / sleep / nice replaced by shell functions that only
write down what would have started.

    python3 -m unittest tests.test_poslovi_raspored_offline
"""
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402

REMOVED = ['-m kol.groupdisc incr', '-m kol.groupdisc night', '-m kol.precall incr', '-m kol.precall night',
           '-m kol.preshill incr', '-m kol.preshill night', '-m kol.zadnjih5 night', '-m kol.zadnjih5 once',
           '-m wallets.solfill', 'run_events.py night', 'run_hype.py learn', 'run_izlazi.py night',
           'run_konsenzus.py night', 'run_konsenzus.py once', 'run_momentum.py backtest', 'run_momentum.py once',
           'run_oscilator.py night', 'run_oscilator.py once', 'run_proposals.py night', 'run_proposals.py once',
           'run_range.py backtest', 'run_range.py once', 'run_scan.py once', 'run_topics.py once', 'run_watch.py run']
# every other command the start list had on the base commit 316c708 (script + first word after it)
KEPT = ['-m bondmodel.posao run', '-m hype.apify', '-m live.pumpmjerenje tick', '-m ops.cpuguard', '-m ops.diskreport',
        '-m ops.drustveni', '-m ops.fokus', '-m ops.health', '-m ops.retencija', '-m ops.uptime',
        '-m pumptokeni.posao tick', '-m research.hope', '-m research.hope_report', '-m rugfilter.archive',
        '-m usage.xbudzet', 'deploy_wait.py', 'run_arhiva.py', 'run_bnb.py pass', 'run_calendar.py',
        'run_critic.py loop', 'run_dex.py scan', 'run_dugo.py once', 'run_fast.py loop', 'run_holderi.py pass',
        'run_insajderi.py incr', 'run_insajderi.py night', 'run_insajderi.py once', 'run_kol.py backfill',
        'run_kol.py loop', 'run_kol.py minute-loop', 'run_live.py loop', 'run_longtail.py jobs', 'run_makroinf.py krug',
        'run_makroinf.py noc', 'run_paper.py run', 'run_sched.py', 'run_simianx.py once',
        'run_top.py once', 'run_trade.py follow', 'run_ui.py', 'run_veliki.py candles',
        'run_veliki.py list', 'run_veliki.py midcap', 'run_veliki.py moc', 'run_veliki.py nauceno',
        'run_veliki.py night', 'run_veliki.py once', 'run_veliki.py replay', 'run_vijece.py tick',
        'run_wallets.py copy', 'run_wallets.py dokazani', 'run_wallets.py harvest', 'run_wallets.py kopija',
        'run_wallets.py kopirljivost', 'run_wallets.py osvjezi', 'run_wallets.py povijest', 'run_wallets.py rang',
        'run_wallets.py score', 'run_zonewatch.py loop']
RETIRED_JOBS = ("learn", "learn6", "exits", "shadow", "masovno", "postai", "corr", "tokenstatus", "kolfill")
# 8.12. (integration): raspon (raspon/posao.py prolaz, hourly, light) joins the schedule after trziste
# 8.12. (prijedlog 10, korak 2): zapis (zapis/pisi.py prolaz, every 10 min, light) right before raspon
STILL_JOBS = ["exits_rb", "market", "usage", "makrosit", "makrosit_ws", "makrosit_racuni", "makrosit_usporedba", "makrosit_tok", "trziste", "zapis", "raspon", "web", "events",
              "evreport", "trosak", "kriticar", "kriticar_dan", "kriticar_dubinski", "kriticar_trziste", "tocnost",
              "tokenstranice", "osobe", "hkanaliza",   # 9.12. (HK-ANALIZA): the hackathon analysis, light
              "helius",   # 10.12. (Helius plan): first buyers and the first 30 minutes, night only, light
              "nalazi",   # 15.12. (research/nalazi.py): the owner's findings summary, read-only, light
              "bubblemaps"]   # 16.12. (research/bubblemaps.py): the Bubblemaps KOL list, one X read, then read-only

# what replaces the real programs while a block of start.sh runs: python3 writes its arguments down and ends the
# background loop it was called from; "python3 -c" (a switch read) answers with $SWITCH_RC; the third sleep of a loop ends it
STUBS = r'''
LOG="$1"; n=0
sleep() { n=$((n+1)); if [ "$n" -ge 3 ]; then exit 0; fi; return 0; }
nice() { shift 2; "$@"; }
low() { "$@"; }
python3() { if [ "$1" = "-c" ]; then echo "SWITCH" >>"$LOG"; return "${SWITCH_RC:-1}"; fi; echo "$*" >>"$LOG"; exit 0; }
'''


def start_sh():
    with open(os.path.join(ROOT, "start.sh"), encoding="utf-8") as f:
        return f.read()


def commands(sh):
    code = "\n".join(ln for ln in sh.splitlines() if not ln.strip().startswith("#"))
    pat = r"python3 (?:-m ops\.heavy(?: --\w+)* )?((?:-m [\w.]+|[\w/]+\.py)(?: [a-z][\w-]*)?)"
    return sorted(set(re.findall(pat, code)))


def block(sh, first, last):
    """The lines of start.sh from the one that contains `first` to the one that contains `last`, plus a closing "fi"
    line when one follows directly (comments skipped)."""
    L = sh.splitlines()
    a = next(i for i, ln in enumerate(L) if first in ln and not ln.lstrip().startswith("#"))
    b = next(i for i in range(a, len(L)) if last in L[i] and not L[i].lstrip().startswith("#"))
    out = L[a:b + 1]
    nxt = next((ln for ln in L[b + 1:] if ln.strip() and not ln.lstrip().startswith("#")), "")
    if nxt.strip() == "fi":
        out.append("fi")
    return "\n".join(out)


def started(snippet, **env):
    """What the block would have started (the python3 command lines), run by bash with the stubs."""
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log")
        script = os.path.join(d, "s.sh")
        with open(script, "w", encoding="utf-8") as f:
            f.write(STUBS + "\n" + snippet + "\nwait\n")
        e = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG")}
        e.update(env)
        subprocess.run(["bash", script, log], env=e, check=True, timeout=30, cwd=d)
        if not os.path.exists(log):
            return []
        with open(log, encoding="utf-8") as f:
            return [ln.strip() for ln in f if ln.strip()]


class StartList(unittest.TestCase):
    def setUp(self):
        self.sh = start_sh()

    def test_valid_bash(self):
        subprocess.run(["bash", "-n", os.path.join(ROOT, "start.sh")], check=True)

    def test_retired_loops_are_gone_and_everything_else_still_starts(self):
        got = commands(self.sh)
        self.assertEqual([c for c in REMOVED if c in got], [])
        self.assertEqual([c for c in KEPT if c not in got], [])
        # 26.12. (vlasnik: Telegram kanali "kompletno maknuti"): the follower count is off for good, whatever the switch
        self.assertFalse([c for c in got if "run_tg.py" in c])
        # the only new command: one look at a small local file at start, no loop (the Claude breaker, stavka 7)
        self.assertEqual(sorted(set(got) - set(KEPT)), ["-m ops.anthropic_api start"])
        self.assertRegex(self.sh, r"(?m)^python3 -m ops\.anthropic_api start \|\| true$")
        self.assertEqual((len(REMOVED), len(KEPT)), (25, 59))    # 22 loops (3 of them with two commands) + the rest; 26.12.: without the morning report

    def test_removed_commands_are_all_off_jobs_of_the_focus_switch(self):
        from ops import fokus
        with mock.patch.dict(os.environ, {"FOKUS_MIDCAP_FORCE": "1"}):
            for c in REMOVED:
                self.assertTrue(fokus.skip_cmd(["python3"] + c.split()), c)
            for c in ("run_zonewatch.py loop", "run_fast.py loop", "run_paper.py run", "run_veliki.py midcap",
                      "run_live.py loop", "run_bnb.py pass"):
                self.assertIsNone(fokus.skip_cmd(["python3"] + c.split()), c)

    def test_supervised_processes_stay(self):
        for name in ("ui", "trade", "cpuguard", "uptime", "zonewatch", "fast", "kol", "minute", "sched",
                     "longtail", "paper", "live"):
            self.assertRegex(self.sh, rf"(?m)^[^#\n]*keep {name} python3 ", name)

    def test_bnb_loop_is_outside_the_insajderi_switch(self):
        snip = block(self.sh, 'if [ "${INSAJDERI_INCR:-1}" = "1" ]; then', "run_bnb.py pass")
        off = started(snip, INSAJDERI_INCR="0", BNB_ON="1")
        self.assertEqual(off, ["run_bnb.py pass"])                 # before: nothing started
        both = started(snip, BNB_ON="1")
        self.assertEqual(sorted(both), ["-m ops.heavy run_insajderi.py incr", "run_bnb.py pass"])
        self.assertEqual(started(snip, INSAJDERI_INCR="0", BNB_ON="0"), [])   # BNB's own switch still decides

    def test_calendar_loop_is_off_unless_its_switch_is_on(self):
        snip = block(self.sh, 'if [ "${KALENDAR_ON:-0}" = "1" ]; then', ") &")
        self.assertTrue(snip.rstrip().endswith("fi"), snip)
        self.assertEqual(started(snip), [])                        # before: the calendar started every night
        self.assertEqual(started(snip, KALENDAR_ON="1"), ["-m ops.heavy --night run_calendar.py --days 14 --top 40"])

    def test_simianx_loop_is_off_unless_its_switch_is_on(self):
        snip = block(self.sh, "run_simianx.py once", "run_simianx.py once")
        self.assertIn('if [ "${SIMIANX_ON:-0}" = "1" ]; then', snip)
        self.assertEqual(started(snip), [])
        self.assertEqual(started(snip, SIMIANX_ON="1"), ["run_simianx.py once"])

    def test_critic_watcher_runs_only_while_its_switch_is_on(self):
        snip = block(self.sh, "kriticar_on() {", "run_critic.py loop")
        self.assertIn('settings.flag("openai_kritika") == "live"', snip)
        off = started(snip, SWITCH_RC="1")
        self.assertNotIn("run_critic.py loop", off)
        self.assertIn("SWITCH", off)                               # it looked, and will look again
        on = started(snip, SWITCH_RC="0")
        self.assertIn("run_critic.py loop", on)
        self.assertNotIn("keep kriticar", self.sh)

    def test_history_night_loop_follows_its_switch(self):
        snip = block(self.sh, 'if [ "$POVIJEST_ON" = "1" ]; then', "povijest --kind night")
        self.assertEqual(started(snip, POVIJEST_ON="0"), [])
        self.assertEqual(started(snip, POVIJEST_ON="1"), ["-m ops.heavy --night run_wallets.py povijest --kind night"])


class Scheduler(unittest.TestCase):
    def test_nine_retired_jobs_are_not_scheduled_and_the_rest_is(self):
        names = [j[0] for j in run_sched.JOBS]
        self.assertEqual([n for n in RETIRED_JOBS if n in names], [])
        # 14.12. (val 2, raspored): the wave-2 jobs follow the old ones, each only when its code is in the tree
        self.assertEqual(names, STILL_JOBS + [j[0] for j in run_sched.val2_jobs()])
        self.assertEqual(sorted(run_sched.RETIRED), sorted(RETIRED_JOBS))
        from ops import fokus
        with mock.patch.dict(os.environ, {"FOKUS_MIDCAP_FORCE": "1"}):
            for name, args in run_sched.RETIRED.items():
                self.assertTrue(os.path.exists(os.path.join(ROOT, args[0])), name)      # the runners stay
                self.assertTrue(fokus.skip_cmd([sys.executable, os.path.join(ROOT, args[0]), *args[1:]]), name)
            self.assertIsNone(fokus.skip_cmd([sys.executable, os.path.join(ROOT, "run_exits.py"), "rollback"]))

    def test_exits_rollback_stays_night_only(self):
        job = {j[0]: j for j in run_sched.JOBS}["exits_rb"]
        self.assertEqual(job[2][0], ["run_exits.py", "rollback"])
        self.assertIs(job[2][-1], True)


class CriticSwitch(unittest.TestCase):
    def setUp(self):
        from trade import settings
        self.settings = settings
        self.tmp = tempfile.TemporaryDirectory()
        self._db = settings.DB
        settings.DB = os.path.join(self.tmp.name, "trade.db")
        settings._FLAG_CACHE.clear()
        self.cmd = [sys.executable, os.path.join(ROOT, "run_critic.py"), "trades"]

    def tearDown(self):
        self.settings.DB = self._db
        self.settings._FLAG_CACHE.clear()
        self.tmp.cleanup()

    def set(self, mode):
        con = self.settings.connect(self.settings.DB)
        con.execute("INSERT OR REPLACE INTO settings VALUES (?,?,?,?)", ("flag:openai_kritika", f'"{mode}"', 0, "test"))
        con.commit()
        con.close()
        self.settings._FLAG_CACHE.clear()

    def spawned(self, args, light=True):
        with mock.patch("subprocess.run") as sr, mock.patch("ops.heavy.run") as hr, \
                mock.patch.dict(os.environ, {"FOKUS_MIDCAP_FORCE": "1"}):
            sr.return_value.returncode = 0
            hr.return_value.returncode = 0
            code = run_sched.run("x", args, light=light)
        return code, sr.call_count + hr.call_count

    def test_off_no_process_on_process(self):
        self.set("off")
        self.assertTrue(run_sched.kriticar_off(self.cmd))
        for args in (["run_critic.py", "trades"], ["run_critic.py", "daily"], ["run_critic.py", "deep", "--auto"],
                     ["run_critic.py", "market"]):
            self.assertEqual(self.spawned(args), (0, 0), args)      # before: one process each time
        self.assertEqual(self.spawned(["run_market.py", "collect"]), (0, 1))   # another job is not touched
        self.set("live")
        self.assertFalse(run_sched.kriticar_off(self.cmd))
        self.assertEqual(self.spawned(["run_critic.py", "trades"]), (0, 1))    # back at the next scheduled time

    def test_default_is_on_and_unreadable_is_off(self):
        self.settings.connect(self.settings.DB).close()                        # a database without the flag: its default
        self.settings._FLAG_CACHE.clear()
        self.assertEqual(self.settings.FLAG_DEFAULTS.get("openai_kritika"), "live")   # the switch's default is unchanged
        self.assertFalse(run_sched.kriticar_off(self.cmd))
        self.settings.DB = os.path.join(self.tmp.name, "nema", "trade.db")
        self.settings._FLAG_CACHE.clear()
        self.assertTrue(run_sched.kriticar_off(self.cmd))                      # advice only: nothing starts
        self.assertFalse(run_sched.kriticar_off([sys.executable, os.path.join(ROOT, "run_usage.py"), "tick"]))

    def test_all_four_scheduled_critic_jobs_go_through_the_switch(self):
        critic = [j for j in run_sched.JOBS if j[2][0][0] == "run_critic.py"]
        self.assertEqual([j[0] for j in critic], ["kriticar", "kriticar_dan", "kriticar_dubinski", "kriticar_trziste"])
        self.set("off")
        for _name, _fn, args in critic:
            self.assertTrue(run_sched.kriticar_off([sys.executable, os.path.join(ROOT, args[0][0]), *args[0][1:]]))


if __name__ == "__main__":
    unittest.main()
