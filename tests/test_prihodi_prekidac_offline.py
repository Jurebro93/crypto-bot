"""The switch of the income of projects (28.12., prihodi/config.json): off as shipped. Off = no job, no request to that source,
and nothing of it in the app, also when numbers are stored. On = everything as it was built. Menus and jobs are fixed when a
program starts, so each state is looked at in a process of its own."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import prihodi  # noqa: E402

GLEDA = r'''
import json, os, sys, urllib.request
sys.path.insert(0, os.getcwd())
zahtjevi = []
def mreza(r, *a, **k):
    zahtjevi.append(getattr(r, "full_url", r)); raise OSError("no network")
urllib.request.urlopen = mreza
from tests import test_prihodi_stranice_offline as S
S.seed(os.environ["PRIHODI_DB"], S.NOW)
import run_sched, run_ui
from event_calendar import http
http.cg_get_json = lambda u, *a, **k: mreza(u)
from prihodi import podaci as P, posao as J
from ui import html as H, prihodistr as PS, search, trziste
import time; time.sleep = lambda s: None
c = P.citaj(S.NOW)
out = {
 "posao": [j[0] for j in run_sched.JOBS if j[0] in ("prihodi", "projekti")],
 "dobro": J.prolaz(S.NOW + 86400, log=lambda *a: None), "zahtjevi": len(zahtjevi),
 "redova": len(c["projekti"]) + len(c["lanci"]), "povijest": len(P.povijest("hype")), "jedan": bool(P.jedan(mint=S.PUMP, now=S.NOW)),
 "pogledi": list(trziste.VIEWS), "kanon": trziste.kanon({"v": "prihodi"}),
 "red": [h for h, _n in H.RED["/trziste"]], "izbornik": "v=prihodi" in H.sve_html(), "trazi": [x["href"] for x in search.pages("prihodi")],
 "popis_stranica": "v=prihodi" in H._pages_json(), "kopije": [str(v) for v in (*run_ui.MAIN_VIEWS, *run_ui.SVJEZE) if "prihodi" in str(v)],
 "kartica": bool(PS.kartica(S.PUMP, S.NOW)), "vrh": bool(PS.vrh(S.PUMP, S.NOW)), "top30": len(PS.top30_dodatak(S.NOW)),
}
print("ISPIS" + json.dumps(out))
'''


def stanje(ukljuceno):
    """What a program that starts in this state has; ukljuceno None = the shipped file."""
    with tempfile.TemporaryDirectory() as d:
        env = {k: v for k, v in os.environ.items() if k != "PRIHODI_CONFIG"}
        env.update(DATA_DIR=d, PRIHODI_DB=os.path.join(d, "prihodi.db"), PYTHONDONTWRITEBYTECODE="1")
        if ukljuceno is not None:
            env["PRIHODI_CONFIG"] = os.path.join(d, "c.json")
            with open(env["PRIHODI_CONFIG"], "w") as f:
                json.dump({"ukljuceno": ukljuceno}, f)
        r = subprocess.run([sys.executable, "-c", GLEDA], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise AssertionError(r.stderr[-3000:])
    return json.loads(r.stdout.split("ISPIS")[1])


class Prekidac(unittest.TestCase):
    def test_shipped_off_nothing_is_asked_for_and_nothing_is_shown(self):
        x = stanje(None)
        self.assertEqual(x["posao"], ["projekti"])
        self.assertEqual((x["dobro"], x["zahtjevi"]), (True, 0))            # started by hand it also asks for nothing
        self.assertEqual((x["redova"], x["povijest"], x["jedan"]), (0, 0, False))      # stored, not read
        self.assertNotIn("prihodi", x["pogledi"])
        self.assertEqual(x["kanon"], [])                                    # an old link opens Sada
        self.assertNotIn("/trziste?v=prihodi", x["red"] + x["trazi"])
        self.assertEqual((x["izbornik"], x["popis_stranica"], x["kopije"]), (False, False, []))
        self.assertEqual((x["kartica"], x["vrh"], x["top30"]), (False, False, 0))

    def test_on_is_as_built(self):
        x = stanje(True)
        self.assertEqual(x["posao"], ["prihodi", "projekti"])
        self.assertEqual(x["dobro"], False)                                 # it asked, and the source did not answer
        self.assertGreater(x["zahtjevi"], 0)
        self.assertGreater(x["redova"], 50)
        self.assertEqual((x["povijest"], x["jedan"]), (1, True))
        self.assertEqual(x["pogledi"], ["", "prognoza", "top30", "prihodi", "makro", "vijesti", "analiza"])
        self.assertEqual(x["kanon"], [["v", "prihodi"]])
        self.assertIn("/trziste?v=prihodi", x["red"])
        self.assertIn("/trziste?v=prihodi", x["trazi"])
        self.assertEqual((x["izbornik"], x["popis_stranica"], len(x["kopije"])), (True, True, 2))
        self.assertEqual((x["kartica"], x["vrh"]), (True, True))
        self.assertGreater(x["top30"], 0)

    def test_only_a_real_true_turns_it_on(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.json")
            with mock.patch.dict(os.environ, {"PRIHODI_CONFIG": p}):
                self.assertFalse(prihodi.ukljuceno())                       # no file
                for s, da in (('{"ukljuceno": true}', True), ('{"ukljuceno": "true"}', False), ('{"ukljuceno": 1}', False), ("{}", False),
                              ("[]", False), ("{", False)):
                    with open(p, "w") as f:
                        f.write(s)
                    self.assertIs(prihodi.ukljuceno(), da, s)

    def test_no_words_promise_it_while_it_is_off(self):
        with open(os.path.join(ROOT, "prihodi", "config.json")) as f:
            if json.load(f)["ukljuceno"]:
                self.skipTest("switched on")
        with open(os.path.join(ROOT, "share", "novosti.json"), encoding="utf-8") as f:
            for n in json.load(f):
                if n["datum"] >= "2026-12-27":
                    self.assertNotRegex(" ".join(str(v) for v in n.values()), r"(?i)pogled Prihodi|view, Revenue|1 \$ prihoda|revenue costs")
        with open(os.path.join(ROOT, "CLAUDE.md"), encoding="utf-8") as f:
            pravilo = f.read().split("- Ozbiljni projekti (27.12.")[1].split("\n- ")[0]
        self.assertNotIn("v=prihodi", pravilo)
        self.assertRegex(pravilo, r"isključeni u prihodi/config\.json")
        self.assertIn("/projekti", pravilo)


if __name__ == "__main__":
    unittest.main()
