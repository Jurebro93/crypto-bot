"""ui/zakljucci.py and the sentences above closed numbers (25.12., vlasnik: conclusion first): the rule of the four levels,
the ledger, and every sentence of the app's blocks in Croatian and English, with made-up data. No network, no clock."""
import json
import os
import random
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import zakljucci as Z  # noqa: E402

D = 86400
NOW = 1798200000            # 25.12.2026
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAD = re.compile(r"korelacij|correlation|medijan|median|interval|\bn ?= ?\d|token-dan|midcap|\bbeta\b|funding|\blongs?\b|\bshorts?\b|"
                 r"\bkupi\b|pričekaj|\bzbog\b|because|will rise|će rasti", re.I)


def p(r=.3, z=4.0, zs=2.0, zn=2.0, n=180, rs=None, rn=None, **kw):
    return {"r": r, "z": z if r > 0 else -abs(z), "n": n, "min": .15,
            "stariji": {"r": r if rs is None else rs, "z": zs, "n": n // 2}, "noviji": {"r": r if rn is None else rn, "z": zn, "n": n // 2}, **kw}


class Check(unittest.TestCase):
    def plain(self, s, case=None, level="-", numbers=3):
        """Every sentence: both languages, at most two sentences and three numbers, no jargon, advice or cause."""
        self.assertTrue(s)
        if case:
            self.assertEqual(s["case"], case, s)
        if level != "-":
            self.assertEqual(s["level"], level, s)
        self.assertNotEqual(s["hr"], s["en"])
        for t in (s["hr"], s["en"]) + tuple(s["red"] or ()):
            self.assertNotRegex(t, BAD)
            self.assertNotRegex(t, r"[{}]|None|nan|—|\s\s")
        for t in (s["hr"], s["en"]):
            t = re.sub(r"\b\d{1,2}\.\d{1,2}\.", "DATUM", t)
            self.assertTrue(t.endswith((".", "DATUM")), t)
            self.assertLessEqual(len(re.findall(r"[.!?](?:\s|$)", t)), 2, t)
            num = [x for x in re.findall(r"\d[\d.,\u00a0]*", re.sub(r"\b(?:od|of|of every \$?) ?100?\b|\bin 10\b", "", t, flags=re.I))]
            self.assertLessEqual(len(num), numbers, t)
        return s


class Level(unittest.TestCase):
    def test_the_four_levels(self):
        self.assertEqual(Z.level(p()), "potvrdeno")
        self.assertEqual(Z.level(p(r=-.3, zs=-2, zn=-2)), "potvrdeno")
        self.assertEqual(Z.level(p(z=2.2)), "potvrdeno")
        self.assertEqual(Z.level(p(z=2.2), m=73), "naznaka")                    # the same data, more links checked
        self.assertEqual(Z.level(p(z=4), m=73), "potvrdeno")
        self.assertEqual(Z.level(p(zn=.5)), "naznaka")                          # one half alone is not clear
        self.assertEqual(Z.level(p(z=1.9)), "nema")
        self.assertEqual(Z.level(p(rn=-.2)), "nema")                            # opposite halves
        self.assertEqual(Z.level(p(r=.1)), "nema")                              # too small to matter
        for bad in (p(n=28), p(n_odv=19), p(strane=[19, 161]), {}, None, {**p(), "z": None}, {**p(), "noviji": None},
                    {**p(), "stariji": {"r": .3, "z": 2, "n": 9}}):
            self.assertEqual(Z.level(bad), "premalo", bad)

    def test_the_block_guard(self):
        self.assertTrue(Z.slucajnost(["naznaka"] * 3 + ["nema"] * 70, 73))
        self.assertTrue(Z.slucajnost(["naznaka"] * 4 + ["nema"] * 69, 73))       # rounded up: 73 / 20
        self.assertFalse(Z.slucajnost(["naznaka"] * 5 + ["nema"] * 68, 73))
        for m in (3, 14, 20):                                                    # a lone hint of a small block is chance
            self.assertTrue(Z.slucajnost(["naznaka"] + ["nema"] * (m - 1), m))
            self.assertFalse(Z.slucajnost(["naznaka"] * 2 + ["nema"] * (m - 2), m))
        self.assertFalse(Z.slucajnost(["potvrdeno"] + ["nema"] * 13, 14))
        self.assertFalse(Z.slucajnost(["nema"] * 73, 73))

    def test_a_real_link_and_noise(self):
        rnd = random.Random(1)
        x = [rnd.gauss(0, 1) for _ in range(180)]
        v = Z.veza(x, [a + rnd.gauss(0, 1) for a in x])
        self.assertEqual(Z.level(v, 14), "potvrdeno")
        self.assertEqual(v, Z.veza(x, [a for a in self._again(x)]))
        noise = [Z.level(Z.veza(x, [rnd.gauss(0, 1) for _ in x]), 14) for _ in range(40)]
        self.assertGreaterEqual(noise.count("nema"), 36)
        self.assertNotIn("potvrdeno", noise)
        self.assertEqual(Z.level(Z.veza([], [])), "premalo")
        self.assertEqual(Z.level(Z.veza([1.0] * 60, x[:60])), "premalo")          # nothing moves: nothing is said

    def _again(self, x):
        rnd = random.Random(1)
        [rnd.gauss(0, 1) for _ in range(180)]
        return [a + rnd.gauss(0, 1) for a in x]

    def test_days_that_overlap_are_not_counted_as_new(self):
        rnd = random.Random(5)
        a, b = [rnd.gauss(0, 1) for _ in range(30)], [rnd.gauss(0, 1) for _ in range(30)]
        slow = Z.veza([x for x in a for _ in range(6)], [x for x in b for _ in range(6)])    # 30 values, each 6 days long
        self.assertLess(abs(slow["z"]), abs(slow["r"]) * 180 ** .5)

    def test_kinds_of_days(self):
        rnd = random.Random(2)
        f = [i % 3 == 0 for i in range(180)]
        self.assertEqual(Z.level(Z.razlika([(1 if x else 0) + rnd.gauss(0, .5) for x in f], f), 3), "potvrdeno")
        few = [i in (5, 50, 100) for i in range(180)]
        self.assertEqual(Z.level(Z.razlika([rnd.random() for _ in few], few), 3), "premalo")

    def test_the_ledger_waits_three_nights(self):
        con = sqlite3.connect(":memory:")
        hint, none = p(zn=.5), p(r=.05)
        go = lambda x, d: Z.knjiga(con, {"a": x}, NOW + d * D, 1)["a"]   # noqa: E731
        self.assertEqual(go(hint, 0)["stanje"], "naznaka+")                      # the first result stands at once
        for d in (1, 1, 1, 2):                                                   # the same day three times is one night
            self.assertEqual(go(none, d)["stanje"], "naznaka+")
        self.assertEqual(go(hint, 3)["stanje"], "naznaka+")                      # interrupted: counted from the start again
        self.assertEqual([go(none, d)["stanje"] for d in (4, 5, 6)], ["naznaka+", "naznaka+", "nema"])
        x = go(none, 7)
        self.assertEqual(Z.nestala(x, NOW + 7 * D), NOW // D * D)                # said with the day the hint began
        self.assertIsNone(Z.nestala(x, NOW + 25 * D))
        self.assertIsNone(Z.nestala({}, NOW))
        s = Z.dodaj_nestalu(Z.S("x", "Da.", "Yes."), NOW)
        self.assertEqual(s["red"], ("Naznaka od 25.12. više se ne vidi.", "The hint from 25 Dec is no longer there."))

    def test_nothing_that_trades_or_decides_reads_it(self):
        found = set()
        for d, dirs, files in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("tests", "node_modules", "ui")]
            for f in files:
                if f.endswith(".py"):
                    with open(os.path.join(d, f), encoding="utf-8") as fh:
                        if re.search(r"(?:from ui import|import)[^\n]*\bzakljucci\b|ui\.zakljucci|(?:FROM|INTO) veze\b|skok_boja", fh.read()):
                            found.add(os.path.relpath(os.path.join(d, f), ROOT))
        # the job that computes the block, the check of our own readings of the bets, two measurements by hand (how many hints chance alone gives; the past of the news), the
        # forecast's own measurement and the reader of the ledger, for a page to come; the one sentence of the new first screen takes the endings of its nouns from there
        self.assertEqual(found, {"market/trziste.py", "makrosit/likvhl.py", "makrosit/top30povijest.py", "prognoza/mjera.py", "scripts/seed_vijesti_povijest.py", "zapisnik/podaci.py",
                                 "makrosit/stanje.py",
                                 "ucenje/posao.py", "ucenje/pitanja.py", "ucenje/dnevnik.py", "ucenje/podaci.py"})      # 28.12.: the links and signs of the learning tool, which no page shows


class Words(Check):
    def test_words(self):
        self.assertEqual(Z.broj(1498), ("1\u00a0498", "1,498"))
        self.assertEqual(Z.broj(-2.6, 1), ("−2,6", "−2.6"))
        self.assertEqual([Z.mnozina(n, "a", "b", "c") for n in (1, 2, 5, 11, 12, 21, 22, 25)], list("abccc" "abc"))
        self.assertEqual([Z.od100(x) for x in (0, .001, .354, .999, 1)], [0, 1, 35, 99, 100])

    def test_stale_and_missing(self):
        self.assertIsNone(Z.staro(NOW - D, NOW))
        self.assertIn("24.10.", self.plain(Z.staro(NOW - 62 * D, NOW), "staro")["hr"])
        self.plain(Z.staro(None, NOW), "nema_podataka")

    def test_block(self):
        s = Z.S("x", "Rast <b>.", "Up <b>.", "naznaka", 14)
        h = Z.blok(s, "<table></table>", "a")
        self.assertIn("Rast &lt;b&gt;.", h)
        self.assertIn("Provjerili smo 14 takvih veza.", h)
        self.assertLess(h.index("zk1"), h.index("<details class=zk-b id=\"a\"><summary>Prikaži brojke</summary><table>"))
        self.assertNotIn("<details", Z.blok(s))
        self.assertEqual(Z.blok(None), "")
        self.assertTrue(Z.blok(None, "<p>1</p>").startswith("<details class=zk-b>"))
        from ui import i18n
        self.assertEqual(i18n._find("Prikaži brojke")[2], "Show the numbers")


class Trziste(Check):
    """The friends' analysis (ui/trziste.py)."""
    DAY = {"danas": {"day": NOW // D * D - D}, "ts": NOW}

    def vol(self, **st):
        base = {f"volumen:{a}:{b}": {"stanje": "nema", "n": 180, "r": 0, "z": 0} for a in ("skokovi", "povrat") for b in range(-3, 4)}
        for k, v in st.items():
            base["volumen:povrat:" + k.replace("m", "-").lstrip("_")].update(v)
        return {**self.DAY, "veze": {"volumen": base}}

    def test_volume(self):
        from ui import trziste as U
        r = lambda **k: U.recenica_volumen(self.vol(**k), NOW)   # noqa: E731
        s = self.plain(r(), "volumen_nema", "nema")
        self.assertEqual(s["hr"], "Kad na meme platformama poraste promet, tokeni koje mjerimo ne rastu ni češće ni rjeđe. "
                                  "U 180 dana nismo našli vezu.")
        hint = {"stanje": "naznaka+", "z": 2.1}
        s = self.plain(r(_0=hint), "volumen_nema", "nema")                       # one hint of 14 checks is what chance gives
        self.assertIn("1 od 14 provjera", s["red"][0])
        s = self.plain(r(_0={"stanje": "naznaka+", "z": 2.5}, _1=hint), "volumen_isti", "naznaka")
        self.assertIn("isti dan češće rastu", s["hr"])
        self.assertIn("Gledali smo 180 dana. Provjerili smo 14 takvih veza.", s["red"][0])
        self.assertIn("We looked at 180 days.", self.plain(r(_0={"stanje": "potvrdeno+", "z": 5}), "volumen_isti", "potvrdeno")["red"][1])
        self.assertTrue(r(_2={"stanje": "potvrdeno-", "z": -4})["hr"].startswith("2 dana nakon što promet"))
        self.assertTrue(r(_1={"stanje": "potvrdeno-", "z": -4})["en"].startswith("A day after trading"))
        self.assertIn("rjeđe", self.plain(r(_2={"stanje": "potvrdeno-", "z": -4}, _0={"stanje": "naznaka+", "z": 9}),
                                          "volumen_prije", "potvrdeno")["hr"])     # confirmed before a hint
        s = self.plain(r(m1={"stanje": "potvrdeno-", "z": -6}, _0={"stanje": "potvrdeno+", "z": 5}), "volumen_poslije")
        self.assertIn("after tokens fall", s["en"])
        self.assertNotRegex(s["hr"] + s["en"], r"\btek\b|\bonly\b")              # the same day is linked too
        for lag, c in ((-2, "poslije"), (0, "isti"), (2, "prije")):              # fewer jumps is not a falling price
            j = self.vol()
            j["veze"]["volumen"][f"volumen:skokovi:{lag}"].update(stanje="potvrdeno-", z=-4)
            s = self.plain(U.recenica_volumen(j, NOW), "volumen_" + c, "potvrdeno")
            self.assertIn("manje", s["hr"])
            self.assertIn("fewer sharp token jumps", s["en"])
            self.assertNotRegex(s["hr"] + s["en"], "padnu|fall")
        was = lambda x: {"stanje": "nema", "od": NOW - 3 * D, "prije": x, "prije_od": NOW - 30 * D}   # noqa: E731
        self.assertIn("više se ne vidi", self.plain(r(_1=was("potvrdeno+")), "volumen_nema")["red"][0])
        self.assertIn("više se ne vidi", r(_1=was("naznaka+"), _2=was("naznaka+"))["red"][0])
        self.assertIsNone(r(_1=was("naznaka+"))["red"])                           # a lone hint was never shown
        few = self.vol()
        for x in few["veze"]["volumen"].values():
            x.update(stanje="premalo", n=21)
        self.assertIn("21 dan,", self.plain(U.recenica_volumen(few, NOW), "volumen_malo")["hr"])
        for x in few["veze"]["volumen"].values():
            x.update(n=31)                                                      # the ledger waits: "31, we need 30" is no reason
        self.assertNotIn("31", self.plain(U.recenica_volumen(few, NOW), "volumen_malo")["hr"])
        self.plain(U.recenica_volumen({**self.DAY}, NOW), "ceka")
        self.plain(U.recenica_volumen(self.vol(), NOW + 5 * D), "staro")
        self.plain(U.recenica_volumen({}, NOW), "nema_podataka")

    def test_follow(self):
        from ui import trziste as U
        f = lambda x, **k: {**self.DAY, "slijede": {"dovoljno": True, "isti_smjer_med": x, "tokena": 245, "protiv": 36, **k}}   # noqa: E731
        self.assertIn("samo djelomično", self.plain(U.recenica_prate(f(.63), NOW), "prate")["hr"])
        self.assertIn("uglavnom idu za Bitcoinom", self.plain(U.recenica_prate(f(.74), NOW))["hr"])
        self.assertIn("svojim putem", self.plain(U.recenica_prate(f(.52), NOW))["hr"])
        self.plain(U.recenica_prate({**self.DAY, "slijede": {"dovoljno": False, "tokena": 4}}, NOW), "prate_malo")
        self.plain(U.recenica_prate(f(.63), NOW + 5 * D), "staro")
        self.plain(U.recenica_prate({**self.DAY, "slijede": {"dovoljno": False}}, NOW + 20 * D), "staro")   # old before too little
        self.plain(U.recenica_prate({}, NOW), "nema_podataka")
        for n, w, e in ((1, "krene", "makes"), (2, "krenu", "make"), (5, "krene", "make"), (21, "krene", "make")):
            s = self.plain(U.recenica_protiv(f(.6, protiv=n), NOW), "protiv")
            self.assertIn(f"naglo {w} ", s["hr"])
            self.assertIn(f" {e} ", s["en"])
        self.assertIsNone(U.recenica_protiv(f(.6, protiv=0), NOW))

    def test_jumps(self):
        from ui import trziste as U

        def r(now=NOW, **k):
            part = {f"skok_boja:{b}": {"stanje": "nema", "r": 0, "z": 0, **k.get(b, {})} for b in ("zeleno", "zuto", "crveno")}
            return U.recenica_skokovi({**self.DAY, "veze": {"skok_boja": part}}, now)
        self.plain(r(), "skokovi_nema", "nema")
        lean = {"r": .2, "stariji": {"r": .1}, "noviji": {"r": .3}}
        self.plain(r(crveno=lean), "skokovi_malo_vise", "nema")
        self.plain(r(crveno={**lean, "noviji": {"r": -.1}}), "skokovi_nema")
        for b, w in (("crveno", "pada"), ("zeleno", "raste"), ("zuto", "miruje")):
            self.assertIn(f"češće naglo rasli u danima kad Bitcoin {w}.",
                          self.plain(r(**{b: {"stanje": "potvrdeno+", "z": 3}}), "skokovi_veza", "potvrdeno")["hr"])
        self.plain(r(crveno={"stanje": "naznaka+", "z": 3}), "skokovi_nema", "nema")                          # one of three is chance
        s = self.plain(r(crveno={"stanje": "naznaka+", "z": 3, "r": .24, "strane": [40, 137]}, zeleno={"stanje": "naznaka-", "z": -2}),
                       "skokovi_veza", "naznaka")
        self.assertIn("bilo oko 24 % više nego u ostalim danima.", s["hr"])
        self.assertIn("Takvih je dana bilo 40 od 177. Provjerili smo 3 takve veze.", s["red"][0])
        s = self.plain(r(zeleno={"stanje": "premalo"}), "skokovi_dio")             # rising days cannot be judged: no "no" for both
        self.assertEqual(s["hr"], "Za dane kad Bitcoin raste još imamo premalo podataka. U danima kad pada broj skokova nije jasno "
                                  "drukčiji nego inače.")
        self.assertIn("when Bitcoin falls we still", self.plain(r(crveno={"stanje": "premalo"}), "skokovi_dio")["en"])
        self.plain(r(crveno={"stanje": "premalo"}, zeleno={"stanje": "premalo"}), "skokovi_malo")
        self.plain(r(**{b: {"stanje": "premalo"} for b in ("zeleno", "zuto", "crveno")}), "skokovi_malo")
        self.plain(r(now=NOW + 9 * D), "staro")
        self.plain(U.recenica_skokovi(self.DAY, NOW), "ceka")

    def test_when_to_buy(self):
        from market import trziste as T
        from ui import trziste as U

        def r(name, verdict, dana=30, n=50, ost=50, now=NOW):
            half = {"n": n, "dana": dana // 2}
            f = {name: {"presuda": verdict, "train": half, "test": {"n": n, "dana": dana - dana // 2},
                        "train_ostalo": {"n": ost}, "test_ostalo": {"n": ost}}}
            return U.recenica_pravilo({**self.DAY, "stat_v": T.STAT_V, "pravilo": {"demo": {"oos": {"filtri": f}}}}, name, now)
        for name in T.PITANJA:
            for v, c in (("manji_gubitak", "manji_gubitak"), ("isplati", "mozda"), ("bolje", "mozda"), ("losije", "losije"),
                         ("nejasno", "isto")):
                self.plain(r(name, v), "pravilo_" + c)
            self.plain(r(name, "premalo", 25), "pravilo_malo_kupnji")
            self.plain(r(name, "isplati", now=NOW + 5 * D), "staro")
        self.assertIn("takvih je dana s kupnjom bilo 4, a treba ih barem 20",
                      self.plain(r("samo_zeleno", "premalo", 4), "pravilo_malo")["hr"])
        self.plain(r("samo_zeleno", "isplati", 12), "pravilo_malo")               # a verdict from 12 days is no answer
        self.plain(r("bez_straha", "premalo", 4, 1, 90), "pravilo_bez_usporedbe")
        self.assertEqual(set(U.PRAVILO_T) | {"ne_znamo"}, set(T.ISHOD_HR))
        # no purchase, or none with a known market: never "almost all were in fear"
        self.plain(r("bez_straha", "premalo", 0, 0, 0), "pravilo_malo_kupnji")
        self.plain(U.recenica_pravilo({**self.DAY, "stat_v": T.STAT_V, "pravilo": {}}, "bez_straha", NOW), "pravilo_malo_kupnji")
        self.plain(r("bez_straha", "premalo", 4, 0, 5), "pravilo_malo")             # ten purchases show no habit

    def test_how_many_measurements_say_it(self):
        from market import trziste as T
        from ui import trziste as U
        part = {"n": 50, "dana": 15}

        def r(*verdicts, name="samo_zeleno"):
            sets = {k: {"oos": {"filtri": {name: {"presuda": v, "train": part, "test": part, "train_ostalo": part, "test_ostalo": part}}}}
                    for k, v in zip(("replay", "sjena", "demo", "novcanici"), verdicts)}
            return self.plain(U.recenica_pravilo({**self.DAY, "stat_v": T.STAT_V, "pravilo": sets}, name, NOW))
        no = "nejasno"
        self.assertEqual(r("manji_gubitak", no, no, no)["hr"], "Većina mjerenja ne pokazuje jasnu razliku. U 1 od 4 kupnje dok Bitcoin "
                                                               "raste gubile su manje od ostalih, ali su i dalje bile u gubitku.")
        for v, w in (("losije", "did worse"), ("bolje", "did better")):
            s = r(v, no, no, no)["en"]
            self.assertTrue(s.startswith("Most measurements show no clear difference. In 1 of 4, purchases while") and w in s, s)
        s = r("manji_gubitak", "isplati", "isplati", no)                          # a clear loss in one of them stays in the words
        self.assertIn("U 3 od 4 mjerenja", s["hr"])
        self.assertIn("dio njih je i dalje bio u gubitku. U ostalima nema jasne razlike.", s["hr"])
        self.assertIn("U svim mjerenjima (2)", r("isplati", "isplati")["hr"])
        self.assertIn("U 2 od 3 mjerenja", r("isplati", "isplati", "bolje")["hr"])
        self.assertIn("U jedinom mjerenju", r("losije")["hr"])
        self.assertIn("without fear", r("bolje", "bolje", no, name="bez_straha")["en"])

    def test_token(self):
        from ui import trziste as U
        r = lambda x, n=90, day=NOW // D * D - D, **k: U.recenica_token({"symbol": "ABC", "isti_smjer": x, "n": n, **k}, "M", day, NOW)   # noqa: E731
        self.assertEqual(self.plain(r(.66), "token")["hr"], "ABC 7 od 10 dana ide u istom smjeru kao Bitcoin.")
        self.assertIn("svojim putem", self.plain(r(.5, oznaka=True))["hr"])
        self.plain(r(.66, 12), "token_malo")
        self.plain(r(.66, day=NOW - 9 * D), "staro")


class Ljudi(Check):
    """Influencers and wallets."""

    def test_influencers(self):
        from ui import kol
        k = {"share": .21, "n": 6183, "day": "2026-12-24"}
        ok, no = {"f": {"key": "isplatilo_se", "n": 12}}, {"f": {"key": "nije", "n": 40}}
        r = lambda ranked, **kw: kol.recenica_influenceri({**k, **kw}, ranked, [], NOW)   # noqa: E731
        s = self.plain(r([ok] + [no] * 55), "influenceri")
        self.assertEqual(s["hr"], "Od 56 influencera koje smo dovoljno izmjerili, pratiti se isplatilo samo 1. Dan nakon objave u "
                                  "plusu je bilo oko 21 od 100 poziva, nakon troška.")
        self.assertEqual(s["red"][0], "I on ima malo izmjerenih poziva.")
        s = self.plain(r([{"f": {"key": "isplatilo_se", "n": 40}}] * 9 + [no] * 11, day="2026-12-12"), "influenceri")
        self.assertNotIn("samo", s["hr"])
        self.assertEqual(s["red"], ("Mjereno do 12.12.", "Measured up to 12 Dec."))
        self.plain(r([no] * 8), "influenceri_nitko")
        for x, w in ((no, "nije isplatilo"), (ok, "njega se isplatilo")):
            self.assertIn(w, self.plain(r([x]), "influenceri_jedan")["hr"])
        self.plain(r([]), "influenceri_malo")
        self.plain(r([no], day="2026-11-20"), "staro")
        self.plain(r([no], day=None), "nema_podataka")

    def test_following_wallets(self):
        from ui import novkartice as V
        r = lambda plus, n: V.recenica_pracenje([{"follow": {"n": 3, "mean": .1 if i < plus else -.1}} for i in range(n)]   # noqa: E731
                                                + [{"follow": None}, {"follow": {"n": 0, "mean": None}}])
        self.assertEqual(self.plain(r(5, 34), "novcanici_minus")["hr"], "Ovi novčanici sami često zarade, ali kad smo ih mi "
                                                                        "pratili, u plusu je bilo samo 5 od 34.")
        self.assertIn("nije bio nijedan: 0 od 12", self.plain(r(0, 12))["hr"])
        self.assertIn("je bio samo 1 od 12", self.plain(r(1, 12))["hr"])
        self.plain(r(6, 12), "novcanici_mix")
        self.plain(r(10, 12), "novcanici_plus")
        self.plain(r(9, 9), "novcanici_malo")

    def test_copying(self):
        from ui import pages
        r = lambda g, n, day="2026-12-24": pages.recenica_kopije({"good": g, "rated": n, "day": day}, NOW)   # noqa: E731
        self.assertEqual(self.plain(r(162, 1498), "kopije")["hr"], "Od 1\u00a0498 izmjerenih novčanika kopija je pouzdano bila u plusu "
                                                                   "kod 162. Za ostale to nije dokazano.")
        self.plain(r(0, 1498), "kopije_nijedan")
        self.plain(r(30, 50), "kopije_vise")
        self.plain(r(3, 12), "kopije_malo")
        self.plain(r(162, 1498, "2026-10-01"), "staro")
        self.plain(r(162, 1498, None), "nema_podataka")

    def test_one_wallet(self):
        from ui import pages
        row = lambda v, m: {5: {"verdict": v, "mean": m}, 30: {"verdict": v, "mean": m}}   # noqa: E731
        r = lambda own, by: pages.recenica_novcanik({"closed": 20, "closed_pnl_sol": own}, by)   # noqa: E731
        self.plain(r(5, row("nije", -.1)), "novcanik_kopija_minus")
        self.plain(r(5, row("nije", .02)), "novcanik_kopija_ne")
        self.plain(r(5, row("kopirljivo", .1)), "novcanik_kopija_da")
        self.plain(r(5, row("malo", .1)), "novcanik_ne_znamo")
        self.plain(r(5, {}), "novcanik_ne_znamo")
        self.plain(r(-5, row("kopirljivo", .1)), "novcanik_gubi")
        self.assertIsNone(pages.recenica_novcanik({}, {}))
        few = lambda *v: {d: {"verdict": x, "mean": .1 if x == "kopirljivo" else -.1} for d, x in zip((5, 30, 120), v)}   # noqa: E731
        self.assertIn("najviše nekoliko sekundi", self.plain(r(5, few("kopirljivo", "nije", "nije")), "novcanik_kopija_brza")["hr"])
        self.assertIn("najviše nekoliko sekundi", self.plain(r(5, few("kopirljivo", "malo", "malo")), "novcanik_kopija_brza")["hr"])
        self.assertIn("half a minute", self.plain(r(5, few("kopirljivo", "kopirljivo", "nije")), "novcanik_kopija_brza")["en"])
        self.plain(r(5, few("nije", "kopirljivo", "nije")), "novcanik_kopija_neka")
        self.plain(r(5, few("kopirljivo", "kopirljivo", "malo")), "novcanik_kopija_da")

    def test_a_measurement_that_cannot_be_read_is_no_missing_one(self):
        from ui import pages
        from wallets import kopirljivost as K
        s = self.plain(pages.recenica_novcanik({"closed": 20, "closed_pnl_sol": 5}, None), "novcanik_bez_kopije")
        self.assertNotIn("ne znamo", s["hr"])
        with tempfile.TemporaryDirectory() as d:
            p_ = os.path.join(d, "k.db")
            self.assertEqual(K.for_source("novcanik", "A", p_), {})                # no file: nothing measured
            con = sqlite3.connect(p_)
            con.execute("CREATE TABLE kopirljivost (kind, source, delay, verdict, mean)")
            con.execute("INSERT INTO kopirljivost VALUES ('novcanik', 'A', 5, 'nije', -0.05)")
            con.commit()
            self.assertEqual(K.for_source("novcanik", "A", p_)[5]["verdict"], "nije")
            con.execute("BEGIN EXCLUSIVE")
            real = sqlite3.connect
            with mock.patch.object(K.kopija.sqlite3, "connect", lambda *a, **k: real(*a, **{**k, "timeout": 0})):
                self.assertRaises(sqlite3.Error, K.for_source, "novcanik", "A", p_)
                self.assertEqual(K.box("novcanik", "A", p_), "")
            con.close()


class Popisi(Check):
    """Ranges, bonding, ways of buying, the copy test."""

    def test_ranges(self):
        from ui import tokens
        r = lambda z, d, g=0, ts=NOW: tokens.recenica_raspon({"zavrseno": z, "dolje": d, "gore": g, "ts": ts}, NOW)   # noqa: E731
        self.assertIn("Dosad je 223 od 297 takvih razdoblja svih tokena koje mjerimo završilo padom", self.plain(r(297, 223), "raspon_pad")["hr"])
        x = self.plain(r(32, 12, 20), "raspon_oba")                      # counted over more tokens than the list shows, and it says so
        self.assertEqual((x["hr"], x["en"]), ("Od 32 takva razdoblja svih tokena koje mjerimo dosad je 12 završilo padom ispod donje cijene, a 20 rastom iznad gornje.",
                                              "Of 32 such periods of all the tokens we measure, 12 ended with a fall below the low and 20 with a rise above the high."))
        self.plain(r(12, 9), "raspon_malo")
        self.plain(r(297, 223, ts=NOW - 6 * D), "staro")
        self.plain(tokens.recenica_raspon(None, NOW), "raspon_malo")

    def test_after_bonding(self):
        from ui import bondanjeui as B

        class LT:
            MIN_GROUP = 30
            _cpd = staticmethod(lambda g, h: g.get(h))
            _ok = staticmethod(bool)
        with mock.patch.object(B, "_LT", lambda: LT), mock.patch.object(B, "_sto", lambda v, lang: str(round(100 * v))):
            r = lambda week, n=900: B.recenica({"curve": {"groups": {"all": {24: {"s": .19}, 168: week}}},   # noqa: E731
                                                "rugs": {"share6h": {"n": n, "rug": n // 3}}})
            self.assertEqual(self.plain(r({"s": .06}), "bondanje", numbers=4)["hr"], "Od 100 tokena koji stignu na običnu burzu, nakon dana se "
                             "trguje još 19, a nakon tjedna oko 6. Oko 33 ih naglo propadne već u prvih 6 sati.")
            self.assertNotIn("tjedna", self.plain(r(None))["hr"])                     # the week is not ripe
            self.assertNotIn("6 sati", self.plain(r({"s": .06}, 5))["hr"])
            self.assertIsNone(B.recenica({}))

    def test_ways_of_buying(self):
        from ui import strategije as U
        row = lambda ev, lo, hi, n=100, v="demo": {"n": n, "ev_pct": ev, "ci": [lo, hi], "vrsta": v}   # noqa: E731
        bad, good, sure = row(-3, -5, -1), row(5.9, -9, 20, 6), row(4, 1, 7)
        s = self.plain(U.recenica_nacini([bad] * 21 + [good] * 4 + [row(9, 5, 12, v="mjerenje"), row(4e9, 1, 2)]), "nacini")
        self.assertIn("Napravili smo 25 mjerenja", s["hr"])                       # a signal is no way of buying; no broken row
        self.assertIn("Zasad ih je 4 u plusu", s["hr"])
        self.plain(U.recenica_nacini([bad] * 3), "nacini_minus")
        self.assertIn("So far 1 is up", self.plain(U.recenica_nacini([bad] * 3 + [good]), "nacini")["en"])
        self.assertIn("In 1 of 4", self.plain(U.recenica_nacini([bad] * 3 + [sure]), "nacini_dokaz")["en"])
        self.plain(U.recenica_nacini([bad] * 3 + [{**sure, "n": 6}]), "nacini")     # six trades prove nothing
        self.plain(U.recenica_nacini([]), "nacini_malo")

    def test_the_copy_test(self):
        from ui import strategije as U
        r = lambda ev, lo, hi, n=280, ts=NOW: U.recenica_kopija({"ts": ts, "redovi": [{"n": n, "ev_pct": ev, "ci": [lo, hi]}]}, NOW)   # noqa: E731
        self.assertIn("ostalo oko 97 $", self.plain(r(-2.6, -5, -.4), "kopija_minus")["hr"])
        self.assertIn("ostalo malo manje od 100 $", self.plain(r(-.3, -.5, -.1), "kopija_minus")["hr"])
        self.assertIn("a little over $100", self.plain(r(.3, .1, .5), "kopija_plus")["en"])
        self.plain(r(-2.6, -5, 1), "kopija_nejasno")
        self.plain(r(2.6, -5, 9), "kopija_nejasno")
        self.plain(r(5, 1, 9), "kopija_plus")
        self.plain(r(5, 1, 9, 12), "kopija_malo")
        self.plain(r(5e6, 1, 9), "kopija_malo")
        self.plain(r(-3, -5, -1, ts=NOW - 30 * D), "staro")
        self.plain(U.recenica_kopija({}, NOW), "kopija_malo")


class Token(Check):
    """The sentences of a token's page."""

    def test_age_and_top(self):
        from ui import pages
        r = lambda **m: pages.recenica_token("ABC", m)   # noqa: E731
        self.assertEqual(self.plain(r(age_d=430, dd_ath=-.873, days_history=430), "token_od_vrha")["hr"], "ABC postoji 14 mjeseci i sada vrijedi 87 % "
                                                                                       "manje nego na vrhu.")
        self.assertIn("barem 14 mjeseci", self.plain(r(age_d=430, dd_ath=-.3, age_min=1, days_history=180), "token_od_vrha_dio")["hr"])
        self.assertIn("2 godine", self.plain(r(age_d=800, dd_ath=-.01, days_history=800), "token_vrh")["hr"])
        # candles that do not cover its life say nothing about its top
        self.assertEqual(self.plain(r(age_d=900, dd_ath=-.2, days_history=90), "token_od_vrha_dio")["hr"],
                         "ABC postoji 2 godine i sada vrijedi 20 % manje nego na najvišoj cijeni u zadnjih 90 dana.")
        self.assertIn("highest price of the last 90 days", self.plain(r(age_d=900, dd_ath=-.02, days_history=90), "token_vrh_dio")["en"])
        self.assertIsNone(r(age_d=900, dd_ath=-.2))
        self.assertIsNone(r(age_d=5))
        self.assertIsNone(r(age_d=.2, dd_ath=-.4))
        self.assertIsNone(pages.recenica_token("ABC", None))

    def test_day_and_hour(self):
        from ui import pages
        r = lambda d, h: pages.recenica_24h({"h24": d, "h1": h})   # noqa: E731
        self.assertEqual(self.plain(r(12.4, -2))["hr"], "U 24 sata porastao je 12 %; zadnji sat pada.")
        self.assertEqual(self.plain(r(-3.25, .1))["en"], "Down 3.2% in 24 hours; in the last hour it barely moves.")
        self.plain(r(.3, 4), "sat_ravno")
        self.assertIsNone(pages.recenica_24h({"h24": 3}))

    def test_calls_and_check(self):
        from ui import pages
        r = lambda n, x: pages.recenica_pozivi({"n": n, "med24": x})   # noqa: E731
        self.assertIn("Nakon 41 poziva cijena je dan kasnije obično bila oko 9 % niža. Ne znamo", self.plain(r(41, -.09), "pozivi")["hr"])
        self.plain(r(41, .002), "pozivi_ravno")
        self.assertIn("Zabilježili smo 1 poziv,", self.plain(r(1, .5), "pozivi_malo")["hr"])
        self.assertIsNone(r(0, None))
        self.plain(pages.recenica_provjera("ABC", ("good", "Prolazi sve provjere", 1)), "provjera_prosla")
        for st in (None, ("warn", "Oprez", 1), ("bad", "Pao", 1)):
            self.assertIsNone(pages.recenica_provjera("ABC", st))


class Greske(Check):
    """The numbers that made a sentence say a wrong thing convincingly (25.12.)."""

    def test_demo_without_a_new_price_has_no_result(self):
        from ui import dugo
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        con.execute("CREATE TABLE book (id INTEGER, mint, symbol, kind, entry_ts, entry_price, usd, sol_entry, exit_ts, exit_price, "
                    "sol_exit, reason)")
        con.execute("CREATE TABLE candles (mint, day, c)")
        con.execute("CREATE TABLE ref (name, day, c)")
        con.execute("INSERT INTO ref VALUES ('SOL', ?, 100)", (NOW - D,))
        for i, (px, day) in enumerate(((1.0, NOW - D), (1.0, NOW), (1.2, NOW - D), (1.5, NOW - 9 * D), (1.1, NOW))):
            con.execute("INSERT INTO book VALUES (?,?,?,'jaki',?,1.0,100,100,NULL,NULL,NULL,NULL)", (i, f"m{i}", f"T{i}", NOW - 5 * D))
            con.execute("INSERT INTO candles VALUES (?,?,?)", (f"m{i}", day, px))
        rows, inv, tot, _sol, n, stale = dugo._book(con, NOW)
        self.assertEqual((len(rows), inv, n, stale), (5, 200, 5, 3))            # the same price, twice; one nine days old
        self.assertAlmostEqual(tot, 30)
        self.assertIn("Za 3 od 5", self.plain(dugo.recenica_demo(n, stale))["hr"])
        self.assertIsNone(dugo.recenica_demo(8, 2))
        self.assertIsNone(dugo.recenica_demo(0, 0))

    def test_call_power_no_market_gives(self):
        from ui import kolprati as KP
        self.assertTrue(KP.nemoguce({"x24h": 5019.036, "lo": -.1, "hi": 1}))
        self.assertTrue(KP.nemoguce({"x24h": .1, "lo": None, "hi": 90}))
        self.assertFalse(KP.nemoguce({"x24h": .4, "lo": -.1, "hi": 1.2}))

    def test_the_copy_table_prints_a_number(self):
        from ui import strategije
        k = {"presuda": "x", "redovi": [{"naziv": "Svi", "n": 280, "izbaceno": 7, "ev_pct": -2.6, "ci": [-6, 1], "pogodak": .3}],
             "ulog_sol": .1, "dana_izvan": 14}
        with mock.patch("report.midcap.kopija", lambda now: k):
            h = strategije.kopija_html(NOW)
        self.assertIn("280<br><small class=mut>izbačeno 7", h)
        self.assertNotIn("(&#x27;", h.replace("('", "(&#x27;"))


if __name__ == "__main__":
    unittest.main()
