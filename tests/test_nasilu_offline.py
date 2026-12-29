"""The third round of the new look, lane S (29.12.): the bets closed by force and the market's odds of the next decision on the rate, for the one reader of the preview, and the US
jobs report in the calendar, for everybody. Offline: made-up numbers and the past that silom/ keeps; the cards themselves: tests/test_silom_stranica_offline.py."""
import contextlib
import datetime as dt
import gzip
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402
import silom  # noqa: E402
from makrosit import vijesti as V  # noqa: E402
from projekti import podaci as PP  # noqa: E402
from silom import podaci as SP, posao as SJ  # noqa: E402
from tests import prekidaci, test_ekran_offline as E, test_silom_offline as Z  # noqa: E402 - the modules, so that their tests do not run here once more
from tests.test_bez_izvora_offline import nalazi  # noqa: E402
from tests.test_dan_offline import tekst  # noqa: E402
from ucenje import podaci as U  # noqa: E402
from ui import danas, ekran, html as H, likvidacije as L, makrosit, pagecache, silomstr, trziste, trzisteapp, vijestistr  # noqa: E402

NOW, DAY, HR = E.NOW, 86400, 3600               # 28 December 2026, 9:30 in Zagreb
PRIJE_FEDA = 1799913600 + 8 * HR                 # 14 January 2027, 8:00 UTC: the next date is the decision of the 27th
FED = 1801076400                                 # 27 January 2027, 19:00 UTC
ZAHVALA = ('<a href="https://reservoir.hydromancer.xyz" rel="nofollow noopener" target=_blank>Hydromancer Reservoir</a>',
           '<a href="https://creativecommons.org/licenses/by/4.0/" rel="nofollow noopener" target=_blank>CC BY 4.0</a>')


def sila(put, do, velik=90e6, slika="2026-12-20"):
    """silom.db with thirty days of Bitcoin's hours up to the day before the moment `do`: 1 M$ on each side in every hour, `velik` on a rise in one hour of the last day; and a picture of the open
    bets, taken on the day `slika`."""
    kraj = int(do) // DAY * DAY
    with contextlib.closing(sqlite3.connect(put)) as con, con:
        con.executescript(SP.SCHEMA)
        con.executemany("INSERT INTO sila_h VALUES (?,'BTC',?,1e6,9,9,1e9,?)", [(t, velik if t == kraj - 9 * HR else 1e6, 48000 - (t == kraj - 9 * HR) * 2000) for t in range(kraj - 30 * DAY, kraj, HR)])
        con.executemany("INSERT INTO puca_d VALUES (?,'BTC',47032,?,?,?,9,9,1e6)", [(slika, k, 11e6 * (k < 0), 13e6 * (k >= 0)) for k in range(-15, 15)])


def izgledi(put, ts, rast=.89, isto=.1, pad=.01, dan="2027-01-27", jaz=.01, promet=61000):
    """ucenje.db with the odds of one hour; an outcome with None is not offered."""
    with contextlib.closing(sqlite3.connect(put)) as con, con:
        con.executescript(U.SCHEMA)
        con.execute("DELETE FROM izgledi")
        con.executemany("INSERT INTO izgledi VALUES (?,?,?,?,?,?)", [(f"fed|{dan}|{k}", int(ts), p, p - jaz / 2, p + jaz / 2, promet) for k, p in zip(U.FED, (rast, isto, pad)) if p is not None])


class Podaci(E.Podaci):
    """The first screen's own made-up market, and beside it the databases of this lane. The switch of silom/ is off, as shipped; the word in ui/ekran.json is "pregled"."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enterClassContext(mock.patch.dict(os.environ, {"SILOM_DB": f"{cls.d}/silom.db", "SILOM_CONFIG": f"{cls.d}/silom.json", "UCENJE_DB": f"{cls.d}/ucenje.db"}))
        sila(f"{cls.d}/silom.db", NOW)

    def setUp(self):
        super().setUp()
        self.prekidac(False)
        self.enterContext(E.tko("pregled"))
        self.addCleanup(lambda: os.path.exists(f"{self.d}/ucenje.db") and os.remove(f"{self.d}/ucenje.db"))

    def prekidac(self, da):
        with open(f"{self.d}/silom.json", "w", encoding="utf-8") as f:
            json.dump({"prikaz": da}, f)

    def dno(self, lang="hr", now=NOW):
        """What stands at the foot, under "Prikaži sve"."""
        return self.ekran(lang, now).rpartition("</details><div class=ds>")[2]


# ---------- the bets closed by force on the first screen ----------------------------------------------------------------------

class Danas(Podaci):
    def test_after_a_day_with_a_large_hour(self):
        for lang, red, dalje in (
                ("hr", "Oklade zatvorene na silu Otvori Jučer je na jednoj velikoj burzi propalo 113 mil. $ oklada na rast i 24 mil. $ oklada na pad Bitcoina. Običan dan je oko 48 mil. $. U jednom satu "
                       "svaki 11. dolar trgovanja bio je propala oklada, a u običnom manje od pola dolara od 100.", "Koliko daleko može za sedam dana"),
                ("en", "Bets closed by force Open Yesterday $113M of bets on a rise and $24M of bets on a fall of Bitcoin failed on one large exchange. A usual day has about $48M. In a single "
                       "hour one dollar in 11 of all trading was a failed bet, in a usual hour less than half a dollar of 100.", "How far it can go in seven days")):
            h, t = self.ekran(lang), self.vrh(lang)
            self.assertRegex(t, rf"(?s)(?:Svaka točka|Each dot).*{re.escape(red)} {re.escape(dalje)}")            # under the dots, over the range, as in the drawing
            self.assertIn('<a href="/trziste?v=makro#g-likv">', h)
            for x in ZAHVALA:                                                                                      # the licence: once, at the foot, with both links
                self.assertEqual((h.count(x), self.dno(lang).count(x)), (1, 1))
            self.assertEqual(h.count("Hydromancer"), 1)
            self.assertEqual(nalazi("/pregled", re.sub(r"(?:Propale oklade|Failed bets): .*", "", t)), [])
            self.assertNotRegex(t, r"(?i)hyperliquid|\bzbog\b|because|due to|% pada|of the fall")
            self.assertLessEqual(len(t.split()), 200)

    def test_only_the_reader_of_the_preview(self):
        """The credit waits for the owner's word: when everybody gets the new screens and the switch of silom/ is still off, nobody sees this, he neither."""
        for rijec, da, ima in (("pregled", False, True), ("svi", False, False), ("svi", True, True)):
            self.prekidac(da)
            with E.tko(rijec):
                h = self.ekran().split("</style>")[-1]
            self.assertEqual(("Oklade zatvorene na silu" in h, "Hydromancer" in h), (ima,) * 2, (rijec, da))

    def test_no_such_day_no_section_and_no_credit(self):
        def nema(now=NOW):
            h = self.ekran(now=now)
            self.assertNotRegex(h.split("</style>")[-1], "na silu|Hydromancer")
            self.assertIn("Bitcoin i 30 velikih coina", h)
        nema(NOW + DAY)                                                                                            # the archive gives a day at noon of the next one: until then nothing, not an older day
        for f in (lambda p: sila(p, NOW, 40e6), lambda p: open(p, "wb").write(b"nije baza" * 99), lambda p: None):  # a quiet day, a broken file, none
            with mock.patch.dict(os.environ, SILOM_DB=f"{self.d}/{len(os.listdir(self.d))}.db"):
                f(os.environ["SILOM_DB"])
                nema()
        with mock.patch.object(silomstr, "danas", side_effect=ValueError("x"), __name__="danas"), contextlib.redirect_stdout(io.StringIO()):
            nema()


# ---------- the row of Makro --------------------------------------------------------------------------------------------------

class Makro(Z.Baza):
    """The row about failed bets in the owner's copy of the finished page: with the real past, and what the accounts on X wrote under it."""

    def setUp(self):
        from tests import test_silom_stranica_offline as S
        super().setUp()
        SJ.prolaz(Z.dan(21, 9), log=Z.TIHO, pitaj=Z.burza, spavaj=Z.TIHO)
        self.x = S.objave_x(S.LP.cinjenice(path="/nema"), S.MIR, S.LP.citano([]))
        self.M = {"now": S.NOW, "status": {}, "fng": [], "likvidacije": self.x, "hrpe": self.hrpe(), "mjesto": "app"}
        for p in (mock.patch.object(silomstr.time, "time", return_value=Z.dan(28, 9)), mock.patch.object(S.LP, "ucitaj", return_value=self.x), mock.patch("makroinf.xpise.load", return_value=None)):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def hrpe():
        from tests.test_likvidacije_stranice_offline import hrpe
        return hrpe()

    def spremljena(self, da, lang="hr"):
        """The stored page as one reader gets it, his language alone (run_ui._dio)."""
        with open(self.prekidac, "w", encoding="utf-8") as f:
            json.dump({"prikaz": da}, f)
        h = f"<main>{trzisteapp.makro({'M': self.M, 'hr': ({}, None), 'en': ({}, None)})}</main>"
        return run_ui._dio(200, h.encode(), None, True, lang)[1].decode()

    def pregled(self, h, lang="hr", rijec="pregled", **jos):
        d = {"stanje": None, "btc": {"px": 48000}, "silom": {}, "izgledi": None, **jos}
        with mock.patch("ui.ekran.nacin", return_value=rijec):
            with mock.patch.object(danas, "podaci", return_value={**d, "silom": danas._silom(d["btc"])}, __name__="podaci"):
                return danas.trziste(h, lang)

    @staticmethod
    def red(h):
        return danas.REDAK.search(h)[0]

    def test_the_row_is_the_one_everybody_would_see(self):
        """The same row, letter for letter, as with the switch on, but for the credit of the price beside the posts, which goes to the foot; the rest of the page as it was."""
        for lang, prva in (("hr", "Da je Bitcoin 20. prosinca pao 5 %, na jednoj velikoj burzi propale bi oklade na rast"), ("en", "Had Bitcoin fallen 5% on December 20, bets on a rise worth")):
            stara, sve = self.spremljena(False, lang), self.spremljena(True, lang)
            self.assertNotRegex(stara, "zns|Hydromancer")
            nova = self.pregled(stara, lang)
            self.assertEqual(self.red(nova), self.red(sve).replace(makrosit.cg_credit(lang), ""))
            i, j = stara.index(self.red(stara)), nova.index(self.red(nova))
            self.assertEqual((stara[:i], stara[i + len(self.red(stara)):-len("</main>")]), (nova[:j].replace(danas.CSS, ""), nova[j + len(self.red(nova)):nova.rindex("<div class=ds>")]))
            t = tekst(re.sub("</?b>", "", self.red(nova)))
            self.assertIn(prva, t)                                                                                 # the first line of the picture says its day
            self.assertIn({"hr": "Gdje bi oklade propale 20. prosinca", "en": "Where bets would have failed on December 20"}[lang], t)
            self.assertNotIn("g-hrpe", nova)                                                                      # one question, one answer: the ladder leaves, as with the switch on
            self.assertIn("g-hrpe", stara)
            self.assertEqual([nova.count(x) for x in ("Hydromancer", *ZAHVALA)], [1, 1, 1])
            self.assertGreater(nova.index("Hydromancer"), nova.rindex("</details>"))
            self.assertIn(L.red(lang, self.x).replace("\u00a0", " ")[:60], t)                                       # the closed row speaks of today: its line stays that of the posts

    def test_the_credit_of_the_price_stands_once_at_the_foot(self):
        """29.12.: with a present price the row brings its own, and the stored page has one at its foot already when another row needs it too: that made two."""
        for jos in ("", "<p>x</p>"):                                                                               # another row without and with a number of theirs
            redovi = [(k, a, (lambda lang, M, cs: ("Rečenica.", jos + makrosit.cg_credit(lang))) if k == "mood" and jos else fn) for k, a, fn in trzisteapp.REDOVI]
            with mock.patch.object(trzisteapp, "REDOVI", redovi):
                stara = self.spremljena(False)
            cg = makrosit.cg_credit("hr")
            self.assertIn("Data by CoinGecko API", cg)
            self.assertEqual((stara.count(cg), cg in self.red(stara)), (1, not jos))
            for stanje in (None, {"hr": ("Mirno je.", ""), "en": ("It is calm.", "")}):                            # the sentence on top is counted from their prices too
                nova = self.pregled(stara, stanje=stanje)
                self.assertEqual((nova.count(cg), cg in self.red(nova), nova.index(cg) > nova.rindex("</details>"), nova.count("Hydromancer")), (1, False, True, 1), (jos, stanje))
        self.M["likvidacije"] = None
        with mock.patch("likvidacije.podaci.ucitaj", return_value=None):                                           # no posts, no price beside them: no credit
            nova = self.pregled(self.spremljena(False))
        self.assertIn("<section class=zns>", nova)
        self.assertNotIn("CoinGecko", nova)

    def test_who_gets_nothing(self):
        stara = self.spremljena(False)
        self.assertEqual(self.pregled(stara, rijec="svi"), stara)                                                  # everybody has the new screens, the switch is off
        sve = self.spremljena(True)
        self.assertEqual(self.pregled(sve, rijec="svi"), sve)                                                      # it is on: the stored page has the cards and the credit already
        os.remove(self.db)
        self.spremljena(False)
        self.assertEqual(self.pregled(stara), stara)                                                               # before the job's first look

    def test_a_mistake_leaves_the_page_as_it_was(self):
        stara = self.spremljena(False)
        with mock.patch.object(trzisteapp, "likv_pregled", side_effect=ValueError("x"), __name__="likv_pregled"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.pregled(stara), stara)


class Posao(Z.Baza):
    def test_the_job_works_for_the_preview_and_nobody_else_sees_it(self):
        """With the switch off as shipped: one request for Bitcoin's prices, the past poured in; whoever does not ask for the preview reads nothing."""
        with open(self.prekidac, "w", encoding="utf-8") as f:
            f.write('{"prikaz": false}')
        for rijec in ("nitko", "svi"):
            red = []
            with mock.patch("ui.ekran.nacin", return_value=rijec):
                self.assertFalse(silom.radi())
                self.assertTrue(SJ.prolaz(Z.dan(21, 9), log=red.append))                                          # no network in it: Baza would raise
            self.assertEqual((red, os.path.exists(self.db)), (["oklade na silu: isključeno (silom/config.json)"], False))
        pitano = []
        with mock.patch("ui.ekran.nacin", return_value="pregled"):
            self.assertTrue(silom.radi())
            self.assertTrue(SJ.prolaz(Z.dan(21, 9), log=Z.TIHO, pitaj=lambda b: pitano.append(b["req"]["coin"]) or Z.burza(b), spavaj=Z.TIHO))
        self.assertEqual((pitano, SP.citaj(), silomstr.podaci_za({})), (["BTC"], {}, {}))
        self.assertEqual((SP.citaj(pregled=True)["dani"][-1]["dan"], silomstr.podaci_za({}, True)["slika"]["dan"]), ("2026-12-20",) * 2)


# ---------- the market's odds -------------------------------------------------------------------------------------------------

class Izgledi(Podaci):
    def kaze(self, lang="hr", now=PRIJE_FEDA):
        """What stands after the date of the next decision."""
        return self.vrh(lang, now).partition({"hr": "za 13 dana ", "en": "in 13 days "}[lang])[2]

    def test_under_the_next_decision(self):
        izgledi(f"{self.d}/ucenje.db", PRIJE_FEDA - 900)
        self.assertEqual(self.kaze(), "Tržište daje 89 od 100 da će kamata porasti. Prikaži brojke To je cijena oklada, ne naša procjena. Da će porasti: 89 od 100, da će ostati ista: 10, da će pasti: 1. "
                                      "U zadnja 24 sata tim se okladama trgovalo za 183 tis. $.")
        self.assertEqual(self.kaze("en"), "The market sees 89 chances in 100 that the rate will rise. Show the numbers This is the price of bets, not our estimate. That it will rise: 89 in 100, stay the "
                                          "same: 10, fall: 1. $183k of these bets were traded in the last 24 hours.")
        h = self.ekran(now=PRIJE_FEDA)
        blok = h[h.index("Tržište daje"):h.index("</details>", h.index("Tržište daje"))]
        self.assertNotRegex(blok, r"(?i)href|hyperliquid|polymarket|kalshi")                                       # never a link to a place to bet, nor its name
        self.assertIn("ne naša procjena", blok[blok.index("<details class=ds-b>"):])                               # behind "Prikaži brojke"

    def test_the_likeliest_of_the_three(self):
        for rast, isto, pad, kaze, svi in ((.03, .955, .015, "Tržište daje 96 od 100 da će kamata ostati ista.", "porasti: 3 od 100, da će ostati ista: 96, da će pasti: 2."),
                                           (.2, .3, .5, "Tržište daje 50 od 100 da će kamata pasti.", "porasti: 20 od 100, da će ostati ista: 30, da će pasti: 50."),
                                           (.997, .002, .001, "Tržište daje više od 99 od 100 da će kamata porasti.", "porasti: više od 99 od 100, da će ostati ista: manje od 1, da će pasti: manje od 1.")):
            izgledi(f"{self.d}/ucenje.db", PRIJE_FEDA - 900, rast, isto, pad)
            self.assertTrue(self.kaze().startswith(kaze), (self.kaze(), kaze))
            self.assertIn(svi, self.kaze())                                                                        # nobody is sure: never 100, never 0
        rub = {"rast": .995, "isto": .005, "pad": 0.0, "promet": 5e4}                                              # and never by the rounding of a half either
        self.assertIn("Da će porasti: više od 99 od 100, da će ostati ista: manje od 1, da će pasti: manje od 1.", tekst(danas.izgledi(rub, "hr")))
        self.assertIn("That it will rise: over 99 in 100, stay the same: less than 1, fall: less than 1.", tekst(danas.izgledi(rub, "en")))

    def test_no_odds_no_line(self):
        bez = self.kaze()
        self.assertEqual(bez, "")                                                                                  # no database
        for kako in (dict(jaz=.04), dict(promet=9000), dict(pad=None), dict(ts=PRIJE_FEDA - 4 * HR), dict(dan="2027-03-17")):
            izgledi(f"{self.d}/ucenje.db", **{"ts": PRIJE_FEDA - 900, **kako})
            self.assertEqual(self.kaze(), "", kako)
            self.assertIn("27. 1. srijeda Odluka o kamati u SAD-u u 20:00, za 13 dana", self.vrh(now=PRIJE_FEDA))

    def test_an_exchange_that_may_not_stand_in_the_app(self):
        """makrosit/izvori.json: a 0 beside the exchange takes the odds and the closed bets away, with their credit; the next date stays."""
        izgledi(f"{self.d}/ucenje.db", PRIJE_FEDA - 900)
        with prekidaci.samo(hyperliquid={"app": 0}):
            self.assertEqual(self.kaze(), "")
            self.assertIn("27. 1. srijeda Odluka o kamati u SAD-u u 20:00, za 13 dana", self.vrh(now=PRIJE_FEDA))
            self.assertNotRegex(self.ekran().split("</style>")[-1], "na silu|Hydromancer")
        self.assertNotEqual(self.kaze(), "")

    def test_the_next_date_is_another_one(self):
        """On 28 December the jobs report comes first: the decision and its odds stand in the calendar behind the link."""
        izgledi(f"{self.d}/ucenje.db", NOW - 900)
        t = self.vrh()
        self.assertIn("8. 1. petak Objava o zaposlenosti u SAD-u u 14:30, za 11 dana", t)
        self.assertNotIn("Tržište daje", t)

    def vijesti(self, now, lang="hr"):
        """The finished view as its reader gets it, before and after."""
        with contextlib.redirect_stdout(io.StringIO()):
            h = run_ui._dio(200, f"<main>{vijestistr.page_html(now)}</main>".encode(), None, True, lang)[1].decode()
        return h, danas.trziste(h, lang, now)

    def test_among_the_dates_of_vijesti(self):
        izgledi(f"{self.d}/ucenje.db", NOW - 900)
        for lang, red in (("hr", "Odluka američke središnje banke (Fed) o kamati srijeda 27.1. u 20:00, za 30 dana Tržište daje 89 od 100 da će kamata porasti. Prikaži brojke"),
                          ("en", "US central bank (Fed) rate decision Wednesday, Jan 27, 19:00 UTC, in 30 days The market sees 89 chances in 100 that the rate will rise. Show the numbers")):
            prije, h = self.vijesti(NOW, lang)
            self.assertIn(red, tekst(h))
            self.assertNotRegex(prije, "Tržište daje|The market sees|class=ds")
            i = h.index("<div class=ds>")
            j = h.index("</details></div>", i) + len("</details></div>")
            self.assertEqual(h[:i].replace(danas.CSS, "") + h[j:], prije)                                          # nothing else is touched

    def test_after_a_decision_the_odds_are_those_of_the_next(self):
        """For a day the decision that has been stands above the next one."""
        now = FED + HR
        izgledi(f"{self.d}/ucenje.db", now - 900, dan="2027-03-17")
        t = tekst(self.vijesti(now)[1])
        self.assertEqual(t.count("Tržište daje"), 1)
        self.assertLess(t.index("bilo je danas u 20:00"), t.index("srijeda 17.3. u 19:00, za 49 dana Tržište daje"))
        izgledi(f"{self.d}/ucenje.db", now - 900, dan="2027-01-27")                                                # odds that still speak of the one that has been
        prije, h = self.vijesti(now)
        self.assertEqual(h, prije)

    def test_a_page_built_some_minutes_ago(self):
        """The stored page can be from before midnight, or from before the decision: the odds go to the row of their own date or nowhere."""
        dan = FED - 19 * HR                                                                                        # the day of the decision; midnight in Zagreb is an hour earlier
        izgledi(f"{self.d}/ucenje.db", dan - 2 * HR)
        with contextlib.redirect_stdout(io.StringIO()):
            h = run_ui._dio(200, f"<main>{vijestistr.page_html(dan - HR - 300)}</main>".encode(), None, True, "hr")[1].decode()
        self.assertIn("srijeda 27.1. u 20:00, sutra Tržište daje 89 od 100", tekst(danas.trziste(h, "hr", dan - HR + 60)))
        izgledi(f"{self.d}/ucenje.db", FED + 60, dan="2027-03-17")
        with contextlib.redirect_stdout(io.StringIO()):
            h = run_ui._dio(200, f"<main>{vijestistr.page_html(FED - 60)}</main>".encode(), None, True, "hr")[1].decode()
        self.assertIn("danas u 20:00", tekst(h))
        self.assertEqual(danas.trziste(h, "hr", FED + 120), h)                                                     # the odds of March never stand under the decision of today


# ---------- the jobs report, for everybody ------------------------------------------------------------------------------------

class Zaposlenost(unittest.TestCase):
    def setUp(self):
        self.k = [r for r in V.datumi() if r["vrsta"] == "posao"]

    def test_the_dates_of_2027(self):
        """The first Fridays and the two that are not, 8:30 in New York; the learning part has the same days (ucenje/objave.json)."""
        with open(os.path.join(ROOT, "ucenje", "objave.json"), encoding="utf-8") as f:
            o = json.load(f)["datumi"]
        for vrsta, dani in o.items():
            self.assertEqual([time.strftime("%Y-%m-%d", time.gmtime(r["ts"])) for r in V.datumi() if r["vrsta"] == vrsta], [d for d in dani if d >= "2027"], vrsta)
        self.assertEqual([dt.datetime.fromtimestamp(r["ts"], dt.timezone.utc).strftime("%d.%m. %H:%M %a") for r in self.k],
                         ["08.01. 13:30 Fri", "05.02. 13:30 Fri", "05.03. 13:30 Fri", "02.04. 12:30 Fri", "07.05. 12:30 Fri", "04.06. 12:30 Fri", "02.07. 12:30 Fri", "06.08. 12:30 Fri",
                          "03.09. 12:30 Fri", "08.10. 12:30 Fri", "05.11. 12:30 Fri", "03.12. 13:30 Fri"])
        self.assertEqual(vijestistr.full_when(self.k[10]["ts"], "hr"), "petak 5.11. u 13:30")                      # America's clocks go back a week after Europe's

    def test_what_the_app_says_of_them(self):
        ts = self.k[0]["ts"]
        for lang, slijedi, red, pocetna in (
                ("hr", "Objava o zaposlenosti u SAD-u petak 8.1. u 14:30, za 5 dana Takav dan dosad nije bio jasno drukčiji od običnog: cijena Bitcoina najčešće se kretala unutar 3,9 %, a običnog dana "
                       "unutar 3,7 % (45 objava od veljače 2023.).", "Objava o zaposlenosti u SAD-u, petak 8.1. u 14:30, za 5 dana.", "Sljedeće: objava o zaposlenosti u SAD-u, petak 8.1. u 14:30."),
                ("en", "US jobs report Friday, Jan 8, 13:30 UTC, in 5 days So far such a day was not clearly different from an ordinary one: Bitcoin's price typically moved within 3.9%, on an ordinary "
                       "day within 3.7% (45 releases since February 2023).", "US jobs report, Friday, Jan 8, 13:30 UTC, in 5 days.", "Next: US jobs report, Friday, Jan 8, 13:30 UTC.")):
            h = vijestistr.next_html(None, lang, ts - 5 * DAY)
            self.assertIn(slijedi, tekst(h))
            self.assertEqual(vijestistr.next_line(lang, ts - 5 * DAY), red)
            self.assertIn(pocetna, vijestistr.pregled_html(lang, ts - 5 * DAY)[0])
            self.assertEqual(h.count("FY2027-PFEI.pdf"), 1)                                                        # one schedule, one link, the names of both kinds in it

    def test_the_reminder_watches_it_too(self):
        def pise(now, k=None):
            red, con = [], sqlite3.connect(":memory:")
            con.executescript("CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT);" + V.SCHEMA)
            with mock.patch("builtins.print", lambda *a, **kw: red.append(a[0])), mock.patch.object(V, "datumi", return_value=V.datumi() if k is None else [r for r in V.datumi() if r["vrsta"] != k]):
                V._remind(con, now)
            con.close()
            return " ".join(red)
        self.assertEqual(pise(NOW), "")
        self.assertIn("manje od 2 buduća datuma: posao", pise(NOW, "posao"))
        self.assertIn("posao", pise(self.k[-2]["ts"] + 60))                                                        # after 5 November only one is left

    def test_nothing_new_is_sent_and_no_public_page_knows_it(self):
        """The notifications, the posts and the public pages do not read the calendar; the four that do are views of the app."""
        citac, tko = re.compile(r"\bvijestistr\b|makrosit\.vijesti|from makrosit import [^\n]*\bvijesti\b|kalendar\.json"), set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output", "tests")]
            for f in fs:
                if f.endswith(".py"):
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        if citac.search(x.read()):
                            tko.add(os.path.relpath(os.path.join(d, f), ROOT))
        self.assertEqual(tko, {"makrosit/vijesti.py", "makrosit/collect.py", "run_makro.py", "scripts/seed_vijesti_povijest.py",      # the reader, its hourly pass and its command, the measurement
                               "ui/vijestistr.py", "ui/danas.py", "ui/trziste.py", "ui/trzisteapp.py", "ui/pocetna.py",              # Vijesti, the first screens, Tržište
                               "ui/makro_top30.py"})                                                                                # the news of a coin, not the dates: the one of them on the public page
        with open(os.path.join(ROOT, "ui", "makro_top30.py"), encoding="utf-8") as f:
            self.assertEqual(re.findall(r"vijesti\.(\w+)\(", f.read()), ["za_tablicu"])


# ---------- the server --------------------------------------------------------------------------------------------------------

TRAG = (b"zns", b"Hydromancer", "Tržište daje".encode(), b"The market sees", b"na silu", b"closed by force", b"class=ds")


class Kopije(E.Posluzitelj):
    """Nothing of it can reach a stored copy or another reader: the owner before the others and after them, on a real server, with the job's database full and the odds there.
    On the real clock, so nothing here has a date of its own: the hours end with the day before the one in Zagreb (between its midnight and that of UTC too), the picture is
    eight days old."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enterClassContext(mock.patch.dict(os.environ, {"SILOM_DB": f"{cls.d}/silom.db", "UCENJE_DB": f"{cls.d}/ucenje.db"}))
        danas_zg = dt.datetime.fromisoformat(PP.dan_zg(time.time()) + "T00:00:00+00:00")
        cls.slika = (danas_zg - dt.timedelta(days=8)).date().isoformat()
        sila(f"{cls.d}/silom.db", danas_zg.timestamp(), slika=cls.slika)
        cls.fed = next((r["ts"] for r in V.datumi() if r["vrsta"] == "fed" and r["ts"] > time.time() + 60), None)
        if cls.fed:
            izgledi(f"{cls.d}/ucenje.db", time.time() - 60, dan=time.strftime("%Y-%m-%d", time.gmtime(cls.fed)))

    def test_the_owner_alone(self):
        makro, vijesti, ostali = "/trziste?v=makro", "/trziste?v=vijesti", [(u, j) for u in ("", "Ana", "Ivan", "Marko") for j in ("hr", "en")]
        self.assertFalse(silom.prikaz())                                                                           # as shipped
        for prvi in (True, False):
            pagecache.clear()
            with E.tko("pregled"):
                for p in ("/pregled", makro, vijesti, "/trziste"):
                    prije = {} if prvi else {x: self.strana(p, x[0], lang=x[1]) for x in ostali}
                    for j in ("hr", "en"):
                        n = self.strana(p, "Jure", True, j)
                        if p == makro:
                            self.assertEqual((n.count(b"<section class=zns>"), n.count(b"Hydromancer")), (2, 1))
                            self.assertIn(({"hr": "Gdje bi oklade propale ", "en": "Where bets would have failed on "}[j] + L.datum(self.slika, j)).encode(), n)
                        elif p == "/pregled":
                            self.assertEqual((n.count({"hr": "Oklade zatvorene na silu", "en": "Bets closed by force"}[j].encode()), n.count(b"Hydromancer")), (1, 1))
                        elif p == vijesti and self.fed:
                            self.assertEqual(n.count({"hr": "Tržište daje", "en": "The market sees"}[j].encode()), 1)
                        stara = self.strana(p, "Jure", False, j)                                                   # the same man without the cookie
                        self.assertFalse([t for t in TRAG if t in stara], (p, j))
                    for u, j in ostali:
                        b = self.strana(p, u, u != "Marko", j)
                        self.assertFalse([t for t in TRAG if t in b], (p, u, j))
                        self.assertEqual(b, prije.get((u, j), b), (p, u, j))
            self.assertGreater(len(pagecache._store), 10)
            for k, v in pagecache._store.items():
                self.assertFalse([t for t in TRAG if t in gzip.decompress(v[3])], k)

    def test_the_first_screen_leads_to_the_open_row(self):
        with E.tko("pregled"):
            n = self.strana("/pregled", "Jure", True).decode()
            self.assertIn('<a href="/trziste?v=makro#g-likv">Otvori', n)
            m = self.strana("/trziste?v=makro", "Jure", True).decode()
        self.assertEqual(m.count("id=g-likv"), 1)
        self.assertIn('e.closest("details")', m)                                                                   # the page's own script opens the box a link points to


for _ime in dir(E.Posluzitelj):
    if _ime.startswith("test_"):
        setattr(Kopije, _ime, None)                                                                                # those run where they stand


# ---------- the picture -------------------------------------------------------------------------------------------------------

class Preglednik(Podaci):
    """The limits of the new look on the rendered page: the first screen with the two new things, and the cards inside the row of Makro."""

    def slika(self, ime, h):
        put = os.path.join(self.d, ime + ".html")
        with open(put, "w", encoding="utf-8") as f:
            f.write(h.replace("/static/font/", f"file://{ROOT}/ui/static/fonts/").replace("<html lang=hr>", f"<html lang={ime[-2:]}>"))
        return put

    def mjeri(self, *args):
        p = subprocess.run(["node", os.path.join(ROOT, "tests", "ekran_playwright.js"), *args], capture_output=True, text=True, timeout=300, cwd=ROOT)
        if p.returncode and ("Cannot find module" in p.stderr or "Executable doesn't exist" in p.stderr):
            self.skipTest("playwright")
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        return json.loads(p.stdout.strip().splitlines()[-1])

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_the_first_screen(self):
        izgledi(f"{self.d}/ucenje.db", NOW - 900)
        stara = H.page("Pregled", E.STARA[E.STARA.index('<div class="ms-page pg">'):E.STARA.index("</main>")], "/pregled")
        putevi = []
        with mock.patch.object(danas, "_datum", return_value={"vrsta": "fed", "ts": FED}, __name__="_datum"):       # both at once: the longest screen there is
            for j in ("hr", "en"):
                h = self.ekran(j, stara=stara)
                self.assertTrue(("na silu" in h or "by force" in h) and "<details class=ds-b>" in h)
                putevi.append(self.slika(f"nasilu_{j}", ekran.okvir(h.replace("<details class=ds-b>", "<details class=ds-b open>"), "/pregled", j, self.kad)))
        for r in self.mjeri(*putevi):
            with self.subTest(os.path.basename(r["f"]), sirina=r["sirina"], skripte=r["js"]):
                self.assertEqual((r["greske"], r["vuce"], r["van"], r["sudari"], r["crte"], r["okviri"]), ([], r["sirina"], [], [], [], []))
                self.assertGreaterEqual(r["kontrast"], 4.5)
                if r["sirina"] < 700:
                    self.assertLessEqual((r["prvi"], len(r["velicine"])), (160, 6))
                    self.assertLessEqual(len(r["velicine"]), 6)
                    self.assertEqual(r["mali"], [])

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_the_cards_in_the_row(self):
        izgledi(f"{self.d}/ucenje.db", NOW - 900)
        putevi = []
        with mock.patch.object(silomstr.time, "time", return_value=NOW):
            for v, tijelo in (("makro", trzisteapp.makro({"M": {"now": NOW, "status": {}, "fng": [], "likvidacije": None}, "hr": ({}, None), "en": ({}, None)})), ("vijesti", vijestistr.page_html(NOW))):
                H.otvori(f"/trziste?v={v}")
                try:
                    h = H.page("x", f"<h1>{v}</h1>{tijelo}", "/trziste")
                finally:
                    H.otvori(None)
                for j in ("hr", "en"):
                    n = danas.trziste(run_ui._dio(200, h.encode(), None, True, j)[1].decode(), j, NOW)
                    putevi.append(self.slika(f"{v}_{j}", ekran.okvir(n, "/trziste", j)))
        for r in self.mjeri("dio", ".zns-2,.ds", *putevi):
            with self.subTest(os.path.basename(r["f"]), sirina=r["sirina"]):
                self.assertEqual((r["greske"], r["vuce"], r["van"], r["mali"], r["sudari"], r["crtice"], r["zalijepljeni"]), ([], r["sirina"], [], [], [], [], []))
                self.assertGreaterEqual(r["kontrast"], 4.5)
                self.assertLessEqual({int(float(x[:-2])) for x in r["velicine"]}, {12, 14, 16, 18, 28})
                self.assertGreater(r["rijeci"], 20)


class Izvor(unittest.TestCase):
    def test_the_cards_speak_the_letters_of_the_new_look(self):
        self.assertEqual({int(x) for x in re.findall(r"font(?:-size:|:600 )(\d+)px", silomstr.CSS)}, {12, 14, 16, 18, 28})
        for lang in ("hr", "en"):
            for k in ("svaki", "malo_ih"):
                self.assertLessEqual(len(silomstr.TX[lang][k].format(n=20)), 60)                                    # a conclusion is short

    def test_the_views_of_trziste_without_anything_new_are_as_they_were(self):
        with mock.patch.object(danas, "podaci", return_value={"stanje": None, "silom": {}, "izgledi": None}, __name__="podaci"):
            for h in ("<main><p>x</p></main>", f"<main>{trziste.NA_ANALIZU}</main>", "<li><b>Odluka američke središnje banke (Fed) o kamati</b><p class=vj-w>x</p></li>"):
                self.assertEqual(danas.trziste(h, "hr"), h)


if __name__ == "__main__":
    unittest.main()
