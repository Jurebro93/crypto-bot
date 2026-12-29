"""21.12. (značajke), offline: the five features merged together, as shipped.

  - the scheduler gets exactly three new entries after dubina and popis (paket, svjedodzba7, tjedno), each light, each
    only with its file in the tree (22.12.: cekanje follows them, tests/test_cekanje_offline); prijekupnje after it, every 6 h);
  - at shipped defaults every start ends with exit 0: by day nothing is read or written, by night paket writes nothing;
    a missing database is not an error;
  - every feature switch is off when nothing is set, and only the exact values turn one on;
  - the influencer calls one account's card counts are the ones the weekly text counts.

No network: the children run with a proxy that answers nobody. Temp folders only.

    python3 -m unittest tests.test_znacajke_spoj_offline
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402
import silom  # noqa: E402
from ops import cpuguard, drustveni, fokus  # noqa: E402

NEW = [("paket", (["run_paket.py", "gradi"], 1, True, 20), "run_paket.py"),
       ("svjedodzba7", (["kol/tjedan.py", "job"], 2, True, 30), "kol/tjedan.py"),
       ("tjedno", (["report/pregled.py", "job"], 4, True, 30), "report/pregled.py")]
SWITCHES = ("PAKET_GRADI", "PAKET_JAVNO", "PROVJERA_JAVNO", "SVJEDODZBA_JAVNO", "SVJEDODZBA_OZNAKA",
            "SVJEDODZBA_OZNAKA_BEZ", "SVJEDODZBA_7D_NOC", "UPOZORENJA")


def clean_env(**more):
    env = {k: v for k, v in os.environ.items() if k not in SWITCHES and not k.upper().endswith("_PROXY")}
    dead = "http://127.0.0.1:9"
    env.update(HTTP_PROXY=dead, HTTPS_PROXY=dead, http_proxy=dead, https_proxy=dead, PYTHONDONTWRITEBYTECODE="1")
    env.update(more)
    return env


class Schedule(unittest.TestCase):
    def test_exactly_three_new_entries_follow_the_wave_two_jobs(self):
        self.assertEqual([e[0] for e in run_sched.VAL2], ["dubina", "popis"] + [n for n, *_ in NEW]
                         + ["cekanje", "rotacija", "ocjena", "tkotrguje", "lanac", "objave", "prihodi", "projekti", "projekti_serija", "prognoza", "zapisnik", "ucenje", "top20", "likvidacije", "silom", "prijekupnje"])   # 25.12.: research/rotacija_kitova.py, kvaliteta/ocjena.py
        for (name, args, need), got in zip(NEW, run_sched.VAL2[2:]):
            self.assertEqual(got, (name, run_sched.daily_local, args, need))
            self.assertIs(got[2][2], True)                                 # light: never holds a heavy lane itself
        names, sila = [j[0] for j in run_sched.JOBS], ["silom"] * silom.radi()               # 29.12.: it works also while the owner has the preview of the new look (ui/ekran.json)
        self.assertEqual(names[-19 - len(sila):], ["dubina", "popis", "paket", "svjedodzba7", "tjedno", "cekanje", "rotacija",
                                                   "ocjena", "tkotrguje", "lanac", "objave", "projekti", "projekti_serija", "prognoza", "zapisnik", "ucenje", "top20", "likvidacije",
                                                   *sila, "prijekupnje"])                    # "prihodi" is switched off as shipped
        self.assertEqual(len(names), len(set(names)))

    def test_an_entry_needs_its_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_sched.val2_jobs(root=tmp), [])
            for name, _args, need in NEW:
                p = os.path.join(tmp, *need.split("/"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                open(p, "w").close()
            self.assertEqual([j[0] for j in run_sched.val2_jobs(root=tmp)], [n for n, *_ in NEW])

    def test_the_token_start_job_is_last_and_switched_on(self):
        self.assertEqual(run_sched.VAL2[-1], ("prijekupnje", run_sched.every,
                                              (["run_prijekupnje.py", "prolaz"], 360.0, True), "run_prijekupnje.py"))
        self.assertIn("\n  prijekupnje run_prijekupnje.py prolaz  every 6 h", run_sched.__doc__)
        self.assertNotIn("is not scheduled yet", run_sched.__doc__)
        with open(os.path.join(ROOT, "prijekupnje", "config.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"ukljuceno": True, "app": True, "plocica_prva": False})
        r, left = Starts.start(self, ["run_prijekupnje.py", "prolaz"], False)      # no database: ends well, writes none
        self.assertEqual((r.returncode, r.stderr, left), (0, "", []))
        r, left = Starts.start(self, ["run_prijekupnje.py", "prolaz"], True)
        self.assertEqual((r.returncode, left), (0, []))
        self.assertIn("noćni prozor", r.stdout)

    def test_no_gate_skips_them_and_the_process_list_knows_them(self):
        with mock.patch.dict(os.environ, {"FOKUS_MIDCAP_FORCE": "1"}):
            for name, args, _need in NEW:
                cmd = [sys.executable, os.path.join(ROOT, args[0][0]), *args[0][1:]]
                self.assertFalse(fokus.skip_cmd(cmd), name)
                self.assertFalse(drustveni.skip_cmd(cmd), name)
                got = cpuguard.classify(cmd)
                self.assertEqual(got[:2], (name, cpuguard.JOBS))
                self.assertNotEqual(got[2], cpuguard.OTHER_WHY)


class Starts(unittest.TestCase):
    """The commands exactly as the scheduler starts them, in an empty data folder."""

    def start(self, args, night):
        with tempfile.TemporaryDirectory() as tmp:
            kol = os.path.join(tmp, "kol", "kol.db")        # does not exist
            env = clean_env(DATA_DIR=tmp, KOL_DB=kol, LONGTAIL_DB=os.path.join(tmp, "survival.db"),
                            HEAVY_NIGHT="0-24" if night else "")
            r = subprocess.run([sys.executable, os.path.join(ROOT, args[0]), *args[1:]], cwd=ROOT, env=env,
                               capture_output=True, text=True, timeout=120)
            left = sorted(os.path.relpath(os.path.join(d, f), tmp) for d, _s, fs in os.walk(tmp) for f in fs)
        return r, left

    def test_the_data_set_starter_writes_nothing_while_its_switch_is_off(self):
        for night in (False, True):
            r, left = self.start(["run_paket.py", "gradi"], night)
            self.assertEqual((r.returncode, r.stdout, r.stderr, left), (0, "", "", []))

    def test_the_two_other_jobs_end_well_without_databases(self):
        for args in (["kol/tjedan.py", "job"], ["report/pregled.py", "job"]):
            r, left = self.start(args, False)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            self.assertFalse([f for f in left if f.startswith("svjedodzba")], left)


class Defaults(unittest.TestCase):
    def test_every_switch_is_off_when_nothing_is_set(self):
        import upozorenja
        from kol import tjedan
        from paket import gradnja
        from ui import paketstr, provjeraui, svjedodzba
        with mock.patch.dict(os.environ):
            for k in SWITCHES:
                os.environ.pop(k, None)
            self.assertEqual(upozorenja.nacin(), "off")
            self.assertFalse(upozorenja.smije("Jure"))
            self.assertFalse(gradnja.gradi_on())
            self.assertFalse(paketstr.javno_on())
            self.assertFalse(provjeraui.javno_on())
            self.assertFalse(provjeraui.prva())
            self.assertFalse(svjedodzba.oznaka())
            self.assertFalse(svjedodzba.javno("GGMCRYPTO"))
            self.assertEqual(tjedan.cap(), 0)                 # the night job: no rows, so no card in the app either
            for v in ("0", "true", "on", "da"):
                os.environ.update(PAKET_GRADI=v, PAKET_JAVNO=v, PROVJERA_JAVNO=v, UPOZORENJA=v)
                self.assertEqual((upozorenja.nacin(), gradnja.gradi_on(), paketstr.javno_on(), provjeraui.javno_on()),
                                 ("off", False, False, False), v)
            os.environ["SVJEDODZBA_JAVNO"] = "1"              # a list of handles, not an on / off switch
            self.assertFalse(svjedodzba.javno("GGMCRYPTO"))


class English(unittest.TestCase):
    def test_the_new_link_on_the_sign_ups_page_needs_no_translation_call(self):
        """/prijave goes through the English walk: a sentence missing from the dictionary would be sent to the paid
        translation when the owner opens the page in English."""
        from ui import cijene, i18n
        lines = [x for x in cijene.owner_page()[1].split("<p>") if "/prijave/skup" in x]
        self.assertEqual(len(lines), 1)
        asked = []
        i18n._load()
        lang = i18n.LANG.set("en")
        try:
            with mock.patch.object(i18n, "_auto", {}), \
                    mock.patch.object(i18n, "_queue", lambda k, label=False: asked.append(k)):
                out = i18n._walk("<p>" + lines[0].split("</p>")[0] + "</p>")
        finally:
            i18n.LANG.reset(lang)
        self.assertEqual(asked, [])
        self.assertIn("Graduation data set: status and download", out)


class SameCalls(unittest.TestCase):
    def test_the_card_and_the_weekly_text_count_the_same_calls(self):
        """The card reads ui/kolstats.clean_calls, the weekly text ui/naslovnica._clean: on one database, with rows both
        must leave out, an account's calls with a known one-day result are the same set."""
        from tests import test_svjedodzba_offline as S
        from ui import kolstats, naslovnica
        with tempfile.TemporaryDirectory() as tmp:
            con = S.kstore.connect(os.path.join(tmp, "kol.db"))
            try:
                S.call(con, 1, S.tok("A"), "Ana", S.NOW - 5 * S.D)
                S.call(con, 2, S.tok("B"), "Ana", S.NOW - 6 * S.D, r24=0.4)
                S.call(con, 3, S.tok("A"), "Ana", S.NOW - 3 * S.D, r24=9.0)            # the second call on a token
                S.call(con, 4, S.tok("C"), "Ana", S.NOW - 7 * S.D, r24=None)            # no one-day result
                S.call(con, 5, S.tok("E"), "Ana", S.NOW - 4 * S.D, mcap=5000)           # under the floor
                S.call(con, 6, S.tok("F"), "Ana", S.NOW - 3600)                         # younger than a day
                S.call(con, 7, S.tok("A"), "Iva", S.NOW - 2 * S.D)
                con.commit()
                week = naslovnica._clean(con, S.NOW, S.NOW - 30 * S.D, S.NOW - kolstats.PUBLIC_DELAY_S,
                                         "ORDER BY handle, ts", "handle, token, ts")
                for h, n in (("Ana", 2), ("Iva", 1)):
                    card = {(c["token"], c["ts"]) for c in kolstats.clean_calls(con, h, S.NOW) if c["r24h"] is not None}
                    self.assertEqual(card, {(t, ts) for who, t, ts in week if who == h})
                    self.assertEqual(len(card), n, h)
            finally:
                con.close()

    def test_the_chart_gives_a_result_only_for_calls_the_card_counts(self):
        """PLAN 5.6 for the coin page: a marker's result (snapshot of tokenstranice/podaci, ui/tokenstranica) stands on
        exactly the calls of ui/kolstats.clean_calls that have both results."""
        from tests import test_svjedodzba_offline as S
        from tokenstranice import podaci
        from ui import kolstats, tokenstranica
        with tempfile.TemporaryDirectory() as tmp:
            con = S.kstore.connect(os.path.join(tmp, "kol.db"))
            try:
                S.call(con, 1, S.tok("A"), "Ana", S.NOW - 5 * S.D)
                S.call(con, 2, S.tok("B"), "Ana", S.NOW - 5 * S.D, mcap=12000)         # under the floor
                S.call(con, 3, S.tok("C"), "Ana", S.NOW - 6 * S.D, pre=1.5)            # first call after a doubling
                S.call(con, 4, S.tok("C"), "Ana", S.NOW - 4 * S.D)                      # ... so the second does not count
                S.call(con, 5, S.tok("E"), "Ana", S.NOW - 6 * S.D)
                con.execute("UPDATE calls SET source = 'kol_win' WHERE token = ?", (S.tok("E"),))
                S.call(con, 6, S.tok("E"), "Ana", S.NOW - 4 * S.D)                      # first one from a winner search
                S.call(con, 7, S.tok("F"), "Ana", S.NOW - 6 * S.D)
                con.execute("UPDATE calls SET bad = 'x' WHERE token = ?", (S.tok("F"),))
                S.call(con, 8, S.tok("F"), "Ana", S.NOW - 4 * S.D)                      # a bad row is no call at all
                con.commit()
                ctx = mock.Mock()
                ctx.con.return_value, ctx.bots.return_value = con, set()
                card = {(c["token"], c["ts"]) for c in kolstats.clean_calls(con, "Ana", S.NOW)}
                chart, marks = set(), 0
                for t in map(S.tok, "ABCEF"):
                    got = podaci.calls_of(ctx, t, S.NOW, 86400)["list"]
                    for ts, _k, _n, lab in tokenstranica.oznake_poziva(got, S.NOW, 86400, rezultat=True):
                        marks += 1
                        if ": 1 h " in lab:
                            chart.add((t, ts))
                self.assertEqual(marks, 5)                                             # every marker stays
                self.assertEqual(chart, card)
                self.assertEqual({t for t, _ts in chart}, {S.tok("A"), S.tok("F")})
            finally:
                con.close()


if __name__ == "__main__":
    unittest.main()
