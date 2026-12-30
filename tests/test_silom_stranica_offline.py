"""Failed bets on the page (28.12., ui/silomstr.py; the numbers: tests/test_silom_offline.py): the row `likv` of Tržište > Makro in the app."""
import json
import os
import re
import sqlite3
import sys
import unittest
from html import unescape
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from silom import podaci as P, posao as J  # noqa: E402
from tests.test_bez_izvora_offline import nalazi, tekst  # noqa: E402
from tests.test_likvidacije_stranice_offline import MIR, NOW, P as LP, Uravnotezen, slozi as objave_x  # noqa: E402
from tests.test_silom_offline import D, H, TIHO, Baza, burza, dan  # noqa: E402
from ui import likvidacije as L, makrosit, silomstr as S, trzisteapp  # noqa: E402

SADA = dan(21, 13)                                    # the day after the last one of the past
ZABRANJENO = r"(?i)\bzbog\b|because|due to|leverage|polug|\bkup(?:i|ujte)\b|\bprodaj|\bbuy\b|\bsell\b|S&P|će (?:pasti|rasti)|will (?:fall|rise)|% pada|of the fall"


def rijeci(html):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", html)))).replace("\u00a0", " ")


class Strana(Baza):
    def setUp(self):
        super().setUp()
        J.prolaz(dan(21, 9), log=TIHO, pitaj=burza, spavaj=TIHO)
        self.v = P.citaj()

    def red(self, lang="hr", now=SADA, v=None):
        recenica, html = S.redak(lang, self.v if v is None else v, now)
        return recenica.replace("\u00a0", " "), html

    def prve(self, h):
        """What every card says first: the conclusion of the first one, the sentence of the second."""
        return [rijeci(re.sub("</?b>", "", a or b)).strip() for a, b in re.findall(r"<h3 class=zns-h>(.*?)</h3>|<p class=zns-1>(.*?)</p>", h)]

    def iskljuci(self):
        with open(self.prekidac, "w") as x:
            x.write('{"prikaz": false}')


class Kartice(Strana):
    def test_what_it_says(self):
        r, h = self.red()
        t = rijeci(h)
        self.assertEqual(r, "Padne li Bitcoin 5 %, na jednoj velikoj burzi propale bi oklade na rast vrijedne 58 mil. $. Poraste li 5 %, propale bi oklade na pad vrijedne 69 mil. $.")
        self.assertEqual(self.prve(h), ["U jednom satu svaki 7. dolar bio je propala oklada.", r])                          # 29.12.: the conclusion first and short, as in the drawing
        for x in ("Koliko je oklada propalo na jednoj velikoj burzi", "Bilo je to 3. prosinca, u trgovanju Bitcoinom na jednoj velikoj burzi. Kad cijena ode predaleko protiv oklade", "Tri dana zaredom s najviše propalih oklada u mjesecu do 20. prosinca. Najviši stupac je taj sat.", "262 mil. $ u jednom satu",
                  "3. 12. od 10 do 11 h: propalo 262 mil. $, 14 od 100 dolara trgovanja, cijena −5,1 %.", "3. 12. od 10 do 11 h: −5,1 % propale oklade: 14 od 100 dolara trgovanja",
                  "5. 12. od 13 do 14 h: −5,0 % propale oklade: samo 4 od 100 dolara; ostalo", "U običnom satu na propale oklade otpada manje od pola dolara od 100.",
                  "Jučer je na jednoj velikoj burzi propalo 48 mil. $ oklada na rast i 13 mil. $ oklada na pad Bitcoina. Običan dan je oko 60 mil. $.",
                  "Ovo je samo jedna burza, na svima zajedno ih je više.", "Gdje bi propale sljedeće oklade", "Stanje 20. prosinca, pri cijeni od 47.032 $. Pokazuje tko je izložen, a ne kamo ide cijena.", "Od 10 do 11 % niže: 55 mil. $, 459 računa. Jedan sam drži 45 mil. $.",
                  "3. 12. −10,3 % 491 89 3,5", "padne 10 % 99 mil. $ 3.963", "poraste 10 % 118 mil. $ 4.225"):
            self.assertIn(x, t)
        r, h = self.red("en")
        t = rijeci(h)
        self.assertEqual(r, "If Bitcoin falls 5%, bets on a rise worth $58M would fail on one large exchange. If it rises 5%, bets on a fall worth $69M would fail.")
        self.assertEqual(self.prve(h), ["In a single hour one dollar in 7 was a failed bet.", r])
        for x in ("How many bets failed on one large exchange", "That was on December 3, in Bitcoin trading on one large exchange.", "The three days in a row with the most failed bets in the month to December 20. The highest bar is that hour.", "Dec 3, 09:00 to 10:00 UTC: −5.1% failed bets: 14 of 100 dollars",
                  "Dec 5, 12:00 to 13:00 UTC: −5.0% failed bets: only 4 of 100", "Yesterday $48M of bets on a rise and $13M of bets on a fall of Bitcoin failed on one large exchange.", "As of December 20, at a price of $47,032."):
            self.assertIn(x, t)

    def test_the_words_the_app_uses(self):
        """Decided on 28 December: the app does not name the exchange, and a bet that was closed has failed. "By force" explains it, once."""
        for lang, silom in (("hr", "na silu"), ("en", "by force")):
            for k, x in S.TX[lang].items():
                x = x if isinstance(x, str) else " ".join(x)
                self.assertNotRegex(x, r"(?i)hyperliquid|\bpuk|\bpuca|\bbreak|\bbroke|\bforced", k)
                self.assertEqual(x.count(silom), k == "sto", k)

    def test_conclusions_first_and_never_a_cause_a_direction_or_advice(self):
        for lang in ("hr", "en"):
            for now in (SADA, dan(28)):
                h = self.red(lang, now)[1]
                self.assertNotRegex(rijeci(h) + " ".join(" ".join(x) for x in self.natpisi(h)), ZABRANJENO)
                for k in re.findall(r"(?s)<section class=zns>.*?</section>", h):
                    self.assertRegex(k, r"^<section class=zns><h3(?: class=zns-h)?>[^<]+</h3><p")             # a sentence before every picture
                    self.assertLess(k.index("<svg"), k.index("<details class=zns-b>"))
                    self.assertNotIn("<table", k[:k.index("<details class=zns-b>")])                     # the numbers are closed
                self.assertEqual(nalazi("/trziste", tekst(h)), [])                                       # no supplier, price or setting
                self.assertNotIn("Hydromancer", h)                                                       # the credit has its own place
                iznosi = [p for p in re.findall(r"<p class=zns-[1s]>(.*?)</p>", h) if "$" in p and "47" not in p]
                self.assertEqual((len(iznosi), [p for p in iznosi if ("na jednoj velikoj burzi" if lang == "hr" else "on one large exchange") not in p]), (2, []))      # money of bets always says whose
                x = Uravnotezen(re.sub(r"(<(?:line|rect|circle)\b[^>]*?) ?/>", r"\1/>", h))
                self.assertEqual((x.red, x.lose, x.id), ([], [], []))
                self.assertNotRegex(rijeci(h), r"\bNone\b|\bnan\b|[{}]")

    def test_an_old_picture_is_told_in_the_past(self):
        for d, sada in ((23, True), (24, False), (28, False)):
            r, h = self.red(now=dan(d, 13))
            recenica = self.prve(h)[1]
            self.assertEqual((recenica.startswith("Padne li Bitcoin"), "Gdje bi propale sljedeće oklade" in h), (sada, sada), d)
            self.assertEqual(r, recenica if sada else "")                                        # the closed row speaks only of today; what is older stands in the cards, with its date
            self.assertIn("Stanje 20.\u00a0prosinca", h)
        self.assertEqual(recenica, "Da je Bitcoin 20. prosinca pao 5 %, na jednoj velikoj burzi propale bi oklade na rast vrijedne 58 mil. $. Da je porastao 5 %, propale bi oklade na pad vrijedne 69 mil. $.")
        self.assertIn("Gdje bi oklade propale 20.\u00a0prosinca", h)
        zadnji = "Zadnji dan, 20. prosinca: na jednoj velikoj burzi propalo je 48 mil. $ oklada na rast i 13 mil. $ oklada na pad Bitcoina."
        self.assertNotIn(zadnji, rijeci(h[:h.index("<details")]))                               # 29.12.: a day that is not yesterday stands with the numbers
        self.assertIn(zadnji, rijeci(h))
        self.assertIn("Jučer je na jednoj velikoj burzi propalo 48 mil. $", rijeci((x := self.red()[1])[:x.index("<details")]))
        self.assertTrue(self.prve(self.red("en", dan(28))[1])[1].startswith("Had Bitcoin fallen 5% on December 20, bets on a rise worth $58M would have failed on one large exchange."))
        # and so are its numbers: 5 % below the price of the 28th is another price than 5 % below that of the 20th
        for lang, tada, sad in (("hr", ("Da je Bitcoin 20. 12. Propalo bi Računa pao 5 % 58 mil. $ 2.411 pao 10 %", "porastao 5 % 69 mil. $ 3.091", "459 računa. Jedan sam držao je 45 mil. $.", "Pokazuje tko je tada bio izložen, a ne"),
                                 ("Ako Bitcoin Propalo bi Računa padne 5 % 58 mil. $ 2.411 padne 10 %", "poraste 5 % 69 mil. $ 3.091", "459 računa. Jedan sam drži 45 mil. $.", "Pokazuje tko je izložen, a ne")),
                                ("en", ("Had Bitcoin on Dec 20 Would have failed Accounts fallen 5% $58M 2,411 fallen 10%", "risen 5% $69M 3,091", "459 accounts. One of them alone held $45M.", "It shows who was exposed then, not"),
                                 ("If Bitcoin Would fail Accounts falls 5% $58M 2,411 falls 10%", "rises 5% $69M 3,091", "459 accounts. One of them alone holds $45M.", "It shows who is exposed, not"))):
            for now, ima, nema in ((dan(28), tada, sad), (SADA, sad, tada)):
                h = self.red(lang, now)[1]
                druga = h[h.rindex("<section class=zns>"):]
                t = rijeci(druga) + " ".join(self.natpisi(druga)[0]).replace("\u00a0", " ")
                self.assertEqual([x for x in ima if x not in t] + [x for x in nema if x in t], [], (lang, now))
                self.assertIn(f"aria-label='{ {'hr': 'Oklade na Bitcoin 20.', 'en': 'Bets on Bitcoin on December'}[lang]}\u00a0", druga)
        # today's price is no longer the one in the picture: from 2 % on one of the two amounts can be far off (at 2 to 3 % in 28 of 50 hours since June, further away in all 110)
        for sada, danas in ((47032 * .981, True), (47032 * .979, False), (47032 * 1.019, True), (47032 * 1.021, False)):
            r, h = self.red(v={**self.v, "sada": sada})
            self.assertEqual((r != "", self.prve(h)[1].startswith("Padne li Bitcoin"), "Gdje bi propale sljedeće oklade" in h), (danas,) * 3, sada)
        v = {**self.v, "dani": [*self.v["dani"][:-1], {**self.v["dani"][-1], "px": 40000.0}]}                                # no price of today: the last one stored
        self.assertTrue(self.prve(self.red(v=v)[1])[1].startswith("Da je Bitcoin 20. prosinca pao"))
        for sada, kartica in ((dan(20) + P.DANA * D, 2), (dan(21) + P.DANA * D, 1), (dan(21) + 360 * D, 1)):         # after a month it says nothing of the open bets
            r, h = self.red(now=sada)
            self.assertEqual((r, len(self.prve(h))), ("", kartica))
        self.assertIn("Bilo je to 3. prosinca, u trgovanju", rijeci(h))                                                      # a year later: still its date

    def natpisi(self, h):
        return [json.loads(unescape(x)) for x in re.findall(r"data-t='([^']*)'", h)]

    def test_every_bar_has_its_numbers(self):
        h = self.red()[1]
        sati, koraci = self.natpisi(h)
        self.assertEqual((len(sati), len(koraci)), (72, 30))
        self.assertEqual([sati[0][:20], sati[9], sati[71][:20]], ["3.\u00a012. od 0 do 1 h: ", "3.\u00a012. od 9 do 10 h: propalo gotovo ništa, cijena −0,2\u00a0%.", "5.\u00a012. od 23 do 24 h"])      # the days of the axis
        self.assertEqual([koraci[14], koraci[15]], ["Od 0 do 1\u00a0% niže: 3,9\u00a0mil.\u00a0$, 270 računa.", "Od 0 do 1\u00a0% više: 0,8\u00a0mil.\u00a0$, 222 računa."])
        for i, x in zip(re.findall(r"data-i=(\d+)", h), (sati, koraci)):
            self.assertIn(f"<p class=zns-t aria-live=polite>{x[int(i)]}</p>", h)                          # what stands there without the script
        en = self.natpisi(self.red("en")[1])[0]
        self.assertTrue(en[0].startswith("Dec\u00a03, 00:00 to 01:00 UTC") and en[71].startswith("Dec\u00a05, 23:00 to 24:00 UTC"))

    def test_the_pictures_draw_the_numbers(self):
        """Both pictures read back: the height of a bar is its amount and its colour its side, a higher price stands higher, the marks 1 and 2 are on their hours, and the
        legend calls every colour by its name."""
        for k, boja in (("rast", "--ms-long"), ("pad", "--ms-short")):
            for gdje in (f".zns svg .{k}{{fill:", f".zns-l i.{k}{{background:"):
                self.assertIn(f"{gdje}var({boja})}}", S.CSS)
        for lang, ispred, imena in (("hr", H, ["oklade na rast", "oklade na pad"]), ("en", 0, ["bets on a rise", "bets on a fall"])):
            h = self.red(lang)[1]
            self.assertEqual(re.findall(r"<i class=(\w+) aria-hidden=true></i>([^<]+)</span>", h), [*zip(("rast", "pad"), imena)] * 2)
            a, b = re.findall(r"(?s)<div class=zns-g .*?<p class=zns-t", h)
            # how much failed, hour by hour
            sati = P.prozor(self.v, ispred)["sati"]
            naj, dno = max(r["rast"] + r["pad"] for r in sati), S.GORE + S.CIJENA + S.IZMEDU + S.STUPCI
            stupci = {k: {round(float(x) - .12): (float(y), float(v)) for x, y, v in re.findall(r"M([\d.]+) ([\d.]+)h\.76v-([\d.]+)h-\.76z", re.search(rf"<path class={k} d='([^']*)'", a)[1])} for k in ("rast", "pad")}
            for i, r in enumerate(sati):
                stoji = dno                                                            # where the next part of the bar begins
                for k in ("rast", "pad"):
                    visina = r[k] / naj * S.STUPCI
                    self.assertEqual(i in stupci[k], visina >= .5, (i, k))
                    if visina >= .5:
                        y, v = stupci[k][i]
                        self.assertAlmostEqual(y, stoji, delta=.11)
                        self.assertAlmostEqual(v, max(visina, 1), delta=.06)
                        stoji = y - v - 1
            # the price above it
            crta = [float(y) for y in re.search(r"class=cr d='M([^']*)'", a)[1].split()[1::2]]
            po_cijeni = [y for _px, y in sorted(((r["px"], -y) for r, y in zip(sati, crta)))]
            self.assertEqual((len(crta), po_cijeni), (72, sorted(po_cijeni)))
            self.assertGreater(crta[0], S.GORE)
            self.assertGreater(max(crta) - min(crta), S.CIJENA - 9)
            sat = lambda t: 100 * ([r["sat"] for r in sati].index(t) + .5) / 72   # noqa: E731
            self.assertEqual(re.findall(r"<circle cx='([\d.]+)%'[^>]*/><text class=br x='([\d.]+)%'[^>]*>(\d)</text>", a),
                             [(f"{sat(t):.2f}", f"{sat(t):.2f}", str(n)) for n, t in enumerate((dan(3, 9), dan(5, 12)), 1)])
            self.assertIn(f"<rect class=zns-m x='{sat(dan(3, 9)) - 50 / 72:.2f}%'", a)            # the highest bar is the one chosen
            self.assertEqual([(x, t[:2]) for x, t in re.findall(r"<text class=da x='([\d.]+)%' y=\d+\.0 dx=4 [^>]*>([^<]*)<", a)], [("0.00", "3."), ("33.33", "4."), ("66.67", "5.")] if lang == "hr" else [("0.00", "De"), ("33.33", "De"), ("66.67", "De")])
            # where the open ones would fail
            koraci, dno = {k["korak"]: k["rast"] + k["pad"] for k in self.v["slika"]["koraci"]}, S.GORE + S.PUCA
            stupci = re.findall(r"<svg x='([\d.]+)%' y=([\d.]+) width='2\.67%' height=([\d.]+)><rect class=(\w+) ", b)
            self.assertEqual([(round(float(x) * .3 - .1) - P.KORAKA, k) for x, _y, _v, k in stupci], [(k, "rast" if k < 0 else "pad") for k in range(-15, 15)])
            for k, (_x, y, v, _k) in zip(range(-15, 15), stupci):
                self.assertAlmostEqual(float(v), max(koraci[k] / max(koraci.values()) * (S.PUCA - 16), 1.5), delta=.06)
                self.assertAlmostEqual(float(y) + float(v), dno, delta=.11)

    def test_a_quiet_month_says_so(self):
        v = {**P.slozi([dict(r, rast=r["rast"] / 5, pad=r["pad"] / 5) for r in self.v["sati"]]), "slika": None}
        r, h = self.red(v=v)
        self.assertEqual((r, self.prve(h)), ("", ["Ni u satu s najviše propalih oklada nije ih propalo mnogo."]))
        self.assertIn("3. 12. od 10 do 11 h: propalo 52 mil. $, 3 od 100 dolara trgovanja, cijena −5,1 %.", rijeci(h))
        self.assertNotIn("Dva jednaka pada", h)
        for u, drugi, hr in ((.3, 1, "Ni u satu s najviše"), (4.9, 4.9, "Ni u satu s najviše"), (5, 0, "svaki 20.\u00a0dolar"), (33, 0, "svaki 3.\u00a0dolar"), (2, 5, "svaki 50.\u00a0dolar")):
            self.assertIn(hr, S._naj("hr", [{"udio": u}, {"udio": drugi}, {"udio": None}], {"udio": u}))          # "few" only when no hour of the month was a large one
        for o, hr in ((.2, "manje od pola dolara od 100."), (.49, "manje od pola dolara"), (.51, "manje od 1 dolara od 100."), (.99, "manje od 1 dolara"), (1.2, "oko 1 od 100 dolara."), (4.6, "oko 5 od 100 dolara.")):
            self.assertIn("U običnom satu na propale oklade otpada " + hr, self.red(v={**self.v, "obican": o})[1])
        prazno = dict(self.v["slika"], koraci=[k for k in self.v["slika"]["koraci"] if k["korak"] != 3])
        self.assertIn("Od 3 do 4\u00a0% više: gotovo ništa, 0 računa.", self.natpisi(S._graf_pucanja("hr", prazno))[0])
        self.assertIn("gotovo bez propalih oklada", S._dva_pada("hr", [dict(sat=dan(3), pomak=-.05, udio=.2), dict(sat=dan(4), pomak=-.05, udio=9)]))
        nula = {**P.slozi([dict(r, rast=0, pad=0) for r in self.v["sati"]]), "slika": self.v["slika"]}
        self.assertEqual(self.red(v=nula)[1].count("<section class=zns>"), 1)                             # not one closing: only the open bets
        self.assertEqual((S.redak("hr", {}), S.redak("hr", {**nula, "slika": None})), (("", ""), ("", "")))

    def test_an_amount_too_small_to_round_is_not_a_zero(self):
        d = self.v["dani"][-1]
        for pad, hr, en in ((49000, "manje od 0,1 mil. $", "less than $0.1M"), (0, "manje od 0,1 mil. $", "less than $0.1M"), (51000, "0,1 mil. $", "$0.1M")):
            v = {**self.v, "dani": [*self.v["dani"][:-1], {**d, "pad": pad}], "slika": {**self.v["slika"], "koraci": [{**k, "pad": pad if k["korak"] == 2 else 0} for k in self.v["slika"]["koraci"]]}}
            r, h = self.red(v=v)
            self.assertIn(f"i {hr} oklada na pad Bitcoina.", rijeci(h))
            self.assertIn(f"propale bi oklade na pad vrijedne {hr}.", r)
            self.assertIn(f"poraste 5 % {hr}", rijeci(h))
            r, h = self.red("en", v=v)
            self.assertIn(f"and {en} of bets on a fall of Bitcoin failed", rijeci(h))
            self.assertIn(f"bets on a fall worth {en} would fail.", r)

    def test_without_a_price_the_first_card_waits(self):
        """The past comes without one (silom/pocetak.json.gz); until the exchange has answered, only the picture of the open bets stands there."""
        v = {**P.slozi([dict(r, px=None) for r in self.v["sati"]]), "slika": self.v["slika"]}
        r, h = self.red(v=v)
        self.assertEqual((self.prve(h), r.startswith("Padne li Bitcoin")), ([r], True))
        rupa = P.slozi([dict(r, px=None if dan(4) <= r["sat"] < dan(4, 6) else r["px"]) for r in self.v["sati"]])
        self.assertEqual(len(self.prve(self.red(v={**rupa, "slika": None})[1])), 1)                # some hours without one: the line goes over them

    def test_the_card_speaks_of_the_three_days_on_the_reader_s_clock(self):
        sati = [dict(r, rast=0, pad=0) for r in self.v["sati"] if dan(10, -1) <= r["sat"] < dan(13)]
        sati[0]["rast"] = sati[0]["promet"] / 5                              # 23 h UTC on the 9th: the first hour of the 10th in Zagreb, outside the three days in English
        sati[1]["rast"] = sati[1]["promet"] / 50
        for lang, x, kada in (("hr", "U jednom satu svaki 5. dolar", "Bilo je to 10. prosinca"), ("en", "In a single hour one dollar in 50 was", "That was on December 10")):
            h = self.red(lang, v={**P.slozi(sati), "prvi": dan(10) // D, "slika": None})[1]
            self.assertIn(x, self.prve(h)[0])
            self.assertIn(kada, rijeci(h))

    def test_the_home_page_speaks_only_after_a_large_hour(self):
        self.assertIn("svaki 12.\u00a0dolar", S.danas("hr", self.v, "2026-12-20"))
        self.assertEqual(S.danas("hr", {**self.v, "sati": [dict(r, udio=4.9) for r in self.v["sati"]]}, "2026-12-20"), "")
        self.assertEqual(S.danas("hr", self.v, "2026-12-03").replace("\u00a0", " "),
                         "Jučer je na jednoj velikoj burzi propalo <b>491 mil. $</b> oklada na rast i <b>89 mil. $</b> oklada na pad Bitcoina. Običan dan je oko 60 mil. $. U jednom satu svaki "
                         "7. dolar trgovanja bio je propala oklada, a u običnom manje od pola dolara od 100.")
        self.assertIn("A usual day has about $60M. In a single hour one dollar in 7 of all trading was a failed bet, in a usual hour less than half a dollar of 100.", S.danas("en", self.v, "2026-12-03"))
        self.assertEqual([S.danas("hr", v, dan) for v, dan in ((self.v, "2026-12-21"), (self.v, "2026-11-30"), ({}, "2026-12-03"))], [""] * 3)       # not stored yet, a quiet day, off


    def test_a_day_with_less_than_usual_is_no_news(self):
        """29.12.: 12, 13 and 19 December had a large hour each, and fewer failed bets than a usual day (60 M$)."""
        sat = {d: max(r["udio"] for r in self.v["sati"] if P.dan_od(r["sat"]) == d) for d in ("2026-12-12", "2026-12-13", "2026-12-19", "2026-12-20")}
        self.assertGreater(min(sat.values()), P.VELIK_SAT)
        self.assertEqual([d for d in sat if S.danas("hr", self.v, d)], ["2026-12-20"])                    # 61 M$
        ima = [x["dan"] for x in self.v["dani"] if S.danas("hr", self.v, x["dan"])]
        self.assertEqual((len(ima), [x["dan"] for x in self.v["dani"] if x["dan"] in ima and x["rast"] + x["pad"] < self.v["obican_dan"]]), (11, []))      # of thirty; it was twenty

    def test_one_hour_for_the_card_and_the_first_screen(self):
        """29.12.: of the worst hour there were two, one by dollars and one by its part of the trading. Now it is the one with the most dollars in both places, and no sentence
        about a part calls it the worst."""
        for lang in ("hr", "en"):
            self.assertNotRegex(" ".join(x if isinstance(x, str) else " ".join(x) for x in S.TX[lang].values()), r"(?i)\bnajgor|\bworst\b")
        # a night hour with little trading has the higher part, 40 of 100, with fewer dollars: 14 December as a made-up extreme
        sati = [dict(r, rast=4e6, pad=0, promet=1e7) if r["sat"] == dan(4, 3) else dict(r) for r in self.v["sati"]]
        v = {**P.slozi(sati), "slika": None}
        for lang, broj in (("hr", r"svaki (\d+)\."), ("en", r"one dollar in (\d+)")):
            self.assertEqual(re.findall(broj, self.red(lang, v=v)[1].partition("</h3>")[0].replace("\u00a0", " ")), ["7"])
            self.assertEqual(re.findall(broj, S.danas(lang, v, "2026-12-04")), ["8"])                     # 213 of the 635 M$ of that day, not the 4 M$ at night
        # every day of the past as yesterday, with the thirty days behind it: whatever the first screen tells is never larger than what the card shows
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            svi = [dict(r) for r in con.execute("SELECT * FROM sila_h WHERE coin='BTC' AND promet IS NOT NULL ORDER BY sat")]
        con.close()
        usd, govori, isti = lambda r: r["rast"] + r["pad"], 0, 0   # noqa: E731
        for d in range(dan(20) // D - 150, dan(21) // D, 3):
            v = {**P.slozi([dict(r) for r in svi if d - P.DANA < r["sat"] // D <= d]), "slika": None}
            w, jucer = S._tri_dana("hr", v), [r for r in v["sati"] if r["sat"] // D == d]
            naslov = S._naj("hr", v["sati"], w["vrh"])
            self.assertEqual(naslov, S.TX["hr"]["svaki"].format(n=round(w["vrh"]["promet"] / usd(w["vrh"]))))
            self.assertEqual(usd(w["vrh"]), max(usd(r) for r in w["sati"]))                                # "the highest bar is that hour"
            x = S.danas("hr", v, P.dan_od(d * D))
            if x:
                r = max(jucer, key=usd)
                govori += 1
                self.assertIn(f"svaki {round(r['promet'] / usd(r))}.\u00a0dolar", x)
                if r in w["sati"] and usd(r) == usd(w["vrh"]):
                    isti += 1
                    self.assertEqual(re.findall(r"svaki (\d+)", x), re.findall(r"svaki (\d+)", naslov))
        self.assertGreater(govori, 8)
        self.assertGreater(isti, 0)


class Redak(Strana):
    """The row in the app, with the two charts of posts on X under the cards."""

    def setUp(self):
        super().setUp()
        self.x = objave_x(LP.cinjenice(path="/nema"), MIR, LP.citano([]))                 # what the accounts wrote in December
        self.M = {"now": NOW, "status": {}, "fng": [], "likvidacije": self.x}

    def makro(self):
        with mock.patch.object(S.time, "time", return_value=SADA):
            return trzisteapp.makro({"M": self.M, "hr": ({}, None), "en": ({}, None)})

    def test_off_not_one_byte_changes(self):
        sa = self.makro()
        self.iskljuci()
        with mock.patch.object(P.sqlite3, "connect", side_effect=AssertionError("opened")):
            bez = self.makro()
        self.assertNotRegex(bez, r"zns|(?i:hydromancer)|Padne li Bitcoin 5|If Bitcoin falls 5%")
        with mock.patch.object(S, "redak", return_value=("", "")), mock.patch.object(S, "potpis", return_value=""):
            self.assertEqual(bez, self.makro())
        for lang in ("hr", "en"):
            self.assertEqual(trzisteapp._likv(lang, {"likvidacije": self.x}, {}), (L.red(lang, self.x), L.html(lang, self.x)))
        self.assertGreater(len(sa), len(bez) + 40000)

    def test_measured_first_then_the_posts(self):
        """The posts as they are without us, and one line more (29.12.): their largest day is the 5th, in our own numbers the 5th is the smallest of the three."""
        html, kaze = self.makro(), {"hr": "Objave broje zadnja 24 sata, a ne dan od ponoći: najveći im dan može biti drugi nego gore.",
                                    "en": "Posts count the last 24 hours, not a day from midnight: their largest day can differ from the one above."}
        for lang, strana in zip(("hr", "en"), re.split(r'(?=<div class="ms ms-app-en")', html)):
            red = strana[strana.index("<details class=mk-z id=g-likv>"):]
            red = red[:red.index('id=g-lev')]
            objave = L.html(lang, self.x, nase=True).replace(" id=g-likv", "", 1)
            self.assertIn(objave, red)
            self.assertEqual(objave.replace(f"<p class=lq-2>{kaze[lang]}</p>", "", 1), L.html(lang, self.x).replace(" id=g-likv", "", 1))
            self.assertRegex(rijeci(objave), rf"(?:najviše ih je propalo 5\. prosinca|biggest day was December 5): [^:]*?\. .*{re.escape(kaze[lang])} (?:Zadnjih|Last) 30")        # right under the sentence that names it
            self.assertLess(red.index("<section class=zns>"), red.index(objave))
            self.assertEqual(rijeci(red[red.index("<small>"):red.index("</summary>")]).strip(), self.red(lang)[0])       # the row answers with what was measured, and only with that
            self.assertEqual(strana.count("id=g-likv"), 1)

    def test_today_s_largest_bets_stay_while_the_picture_is_old(self):
        """29.12.: one question, one answer, and the answer of today: a picture that is about its own day only does not push out the ladder that is read every hour. A fresh one
        answers for Bitcoin, of all accounts; the other two coins it does not know."""
        from tests.test_likvidacije_stranice_offline import hrpe
        from ui import makro_hrpe as R
        btc = hrpe()["coini"]["BTC"]
        for coini, cijena, kartica, gumbi in ((("BTC", "ETH", "SOL"), 40000.0, 1, ["BTC", "ETH", "SOL"]), (("BTC", "ETH", "SOL"), 46400.0, 2, ["ETH", "SOL"]), (("BTC",), 46400.0, 2, []),
                                              ((), 40000.0, 2, []), ((), 46400.0, 2, [])):
            self.M.update(btc={"price": cijena, "chg24": -.01}, hrpe={"ts": NOW - H, "coini": {c: btc for c in coini}})
            for lang, strana in zip(("hr", "en"), re.split(r'(?=<div class="ms ms-app-en")', self.makro())):
                red = strana[strana.index("<details class=mk-z id=g-likv>"):strana.index("id=g-lev")]
                kaze = (lang, coini, cijena)
                self.assertEqual((red.count("<section class=zns>"), re.findall(r"<button type=button data-c=(\w+)", red)), (kartica, gumbi), kaze)
                self.assertEqual(red.count(R.TX[lang]["h2"]), bool(gumbi), kaze)
                self.assertEqual({"hr": "Gdje bi oklade propale 20.", "en": "Where bets would have failed on"}[lang] in red, cijena == 40000.0 and not coini, kaze)
                posta = red.index("Koliko je oklada propalo na cijelom" if lang == "hr" else "How many bets failed across")
                self.assertLess(red.index("<section class=zns>"), posta, kaze)
                if gumbi:                                                                                  # today's answer beside the card, in place of the old picture; what is only left over at the bottom
                    self.assertEqual(("<div class=zns-d>" in red, red.index("id=g-hrpe") < posta, red.count("id=g-hrpe")), (cijena == 40000.0,) * 2 + (1,), kaze)
                if gumbi:
                    self.assertEqual((re.findall(r"<div class=hrp-c data-c=(\w+)>", red), red.count("aria-pressed=true>")), (gumbi[:1], 1), kaze)                      # the first one that is left is open
                    self.assertIn(L.TX[lang]["sto_je"], red)                                               # what a failed bet is stands above it
        self.M["hrpe"] = {"ts": NOW - H, "coini": {c: btc for c in ("BTC", "ETH", "SOL")}}
        self.makro()
        self.assertEqual(sorted(self.M["hrpe"]["coini"]), ["BTC", "ETH", "SOL"])                           # the reading itself is not touched

    def test_the_closed_row_never_shows_old_numbers(self):
        """With the picture no longer about today the row keeps the line it has without this lane; the cards stay, with their dates."""
        ime = trzisteapp.T["hr"]["rows"]["likv"]
        for cijena, danas in ((46400.0, True), (45000.0, False), (40000.0, False)):
            self.M["btc"] = {"price": cijena, "chg24": -.01}
            t = rijeci(self.makro())
            objave = L.red("hr", L.podaci_za(self.M)).replace("\u00a0", " ")
            self.assertTrue(objave)
            self.assertIn(f"{ime} {'Padne li Bitcoin 5 %' if danas else objave}", t)
            self.assertEqual("Da je Bitcoin 20. prosinca pao 5 %" in t, not danas)

    def test_the_closed_row_never_names_another_largest_day(self):
        """29.12.: the posts say that most failed on 5 December, our own table that it was the 4th. Over our cards the row tells the newest figure of the posts; without them, and on
        the public page, their sentence is as it was. The levels, when there are some, come first in both."""
        bez = objave_x(LP.cinjenice(path="/nema"), {"BTC": [], "ETH": []}, LP.citano([]))                 # no price, so no levels
        ime, naj = trzisteapp.T["hr"]["rows"]["likv"], "Po objavama na X-u najviše ih je propalo 5. prosinca"
        for x, cijena, ima in ((bez, 40000.0, "Po objavama na X-u u 12 sati do danas u 8:31 propale su oklade vrijedne barem 200 milijuna dolara."), (bez, 46400.0, "Padne li Bitcoin 5 %"),
                               (self.x, 40000.0, "Računi na X-u pišu da bi na")):
            self.M.update(likvidacije=x, btc={"price": cijena, "chg24": -.01})
            t = rijeci(self.makro())
            self.assertIn(f"{ime} {ima}", t)
            self.assertEqual(t.count(naj), 1)                                                            # in the chart of the posts alone, with the reason under it
        with sqlite3.connect(self.db) as con:                                                            # before the first price our count waits: nothing there names another day
            con.execute("UPDATE sila_h SET px=NULL")
        con.close()
        self.M["likvidacije"] = bez
        t = rijeci(self.makro())
        self.assertIn(f"{ime} {naj}", t)
        self.assertIn("Da je Bitcoin 20. prosinca pao 5 %", t)
        self.assertNotIn(L.TX["hr"]["uz_nase"], t)
        self.iskljuci()
        self.M["likvidacije"] = bez
        self.assertIn(f"{ime} {naj}", rijeci(self.makro()))

    def test_the_licence_s_credit_stands_once_at_the_foot(self):
        for strana in re.split(r'(?=<div class="ms ms-app-en")', self.makro()):
            self.assertEqual(strana.count("Hydromancer"), 1)
            potpis = strana[strana.index("<p class=zns-c>"):]
            self.assertNotIn("<details", potpis[:potpis.index("</p>")] + potpis[potpis.index("</p>"):].partition("<style>")[0])         # after the last row
            for x in ('<a href="https://reservoir.hydromancer.xyz" rel="nofollow noopener" target=_blank>Hydromancer Reservoir</a>',             # the name and the link its licence page asks for
                      '<a href="https://creativecommons.org/licenses/by/4.0/" rel="nofollow noopener" target=_blank>CC BY 4.0</a>'):
                self.assertIn(x, potpis)
        self.assertEqual(S.potpis("hr", {}), "")

    def test_no_card_no_credit(self):
        """29.12.: before the first price of Bitcoin (or after a mistake) the ladder stands alone, and the credit would speak for the numbers of others."""
        from tests.test_likvidacije_stranice_offline import hrpe
        self.M.update(btc={"price": 40000.0, "chg24": -.01}, hrpe=hrpe())
        self.assertEqual(self.makro().count("Hydromancer"), 2)                                             # once in each language
        with mock.patch.object(S, "_graf_sati", side_effect=KeyError("x")), mock.patch("builtins.print"):
            slomljeno = self.makro()
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE sila_h SET px=NULL")
        con.close()
        for html in (slomljeno, self.makro()):
            self.assertEqual((html.count("<section class=zns>"), html.count("Hydromancer"), html.count("id=g-hrpe")), (0, 0, 2))
            self.assertLess(html.index("Koliko je oklada propalo na cijelom"), html.index("id=g-hrpe"))    # where it stands without us

    def test_a_mistake_here_leaves_the_posts_alone(self):
        with mock.patch.object(S, "_graf_sati", side_effect=KeyError("x")), mock.patch("builtins.print"):
            html = self.makro()
        self.assertIn(L.html("hr", self.x).replace(" id=g-likv", "", 1).partition("</h2>")[2], html)
        self.assertIn(L.red("hr", self.x).partition(".")[0], html)

    def test_the_public_page_knows_nothing_of_it(self):
        for lang in ("hr", "en"):
            self.assertNotRegex(makrosit.body_html(lang, self.M, {}, None), r"zns|(?i:hydromancer)|Padne li Bitcoin 5|If Bitcoin falls 5%")


if __name__ == "__main__":
    unittest.main()
