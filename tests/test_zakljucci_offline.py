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
            num = [x for x in re.findall(r"\d[\d.,\u00a0]*", re.sub(r"\b(?:od|of|of every \$?) ?100?\b|\bin 10\b", "", t))]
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
        self.assertFalse(Z.slucajnost(["naznaka"] * 4 + ["nema"] * 69, 73))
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
        self.assertEqual(found, {"market/trziste.py"})                           # the job that computes the block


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
        self.assertEqual(s["hr"], "Kad na meme platformama poraste promet, tokeni koje pratimo ne rastu ni češće ni rjeđe. "
                                  "U 180 dana nismo našli vezu.")
        s = self.plain(r(_0={"stanje": "naznaka+", "z": 2.5}), "volumen_isti", "naznaka")
        self.assertIn("isti dan češće rastu", s["hr"])
        self.assertIn("14", s["red"][0])
        self.assertIn("rjeđe", self.plain(r(_2={"stanje": "potvrdeno-", "z": -4}, _0={"stanje": "naznaka+", "z": 9}),
                                          "volumen_prije", "potvrdeno")["hr"])     # confirmed before a hint
        self.assertIn("after tokens fall", self.plain(r(m1={"stanje": "naznaka-", "z": -3}), "volumen_poslije")["en"])
        gone = r(_1={"stanje": "nema", "od": NOW - 3 * D, "prije": "naznaka+", "prije_od": NOW - 30 * D})
        self.assertIn("više se ne vidi", self.plain(gone, "volumen_nema")["red"][0])
        few = self.vol()
        for x in few["veze"]["volumen"].values():
            x.update(stanje="premalo", n=21)
        self.assertIn("21 dan,", self.plain(U.recenica_volumen(few, NOW), "volumen_malo")["hr"])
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
        self.plain(U.recenica_prate({}, NOW), "prate_malo")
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
                          self.plain(r(**{b: {"stanje": "naznaka+", "z": 3}}), "skokovi_veza", "naznaka")["hr"])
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

    def test_token(self):
        from ui import trziste as U
        r = lambda x, n=90, day=NOW // D * D - D, **k: U.recenica_token({"symbol": "ABC", "isti_smjer": x, "n": n, **k}, "M", day, NOW)   # noqa: E731
        self.assertEqual(self.plain(r(.66), "token")["hr"], "ABC 7 od 10 dana ide u istom smjeru kao Bitcoin.")
        self.assertIn("svojim putem", self.plain(r(.5, oznaka=True))["hr"])
        self.plain(r(.66, 12), "token_malo")
        self.plain(r(.66, day=NOW - 9 * D), "staro")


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
