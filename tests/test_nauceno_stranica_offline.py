"""Naučeno (29.12., ui/nauceno.py): our record and what the tool has learned. The weeks are those of the forecast's own job, the words fit them in every state, only a reader of the new look
gets the page and no stored copy holds any of it. Offline: made-up prices, the shipped jobs, a server on 127.0.0.1 and, where there is one, a browser (tests/ekran_playwright.js)."""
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
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from prognoza import podaci as F, posao as FP  # noqa: E402
from projekti import podaci as P, serija  # noqa: E402
from tests import test_ekran_offline as TE, test_ucenje_offline as TU  # noqa: E402
from tests.test_bez_izvora_offline import nalazi  # noqa: E402
from tests.test_dan_offline import NOW, TMP, hod, tekst  # noqa: E402
from ucenje import dnevnik as N, podaci as U, posao as UJ  # noqa: E402
from ui import danas, ekran, html as H, nauceno as S, pagecache, prognozastr  # noqa: E402
from zapisnik import podaci as Z, posao as LJ  # noqa: E402

DAY = 86400
DAN = NOW // DAY - 1                 # the last finished day, 27 December 2026; NOW is 28 December at 09:30 in Zagreb
PRVI = NOW - 29 * DAY                # the first morning of our own ranges, 29 November: they start from the close of the 28th
BTC = 49_260
# what the measurement of 28.12.2026. gave: series, sameday: (r, went the same way on so many, of so many large days, level), the day after, days, the first one
VEZE = {"tehno": ((.47, 54, 63, "potvrdeno+"), (-.06, 27, 63, "nema"), 314, "2025-10-14"), "dionice": ((.49, 36, 41, "potvrdeno+"), (-.02, 21, 41, "nema"), 202, "2026-03-19"),
        "zlato": ((.40, 46, 53, "potvrdeno+"), (-.03, 22, 53, "nema"), 264, "2025-12-23"), "euro": ((.28, 36, 53, "potvrdeno+"), (.04, 24, 53, "nema"), 263, "2025-12-24"),
        "dolar": ((-.18, 78, 192, "potvrdeno-"), (.02, 98, 192, "nema"), 959, "2023-02-27")}


def dn(iso):
    return dt.date.fromisoformat(iso).toordinal() - U.NULTI


def stara(tijelo="<h1>Kripto tržište</h1><p>Sada</p>"):
    """A finished page of /trziste in today's look, as the server hands it over."""
    H.otvori("/trziste")
    try:
        return H.page("Kripto tržište", tijelo, "/trziste")
    finally:
        H.otvori(None)


def tjedan(dan, unutar, uzivo=0, lo=90, hi=110, px=100, ishod=None, putem=None, prikazano=None):
    ishod = (100 if unutar else lo * .9 if unutar is not None else None) if ishod is None else ishod
    return {"dan": dn(dan) if isinstance(dan, str) else dan, "px": px, "lo": lo, "hi": hi, "ishod": ishod, "unutar": unutar, "putem": unutar is not None and int(not unutar) if putem is None else putem,
            "uzivo": uzivo, "prikazano": uzivo if prikazano is None else prikazano}


def red(prvi, sto, uzivo=0):
    """Weeks one after another: "1" ended inside, "2" too, but was outside on the way, "0" missed, "." still runs; not shown then: "a" would have been inside, "b" would have missed, "c" its result is
    not here; "-" no range at all."""
    znak = {"1": (1,), "2": (1, 1), "0": (0,), ".": (None,), "a": (1, 0, 0), "b": (0, 1, 0), "c": (None, None, 0)}
    return [tjedan(dn(prvi) + 7 * i, **dict(zip(("unutar", "putem", "prikazano"), znak[x])), uzivo=uzivo) if x != "-" else
            {**dict.fromkeys(F.TJEDAN), "dan": dn(prvi) + 7 * i, "uzivo": uzivo, "prikazano": 0} for i, x in enumerate(sto)]


def sud(h, jutara, prolazi=None, vrsta="cijene7", do=None):
    """One way of guessing with so many mornings that have their result, the newest of them yesterday."""
    treba = {1: 150, 7: 70}[h]
    return {"vrsta": f"ucenje{h}_{vrsta}", "v": "1", "dana": h, "jutara": jutara, "do": do or U.iso(DAN), "treba": treba, "jos_dana": max(0, treba - jutara) * h,
            "presuda": None if prolazi is None else {"prolazi": prolazi}}


def zapis(do, **k):
    hr, en = N.recenice(TU.Dnevnik.brojke(**k))
    return {"do": do, "hr": hr, "en": en, "oducili": bool(k.get("nestalo"))}


ODUCILI = dict(nestalo=[["euro|1", TU.PON - 30 * DAY]])


def d(tjedni=(), prikazano=True, **k):
    """What podaci() gives, made up: twenty-six weeks of the check of the past and one of ours that runs, nothing learned yet."""
    raspon = {"tjedni": list(tjedni), "stanje": {7: {"prikazano": prikazano, "udio": 64.0}}, "kad": NOW, "pogodci": {7: None, 30: None},
              "mjera": {"raspon": {7: {"unutar": 79.2, "razdoblja": 85}}, "do": DAN, "od": DAN - 700, "smjer": [{"znak": f"z{i % 8}", "h": 7, "razina": "nema"} for i in range(16)]}} if tjedni else {}
    return {"now": NOW, "raspon": raspon, "necitljivo": False, "ucenje": {}, "veze": [], "dnevnici": [], **k}


def veze(**razine):
    """Rows as ucenje/podaci.veze() gives them. razine: the levels (the same day, the day after) of single series."""
    return [{"niz": n, "sutra": s, "r": x[s][0], "isto": x[s][1], "velikih": x[s][2], "n": x[2] - s, "od": x[3], "do": "2026-12-27", "razina": razine.get(n, [y[3].rstrip("+-") for y in x[:2]])[s]}
            for n, x in VEZE.items() for s in (0, 1)]


# ---------- what it reads -----------------------------------------------------------------------------------------------------

class Baze(unittest.TestCase):
    """The databases of the real jobs. The forecast wrote its first range on 29 November and one every seventh morning since; Bitcoin fell by a quarter in the first of those weeks and then hardly
    moved. As they stood on the first morning, a week later and today."""

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(dir=TMP)
        cls.addClassCleanup(shutil.rmtree, cls.d, True)
        cls.enterClassContext(mock.patch.dict(os.environ, {f"{k.upper()}_DB": f"{cls.d}/{k}.db" for k in ("projekti", "prognoza", "ucenje", "zapisnik", "silom")}))
        n = hod(seme=4, zadnje={"btc": [-.02, -.03, -.10, -.11, -.02, .01, .005, *[.004 * (-1) ** k for k in range(22)]]})
        cls.px = {dn(x): p * BTC / n["btc"][-1][1] for x, p in n["btc"]}
        with contextlib.closing(sqlite3.connect(f"{cls.d}/projekti.db")) as con, con:
            con.executescript(P.SCHEMA + serija.SCHEMA)
            con.executemany("INSERT INTO serija VALUES (?,?,?,NULL,NULL)", [(i, x, p * BTC / n["btc"][-1][1]) for i, r in n.items() for x, p in r])
        with mock.patch.object(FP, "TJEDAN", 10 ** 6):                                             # measured once, on the first morning
            for k, ime in ((0, "prvi"), (7, None), (8, "tjedan"), (14, None), (21, None), (28, None), (29, "danas")):
                FP.prolaz(PRVI + k * DAY, log=lambda *a: None)
                if ime:
                    shutil.copy(f"{cls.d}/prognoza.db", f"{cls.d}/{ime}.db")

    def setUp(self):
        for f in ("ucenje", "zapisnik"):
            with contextlib.suppress(FileNotFoundError):
                os.remove(f"{self.d}/{f}.db")
        self.stanje("danas")

    def stanje(self, ime):
        shutil.copy(f"{self.d}/{ime}.db", f"{self.d}/prognoza.db")
        F._K["v"] = None, {}

    def sql(self, baza, q, *a):
        with contextlib.closing(sqlite3.connect(f"{self.d}/{baza}.db")) as con, con:
            return con.execute(q, a).fetchall()

    def nauci(self, now=NOW, dnevnici=(("2026-W52", {}),)):
        """The learning tool has had its first week: the signs and the frozen versions are written down, the links measured, the diaries kept."""
        with contextlib.closing(UJ.otvori()) as con:
            UJ.upisnik(con, now)
            with con:
                for n, x in VEZE.items():
                    for s in (0, 1):
                        r, isto, velikih, razina = x[s]
                        con.execute("INSERT INTO veza VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (n, s, DAN, dn(x[3]), x[2] - s, r, 9 * r, r, r, razina.rstrip("+-"), isto, velikih, 248))
                        con.execute("INSERT INTO veze VALUES (?,?,?,NULL,NULL,?,?,NULL,0)", (f"{n}|{s}", razina, DAN * DAY, x[2] - s, DAN * DAY))
                for t, k in dnevnici:
                    hr, en = N.recenice(TU.Dnevnik.brojke(**k))
                    con.execute("INSERT INTO dnevnik VALUES (?,?,?,?,?,1,'x')", (t, int(now), json.dumps(hr, ensure_ascii=False), json.dumps(en, ensure_ascii=False), json.dumps(TU.Dnevnik.brojke(**k))))

    def stranica(self, lang="hr", now=NOW):
        html, self.kad = S.stranica(stara(), lang, now)
        return html

    def vidi(self, lang="hr", now=NOW):
        """The words of the view."""
        return tekst(self.stranica(lang, now).split("<div class='ds nu'>")[1].split("</main>")[0])


class Citaci(Baze):
    def test_the_weeks_stand_one_after_another(self):
        """The check of the past and our own ranges join without a gap and without a day in two of them; every number is that of the closes."""
        t = F.citaj(NOW)["tjedni"]
        self.assertEqual([x["dan"] for x in t], list(range(t[0]["dan"], t[0]["dan"] + 7 * len(t), 7)))
        self.assertEqual([x["uzivo"] for x in t], [0] * 26 + [1] * 5)
        self.assertEqual((U.iso(t[0]["dan"]), U.iso(t[26]["dan"]), U.iso(t[-1]["dan"])), ("2026-05-30", "2026-11-28", "2026-12-26"))
        self.assertEqual([x["unutar"] for x in t[26:]], [0, 1, 1, 1, None])
        for x in t:
            self.assertAlmostEqual(x["px"], self.px[x["dan"]], 6)
            if x["unutar"] is not None:
                self.assertAlmostEqual(x["ishod"], self.px[x["dan"] + 7], 6)
                self.assertEqual(x["unutar"], int(x["lo"] <= x["ishod"] <= x["hi"]))
                self.assertEqual(x["putem"], int(any(not x["lo"] <= self.px[x["dan"] + i] <= x["hi"] for i in range(1, 8))))      # by the close of every day on the way
            self.assertEqual((x["prikazano"], set(x)), (x["uzivo"], set(F.TJEDAN)))
        self.assertEqual((t[-1]["ishod"], t[-1]["putem"]), (None, None))

    def test_they_are_the_weeks_of_the_ledger(self):
        """Our own ones: the ledger, which nobody can change afterwards, holds the same ranges with the same verdicts."""
        with contextlib.closing(sqlite3.connect(Z.db_path())) as con, con:
            con.executescript(Z.SCHEMA)
            LJ.rasponi(con, NOW, None, None)
            LJ.ocijeni(con, NOW, [], {})
            self.assertEqual(con.execute("SELECT rok / 86400 - 8, lo, hi, ishod, tocno FROM tvrdnja WHERE vrsta='raspon7' AND coin='btc' ORDER BY rok").fetchall(),
                             [tuple(x[k] for k in ("dan", "lo", "hi", "ishod", "unutar")) for x in F.citaj(NOW)["tjedni"] if x["uzivo"] and x["prikazano"]])

    def test_a_week_that_was_hidden_or_is_missing_keeps_its_place(self):
        """A range is hidden after it has failed often, so a row without those weeks would leave out the bad times."""
        prije = F.citaj(NOW)["tjedni"]
        self.sql("prognoza", "UPDATE zapis SET prikazano=0 WHERE id='btc' AND dan=?", DAN - 15)
        self.sql("prognoza", "DELETE FROM zapis WHERE id='btc' AND dan=?", DAN - 1)                  # his price stopped, the other coins went on
        t = F.citaj(NOW)["tjedni"]
        self.assertEqual([x["dan"] for x in t], [x["dan"] for x in prije])
        self.assertEqual(t[-3], {**prije[-3], "prikazano": 0})
        self.assertEqual(t[-1], {**dict.fromkeys(F.TJEDAN), "dan": DAN - 1, "uzivo": 1, "prikazano": 0})
        self.assertEqual(t[:-3] + t[-2:-1], prije[:-3] + prije[-2:-1])

    def test_the_time_is_that_of_bitcoins_own_range(self):
        """The other coins go on without him, and the page would call his old numbers those of today."""
        self.assertEqual(F.citaj(NOW)["kad"], NOW)
        self.sql("prognoza", "DELETE FROM zapis WHERE id='btc' AND ts=?", NOW)
        self.assertEqual(F.citaj(NOW)["kad"], PRVI + 28 * DAY)

    def test_what_cannot_be_read_is_not_empty(self):
        """prognoza/ and ucenje/ say which of the two it is; other pages go on treating both alike."""
        self.assertIsNot(F.citaj(NOW), F.NECITLJIVO)
        self.assertFalse(U.necitljivo())                                                           # there is no file
        for ime in ("prognoza", "ucenje"):
            with open(f"{self.d}/{ime}.db", "wb") as f:
                f.write(b"nije baza" * 500)
        F._K["v"] = None, {}
        self.assertIs(F.citaj(NOW), F.NECITLJIVO)
        self.assertTrue(U.necitljivo() and not F.NECITLJIVO)
        for ime in ("prognoza", "ucenje"):
            os.remove(f"{self.d}/{ime}.db")
        self.assertIsNot(F.citaj(NOW), F.NECITLJIVO)
        UJ.otvori().close()
        self.assertFalse(U.necitljivo())                                                           # there, and nothing in it yet

    def test_the_diaries(self):
        self.assertEqual(U.dnevnici(), [])
        self.nauci(dnevnici=(("2026-W51", {}), ("2026-W53", ODUCILI), ("2026-W52", {}), ("2027-W01", {})))
        x = U.dnevnici()
        self.assertEqual([(y["do"], y["oducili"], len(y["hr"]), len(y["en"])) for y in x], [("2027-01-10", False, 5, 5), ("2027-01-03", True, 5, 5), ("2026-12-27", False, 5, 5), ("2026-12-20", False, 5, 5)])
        self.assertEqual(x[1]["en"][2], "The hint from 28 Nov is no longer there: the euro and Bitcoin.")
        with open(f"{self.d}/ucenje.db", "wb") as f:
            f.write(b"nije baza" * 500)
        self.assertEqual(U.dnevnici(), [])


# ---------- the words ---------------------------------------------------------------------------------------------------------

class Rijeci(unittest.TestCase):
    def kaze(self, f, x, lang="hr"):
        return tekst(f(x, lang))

    def kvadrati(self, x):
        """[(the line under a row of squares, its squares: 1 full, 0 empty, . dashed, - a dash)]."""
        return [(tekst(ispod), "".join({"da": "1", "ne": "0", "tr": ".", "nt": "-"}[c] for c in re.findall(r'<i class="nu-q (..)"', polja)))
                for polja, ispod in re.findall(r"<div class=nu-k [^>]*>(.*?)</div><p class=ds-x>(.*?)</p>", S._zapis(x, "hr"))]

    def test_the_title_counts_the_weeks_that_ended_inside(self):
        """Ended, never held: in 6 of the 21 weeks of December 2026 that count, Bitcoin was outside for hours."""
        for sto, hr, en in (("1", "U 1 od 1 tjedna", "In 1 of 1 week"), ("0" + "2" * 20, "U 20 od 21 tjedna", "In 20 of 21 weeks"), ("1" * 22 + "0" * 4, "U 22 od 26 tjedana", "In 22 of 26 weeks"),
                            ("1" * 33, "U 33 od 33 tjedna", "In 33 of 33 weeks"), ("0" * 12, "U 0 od 12 tjedana", "In 0 of 12 weeks")):
            x = d(red("2026-06-28", sto))
            self.assertTrue(self.kaze(S._zapis, x).startswith(f"{hr} cijena je završila u rasponu. Raspon su dvije cijene između kojih bi Bitcoin mogao biti za sedam dana."), sto)
            self.assertTrue(self.kaze(S._zapis, x, "en").startswith(f"{en} the price ended inside the range. The range is two prices between which Bitcoin could be after seven days."), sto)
        for t in S.TX.values():
            self.assertLessEqual(max(len(t["h1"].format(k=100, n=104, t=x)) for x in t["t"]), 60)
            self.assertLessEqual(max(len(t["h1_0"]), len(t["h1_ne"])), 60)

    def test_the_page_says_when_the_price_left_the_range_on_the_way(self):
        for sto, hr, en in (("2212" + "1" * 18 + "0" * 4, "U barem 3 od tih 22 tjedna cijena je putem bila i izvan raspona.", "In at least 3 of those 22 weeks it was also outside on the way."),
                            ("2" + "0" * 5, "U barem 1 od tih 1 tjedna", "In at least 1 of those 1 week"), ("1" * 5 + "0" * 3, None, None)):       # a week that missed was outside anyway and is not counted
            x = d(red("2026-06-28", sto))
            for lang, s in (("hr", hr), ("en", en)):
                self.assertEqual("putem" in self.kaze(S._zapis, x) or "on the way" in self.kaze(S._zapis, x, "en"), bool(s))
                self.assertIn(s or "", self.kaze(S._zapis, x, lang))

    def test_the_worst_miss(self):
        """The one that ended farthest past the end of its range, by its share: up and down alike, in the check of the past or of our own, shown or not."""
        svi = [tjedan("2026-08-16", 0, lo=59561, hi=66369, px=62873, ishod=77804), tjedan("2026-11-08", 0, lo=70471, hi=79440, px=74821, ishod=65330), tjedan("2026-11-29", 0, 1, lo=56399, hi=63833, px=60001, ishod=46405),
               tjedan("2026-12-06", 1, 1)]
        self.assertIn("Najveći promašaj: tjedan od 29. studenoga, raspon 56.399 do 63.833 $, na kraju 46.405 $.", self.kaze(S._zapis, d(svi)))
        self.assertIn("Worst miss: the week from November 29, range $56,399 to $63,833, at the end $46,405.", self.kaze(S._zapis, d(svi), "en"))
        self.assertIn("tjedan od 16. kolovoza, raspon 59.561 do 66.369 $, na kraju 77.804 $.", self.kaze(S._zapis, d(svi[:2])))
        self.assertNotIn("promašaj", self.kaze(S._zapis, d(svi[3:])))
        self.assertIn("tjedan od 29. studenoga 2026, raspon", self.kaze(S._zapis, {**d(svi), "now": NOW + 300 * DAY}))      # a year later it would read as this one
        svi[3] = tjedan("2026-12-06", 0, 1, lo=26251, hi=30764, px=28418, ishod=21000, prikazano=0)
        self.assertIn("tjedan od 6. prosinca, raspon 26.251 do 30.764 $, na kraju 21.000 $. Taj raspon nismo pokazali.", self.kaze(S._zapis, d(svi)))
        self.assertIn("at the end $21,000. We did not show that range.", self.kaze(S._zapis, d(svi), "en"))

    def test_the_page_says_which_weeks_are_which(self):
        """Under the title, under the squares and in both tables: what was worked out afterwards is not something we said."""
        proslost, znalo = red("2026-06-28", "01" * 13), lambda x: "Izračunato poslije: samo iz cijena koje su se tada znale." in tekst(S._zadnja(x, "hr").split("<details")[1])   # noqa: E731
        x = d([*proslost, *red("2026-12-27", ".", 1)])                                              # the first day
        self.assertEqual(self.kvadrati(x), [("izračunato poslije, od 28. 6. 13 od 26", "01" * 13), ("rečeno unaprijed, od 27. 12. traje do 3. 1.", ".")])
        self.assertTrue("za sedam dana. Te smo tjedne izračunali poslije. izračunato" in self.kaze(S._zapis, x) and "seven days. We worked these weeks out afterwards. worked" in self.kaze(S._zapis, x, "en"))
        self.assertTrue(znalo(x) and "Crtkan" not in self.kaze(S._zapis, x))                        # the line under the only dashed square says it
        x = d([*proslost, *red("2026-11-29", "0111.", 1)])
        self.assertEqual(self.kvadrati(x), [("izračunato poslije, od 28. 6. 13 od 26", "01" * 13), ("rečeno unaprijed, od 29. 11. 3 od 4", "0111.")])
        self.assertTrue(self.kaze(S._zapis, x).startswith("U 16 od 30 tjedana cijena") and "sedam dana. Unaprijed smo rekli samo 4, ostale smo izračunali poslije. izračunato" in self.kaze(S._zapis, x))
        self.assertIn("We said only 4 in advance and worked out the others afterwards. worked out", self.kaze(S._zapis, x, "en"))
        self.assertTrue("Crtkan: tjedan još traje." in self.kaze(S._zapis, x) and "Dashed: the week is still running." in self.kaze(S._zapis, x, "en"))
        for nasi, n, unatrag in (("1" * 19, 45, True), ("1" * 20, 20, False), ("10" * 30 + ".", 60, False), ("1" * 19 + "ab" * 5, 45, True)):       # our own weeks speak alone from the twentieth
            x = d([*proslost, *red("2026-12-27", nasi, 1)])                                                                                         # on, as on the page of the forecast
            x["now"] += 7 * DAY * len(nasi)
            self.assertIn(f" od {n} tjedana cijena je završila", self.kaze(S._zapis, x))
            self.assertEqual((len(self.kvadrati(x)), znalo(x), "Svaki smo rekli unaprijed." in self.kaze(S._zapis, x)), (1 + unatrag, unatrag, not unatrag))
        self.assertEqual(F.BROJI[7], 20)

    def test_what_was_not_shown_and_what_is_missing_has_its_place(self):
        """January to March 2027, made up: the range was hidden after two misses, and the row went on without those weeks as if there had been none."""
        x = d([*red("2026-06-28", "1" * 26), *red("2026-12-27", "1010abaaaaa", 1)])
        x["now"] = (dn("2027-03-14") + 1.3) * DAY
        t = self.kaze(S._zapis, x)
        self.assertEqual(self.kvadrati(x)[1], ("rečeno unaprijed, od 27. 12. 2 od 4", "1010-------"))
        self.assertTrue(t.startswith("U 28 od 30 tjedana") and "Unaprijed smo rekli samo 4," in t and "Crtica: raspon tada nismo pokazali, a promašio bi 1 od 7 puta." in t, t)
        self.assertIn("Dash: range not shown, it would have missed 1 of 7 times.", self.kaze(S._zapis, x, "en"))
        for sto, kada, polja, hr in (("1-1", 22.3, "1-1", "Crtica: za 1 tjedan nemamo podatke."), ("1--1a", 36.3, "1--1-", "Crtica: raspon tada nismo pokazali, a promašio bi 0 od 1 puta; za 2 tjedna nemamo podatke."),
                                     ("1c", 15.3, "1", ""), ("1c", 17.3, "1-", "Crtica: raspon tada nismo pokazali."), ("1-", 8.3, "1", ""), ("1-", 9.3, "1-", "Crtica: za 1 tjedan nemamo podatke."), ("1.", 9.3, "1.", "Crtkan")):
            x = d(red("2026-12-27", sto, 1))
            x["now"] = (dn("2026-12-27") + kada) * DAY                                               # a hidden week that runs, and a morning that is not over yet, are not drawn
            self.assertEqual([k for _i, k in self.kvadrati(x)], [polja], (sto, kada))
            self.assertIn(hr, self.kaze(S._zapis, x))
            self.assertEqual("Crtica" in self.kaze(S._zapis, x), hr.startswith("Crtica"))
        x = d([*red("2026-06-28", "1" * 26), *red("2026-12-27", "ab", 1)], prikazano=False)          # hidden from the first morning on: nothing was said in advance yet
        x["now"] = (dn("2026-12-27") + 15.3) * DAY
        self.assertEqual(self.kvadrati(x)[1], ("raspon nismo pokazali, od 27. 12.", "--"))
        self.assertTrue("rečeno unaprijed" not in self.kaze(S._zapis, x) and "Te smo tjedne izračunali poslije." in self.kaze(S._zapis, x))
        x["raspon"]["tjedni"][-2:] = red("2026-12-27", "--", 1)
        self.assertEqual(self.kvadrati(x)[1], ("nemamo podatke, od 27. 12.", "--"))

    def test_a_result_that_is_late_is_not_on_its_way(self):
        for kasni, polje in ((0, "."), (.9, "."), (1.1, "-"), (30, "-")):
            x = d([*red("2026-06-28", "1" * 25), tjedan("2026-12-20", None, 1)])                    # its last day ended on the 28th at midnight
            x["now"] = (dn("2026-12-28") + kasni) * DAY
            self.assertEqual("".join(k for _i, k in self.kvadrati(x)), "1" * 25 + polje, kasni)

    def test_while_the_range_is_hidden_the_page_says_so(self):
        for lang, s in (("hr", "Raspon trenutačno ne prikazujemo: u zadnje vrijeme cijena je nakon 7 dana bila unutar njega u 64 od 100 slučajeva"),
                        ("en", "We are not showing the range right now: lately the price was inside it after 7 days in 64 of 100 cases")):
            h = S._zadnja(d(red("2026-06-28", "0" * 10 + "1" * 16), prikazano=False), lang)
            self.assertIn(s, tekst(h.split("<details")[0]))                                          # in sight, under the four weeks
            self.assertNotIn(s, tekst(S._zadnja(d(red("2026-06-28", "1" * 26)), lang)))

    def test_the_last_four_weeks_and_all_of_them_closed(self):
        x = d([*red("2026-06-28", "1" * 24), tjedan("2026-12-13", 0, lo=56399.4, hi=63833.2, ishod=46405.1), tjedan("2026-12-20", 1), tjedan("2026-12-27", None, 1)])
        for lang, redak, naslov, znak in (("hr", "13. 12. 56.399 do 63.833 $ 46.405 $", "Zadnja četiri tjedna Prognoza Tjedan od Raspon Na kraju izračunato poslije 29. 11.", "promašaj"),
                                          ("en", "Dec 13 $56,399 to $63,833 $46,405", "The last four weeks Forecast Week from Range At the end worked out afterwards Nov 29", "miss")):
            h = S._zadnja(x, lang)
            gore, dolje = h.split("<details")
            self.assertTrue(tekst(gore).startswith(naslov) and redak in tekst(gore), tekst(gore))
            self.assertEqual((gore.count("<tr>"), dolje.count("<tr>"), gore.count("<b>"), gore.count("<tr class=nu-g>")), (5, 27, 1, 1))
            self.assertEqual(re.findall(r'<i class="nu-q ne"([^>]*)>', gore), [f' role=img aria-label="{znak}"'])            # the square says the verdict aloud, a reader without eyes had three numbers
            self.assertIn(f'<a href="{prognozastr.PUT}">', gore)                                     # where today's range stands
            self.assertIn(prognozastr._koliko(x["raspon"], 7, lang), h)                              # the same share as on Danas and in the forecast
            self.assertIn(S.TX[lang]["peti"], dolje)                                                 # and how often a range should miss
        self.assertEqual(S._zadnja(d(red("2026-12-06", "111")), "hr"), "")

    def test_the_tables_say_whose_range_it_was(self):
        """A line over the rows, wherever it changes: worked out afterwards, said in advance, not shown."""
        def redovi(x):
            h = S._zadnja(x, "hr").split("<details")[0]
            return [re.sub(r" [\d,]+ do .*", "", tekst(r)) for r in re.findall(r"<tr.*?</tr>", h, re.S)[1:]]
        x = d([*red("2026-06-28", "1" * 24), *red("2026-12-13", "11.", 1)])
        self.assertEqual(redovi(x), ["izračunato poslije", "29. 11.", "6. 12.", "rečeno unaprijed", "13. 12.", "20. 12."])
        x = d([*red("2026-06-28", "1" * 26), *red("2026-12-27", "1a-1c", 1)])                         # the weeks of the calendar, not the last four that went well
        x["now"] = (dn("2027-01-24") + 8 + 1.3) * DAY
        self.assertEqual(redovi(x), ["raspon nismo pokazali", "3. 1.", "nemamo podatke", "10. 1. – –", "rečeno unaprijed", "17. 1.", "raspon nismo pokazali", "24. 1."])
        h = S._zadnja(x, "hr").split("<details")[0]
        self.assertEqual(re.findall(r'<i class="nu-q (..)" role=img aria-label="([^"]+)"', h), [("da", "unutar"), ("nt", "nema podatka"), ("da", "unutar"), ("nt", "nema podatka")])
        self.assertIn("90,00 do 110,00 $</td><td class=n>–</td>", h.replace("\u00a0", " "))          # a range whose price has not come

    def test_the_direction_is_not_shown(self):
        """How many ways of guessing were tried and how many gave a hint, and what has to happen before anything is shown. No chance, no per cent, no side."""
        u = lambda n, ceka, znakova=(), *s: {"pitanja": {"upisano": 4, "svih": 248, "smjer": n, "ceka": ceka, "znakova": list(znakova), "suprotno": ["sutra_euro"]}, "sudovi": list(s)}   # noqa: E731
        for ucenje, hr, en in (
                (u(168, 4, (), sud(1, 0), sud(7, 0), sud(1, 0, vrsta="trziste")), "Ne pokazujemo. Uz 8 poznatih znakova iz prognoze provjerili smo još 168 načina da se pogodi rast ili pad. Nijedan nije prošao. Još 4 "
                 "čekaju dovoljno podataka. Kad bismo to pokazali Svaku procjenu zapišemo prije nego što se zna ishod i više je ne mijenjamo. Pokazat ćemo je tek ako kroz 150 jutara bude bolja od pogađanja. "
                 "0 od 150 sud najranije 31. 5.",
                 "We do not show it. Besides the 8 well-known signs of the forecast we checked 168 more ways to guess a rise or a fall. None passed. 4 more wait for enough data. When we would show it We "
                 "record every estimate before the outcome is known and never change it. We will show it only if it does better than guessing over 150 mornings. 0 of 150 earliest verdict May 31"),
                (u(171, 1, ("a",), sud(1, 28), sud(7, 4)), "provjerili smo još 171 način da se pogodi rast ili pad. Naznaku daje 1, a to još nije dokaz. Još 1 čeka dovoljno podataka.",
                 "we checked 171 more ways to guess a rise or a fall. 1 gives a hint, which is no proof yet. 1 more waits for enough data."),
                (u(172, 0, ("a", "b"), sud(1, 28)), "još 172 načina da se pogodi rast ili pad. Naznaku daju 2, a to još nije dokaz. Kad bismo", "2 give a hint, which is no proof yet. When we would show it"),
                (u(175, 0, (), sud(1, 150, False), sud(1, 150, False, "sredina"), sud(7, 21), sud(7, 0, vrsta="trziste")), "tek ako kroz 70 tjedana bude bolja od pogađanja. Načini procjene: presuđeno 2, prošlo 0. "
                 "21 od 70 sud najranije 6. 12. 2027.", "over 70 weeks. Ways of guessing: 2 judged, 0 passed. 21 of 70 earliest verdict Dec 6, 2027"),
                (u(175, 0, (), sud(1, 150, False), sud(7, 70, True)), "tek ako bude bolja od pogađanja. Načini procjene: presuđeno 2, prošlo 1.", "only if it does better than guessing. Ways of guessing: 2 judged, 1 passed.")):
            for lang, s in (("hr", hr), ("en", en)):
                t = self.kaze(S._smjer, d(red("2026-06-28", "1" * 26), ucenje=ucenje), lang)
                self.assertIn(s, t)
                self.assertNotRegex(t, r"%|(?i:\bupisan|sutra_|gore|dolje|\bup\b|\bdown\b)|24[48]")      # nor the number of all that was ever looked at: 76 of those never asked about up or down
        self.assertNotIn("nu-s><b>Kad bismo to pokazali</b><p class=ds-s></p>", S._smjer(d(), "hr"))

    def test_the_two_pages_give_one_count_of_the_well_known_signs(self):
        """The view beside this one says how many of them it has checked; one that holds is said here in its own words, and then "none passed" is said of the others only."""
        ucenje = {"pitanja": {"upisano": 4, "svih": 248, "smjer": 168, "ceka": 0, "znakova": []}, "sudovi": []}
        x = d(red("2026-06-28", "1" * 26), ucenje=ucenje)
        for z in x["raspon"]["mjera"]["smjer"][:2]:
            z["razina"] = "premalo"
        x["raspon"]["mjera"]["smjer"] = [z for z in x["raspon"]["mjera"]["smjer"] if z["znak"] != "z7"]
        x["raspon"]["mjera"]["smjer"][8]["razina"] = "premalo"                                       # z0 in both of its horizons has too little data now, z7 is not there: six are left, and z1
        n = int(re.search(r"provjerili smo (\d+) poznatih", prognozastr._smjer(x["raspon"], "hr")[0])[1])
        self.assertEqual(n, 6)
        self.assertIn(f"Uz {n} poznatih znakova iz prognoze provjerili smo još 168 načina", self.kaze(S._smjer, x))
        x["raspon"]["mjera"]["smjer"][5].update(znak="prosjek50", razina="potvrdeno", poslije=[60, 40], n=300, razdoblja=40)
        t = self.kaze(S._smjer, x)
        self.assertIn(prognozastr._smjer(x["raspon"], "hr")[0] + " Provjerili smo i 168 načina da se pogodi rast ili pad. Nijedan nije prošao.", t)
        self.assertIn("a zasad vrijedi 1. Provjerili", t)
        self.assertIn("Ne pokazujemo. Provjerili smo 168 načina da se pogodi rast ili pad.", self.kaze(S._smjer, d(ucenje=ucenje)))       # the forecast has measured nothing

    def test_when_the_verdict_can_come(self):
        """On a Monday, in the step after a Sunday; "28 May" was a Friday. Until then the count stands at what is needed."""
        def desno(sada, *a, **k):
            x = d(red("2026-06-28", "1" * 26), ucenje={"pitanja": {}, "sudovi": [sud(*a, **k)]})
            x["now"] = (dn(sada) + .3) * DAY
            h = S._smjer(x, "hr")
            return tekst(re.search(r"<p class=ds-x>(.*?)</p>", h)[1]), int(re.search(r"width:(\d+)%", h)[1])
        for sada, a, do, kaze, siroko in (("2026-12-29", (1, 0), "2026-12-29", "0 od 150 sud najranije 31. 5.", 0), ("2026-12-30", (1, 1), "2026-12-29", "1 od 150 sud najranije 31. 5.", 1),
                                          ("2027-05-28", (1, 149), "2027-05-27", "149 od 150 sud najranije 31. 5.", 99), ("2027-05-29", (1, 150), "2027-05-28", "150 od 150 čeka ocjenu", 100),
                                          ("2027-05-31", (1, 153), "2027-05-30", "150 od 150 čeka ocjenu", 100), ("2027-01-18", (7, 3), "2027-01-17", "3 od 70 sud najranije 1. 5. 2028.", 4),
                                          ("2027-01-24", (7, 3), "2027-01-17", "3 od 70 sud najranije 1. 5. 2028.", 4), ("2027-03-21", (1, 28), "2027-01-27", "28 od 150 stanje 27. 1.", 19),
                                          ("2027-01-12", (1, 0), "2026-12-29", "0 od 150 stanje 29. 12.", 0), ("2027-02-02", (7, 3), "2027-01-17", "3 od 70 stanje 17. 1.", 4)):
            self.assertEqual(desno(sada, *a, do=do), (kaze, siroko), (sada, a))                      # the date stands still between two results, and goes when the job has stopped
        self.assertEqual({dt.date.fromisoformat(x).weekday() for x in ("2027-05-31", "2028-05-01")}, {0})

    def test_before_the_register_is_written_the_forecasts_own_check_speaks(self):
        t = self.kaze(S._smjer, d(red("2026-06-28", "1" * 26)))
        self.assertIn("Ne pokazujemo. Kamo će cijene, gore ili dolje, ne znamo: provjerili smo 8 poznatih znakova kroz zadnje dvije godine i nijedan to nije pouzdano rekao. Kad bismo to pokazali", t)
        self.assertIn("Kamo ide cijena Ne pokazujemo. Kad bismo to pokazali Svaku procjenu zapišemo", self.kaze(S._smjer, d()))

    def test_what_goes_together(self):
        h = S._veze(d(veze=veze()), "hr")
        t, brojke = (tekst(x) for x in h.split("<details"))
        self.assertTrue(t.startswith("Što ide zajedno s Bitcoinom Inače je istog dana s Bitcoinom povezano svih 5. Dan poslije te veze više nema. isti dan dan poslije Tehnološke dionice potvrđeno nema veze "
                                     "Velike američke dionice potvrđeno nema veze Zlato potvrđeno nema veze Euro potvrđeno nema veze Dolar u suprotnom smjeru potvrđeno nema veze Potvrđeno: vrijedilo je"), t)
        self.assertEqual((t.count("suprotnom"), re.findall(r"\d+ od \d+|[−\d],\d", t)), (1, []))     # the numbers are closed
        self.assertIn("Tehnološke dionice 314 dana, od 14. 10. 2025. do 27. 12. 54 od 63 0,47 27 od 63 −0,06 Velike američke dionice 202 dana, od 19. 3. do 27. 12. 36 od 41", brojke)
        self.assertIn("Dolar 959 dana, od 27. 2. 2023. do 27. 12. 78 od 192 −0,18 98 od 192 0,02", brojke)
        en = self.kaze(S._veze, d(veze=veze()), "en")
        self.assertIn("Usually all 5 are linked with Bitcoin on the same day. The day after, that link is gone. same day day after Technology shares confirmed no link", en)
        self.assertIn("The dollar the opposite way confirmed no link Confirmed: it held earlier and lately. It can stop.", en)
        self.assertIn("314 days, from Oct 14, 2025 to Dec 27", en)

    def test_what_goes_together_in_every_other_state(self):
        """A hint is never counted as a link, a lone one is not shown at all (it is no more than chance gives), and what is not known is not called gone."""
        nema, malo, sve = ("nema", "nema"), ("premalo", "premalo"), dict.fromkeys(VEZE, ("nema", "nema"))
        hr10, en10, slabo = "Provjerili smo 10 takvih veza.", "We checked 10 such links.", ("Slabih naznaka: 1 od 10 provjera. Toliko ih da i slučajnost.", "Weak hints: 1 of 10 checks. Chance alone gives about as many.")
        for razine, hr, en, naznaka, sama in (
                (dict(euro=nema), "s Bitcoinom povezano 4 od 5. Dan poslije te veze više nema. isti dan", "Usually 4 of 5 are linked with Bitcoin on the same day. The day after, that link is gone. same", 0, 0),
                (dict.fromkeys(VEZE, ("naznaka", "nema")), "Bitcoinom Zasad nijedna veza nije dovoljno čvrsta. Samo naznaku daje 5 od 10 provjerenih veza. isti dan",
                 "Bitcoin So far no link is firm enough. 5 of 10 links checked give only a hint. same day", 1, 0),
                (dict(sve, zlato=("naznaka", "nema")), "Bitcoinom Zasad nijedna veza nije dovoljno čvrsta. isti dan", "Bitcoin So far no link is firm enough. same day", 0, 1),
                (dict(euro=("potvrdeno", "naznaka")), "povezano svih 5. Dan poslije te veze više nema. isti dan", "all 5 are linked with Bitcoin on the same day. The day after, that link is gone. same day", 0, 1),
                (dict(euro=("potvrdeno", "naznaka"), zlato=("naznaka", "nema")), "povezano 4 od 5. Dan poslije nijedna veza nije potvrđena. Samo naznaku daju 2 od 10 provjerenih veza. isti dan",
                 "4 of 5 are linked with Bitcoin on the same day. The day after, no link is confirmed. 2 of 10 links checked give only a hint. same day", 1, 0),
                (dict(euro=("potvrdeno", "potvrdeno")), "povezano svih 5. Dan poslije veza se još vidi kod 1. isti dan", "The day after, a link is still seen for 1. same day", 0, 0),
                (dict(sve, euro=("nema", "potvrdeno")), "Bitcoinom Dan poslije veza se još vidi kod 1. isti dan", "Bitcoin The day after, a link is still seen for 1. same day", 0, 0),
                (dict(sve, zlato=("nema", "premalo")), "Bitcoinom Zasad nijedna veza nije dovoljno čvrsta. isti dan", "Bitcoin So far no link is firm enough. same day", 0, 0),
                ({n: ("potvrdeno", "premalo") for n in VEZE}, "povezano svih 5. Za dan poslije još nemamo dovoljno podataka. isti", "all 5 are linked with Bitcoin on the same day. For the day after we do not have enough data yet. same", 0, 0),
                (dict(zlato=("potvrdeno", "premalo"), euro=malo), "povezano 4 od 5. Dan poslije te veze nema kod 3 od 5, za ostale još nemamo dovoljno podataka. isti",
                 "that link is gone for 3 of 5, for the others we do not have enough data yet. same", 0, 0),
                (dict.fromkeys(VEZE, malo), "Bitcoinom Još nemamo dovoljno podataka. isti dan", "Bitcoin We do not have enough data yet. same day", 0, 0)):
            for i, s in enumerate((hr, en)):
                h = S._veze(d(veze=veze(**razine)), ("hr", "en")[i])
                self.assertIn(s, tekst(h))
                self.assertEqual((("Naznaka: još nije potvrđeno, može biti i slučajnost. " + hr10, "Hint: not confirmed, it may be chance. " + en10)[i] in tekst(h), slabo[i] in tekst(h)),
                                 (bool(naznaka), bool(sama)), razine)
                self.assertEqual(h.count('class="nu-z naznaka"'), sum(x.count("naznaka") for x in razine.values()) * naznaka, razine)      # the table says what the sentence says
        self.assertNotIn("suprotnom", self.kaze(S._veze, d(veze=veze(dolar=nema))))                  # without a link there is no way it goes
        t = self.kaze(S._veze, d(veze=[x for x in veze() if x["niz"] != "euro" and (x["niz"], x["sutra"]) != ("zlato", 1)]))
        self.assertTrue("svih 4" in t and "Euro" not in t and "Zlato potvrđeno premalo podataka" in t and "Zlato 264 dana, od 23. 12. 2025. do 27. 12. 46 od 53 0,40 – Dolar" in t, t)
        self.assertEqual([self.kaze(S._veze, d(), j) for j in ("hr", "en")], ["Što ide zajedno s Bitcoinom Još nije izmjereno.", "What goes together with Bitcoin Not measured yet."])

    def test_old_links_say_from_when_they_are(self):
        """They are measured on Mondays up to the Sunday before. In March, with a learning tool that had stopped in December, they stood in the present tense under the fresh time of the forecast."""
        for dana, stanje in ((1.3, False), (8.4, False), (10.5, True), (84, True)):
            x = {**d(veze=veze()), "now": (DAN + dana) * DAY}
            for lang, s in (("hr", "Što ide zajedno s Bitcoinom stanje 27. 12. Inače"), ("en", "What goes together with Bitcoin as of Dec 27 Usually")):
                self.assertEqual(self.kaze(S._veze, x, lang).startswith(s), stanje, dana)

    def test_what_cannot_be_read_is_not_called_empty(self):
        """A database that is being written, after a year of record: "Our record is only beginning." would not be true."""
        x = {**d(necitljivo=True), "raspon": F.NECITLJIVO}
        for lang, zapis_, nije, brojke in (("hr", "Naš zapis trenutačno nije dostupan.", "Trenutačno nije dostupno.", "bolja od pogađanja. Brojke trenutačno nisu dostupne."),
                                           ("en", "Our record is not available right now.", "Not available right now.", "better than guessing. The numbers are not available right now.")):
            self.assertEqual(self.kaze(S._zapis, x, lang), zapis_)
            self.assertTrue(self.kaze(S._veze, x, lang).endswith(nije) and self.kaze(S._dnevnik, x, lang).endswith(nije) and self.kaze(S._smjer, x, lang).endswith(brojke))
        t = self.kaze(S._smjer, d(red("2026-06-28", "1" * 26), ucenje={"pitanja": {"smjer": 168, "ceka": 4}, "sudovi": None}))     # the ledger alone
        self.assertTrue("168 načina" in t and t.endswith("Brojke trenutačno nisu dostupne.") and "od 150" not in t, t)
        for f, prazno in ((S._zapis, "Naš zapis tek počinje."), (S._veze, "Još nije izmjereno."), (S._dnevnik, "Prvi još nije napisan.")):
            self.assertTrue(self.kaze(f, d()).endswith(prazno))

    def test_the_diary(self):
        """The newest one open with its five parts, the older ones closed under it."""
        x = d(dnevnici=[zapis("2026-12-27"), zapis("2026-12-20", pomak=2.5), zapis("2026-12-13", prvi=True)])
        for lang, naslov, stariji in (("hr", "Dnevnik tjedan do 27. 12. Tjedan Bitcoin je u tjednu pao 3,1 %.", "Stariji dnevnici tjedan do 20. 12. Tjedan Bitcoin je u tjednu porastao 2,5 %."),
                                      ("en", "Diary week to Dec 27 The week Over the week Bitcoin fell 3.1%.", "Older diaries week to Dec 20 The week Over the week Bitcoin rose 2.5%.")):
            novi, stari = S._dnevnik(x, lang).split("<details class=ds-sve>")
            self.assertTrue(tekst(novi).startswith(naslov) and tekst(stari).startswith(stariji))
            self.assertEqual((novi.count("<li>"), stari.count("<li>"), stari.count("<h3>")), (5, 10, 2))
            for a, b in zip(S.TX[lang]["dijelovi"], x["dnevnici"][0][lang]):
                self.assertIn(f"{a} {b}".replace("\u00a0", " "), tekst(novi))
        self.assertNotIn("<details", S._dnevnik(d(dnevnici=[zapis("2026-12-27")]), "hr"))
        self.assertEqual([self.kaze(S._dnevnik, d(), j) for j in ("hr", "en")], ["Dnevnik Prvi još nije napisan.", "Diary The first one is not written yet."])

    def test_what_was_unlearned_stands_only_when_there_is_something(self):
        nista, ima = zapis("2026-12-27"), zapis("2026-12-20", **ODUCILI)
        self.assertEqual((S._oducili(d(), "hr"), S._oducili(d(dnevnici=[nista]), "hr")), ("", ""))
        self.assertIn("Ovaj tjedan ništa.", self.kaze(S._dnevnik, d(dnevnici=[nista])))
        for dnevnici in ([ima], [nista, ima]):
            x = d(dnevnici=dnevnici)
            self.assertEqual([self.kaze(S._oducili, x, j) for j in ("hr", "en")], ["Što više ne vrijedi tjedan do 20. 12. Naznaka od 28.11. više se ne vidi: euro i Bitcoin.",
                                                                                   "What no longer holds week to Dec 20 The hint from 28 Nov is no longer there: the euro and Bitcoin."])
        self.assertNotIn("više se ne vidi", self.kaze(S._dnevnik, d(dnevnici=[ima, nista])))        # said once: in its own block, not in the open diary beside it
        self.assertEqual(S._dnevnik(d(dnevnici=[ima]), "hr").count("<li>"), 4)


# ---------- the page ----------------------------------------------------------------------------------------------------------

BLOKOVI = {"hr": ("Zadnja četiri tjedna", "Kamo ide cijena", "Što ide zajedno s Bitcoinom", "Dnevnik", "Analiza: prate li memecoini tržište", "Mjerenje, nije savjet."),
           "en": ("The last four weeks", "Where the price goes", "What goes together with Bitcoin", "Diary", "Analysis: do memecoins follow the market", "A measurement, not advice.")}


class Stranica(Baze):
    def test_the_first_day(self):
        """What he sees on the 29th: the check of the past and a week that has just begun; nothing learned yet, and every block says so in one line."""
        self.stanje("prvi")
        n = sum(x["unutar"] or 0 for x in F.citaj(PRVI)["tjedni"])
        for lang, naslov, redci in (("hr", f"U {n} od 26 tjedana cijena je završila u rasponu.", ("Te smo tjedne izračunali poslije.", "rečeno unaprijed, od 28. 11. traje do 5. 12.", "Na kraju izračunato poslije 31. 10.",
                                                                                                    "Ne pokazujemo.", "Bitcoinom Još nije izmjereno.", "Dnevnik Prvi još nije napisan.")),
                                    ("en", f"In {n} of 26 weeks the price ended inside the range.", ("We worked these weeks out afterwards.", "said in advance, from Nov 28 runs until Dec 5",
                                                                                                    "At the end worked out afterwards Oct 31", "We do not show it.", "Bitcoin Not measured yet.",
                                                                                                    "Diary The first one is not written yet."))):
            t = self.vidi(lang, PRVI)
            self.assertTrue(t.startswith(naslov), t[:80])
            for s in (*redci, *BLOKOVI[lang]):
                self.assertIn(s, t)
            self.assertNotIn(S.TX[lang]["oducili"], t)
            self.assertNotRegex(t, r"(?i)naš raspon|our range|držao|\bheld in\b")                    # on this day there is no range that we had said and that is over
        self.assertFalse(os.path.exists(f"{self.d}/ucenje.db"))                                    # a reader never makes a file

    def test_our_first_week_missed(self):
        self.stanje("tjedan")
        t, x = self.vidi(now=PRVI + 8 * DAY), F.citaj(PRVI + 8 * DAY)["tjedni"][26]
        self.assertIn("rečeno unaprijed, od 28. 11. 0 od 1", t)
        lo, hi, kraj = (danas._usd(x[k], "hr") for k in ("lo", "hi", "ishod"))
        self.assertIn(f"Najveći promašaj: tjedan od 28. studenoga, raspon {lo[:-2]} do {hi}, na kraju {kraj}.".replace("\u00a0", " "), t)
        self.assertRegex(t, r"Zadnja četiri tjedna Prognoza Tjedan od Raspon Na kraju izračunato poslije 7\. 11\. .* rečeno unaprijed 28\. 11\. [\d.]+ do [\d.]+ \$ [\d.]+ \$ Prikaži brojke")

    def test_a_month_later(self):
        self.nauci(dnevnici=(("2026-W51", ODUCILI), ("2026-W52", {})))
        for lang in ("hr", "en"):
            t, i = self.vidi(lang), 0
            for s in ({"hr": "tjedana cijena je završila u rasponu.", "en": "weeks the price ended inside the range."}[lang], *BLOKOVI[lang][:4], S.TX[lang]["oducili"], *BLOKOVI[lang][4:]):
                self.assertIn(s, t[i:])
                i = t.index(s, i)
            self.assertIn({"hr": "Unaprijed smo rekli samo 4, ostale smo izračunali poslije.", "en": "We said only 4 in advance and worked out the others afterwards."}[lang], t)
            self.assertIn({"hr": "rečeno unaprijed, od 28. 11. 3 od 4", "en": "said in advance, from Nov 28 3 of 4"}[lang], t)
        t, p = self.vidi(), U.sazetak(NOW)["pitanja"]
        self.assertEqual((p["smjer"], p["ceka"], p["svih"]), (168, 4, 248))
        self.assertIn("provjerili smo još 168 načina da se pogodi rast ili pad. Nijedan nije prošao. Još 4 čekaju dovoljno podataka.", t)
        self.assertIn("0 od 150 sud najranije 31. 5.", t)

    def test_when_the_range_was_hidden_and_when_his_price_stopped(self):
        """The shipped rows, two weeks of them hidden, one with a worse miss than any other; then without the prices of the last days."""
        self.sql("prognoza", "UPDATE zapis SET prikazano=0 WHERE id='btc' AND h=7 AND dan IN (?,?)", DAN - 15, DAN - 8)
        self.sql("prognoza", "UPDATE zapis SET lo=ishod*2, hi=ishod*3, unutar=0 WHERE id='btc' AND h=7 AND dan=?", DAN - 15)
        F._K["v"] = None, {}
        t = self.vidi()
        self.assertTrue(t.startswith("U 21 od 28 tjedana") and "Unaprijed smo rekli samo 2," in t and "Crtica: raspon tada nismo pokazali, a promašio bi 1 od 2 puta." in t, t)
        self.assertRegex(t, r"Najveći promašaj: tjedan od 12\. prosinca, .* Taj raspon nismo pokazali\.")
        self.assertRegex(t, r"Na kraju rečeno unaprijed 28\. 11\. .* raspon nismo pokazali 12\. 12\. .* 19\. 12\. .* Prikaži brojke")
        self.assertFalse(self.kad[1])
        self.stanje("danas")
        self.sql("prognoza", "DELETE FROM zapis WHERE id='btc' AND ts>?", PRVI + 21 * DAY)
        self.sql("prognoza", "UPDATE zapis SET ishod=NULL, unutar=NULL, putem=NULL WHERE id='btc' AND h=7 AND dan=?", DAN - 8)
        F._K["v"] = None, {}
        t = self.vidi()
        self.assertTrue(t.startswith("U 22 od 29 tjedana") and "Crtica: za 2 tjedna nemamo podatke." in t, t)
        self.assertEqual(self.kad, ("podaci su od 20.\u00a012. u 9:30", True))                       # the other coins have a range of today

    def test_one_voice(self):
        """Never a cause, a direction, an advice, a source or an arrow; each language without a letter of the other; the licence credit of the daily prices once, at the foot, and none without them."""
        self.nauci(dnevnici=(("2026-W51", ODUCILI), ("2026-W52", {})))
        for lang in ("hr", "en"):
            t = self.vidi(lang)
            self.assertNotRegex(t.replace("prije nego što se zna ishod", ""), TU.Dnevnik.ZABRANJENO.pattern.replace("|will (?:rise|fall|be)", "").replace("|savjet", "").replace("|advice", ""))
            self.assertNotRegex(t, r"↑|↓|→|(?i:moglo bi|posto\b)")
            self.assertEqual(nalazi("/trziste", t.replace("Data by CoinGecko API", "")), [])
            self.assertEqual((t.count("Data by CoinGecko API"), t.rstrip().endswith("Data by CoinGecko API")), (1, True))
            if lang == "en":
                self.assertNotRegex(t, "[čćžšđČĆŽŠĐ]")
        os.remove(f"{self.d}/prognoza.db")
        F._K["v"] = None, {}
        self.assertNotIn("CoinGecko", self.vidi())

    def test_what_stays_of_the_page_under_it(self):
        """The frame: its menu with this view open, the arrow up and the words of the long tables. Of the view that was there, nothing."""
        for lang in ("hr", "en"):
            h = self.stranica(lang)
            self.assertIn(f"<title>{S.TX[lang]['naslov']} · MemeSonar", h)
            self.assertEqual((h.count("<div class=scrim data-nav></div><main>"), h.count("</main>"), h.count("id=pglab"), h.count("id=totop"), h.count("<h1"), "Sada</p>" in h), (1, 1, 1, 1, 1, False))
            self.assertEqual(re.findall(r'href="([^"]+)" class="on', h[h.index('<nav class="ms-red"'):h.index("</nav>", h.index('<nav class="ms-red"'))]), [ekran.NAUCENO])
            novo = h[h.index("<div class='ds nu'>"):h.index("</main>")]
            for oznaka in ("div", "details", "summary", "table", "tr", "td", "ul", "li", "p", "b", "i", "span", "small", "a", "h1", "h2"):
                self.assertEqual(len(re.findall(rf"<{oznaka}\b", novo)), novo.count(f"</{oznaka}>"), oznaka)
        self.assertEqual(H.OTVOREN.get(), None)

    def test_from_when_the_numbers_are(self):
        self.stranica()
        self.assertEqual(self.kad, ("ponedjeljak 28.\u00a012. u 9:30", False))
        self.stranica("en", NOW + 1.9 * DAY)
        self.assertEqual(self.kad, ("Monday, Dec\u00a028, 8:30 UTC", False))
        self.stranica(now=NOW + 2.1 * DAY)                                                          # two mornings were missed
        self.assertEqual(self.kad, ("podaci su od 28.\u00a012. u 9:30", True))
        self.sql("prognoza", "DROP TABLE zapis")
        self.stranica()
        self.assertIsNone(self.kad)

    def test_nobodys_data(self):
        os.remove(f"{self.d}/prognoza.db")
        for lang, s in (("hr", "Naš zapis tek počinje. Kamo ide cijena Ne pokazujemo. Kad bismo to pokazali"), ("en", "Our record is only beginning. Where the price goes We do not show it. When we would")):
            t = self.vidi(lang)
            self.assertTrue(t.startswith(s), t[:120])
            self.assertIsNone(self.kad)
            self.assertNotIn(S.TX[lang]["zadnja"], t)

    def test_a_database_that_is_being_written(self):
        """The visitor waits a moment, once for each, and is then told that the numbers are not here, never that there are none."""
        self.nauci(dnevnici=(("2026-W52", {}),))
        with contextlib.closing(sqlite3.connect(Z.db_path())) as con:
            con.executescript(Z.SCHEMA)
        self.assertNotRegex(self.vidi(), "nije dostup|nisu dostup")
        pravi = sqlite3.connect
        for baza, ima, nema in (("zapisnik", ("U 23 od 30", "168 načina", "Brojke trenutačno nisu dostupne.", "povezano svih 5", "tjedan do 27. 12."), "od 150"),
                                ("ucenje", ("U 23 od 30", "Bitcoinom Trenutačno nije dostupno.", "Dnevnik Trenutačno nije dostupno.", "Brojke trenutačno nisu dostupne."), "Još nije izmjereno|Prvi još nije|od 150"),
                                ("prognoza", ("Naš zapis trenutačno nije dostupan.", "168 načina", "povezano svih 5"), "tek počinje|Zadnja četiri")):
            F._K["v"] = None, {}
            with contextlib.closing(pravi(f"{self.d}/{baza}.db", isolation_level=None)) as con, \
                    mock.patch.object(sqlite3, "connect", lambda *a, timeout=5, **k: pravi(*a, timeout=timeout / 10, **k)):                 # a tenth of every wait
                con.execute("BEGIN EXCLUSIVE")
                poceo = time.monotonic()
                t = self.vidi()
                self.assertLess(time.monotonic() - poceo, 1, baza)                                    # 2 seconds (5 for the forecast, as on every page that reads it), not 3 times 5 or 8 times 30
                con.execute("ROLLBACK")
            for s in ima:
                self.assertIn(s, t, baza)
            self.assertNotRegex(t, nema, baza)

    def test_one_broken_part_takes_down_only_itself(self):
        self.nauci(dnevnici=(("2026-W52", ODUCILI),))
        dijelovi = {"_zapis": "cijena je završila u rasponu.", "_zadnja": "Zadnja četiri", "_smjer": "Kamo ide cijena", "_veze": "Što ide zajedno", "_dnevnik": "Dnevnik", "_oducili": "Što više ne vrijedi"}
        for f, s in dijelovi.items():
            with mock.patch.object(S, f, side_effect=ValueError("x"), __name__=f), contextlib.redirect_stdout(io.StringIO()):
                t = self.vidi()
            self.assertNotIn(s, t, f)
            for drugi in set(dijelovi.values()) - {s}:
                self.assertIn(drugi, t, f)

    def test_it_is_quick(self):
        self.nauci()
        self.stranica()
        F._K["v"] = None, {}
        t = time.process_time()
        self.stranica()
        self.assertLess(time.process_time() - t, .3)
        self.assertLess(len(self.stranica()) - len(stara()), 40_000)


class Preglednik(Baze):
    """The limits of the plan on the rendered page, in every state and at every width (tests/ekran_playwright.js): 160 words on the first screen, 6 sizes of letters, targets of 44 px, contrast
    4.5 : 1, no box in a box, nothing that sticks out, the same words without a script."""

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_every_state_at_every_width(self):
        putevi, oduceno = [], (("2026-W50", {}), ("2026-W51", ODUCILI), ("2026-W52", ODUCILI))
        stanja = {"prvi": ("prvi", PRVI, None), "promasaj": ("tjedan", PRVI + 8 * DAY, ()), "mjesec": ("danas", NOW, (("2026-W51", {}), ("2026-W52", {}))), "oduceno": ("danas", NOW, oduceno), "lose": ("danas", NOW, (("2026-W52", {}),)), "nista": (None, NOW, None)}
        with TE.tko("pregled"):
            for ime, (baza, now, dnevnici) in stanja.items():
                self.setUp()
                self.stanje(baza) if baza else os.remove(f"{self.d}/prognoza.db")
                F._K["v"] = None, {}
                if dnevnici is not None:
                    self.nauci(now, dnevnici)
                if ime == "promasaj":                                    # the widest words and prices there can be: six digits, the longest name of a level in both columns
                    self.sql("prognoza", "UPDATE zapis SET px=px*3, lo=lo*3, hi=hi*3, ishod=ishod*3 WHERE id='btc'")
                    self.sql("ucenje", "UPDATE veze SET stanje='premalo' WHERE kljuc LIKE 'tehno|%' OR kljuc LIKE 'zlato|%'")
                    self.sql("ucenje", "UPDATE veze SET stanje='nema' WHERE kljuc LIKE 'dionice|%'")
                    F._K["v"] = None, {}
                    self.assertRegex(self.vidi(now=now), r"raspon \d{3}\.\d{3} do \d{3}\.\d{3} \$, na kraju \d{3}\.\d{3} \$\..* Tehnološke dionice premalo podataka premalo podataka Velike američke dionice nema veze nema veze Zlato premalo")
                if ime == "lose":                                        # all that can go wrong at once: weeks that were hidden or have no price, a hidden range, old links, hints, a ledger that cannot be read
                    self.sql("prognoza", "UPDATE zapis SET prikazano=0 WHERE id='btc' AND h=7 AND dan IN (?,?)", DAN - 15, DAN - 8)
                    self.sql("prognoza", "UPDATE zapis SET ishod=NULL, unutar=NULL, putem=NULL WHERE id='btc' AND h=7 AND dan=?", DAN - 22)
                    self.sql("prognoza", "UPDATE stanja SET prikazano=0")
                    self.sql("ucenje", "UPDATE veza SET dan=dan-30")
                    self.sql("ucenje", "UPDATE veze SET stanje='naznaka+' WHERE kljuc IN ('zlato|0', 'euro|1')")
                    with open(Z.db_path(), "wb") as f:
                        f.write(b"nije baza" * 500)
                    F._K["v"] = None, {}
                    t = self.vidi()
                    for s in ("Crtica: raspon tada nismo pokazali, a promašio bi 0 od 2 puta; za 1 tjedan nemamo podatke.", "Raspon trenutačno ne prikazujemo", "Brojke trenutačno nisu dostupne.",
                              "Bitcoinom stanje 27. 11.", "Samo naznaku daju 2 od 10 provjerenih veza."):
                        self.assertIn(s, t)
                for j in ("hr", "en"):
                    putevi.append(os.path.join(self.d, f"{ime}_{j}.html"))
                    with open(putevi[-1], "w", encoding="utf-8") as f:
                        h = ekran.okvir(self.stranica(j, now), "/trziste", j, self.kad).replace("/static/font/", f"file://{ROOT}/ui/static/fonts/")
                        h = h.replace("<main>", '<script>document.documentElement.classList.remove("r-osnovni")</script><main>', 1)      # without his cookie the owner would be the basic role
                        f.write(h.replace("<details class=ds-sve>", "<details class=ds-sve open>") if ime == "oduceno" else h)
        p = subprocess.run(["node", os.path.join(ROOT, "tests", "ekran_playwright.js"), *putevi], capture_output=True, text=True, timeout=300, cwd=ROOT)
        if p.returncode and ("Cannot find module" in p.stderr or "Executable doesn't exist" in p.stderr):
            self.skipTest("playwright")
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        out = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertEqual(len(out), 5 * len(putevi))
        for r in out:
            with self.subTest(os.path.basename(r["f"]), sirina=r["sirina"], skripte=r["js"]):
                self.assertEqual((r["greske"], r["vuce"], r["van"], r["okviri"]), ([], r["sirina"], [], []))
                self.assertGreaterEqual(r["kontrast"], 4.5)
                if r["sirina"] < 700:
                    self.assertLessEqual(r["prvi"], 160)
                    self.assertLessEqual(len(r["velicine"]), 6)
                    self.assertEqual(r["mali"], [])
        for a, b in zip(out[2::5], out[3::5]):
            self.assertEqual((a["sirina"], a["js"], b["js"], a["tekst"]), (390, True, False, b["tekst"]))


# ---------- the server --------------------------------------------------------------------------------------------------------

TRAG = (b"class='ds nu'", b"nu-q", b"v=nauceno")      # what only this view has, and the link to it
PUT = "/trziste?v=nauceno"


class Posluzitelj(TE.Posluzitelj):
    """The people of the preview's tests (Ana basic, Ivan a friend, Marko an admin, Jure the owner) at this one address, on the same kind of server."""

    def test_only_the_reader_of_the_new_look_gets_it(self):
        """The owner before the others and after them. For everybody else the address is what any unknown view is, byte for byte, and no stored copy holds anything of this one."""
        ostali = [(u, j) for u in ("", "Ana", "Ivan", "Marko") for j in ("hr", "en")]
        for prvi in (True, False):
            pagecache.clear()
            with TE.tko("pregled"):
                prije = {} if prvi else {x: self.strana(PUT, x[0], lang=x[1]) for x in ostali}
                for j, naslov in (("hr", "Naučeno"), ("en", "Lessons")):
                    b = self.strana(PUT, "Jure", True, j).decode()
                    self.assertTrue(f"<title>{naslov} · " in b and f'<a href="{PUT}" class="on" aria-current="page">{naslov}</a>' in b and "class='ds nu'" in b and "Vrati stari" in b or j == "en" and "Back to the old one" in b)
                    self.assertFalse([t for t in TRAG if t in self.strana(PUT, "Jure", False, j)])       # the same man without the cookie
                for u, j in ostali:
                    b = self.strana(PUT, u, u != "Marko", j)                                             # another admin has no cookie of his own
                    self.assertEqual(b, prije.get((u, j), b), (u, j))
                    b = b if u else b.replace(b"nauceno", b"nema-takvog")                                # the login of a guest remembers where he was going
                    self.assertFalse([t for t in TRAG if t in b], (u, j))
                    self.assertEqual(b, self.strana("/trziste?v=nema-takvog", u, u != "Marko", j), (u, j))
            with TE.tko("nitko"):
                self.assertFalse([t for t in TRAG if t in self.strana(PUT, "Jure", True)])
            self.assertGreater(len(pagecache._store), 3)
            for k, v in pagecache._store.items():
                self.assertFalse([t for t in TRAG if t in gzip.decompress(v[3])], k)

    def test_one_word_makes_it_everybodys(self):
        with TE.tko("svi"):
            for u in ("Ana", "Ivan", "Marko"):
                b = self.strana(PUT, u).decode()
                self.assertTrue("class='ds nu'" in b and '<a class="ds-l r-pri" href="/trziste?v=analiza">' in b, u)      # for the basic role the link to the analysis stays closed (.r-pri), as in the menu
                self.assertEqual({v for v in re.findall(r'href="(/[^"#]*)"', b[b.index("class='ds nu'"):b.index("</main>")]) if self.zovi(v, u)[0] not in (200, 303)}, set())

    def test_the_analysis_is_found_at_its_foot_and_in_the_menu(self):
        with TE.tko("pregled"):
            b = self.strana("/trziste?v=analiza", "Jure", True).decode()
            red_ = b[b.index("<nav class=ek-red"):b.index("</nav>", b.index("<nav class=ek-red"))]
            self.assertEqual((re.findall(r'href="([^"]+)" class="on"([^>]*)', red_), "Analiza" in red_), ([(PUT, ' aria-current="true"')], False))
            pregled = b[b.index("<dialog class=sve"):b.index("</dialog>")]
            self.assertTrue(f'<li><a href="{PUT}">Naučeno</a></li>' in pregled and '<li class=r-pri><a href="/trziste?v=analiza">Analiza</a></li>' in pregled)
            self.assertIn(PUT, [x["href"] for x in json.loads(re.search(r"(?<=let P=)\[.*?\](?=;)", b)[0])])       # and in the search box
            self.assertNotIn(PUT.encode(), self.strana("/trziste?v=analiza", "Marko"))

    def test_the_assistant_looks_with_the_parameter(self):
        k = {"Authorization": f"Bearer {TE.KLJUC}"}
        with TE.tko("pregled"):
            for put, novi in ((PUT, False), (PUT + "&novi=1", True)):
                code, _h, b = self.zovi(put, **k)
                self.assertEqual((code, b"class='ds nu'" in b), (200, novi), put)

    def test_what_breaks_shows_sada(self):
        with TE.tko("pregled"), mock.patch.object(S, "podaci", side_effect=ValueError("x")), contextlib.redirect_stderr(io.StringIO()):
            b = self.strana(PUT, "Jure", True).decode()
        self.assertTrue("class=ek-red" in b and "class='ds nu'" not in b and "<h1" in b)

    def test_an_old_page_under_it_says_nothing_of_its_age(self):
        """Its numbers are read at the visit; that the stored Sada is hours old, or from before the last change in the app, is none of its business."""
        self.strana("/trziste", "Jure")
        self.strana("/trziste", "Marko")
        ts = time.time() - 3 * 3600
        with pagecache._lock:
            pagecache._store.update({k: (ts, *v[1:]) for k, v in pagecache._store.items() if k[0] == "/trziste"})
        with TE.tko("pregled"), mock.patch.object(pagecache, "_before_change", return_value=True), mock.patch.object(pagecache, "_start"):
            novi, sada, stari = self.strana(PUT, "Jure", True).decode(), self.strana("/trziste", "Jure", True).decode(), self.strana(PUT, "Marko").decode()
        self.assertEqual(["id=pc-age" in x for x in (novi, sada, stari)], [False, True, True])
        self.assertIn("<span class='ek-k'></span>", novi)


for _ime in [x for x in dir(TE.Posluzitelj) if x.startswith("test_") and x not in vars(Posluzitelj)]:
    setattr(Posluzitelj, _ime, None)      # the server and its people are borrowed, the tests of that class run in their own module


class Odvojeno(unittest.TestCase):
    def test_no_network_and_nothing_is_written(self):
        with open(os.path.join(ROOT, "ui", "nauceno.py"), encoding="utf-8") as f:
            s = f.read()
        self.assertNotRegex(s, r"\b(?:INSERT|UPDATE|DELETE)\b|(?i:urllib|requests|https?:|sqlite|binance|bybit|\bokx\b|deribit|coinbase|kraken|llama|hyperliquid)")
        self.assertEqual(sorted(re.findall(r"(?m)^\s*from (\w+(?:\.\w+)?) import", s)), ["makrosit.tumac", "prognoza", "ucenje", "ucenje.dnevnik", "ui", "ui.btcminuta", "ui.html", "ui.likvidacije", "ui.makrosit", "ui.zakljucci"])


if __name__ == "__main__":
    unittest.main()
