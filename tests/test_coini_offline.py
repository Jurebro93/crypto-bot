"""Coini and the page of a coin in the new look (29.12., ui/coini.py): the headline of a coin's day, the list and its two orders, all dates, the market or alone, the year
beside Bitcoin, the rest of today's page under "O projektu", one answer on every screen, who gets it. Offline: made-up prices, a server on 127.0.0.1 and, where there is
one, a browser (tests/ekran_playwright.js)."""
import contextlib
import datetime as dt
import gzip
import http.client
import io
import json
import math
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402
from makrosit import collect as C, stanje as ST  # noqa: E402
from prognoza import posao as FP  # noqa: E402
from projekti import dan as D, kretanje as KR, podaci as P, serija  # noqa: E402
from scripts import seed_projekti as SJ  # noqa: E402
from tests import test_dan_offline as TD  # noqa: E402
from tests.test_bez_izvora_offline import nalazi  # noqa: E402
from tests.test_dan_offline import DAY, KARTE, LOSE, NOW, PROSINAC, dan, hod, iso, tekst  # noqa: E402
from ui import coini as S, danas, danstr, ekran, html as H, pagecache, prognozastr, projektistr  # noqa: E402

IMENA = {j: prognozastr._imena(j) for j in ("hr", "en")}
SMJER = re.compile(r"(?i)\b(moglo bi|mogla bi|bit će|sutra|zbog|jer|kupi|prodaj|will|tomorrow|because|buy|sell)\b")
ostali = lambda v: {i: [v - .0011 * (n % 9)] for n, i in enumerate(KARTE)}   # noqa: E731 - the last change of every coin


def prosinac(dana):
    """The market of 3 and 4 December (test_dan_offline): `dana` = 1 ends on the 3rd, 2 on the 4th."""
    svi = {**PROSINAC, **{i: (1.1, .02, -.012 - .0018 * n, -.12 - .0035 * n) for n, i in enumerate(i for i in KARTE if i not in PROSINAC)}}
    return hod(zadnje={"btc": [-.103, -.139][:dana], **{i: x[2:2 + dana] for i, x in svi.items()}}, veza={i: x[:2] for i, x in svi.items()})


class Baza(TD.Baza):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(C, "DB", os.path.join(os.path.dirname(self.db), "makro_sit.db")), mock.patch.dict(prognozastr.P._K, v=(None, {}))):
            p.start()
            self.addCleanup(p.stop)

    def upisi(self, n, vrijednosti=False):
        """The daily prices; with vrijednosti also the day's reading of prices, amounts and companies."""
        super().upisi(n)
        if vrijednosti:
            SJ.seed(self.db, NOW)
        danstr._K["v"] = (None, None)

    def sat(self, ts, p0, p1, dalje, izvor="hyperliquid"):
        """The stored report of an hour: Bitcoin's price a day before it and at it, and the farthest one between them."""
        d = {"ts": ts, "price": p1, "chg24": p1 / p0 - 1, "pts": [], "mv": None, "lo24": [ts - 7200, min(p0, p1, dalje)], "hi24": [ts - 7200, max(p0, p1, dalje)], "_iz": [izvor]}
        with contextlib.closing(C.connect(C.DB)) as con, con:
            con.execute("INSERT OR REPLACE INTO snap (ts, src, ok, data) VALUES (?,'btcminuta',1,?)", (ts, json.dumps(d)))

    def raspon(self, now=NOW):
        for k in range(-3, 1):
            FP.prolaz(now + k * DAY, log=lambda *a: None)

    def stara(self, put, lang="hr", now=NOW):
        """Today's finished page of an admin."""
        naslov, tijelo = projektistr.page(put, now=now)
        return run_ui._dio(200, H.page(naslov, tijelo, put).encode(), None, True, lang)[1].decode()

    def nova(self, put="/projekti", lang="hr", now=NOW, upit=""):
        with mock.patch("builtins.print") as log:
            h, self.kad = S.stranica(self.stara(put, lang, now), put, upit, lang, now)
        log.assert_not_called()                                                                              # no part failed
        return h

    def vrh(self, *a, **k):
        """What stands on the new part of the page, as words."""
        return tekst(self.dio(self.nova(*a, **k)))

    @staticmethod
    def dio(h):
        """The new part of a page: from its frame to today's block, or to what is behind it."""
        h = h[h.index('<div class="ds co">'):]
        return h[:min(i for i in (h.find('<div class="ms ms-app-'), h.find("<script>"), len(h)) if i > 0)]


def redovi(h):
    """[(address, name, words, price, change)] of the list."""
    lista = re.search(r"(?s)<section id=svi>.*?</section>", h)[0]
    return [(href, tekst(ime), tekst(pod), tekst(px), tekst(pomak or "")) for href, ime, pod, px, pomak in
            re.findall(r'<a href="([^"]+)"><b>(.*?)</b><small>(.*?)</small><span>(.*?)</span>(<i .*?</i>)?<svg', lista)]


# ---------- the sentence about the market ---------------------------------------------------------------------------------------

class Trziste(unittest.TestCase):
    """A finished day on two screens (makrosit/stanje.py): Danas says it with stanje(), Coini with gotov(), both from one table with the way of Bitcoin's price inside that day.
    The rule itself: tests/test_ekran_offline.Recenica."""
    PUTEVI = (None, (100, 101, False, 99.5, 101), (100, 97.1, False, 97.1, 101), (100, 96.9, False, 96.9, 101), (58215, 60557, True, 57257, 60557))
    MIRNA = re.compile(r"(?i)\bmiran|miruje|blago|quiet|calm|a little")

    def test_one_day_is_told_in_one_way(self):
        """Whenever the first screen tells of yesterday, the list has the same sentence with the same numbers, whatever the price did inside that day and since; the pictures name
        the same coins; and nobody calls a day calm whose way was not."""
        r, kodovi = random.Random(7), {}
        for k in range(70):
            b, m = r.choice(((.001, 0), (.001, 2), (.001, 40), (.012, 1), (.02, -1), (.02, 1), (.05, .3), (.05, 1), (.12, 1), (.12, 0)))
            b *= r.choice((1, -1))
            T = D.racun(hod(seme=k, zadnje={"btc": [b], **ostali(b * m), **({r.choice(KARTE): [.25]} if k % 2 else {})}))
            for put in self.PUTEVI:
                T_ = {**T, "put": put}
                c = ST.gotov(T_, iso(0), IMENA)
                for sada, put24, sat in ((.0005, None, 7.5), (.0005, None, 20), (r.gauss(0, .012), None, 15), (.001, (100, 93, True), 11)):
                    x = ST.stanje(sada, T_, iso(0), sat, IMENA, put24)
                    self.assertEqual(x["neobicni"], c["neobicni"])
                    if x["kod"] in ("miran", "neobican"):
                        self.assertEqual((x["kod"], x["hr"][1], x["en"][1]), (c["kod"], "Jučer: " + c["hr"][1], "Yesterday: " + c["en"][1]))
                    elif x["kod"] not in ("sada", "natrag"):                                                   # these two are told of the last 24 hours, and say so
                        self.assertEqual(x, c)
                    kodovi.setdefault(x["kod"], set()).add(c["kod"])
                    if not ST.tiho(put):
                        for j in ("hr", "en"):
                            self.assertNotRegex(c[j][0], self.MIRNA)
                            self.assertTrue(x["kod"] in ("sada", "natrag") or not self.MIRNA.search(x[j][0]), x)
        jucer = {"cijelo", "bitcoin", "ostali", "suprotno", "nemiran", "miran", "neobican"}
        self.assertEqual({k: v for k, v in kodovi.items() if k in jucer}, {k: {k} for k in jucer})
        self.assertGreater(len(kodovi["sada"]), 3)

    def test_a_calm_day(self):
        """It says which day it was and names a coin it was unusual for in its own case."""
        mirno = lambda **jos: D.racun(hod(zadnje={"btc": [.001], **ostali(.003), **{i: [v] for i, v in jos.items()}}))   # noqa: E731
        for T, hr, en in ((mirno(), "Jučer je bio miran dan.", "Yesterday was a quiet day."), ({**mirno(), "put": (100, 97.1, False, 97.1, 101)}, "Jučer je bio miran dan.", "Yesterday was a quiet day."),
                          (mirno(sol=.25), "Jučer je bio miran dan, ali neobičan za Solanu.", "Yesterday was quiet, but unusual for Solana."),
                          (mirno(near=.25), "Jučer je bio miran dan, ali neobičan za NEAR.", "Yesterday was quiet, but unusual for NEAR."),
                          (mirno(near=.25, tao=-.2), "Jučer je bio miran dan, ali neobičan za 2 coina.", "Yesterday was quiet, but unusual for 2 coins.")):
            x = ST.gotov(T, iso(0), IMENA)
            self.assertEqual((x["hr"][0], x["en"][0]), (hr, en))
        self.assertRegex(tekst(ST.gotov(mirno(), iso(0), IMENA)["hr"][1]), r"^Bitcoin \+0,1 %, srednji od 30 velikih coina [−+]?0,\d %\.$")
        self.assertRegex(tekst(ST.gotov(D.racun(hod(zadnje={"btc": [.0003], **ostali(.003)})), iso(0), IMENA)["hr"][1]), "^Bitcoin 0,0 %, ")      # a zero has no sign, as in the row under it
        self.assertEqual(ST.stanje(.001, mirno(sol=.25), iso(0), 7.5, IMENA)["hr"][0], "Miran dan, ali neobičan za Solanu.")
        self.assertEqual([ST.gotov(T, d) for T, d in ((mirno(), iso(1)), ({}, iso(0)), (D.racun(hod(dana=50)), iso(0)))], [None] * 3)      # another day, no prices, too short a past

    def test_a_day_that_swung(self):
        """25 November: down to 57.257 $, up to 60.557 $, closed at 60.435 $, 1,1 % over the day before. "Bitcoin rose sharply yesterday but ended near its start" stood over the move
        from 58.215 to 60.557 $, though nearly all of it was still there at the close. On 7 of 15 such days half of the named move or more was. So no move is named any more:
        the lowest and the highest price of the day and its change, which is a small one on every such day."""
        T = D.racun(hod(zadnje={"btc": [.009], **ostali(.003), "near": [.25]}))
        for put, a, b in (((58215, 60557, True, 57257, 60557), "57.257", "60.557"), ((61630, 58755, True, 58755, 62207), "58.755", "62.207"), ((59588, 61495, False, 59248, 61495), "59.248", "61.495")):
            x = ST.gotov({**T, "put": put}, iso(0), IMENA)
            self.assertEqual((x["kod"], x["smjer"], x["neobicni"]), ("nemiran", 0, []))
            self.assertEqual((x["hr"][0], tekst(x["hr"][1])), ("Bitcoin se jučer dosta micao, a završio blizu početka.", f"Bio je između {a} $ i {b} $, a na kraju dana +0,9 %."))
            self.assertEqual(x["en"], ("Bitcoin swung yesterday but ended near its start.", f"It was between ${a.replace('.', ',')} and ${b.replace('.', ',')}, and +0.9% at the end of the day."))
        # its size is that of the way: a smaller move of the last 24 hours waits also in the afternoon, a larger one is told
        T_ = {**T, "put": (100, 93, True, 93, 101)}
        self.assertEqual((ST.gotov(T_, iso(0))["velicina"], [ST.stanje(r, T_, iso(0), 20)["kod"] for r in (.0005, -.02, -.12)]), (3, ["nemiran", "nemiran", "sada"]))
        # a day that was not calm by its closes keeps its words, only "a little" goes
        T = D.racun(hod(zadnje={"btc": [-.012], **ostali(-.012)}))
        with mock.patch.object(ST, "velicina", return_value=1):
            self.assertEqual([ST.gotov({**T, "put": p}, iso(0), IMENA)["hr"][0] for p in (None, (60000, 61900, True, 58900, 61900))], ["Jučer je blago palo cijelo tržište.", "Jučer je palo cijelo tržište."])

    def test_every_sentence_of_it(self):
        for j, t in ST.TX.items():
            for s in (t["gotov"]["miran"], t["gotov"]["neobican"], t["nemiran"]):
                s_ = s.format(tko=max((*IMENA[j].values(), f"30 {t['za'][2]}"), key=len))
                self.assertLessEqual(len(s_), ST.NAJVISE, s_)
                self.assertNotRegex(s_, SMJER)


# ---------- the headline ------------------------------------------------------------------------------------------------------

class Naslov(unittest.TestCase):
    SVI = ((dan(market="cijelo"), "Cijena je pala zajedno s cijelim tržištem.", "The price fell together with the whole market."),
           (dan(px=.02), "Cijena je porasla zajedno s Bitcoinom.", "The price rose together with Bitcoin."),
           (dan("oboje", px=-.171, market="cijelo"), "Cijena je pala s tržištem, ali jače nego inače.", "The price fell with the market, but more than usual."),
           (dan("oboje", px=-.082), "Cijena je pala s Bitcoinom, ali slabije nego inače.", "The price fell with Bitcoin, but less than usual."),
           (dan("oboje", px=.028, s=.001, market="ostali"), "Cijena je porasla s drugima, ali jače nego inače.", "The price rose with the others, but more than usual."),
           (dan("drugi", px=-.019, s=-.121), "Cijena je pala kao i većina velikih coina.", "The price fell like most of the big coins."),
           (dan("drugi", px=.004, btc=-.053, vecina=0), "Cijena nije išla za Bitcoinom.", "The price did not follow Bitcoin."),
           (dan("obican", px=-.069), "Bio je to običan dan.", "It was an ordinary day."),
           (dan("sam", px=.111), "Cijena je išla svojim putem.", "The price went its own way."),
           (dan("premalo", px=.012, s=None), "Još ne znamo ide li cijena za Bitcoinom.", "We do not know yet whether it follows Bitcoin."))

    def test_every_kind(self):
        for x, hr, en in self.SVI:
            for j, s in (("hr", hr), ("en", en)):
                z = S.zakljucak(x, j)
                self.assertEqual(z.replace(S.N, " "), s)
                self.assertNotRegex(z, r" [is] ")                                                              # no line of the headline ends in a word of one letter
                self.assertNotRegex(z, SMJER)
        self.assertEqual({danstr.vrsta_dana(x) for x, _hr, _en in self.SVI}, set(danstr.TX["hr"]["rijec"]) | {"premalo"})

    def test_at_most_sixty_letters(self):
        for j in ("hr", "en"):
            sve = {S.zakljucak(dan(v, px=px, s=s, market=m, vecina=w), j) for v in ("trziste", "oboje", "drugi", "obican", "sam", "premalo") for px in (.1, -.1) for s in (.2, -.2, .05, -.05)
                   for m in ("cijelo", "bitcoin", "ostali", "mirno") for w in (1, 0)}
            self.assertGreater(len(sve), 20)
            self.assertLessEqual(max(map(len, sve)), 60)

    def test_it_agrees_with_the_word_of_the_list(self):
        """The same kind and the same company: "s tržištem, jače" on the list is "s tržištem, ali jače nego inače" on the page. On a day the others were split (5 December: 13 up,
        15 down) nobody went "like the others": those that rose and those that fell stood under that word, and the page of each said that it did not follow Bitcoin."""
        isto = {"podijeljeni": ("drukčije od Bitcoina", "unlike Bitcoin"), "drugi": ("kao i drugi", "like the others"), "sam": ("svojim putem", "its own way"), "obican": ("običan dan", "ordinary day"), "premalo": ("", "")}
        for x, hr, en in self.SVI:
            for n, (j, s) in enumerate((("hr", hr), ("en", en))):
                rijec, vrsta = S._uz(x, j), danstr.vrsta_dana(x)
                if j == "hr" or vrsta not in ("obican", "oboje"):                                # 29.12.: "usual day" and "with the market, more" are the English of the old look's Top 30
                    self.assertEqual(rijec, danstr.rijec(x, j))
                if vrsta == "oboje":
                    self.assertEqual([w in s for w in rijec.split(", ")], [True, True])
                elif vrsta == "trziste":
                    self.assertIn({"s tržištem": "s cijelim tržištem", "with the market": "with the whole market"}.get(rijec, rijec), s)
                else:
                    self.assertEqual(rijec, isto[vrsta][n])
        self.assertEqual({x["vecina"] for x, hr, _en in self.SVI if hr == "Cijena nije išla za Bitcoinom."}, {0})

    def test_both_languages(self):
        def oblik(t):
            return {k: oblik(v) if isinstance(v, dict) else len(v) if isinstance(v, tuple) else None for k, v in t.items()}
        self.assertEqual(oblik(S.TX["hr"]), oblik(S.TX["en"]))


# ---------- the list ----------------------------------------------------------------------------------------------------------

class Popis(Baza):
    def test_whose_thirty(self):
        """29.12. (a review): "30 velikih coina" here and "30 najvećih valuta" on Top 30 share 20 names, and nothing said why. One line under the dots does, with the way there."""
        self.upisi(hod(zadnje={"btc": [-.12], **ostali(-.13)}), True)
        for j, s in (("hr", "Ovih 30 pratimo pobliže. Najveći po vrijednosti su u Top 30."), ("en", "These are the 30 we follow closely. The largest by value are in Top 30.")):
            h = self.nova(lang=j)
            self.assertIn(s, re.sub("<[^>]+>", "", h))
            self.assertIn('<a href="/trziste?v=top30">Top 30</a>', h)
            self.assertNotIn(s, re.sub("<[^>]+>", "", danas._coini(danas.podaci(NOW), j)))                                # on Danas the dots lead here

    def test_from_top_to_bottom(self):
        self.upisi(hod(zadnje={"btc": [-.12], **ostali(-.13), "zec": [.226], "near": [.111]}), True)
        dva = projektistr.datumi(P.dan_zg(NOW), P.trziste(NOW))[:2]
        for j, red in (("hr", ["Jučer je naglo palo cijelo tržište. Bitcoin −12,0 %, srednji od 30 velikih coina", "Bitcoin i 30 velikih coina jučer", "Svaka točka je jedan coin", "Što dolazi Svi datumi",
                               *(IMENA["hr"][k["id"]] for k, _e in dva), "Najveći pomaci Po vrijednosti", "Jučer, mjereno prema tome koliko se koji coin inače miče. Cijene su s kraja tog dana.",
                               "Bitcoin BTC za usporedbu", "−12,0 %", "Dan se broji od ponoći do ponoći", "Data by CoinGecko API"]),
                       ("en", ["The whole market fell sharply yesterday. Bitcoin −12.0%", "Bitcoin and 30 big coins yesterday", "What comes next All dates", *(tekst(S.esc(e["kratko"]["en"])) for _k, e in dva),
                               "Largest moves By value", "Yesterday, measured against how much each coin usually moves. The prices are from the end of that day.", "Bitcoin BTC for comparison"])):
            h = self.nova(lang=j)
            t, i = tekst(self.dio(h)), 0
            for s in red:
                self.assertIn(s, t[i:])
                i = t.index(s, i)
            self.assertEqual((h.count("Data by CoinGecko API"), h.count("<h1>"), len(redovi(h)), len(re.findall("<a ", re.search("(?s)<section id=datumi>.*?</section>", h)[0]))), (1, 1, 31, 3))
            self.assertNotRegex(t, LOSE)
            self.assertNotRegex(t, SMJER)
            self.assertEqual(nalazi("/projekti", t.replace("Data by CoinGecko API", "")), [])
            self.assertNotRegex(t, "vlasnici|prihod|holders|income")                                          # what the owners get stands on the page of each coin
            if j == "en":
                self.assertNotRegex(t, "[čćžšđČĆŽŠĐ]")
            h = re.sub(r"(?s)<script.*?</script>", "", h)
            for oznaka in ("div", "section", "nav", "a", "b", "span", "small", "p"):
                self.assertEqual(len(re.findall(rf"<{oznaka}\b", h)), h.count(f"</{oznaka}>"), oznaka)
        self.assertEqual(self.kad, ("Monday, Dec\u00a028, 0:00 UTC", False))                                   # one time for the page: when that day ended
        self.nova()
        self.assertEqual(self.kad, ("ponedjeljak 28.\u00a012. u 1:00", False))

    def test_the_sentence_about_yesterday(self):
        """The one of makrosit/stanje.py, with the way inside that day from the report of its midnight: neither from the hour before it nor from the newest one."""
        for zadnje in ({"btc": [-.12], **ostali(-.13)}, {"btc": [.001], **ostali(.003), "sol": [.25]}, {"btc": [.001], **ostali(.003)}):
            n = hod(zadnje=zadnje)
            self.upisi(n)
            for j in ("hr", "en"):
                self.assertTrue(self.vrh(lang=j).startswith(tekst(" ".join(ST.gotov(D.racun(n), iso(0), IMENA)[j])) + " Bitcoin"))
        kraj = int(NOW // DAY * DAY)
        for ts, dalje in ((kraj - 1900, 99000), (kraj + 1500, 94000), (kraj + 5200, 98000), (int(NOW) - 90, 101000)):
            self.sat(ts, 100000, 100100, dalje)
        for j, s in (("hr", "Bitcoin se jučer dosta micao, a završio blizu početka. Bio je između 94.000 $ i 100.100 $, a na kraju dana +0,1 %."),
                     ("en", "Bitcoin swung yesterday but ended near its start. It was between $94,000 and $100,100, and +0.1% at the end of the day.")):
            self.assertTrue(self.vrh(lang=j).startswith(s), self.vrh(lang=j)[:120])
        self.sat(kraj + 1500, 100000, 100100, 94000, "binance")                                                # an exchange we may not show, or a night without a report: the day alone
        self.assertTrue(self.vrh().startswith("Jučer je bio miran dan."))
        stari = {"ts": kraj + 1500, "price": 100100, "chg24": .001, "pts": [], "mv": {"p0": 100000, "p1": 94000}, "_iz": ["hyperliquid"]}
        with contextlib.closing(C.connect(C.DB)) as con, con:
            con.execute("UPDATE snap SET data=? WHERE ts=?", (json.dumps(stari), kraj + 1500))                  # a report from before 29.12. knows neither the lowest nor the highest price
        self.assertTrue(self.vrh().startswith("Jučer je bio miran dan."))
        with contextlib.closing(C.connect(C.DB)) as con, con:
            con.execute("DELETE FROM snap WHERE ts BETWEEN ? AND ?", (kraj - 3600, kraj + 3600))
        self.assertTrue(self.vrh().startswith("Jučer je bio miran dan."))

    def test_the_order_is_the_move_against_the_habit(self):
        """TRON moves little, so 6 % of it stands before 9 % of a wild coin. Counted again from the definition."""
        n = hod(zadnje={"btc": [-.05], **ostali(-.05), "trx": [-.06], "zec": [-.09]}, veza={"trx": (.1, .006), "zec": (1.3, .045)})
        self.upisi(n)
        r = redovi(self.nova())
        self.assertEqual(r[0], ("/trziste", "Bitcoin BTC", "za usporedbu", r[0][3], "−5,0 %"))
        navika = {}
        for i in KARTE:
            px = [p for _d, p in n[i]]
            v = [b / a - 1 for a, b in zip(px, px[1:])]
            navika[i] = abs(v[-1]) / statistics.median(map(abs, v[-366:-1]))
        self.assertEqual([x[0].rpartition("/")[2] for x in r[1:]], sorted(KARTE, key=lambda i: -navika[i]))
        mjesto = {x[0]: k for k, x in enumerate(r)}
        self.assertLess(mjesto["/projekti/trx"], mjesto["/projekti/zec"])

    def test_the_coin_of_the_sentence_stands_first(self):
        """8 September: "neobičan za XRP" stood over a list on which XRP was the eleventh: its own part was large, its whole move small. The others keep their order."""
        n = hod(zadnje={"btc": [.001], **ostali(.003), **{i: [.02 * (-1) ** k] for k, i in enumerate(KARTE[:12])}, "xrp": [.012]}, veza={"xrp": (2, .002)})
        self.upisi(n)
        T, r = danstr._racun(NOW), redovi(self.nova())
        self.assertTrue(self.vrh().startswith("Jučer je bio miran dan, ali neobičan za XRP."))
        omjer = {i: abs(c["px"]) / c["obicno"] for i in KARTE for c in [D.coin(T, i)]}
        ostalo = sorted((i for i in KARTE if i != "xrp"), key=lambda i: -omjer[i])
        self.assertGreater(sum(v > omjer["xrp"] for v in omjer.values()), 3)
        self.assertEqual([x[0].rpartition("/")[2] for x in r], ["trziste", "xrp", *ostalo])
        self.assertEqual((r[1][2], r[2][2]), ("svojim putem", "običan dan"))                                    # a largest move can be an ordinary one: the title does not call it unusual

    def test_a_renamed_coin_keeps_its_former_name(self):
        """Whoever looks for Toncoin or Maker finds his coin, on the list and on its page, also when there is no conclusion."""
        bivsi = {k["id"]: re.search(r" \((.*)\)$", projektistr.ime(k, "hr"))[1] for k in P.kartoni() if "(" in projektistr.ime(k, "hr")}
        self.assertEqual({bivsi[i] for i in ("gram", "sky")}, {"bivši Toncoin", "bivši Maker"})
        self.upisi(hod(zadnje={"btc": [-.05], **ostali(-.05)}), True)
        for upit in ("", "v=vrijednost"):
            r = {x[0].rpartition("/")[2]: x[2] for x in redovi(self.nova(upit=upit))}
            self.assertEqual({i for i in KARTE if "bivši" in r[i]}, set(bivsi))
            for i, s in bivsi.items():
                self.assertRegex(r[i], rf"{'' if upit else '^'}{s} · s ")
        self.assertIn("formerly Toncoin · with ", self.vrh(lang="en"))
        for vrh, naslov in ((True, "Pancake CAKE (bivši PancakeSwap) Cijena je pala"), (False, "Pancake (bivši PancakeSwap) ")):
            self.assertTrue(self.vrh("/projekti/cake").startswith("Coini " + naslov), self.vrh("/projekti/cake")[:90])
            self.sql("DELETE FROM serija WHERE id='cake'")

    def test_by_value(self):
        self.upisi(hod(zadnje={"btc": [-.05], **ostali(-.05)}), True)
        h = self.nova(upit="v=vrijednost")
        r, m = redovi(h), P.trziste(NOW)
        self.assertEqual([x[0].rpartition("/")[2] for x in r], ["trziste", *sorted(KARTE, key=lambda i: -m[i]["mc"])])
        for href, _ime, pod, *_ in r[1:]:
            self.assertTrue(pod.startswith(tekst(projektistr.iznos(m[href.rpartition("/")[2]]["mc"], "hr")) + " · "), pod)
        self.assertIn("Po vrijednosti Po pomaku Vrijednost svih tokena i pomak jučer.", tekst(h))
        veza = lambda x: re.search(r'<section id=svi><div class=ds-h><h2 class=nosec>[^<]+</h2><a href="([^"]+)">([^<]+)<', x).groups()   # noqa: E731
        self.assertEqual((veza(h), veza(self.nova())), (("/projekti#svi", "Po pomaku"), ("/projekti?v=vrijednost#svi", "Po vrijednosti")))
        self.assertEqual(self.nova(upit="v=nesto%3Cb%3E&v=vrijednost"), self.nova())                           # any other word is the page itself

    def test_all_dates(self):
        svi = projektistr.datumi(P.dan_zg(NOW), {})
        for j in ("hr", "en"):
            h = self.dio(self.nova(lang=j, upit="v=datumi"))
            self.assertIsNone(self.kad)
            self.assertEqual(re.findall(r'<a href="/projekti/(\w+)"><b>', h), [k["id"] for k, _e in svi])
            self.assertEqual([tekst(x) for x in re.findall(r"<small class=co-s>(.*?)</small>", h)], [tekst(S.esc(e["kratko"][j])) for _k, e in svi])
            self.assertIn(f'<a class=ms-nat href="/projekti">{S.TX[j]["naslov"]}</a>', h)
            self.assertIn(projektistr.TX[j]["pomak"], h)
            self.assertNotIn("CoinGecko", h)
        self.assertEqual(len(set(re.findall("<h3>(.*?)</h3>", h))), len(re.findall("<h3>", h)))                 # every month once
        self.assertGreater(len(svi), S.USKORO)
        dva = re.search("(?s)<section id=datumi>.*?</section>", self.nova())[0]
        self.assertEqual(re.findall(r'<a href="/projekti/(\w+)"><b>', dva), [k["id"] for k, _e in svi[:2]])

    def test_how_a_date_is_written(self):
        """A day that is known, one that is only about right, a month."""
        k = P.karton("sol")
        svi = [(k, {"datum": d, "tocno": t, "kratko": {"hr": "Glasanje", "en": "A vote"}}) for d, t in (("2026-12-31", True), ("2027-01-05", False), ("2027-01", False))]
        with mock.patch.object(projektistr, "datumi", return_value=svi):
            for j, dva, sve in (("hr", "Svi datumi Solana SOL Glasanje 31. 12. Solana SOL Glasanje oko 5. 1. Veliki coini",
                                 "prosinac 2026. Solana SOL Glasanje 31. 12. siječanj 2027. Solana SOL Glasanje oko 5. 1. Solana SOL Glasanje siječanj 2027."),
                                ("en", "All dates Solana SOL A vote Dec 31 Solana SOL A vote about Jan 5 Big coins",
                                 "December 2026 Solana SOL A vote Dec 31 January 2027 Solana SOL A vote about Jan 5 Solana SOL A vote January 2027")):
                self.assertIn(dva, self.vrh(lang=j))
                self.assertTrue(self.vrh(lang=j, upit="v=datumi").endswith(sve))

    def test_a_coin_without_yesterdays_price(self):
        n = hod(zadnje={"btc": [-.05], **ostali(-.05)})
        n["eth"], n["aave"] = n["eth"][:-1], n["aave"][-40:]
        n.pop("ray")
        self.upisi(n)
        r = {x[0].rpartition("/")[2]: x[1:] for x in redovi(self.nova())}
        self.assertEqual((r["eth"], r["ray"]), (("Ethereum ETH", "još nema cijene", "", ""), ("Raydium RAY", "još nema cijene", "", "")))
        self.assertEqual(list(r)[-3:], ["aave", "eth", "ray"])                                                 # those we cannot compare stand last
        self.assertEqual((r["aave"][1], bool(r["aave"][2]), bool(r["aave"][3])), ("premalo podataka za usporedbu", True, True))
        self.assertEqual(redovi(self.nova(lang="en"))[-1][2:], ("no price yet", "", ""))

    def test_a_missing_day_before_takes_only_the_change(self):
        """The price of yesterday is there: the row has it, as the coin's own page does. When the missing day is Bitcoin's nobody has a change, and all have their price."""
        n = hod(zadnje={"btc": [-.03, -.05], **{i: [-.03, -.05] for i in KARTE}})
        n["zec"] = [x for x in n["zec"] if x[0] != iso(1)]
        n.pop("ada")
        self.upisi(n)
        for j, pod, zadnji in (("hr", "pomak nije poznat", "još nema cijene"), ("en", "change not known", "no price yet")):
            r = redovi(self.nova(lang=j))
            self.assertEqual([x[1:] for x in r[-2:]], [("Zcash ZEC", pod, S._cijena(n["zec"][-1][1], j).replace("\u00a0", " "), ""), ("Cardano ADA", zadnji, "", "")])
            self.assertIn(r[-2][3], self.vrh("/projekti/zec", j))
        self.sql("DELETE FROM serija WHERE id='btc' AND dan=?", iso(1))
        self.upisi({"btc": n["btc"][-1:]})
        for j, s in (("hr", "Cijena jučer na kraju dana."), ("en", "The price at the end of yesterday.")):
            h = self.nova(lang=j)
            t = tekst(self.dio(h))
            self.assertIn(s, t)
            self.assertNotIn(danas.TX[j]["ceka"], t)
            self.assertEqual(self.kad[1], False)
            self.assertEqual(h.count("Data by CoinGecko API"), 1)
            r = redovi(h)
            self.assertEqual((r[0][0], {x[4] for x in r}, [x[3] for x in r].count("")), ("/trziste", {""}, 1))
            self.assertEqual({x[0].rpartition("/")[2]: x[3] for x in r if x[3]}, {i.replace("btc", "trziste"): S._cijena(v[-1][1], j).replace("\u00a0", " ") for i, v in n.items()})

    def test_a_morning_before_the_prices(self):
        """Nothing is said of yesterday: the day before stands there with its date, and the top bar says from when the data is."""
        n = hod(zadnje={"btc": [-.12, -.05], **{i: [-.13, -.05] for i in KARTE}})
        self.upisi({i: x[:-1] for i, x in n.items()})
        t = self.vrh()
        self.assertTrue(t.startswith("Coini Bitcoin i 30 velikih coina 26. 12."), t[:80])
        self.assertIn("26. 12., mjereno prema tome", t)
        self.assertNotIn("učer", t)
        self.assertEqual(self.kad, ("podaci su od 27.\u00a012. u 1:00", True))
        self.assertNotIn("velikih coina", self.vrh(now=NOW + 3 * DAY))                                         # and three days later nothing of it

    def test_half_of_the_coins_have_a_price(self):
        """On the first day after a deploy: the dots and the rows of those that have one, no word about a middle nobody has seen."""
        n = hod(zadnje={"btc": [-.05], **ostali(-.05)})
        self.upisi({i: n[i] for i in ("btc", *KARTE[:14])})
        h = self.nova()
        self.assertIn("Bitcoin i 14 velikih coina jučer", tekst(h))
        self.assertNotRegex(tekst(h), "srednji|tržište\\.")
        self.assertEqual([x[2].rpartition(" · ")[2] for x in redovi(h)], ["za usporedbu"] + ["premalo podataka za usporedbu"] * 14 + ["još nema cijene"] * 16)

    def test_nobodys_data(self):
        for j, s in (("hr", "Coini Podaci o tržištu još se skupljaju."), ("en", "Coins Market data is still being collected.")):
            h = self.nova(lang=j)
            self.assertTrue(tekst(self.dio(h)).startswith(s))
            self.assertIsNone(self.kad)
            self.assertNotIn("CoinGecko", self.dio(h))
            self.assertEqual([(x[1], x[2].rpartition(" · ")[2], *x[3:]) for x in redovi(h)],
                             [(tekst(IMENA[j][k["id"]]) + ("" if k["simbol"].lower() == IMENA[j][k["id"]].lower() else " " + k["simbol"]), projektistr._vrsta(k, j), "", "")
                              for k in projektistr.po_vrijednosti({})])
            self.assertIn("LIT", h)                                                                            # the dates are known all the same

    def test_the_admin_still_sees_when_the_facts_are_due(self):
        h = self.nova()
        self.assertIn("Rokovi provjere činjenica", h[h.index('<div class="ms ms-app-hr"'):])
        with mock.patch.object(Baza, "stara", return_value=run_ui._no_admin(200, self.stara("/projekti").encode(), None)[1].decode()):
            self.assertNotIn("Rokovi", self.nova())


# ---------- the page of a coin --------------------------------------------------------------------------------------------------

class Coin(Baza):
    def dvoje(self, h):
        """The two parts of the change: [(words, under them, number)]."""
        return [(tekst(a), tekst(b or ""), tekst(c)) for a, b, c in re.findall(r"<li><i(?: class=co-p)?></i><span>([^<]+)(<small>.*?</small>)?</span><b>(.*?)</b></li>", h)]

    def test_the_two_days_of_december(self):
        """The drawing the owner was shown: on the 3rd Ethereum went with most of the others and not with Bitcoin, on the 4th everything fell and it with them."""
        self.upisi(prosinac(1))
        h = self.nova("/projekti/eth")
        t = tekst(self.dio(h))
        self.assertTrue(t.startswith("Coini Ethereum ETH Cijena je pala kao i većina velikih coina. "), t[:120])
        self.assertRegex(t, r"\$ −1,9 % jučer Cijena jučer na kraju dana\. Tržište ili sam\? Bitcoin je istog dana pao 10,3 %\. Zajedno s Bitcoinom da je išla za njim kao inače −1\d,\d % Razlika inače oko \d,\d % \+\d+,\d %")
        self.assertNotIn("Samo Ethereum", t)                                                                    # most of the others had such a part too
        t = self.vrh("/projekti/near")
        self.assertRegex(t, r"^Coini NEAR Cijena je išla svojim putem\. [\d.,]+ \$ \+11,1 % jučer Cijena jučer na kraju dana\. Tržište ili sam\? Porasla je 11,1 %, a Bitcoin je pao 10,3 %\. Većina velikih coina istog je dana pala\.")
        self.assertRegex(t, r"Samo NEAR inače oko \d,\d % \+\d+,\d %")
        self.upisi(prosinac(2))
        h = self.nova("/projekti/eth")
        t = tekst(self.dio(h))
        self.assertTrue(t.startswith("Coini Ethereum ETH Cijena je pala zajedno s cijelim tržištem. "), t[:120])
        self.assertRegex(t, r"\$ −12,4 % jučer Cijena jučer na kraju dana\. Tržište ili sam\? Da je išla za Bitcoinom kao zadnjih mjeseci, pala bi oko 1\d,\d %\. Pala je 12,4 %, dakle [^.]+\. Zajedno s Bitcoinom −1\d,\d % Samo Ethereum")
        self.assertIn("Dan prije cijena nije išla za Bitcoinom Bitcoin je pao 10,3 %, a Ethereum samo 1,9 %.", t)
        self.assertNotIn("Dan prije", self.vrh("/projekti/zec"))                                               # alone on both days
        self.assertIn("The day before it did not follow Bitcoin Bitcoin fell 10.3%, Ethereum only 1.9%.", self.vrh("/projekti/eth", "en"))
        self.assertIn("Dan prije cijena nije išla za Bitcoinom Bitcoin je pao 10,3 %, a ova je cijena porasla 11,1 %.", self.vrh("/projekti/near"))
        self.assertEqual(self.kad, ("ponedjeljak 28.\u00a012. u 1:00", False))

    def test_the_conclusion_of_the_two_numbers(self):
        """The answer the drawing had under "Tržište ili sam?": almost all of it, or more or less than Bitcoin gives. It never argues with the headline over it."""
        for x, hr, en in ((dan(market="cijelo"), "Pala je 12,4 %, dakle gotovo sve je išlo zajedno s tržištem.", "It fell 12.4%, so almost all of it went together with the market."),
                          (dan(px=.1, s=.115, btc=.1), "Porasla je 10,0 %, dakle gotovo sve je išlo zajedno s Bitcoinom.", "It rose 10.0%, so almost all of it went together with Bitcoin."),
                          (dan(px=-.1, s=-.116), "Pala je 10,0 %, dakle manje od toga.", "It fell 10.0%, so less than that."), (dan(px=-.1, s=-.08), "Pala je 10,0 %, dakle više od toga.", "It fell 10.0%, so more than that."),
                          (dan("oboje", px=-.171, s=-.16), "Pala je 17,1 %, dakle više od toga.", "It fell 17.1%, so more than that."),      # its own part was unusual, so never "almost all"
                          (dan("oboje", px=.082, s=.132, btc=.1), "Porasla je 8,2 %, dakle manje od toga.", "It rose 8.2%, so less than that.")):
            for j, s in (("hr", hr), ("en", en)):
                self.assertEqual(tekst(S._dakle(x, j)), s)
                self.assertNotRegex(s, SMJER)
            if x["vrsta"] == "oboje":
                self.assertEqual("jače" in S.zakljucak(x, "hr"), "više" in hr)

    def test_its_own_part_is_its_own(self):
        """3 December: 24 of 29 coins had a part of 5 points or more beside Bitcoin's, and the page of Ethereum said "kao i većina velikih coina" over "Samo Ethereum +10,2 %". Whenever the
        headline says that it went like the others the part is only a difference, on top and in the closed numbers."""
        self.upisi(prosinac(1))
        svi = D.coin(danstr._racun(NOW), "eth")["svi"]
        for x, hr, _en in Naslov.SVI:
            for j, samo, razlika in (("hr", "Samo Ethereum", "Razlika"), ("en", "Ethereum alone", "The difference")):
                h = S._ili_sam({"x": {**x, "dan": iso(0), "svi": svi}, "now": NOW, "niz": [("2026-10-22",)], "T": danstr._racun(NOW), "id": "eth", "ime": "Ethereum"}, j)
                gore, dolje = h.split("<details", 1)
                kao_drugi = any(s in hr for s in ("većina velikih coina", "s drugima", "nije išla za"))
                self.assertEqual([f">{razlika}<" in gore, f">{samo}<" in gore], [kao_drugi, not kao_drugi and x["s"] is not None], (hr, j))
                self.assertEqual([f"<span>{razlika}</span>" in dolje, f"{danstr.TX[j]['red']['svoje'].format(ime='Ethereum')}<" in dolje], [kao_drugi, not kao_drugi and x["s"] is not None], (hr, j))

    def test_the_two_parts_add_up(self):
        """As they are written, for every coin; and they are those of projekti/dan.py."""
        self.upisi(prosinac(2))
        T, broj = danstr._racun(NOW), lambda s: round(float(s.replace("−", "-").replace(",", ".").rstrip(" %")), 1)   # noqa: E731
        for i in KARTE:
            h, x = self.nova(f"/projekti/{i}"), D.coin(T, i)
            (a, _p, s), (b, pod, svoje) = self.dvoje(h)
            self.assertEqual((a, b, broj(s)), ("Zajedno s Bitcoinom", "Razlika" if x["vrsta"] == "drugi" else f"Samo {IMENA['hr'][i]}", round(100 * x["s"], 1)))
            self.assertAlmostEqual(broj(s) + broj(svoje), round(100 * x["px"], 1), 6, i)
            self.assertEqual(pod == "toliko se miče i običnog dana", 3 * x["jos"] >= x["dana"], i)
            if "običnog" not in pod:
                self.assertEqual(pod, tekst(f"inače oko {danstr._p(x['inace'], 'hr')}"))
        for jos, obican in ((122, True), (121, False)):                                                        # on a third of the days before it was as much on its own
            with mock.patch.object(D, "coin", side_effect=lambda T, i, k=None, coin=D.coin: {**coin(T, i, k), "jos": jos, "dana": 366}):
                self.assertEqual("toliko se miče i običnog dana" in self.vrh("/projekti/eth"), obican)

    def test_the_day_before_only_when_it_was_the_other_one(self):
        """With Bitcoin or not, on both days. A day that says neither (an ordinary one, one with the others while Bitcoin stood, one whose own part was nothing unusual) is no
        other answer. The title says which day it was: "obrnuto" stood on every third such page over two days on which the coin went with most of the others."""
        s, bez, nista = dan(), dan("drugi", px=-.019, jos=2), dan("obican")
        self.assertEqual([S._s_bitcoinom(x) for x in (s, dan(market="cijelo"), dan("oboje"), dan("oboje", market="ostali"), dan("sam", jos=121, dana=366), bez, nista, dan("premalo"),
                                                      dan("drugi"), dan("sam", jos=122, dana=366))], [True, True, True, None, False, False, None, None, None, None])
        c = {"T": {"dani": ["a", "b"]}, "id": "eth", "ime": "Ethereum"}
        for x, y, ima in ((s, bez, True), (bez, s, True), (s, s, False), (bez, dan("sam", jos=2), False), (s, nista, False), (nista, bez, False), (s, dan("drugi"), False), (s, None, False)):
            with mock.patch.object(D, "coin", return_value=y) as m:
                self.assertEqual(bool(S._dan_prije(c, {**x, "dan": "b"}, "hr")), ima)
                m.assert_called_once_with(c["T"], "eth", 0)
        sam = lambda **k: dan("sam", jos=2, **k)                                                              # noqa: E731
        for x, y, hr, en in ((s, bez, "Bitcoin je pao 10,3 %, a Ethereum samo 1,9 %.", "Bitcoin fell 10.3%, Ethereum only 1.9%."), (s, sam(px=-.081), "Bitcoin je pao 10,3 %, a Ethereum 8,1 %.", "Bitcoin fell 10.3%, Ethereum 8.1%."),
                             (s, sam(px=.031), "Bitcoin je pao 10,3 %, a ova je cijena porasla 3,1 %.", "Bitcoin fell 10.3% while this price rose 3.1%."),
                             (s, sam(px=.0001), "Bitcoin je pao 10,3 %, a ova se cijena gotovo nije pomaknula.", "Bitcoin fell 10.3% while this price hardly moved."),
                             (s, sam(px=-.05, btc=.0001), "Bitcoin se gotovo nije pomaknuo, a ova je cijena pala 5,0 %.", "Bitcoin hardly moved while this price fell 5.0%."),
                             (bez, s, "Bitcoin je pao 10,3 %, a Ethereum 12,4 %.", "Bitcoin fell 10.3%, Ethereum 12.4%."),
                             (bez, dan("oboje", px=-.04), "Bitcoin je pao 10,3 %, a Ethereum 4,0 %.", "Bitcoin fell 10.3%, Ethereum 4.0%.")):      # never "only": it went with it
            with mock.patch.object(D, "coin", return_value=y):
                for j, ocekivano, naslovi in (("hr", hr, ("Dan prije cijena je išla s Bitcoinom", "Dan prije cijena nije išla za Bitcoinom")),
                                              ("en", en, ("The day before it went with Bitcoin", "The day before it did not follow Bitcoin"))):
                    self.assertEqual(tekst(S._dan_prije(c, {**x, "dan": "b"}, j)), f"{naslovi[x is s]} {ocekivano}")

    def test_what_the_headline_said_is_not_said_again(self):
        """The block says the rest of the sentence that goes into the ledger (danstr.recenica), never less of it than the headline and the price leave out."""
        self.upisi(prosinac(2))
        T = danstr._racun(NOW)
        for x, _hr, _en in Naslov.SVI:
            x = {**x, "dan": iso(0), "svi": D.coin(T, "eth")["svi"]}
            for j in ("hr", "en"):
                puna = danstr.recenica(x, NOW, "2026-10-22", j)
                s = re.search(r"</h2></div><p>(.*?)</p>", S._ili_sam({"x": x, "now": NOW, "niz": [("2026-10-22",)], "T": T, "id": "eth", "ime": "Ethereum"}, j))[1]
                if x["vrsta"] in ("trziste", "oboje"):                                                         # and then what the two numbers mean
                    self.assertTrue(s.endswith(" " + S._dakle(x, j)))
                    s = s.removesuffix(" " + S._dakle(x, j))
                self.assertIn(s[1:], puna)
                self.assertTrue(puna.endswith(s[1:]) and s[0].isupper(), (x["vrsta"], s))
                self.assertIn("Bitcoin", s)
                if x["vrsta"] in ("trziste", "oboje", "sam"):
                    self.assertLess(len(s), len(puna))

    def test_the_rest_of_todays_page_stays_as_it_is(self):
        """"O projektu" is today's page, in its order and letter for letter, without the three blocks that stand on top; what those said more is closed under the new ones: also the
        titles of what is folded today, the days the ranges end on and the former name in the title."""
        self.upisi(hod(zadnje={"btc": [-.05], **ostali(-.05)}), True)
        self.raspon()
        dijelovi = lambda h: re.findall(r'(?s)<section.*?</section>', h)                                       # noqa: E731
        nabora = 0
        for i in KARTE:
            for j in ("hr", "en"):
                stara, h = self.stara(f"/projekti/{i}", j), self.nova(f"/projekti/{i}", j)
                gore = {projektistr.TX[j]["h"]["cijena"], danstr.TX[j]["naslov"], prognozastr.TX[j]["naslov"]}
                ostalo = [x for x in dijelovi(stara) if re.search(r'data-sec="">([^<]*)|$', x)[1] not in gore]
                self.assertEqual(dijelovi(h), ostalo, (i, j))
                self.assertEqual(len(dijelovi(stara)) - len(ostalo), 3)
                uvod = lambda x: x[x.index("</h1>", x.index("<div class=pj>")) + 5:x.index("<section", x.index("<div class=pj>"))]    # noqa: E731 - what it does, its value, for and against
                self.assertIn(uvod(stara), h)
                self.assertEqual((h.count("Data by CoinGecko API"), h.count("<h1>"), h.count("class=zak")), (1, 1, 1))
                self.assertEqual(h[h.index("</div></div><style>"):], stara[stara.index("</div></div><style>"):])
                gore, t, k, sve = self.dio(h), tekst(self.dio(h)), P.karton(i), projektistr.TX[j]["brojke"]
                cijena = projektistr._cijena({"k": k, "s": KR.kretanje(serija.niz(i, NOW), serija.niz("btc", NOW), NOW)}, projektistr.TX[j], j)
                naslovi = [x for x in re.findall(r"<summary>(.*?)</summary>", cijena) if x != sve]              # "Što se tada dogodilo (5)"
                nabora += len(naslovi)
                self.assertEqual([gore.count(f"<h3>{x}</h3>") for x in (*naslovi, sve)], [1] * len(naslovi) + [0])
                kraj = re.findall(r"<p>((?:Za|In) \d+ (?:dana|days) \([^)]+\) [^<]+)</p>", stara)
                self.assertEqual(len(kraj), len(prognozastr._vidljivi(prognozastr.P.citaj(NOW))))
                self.assertEqual([gore.count(f"<p>{x}</p>") for x in kraj], [1] * len(kraj))
                ime = tekst(re.search("<h1>(.*?)</h1>", stara)[1])                                              # "Pancake (bivši PancakeSwap)"
                self.assertTrue(t.split(" ", 1)[1].replace(f" {k['simbol']} (", " (", 1).startswith(ime), t[:60])
                self.assertTrue(t.endswith(S.TX[j]["sam"]))
                self.assertNotRegex(t, LOSE.pattern.replace("će|will|", ""))                                   # the range says "whether it will go up or down, we do not know"
                self.assertEqual(nalazi("/projekti", t), [])
                if j == "en":
                    self.assertNotRegex(t.replace("Hegotá", ""), "[čćžšđČĆŽŠĐ]")
        for s in ("Dana s barem tolikom razlikom", "Svi coini, od najboljeg", "Što se tada dogodilo", "niža nego prije godinu dana", "Cijena na kraju dana, zadnji dan svakog mjeseca",
                  "Cijena od koje računamo", "Svi projekti na jednom grafu"):
            self.assertIn(s, self.vrh("/projekti/eth").replace("viša nego", "niža nego"))
        self.assertGreater(nabora, 2)                                                                          # there are coins with more than three events
        self.assertEqual(self.dio(self.nova("/projekti/eth")).count("<details"), 3)                            # one tap deep, never two

    def test_a_block_the_top_cannot_draw_stays_below(self):
        """Forty days of prices: no chart, no share, no range. Today's page says why, so its blocks stay."""
        n = hod(zadnje={"btc": [-.05], **ostali(-.05)})
        n["aave"] = n["aave"][-40:]
        self.upisi(n)
        self.raspon()
        h = self.nova("/projekti/aave")
        t = tekst(self.dio(h))
        self.assertRegex(t, r"^Coini Aave Još ne znamo ide li cijena za Bitcoinom\. [\d.,]+ \$ −5,\d % jučer Cijena jučer na kraju dana\. Tržište ili sam\? Cijena je jučer pala 5,\d %, a Bitcoin 5,0 %\.")
        self.assertIn("Ovu cijenu pratimo tek od 18.11.2026.", t)
        self.assertEqual((self.dvoje(h), "co-g" in self.dio(h), "Koliko daleko" in t), ([], False, False))
        dolje = tekst(h[h.index('<div class="ms ms-app-hr"'):])
        self.assertIn("pa grafa još nema", dolje)
        self.assertIn("Koliko se cijena micala", dolje)
        self.assertNotIn(danstr.TX["hr"]["naslov"], dolje)

    def test_a_coin_without_yesterdays_price(self):
        n = hod(zadnje={"btc": [-.12, -.05], **{i: [-.13, -.05] for i in KARTE}})
        n["eth"] = n["eth"][:-1]
        self.upisi(n)
        t = self.vrh("/projekti/eth")
        self.assertRegex(t, r"^Coini Ethereum ETH Cijena je pala zajedno s cijelim tržištem\. [\d.,]+ \$ −13,0 % 26\. 12\. Cijena na kraju dana 26\. 12\. Tržište")
        self.assertNotIn("učer", t.partition("Koliko daleko")[0].partition("Prikaži brojke")[0])
        self.assertIn("Tržište ili sam? Da je išla za Bitcoinom kao zadnjih mjeseci, pala bi oko", t)
        self.assertEqual(self.kad, ("podaci su od 27.\u00a012. u 1:00", True))
        self.assertIn("Dec 26 The price at the end of Dec 26. With", self.vrh("/projekti/eth", "en").replace("\u00a0", " "))
        self.sql("DELETE FROM serija WHERE id='eth' AND dan>?", iso(4))                                        # the last day is five days old: its price with its date, no word about it
        t = self.vrh("/projekti/eth")
        self.assertRegex(t, r"^Coini Ethereum [\d.,]+ \$ 23\. 12\. Cijena na kraju dana 23\. 12\. Zadnjih godinu dana")
        self.assertNotIn("Tržište ili sam", t)
        self.sql("DELETE FROM serija WHERE id='eth'")
        self.assertRegex(self.vrh("/projekti/eth"), "^Coini Ethereum O projektu$")
        self.assertIsNone(self.kad)

    def test_a_morning_before_the_new_range(self):
        """Every morning the prices come at 6:20 and the range at the next hourly look of the forecast. On 5 December 25 of 29 prices on top stood outside the older range under them
        and nobody said so: now the page does, in the words of Danas, and in the same way for a price that is inside."""
        n = hod(zadnje={"btc": [-.05], **ostali(-.03), "eth": [-.3], "sol": [.4]})
        self.upisi(n)
        self.raspon(NOW - DAY)
        for i, px, kaze in (("eth", "", 1), ("sol", "", 0), ("bnb", "", None)):
            for j in ("hr", "en"):
                t = self.vrh(f"/projekti/{i}", j)
                prije, sada = (S._cijena(n[i][k][1], j).replace("\u00a0", " ") for k in (-2, -1))
                self.assertIn(f"{IMENA[j][i]} 26. 12. na kraju dana: {prije} " if j == "hr" else f"{IMENA[j][i]} at the end of Dec 26: {prije} ", t)
                self.assertRegex(t, rf"^Co\S+ .*{re.escape(sada)} [−+]\d+[.,]\d ?% (?:jučer|yesterday) ")
                self.assertEqual([s in t for s in danas.TX[j]["izvan"]], [kaze == 0, kaze == 1], (i, j))
        self.raspon()
        self.assertNotIn(danas.TX["hr"]["izvan"][1], self.vrh("/projekti/eth"))                                 # the new one starts from that price

    def test_one_day_on_the_whole_top(self):
        """Its own price of yesterday is here, Bitcoin's (or those of enough others) is not: the top stays with the day before, the chart ends on it, and a range that already starts
        from the newer price waits in today's block under it."""
        n = hod(zadnje={"btc": [-.12, -.05], **{i: [-.13, -.05] for i in KARTE}})
        for ceka in (("btc",), KARTE[:12]):
            self.sql("DROP TABLE IF EXISTS serija")
            self.upisi({i: v[:-1] if i in ceka else v for i, v in n.items()})
            self.raspon()
            i = "zec"
            self.assertEqual(prognozastr.P.citaj(NOW)["rasponi"][i][7]["dan"], NOW // DAY - 1)
            h = self.nova(f"/projekti/{i}")
            t, novija, starija = tekst(self.dio(h)), *(S._cijena(n[i][k][1], "hr") for k in (-1, -2))
            self.assertRegex(t, rf"^Coini Zcash ZEC Cijena je pala [^.]+\. {re.escape(tekst(starija))} −13,0 % 26\. 12\. ")
            self.assertNotIn(novija, re.sub("(?s)<details.*?</details>", "", self.dio(h)))
            self.assertNotRegex(t, r"jučer|27\. 12\. 2026\.")                                                  # not in the table under the chart either
            self.assertNotIn("Koliko daleko", t)
            self.assertIn("kolovoz 26. 12.", t)
            self.assertIn(prognozastr.TX["hr"]["naslov"], h[h.index('<div class="ms ms-app-hr"'):])
            self.assertEqual(self.kad, ("podaci su od 27.\u00a012. u 1:00", True))
            self.assertRegex(self.vrh(), rf"Zcash ZEC [^$]+ {re.escape(tekst(starija))} −13,0 % ")              # as on the list

    def test_a_calm_day_and_a_day_of_twenty_percent(self):
        self.upisi(hod(zadnje={"btc": [.001], **ostali(.003), "sol": [.21], "eth": [.0002]}))
        self.assertRegex(self.vrh("/projekti/eth"), r"^Coini Ethereum ETH Bio je to običan dan\. [\d.,]+ \$ 0,0 % jučer Cijena jučer na kraju dana\. Tržište ili sam\? Cijena se jučer gotovo nije pomaknula")
        self.assertIn("<i class=ds-u>0,0\u00a0% jučer</i>", self.nova("/projekti/eth"))                         # neither green nor red
        self.assertRegex(self.vrh("/projekti/sol"), r"^Coini Solana SOL Cijena je išla svojim putem\. [\d.,]+ \$ \+21,0 % jučer Cijena jučer na kraju dana\. Tržište ili sam\? Porasla je 21,0 %, a Bitcoin samo 0,1 %\.")

    def test_the_range(self):
        """The same picture and the same sentence as on Danas, for this coin; hidden when the forecast hides it, and then today's block says why."""
        self.upisi(hod(zadnje={"btc": [-.05], **ostali(-.05)}))
        self.raspon()
        svi = prognozastr.P.citaj(NOW)["rasponi"]
        for i in ("eth", "pump"):
            t = self.vrh(f"/projekti/{i}")
            r = svi[i][7]
            lo, px, hi = (tekst(prognozastr.cijena(r[k], "hr")) for k in ("lo", "px", "hi"))
            self.assertRegex(t, rf"Koliko daleko može za sedam dana {re.escape(IMENA['hr'][i])} jučer na kraju dana: {re.escape(px)} {re.escape(lo)} −\d+ % \+\d+ % {re.escape(hi)} Kamo će cijena")
            self.assertIn(tekst(prognozastr._koliko(prognozastr.P.citaj(NOW), 7, "hr")), t)
        with mock.patch.object(prognozastr, "_vidljivi", return_value=[]):
            h = self.nova("/projekti/eth")
            self.assertNotIn("Koliko daleko", self.dio(h))
            self.assertIn(prognozastr.TX["hr"]["naslov_p"], h)

    def test_one_broken_part_takes_down_only_itself(self):
        self.upisi(hod(zadnje={"btc": [-.05], **ostali(-.05)}))
        self.raspon()
        dijelovi = {"_ili_sam": ("Tržište ili sam?", danstr.TX["hr"]["naslov"]), "_godina": ("Zadnjih godinu dana", ">Cijena<"), "_daleko": ("Koliko daleko može", prognozastr.TX["hr"]["naslov"])}
        for f, (novi, stari) in dijelovi.items():
            with mock.patch.object(S, f, side_effect=ValueError("x"), __name__=f), contextlib.redirect_stdout(io.StringIO()) as log:
                h, _kad = S.stranica(self.stara("/projekti/eth"), "/projekti/eth", "", "hr", NOW)
            self.assertIn(f"{f}: ValueError", log.getvalue())
            self.assertEqual([x[0] in h for x in dijelovi.values()], [x[0] != novi for x in dijelovi.values()], f)
            self.assertIn(stari, h)                                                                            # and the block it stands for is back

    def test_a_copy_from_before_the_first_prices_gets_the_chart_too(self):
        """Today's page is at most a quarter of an hour old, the top is counted now: the chart in the fold brings what it needs when the copy has none."""
        bez = self.stara("/projekti/eth")
        self.assertNotIn("<figure", bez)
        self.upisi(hod(zadnje={"btc": [-.05], **ostali(-.05)}))
        h, _kad = S.stranica(bez, "/projekti/eth", "", "hr", NOW)
        self.assertEqual((h.count("window.gfInit=()"), "<figure" in h), (1, True))
        self.assertEqual(self.nova("/projekti/eth").count("window.gfInit=()"), 1)


class Godina(Baza):
    """The year's picture: the coin dark, the same start moved by Bitcoin pale, the words beside the pale line."""

    def slika(self, id="eth", j="hr", now=NOW):
        g = re.search(r"(?s)<div class=co-g .*?</div><p class='ds-x co-x'>.*?</p>", self.nova(f"/projekti/{id}", j, now))
        if not g:
            return None
        crte = {k: [tuple(map(float, x.split())) for x in d.split("L")] for k, d in re.findall(r'<path( class=co-p)? vector-effect=non-scaling-stroke d="M([^"]+)"/>', g[0])}
        return g[0], crte[""], crte.get(" class=co-p"), re.search(r"<span style='top:(-?\d+)px;([^']+)'>([^<]+)</span>", g[0])

    def test_the_two_lines(self):
        n = hod(zadnje={"btc": [-.05], **ostali(-.05)})
        self.upisi(n)
        h, tamna, blijeda, _n = self.slika()
        eth, btc = dict(n["eth"]), dict(n["btc"])
        dani = [d for d in sorted(eth) if d >= iso(365)]
        self.assertEqual((len(tamna), len(blijeda), tamna[0], blijeda[0][0], blijeda[-1][0]), (366, 366, blijeda[0], 0, 100))       # the same start, the same days
        cijene = [eth[d] for d in dani], [eth[dani[0]] * btc[d] / btc[dani[0]] for d in dani]
        lo, hi = min(map(min, cijene)), max(map(max, cijene))
        for crta, px in zip((tamna, blijeda), cijene):
            for (x, y), p, k in zip(crta, px, range(366)):
                self.assertAlmostEqual(x, 100 * k / 365, delta=.01)
                self.assertAlmostEqual(y, S.DNO - (S.DNO - S.VRH) * (p - lo) / (hi - lo), delta=.06)
        a, b = (danstr._z(px[-1] / px[0] - 1, "hr") for px in cijene)
        self.assertIn(f'aria-label="Ethereum {a}, Bitcoin {b}."', h)
        self.assertEqual([tekst(x) for x in re.findall(r"<span style='left:[^']*'>(.*?)</span>", h)] + [tekst(h).split()[-1]], ["prosinac", "travanj", "kolovoz", "jučer"])
        self.assertIn(f"<i style='top:{tamna[-1][1]:.1f}px'></i>", h)

    def test_the_words_lie_beside_the_pale_line(self):
        """On nobody's line at any width, inside the picture, and next to the pale one: no dark line between them, in many made-up years."""
        r, uz = random.Random(5), []
        for seme in range(24):
            self.upisi(hod(ids=("btc", *KARTE[:21]), seme=seme, veza={KARTE[0]: (r.choice((.2, 1, 1.6)), r.choice((.004, .02, .05)))}))
            _h, tamna, blijeda, natpis = self.slika(KARTE[0])
            y, strana = int(natpis[1]), natpis[2]
            od = {"right:0": 100 - S.NATPIS, "left:0": 0}.get(strana, 50 - S.NATPIS / 2)
            self.assertEqual(natpis[3], "da je išla kao Bitcoin")
            self.assertTrue(0 <= y and y + 16 <= S.VISINA, (seme, y))
            u = [[q for x, q in crta if od <= x <= od + S.NATPIS] for crta in (tamna, blijeda)]
            for crta in u:
                self.assertFalse([q for q in crta if y + 1 < q < y + 14], (seme, y))
            uz.append(min(u[1]) - y - 16 if y < min(u[1]) else y - max(u[1]))
        self.assertLess(statistics.median(uz), 8)                                                              # px from the pale line
        self.assertLess(max(uz), 25)

    def test_a_short_past_and_holes(self):
        n = hod(zadnje={"btc": [-.05], **ostali(-.05)})
        n["eth"] = n["eth"][-150:]
        n["sol"] = [x for x in n["sol"] if not iso(90) <= x[0] <= iso(80)]
        n["btc"] = [x for x in n["btc"] if x[0] not in (iso(200), iso(365))]
        self.upisi(n)
        h, tamna, blijeda, _n = self.slika()
        self.assertEqual((len(tamna), len(blijeda)), (150, 150))
        _h, tamna, blijeda, _n = self.slika("sol")
        self.assertEqual((len(tamna), len(blijeda)), (355, 353))
        self.assertEqual(blijeda[0], tamna[1])                                                                 # Bitcoin's first day is the second one: there both start
        n["eth"] = n["eth"][-60 + 1:]
        self.sql("DELETE FROM serija")
        self.upisi(n)
        self.assertIsNone(self.slika())                                                                        # under sixty days there is no chart

    def test_the_title_and_the_sentence_name_one_period(self):
        """The share is counted from the days that have sixty before them, so a chart of six months has a share of four: then the title names no period. No month stands twice."""
        n = hod(zadnje={"btc": [-.05], **ostali(-.05)})
        for i, dana in (("eth", 150), ("sol", 372), ("ada", 88), ("bnb", 500)):
            n[i] = n[i][-dana:]
        self.upisi(n)
        for i, razdoblje, naslov, mjeseci in (("eth", "zadnja 3 mjeseca", "Cijena uz Bitcoin", 4), ("sol", "zadnjih 10 mjeseci", "Cijena uz Bitcoin", 4), ("ada", None, "Cijena uz Bitcoin", 3),
                                              ("bnb", "zadnju godinu", "Zadnjih godinu dana", 4)):
            h, _t, _b, _n = self.slika(i)
            t = self.vrh(f"/projekti/{i}")
            self.assertRegex(t, rf"{naslov} {'Cijena inače [^.]+ Bitcoinom. Od 100 dijelova njezina kretanja kroz ' + razdoblje if razdoblje else 'da je išla'}")
            red = [tekst(x) for x in re.findall(r"<span[^>]*>([^<]+)</span>", h[h.index("co-x"):])]
            self.assertEqual((len(red), len(set(red))), (mjeseci, mjeseci), red)
        self.assertIn("The price beside Bitcoin The price usually follows", self.vrh("/projekti/eth", "en"))
        self.assertIn("The last year The price usually follows", self.vrh("/projekti/bnb", "en"))

    def test_the_share(self):
        self.upisi(hod(zadnje={"btc": [-.05], **ostali(-.05)}, veza={"eth": (1.1, .008), "hype": (.9, .05)}))
        T = danstr._racun(NOW)
        for i, s in (("eth", "Cijena inače uglavnom ide za Bitcoinom. "), ("hype", "Cijena inače slabo ide za Bitcoinom. ")):
            u = danstr.od100(D.coin(T, i)["udio"])
            self.assertRegex(self.vrh(f"/projekti/{i}"), rf"Zadnjih godinu dana {s}Od 100 dijelova njezina kretanja kroz zadnju godinu {u} (ide|idu) zajedno s Bitcoinom\. da je išla")
        self.assertIn("The last year The price usually follows Bitcoin. Of 100 parts of its movement over the last year,", self.vrh("/projekti/eth", "en"))


class JedanOdgovor(Baza):
    def test_every_screen_says_the_same_of_a_coin_and_a_day(self):
        """Danas, Coini and the page of the coin: one change, one word, one price, one sentence about the market."""
        for zadnje in ({"btc": [-.103], **ostali(-.02), "near": [.111], "bnb": [-.071]}, {"btc": [-.12], **ostali(-.13), "zec": [.226]}, {"btc": [.001], **ostali(.004), "tao": [.2], "ena": [-.19]},
                       {"btc": [.03], **ostali(-.012)}):
            self.upisi(hod(zadnje=zadnje))
            danas_, T = danas.podaci(NOW), danstr._racun(NOW)
            for j in ("hr", "en"):
                tocke = {a: tekst(b) for a, b in re.findall(r'<a href="(/[^"]*)" tabindex=-1><circle [^>]*><title>([^<]+)</title>', danas._coini(danas_, j))}
                popis = self.nova(lang=j)
                vece = {a: tekst(b) for a, b in re.findall(r'<a href="(/[^"]*)" tabindex=-1><circle [^>]*><title>([^<]+)</title>', popis)}
                self.assertEqual((vece, len(vece)), (tocke, 31))
                self.assertEqual(set(re.findall(r"<circle [^>]* r=([\d.]+)", popis)), {str(S.VELIKA + .5)})
                svi = f">{danas.TX[j]['svi']}<"                                                                # "All" on Danas leads to this list, so it is not on it
                self.assertEqual((svi in danas._coini(danas_, j), svi in self.dio(popis)), (True, False))
                redci = {x[0]: x for x in redovi(popis)}
                self.assertEqual({a: f"{IMENA[j].get(a.rpartition('/')[2], 'Bitcoin')} {x[4]}" for a, x in redci.items()}, tocke)
                for i in random.Random(3).sample(KARTE, 6) + ["near", "zec", "tao"]:
                    h, x, red = self.nova(f"/projekti/{i}", j), D.coin(T, i), redci[f"/projekti/{i}"]
                    self.assertIn(f"<h1>{S.esc(S.zakljucak(x, j))}</h1>", h)
                    self.assertEqual(tekst(re.search("<p class=ds-c>.*?</p>", h)[0]), f"{red[3]} {red[4]} {'jučer' if j == 'hr' else 'yesterday'}")
                    self.assertTrue(red[2].endswith(S._uz(x, j)), red)
                    neobican = i in ST.gotov(T, iso(0), IMENA)["neobicni"]
                    self.assertTrue(not neobican or x["vrsta"] == "sam", i)
                self.assertTrue(tekst(self.dio(popis)).startswith(tekst(ST.gotov(T, iso(0), IMENA)[j][0])))

    def test_two_screens_on_a_day_that_swung(self):
        """3 October, 20:05: Danas said "Miran dan, ali neobičan za 2 coina", Coini at the same moment "Bitcoin je jučer naglo pao". Both read the report of the last midnight now, and their
        pictures name the same coins."""
        kraj = int(NOW // DAY * DAY)
        glava = lambda h: tekst(re.search(r"(?s)<h1>.*?</h1><p class=ds-m>.*?</p>", h)[0])                      # noqa: E731
        imena = lambda h: re.findall(r'font-weight=600 fill="var\(--fg\)">([^<]+)</text>', h)                  # noqa: E731
        self.upisi(hod(zadnje={"btc": [-.004], **ostali(-.002), "near": [.25], "tao": [-.2], "zec": [.3]}))
        for dalje, danas_, coini in ((94000, "Bitcoin se jučer dosta micao", "Bitcoin se jučer dosta micao"), (99500, "Miran dan, ali neobičan za 3 coina.", "Jučer je bio miran dan, ali neobičan za 3 coina."),
                                     (None, "Miran dan, ali neobičan za 3 coina.", "Jučer je bio miran dan, ali neobičan za 3 coina.")):
            with contextlib.closing(C.connect(C.DB)) as con, con:
                con.execute("DELETE FROM snap")
            self.sat(int(NOW) - 90, 100000, 100100, 100200)                                                     # the last 24 hours were calm
            if dalje:
                self.sat(kraj + 300, 100000, 99600, dalje)
            a, b = danas.vrh(danas.podaci(NOW), "hr"), self.nova()
            self.assertTrue(glava(a).startswith(danas_) and glava(b).startswith(coini), (glava(a), glava(b)))
            self.assertEqual(glava(a).rpartition(": ")[2] if "Miran" in danas_ else glava(a), glava(b).partition(". ")[2] if "Miran" in danas_ else glava(b))
            self.assertEqual((imena(a), len(imena(a))), (imena(b), 3))

    def test_a_price_is_written_in_one_way(self):
        """The same close of Bitcoin under its range on Danas and in the list; the price on top of a coin's page, the one its range starts from and those in the closed blocks and
        under a finger on their chart. The ends of a range keep three figures, as on Danas; today's page stays as it is."""
        n = hod(zadnje={"btc": [-.05], **ostali(-.05)})
        n = {i: [(d, p * {"btc": 52850, "eth": 1413.7, "zec": 915.2, "sol": 57.63, "pump": .003352}.get(i, 1) / x[-1][1]) for d, p in x] for i, x in n.items()}
        self.upisi(n)
        self.raspon()
        self.assertIn("Bitcoin jučer na kraju dana: 52.850 $", tekst(danas.vrh(danas.podaci(NOW), "hr")))
        self.assertIn("Bitcoin at the end of yesterday: $52,850", tekst(danas.vrh(danas.podaci(NOW), "en")))
        for j, cijene in (("hr", ("52.850 $", "1.414 $", "915 $", "57,6 $", "0,00335 $")), ("en", ("$52,850", "$1,414", "$915", "$57.6", "$0.00335"))):
            r = {x[0].rpartition("/")[2]: x[3] for x in redovi(self.nova(lang=j))}
            self.assertEqual(tuple(r[i] for i in ("trziste", "eth", "zec", "sol", "pump")), cijene)
            for i, px in zip(("eth", "zec", "sol", "pump"), cijene[1:]):
                t = self.vrh(f"/projekti/{i}", j)
                h = self.dio(self.nova(f"/projekti/{i}", j))
                self.assertNotRegex(h, r"\d\.\d{3},\d\d\u00a0\$|\$\d+,\d{3}\.\d\d")                               # no cents from 1,000 $ on
                self.assertGreater(h.count(px.replace(" ", "\u00a0")), 4)                                       # on top, the range, both closed blocks, the chart
                if i == "eth":
                    self.assertNotIn("1.410\u00a0$" if j == "hr" else "$1,410", h)
                    self.assertIn("1.410\u00a0$" if j == "hr" else "$1,410", self.stara(f"/projekti/{i}", j))
                    lo, hi = (prognozastr.cijena(prognozastr.P.citaj(NOW)["rasponi"][i][7][k], j) for k in ("lo", "hi"))
                    self.assertTrue(h.count(lo) > 1 and h.count(hi) > 1)
                self.assertRegex(t, rf"{re.escape(px)} −5,\d % jučer Cijena jučer na kraju dana\. Tržište.*{re.escape(IMENA[j][i])} jučer na kraju dana: {re.escape(px)}" if j == "hr" else
                                 rf"{re.escape(px)} −5\.\d% yesterday The price at the end of yesterday\. With the market.*{re.escape(IMENA[j][i])} at the end of yesterday: {re.escape(px)}")

    def test_the_larger_dots_cover_nothing(self):
        """The picture of Danas with larger dots: no two of them touch, no name lies on a dot, on a line or on another name, nothing leaves the picture (the geometry of
        tests/test_ekran_offline.py, on the narrowest phone and on three wider screens)."""
        from tests import test_ekran_offline as E
        t = E.Danas("test_nothing_covers_a_name")
        r, prava = random.Random(11), danas._coini
        self.assertEqual(min(y for _x, y in danstr._mjesta({i: .01 * n for n, i in enumerate(KARTE)}, [], r=S.VELIKA)[0].values()), S.VELIKA + 3)      # above the axis
        with mock.patch.object(danas, "_coini", side_effect=lambda d, j: prava(d, j, S.VELIKA, "")):
            for _ in range(80):
                m, s = r.gauss(0, .03), r.choice((.01, .02, .04, .07))
                svi = {"btc": m + r.gauss(0, .02), **{i: max(-.6, r.gauss(m, s) * r.choice((1, 1, 1, 2.5))) for i in KARTE}}
                t.cisto(svi)
                kugle = [q[0] for _n, q in t.tocke(svi)[2]]
                self.assertEqual({q[2] for q in kugle}, {S.VELIKA + .5})
                for a, (x, y, _r) in enumerate(kugle):
                    self.assertFalse([1 for x1, y1, _r1 in kugle[a + 1:] if math.hypot(x - x1, y - y1) < 2 * S.VELIKA + .4])
            t.cisto({"btc": -.103, **{i: -.028 - .001 * k for k, i in enumerate(KARTE)}, "near": .111, "zec": .226})
            t.cisto({"btc": .001, **{i: -.012 + .0009 * k for k, i in enumerate(KARTE)}, "trx": .02, "lit": -.109, "ray": -.047}, ["trx"])


# ---------- the rendered page ---------------------------------------------------------------------------------------------------

class Preglednik(Baza):
    """The limits of the plan (tests/test_ekran_offline.py says which) on the rendered pages, at 320, 360, 390 and 1280 px, with a script and without."""

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_every_state_at_every_width(self):
        n = hod(zadnje={"btc": [-.02, -.12], **{i: [-.02, -.13 - .002 * (k % 7)] for k, i in enumerate(KARTE)}, "zec": [.01, .226], "near": [.111, -.155], "eth": [.03, -.124]},
                veza={"eth": (1.2, .006)})
        n["aave"] = n["aave"][-40:]
        n["gram"] = n["gram"][-170:]
        n["sky"] = [x for x in n["sky"] if x[0] != iso(1)]
        miran = hod(seme=9, zadnje={"btc": [.001], **ostali(.004), "xlm": [.103], "gram": [.102]})
        stanja = (("pad", n, (("/projekti", ""), ("/projekti", "v=vrijednost"), ("/projekti", "v=datumi"), ("/projekti/eth", ""), ("/projekti/near", ""), ("/projekti/aave", ""), ("/projekti/gram", ""), ("/projekti/cake", ""))),
                  ("miran", miran, (("/projekti", ""), ("/projekti/hype", ""))), ("nemiran", miran, (("/projekti", ""),)), ("nista", {}, (("/projekti", ""), ("/projekti/hype", ""))))
        putevi, izvori = [], {}
        with mock.patch.object(ekran, "nacin", return_value="pregled"):
            for ime, niz, strane in stanja:
                self.sql("DROP TABLE IF EXISTS serija")
                self.upisi(niz, bool(niz))
                if niz:
                    self.raspon()
                if ime == "nemiran":
                    self.sat(int(NOW // DAY * DAY) + 300, 100000, 99600, 94000)
                for put, upit in strane:
                    for j in ("hr", "en"):
                        h = ekran.okvir(self.nova(put, j, upit=upit), put, j, self.kad)
                        putevi.append(os.path.join(os.path.dirname(self.db), f"{ime}_{put.strip('/').replace('/', '~')}_{upit[2:]}_{j}.html"))
                        izvori[putevi[-1]] = {tekst(x) for x in re.findall(r'(?s)<a [^>]*href="http[^>]*>(.*?)</a>', h[h.index('<div class="ms ms-app-'):])}
                        with open(putevi[-1], "w", encoding="utf-8") as f:
                            f.write(h.replace("/static/font/", f"file://{ROOT}/ui/static/fonts/"))
        p = subprocess.run(["node", os.path.join(ROOT, "tests", "ekran_playwright.js"), *putevi], capture_output=True, text=True, timeout=600, cwd=ROOT)
        if p.returncode and ("Cannot find module" in p.stderr or "Executable doesn't exist" in p.stderr):
            self.skipTest("playwright")
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        out = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertEqual(len(out), 5 * len(putevi))
        for r in out:
            with self.subTest(os.path.basename(r["f"]), sirina=r["sirina"], skripte=r["js"]):
                self.assertEqual((r["greske"], r["vuce"], r["van"], r["sudari"], r["crte"], r["okviri"]), ([], r["sirina"], [], [], [], []))
                self.assertGreaterEqual(r["kontrast"], 4.5)
                if r["sirina"] < 700:
                    self.assertLessEqual((r["prvi"] <= 160, len(r["velicine"])), (True, 5), r["velicine"])
                    self.assertEqual([m for m in r["mali"] if m.rpartition(" ")[0] not in izvori[r["f"]]], [])       # but the links to a source inside today's sentences
        for a, b in zip(out[2::5], out[3::5]):
            self.assertEqual((a["sirina"], a["js"], b["js"], a["tekst"]), (390, True, False, b["tekst"]))
        dodir = out[2]["dodir"]                                                                                # Bitcoin's dot and name, two names with their numbers, a finger beside each of them
        self.assertEqual(({a for a, _b in dodir}, len(dodir)), ({"/trziste", "/projekti/near", "/projekti/zec"}, 3 + 4 + 4))
        self.assertEqual([x for x in dodir if x[0] != x[1]], [])


# ---------- who gets it ---------------------------------------------------------------------------------------------------------

class Posluzitelj(Baza):
    """The answer of the server with data: only the reader of the preview gets the new pages, nothing of them is stored. The roles, the languages and the other pages:
    tests/test_ekran_offline.py."""

    def setUp(self):
        super().setUp()
        self.upisi(hod(zadnje={"btc": [-.05], **ostali(-.05)}), True)
        srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        srv.verbose = False
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.port = srv.server_address[1]
        for p in (mock.patch.object(pagecache, "_store", {}), mock.patch.object(pagecache, "SNAP_DIR", ""), mock.patch.object(run_ui, "AUTH", False), mock.patch.object(run_ui.Handler, "role", "admin"),
                  mock.patch.object(ekran, "nacin", return_value="pregled"), mock.patch.object(S.time, "time", return_value=NOW), mock.patch.dict(os.environ, I18N_OFF="1")):
            p.start()
            self.addCleanup(p.stop)

    def zovi(self, put, novi=False, lang="hr"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            c.request("GET", put, headers={"Cookie": f"cb_lang={lang}" + "; cb_novi=1" * novi})
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            c.close()

    def test_only_the_preview_and_no_copy_of_it(self):
        putevi = ("/projekti", "/projekti?v=vrijednost", "/projekti?v=datumi", "/projekti/eth", "/projekti/ETH")
        stare = {(p, j): self.zovi(p, lang=j) for p in putevi for j in ("hr", "en")}
        self.assertEqual(stare["/projekti", "hr"], stare["/projekti?v=vrijednost", "hr"])                      # today's list knows no other order
        nove = {(p, j): self.zovi(p, True, j) for p in putevi for j in ("hr", "en")}
        for k, (code, h) in nove.items():
            self.assertEqual((code, 'class="ds co"' in h, "<span class='ek-k'>" in h, "CSS ERR" in h), (200, True, True, False), k)
        self.assertIn("Najveći pomaci", nove["/projekti", "hr"][1])
        self.assertIn("Vrijednost svih tokena", nove["/projekti?v=vrijednost", "hr"][1])
        self.assertIn("ponedjeljak 28.\u00a012. u 1:00", nove["/projekti/eth", "hr"][1])
        self.assertIn("<title>Coini · ", nove["/projekti", "hr"][1])
        self.assertIn("Tržište ili sam?", nove["/projekti/ETH", "hr"][1])
        self.assertEqual({k: self.zovi(k[0], lang=k[1]) for k in stare}, stare)
        self.assertGreater(len(pagecache._store), 2)
        for k, v in pagecache._store.items():
            self.assertNotRegex(gzip.decompress(v[3]).decode(), r"ds co|co-l|ek-red|Tržište ili sam", k)
        self.assertEqual(self.zovi("/projekti/nema", True)[0], 404)

    def test_what_breaks_shows_todays_page(self):
        with mock.patch.object(S, "popis", side_effect=ValueError("x")), contextlib.redirect_stderr(io.StringIO()) as log:
            code, h = self.zovi("/projekti", True)
        self.assertEqual((code, 'class="ds co"' in h, "Kod " in h and "projekata vlasnici tokena" in h, ">Memecoini<" in h), (200, False, True, True))
        self.assertIn("ValueError", log.getvalue())


class Odvojeno(unittest.TestCase):
    def test_who_reads_it(self):
        """The web server alone, for the reader of the preview."""
        citac, tko = re.compile(r"(?m)^\s*from ui import [^\n]*\bcoini\b|\bui\.coini\b"), set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output", "tests")]
            for f in fs:
                if f.endswith(".py"):
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        if citac.search(x.read()):
                            tko.add(os.path.relpath(os.path.join(d, f), ROOT))
        self.assertEqual(tko, {"run_ui.py"})

    def test_no_formula_no_network_nothing_written(self):
        with open(os.path.join(ROOT, "ui", "coini.py"), encoding="utf-8") as f:
            s = f.read()
        self.assertNotRegex(s, r"\b(?:INSERT|UPDATE|DELETE|SELECT)\b|(?i:urllib\.request|requests|https?:|sqlite|binance|bybit|\bokx\b|deribit|coinbase|kraken|llama)|log1p|expm1|median|import math")
        css = S.CSS
        self.assertLessEqual({int(float(v)) for v in re.findall(r"font(?:-size:|:600 )([\d.]+)px", css)}, {12, 14, 16, 18, 28})
        self.assertRegex(css, r"\.co-l a\{[^}]*min-height:62px")
        self.assertRegex(css, r"\.co-b>summary\{[^}]*min-height:44px")
        self.assertIn(".co-j a>svg{grid-area:1/-2}", css)                                                       # on a laptop the arrow of a row without a change stands under the others


if __name__ == "__main__":
    unittest.main()
