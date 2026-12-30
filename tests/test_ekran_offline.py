"""The new screens (28.12., ui/ekran.py, ui/danas.py, makrosit/stanje.py): who sees them, the menu around a page, the one sentence of the day, the first screen and its
limits. Offline: made-up prices, a server on 127.0.0.1 and, where there is one, a browser (tests/ekran_playwright.js)."""
import contextlib
import datetime as dt
import gzip
import hashlib
import http.client
import importlib
import io
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from collections import Counter
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402
from kvaliteta import top20  # noqa: E402
from makrosit import collect as C, stanje as ST  # noqa: E402
from prognoza import posao as FP  # noqa: E402
from projekti import dan as D, podaci as P, serija  # noqa: E402
from veliki import midcap  # noqa: E402
from tests.test_bez_izvora_offline import nalazi  # noqa: E402
from tests.test_boje_teksta_offline import contrast  # noqa: E402
from tests.test_dan_offline import KARTE, NOW, TMP, hod, iso, tekst  # noqa: E402
from ui import danas, danstr, ekran, ekranrijeci, html as H, i18n, novo, pagecache, pocetna, prognozastr, search  # noqa: E402

DAY = 86400
JUCER = iso(0)                       # the last finished day, 27 December 2026; NOW is 28 December at 09:30 in Zagreb
P5 = H.PET_NOVI
SIRINE = (280, 320, 350, 504)       # px of the picture on phones of 320, 360 and 390 and in the column of a laptop
IMENA = {j: prognozastr._imena(j) for j in ("hr", "en")}


def svi(btc, ostali, **jos):
    """The changes of the last day: Bitcoin's, all the others', and of single coins."""
    return hod(seme=4, zadnje={"btc": [btc], **{i: [ostali + .0004 * (n % 5)] for n, i in enumerate(KARTE)}, **{i: [v] for i, v in jos.items()}})


@contextlib.contextmanager
def tko(n):
    """The word in ui/ekran.json, for one test."""
    with tempfile.TemporaryDirectory(dir=TMP) as d, mock.patch.object(ekran, "FILE", os.path.join(d, "ekran.json")):
        with open(ekran.FILE, "w", encoding="utf-8") as f:
            f.write(json.dumps({"tko": n}) if isinstance(n, str) else n[0])
        yield


# ---------- the sentence ------------------------------------------------------------------------------------------------------

class Recenica(unittest.TestCase):
    def kaze(self, r, n, sat=7.5, jucer=JUCER, put=None):
        x = ST.stanje(r, D.racun(n), jucer, sat, IMENA, put)
        return x and (x["kod"], x["smjer"], x["velicina"], x["hr"][0])

    def test_the_rule(self):
        mirno = svi(.001, .001)
        for opis, r, n, sat, jucer, ocekivano in (
                ("everything fell a lot", -.02, svi(-.12, -.13), 7.5, JUCER, ("cijelo", -1, 3, "Jučer je naglo palo cijelo tržište.")),
                ("everything rose", .001, svi(.03, .02), 7.5, JUCER, ("cijelo", 1, 2, "Jučer je poraslo cijelo tržište.")),
                ("Bitcoin alone", -.02, svi(-.10, -.002), 7.5, JUCER, ("bitcoin", -1, 3, "Jučer je padao uglavnom Bitcoin.")),
                ("the others alone", .001, svi(.002, .05), 7.5, JUCER, ("ostali", 1, 3, "Jučer su porasli uglavnom drugi coini.")),
                ("a calm day, a calm night", .001, mirno, 7.5, JUCER, ("miran", 0, 0, "Miran dan. Nema se što objašnjavati.")),
                ("a calm day, an unusual one for one coin", .001, svi(.001, .001, near=.25), 7.5, JUCER, ("neobican", 0, 0, "Miran dan, ali neobičan za NEAR.")),
                ("a calm day, an unusual one for two: never nothing to explain", .001, svi(.001, .001, near=.25, tao=-.25), 7.5, JUCER, ("neobican", 0, 0, "Miran dan, ali neobičan za 2 coina.")),
                ("Bitcoin rose, most of the others fell", .001, svi(.02, -.015), 7.5, JUCER, ("suprotno", 1, 1, "Jučer je Bitcoin rastao, a drugi coini padali.")),
                ("Bitcoin fell, most of the others rose", .001, svi(-.02, .015), 7.5, JUCER, ("suprotno", -1, 1, "Jučer je Bitcoin padao, a drugi coini rasli.")),
                ("a calm day, then a move", -.012, mirno, 7.5, JUCER, ("sada", -1, 1, "Bitcoin je u zadnja 24 sata blago pao.")),
                ("a calm day, then a large one", .033, mirno, 7.5, JUCER, ("sada", 1, 2, "Bitcoin je porastao jače nego u 9 od 10 dana.")),
                ("a calm day, then a very large one", .0436, mirno, 7.5, JUCER, ("sada", 1, 3, "Nagli rast Bitcoina kakav dođe nekoliko puta godišnje.")),
                ("larger than on any day of the year", .09, mirno, 7.5, JUCER, ("sada", 1, 3, "Bitcoin nije ovako porastao u zadnjih 365 dana.")),
                ("both alike, in the morning yesterday", -.09, svi(-.12, -.13), 11.9, JUCER, ("cijelo", -1, 3, "Jučer je naglo palo cijelo tržište.")),
                ("both alike, in the afternoon the last 24 hours", -.09, svi(-.12, -.13), 12, JUCER, ("sada", -1, 3, "Nagli pad Bitcoina kakav dođe nekoliko puta godišnje.")),
                ("the smaller one waits also in the afternoon", -.029, svi(-.12, -.13), 20, JUCER, ("cijelo", -1, 3, "Jučer je naglo palo cijelo tržište.")),
                ("yesterday's prices have not come", .001, svi(-.12, -.13), 7.5, "2026-12-28", ("sada", 1, 0, "Bitcoin zadnja 24 sata miruje.")),
                ("no price of Bitcoin, or an old one", None, svi(-.12, -.13), 7.5, JUCER, None)):
            with self.subTest(opis):
                self.assertEqual(self.kaze(r, n, sat, jucer), ocekivano)
        self.assertIsNone(ST.stanje(.01, {}, JUCER))
        self.assertIsNone(ST.stanje(.01, D.racun(hod(dana=50)), JUCER))              # too short a past has no "usual"

    def test_the_others_were_split(self):
        """Bitcoin alone moved and half of the others went each way: nobody says that they went the other one."""
        n = svi(.03, .004, **{i: -.004 for i in KARTE[:16]})
        x = D.trziste(D.racun(n))
        self.assertTrue(x["btc"] > 0 > x["srednji"] and x["vrsta"] == "bitcoin")
        self.assertEqual(self.kaze(.001, n)[3], "Jučer je rastao uglavnom Bitcoin.")

    def test_a_little_ends_at_three_percent(self):
        """The word stands beside its number: with one of 3 % or more it is not said, whatever is usual for that coin."""
        miran = {"seme": 4, "zadnje": {"btc": [.001]}}
        for b, m, blago in ((-.0119, -.0299, True), (-.0119, -.0301, False), (.0119, .06, False), (.0119, .0119, True)):
            with mock.patch.object(ST, "velicina", return_value=1):
                r = self.kaze(.001, svi(b, m - .0008))[3]
            self.assertEqual(r, f"Jučer je {'blago ' * blago}{'palo' if b < 0 else 'poraslo'} cijelo tržište.", (b, m))
        for r, put, s in ((-.012, None, "blago pao"), (-.012, (100, 97.2, False), "blago pao"), (-.029, (100, 96.9, False), "pao"), (-.029, (103, 97.1, True), "pao"), (.031, None, "porastao")):
            with mock.patch.object(ST, "GRANICE", (.5, 1, 1)):                              # so that all of them have the size 1
                self.assertEqual(self.kaze(r, hod(**miran), put=put)[3], f"Bitcoin je u zadnja 24 sata {s}.", (r, put))

    def test_a_calm_word_needs_a_calm_way(self):
        """Two real mornings of a review. 6 December, 3:00: half a percent up in 24 hours, and in between 9,7 % down in a few hours. 27 November, 18:18: -0,9 %, and 4,7 %
        down. The card under the sentence tells of that fall, so the sentence may not say that nothing happened."""
        mirno = svi(.001, .001)
        for opis, r, put, ocekivano, red in (
                ("6 December", .0049, (45214, 40806, True), ("natrag", -1, 3, "Bitcoin je naglo pao, ali je blizu jučerašnje cijene."), "Pao je 9,7 %, od 45.214 $ do 40.806 $."),
                ("27 November", -.0091, (61630, 58755, True), ("natrag", -1, 3, "Bitcoin je naglo pao, ali je blizu jučerašnje cijene."), "Pao je 4,7 %, od 61.630 $ do 58.755 $."),
                ("up and back, slowly", .007, (78798, 82268, False), ("natrag", 1, 3, "Bitcoin je porastao, ali je blizu jučerašnje cijene."), "Porastao je 4,4 %, od 78.798 $ do 82.268 $."),
                ("more than nothing is left, but little of so large a fall", -.0119, (45214, 40806, True), ("natrag", -1, 3, "Bitcoin je naglo pao, ali je blizu jučerašnje cijene."),
                 "Pao je 9,7 %, od 45.214 $ do 40.806 $."),
                ("a third is left: it fell", -.0119, (100, 96.4, True), ("sada", -1, 1, "Bitcoin je u zadnja 24 sata pao."), None),
                ("under 3 % and not sudden: calm", -.002, (100, 97.1, False), ("miran", 0, 0, "Miran dan. Nema se što objašnjavati."), None)):
            with self.subTest(opis):
                x = ST.stanje(r, D.racun(mirno), JUCER, 7.5, IMENA, put)
                self.assertEqual((x["kod"], x["smjer"], x["velicina"], x["hr"][0]), ocekivano)
                if red:
                    self.assertEqual(x["hr"][1].replace("\u00a0", " "), red)
        self.assertEqual(ST.stanje(.0049, D.racun(mirno), JUCER, 7.5, IMENA, (45214, 40806, True))["en"], ("Bitcoin fell sharply, yet it is near yesterday's price.", "It fell 9.7%, from $45,214 to $40,806."))
        self.assertEqual(self.kaze(.001, mirno, jucer="2026-12-28", put=(100, 96, True))[0], "natrag")                                     # also while yesterday's prices are missing
        self.assertEqual([ST.tiho(p) for p in (None, (100, 102.9, False), (100, 97.1, False), (100, 103.1, False), (100, 96.9, False), (100, 101, True))], [True, True, True, False, False, False])

    def test_the_larger_one_is_told_also_when_it_came_back(self):
        """Yesterday was a small day of the whole market; a fall of 9,7 % in the night is the larger event also when nothing is left of it. After a large day it waits."""
        for n, sat, s in ((svi(-.012, -.013), 7.5, "naglo pao, ali"), (svi(-.12, -.13), 7.5, "naglo palo cijelo"), (svi(-.12, -.13), 12, "naglo pao, ali")):
            self.assertIn(s, self.kaze(.001, n, sat, put=(45214, 40806, True))[3])

    def test_the_sizes(self):
        prije = [k / 1000 for k in range(1, 201)]
        self.assertEqual([ST.velicina(x, prije) for x in (.1, -.1001, .18, .1801, -.196, .1961)], [0, 1, 1, 2, 2, 3])
        self.assertIsNone(ST.velicina(.1, prije[:D.NAJMANJE - 1]))

    def test_the_numbers_under_it(self):
        n = svi(-.103, -.03)
        x, m = ST.stanje(-.02, D.racun(n), JUCER, 7.5, IMENA), D.trziste(D.racun(n))
        self.assertEqual(x["hr"][1].replace("\u00a0", " "), f"Bitcoin −10,3 %, srednji od 30 velikih coina {danstr._z(m['srednji'], 'hr')}.".replace("\u00a0", " "))
        self.assertEqual(x["en"][1].replace("\u00a0", " "), f"Bitcoin −10.3%, the middle one of 30 big coins {danstr._z(m['srednji'], 'en')}.")
        T = D.racun(svi(.001, .001))
        x, god = ST.stanje(.02, T, JUCER, 7.5), [abs(v) for v in T["r"]["btc"][-365:]]
        self.assertEqual(x["hr"][1], f"Toliko ili više pomaknuo se u {sum(v >= .02 for v in god)} od zadnjih 365 dana.")
        # 29.12. (a review, 5 December): "seen a few times a year" stood over "has not moved this much in the last 365 days"
        naj = f"{100 * max(god):.1f}"
        self.assertEqual(ST.stanje(-.9, T, JUCER, 7.5)["en"], ("Bitcoin has not fallen like this in the last 365 days.", f"Before that, its largest move in one day was {naj}%."))
        self.assertEqual(ST.stanje(.9, T, JUCER, 7.5)["hr"], ("Bitcoin nije ovako porastao u zadnjih 365 dana.", f"Prije toga najveći je pomak u jednom danu bio {naj.replace('.', ',')}\u00a0%."))
        for r in (sorted(god)[-2] - 1e-6, max(god)):                                 # one or two days were as large: it does come
            self.assertRegex(" ".join(ST.stanje(r, T, JUCER, 7.5)["hr"]), r"nekoliko puta godišnje\. Toliko ili više pomaknuo se u [12] od")

    def test_for_whom_the_day_was_unusual(self):
        """One coin beside Bitcoin and the middle one; of more the two farthest and how many more there are, the same two the picture names."""
        for jos, hr, en, ids in (
                (dict(near=.25), "Jučer: NEAR +25,0 %, Bitcoin +0,1 %, srednji od 30 velikih coina +0,2 %.", "Yesterday: NEAR +25.0%, Bitcoin +0.1%, the middle one of 30 big coins +0.2%.", ["near"]),
                (dict(near=.25, tao=-.31), "Jučer: Bittensor −31,0 %, NEAR +25,0 %, a Bitcoin +0,1 %.", "Yesterday: Bittensor −31.0%, NEAR +25.0%; Bitcoin +0.1%.", ["tao", "near"]),
                (dict(near=.25, tao=-.31, sol=.2, sky=-.18, ena=.22), "Jučer: Bittensor −31,0 %, NEAR +25,0 % i još 3, a Bitcoin +0,1 %.",
                 "Yesterday: Bittensor −31.0%, NEAR +25.0% and 3 more; Bitcoin +0.1%.", ["tao", "near", "ena", "sol", "sky"])):
            x = ST.stanje(.001, D.racun(svi(.001, .001, **jos)), JUCER, 7.5, IMENA)
            self.assertEqual((x["hr"][1].replace("\u00a0", " "), x["en"][1].replace("\u00a0", " "), x["neobicni"]), (hr, en, ids))
        self.assertEqual(ST.stanje(.001, D.racun(svi(.001, .001)), JUCER, 7.5, IMENA)["neobicni"], [])

    def test_every_sentence_there_is(self):
        """At most 60 letters, also with the longest name of a coin; never why, never what comes next, never what to do."""
        for j, t in ST.TX.items():
            predlosci = [*t["cijelo"], *t["natrag"], *(s for par in t["sada"].values() for s in par), *t["bitcoin"], *t["suprotno"], *t["ostali"], t["miran"], t["neobican"]]
            sve = {s.format(kako=k, tko=i, n=365) for s in predlosci for k in t["kako"] for i in (max(IMENA[j].values(), key=len), f"30 {t['za'][2]}")}
            self.assertEqual(len(sve), 6 + 6 + 1 + 6 + 4 + 2 + 2 + 2 + 2 + 1 + 2)
            for s in sve:
                self.assertLessEqual(len(s), ST.NAJVISE, s)
                self.assertRegex(s, r"^[A-Z].*\.$")
                self.assertNotRegex(s, r"(?i)\b(zbog|jer|razlog|kupi|prodaj|sutra|bit će|moglo|mogao|because|due to|reason|buy|sell|tomorrow|will|could|may)\b")

    def test_pure(self):
        with open(os.path.join(ROOT, "makrosit", "stanje.py"), encoding="utf-8") as f:
            self.assertEqual(re.findall(r"(?m)^\s*(?:from|import) ([\w.]+)", f.read()), ["makrosit.tumac", "projekti", "ui.zakljucci"])


# ---------- the menu ----------------------------------------------------------------------------------------------------------

def upaljeno(h):
    return [a for a in re.findall(r'<a href="([^"]+)" class="on\b', h) if not a.startswith("/jezik")]


class Izbornik(unittest.TestCase):
    def test_the_five_items(self):
        ocekivano = [("/pregled", "Danas"), ("/trziste", "Tržište"), ("/projekti", "Coini"), ("/tokens", "Memecoini"), ("/racun", "Račun")]
        for h in (H.bottom_bar("/pregled", pet=P5), H.side_menu(None, "/pregled", P5).split("<div class=sec-c>")[1].split("</div>")[0]):
            self.assertEqual([(a, tekst(x)) for a, x in re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>', h) if "r-osn" not in a], ocekivano)
            self.assertEqual(upaljeno(h), ["/pregled"])

    def test_the_views(self):
        imena = lambda p: [x for x in re.findall(r"<a [^>]*>([^<]+)</a>", H.red(p, P5))]   # noqa: E731
        self.assertEqual(imena("/tokens"), ["Top 20", "U rasponu", "Skočili", "Influenceri", "Novčanici", "Provjera ruga", "Meme tržište"])
        self.assertEqual(imena("/trziste"), ["Sada", "Prognoza", "Top 30", "Makro", "Vijesti", "Raspoloženje", "Naučeno"])
        self.assertEqual([H.red(p, P5) for p in ("/pregled", "/projekti", "/projekti/eth", "/racun", "/usage", "/trazi")], [""] * 6)
        self.assertIn('href="/kol#makro"', H.red("/trziste", P5))

    def test_every_address_lights_its_item(self):
        for stavka, putevi in {"/pregled": ["/pregled"], "/trziste": ["/trziste", "/kol-makro", "/kol-makro/ime"], "/projekti": ["/projekti", "/projekti/eth"],
                               "/tokens": ["/tokens", "/token/x", "/kol", "/kol/ime", "/kol/analize", "/wallets", "/wallet/x", "/osobe", "/provjera-ruga", "/market", "/strategije", "/ocjena-kvalitete"],
                               "/racun": ["/racun", "/postavke", "/obavijesti", "/vodic", "/pojmovnik", "/novo", "/usage", "/korisnici", "/pravi-trade"]}.items():
            for p in putevi:
                self.assertEqual(upaljeno(H.bottom_bar(p, pet=P5)), [stavka], p)
                self.assertEqual(upaljeno(H.side_menu(None, p, P5)), [stavka], p)
        for p, lit in {"/kol": "/kol", "/wallets": "/wallets", "/osobe": "/wallets", "/provjera-ruga": "/provjera-ruga", "/market": "/market", "/trziste": "/trziste"}.items():
            self.assertEqual(upaljeno(H.red(p, P5)), [lit], p)
        for p, o, lit in (("/trziste", "/trziste?v=prognoza", "/trziste?v=prognoza"), ("/tokens", "/tokens?t=skok", "/tokens?t=skok"),       # which of its views it is only the page knows
                          ("/trziste", "/trziste?v=analiza", "/trziste?v=nauceno")):                                                     # 29.12.: Analiza stands at the foot of Naučeno, no longer in the row
            H.otvori(o)
            try:
                self.assertEqual(upaljeno(H.red(p, P5)), [lit])
            finally:
                H.otvori(None)

    def test_the_overview_loses_nothing(self):
        stari, novi = ({h.replace("/kol#ljestvica", "/kol") for _g, links in x for h, _n in links} for x in (H.PREGLED_SVEGA, H.NOVI["PREGLED_SVEGA"]))
        self.assertEqual(stari - novi, set())
        self.assertEqual([g for g, _l in H.NOVI["PREGLED_SVEGA"]], ["Tržište", "Coini", "Memecoini", "Račun"])
        for g in ("/trziste", "/tokens"):                                               # the views of an item stand in its group, in the same order
            u = dict(H.NOVI["PREGLED_SVEGA"])[{"/trziste": "Tržište", "/tokens": "Memecoini"}[g]]
            self.assertEqual(u[:7], H.NOVI["RED"][g])

    def test_in_english_without_the_translator(self):
        with mock.patch.object(i18n, "_queue") as q:
            for p in ("/pregled", "/trziste", "/projekti", "/tokens", "/kol", "/racun"):
                lijevo, red, dolje, svega, popis, imena = ekran._izbornik(p, "en", None)
                self.assertEqual(re.findall(r"</span>([^<]+)</a>", dolje), ["Today", "Market", "Coins", "Memecoins", "Account"])
                self.assertEqual([x["name"] for x in json.loads(popis)][:4], ["Today", "Market", "Coins", "Memecoins"])
                self.assertEqual(imena, {"/": "Today", "/projekti": "Coins", "/tokens": "Memecoins", "#makro": "Mood"})
                self.assertNotRegex(tekst(lijevo + red + dolje + svega) + " ".join(x["name"] + x["desc"] for x in json.loads(popis)), "[čćžšđ]")
            q.assert_not_called()
        self.assertEqual(i18n.lang(), "hr")

    def test_a_language_that_cannot_be_cut_out_never_takes_the_page_with_it(self):
        """30.12., seen on the live server in the first minutes after a start: the English half of Tržište did not close, so the step that takes it out for a Croatian reader took all
        that stood behind it too, the end of the page and the phone bar. Now such a page stays whole (its style shows one language), and the log says what was found."""
        import run_ui
        strana = lambda en: H.page("Tržište", f'<div class="ms ms-app-hr" lang=hr>hrvatski</div><div class="ms ms-app-en" lang=en>english{en}</div><p>dalje</p>', "/trziste").encode()   # noqa: E731
        with contextlib.redirect_stdout(io.StringIO()) as log:
            cisto = run_ui._dio(200, strana("<div>a</div>"), None, True, "hr")[1].decode()
            self.assertEqual(("english" in cisto, "dalje" in cisto, cisto.count("</main>"), log.getvalue()), (False, True, 1, ""))
            krivo = run_ui._dio(200, strana("<div>a"), None, True, "hr")[1].decode()
        self.assertEqual(("hrvatski" in krivo, "dalje" in krivo, krivo.count("</main>")), (True, True, 1))
        self.assertIn("nav class=bbar", ekran.okvir(krivo, "/trziste", "hr"))
        self.assertRegex(log.getvalue(), r"ui: ms-app-en se ne zatvara \(\d+ znakova, od njega do kraja \d+, div 2/1\): .*ms-app-en.*dalje</p>")
        with contextlib.redirect_stdout(io.StringIO()):                                 # what is not for this reader is cut to the end, as before: a page too short is better than a leak
            tajno = run_ui._dio(200, H.page("x", '<div class="pri-only"><div>tajna</div><p>dalje</p>', "/trziste").encode(), None, False, "hr")[1].decode()
        self.assertNotIn("tajna", tajno)

    def test_what_is_only_for_a_reader_without_scripts_stays_so(self):
        """30.12., seen on the live server: the styles of a view of Tržište go to its front, and those inside <noscript> went with them. Then they held for everybody: the buttons
        Bitcoin, Ethereum, Solana were gone, and all the coins and all the days stood one under the other."""
        bez = "<noscript><style>.hrp-b{display:none}.hrp-c[hidden]{display:block}</style></noscript>"
        stara = H.page("Makro", f"<h1>Makro</h1><p>prvo</p><style>.a{{color:red}}</style>{bez}<style>.b{{color:red}}</style>", "/trziste")
        nova = ekran.okvir(stara, "/trziste", "hr")
        self.assertEqual((nova.count(bez), nova.count(".hrp-b{display:none}")), (1, 1))
        self.assertLess(nova.index("<style>.a{color:red}</style><style>.b{color:red}</style>"), nova.index("<h1"))         # the others still come first
        self.assertEqual((nova.count(".a{color:red}"), nova.count(".b{color:red}")), (1, 1))

    def test_the_news_tell_of_the_menu(self):
        """29.12. (three reviews): two items leave the phone bar and two change their name for everybody, and nothing in the app said so. The entry calls them what the menu calls them, in both
        languages, and the bell brings it by itself."""
        x = next(x for x in novo.items() if x["naslov"].startswith("Novi izgled"))
        imena = [H._ime(h, P5) for h in ("/pregled", "/projekti", "/tokens")] + ["Naučeno"]
        with i18n.jezik("en"):
            for n in imena:
                self.assertIn(n, x["tekst"])
                self.assertRegex(x["tekst_en"], rf"\b{i18n.t(n)}\b")
            self.assertTrue("Tržištu" in x["tekst"] and i18n.t("Tržište") in x["tekst_en"])
        self.assertEqual((x["datum"], [k for k in ("Projekti", "Tokeni", "nfluenceri", "ovčanici", "Prikaži sve") if k not in x["tekst"]]), ("2026-12-30", []))

    def test_a_page_has_one_name(self):
        """29.12.: its heading, the tab of the browser and every link to it say what the menu says, also on the small pages of run_ui (no such page, not for your account, still being
        made), whose links lead to a name that is gone. Other words of the same letters stay."""
        nav = '<script>const W={pg:\'Stranice\',pr:\'Projekti\',tk:\'Tokeni\',kc:\'x\'};let P=["staro"];</script>'
        for lang, staro, novo in (("hr", ("Launchpadi", "Launchpadi u brojkama", "Tokeni", "Makro influenceri", "Projekti"), ("Meme tržište", "Danas", "Memecoini", "Raspoloženje", "Coini")),
                                  ("en", ("Launchpads", "Launchpads in numbers", "Tokens", "Macro influencers", "Projects"), ("Meme market", "Today", "Memecoins", "Mood", "Coins"))):
            stara = STARA.replace("<title>Pregled", f"<title>{staro[0]}").replace('<script>let P=["staro"];</script>', nav)
            h = ekran.okvir(stara.replace("<h1>Pregled</h1>", f'<h1>{staro[1]}</h1><h2>{staro[2]}</h2><a href="/market">{staro[0]}</a><a href="/tokens?t=skok">{staro[2]}</a><a class="kl-back" href="/kol#makro">{staro[3]}</a>'
                                            f'<a class=ms-nat href="/projekti">{staro[4]}</a><a href="/kol">{staro[2]}</a><p><a href=/tokens>← Na tokene</a> <a href=/>Na pregled</a> <a href=/>← Na početnu</a></p>'), "/market", lang)
            t = h[h.index("<main>"):]
            self.assertIn(f"<title>{novo[0]} · MemeSonar", h)
            self.assertIn(f'<h1>{novo[0]}</h1><h2>{staro[2]}</h2><a href="/market">{novo[0]}</a><a href="/tokens?t=skok">{novo[2]}</a><a class="kl-back" href="/kol#makro">{novo[3]}</a>'
                          f'<a class=ms-nat href="/projekti">{novo[4]}</a><a href="/kol">{staro[2]}</a><p><a href=/tokens>← {novo[2]}</a> <a href=/>{novo[1]}</a> <a href=/>← {novo[1]}</a></p>', t)
            self.assertIn(f"pr:'{novo[4]}',tk:'{novo[2]}',kc:'x'", h)

    def test_the_words_of_the_old_look_are_still_the_ones_of_the_pages(self):
        """Every word that is changed for the new look stands in a file that writes a page: a page that says it otherwise one day would silently keep the old one."""
        kod = ""
        for d in ("ui", "makrosit", "league"):
            for f in sorted(os.listdir(os.path.join(ROOT, d))):
                if f.endswith(".py") and f != "ekranrijeci.py":
                    with open(os.path.join(ROOT, d, f), encoding="utf-8") as x:
                        kod += re.sub(r'"\s*\n\s*f?"', "", x.read())
        with open(os.path.join(ROOT, "run_ui.py"), encoding="utf-8") as x:
            kod += re.sub(r'"\s*\n\s*f?"', "", x.read())
        slozeno = r"<[^>]+>|[↑↓→]|: trend | trend \w+,|^>|20 s\."                                 # put together from pieces: looked for on the drawn page (test_the_words_on_the_pages)
        for x in [a for _p, po in ekranrijeci.RIJECI for parovi in po.values() for a, _b in parovi] + [r[0] for _p, redovi in ekranrijeci.PREVEDENO for r in redovi]:
            if not re.search(slozeno, x):
                self.assertIn(x, kod)


# ---------- the switch --------------------------------------------------------------------------------------------------------

class Prekidac(unittest.TestCase):
    def test_the_word(self):
        with open(os.path.join(ROOT, "ui", "ekran.json"), encoding="utf-8") as f:
            self.assertIn(json.load(f)["tko"], ("nitko", "pregled", "svi"))
        for n, x in (("nitko", "nitko"), ("pregled", "pregled"), ("svi", "svi"), ("sve", "nitko"), ("", "nitko"), (("{",), "nitko"), (("[]",), "nitko"), (('{"tko": 1}',), "nitko")):
            with tko(n):
                self.assertEqual(ekran.nacin(), x, n)
        with mock.patch.object(ekran, "FILE", "/nema/ga.json"):
            self.assertEqual(ekran.nacin(), "nitko")

    def test_who_sees(self):
        for n, uloga, k, v in (("pregled", "admin", "cb_novi=1", True), ("pregled", "admin", "cb_s=a==; cb_novi=1; cb_lang=en", True), ("pregled", "admin", "", False), ("pregled", "admin", None, False),
                               ("pregled", "admin", "cb_novi=0", False), ("pregled", "admin", "xcb_novi=1", False), ("pregled", "admin", "cb_novi=11", False), ("pregled", "prijatelj", "cb_novi=1", False),
                               ("pregled", "osnovni", "cb_novi=1", False), ("pregled", None, "cb_novi=1", False), ("nitko", "admin", "cb_novi=1", False), ("svi", "osnovni", "", True), ("svi", None, None, True)):
            with tko(n):
                self.assertIs(bool(ekran.vidi(uloga, k)), v, (n, uloga, k))

    def test_the_cookie(self):
        with tko("pregled"):
            self.assertEqual(ekran.kolacic("admin", "1"), "cb_novi=1; Max-Age=31536000; Path=/; HttpOnly; SameSite=Lax")
            self.assertEqual(ekran.kolacic("admin", "0"), "cb_novi=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax")
            self.assertEqual([ekran.kolacic(u, v) for u, v in (("osnovni", "1"), ("prijatelj", "0"), (None, "1"), ("admin", "2"), ("admin", ""), ("admin", "1; x"))], [None] * 6)
        for n in ("nitko", "svi"):
            with tko(n):
                self.assertIsNone(ekran.kolacic("admin", "1"))

    def test_the_font(self):
        """Three small files and their licence. The rest of the folder (the full fonts of the share cards) is not given out: Posluzitelj."""
        imena = re.findall(r"url\(/static/font/([^)]+)\)", ekran.CSS)
        self.assertEqual((sorted(imena), ekran.CSS.count("font-display:swap")), (sorted(f for f in os.listdir(ekran.FONT) if f.endswith(".woff2")), 3))
        self.assertLess(sum(os.path.getsize(os.path.join(ekran.FONT, f)) for f in imena), 60_000)
        with open(os.path.join(ekran.FONT, "Inter-LICENSE.txt"), encoding="utf-8") as f:
            self.assertRegex(f.read(), r"(?i)SIL Open Font License,? Version 1\.1")


# ---------- the screen --------------------------------------------------------------------------------------------------------

BTC = 49_260                         # Bitcoin on the last finished day of the made-up market
STARA = """<!doctype html><html lang=hr><head><title>Pregled · MemeSonar</title></head><body><header class=top><a class=brand href="/pregled" title="Pregled">x</a>
<form class=srch action=/trazi><span class=si>🔍</span><input id=q><div class=sdrop id=sdrop hidden></div></form></header><div class=shell><aside class=side id=side>stari izbornik</aside>
<main><button id=totop>↑</button><div id=pglab hidden><span>Vidi još</span></div><style>.pg{}</style><div class="ms-page pg"><h1>Pregled</h1><!--pg-open--><!--/pg-open--><section class="bm bm-hr"><div class=zk
style="x"><b>Moglo bi gore</b></div><p>Kartica o okladama</p></section><p class=lt-src>Data by CoinGecko API</p><section class=pg-trio><h2 id=pg-trziste>Tržište</h2><p>Opterećeno</p></section>
<section class=pg-trio><h2>Upravo sada</h2></section><details class=pg-sve id=pg-sve><summary>Prikaži sve</summary><section>Skočili nedavno</section></details><p class=pg-disc>Podaci, ne financijski savjet.</p></div>
<script>1</script></main></div><nav class=bbar>stara traka</nav><dialog class=sve id=sve>stari pregled</dialog><script>let P=["staro"];</script></body></html>"""


class Podaci(unittest.TestCase):
    """The real jobs' databases in a folder of their own, filled once: 31 coins with 500 days and two of the macro page without a card, the ranges of four mornings,
    Bitcoin's hours, the 20 memecoins with a price every ten minutes (18 of the collector's, two of our own)."""

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(dir=TMP)
        cls.addClassCleanup(shutil.rmtree, cls.d, True)
        cls.enterClassContext(mock.patch.dict(os.environ, {f"{k.upper()}_DB": f"{cls.d}/{k}.db" for k in ("projekti", "prognoza", "top20", "makro_sit", "midcap", "dodatni")}))
        cls.enterClassContext(mock.patch.object(C, "DB", f"{cls.d}/makro_sit.db"))
        cls.enterClassContext(mock.patch.object(danstr, "_K", {"v": (None, None)}))
        n = svi(-.12, -.13, zec=.226, near=.111)
        n |= {f"cg:{i}": [(d, p * (1 + x * (d == JUCER))) for d, p in n["sol"]] for i, x in (("monero", .092), ("dogecoin", .9))}
        with contextlib.closing(sqlite3.connect(f"{cls.d}/projekti.db")) as con, con:
            con.executescript(P.SCHEMA + serija.SCHEMA)
            con.executemany("INSERT INTO serija VALUES (?,?,?,NULL,NULL)", [(i, d, p * BTC / n["btc"][-1][1]) for i, red in n.items() for d, p in red])
        for k in range(-3, 1):
            FP.prolaz(NOW + k * DAY, log=lambda *a: None)
        cls.dan = NOW // DAY - 1
        with contextlib.closing(top20.connect(f"{cls.d}/top20.db")) as con, con:
            top20.sjeme(con)
        ms = [r["mint"] for r in top20.popis()]
        for ime, moji in (("midcap", ms[2:]), ("dodatni", ms[:2])):
            with contextlib.closing(midcap.connect(f"{cls.d}/{ime}.db")) as con, con:
                for m in moji:
                    k = ms.index(m)
                    con.execute("INSERT INTO tokens (mint, id, member) VALUES (?,?,1)", (m, k + 1))
                    con.executemany("INSERT INTO snap (id, ts, px) VALUES (?,?,?)", [(k + 1, ts, cls.meme(k, ts)) for ts in range((cls.dan - 1) * DAY, NOW, 600)])

    @classmethod
    def meme(cls, k, ts):
        """The price of the k-th memecoin: 1 until yesterday began, yesterday seven of them rose; in the hours after midnight those fell under it and all the others rose."""
        return 1 if ts < cls.dan * DAY else 1 + .1 * (k < 7) if ts < (cls.dan + 1) * DAY else .9 if k < 7 else 1.2

    def setUp(self):
        self.sat(NOW - 90)

    def sql(self, baza, q, *a):
        with contextlib.closing(sqlite3.connect(f"{self.d}/{baza}.db")) as con, con:
            return con.execute(q, a).fetchall()

    def sat(self, ts, px=BTC, chg=-.02, izvori=("hyperliquid",), hod=None, **jos):
        """The stored report of an hour: the last 24 closes go in a line from the price a day ago to today's; the lowest and the highest price are theirs, and there was
        no sudden move, unless `jos` says so (None: a report from before the two were in it)."""
        sat = int(ts // 3600)
        pts = [[(sat - 23 + k) * 3600, (hod or (lambda u: px / (1 + chg) * (1 - u) + px * u))((k + 1) / 24)] for k in range(24)]
        svi_ = [[(sat - 24) * 3600, px / (1 + chg)], *pts]
        d = {"ts": int(ts), "price": px, "chg24": chg, "pts": pts, "mv": None, "lo24": min(svi_, key=lambda x: x[1]), "hi24": max(svi_, key=lambda x: x[1]), "_iz": izvori, **jos}
        with contextlib.closing(C.connect(f"{self.d}/makro_sit.db")) as con, con:
            con.execute("DELETE FROM snap")
            con.execute("INSERT INTO snap (ts, src, ok, data) VALUES (?,'btcminuta',1,?)", (int(ts), json.dumps({k: v for k, v in d.items() if v is not None})))

    def ekran(self, lang="hr", now=NOW, stara=STARA):
        html, self.kad = danas.stranica(stara, lang, now)
        return html

    def vrh(self, lang="hr", now=NOW):
        """What stands above "Prikaži sve", as words."""
        return tekst(re.sub("<title>.*?</title>", "", self.ekran(lang, now).split("<div class=ds>")[1].split("<details class=ds-sve")[0]))


class Danas(Podaci):
    def test_from_top_to_bottom(self):
        t = self.vrh()
        x = prognozastr.P.citaj(NOW)["rasponi"]["btc"][7]
        lo, hi = (prognozastr.cijena(x[k], "hr").replace("\u00a0", " ") for k in ("lo", "hi"))
        red = ["Jučer je naglo palo cijelo tržište. Bitcoin −12,0 %, srednji od 30 velikih coina −12,9 %.", "Bitcoin 49.260 $ −2,0 % u 24 sata", "jučer u 9:28", "sada", "Bitcoin i 30 velikih coina jučer Svi", "0",
               "Bitcoin −12,0 %", "Zcash +22,6 %", "NEAR +11,1 %", "Svaka točka je jedan coin: lijevo pad, desno rast. Dodirni je za više. Srednji: pola je prošlo bolje, pola lošije.", "Koliko daleko može za sedam dana", "Bitcoin jučer na kraju dana: 49.260 $", lo, hi,
               "Kamo će cijena, gore ili dolje, ne znamo.", "Što dolazi Kalendar", "8. 1. petak Objava o zaposlenosti u SAD-u u 14:30, za 11 dana", "Jučer je poraslo 7 od 20 memecoina koje smo izmjerili."]
        i = 0
        for s in red:
            self.assertIn(s, t[i:])
            i = t.index(s, i) if s not in ("Zcash +22,6 %", "NEAR +11,1 %") else i
        self.assertEqual(self.kad, ("ponedjeljak 28.\u00a012. u 9:28", False))
        en = self.vrh("en")
        for s in ("The whole market fell sharply yesterday. Bitcoin −12.0%, the middle one of 30 big coins −12.9%.", "Bitcoin $49,260 −2.0% in 24 hours", "Bitcoin and 30 big coins yesterday All", "Zcash +22.6%",
                  "Bitcoin at the end of yesterday: $49,260", "Jan 8 Friday US jobs report at 13:30 UTC, in 11 days", "7 of the 20 memecoins we measured rose yesterday."):
            self.assertIn(s, en)
        self.assertEqual(self.kad, ("Monday, Dec\u00a028, 8:28 UTC", False))

    def test_the_card_of_bitcoin_is_drawn_for_this_visit(self):
        """29.12.: the stored page brings the card of the old look, which can speak of another move than the sentence above it (ui/btcminuta.novi_html, its own tests). On Danas it stands in the
        fold, on Sada under the sentence; a card that cannot be drawn leaves the stored one."""
        sada = '<main><section class=ms-sum>x</section><section class="bm bm-hr">Kartica o okladama</section></main>'
        with mock.patch.object(danas, "kartica", side_effect=lambda h, lang, now: h.replace("Kartica o okladama", f"NOVA {lang} {now}")):
            for lang in ("hr", "en"):
                h = self.ekran(lang)
                self.assertIn(f"NOVA {lang} {NOW}", h[h.index("<details class=ds-sve"):])
                h = danas.trziste(sada, lang, NOW)
                self.assertLess(h.index("<h2>"), h.index(f"NOVA {lang} {NOW}"))
        def pukne(html, lang, now):
            raise KeyError("range")
        with mock.patch.object(danas, "kartica", pukne), contextlib.redirect_stdout(io.StringIO()):
            self.assertIn("Kartica o okladama", self.ekran())
            self.assertIn("Kartica o okladama", danas.trziste(sada, "hr", NOW))

    def test_one_voice(self):
        """Never a direction, a cause, an advice, a source or a promise of data; the licence credit once, at the foot; both languages without a letter of the other."""
        for lang in ("hr", "en"):
            h = self.ekran(lang)
            i = h.index("<div class=ds>")
            novo = h[i:h.index("<details class=ds-sve")] + h[h.index("</details><div class=ds>"):h.index("</main>")]
            t = tekst(re.sub("<title>.*?</title>", "", novo))
            self.assertNotRegex(t, r"(?i)moglo bi|\bzbog\b|\bjer\b|savjetuje|kupi|prodaj|priprema|učitaj|because|due to|\bbuy\b|\bsell\b|↑|↓|binance|bybit|okx")
            self.assertEqual(nalazi("/pregled", t.replace("Data by CoinGecko API", "")), [])
            self.assertEqual(h.count("Data by CoinGecko API"), 1)
            if lang == "en":
                self.assertNotRegex(t, "[čćžšđČĆŽŠĐ]")
        self.assertNotIn("Moglo bi", self.ekran())
        self.assertNotIn("http-equiv", self.ekran(stara=STARA.replace("<head>", '<head><meta http-equiv="refresh" content="8">')))

    def test_the_fold_keeps_the_rest_of_todays_page(self):
        h = self.ekran()
        sve = h[h.index("<details class=ds-sve"):h.index("</details><div class=ds>")]
        for s in ("Kartica o okladama", "Upravo sada", "Skočili nedavno", "Podaci, ne financijski savjet.", "<script>1</script>"):
            self.assertIn(s, sve)
        for s in ("Moglo bi", "Opterećeno", "<h1>Pregled", "lt-src", "pg-sve", "<details class=ds-sve open"):
            self.assertNotIn(s, sve)
        self.assertEqual((h.count("<main>"), h.count("</main>"), h.count("id=pglab"), h.count("<h1")), (1, 1, 1, 1))
        for oznaka in ("div", "details", "section", "p", "b", "span"):
            self.assertEqual(len(re.findall(rf"<{oznaka}\b", h)), h.count(f"</{oznaka}>"), oznaka)
        self.assertIn("<title>Danas · MemeSonar", h)
        bez = self.ekran(stara=STARA[:STARA.index("<style>.pg")] + "<h1>Stranica se trenutno slaže</h1>" + STARA[STARA.index("</main>"):])       # no finished page of today's look yet
        self.assertNotIn("ds-sve>", bez.split("</style>")[-1])
        self.assertNotIn("Stranica se trenutno", bez)
        self.assertIn("Jučer je naglo palo cijelo tržište.", bez)

    def test_real_money_stands_first_as_now(self):
        crta = '<a class="pg-open" href="/pravi-trade">Otvoreno pravim novcem: 1 pozicija</a>'
        for stara in (STARA, STARA.replace('<div class="ms-page pg"><h1>Pregled</h1><!--pg-open--><!--/pg-open-->', "<!--pg-open--><!--/pg-open-->")):
            h = self.ekran(stara=stara.replace("<!--pg-open--><!--/pg-open-->", f"<!--pg-open-->{crta}<!--/pg-open-->"))
            self.assertEqual((h.count(crta), h.split("<div class=ds>")[1].startswith("<!--pg-open-->" + crta)), (1, True))

    def test_a_price_that_is_old(self):
        for sati, recenica, kada, cijena in ((1.9, True, "ponedjeljak 28.\u00a012. u 7:36", True), (2, False, "podaci su od 28.\u00a012. u 7:30", True), (23.9, False, "podaci su od 27.\u00a012. u 9:36", True), (24, False, None, False)):
            self.sat(NOW - sati * 3600)
            t = self.vrh()
            self.assertEqual(("Jučer je naglo palo" in t, self.kad and self.kad[0], "49.260 $ −2,0 %" in t), (recenica, kada, cijena), sati)
            self.assertEqual("sada" in t.split("Bitcoin i 30")[0], recenica, sati)
            self.assertIn("Bitcoin i 30 velikih coina jučer", t)
            self.assertEqual("Cijene Bitcoina trenutačno nema." in t, not cijena, sati)
        self.sat(NOW - 3 * 3600)
        self.vrh("en")
        self.assertEqual(self.kad, ("data from Dec\u00a028, 5:30 UTC", True))

    def test_a_price_from_an_exchange_without_permission_is_none(self):
        for izvori in (None, ("binance",), ("hyperliquid", "binance"), ("coinbase",)):       # None: a row from before the sources were written beside it
            self.sat(NOW - 60, izvori=izvori)
            t = self.vrh()
            self.assertFalse("u 24 sata" in t or "Jučer je naglo palo" in t, izvori)
            self.assertIsNone(self.kad)

    def test_the_line_of_the_day(self):
        """A calm day is a flat line in a frame of 6 %; a larger move stretches the frame and the chart says so."""
        def crta(chg, hod=None):
            self.sat(NOW - 90, chg=chg, hod=hod)
            h = self.ekran()
            y = [float(p.split()[1]) for p in re.search(r'vector-effect=non-scaling-stroke d="M([^"]+)"', h)[1].split("L")]
            return max(y) - min(y), min(y), max(y), "raspon grafa" in h, "inače 6\u00a0%" in h
        puno = danas.DNO - danas.VRH
        visina, gore, dolje, pise, _ = crta(.01)
        self.assertAlmostEqual(visina, puno * .01 / danas.OKVIR, delta=.4)
        self.assertAlmostEqual(gore + dolje, danas.VRH + danas.DNO, delta=.3)                   # in the middle of the frame
        self.assertFalse(pise)
        self.assertFalse(crta(.055)[3])
        self.assertFalse(crta(.058)[3])                                                         # stretched to 6,1 %: "raspon grafa 6 %, inače 6 %" says nothing
        for chg in (.07, -.12, .4, -.35):
            visina, gore, dolje, pise, inace = crta(chg)
            self.assertTrue(pise and inace and gore >= danas.VRH and dolje <= danas.DNO and visina > .85 * puno, (chg, visina))
        n = re.search(r'data-n="([^"]+)"', self.ekran())[1].split(";")
        self.assertEqual((n[0].split("|")[3], n[-1].split("|")[2:]), ("jučer u 9:28", ["49.260\u00a0$", "danas u 9:28"]))

    def test_the_lowest_price_is_the_lowest_one(self):
        """5 December, 8:18: the closes of the hours end at 43.392 $, the price fell to 41.717 $ in one of them. That number stands there, the line goes down to it, and a
        finger on it says that only its hour is known. The same number as in the card "Bitcoin u minuti" on the same page."""
        crash = (NOW - 90) // 3600 * 3600 - 10 * 3600                                               # the hour from 23:00 to midnight in Zagreb
        self.sat(NOW - 90, px=44925, chg=-.127, hod=lambda u: 51460 - 8068 * min(1, u * 1.7) + 1533 * max(0, u - .6) * 2.5, lo24=[crash, 41717], hi24=[crash - 9 * 3600, 52750],
                 mv={"sign": -1, "t0": crash - 6 * 3600, "p0": 50684, "t1": crash, "p1": 41717, "pct": 41717 / 50684 - 1, "kept": .64})
        for lang, naziv, kada in (("hr", "najniže 41.717 $", "jučer oko 23:30"), ("en", "lowest $41,717", "yesterday ~22:30")):
            h = self.ekran(lang)
            n = [x.split("|") for x in re.search(r'data-n="([^"]+)"', h)[1].split(";")]
            najnize = max(n, key=lambda x: float(x[1]))
            self.assertEqual((najnize[2].replace("\u00a0", " ").strip("$ "), najnize[3]), (naziv.strip("najniželowest $"), kada))
            self.assertIn(naziv, tekst(h))
            self.assertRegex(tekst(re.sub('aria-label="([^"]+)"', r">\1<", h)), r"najniže 41\.717 \$, najviše 52\.750 \$" if lang == "hr" else r"lowest \$41,717, highest \$52,750")
            self.assertEqual(float(re.search(r"<i class=ds-o style='left:[\d.]+%;top:([\d.]+)px'", h)[1]), float(najnize[1]))      # the ring lies on the line
        for jos in (dict(lo24=None, hi24=None), dict(lo24=None, hi24=None, mv={"sign": -1, "t0": crash, "p0": 50684, "t1": crash, "p1": 41717, "pct": -.177, "kept": .64})):
            self.sat(NOW - 90, px=44925, chg=-.127, **jos)                                            # a report from before the two: no number rather than a wrong one
            self.assertNotRegex(self.vrh(), "najniže|najviše")

    def test_the_farthest_price_has_the_name(self):
        """What stands out on the line is named: the price farthest from the one 24 hours ago, also when the day ended on the other side of it. A calm day names nothing."""
        for chg, hod, natpis in ((-.005, lambda u: BTC * (1.005 + .045 * (.3 < u < .5)), "najviše 51.723 $"), (.005, lambda u: BTC * (.995 - .045 * (.3 < u < .5)), "najniže 46.797 $"),
                                 (.004, None, None), (-.02, None, None)):
            self.sat(NOW - 90, chg=chg, hod=hod)
            t = self.vrh()
            self.assertEqual(re.findall(r"naj(?:niže|više) [\d.]+ \$", t), [natpis] if natpis else [], chg)
            self.assertEqual("ds-o" in self.ekran().split("</style>")[-1], bool(natpis))
        # 4 December, 8:19: ten percent down, and the sudden move the card tells of is the rise in between. The line names the bottom, not the end of that rise
        sat = (NOW - 90) // 3600 * 3600
        self.sat(NOW - 90, px=51208, chg=-.101, lo24=[sat - 19 * 3600, 50823], hi24=[sat - 24 * 3600, 57105],
                 mv={"sign": 1, "t0": sat - 18 * 3600, "p0": 51405, "t1": sat - 15 * 3600, "p1": 55055, "pct": .071, "kept": -.05})
        self.assertEqual(re.findall(r"naj(?:niže|više) [\d.]+ \$", self.vrh()), ["najniže 50.823 $"])

    def test_two_names_near_each_other(self):
        """The farthest price at the left edge has its own name, so the first one stands on the other side of the line; where the axis leaves it no room there, nowhere."""
        ime = lambda: re.findall(r"<b style='left:0;(top|bottom):", self.ekran())                    # noqa: E731
        brdo, dol = (lambda k: lambda u: BTC * (1 + k * (.05 < u < .2)))(.035), (lambda k: lambda u: BTC * (1 + k * (.05 < u < .2)))(-.035)
        for chg, hod, gdje in ((-.004, brdo, ["top"]), (.004, brdo, ["top"]), (.004, dol, ["bottom"]), (-.004, dol, ["bottom"]), (.03, lambda u: BTC * (1 + .035 * (.05 < u < .2)), [])):
            self.sat(NOW - 90, chg=chg, hod=hod)
            self.assertEqual(ime(), gdje, chg)
            self.assertRegex(self.vrh(), "najviše|najniže")

    def test_the_days_are_the_readers(self):
        """"Yesterday" is counted from the reader's clock, not from the data's: right after midnight the hours of the evening are yesterday's, and old data says its date."""
        ponoc = int(dt.datetime(2026, 12, 28, 23, tzinfo=dt.timezone.utc).timestamp())             # in Zagreb
        lijevo = lambda h: [tekst(x) for x in re.findall(r"<p class=ds-x><span>(.*?)</span>.*?<span>(.*?)</span></p>", h)[0]]   # noqa: E731
        prst = lambda h: [x.split("|")[3].replace("\u00a0", " ") for x in re.search(r'data-n="([^"]+)"', h)[1].split(";")]   # noqa: E731
        self.sat(ponoc - 42 * 60)
        h = self.ekran(now=ponoc + 20 * 60)                                                          # the report of 23:18, read at 0:20
        self.assertEqual(lijevo(h), ["27. 12. u 23:18", "sada"])
        self.assertEqual((prst(h)[1], prst(h)[-2], prst(h)[-1]), ("jučer u 1:00", "jučer u 23:00", "jučer u 23:18"))
        h = self.ekran("en", ponoc + 20 * 60)                                                        # 23:20 UTC: for this reader it is still the same day
        self.assertEqual((lijevo(h), prst(h)[-1]), (["yesterday 22:18", "now"], "today 22:18"))
        self.sat(ponoc + 18 * 60)
        h = self.ekran("en", ponoc + 80 * 60)                                                        # 0:20 UTC: now it is yesterday for him too
        self.assertEqual((lijevo(h), prst(h)[-1]), (["Dec 27, 23:18", "now"], "yesterday 23:18"))
        self.sat(NOW - 12 * 3600)                                                                    # half a day old, at 9:30: the right end is not "today at 21:30"
        self.assertEqual((lijevo(self.ekran()), lijevo(self.ekran("en"))), (["26. 12. u 21:30", "27. 12. u 21:30"], ["Dec 26, 20:30", "Dec 27, 20:30"]))
        self.assertEqual(self.kad, ("data from Dec\u00a027, 20:30 UTC", True))
        self.assertNotRegex(" ".join(prst(self.ekran())), "danas|jučer")

    def test_the_dots(self):
        """Bitcoin and the 30 projects, and nobody else: the prices of the coins without a card ("cg:monero") stand in the same table."""
        self.assertIn(("cg:monero",), self.sql("projekti", "SELECT DISTINCT id FROM serija"))
        x = D.trziste(D.racun(serija.cijene()))
        h = self.ekran()
        self.assertNotIn("cg:", h)
        svg = re.search(r"<svg class=ds-t.*?</svg>", h)[0]
        poveznice = dict(re.findall(r'<a href="([^"]+)" tabindex=-1><circle [^>]*><title>([^<]+)</title>', svg))
        self.assertEqual(set(poveznice), {"/trziste", *(f"/projekti/{i}" for i in KARTE)})                          # Bitcoin's page is the market
        self.assertEqual(svg.count("<circle"), 31)
        self.assertEqual((poveznice["/projekti/near"], poveznice["/trziste"].partition(" ")[0]), (f"NEAR {danstr._z(x['svi']['near'], 'hr')}", "Bitcoin"))
        self.assertEqual(len(re.findall(r'fill=var\(--fg\)><title>Bitcoin', svg)), 1)
        self.assertTrue(all(0 <= float(a) <= 100 for a in re.findall(r'(?:cx|x)="([\d.]+)%"', svg)))
        visina = float(re.search(r'height="(\d+)"', svg)[1])
        self.assertTrue(all(0 <= float(a) <= visina for a in re.findall(r'(?:cy|y)="([\d.]+)"', svg)))
        self.assertEqual([i for i in (*IMENA["hr"].values(),) if f">{i}</text>" in svg], ["NEAR", "Zcash"])       # the two farthest from the middle one
        for i, ime in (("/projekti/near", "NEAR"), ("/projekti/zec", "Zcash"), ("/trziste", "Bitcoin −12,0\u00a0%")):   # a name is a part of the link of its dot
            self.assertRegex(svg, rf'<a href="{i}" tabindex=-1>(?:(?!</a>).)*>{ime}</text>')

    def tocke(self, svi_, neobicni=(), lang="hr"):
        """The picture of a day with these changes: (its svg, {name: [(left, right, top, bottom) px at the width W for W in SIRINE]}, the dots and the lines the same way)."""
        x = {"dan": JUCER, "btc": svi_["btc"], "srednji": 0, "n": len(svi_) - 1, "svi": svi_}
        svg = re.search(r"<svg class=ds-t.*?</svg>", danas._coini({"dan": x, "now": NOW, "stanje": {"neobicni": neobicni}}, lang))[0]
        tekstovi, kugle, crte = [], [], []
        for a, y, dx, sidro, jako, t in re.findall(r'<text x="([\d.]+)%" y="(-?\d+)"(?: dx=(-?\d+))? text-anchor=(\w+) (font-weight=600 )?fill="[^"]+">([^<]+)</text>', svg):
            w = 2 + 7 * len(t) if jako else 3 + 6.7 * len(t)                                           # more than the font needs (measured: at most 7.3 and 6.8 a letter)
            tekstovi.append((t, [(x0, x0 + w, float(y) - 9, float(y) + 2) for x0 in (W * float(a) / 100 + float(dx or 0) - w * {"start": 0, "middle": .5, "end": 1}[sidro] for W in SIRINE)]))
        for a, y, r, t in re.findall(r'<circle cx="([\d.]+)%" cy="([\d.]+)" r=([\d.]+)[^>]*><title>([^<]+) [^ ]+</title>', svg):
            kugle.append((t, [(W * float(a) / 100, float(y), float(r)) for W in SIRINE]))
        for a, y1, y2, boja in re.findall(r'<line x1="([\d.]+)%" x2="[\d.]+%" y1="(-?\d+)" y2="(-?\d+)" stroke="var\(--(\w+)\)"/>', svg):
            crte.append((boja, [(W * float(a) / 100, *sorted((float(y1), float(y2)))) for W in SIRINE]))
        return svg, tekstovi, kugle, crte

    def cisto(self, svi_, neobicni=(), imena=2):
        """Nothing covers anything, at every width: no two words, no word and dot, no line and word, no line to a name and the dot of another coin. The names, the farther one
        of the two first, when asked for."""
        svg, tekstovi, kugle, crte = self.tocke(svi_, neobicni)
        nazivi = {v: k for k, v in IMENA["hr"].items()}
        ime = [nazivi[t] for t, _r in tekstovi if t in nazivi]
        self.assertEqual(len(ime), imena)
        self.assertEqual([t for t, _r in tekstovi].count("0"), 1)                                      # the middle of the scale is always written
        for k, W in enumerate(SIRINE):
            t, c, l = [(n, r[k]) for n, r in tekstovi], [(n, r[k]) for n, r in kugle], [(n, r[k]) for n, r in crte]
            for n, (a, b, o, d) in t:
                self.assertTrue(a > -9 and b < W + 9, (W, n))                                          # the page leaves 20 px on each side
                self.assertEqual([m for m, (e, f, g, h) in t if m != n and a < f and e < b and o < h and g < d], [], (W, n))
                self.assertEqual([m for m, (x, y, r) in c if a - r < x < b + r and o + 1 - r < y < d - 1 + r], [], (W, n))
                self.assertEqual([m for m, (x, y1, y2) in l if a < x < b and y1 < d - 2 and y2 > o + 2], [], (W, n))
            for boja, (x, y1, y2) in l[1:]:                                                            # the first one is the line of zero, behind the dots
                dirnute = [m for m, (e, y, r) in c if abs(e - x) < r - .5 and y1 < y - 1 and y2 > y + 1]
                self.assertEqual([m for m in dirnute if boja != "fg" or m != "Bitcoin"], [], W)
        return ime

    def test_nothing_covers_a_name(self):
        """The two farthest coins on the same side, as on every third day: 12 December (both at +5 %), the 4th, the 24th, and a hundred made-up days."""
        osnova = {"btc": .001, **{i: -.02 + .0014 * k for k, i in enumerate(KARTE)}}
        for jos, prva in ((dict(xlm=.053, gram=.052), {"xlm"}), (dict(avax=.23, ena=.214), {"avax", "ena"}), (dict(zec=-.31, ondo=-.29), {"zec", "ondo"}), (dict(near=.11, zec=.226), {"near", "zec"}),
                          (dict(pump=.14, zec=.135, lit=.117), {"pump"})):
            self.assertLessEqual(prva, set(self.cisto({**osnova, **jos})), jos)
        r = random.Random(7)
        for _ in range(100):
            m, s = r.gauss(0, .02), r.choice((.01, .02, .04, .07))
            self.cisto({"btc": m + r.gauss(0, .02), **{i: max(-.6, r.gauss(m, s) * r.choice((1, 1, 1, 2.5))) for i in KARTE}})

    def test_a_calm_day_names_whom_it_was_unusual_for(self):
        """The sentence says "Miran dan, ali neobičan za TRON.": TRON has its name on the picture, though it moved only 2 % and stands among the others."""
        dan_ = {"btc": .001, **{i: -.012 + .0009 * k for k, i in enumerate(KARTE)}, "trx": .02, "lit": -.109, "ray": -.047}
        self.assertEqual(set(self.cisto(dan_)), {"lit", "ray"})
        self.assertEqual(set(self.cisto(dan_, ["trx"])), {"lit", "trx"})
        self.assertEqual(set(self.cisto({**dan_, "zec": .08}, ["zec", "trx"])), {"zec", "trx"})

    def test_half_of_the_coins_without_a_price(self):
        """Without yesterday's price of half of them the last day that is whole stands there, with its date; when half of them have none at all, the others stand
        there and are counted. Nothing is said of a market nobody has seen."""
        for ostaje, samo_jucer, naslov in ((14, True, "Bitcoin i 30 velikih coina 26. 12."), (14, False, "Bitcoin i 14 velikih coina jučer"), (5, False, "Bitcoin i 5 velikih coina jučer"), (4, False, None)):
            shutil.copy(f"{self.d}/projekti.db", f"{self.d}/pola.db")
            self.sql("pola", f"DELETE FROM serija WHERE dan{'=' if samo_jucer else '<='}? AND id IN ({','.join('?' * (30 - ostaje))})", JUCER, *KARTE[ostaje:])
            with mock.patch.dict(os.environ, PROJEKTI_DB=f"{self.d}/pola.db"):
                t = self.vrh()
            if naslov:
                self.assertIn(naslov, t)
            else:
                self.assertNotIn("velikih coina", t)
            self.assertNotIn("cijelo tržište", t)
            self.assertIn("Bitcoin je u zadnja 24 sata blago pao.", t)

    def test_a_day_that_ended_long_ago(self):
        """Without the prices of yesterday the dots carry the date of their day; three days later they are gone."""
        t = self.vrh(now=NOW + DAY)
        self.assertIn("Bitcoin i 30 velikih coina 27. 12.", t)
        self.assertNotIn("velikih coina jučer", t)
        self.assertNotIn("velikih coina", self.vrh(now=NOW + 3 * DAY))

    def test_the_range_is_hidden_when_the_forecast_hides_it(self):
        self.assertIn("Koliko daleko može za sedam dana", self.vrh())
        with mock.patch.object(prognozastr, "_vidljivi", return_value=[30]):
            self.assertNotIn("Koliko daleko", self.vrh())

    def test_a_price_already_outside_the_range(self):
        """After a large move the price at the top of the page stands outside the range counted in the morning: the page says so itself. Compared are the numbers as they are
        written: 45.900 $ is the end of a range that begins at 45.874 $."""
        r = prognozastr.P.citaj(NOW)["rasponi"]["btc"][7]
        lo, hi = (float(f"{r[k]:.3g}") for k in ("lo", "hi"))
        dolje, gore = (("Cijena je već ispod tog raspona. Novi računamo svako jutro.", "The price is already below that range. We work out a new one every morning."),
                       ("Cijena je već iznad tog raspona. Novi računamo svako jutro.", "The price is already above that range. We work out a new one every morning."))
        for px, kaze in ((lo - 1, dolje), (hi + 1, gore), (lo, None), (hi, None), (None, None)):                 # no price: nothing to compare
            self.sat(NOW - (90 if px else 2 * DAY), px=px or BTC, chg=-.05)
            for lang, naslov, s in zip(("hr", "en"), ("Koliko daleko može za sedam dana", "How far it can go in seven days"), kaze or (None, None)):
                t = self.vrh(lang)
                self.assertIn(naslov, t)
                self.assertEqual([x for x in (*dolje, *gore) if x in t], [s] if s else [], (px, lang))

    def test_no_price_of_bitcoin(self):
        """One short line in its place, and no empty quarter on a laptop: what comes next moves up to it."""
        self.sql("makro_sit", "DELETE FROM snap")
        for lang, s in (("hr", "Cijene Bitcoina trenutačno nema."), ("en", "There is no price of Bitcoin right now.")):
            t, h = self.vrh(lang), self.ekran(lang)
            self.assertTrue(t.removeprefix(danas.TX[lang]["naslov"]).strip().startswith(s), t[:90])                # the hidden heading of the page, then the line
            self.assertIsNone(self.kad)
            polja = re.findall(r"(?s)<div class=ds-2><div>(.*?)</div></div>(?=<div class=ds-2>|<a class=ds-l)", h)
            self.assertEqual([len(x.split("</div><div><div class=ds-h>")) for x in polja], [2, 1])
            self.assertTrue(s in polja[0].partition("ds-t")[0] and "ds-r" in polja[0] and "ds-k" in polja[1])
        self.sat(NOW - 90)
        polja = re.findall(r"(?s)<div class=ds-2>(.*?)</div></div>(?=<div class=ds-2>|<a class=ds-l)", self.ekran())
        self.assertTrue("ds-c" in polja[0] and "ds-t" in polja[0] and "ds-r" in polja[1] and "ds-k" in polja[1] and "trenutačno" not in self.vrh())
        with mock.patch.object(danas, "_dan", return_value=None, __name__="_dan"):                                # without the dots the range stands beside the price
            polja = re.findall(r"(?s)<div class=ds-2>(.*?)</div></div>(?=<div class=ds-2>|<a class=ds-l)", self.ekran())
        self.assertTrue("ds-c" in polja[0] and "ds-r" in polja[0] and "ds-k" in polja[1])

    def test_nobodys_data(self):
        with tempfile.TemporaryDirectory(dir=TMP) as d, mock.patch.dict(os.environ, {f"{k}_DB": f"{d}/{k}.db" for k in ("PROJEKTI", "PROGNOZA", "TOP20")}), mock.patch.object(C, "DB", f"{d}/m.db"), \
                mock.patch.object(danstr, "_K", {"v": (None, None)}):
            for lang, s in (("hr", "Podaci o tržištu još se skupljaju."), ("en", "Market data is still being collected.")):
                h = self.ekran(lang)
                self.assertTrue(self.vrh(lang).startswith(s))
                self.assertIsNone(self.kad)
                self.assertNotIn("CoinGecko", h)                                               # no price of theirs, no credit
                self.assertIn({"hr": "8. 1. petak", "en": "Jan 8 Friday"}[lang], self.vrh(lang))   # the next date is known all the same

    def test_one_broken_part_takes_down_only_itself(self):
        dijelovi = {"_bitcoin": "u 24 sata", "_dan": "Bitcoin i 30", "_raspon": "Koliko daleko", "_datum": "Što dolazi", "_meme": "memecoina"}
        for f, s in dijelovi.items():
            with mock.patch.object(danas, f, side_effect=ValueError("x"), __name__=f), contextlib.redirect_stdout(io.StringIO()) as log:
                t = self.vrh()
            self.assertNotIn(s, t, f)
            self.assertIn(f"danas: {f}: ValueError", log.getvalue())
            for drugi in set(dijelovi.values()) - {s}:
                self.assertIn(drugi, t, f)

    def test_the_memecoins(self):
        for k, s in ((1, "Jučer je porastao 1 od 20"), (2, "Jučer su porasla 2 od 20"), (5, "Jučer je poraslo 5 od 20"), (0, "Jučer nije porastao nijedan od 20")):
            with mock.patch.object(danas, "_meme", return_value=(k, 20), __name__="_meme"):
                self.assertIn(s, self.vrh())
        # yesterday seven of them rose; by the morning those fell and all the others rose, and the job of the list looks at the prices only then (its table `dan`)
        self.assertEqual(top20.porasli(self.dan), (7, 20))
        self.assertIn("Jučer je poraslo 7 od 20 memecoina", self.vrh())
        self.sql("top20", "INSERT INTO dan SELECT mint, ?, 1, 1, 1, 'svi' FROM stanje", self.dan - 1)
        self.addCleanup(self.sql, "top20", "DELETE FROM dan")
        self.sql("top20", "INSERT INTO dan SELECT mint, ?, 1, 1, 9, 'svi' FROM stanje", self.dan)
        self.assertEqual(top20.porasli(self.dan), (7, 20))
        self.assertEqual(top20.porasli(self.dan + 1), (0, 0))                                      # that day is not over: nobody has its last price
        with mock.patch.object(top20, "PONOC_S", 300):                                             # the collector stood still around midnight: its last price is no close
            self.assertEqual(top20.porasli(self.dan), (0, 0))
        with mock.patch.object(top20, "porasli", return_value=(3, danas.MEME - 1)):
            self.assertNotIn("memecoin", self.vrh())                                            # too few with both prices

    def test_a_fall_that_came_back_is_told_on_the_page(self):
        """The hourly report knows of the fall, and so do the sentence, the line and the views of Tržište; only the change of 24 hours says that nothing happened."""
        kasnije = NOW + DAY                                                                         # the prices of "yesterday" have not come: nothing larger is there to tell
        self.sat(kasnije - 90, px=43604, chg=.0049, mv={"sign": -1, "t0": kasnije - 15 * 3600, "p0": 45214, "t1": kasnije - 12 * 3600, "p1": 40806, "pct": -.0975, "kept": .37},
                 lo24=[(kasnije - 12 * 3600) // 3600 * 3600, 40806], hi24=[(kasnije - 16 * 3600) // 3600 * 3600, 45214])
        t = self.vrh(now=kasnije)
        self.assertTrue(t.startswith("Bitcoin je naglo pao, ali je blizu jučerašnje cijene. Pao je 9,7 %, od 45.214 $ do 40.806 $. Bitcoin 43.604 $ +0,5 % u 24 sata"), t[:160])
        self.assertIn("najniže 40.806 $", t)
        for glava in ("<section class=ms-sum>y</section>", "<p class=mk-u>Tržište sada: <b>Pritisak</b>. Dodirni redak.</p>"):
            self.assertIn("Bitcoin je naglo pao, ali je blizu jučerašnje cijene.", danas.trziste(f"<main>{glava}</main>", "hr", kasnije))

    def test_the_market_page_says_the_same_sentence(self):
        s = "Jučer je naglo palo cijelo tržište."
        with mock.patch.object(danas.time, "time", return_value=NOW):
            h = danas.trziste("<main><h1>Kripto tržište</h1><section class=ms-sum style=x><h2>Danas</h2><p>Pritisak</p></section><section>dalje</section></main>x", "hr")
            self.assertEqual((h.count(s), "Pritisak" in h, "<section>dalje</section>" in h, "<h1>Kripto" in h), (1, False, True, True))
            m = danas.trziste("a<p class=mk-u>Tržište sada: <b>Pritisak</b>. Dodirni redak za brojke.</p>b", "hr")
            self.assertTrue(m.startswith(f"a<p class=mk-u><b>{s}</b> Dodirni redak za brojke.</p>b"), m)
            self.assertEqual(danas.trziste("<p>x</p>", "hr"), "<p>x</p>")
            p = prognozastr.TX["hr"]
            self.assertEqual(danas.trziste(f"<p>{p['nfa']} {p['pocetna']}</p>", "hr"), f"<p>{p['nfa']}</p>")             # the first screen has no opinion any more
            self.sat(NOW - 3 * 3600)
            self.assertEqual(danas.trziste("<main>x<section class=ms-sum>y</section>z</main>", "hr"), "<main>xz</main>")

    def test_the_credit_of_the_daily_prices(self):
        """The sentence is counted from the licensed daily closes: once at the foot of every view that shows it, never twice, and not where there is no sentence."""
        oznaka = "Data by CoinGecko API"
        with mock.patch.object(danas.time, "time", return_value=NOW):
            for glava in ("<section class=ms-sum>y</section>", "<p class=mk-u>Tržište sada: <b>Pritisak</b>. Dodirni redak.</p>"):
                for lang in ("hr", "en"):
                    h = danas.trziste(f"<main>{glava}<p>zadnje</p></main><nav>dolje</nav>", lang)
                    self.assertEqual((h.count(oznaka), h.index("zadnje") < h.index(oznaka) < h.index("</main>")), (1, True), glava)
                    sama = danas.trziste(f'<main>{glava}<p class=lt-src style="x"><a href="y">{oznaka}</a></p></main>', lang)
                    self.assertEqual(sama.count(oznaka), 1)
            self.assertNotIn(oznaka, danas.trziste("<main><p>Vijesti</p></main>", "hr"))
            self.sat(NOW - 3 * 3600)
            self.assertNotIn(oznaka, danas.trziste("<main><section class=ms-sum>y</section></main>", "hr"))

    def test_the_limits(self):
        """What is true of every state: few words above the fold, few sizes of letters, readable colours, targets for a finger. The rendered page: Preglednik."""
        for lang in ("hr", "en"):
            self.assertLessEqual(len(self.vrh(lang).split()), 160)
        css = danas.CSS
        self.assertLessEqual({int(float(v)) for v in re.findall(r"font(?:-size:|:600 )([\d.]+)px", css)}, {12, 14, 16, 18, 28})
        boje = dict(re.findall(r"--([\w-]+):(#[0-9a-f]{6})", H.CSS[H.CSS.index(":root{"):].split("}", 1)[0]))
        for v in (boje["fg"], boje["mut"], boje["acc"], boje["good-t"], re.search(r"--dolje:(#\w+)", css)[1]):
            self.assertGreaterEqual(contrast(v, "#ffffff"), 4.5, v)
        self.assertGreaterEqual(contrast("#6b4a00", "#fff6dc"), 4.5)
        for pravilo in (r"\.ds-h a\{[^}]*min-height:44px", r"\.ds-l\{[^}]*min-height:56px", r"\.ds-sve>summary\{[^}]*min-height:56px"):
            self.assertRegex(css, pravilo)
        self.assertNotRegex(css, r"\.(up|dn|s|t)\{")                                              # names the app gives a meaning of its own
        self.assertLess(len(self.ekran()) - len(STARA), 40_000)


class Preglednik(Podaci):
    """The limits of the plan on the rendered page: at most 160 words on the first screen, at most 6 sizes of letters, targets of 44 px, contrast 4.5 : 1, no box in a
    box, nothing that covers its neighbour or sticks out, and the same words without a script."""

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_every_state_at_every_width(self):
        self.addCleanup(self.sat, NOW - 90)
        dolina, vrsak = lambda u: BTC * (1.10 - .16 * (u < .5) * u * 2 - .10 * (u >= .5)), lambda u: BTC * (.93 + .07 * u + .03 * (.7 < u < .8))   # noqa: E731
        rano = lambda u: BTC * (.995 + .005 * u - .1 * (.05 < u < .2))                               # noqa: E731 - down at once and back: the first price stands at the top left
        stanja = {"pad": lambda: self.sat(NOW - 90, chg=-.0909, hod=dolina), "natrag": lambda: self.sat(NOW - 90, chg=.005, hod=rano), "rast": lambda: self.sat(NOW - 90, chg=.0753, hod=vrsak), "miran": lambda: self.sat(NOW - 90, chg=.002),
                  "staro": lambda: self.sat(NOW - 12 * 3600, chg=-.0909, hod=dolina), "bez": lambda: self.sat(NOW - 3 * DAY), "nista": lambda: self.sat(NOW - 3 * DAY)}
        dan_ = danas._dan                                                                          # and two coins that ran far, side by side
        zajedno = {"rast": dict(avax=.23, ena=.214), "miran": dict(xlm=.103, gram=.102), "bez": dict(zec=-.42, ondo=-.40)}
        stara = H.page("Pregled", STARA[STARA.index('<div class="ms-page pg">'):STARA.index("</main>")], "/pregled")
        crta = '<a class="pg-open" href="/pravi-trade">Otvoreno pravim novcem: 2 pozicije, uloženo 0,2 SOL; izlazi i dalje rade.<span class="ms-chev"></span></a>'
        putevi = []
        with tko("pregled"):
            for n, postavi in stanja.items():
                postavi()
                for j in ("hr", "en"):
                    with mock.patch.object(danas, "_dan", side_effect=lambda T, t: (x := dan_(T, t)) and {**x, "svi": {**x["svi"], **zajedno.get(n, {})}}, __name__="_dan"):
                        h = ekran.okvir(self.ekran(j, NOW + (3 * DAY if n == "nista" else 0), stara.replace("<!--pg-open-->", "<!--pg-open-->" + crta * (n == "pad"))), "/pregled", j, self.kad)
                    putevi.append(os.path.join(self.d, f"{n}_{j}.html"))
                    with open(putevi[-1], "w", encoding="utf-8") as f:
                        f.write(h.replace("/static/font/", f"file://{ROOT}/ui/static/fonts/"))
        p = subprocess.run(["node", os.path.join(ROOT, "tests", "ekran_playwright.js"), *putevi], capture_output=True, text=True, timeout=300, cwd=ROOT)
        if p.returncode and ("Cannot find module" in p.stderr or "Executable doesn't exist" in p.stderr):
            self.skipTest("playwright")
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        out = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertEqual(len(out), 5 * len(putevi))
        for r in out:
            with self.subTest(os.path.basename(r["f"]), sirina=r["sirina"], skripte=r["js"]):
                self.assertEqual((r["greske"], r["vuce"], r["van"], r["sudari"], r["crte"], r["okviri"]), ([], r["sirina"], [], [], [], []))
                self.assertGreaterEqual(r["kontrast"], 4.5)
                if r["prst"]:                                                                      # the chart stays under the finger, and the price of now comes back
                    self.assertEqual((r["prst"]["skok"], r["prst"]["vraceno"]), (0, True))
                    self.assertGreater(r["prst"]["razlicitih"], 20)
                if r["sirina"] < 700:
                    self.assertLessEqual((r["prvi"], len(r["velicine"])), (160, 6))
                    self.assertLessEqual(len(r["velicine"]), 6)
                    self.assertEqual(r["mali"], [])
        for a, b in zip(out[2::5], out[3::5]):
            self.assertEqual((a["sirina"], a["js"], b["js"], a["tekst"]), (390, True, False, b["tekst"]))
        dodir = out[2]["dodir"]                                                                    # Bitcoin's dot and name, two names with their numbers, and a finger beside each of them
        self.assertEqual(({a for a, _b in dodir}, len(dodir)), ({"/trziste", "/projekti/near", "/projekti/zec"}, 3 + 4 + 4))
        self.assertEqual([x for x in dodir if x[0] != x[1]], [])


    def okviri(self, stranice):
        """The browser's answer for [(name, path, view that is open)] in both languages, by "name_lang"; a name with #... is opened there."""
        tijelo = ('<div class="ms-top"><h1 class="ms-h1">Influenceri</h1></div><p class="ms-sub">Ishod svakog poziva, nakon troška</p><div class=tijelo style="height:1400px">x</div>'
                  '<h2 id=mjesto>Mjesto</h2><div class=tijelo style="height:1200px">x</div>')
        putevi = {}
        with tko("svi"):
            for ime, put, o in stranice:
                H.otvori(o)
                try:
                    h = H.page("Influenceri", tijelo.join((f"{danas.CSS}<div class=ds><div class=ds-2>", "</div></div>")) if ime == "nauceno" else H.red(put) * ime.endswith("_dva") + tijelo, put.partition("?")[0])
                finally:
                    H.otvori(None)
                for j in ("hr", "en"):
                    f = os.path.join(self.d, f"red_{ime.partition('#')[0]}_{j}.html")
                    with open(f, "w", encoding="utf-8") as x:
                        x.write(ekran.okvir(h, put, j).replace("/static/font/", f"file://{ROOT}/ui/static/fonts/"))
                    putevi[f + "".join(ime.partition("#")[1:])] = f"{ime}_{j}"
        p = subprocess.run(["node", os.path.join(ROOT, "tests", "ekran_playwright.js"), "red", *putevi], capture_output=True, text=True, timeout=300, cwd=ROOT)
        if p.returncode and ("Cannot find module" in p.stderr or "Executable doesn't exist" in p.stderr):
            self.skipTest("playwright")
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        out = [(putevi[r["f"]], r) for r in json.loads(p.stdout.strip().splitlines()[-1])]
        self.assertEqual(len(out), 3 * len(putevi))
        for ime, r in out:
            self.assertEqual((r["greske"], r["vuce"]), ([], r["sirina"]), (ime, r["sirina"]))
        return out

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_the_row_of_views(self):
        """One line that a finger moves inside itself, with the open view in sight. /kol#makro is a view of Tržište: its title, the line under it, the bar, the tab of the browser and the way
        back after a change of the language say so. The row stays under the top bar while the reader scrolls (vlasnik, 25.12.), on a page of details it does not, as before."""
        ishod = "Ishod svakog poziva, nakon troška"
        ocekivano = {"kol_hr": ("Influenceri", "Influenceri", ishod, "Memecoini"), "kol_en": ("Influencers", "Influenceri", ishod, "Memecoins"), "vijesti_hr": ("Vijesti", "Influenceri", ishod, "Tržište"),
                     "market_hr": ("Meme tržište", "Influenceri", ishod, "Memecoini"), "sada_hr": ("Sada", "Influenceri", ishod, "Tržište"),
                     "kol#makro_hr": ("Raspoloženje", "Raspoloženje", ekran.RASPOLOZENJE["hr"], "Tržište"), "kol#makro_en": ("Mood", "Mood", ekran.RASPOLOZENJE["en"], "Market")}
        for ime, r in self.okviri([("kol", "/kol", None), ("vijesti", "/trziste", "/trziste?v=vijesti"), ("market", "/market", None), ("sada", "/trziste", "/trziste"), ("kol#makro", "/kol", None), ("token", "/token/x", None)]):
            with self.subTest(ime, sirina=r["sirina"]):
                self.assertEqual((r["redova"], r["ostaje"]), (1, not ime.startswith("token")))
                self.assertLess(r["visina"], 50)
                makro = "#makro" in ime
                self.assertEqual(set(r["jezik"]), {"/jezik?l=en" + "&next=/kol%23makro" * makro})
                self.assertEqual(r["kartica"], f"{r['naslov'] if makro else 'Influenceri'} · MemeSonar")
                if ime in ocekivano:
                    self.assertEqual((r["otvoren"], r["vidi"], r["naslov"], r["pod"], *set(r["traka"])), (ocekivano[ime][0], True, *ocekivano[ime][1:]))

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_the_second_row_is_the_quiet_one(self):
        """The wallets and the influencers have views of their own: a black pill in a box, under a thin line, was louder than the row above it, and stayed while that one went."""
        for ime, r in self.okviri([("wallets_dva", "/wallets", "/wallets"), ("kol_dva", "/kol", "/kol")]):
            self.assertEqual((r["ostaje"], r["drugi"]), (True, [False, "rgba(0, 0, 0, 0)", "rgba(0, 0, 0, 0)"]), (ime, r["sirina"]))

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_a_link_to_a_place_does_not_end_under_the_row(self):
        for ime, r in self.okviri([("sada#mjesto", "/trziste", "/trziste"), ("wallets#mjesto", "/wallets", None)]):
            self.assertTrue(0 <= r["sidro"] < 100, (ime, r["sirina"], r["sidro"]))

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_what_was_pale_or_too_narrow(self):
        """29.12. (a review of every page): white letters on the white button of /osobe, pale green words and numbers of the wallets and of Raspoloženje, two numbers of the forecast's axis that
        touched on the narrowest phone."""
        from makroinf import appviews
        from ui import osobe
        r = lambda lo, hi: {"px": 100, "lo": lo, "hi": hi, "dan": 20000}   # noqa: E731
        graf = prognozastr._graf([("btc", "Bitcoin", r(93, 107)), *((f"c{i}", f"Coin{i}", r(90 - i, 110 + i)) for i in range(13))], "hr", "Raspon", "{i}: {x} do {y}")
        h = H.page("x", f"<h1>x</h1><style>{osobe.CSS}{appviews.CSS}</style>{prognozastr.CSS}<div class=proba><div class=os><form><button>Traži</button></form></div><b class=mi-up>↑ gore</b>"
                        f"<table class=mi-t><tr><td class=good>67 %</td></tr></table><div class=mi-ep><div class=r><span class=good>+2,6</span></div></div><div class=pj>{graf}</div></div>", "/osobe")
        f = os.path.join(self.d, "blijedo.html")
        with tko("svi"), open(f, "w", encoding="utf-8") as x:
            x.write(ekran.okvir(h, "/osobe", "hr").replace("/static/font/", f"file://{ROOT}/ui/static/fonts/"))
        p = subprocess.run(["node", os.path.join(ROOT, "tests", "ekran_playwright.js"), "dio", ".proba", f], capture_output=True, text=True, timeout=300, cwd=ROOT)
        if p.returncode and ("Cannot find module" in p.stderr or "Executable doesn't exist" in p.stderr):
            self.skipTest("playwright")
        for x in json.loads(p.stdout.strip().splitlines()[-1]):
            self.assertGreaterEqual(x["kontrast"], 4.5, x["sirina"])
            self.assertGreaterEqual(len(x["os"]), 2 * 4)                                        # four groups, each with at least three numbers
            self.assertGreaterEqual(min(x["os"]), 2, x["sirina"])

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_nothing_jumps_between_two_items(self):
        """29.12.: the logo, the search box and the title begin at the same place on every page, and a title has one size; before, they stood 10 px or (the search box on a laptop, beside a
        page with a date) 170 px apart and had three sizes."""
        out = self.okviri([("tokeni", "/tokens", None), ("racun", "/racun", None), ("coini", "/projekti", None), ("sada", "/trziste", "/trziste"), ("wallets", "/wallets", None), ("nauceno", ekran.NAUCENO, ekran.NAUCENO)])
        for w, ocekivano in ((320, [20, None, 20, "28px", "600"]), (390, [20, None, 20, "28px", "600"]), (1280, [18, 246, 260, "28px", "600"])):
            self.assertEqual({r["vrh"] for _i, r in out if r["sirina"] == w and r["redova"]}, {56 if w < 700 else 80})      # the row of views too, also over a page in the frame of Danas
            rubovi = {json.dumps(r["rub"]) for _i, r in out if r["sirina"] == w}
            self.assertEqual(len(rubovi), 1, rubovi)
            self.assertEqual([a for a, b in zip(json.loads(*rubovi), ocekivano) if b is not None], [b for b in ocekivano if b is not None])
        with tko("svi"):
            s = H.page("x", "<h1>x</h1>", "/racun")
            bez, s_datumom = (ekran.okvir(s, "/racun", "hr", k) for k in (None, ("ponedjeljak 28. 12. u 9:28", False)))
        self.assertEqual(s_datumom.replace("ponedjeljak 28. 12. u 9:28", ""), bez)                       # the date only fills its own place, which on a laptop stands after the search box
        self.assertRegex(ekran.CSS, r"@media\(min-width:701px\)\{\.ek-k\{order:1\}")

    def test_the_mood_is_told_before_anything_is_drawn(self):
        """/kol#makro opened as "Influenceri" and changed under the reader's eyes. The mark is set in the head, and the page carries both titles."""
        for put, ima in (("/kol", True), ("/kol/ime", False), ("/tokens", False)):
            h = ekran.okvir(H.page("Influenceri", '<div class="ms-top"><h1 class="ms-h1">Influenceri</h1></div><p class="ms-sub">Ishod</p>', put), put, "hr")
            glava = h[:h.index("</head>")]
            self.assertEqual((ekran.OZNAKA_JS in glava, '<h1 class="ms-h1 ek-inf">Influenceri</h1><h1 class="ms-h1 ek-ras">Raspoloženje</h1>' in h), (ima, ima), put)
            self.assertEqual(len(re.findall(r"(?s)<nav class=bbar.*?</nav><script>ekMk\(\)</script>", h)), ima, put)      # the lit item of the phone bar, in the moment it is there
        self.assertIn("html:not(.ek-mk) .ek-ras{display:none}", ekran.CSS)
        self.assertRegex(ekran.CSS, r"html\.ek-mk \.kl>:is\(\.zk-hr,\.zk-en,\.zk-b\)")                       # the sentence about calls for memecoins is no answer to what accounts think of the market


# ---------- the server --------------------------------------------------------------------------------------------------------

KLJUC = "k" * 20 + "0123456789abcdefghij"
TRAG = (b"ek-red", b"ek-k", b"class=ds", b"/static/font/", b"Vrati stari", b"Memecoini")      # what only the new look has


class Posluzitelj(unittest.TestCase):
    """Ana (basic), Ivan (a friend), Marko (an admin), Jure (the owner) and a guest, in both languages, on a real server with empty databases."""
    PUTEVI = ("/pregled", "/trziste", "/trziste?v=makro", "/tokens", "/kol", "/projekti", "/projekti/eth", "/racun")

    @classmethod
    def setUpClass(cls):
        from league import roles, store
        cls.d, env, stara = tempfile.mkdtemp(dir=TMP), mock.patch.dict(os.environ), store.DB
        env.start()

        def vrati():
            env.stop()
            store.DB = stara
            roles.reset_cache()
            pagecache.clear()
            i18n._static = i18n._auto = None
            importlib.reload(run_ui)
            shutil.rmtree(cls.d, True)
        cls.addClassCleanup(vrati)
        for k in ("APP_URL", "SITE_URL", "RENDER_EXTERNAL_URL", "RENDER", "MCP_API_KEY", "ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN"):
            os.environ.pop(k, None)
        os.environ.update({f"{k}_DB": f"{cls.d}/{k.lower()}.db" for k in ("PROJEKTI", "PROGNOZA", "TOP20")}, DATA_DIR=cls.d, UI_USERS="Ana,Ivan,Marko,Jure", TRADE_OWNER="Jure", UI_ADMINS="Jure,Marko",
                          I18N_OFF="1", ASISTENT_KEY_SHA256=hashlib.sha256(KLJUC.encode()).hexdigest(), **{f"UI_PASS_{i.upper()}": i.lower() + "pw" for i in ("Ana", "Ivan", "Marko", "Jure")})
        cls.enterClassContext(mock.patch.object(C, "DB", f"{cls.d}/makro_sit.db"))
        store.DB = f"{cls.d}/league.db"
        i18n._static = i18n._auto = None
        roles.reset_cache()
        pagecache.clear()
        importlib.reload(run_ui)
        roles.set_role("Ivan", "prijatelj", "Jure")
        cls.enterClassContext(mock.patch.object(run_ui, "build_in_child", lambda v: run_ui.build(v.partition("?")[0], dict(urllib.parse.parse_qsl(v.partition("?")[2])))[:2]))
        cls.enterClassContext(contextlib.redirect_stdout(io.StringIO()))
        srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        srv.verbose = False
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        cls.addClassCleanup(srv.server_close)
        cls.addClassCleanup(srv.shutdown)
        cls.port, cls.tko = srv.server_address[1], {"": ""}
        for i in ("Ana", "Ivan", "Marko", "Jure"):
            h = cls.zovi("/prijava", tijelo=urllib.parse.urlencode({"name": i, "pw": i.lower() + "pw"}))[1]
            cls.tko[i] = next(v for v in h.get_all("Set-Cookie") if v.startswith("cb_s=")).split(";")[0]

    @classmethod
    def zovi(cls, put, ime="", novi=False, lang="hr", tijelo=None, **zaglavlja):
        c = http.client.HTTPConnection("127.0.0.1", cls.port, timeout=60)
        try:
            k = "; ".join(x for x in (getattr(cls, "tko", {}).get(ime), f"cb_lang={lang}", "cb_novi=1" if novi else "") if x)
            c.request("POST" if tijelo else "GET", put, tijelo, {"Cookie": k, **({"Content-Type": "application/x-www-form-urlencoded"} if tijelo else {}), **zaglavlja})
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def gotovo(self, *a, **k):
        """The answer once the page is there: a heavy one is built behind the first visit."""
        for _ in range(300):
            o = self.zovi(*a, **k)
            if o[0] != 503:
                return o
            time.sleep(.02)
        self.fail(a)

    def strana(self, *a, **k):
        return self.gotovo(*a, **k)[2]

    def test_copies_never_mix(self):
        """The owner before the others and after them: they get what they would get today, byte for byte, with the cookie and with the parameter too, and no copy that
        is kept holds anything of the new look."""
        ostali = [(u, j) for u in ("", "Ana", "Ivan", "Marko") for j in ("hr", "en")]
        for prvi in (True, False):
            pagecache.clear()
            for p in self.PUTEVI:
                upit = p + ("&" if "?" in p else "?") + "novi=1"
                with tko("pregled"):
                    prije = {} if prvi else {x: self.strana(p, x[0], lang=x[1]) for x in ostali}
                    for j in ("hr", "en"):
                        n = self.strana(p, "Jure", True, j)
                        self.assertTrue(b"class=ek-p" in n and b"/static/font/" in n, (p, j))
                        self.assertNotIn(b"ek-p", self.strana(p, "Jure", False, j))                  # the same man without the cookie
                    for u, j in ostali:
                        b = self.strana(p, u, u != "Marko", j)                                       # another admin has his own cookie, or none
                        self.assertFalse([t for t in TRAG if t in b], (p, u, j))
                        self.assertEqual(b, prije.get((u, j), b), (p, u, j))
                        if u != "Marko":
                            self.assertEqual(self.strana(upit, u, True, j), self.strana(upit, u, False, j), (p, u, j))
                        prije[u, j] = b
                with tko("nitko"):
                    for u, j in ostali:
                        self.assertEqual(self.strana(p, u, True, j), prije[u, j], (p, u, j))
            self.assertGreater(len(pagecache._store), 10)
            for k, v in pagecache._store.items():
                self.assertFalse([t for t in TRAG if t in gzip.decompress(v[3])], k)

    def test_on_and_off(self):
        with tko("pregled"):
            for u in ("Jure", "Marko"):
                for v, ostaje in (("1", "cb_novi=1; Max-Age=31536000"), ("0", "cb_novi=; Max-Age=0")):
                    code, h, _b = self.zovi(f"/pregled?novi={v}", u)
                    self.assertEqual((code, h["Location"], [x for x in h.get_all("Set-Cookie") or () if "cb_novi" in x]), (303, "/pregled", [ostaje + "; Path=/; HttpOnly; SameSite=Lax"]))
            for u in ("Ana", "Ivan", ""):
                code, h, _b = self.zovi("/pregled?novi=1", u)
                self.assertFalse(code == 303 or "cb_novi" in str(h.get_all("Set-Cookie")), u)
            self.assertEqual(self.gotovo("/pregled?novi=2", "Jure")[0], 200)
            self.assertIn(b'<div class=ek-p><span>Pregled novog izgleda. Vidi\xc5\xa1 ga samo ti.</span><a href="/pregled?novi=0">Vrati stari</a></div>', self.strana("/pregled", "Jure", True))
        for n in ("nitko", "svi"):
            with tko(n):
                self.assertEqual(self.gotovo("/pregled?novi=1", "Jure")[0], 200)

    def test_one_word_makes_it_everybodys(self):
        with tko("nitko"):
            stare = {(p, u): self.strana(p, u) for p in self.PUTEVI for u in ("Ana", "Ivan", "Marko")}
            javno = {p: self.strana(p) for p in ("/dobrodosli", "/coins", "/robots.txt", "/pregled")}
        with tko("svi"):
            for (p, u), s in stare.items():
                n = self.strana(p, u).decode()
                self.assertIn(">Memecoini</a>", n)
                self.assertNotIn("Vrati stari", n)
                if p == "/pregled":                                                              # his own copy of today's page, already without what his role may not see
                    ostalo = ekran.preimenuj(danas.ostatak(s.decode()))
                    self.assertIn(ostalo, n, u)
                    self.assertGreater(len(ostalo), 500)
            self.assertEqual({p: self.strana(p) for p in javno}, javno)                          # the site and the login stay as they are
            for u, skrivene in (("Ana", "r-pri|r-adm"), ("Ivan", "r-adm|r-osn")):                # every link of the new menu his role sees opens
                n = self.strana("/trziste", u).decode()
                veze = {h for h, c in re.findall(r'<a href="(/[^"]*)"(?: class="([^"]*)")?', re.sub(rf'<li class=(?:{skrivene})>.*?</li>', "", n[n.index("<nav class=ek-red"):n.index("</nav>")]
                                                 + n[n.index("<nav class=bbar"):n.index("</dialog>")])) if not re.search(skrivene, c)}
                self.assertGreater(len(veze), 20)
                self.assertEqual({v for v in veze if self.zovi(v.partition("#")[0], u)[0] not in (200, 503)}, set(), u)

    def test_every_dot_opens_a_page(self):
        """What the dots and the other links of Danas lead to, for the role that sees least: a page, never a 403 or a 404."""
        n = {"btc": .01, **{i: .001 * k for k, i in enumerate(KARTE)}}
        d = {"dan": {"dan": JUCER, "btc": .01, "srednji": 0, "n": 30, "svi": n}, "now": NOW, "stanje": None, "btc": None, "raspon": None, "datum": {"ts": NOW + DAY, "vrsta": "cpi"}, "meme": (3, 20)}
        veze = set(re.findall(r'href="([^"]+)"', danas.vrh(d, "hr")))
        self.assertEqual(veze, {"/trziste", "/projekti", "/trziste?v=vijesti", "/tokens", *(f"/projekti/{i}" for i in KARTE)})
        with tko("svi"):
            self.assertEqual({v: self.zovi(v, "Ana")[0] for v in veze if self.zovi(v, "Ana")[0] not in (200, 503)}, {})

    def test_the_assistant_looks_with_the_parameter(self):
        """Who checks the live app with the assistant's key sees what everybody sees; a preview only where he asks for it."""
        k = {"Authorization": f"Bearer {KLJUC}"}
        with tko("pregled"):
            self.strana("/pregled", "Jure")
            for put, novi in (("/pregled", False), ("/pregled?novi=1", True), ("/tokens?t=skok&novi=1", True), ("/pregled?novi=0", False)):
                code, h, b = self.zovi(put, **k)
                self.assertEqual((code, b"ek-red" in b or b"class=ds" in b, h["Set-Cookie"]), (200, novi, None), put)
        with tko("svi"):
            for put in ("/pregled", "/pregled?novi=1", "/tokens?t=skok"):
                b = self.zovi(put, **k)[2]
                self.assertTrue(b"ek-red" in b or b"class=ds" in b, put)
        with tko("nitko"):
            self.assertNotIn(b"class=ds", self.zovi("/pregled?novi=1", **k)[2])

    def test_the_font_is_for_everybody_and_nothing_else_is(self):
        for n in re.findall(r"/static/font/[\w.-]+", ekran.CSS):
            code, h, b = self.zovi(n)
            self.assertEqual((code, h["Content-Type"], h["Cache-Control"], b[:4]), (200, "font/woff2", "public, max-age=31536000, immutable", b"wOF2"))
        for n in ("Inter-SemiBold.otf", "Inter-LICENSE.txt", "../fonts/Inter-Regular.woff2", "%2e%2e/fonts/Inter-Regular.woff2", "..%2ffonts%2fInter-Regular.woff2", "", "x"):
            self.assertEqual(self.zovi("/static/font/" + n)[0], 404, n)

    def test_the_first_screen_does_not_wait_for_todays_page(self):
        pagecache.clear()
        self.addCleanup(pagecache._failed.clear)       # else the next one waits until the build is tried again
        self.addCleanup(time.sleep, .6)
        with tko("pregled"), mock.patch.object(run_ui, "build_in_child", side_effect=lambda v: time.sleep(.5) or (503, b"")):
            self.assertEqual(self.zovi("/pregled", "Marko")[0], 503)
            code, h, b = self.zovi("/pregled", "Jure", True)
            self.assertEqual((code, h["Retry-After"], b"http-equiv" in b, "Stranica se trenutno slaže".encode() in b), (200, None, False, False))
            self.assertIn("Podaci o tržištu još se skupljaju.".encode(), b)
            self.assertIn('Ostatak stranice se slaže: <a href="/pregled" onclick="location.reload();return false">učitaj ponovno</a> za koji trenutak.'.encode(), b)      # not simply missing
            self.assertIn(b"The rest of the page is being prepared", self.zovi("/pregled", "Jure", True, "en")[2])
            for _ in range(200):
                if pagecache.failing(("/pregled", "", None)):
                    break
                time.sleep(.02)
            b = self.zovi("/pregled", "Jure", True)[2]                                             # and once it could not be made, nothing is promised
            self.assertEqual(["Ostatak stranice trenutačno nije dostupan.".encode() in b, "se slaže".encode() in b], [True, False])

    def test_what_breaks_shows_todays_page(self):
        with tko("pregled"):
            stara = self.strana("/pregled", "Jure")
            with mock.patch.object(danas, "podaci", side_effect=ValueError("x")), contextlib.redirect_stderr(io.StringIO()):
                b = self.strana("/pregled", "Jure", True)
            self.assertTrue(b"Memecoini" in b and b"class=ds" not in b and b'<div class="ms-page pg">' in b)
            with mock.patch.object(ekran, "_izbornik", side_effect=ValueError("x")), mock.patch.object(danas, "stranica", side_effect=ValueError("x")), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(self.strana("/pregled", "Jure", True), stara)

    def test_an_old_copy_says_from_when_it_is(self):
        """29.12.: a stored page says its age from ten minutes on, in the new look with the same line as in the old one, whose link loads the newer page. Once: the top bar has the
        time only of what was worked out at the visit. That is the whole of Danas but its fold, and the page of a coin down to "O projektu", so there the line stands on top of those."""
        with tko("nitko"):                                                                         # there an answer means that the copy is made
            for p in ("/tokens", "/pregled", "/projekti/eth"):
                self.strana(p, "Jure")
                self.strana(p, "Marko")
        for minuta, kaze in ((9, False), (11, True), (55, True), (300, True)):
            ts = time.time() - 60 * minuta
            with pagecache._lock:
                pagecache._store.update({k: (ts, *v[1:]) for k, v in pagecache._store.items() if k[0] in ("/tokens", "/pregled", "/projekti/eth")})
            with tko("pregled"), mock.patch.object(pagecache, "_before_change", return_value=False), mock.patch.object(pagecache, "_start"):       # no new copy behind the old one
                (novi, stari), prva = (self.strana("/tokens", u, u == "Jure").decode() for u in ("Jure", "Marko")), self.strana("/pregled", "Jure", True).decode()
                self.assertIn("reload</a> in a moment." if kaze else "Memecoins", self.strana("/pregled", "Jure", True, "en").decode())
                coin = self.strana("/projekti/eth", "Jure", True).decode()
            red = re.findall(r"<p id=pc-age.*?</p>", stari)
            self.assertEqual((len(red), re.findall(r"<p id=pc-age.*?</p>", novi)), (kaze, red), minuta)
            self.assertIn("<span class='ek-k'></span>", novi)
            self.assertEqual("učitaj ponovno</a> za koji trenutak." in novi, kaze)
            self.assertEqual((prva.count("id=pc-age"), "<div class=\"ms-page pg\"><p id=pc-age" in prva[prva.index("<details class=ds-sve"):]), (kaze, kaze), minuta)
            self.assertEqual((coin.count("id=pc-age"), ">O projektu</h2></div><p id=pc-age" in coin), (minuta == 11,) * 2, minuta)      # an older one is made anew before it is answered

    def test_the_line_of_the_open_real_money_is_the_owners(self):
        """29.12.: it stands above everything on the first screen, and a tap on it leads to a page that is only his. In the old look all see it, as before."""
        with mock.patch.object(pocetna, "open_real", return_value=(2, .2)):
            for n, vide in (("svi", ["Jure"]), ("nitko", ["Ana", "Ivan", "Marko", "Jure"])):
                with tko(n):
                    self.assertEqual([u for u in ("Ana", "Ivan", "Marko", "Jure") if "Otvoreno pravim novcem".encode() in self.strana("/pregled", u)], vide, n)

    def test_the_search_finds_what_the_menu_names(self):
        """Every name of the bar and of the overview that every reader sees, in his language, among the first five of the drop-down and on the page of results; an old name still finds its
        page there. Nothing English is sent to the translator as if it were Croatian."""
        stari = {"pregled": "/pregled", "tokeni": "/tokens", "projekti": "/projekti", "launchpadi": "/market"}
        with mock.patch.object(i18n, "_queue") as q, tko("svi"):
            for lang in ("hr", "en"):
                with i18n.jezik(lang):
                    imena = {i18n.t(n): h for _g, veze in H.NOVI["PREGLED_SVEGA"] for h, n in veze if h not in H.VIEW_ROLE} | {i18n.t(H._ime(h, P5)): h for h in ("/pregled", *P5)}
                self.assertGreater(len(imena), 25)
                for n, h in {**imena, **stari}.items():
                    b = self.strana("/trazi?q=" + urllib.parse.quote(n), "Ana", lang=lang).decode()
                    rezultati = re.findall(r'<a class=mapcard href="([^"]+)"><span class=mi>[^<]+</span><b translate=no>([^<]+)</b>', b)
                    self.assertIn(h, [x for x, _n in rezultati], (n, lang))
                    popis = json.loads(re.search(r"let P=(\[.*?\]);", b, re.S)[1])
                    self.assertLessEqual(set(rezultati), {(x["href"], H.esc(x["name"])) for x in popis}, (n, lang))
                    if n in imena:
                        self.assertIn(h, [x["href"] for x in popis if all(w in search.fold(" ".join((x["name"], x["desc"], x["kw"], x["sec"]))) for w in search.fold(n).split())][:5], (n, lang))
            engleski = set(i18n._load()[0].values())
            self.assertEqual([c.args[0] for c in q.call_args_list if c.args[0] in engleski], [])
        with tko("nitko"):
            self.assertIn("Ništa nije pronađeno".encode(), self.strana("/trazi?q=memecoini", "Ana"))

    def test_an_invitation_says_what_it_opens(self):
        """29.12. (a review): the first words a newcomer read promised a demo account that is no more, left out that an e-mail is asked for, greeted him "Bok !" and told of the old app."""
        from league import members
        from ui import landing
        landing._con().close()                                                                      # its table, where the names of the invited stand
        with contextlib.closing(members.connect()) as con:
            tok = members.single(con)
            con.commit()
        nova = "Bok! Evo tvoje pozivnice za MemeSonar: "
        for n, ima in (("svi", True), ("nitko", False)):
            with tko(n):
                b = self.strana("/zahtjevi", "Marko").decode()
                self.assertIn(tok, b)
                poruke = [urllib.parse.unquote(x) for x in re.findall(r'href="https://wa\.me/[^"]*\?text=([^"]+)"', b)] + re.findall(r'data-t="(Bok[^"]+)"', b)
                self.assertEqual(len(poruke), 2)
                for x in poruke:
                    self.assertEqual((x.startswith(nova), x.endswith("Otvori link, upiši korisničko ime, e-mail i lozinku i ulaziš u aplikaciju."), "demo račun" in x), (ima, ima, not ima), x)
                for lang, novo, staro in (("hr", "Pristup MemeSonaru: kako je prošao dan na kripto tržištu, 30 velikih coina, 20 memecoina, influenceri i novčanici. Bez pravog novca", "midcap tokeni koje alat prati"),
                                          ("en", "Access to MemeSonar: how the day went on the crypto market, 30 big coins, 20 memecoins, influencers and wallets. No real money", "the midcap tokens the tool tracks")):
                    for b in (self.zovi(f"/registracija?k={tok}", lang=lang)[2], self.zovi("/registracija", lang=lang, tijelo=urllib.parse.urlencode({"k": tok, "name": "Petra", "email": "nije"}))[2]):
                        t = b.decode()
                        self.assertEqual((novo in t, staro in t, "name=email" in t), (ima, not ima, True), (n, lang))
        self.assertEqual(landing._invite_text({"name": "Petra"}, "L", True).split("!")[0], "Bok Petra")

    def test_no_notice_is_promised_that_nobody_sends(self):
        for n, hr, en in (("svi", "Nagli skok ili pad Bitcoina.", "A sudden jump or fall of Bitcoin."),
                          ("nitko", "Nagli skok ili pad Bitcoina i kad se promijeni naš zaključak.", "A sudden Bitcoin jump or fall, and when our conclusion changes.")):
            with tko(n):
                self.assertEqual((hr.encode() in self.strana("/obavijesti", "Ana"), en.encode() in self.strana("/obavijesti", "Ana", lang="en")), (True, True), n)

    def test_the_news_in_english_are_our_own_words(self):
        x = next(x for x in novo.items() if x.get("naslov_en"))
        for n, ima in (("svi", True), ("nitko", False)):
            with tko(n):
                self.assertEqual(f"<li><b>{H.esc(x['naslov_en'])}</b><br><span class=mut>{H.esc(x['tekst_en'])}</span></li>".encode() in self.strana("/novo", "Ana", lang="en"), ima, n)
                self.assertIn(f"<b>{H.esc(x['naslov'])}</b>".encode(), self.strana("/novo", "Ana"))

    def test_small_pages_and_the_glossary_name_the_new_menu(self):
        with tko("svi"):
            for lang, imena, uloga, nema in (("hr", ("Danas", "Memecoini"), "Vidi Danas, Tržište, Coine, Memecoine i Račun.", "Nema te stranice"),
                                             ("en", ("Today", "Memecoins"), "Sees Today, Market, Coins, Memecoins and Account.", "There is no such page")):
                code, _h, b = self.zovi("/nema-takve", "Ana", lang=lang)
                self.assertEqual((code, f"<h1>{nema}</h1><p><a href=/>{imena[0]}</a></p>" in b.decode()), (404, True), lang)
                code, _h, b = self.zovi("/strategije", "Ana", lang=lang)
                self.assertEqual((code, f"<a href=/tokens>← {imena[1]}</a>" in b.decode(), uloga in b.decode()), (403, True, True), lang)
            pagecache.clear()
            self.addCleanup(pagecache._failed.clear)
            self.addCleanup(time.sleep, .6)
            with mock.patch.object(run_ui, "build_in_child", side_effect=lambda v: time.sleep(.5) or (503, b"")):
                b = self.zovi("/kol", "Ana")[2].decode()
                self.assertIn("<a href=/wallets>Novčanici</a> · <a href=/tokens>Memecoini</a> · <a href=/>Danas</a>", b)
                self.assertIn("The server is busy with another job", self.zovi("/kol", "Ana", lang="en")[2].decode())
            for p in ("/pojmovnik", "/vodic"):
                for lang, novo, staro in (("hr", ("Stranica: Danas", "Stranica: Coini", "Stranica: Memecoini", "Stranica: Meme tržište"), ("Stranica: Pregled", "Stranica: Projekti", "Stranica: Tokeni", "Stranica: Launchpadi")),
                                          ("en", ("Page: Today", "Page: Coins", "Page: Memecoins", "Page: Meme market"), ("Page: Overview", "Page: Tokens", "Page: Launchpads"))):
                    b = self.strana(p, "Ana", lang=lang).decode()
                    for x in novo:
                        self.assertEqual(b.count(f"<h3>{x}<a"), 1, (p, x))
                    for x in (*staro, "Peta stavka izbornika", "The fifth menu item", "na vrhu aplikacije se pojavi", "Što alat sada radi"):
                        self.assertNotIn(x, b, p)
            b = self.strana("/pojmovnik", "Ana").decode()
            self.assertIn('data-s="stranica danas kako je prošao dan', b.replace("stranica: ", "stranica "))      # what the page's own search looks through
            self.assertIn('<a href="/tokens">Otvori Memecoini</a>', b)
            self.assertEqual([x in b for x in ('<a href="/">Danas</a>', '<a href="/">Pregled</a>')], [True, False])                # where a term is seen
        with tko("nitko"):
            for p, x in (("/pojmovnik", "<h3>Stranica: Tokeni<a"), ("/vodic", "<h3>Stranica: Pregled<a"), ("/strategije", "← Na tokene"), ("/strategije", "Gleda influencere"), ("/nema-takve", ">Na pregled</a>")):
                self.assertIn(x, self.zovi(p, "Ana")[2].decode())


# ---------- the rest of the app -----------------------------------------------------------------------------------------------

class Odvojeno(unittest.TestCase):
    def test_the_ledger_follows_the_word(self):
        """From the day everybody has the new first screen nobody sees the direction any more; while one man looks at the preview all the others still do."""
        from tests import test_zapisnik_offline as Z
        z = Z.Smjer("test_the_mark_visible_follows_the_home_page")
        z.setUp()
        self.addCleanup(z.doCleanups)
        for k, (n, vidljivo) in enumerate((("nitko", 1), ("pregled", 1), ("svi", 0))):
            with mock.patch.object(ekran, "nacin", return_value=n), mock.patch.object(Z.J, "SMJER_VIDLJIV_DO", None):
                z.zakljucak(Z.NOW - (3 - k) * Z.D)
                z.prolaz()
            self.assertEqual(z.redovi("smjer24", "vidljivo")[-1], (vidljivo,), n)
        with mock.patch.object(ekran, "nacin", return_value="svi"), mock.patch.object(Z.J, "SMJER_VIDLJIV_DO", Z.NOW + 60):                      # the exact moment, where somebody wrote it down, goes before the word
            z.zakljucak(Z.NOW)
            z.prolaz(Z.NOW + 60)
        self.assertEqual(z.redovi("smjer24", "vidljivo")[-1], (1,))

    def test_who_reads_it(self):
        """The web server alone, and the word also the ledger and the notices, which with it say no direction any more. Nothing that trades or scores."""
        citac, tko_cita = re.compile(r"(?m)^\s*from (?:ui|makrosit) import ([^\n]+)"), {}
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output", "tests")]
            for f in fs:
                if f.endswith(".py"):
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        for ime in re.findall(r"\b(danas|ekran|nauceno|coini|stanje as ST)\b", " ".join(citac.findall(x.read()))):
                            tko_cita.setdefault(ime, set()).add(os.path.relpath(os.path.join(d, f), ROOT))
        self.assertEqual(tko_cita, {"danas": {"run_ui.py", "ui/coini.py", "ui/nauceno.py"}, "ekran": {"run_ui.py", "ui/danas.py", "ui/nauceno.py", "zapisnik/posao.py", "upozorenja/izvori.py"}, "nauceno": {"run_ui.py"}, "coini": {"run_ui.py"},
                                    "stanje as ST": {"ui/danas.py", "ui/coini.py"}})

    def test_no_network_and_nothing_is_written(self):
        for f in ("ui/danas.py", "ui/ekran.py", "makrosit/stanje.py"):
            with open(os.path.join(ROOT, f), encoding="utf-8") as x:
                self.assertNotRegex(x.read(), r"\b(?:INSERT|UPDATE|DELETE)\b|(?i:urllib|requests|https?:|sqlite|binance|bybit|\bokx\b|deribit|coinbase|kraken|llama)", f)
        self.assertEqual(danas.IZVORI, {"hyperliquid", "coingecko"})


if __name__ == "__main__":
    unittest.main()
