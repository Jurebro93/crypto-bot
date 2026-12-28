"""The pages of the 30 projects (projekti/zakljucak.py, ui/projektistr.py) and the ways to them. Offline."""
import copy
import gzip
import http.client
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402
from league import roles  # noqa: E402
from makrosit import collect  # noqa: E402
from prognoza import posao as FP  # noqa: E402
from projekti import kretanje as KR, podaci as P, serija as SER, zakljucak as ZK  # noqa: E402
from scripts import seed_prognoza as SG, seed_projekti as SJ  # noqa: E402
from ui import danstr, graf, html as H, i18n, makro_top30, makrosit, pagecache, projektistr as S, search, trzisteapp  # noqa: E402

D = 86400
NOW = 1798446600            # 28 December 2026, 09:30 in Zagreb
DAN = "2026-12-28"
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None
ZABRANA = re.compile(r"(?i)\b(?:(?<!se )kupi|prodaj|jeftin\w*|skupo?|isplati se|buy it|sell it|cheap|expensive|llama|defillama|coinpaprika|None|nan)\b|\{|\.\.")


def tekst(h):
    h = re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", h)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).replace("&#x27;", "'").replace("&amp;", "&").strip()


def kopije(body):
    """{lang: the copy a reader of that language gets}."""
    return {j: run_ui._dio(200, body.encode(), None, True, j)[1].decode() for j in ("hr", "en")}


def trz(ponuda, raste=False):
    return {"mc": 1e9, "px": 1.0, "u_optjecaju": 1e9, "ponuda": ponuda, "ponuda_raste": raste, "zakljucano": False, "dan": DAN, "ts": NOW, "staro": False}


def r(x, do=None, **kw):
    return {"hr": x, "en": x, "do": do, **kw}


class Pravilo(unittest.TestCase):
    def k(self, za=(), rizik=(), **kw):
        return {"zakljucak": {"za": list(za), "rizik": list(rizik)}, **kw}

    def rijeci(self, *a, **kw):
        return {s: [x["hr"] for x in v] for s, v in ZK.razlozi(*a, dan=DAN, **kw).items()}

    def test_every_row_of_the_rule(self):
        k = self.k([r("dobro")], [r("lose1"), r("lose2")])
        for p, za, riz in ((.95, 2, "lose1"), (.70, 1, "lose1"), (.55, 1, "lose1"), (.50, 1, "oko polovice"), (.44, 1, "više od polovice"), (None, 1, "lose1")):
            x = self.rijeci(k, trz(p))
            self.assertEqual(len(x["za"]), za, p)
            self.assertTrue(x["rizik"][0].startswith(riz), (p, x))
            self.assertEqual(len(x["rizik"]), 2)
        self.assertEqual(self.rijeci(k, trz(.95, raste=True))["za"], ["dobro"])
        self.assertEqual(self.rijeci(dict(k, nastaju=True), trz(.95))["za"], ["dobro"])
        self.assertEqual(self.rijeci(dict(k, zakljucano=True), trz(.3))["rizik"], ["lose1", "lose2"])
        self.assertEqual(self.rijeci(k), {"za": ["dobro"], "rizik": ["lose1", "lose2"]})

    def test_one_company_with_a_large_part(self):
        v = {"popis": [{"kolicina": 22.0}], "ukupno": 22.0, "udio": .22}
        self.assertIn("oko 22\u00a0% tokena", self.rijeci(self.k(rizik=[r("lose")]), None, v=v)["rizik"][0])
        self.assertEqual(self.rijeci(self.k(rizik=[r("lose")]), None, v=dict(v, udio=None))["rizik"], ["lose"])
        self.assertEqual(self.rijeci(self.k(rizik=[r("lose")]), None, v=dict(v, ukupno=50.0))["rizik"], ["lose"])

    def test_a_joined_part_stands_alone_and_a_substitute_waits(self):
        self.assertEqual(self.rijeci(self.k(rizik=[r("jedno, a drugo"), r("trece")]))["rizik"], ["jedno, a drugo"])
        self.assertEqual(self.rijeci(self.k(rizik=[r("prvo"), r("jedno, a drugo"), r("trece")]))["rizik"], ["prvo", "trece"])
        k = self.k(rizik=[r("prvo", "2026-12-28"), r("zamjena", zamjena=True)])
        self.assertEqual(self.rijeci(k)["rizik"], ["prvo"])
        self.assertEqual([x["hr"] for x in ZK.razlozi(k, dan="2026-12-29")["rizik"]], ["zamjena"])

    def test_the_good_side_never_without_a_risk(self):
        z = ZK.zakljucak(self.k([r("dobro")]), trz(.95), dan=DAN)
        self.assertEqual((z["razina"], z["hr"], z["en"]), ("premalo", [("", ZK.PREMALO["hr"])], [("", ZK.PREMALO["en"])]))
        self.assertEqual([a for a, _b in ZK.zakljucak(self.k(rizik=[r("x")]), dan=DAN)["en"]], ["Risk:"])


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, d, True)
        self.db, self.mdb, self.fdb = (os.path.join(d, x) for x in ("projekti.db", "makro_sit.db", "prognoza.db"))
        for p in (mock.patch.dict(os.environ, {"PROJEKTI_DB": self.db, "PROGNOZA_DB": self.fdb}), mock.patch.object(collect, "DB", self.mdb)):
            p.start()
            self.addCleanup(p.stop)

    def seed(self, cijene=True, **kw):
        SJ.seed(self.db, NOW, **kw)
        SJ.kitovi(self.mdb, NOW)
        if cijene:
            SJ.serija(self.db, NOW)

    def tekst(self, id, j="hr", now=NOW):
        """What a reader sees on a project's page."""
        return tekst(run_ui._no_admin(200, kopije(S.stranica(id, now)[1])[j].encode(), None)[1].decode()).replace(S.N, " ")

    def blok(self, id, naziv, j="hr", now=NOW):
        """One block of the page as HTML."""
        return re.search(rf'(?s)<section[^>]*>(?:<details><summary>)?<h2 data-sec="">{re.escape(S.TX[j]["h"][naziv])}</h2>.*?</section>', kopije(S.stranica(id, now)[1])[j])


class Zakljucci(Base):
    def test_all_thirty(self):
        self.seed(cijene=False)
        t = P.trziste(NOW)
        for k in P.kartoni():
            z = ZK.zakljucak(k, t[k["id"]], P.tvrtke(k["id"], NOW), DAN)
            self.assertEqual((z["razina"], len(z["hr"]), len(z["en"])), ("ima", 2, 2), k["id"])
            for j in ("hr", "en"):
                self.assertNotRegex(ZK.tekst(z, j), ZABRANA)
                self.assertLess(len(ZK.tekst(z, j)), 340, k["id"])
        k = P.karton("hype")
        self.assertEqual(ZK.tekst(ZK.zakljucak(k, t["hype"], P.tvrtke("hype", NOW), DAN), "hr"),
                         "Govori za njega: dijelom naknada automatski se kupuje token i trajno uništava. Rizik: više od polovice tokena još nije na "
                         "tržištu, a odbor američkog Kongresa ispituje kako burza provjerava korisnike.")
        self.assertEqual(ZK.tekst(ZK.zakljucak(P.karton("ena"), t["ena"], P.tvrtke("ena", NOW), DAN), "en"),
                         "In its favor: its digital dollar USDe is worth about $4.8 billion in total, and almost all tokens are already on the market. "
                         "Risk: one listed company holds an amount equal to about 22% of the tokens on the market, and holders get nothing of the income so far.")

    def test_no_card_says_the_same_risk_twice(self):
        for i in ("bnb", "aave"):
            self.assertEqual(sum(bool(x.get("zamjena")) for x in P.karton(i)["zakljucak"]["rizik"]), 1)


class Stranice(Base):
    def sve(self):
        for k in P.kartoni():
            with mock.patch("builtins.print") as log:
                naslov, h = S.page(f"{S.PUT}/{k['id']}", {}, NOW)
            log.assert_not_called()                          # no block failed
            yield k, naslov, h

    def test_every_page_in_both_languages(self):
        self.seed()
        with mock.patch.object(S.prognozastr, "blok", lambda i, now, j: '<section><h2 data-sec="">Raspon</h2></section>'):       # its words have their own tests
            sve = list(self.sve())
        for k, naslov, h in sve:
            self.assertEqual(naslov, k["ime"])
            c = kopije(h)
            for j, x in c.items():
                t, tx = S.TX[j], tekst(re.sub(r'(?s)<section class="adm.*?</section>', "", x))
                self.assertNotRegex(tx, ZABRANA)
                self.assertNotIn("ms-app-" + ("en" if j == "hr" else "hr") + '"', x)
                self.assertEqual(x.count("<details"), x.count("</details>"))
                naslovi = re.findall(r'<h2 data-sec="">([^<]*)</h2>', x.split('<section class="adm')[0])
                red = [t["h"][b] for b in ("cijena", "dolazi", "zar", "vl", "novi", "drzi", "hak", "sud", "rizici", "ulog", "slicni")]
                red[1:1] = [danstr.TX[j]["naslov"], "Raspon"]
                self.assertEqual(naslovi, [b for b in red if b != t["h"]["ulog"] or k["ulaganja"]], k["id"])      # one order on every page
                self.assertIn(t["h"]["iza"], tx)
                self.assertLess(x.index(S.esc(k["sto_radi"][j]).replace(" %", S.N + "%")[:60]), x.index("<div class=zak>"))   # what it is comes before everything about it
                self.assertLess(tx.index(ZK.NATPIS[j][1]), tx.index(t["h"]["cijena"]))
                jedan = re.findall(r'<section class=zr><details><summary><h2 data-sec="">(.*?)</h2><span>(.*?)</span></summary>', x)       # three sections are one line
                self.assertEqual([a for a, _b in jedan], [t["h"][b] for b in ("drzi", "sud", "ulog") if b != "ulog" or k["ulaganja"]], k["id"])
                self.assertTrue(all(b for a, b in jedan if a != t["h"]["drzi"]), k["id"])
                self.assertNotRegex(x, r"\d [%$]|\d\. \d+\. \d{4}")                                              # no line breaks inside a number or a date
                self.assertEqual(x.count("Data by CoinGecko API"), 1)
                self.assertEqual(f"/token/{k['mint']}" in x, bool(k["karta"]), k["id"])
            ids = re.findall(r' id="?([\w-]+)', h.split("<style>")[0])       # only the chart has any, another one in each language
            self.assertEqual((len(ids), len(set(ids)), {i[:3] for i in ids}), (2, 2, {"gf-"}), k["id"])

    def test_it_reads_well_without_any_number(self):
        for k, _n, h in self.sve():
            tx = tekst(kopije(h)["hr"])
            self.assertNotIn("CoinGecko", tx.split("Provjera činjenica")[0])
            self.assertNotIn("Brojke od", tx)
            self.assertNotRegex(tx, "Tvrtke? s burze|tvrtku s burze|velikih računa")     # who holds it: only what a person looked up, the funds
            self.assertNotIn("Broj tokena na tržištu", tx)
            self.assertNotIn("<figure", h)
            self.assertNotIn("gfInit", h)                     # no chart, no script of a chart
            self.assertNotIn('data-sec="">Cijena</h2>', h)
            self.assertIn("Rizik:", tx)
            self.assertIn("Dolaze li novi tokeni", tx)
        self.assertEqual(S.popis(NOW)[0], "Projekti")

    def test_the_list(self):
        self.seed(cijene=False, bez=("uni",))
        for j, h in kopije(S.page(S.PUT, {}, NOW)[1]).items():
            datumi, svi = h.split(f'<h2 data-sec="">{S.TX[j]["svi_projekti"]}</h2>')
            red = re.findall(r'<a href="/projekti/(\w+)"><b>', svi)
            self.assertEqual((len(red), red[0], red[-1]), (30, "eth", "uni"))
            self.assertLess(tekst(h).index("Lighter" if j == "hr" else "Coming soon"), tekst(h).index("Ethereum"))
            self.assertIn(("Kod 7 od 30 projekata vlasnici tokena zasad ne dobivaju ništa od prihoda." if j == "hr" else
                           "At 7 of 30 projects token holders get nothing of the income so far."), tekst(h))
            self.assertNotRegex(tekst(h), ZABRANA)
            self.assertLess(tekst(svi).index(S.TX[j]["iznos"]), tekst(svi).index("Ethereum"))  # what the amounts are, before the first
        self.assertEqual({k["id"] for k in P.kartoni() if k["nacin"] in P.BEZ_DIJELA}, {"xrp", "zec", "xlm", "ena", "aave", "ondo", "ldo"})      # no running buyback: Lido is among them
        self.assertNotIn(S.TX["hr"]["iznos"], tekst(S.popis(NOW + 30 * D)[1]))                  # no amounts, no word on them

    def test_every_way_has_its_words(self):
        for j in ("hr", "en"):
            self.assertEqual((set(S.TX[j]["nacin"]), set(S.TX[j]["kratko"])), (set(P.NACINI),) * 2)
        for i in ("hbar", "ada"):                                           # nothing is locked there
            for j, los in (("hr", "zaključ"), ("en", "lock")):
                n = P.karton(i)["nacin"]
                self.assertNotIn(los, S.TX[j]["nacin"][n] + S.TX[j]["kratko"][n])
                self.assertIn(S.TX[j]["nacin"][n], tekst(kopije(S.stranica(i, NOW)[1])[j]))

    def test_the_day_of_an_event(self):
        for d, tocno, hr, en in (("2027-01-18", True, "18.1.2027.", "18 Jan 2027"), ("2027-01-18", False, "oko 18.1.2027.", "about 18 Jan 2027"),
                                 ("2027-01", True, "siječanj 2027.", "January 2027"), ("2027-05", False, "svibanj 2027.", "May 2027")):       # a month says by itself that it is no day
            self.assertEqual([S.kada({"datum": d, "tocno": tocno}, j) for j in ("hr", "en")], [hr, en])

    def test_the_admin_sees_when_the_funds_are_due(self):
        h = tekst(kopije(S.popis(NOW)[1])["hr"])
        i = [h.index(x) for x in ("Lighter 31.12.2026.", "Aave 20.1.2027.", "Ethereum 27.1.2027.", "Fondovi na burzama (svi projekti) 28.1.2027.", "Jupiter 31.1.2027.")]
        self.assertEqual(i, sorted(i))                                      # among the cards, by the day of the check
        self.assertNotIn("Fondovi na burzama", tekst(run_ui._no_admin(200, S.popis(NOW)[1].encode(), None)[1].decode()))

    def test_the_dates_of_all_projects(self):
        self.seed(cijene=False)
        for j, h in kopije(S.page(S.PUT, {}, NOW)[1]).items():
            t = S.TX[j]
            d = re.search(r"(?s)<section id=datumi>.*?</section>", h).group(0).replace(S.N, " ")
            otvoreno, ostalo = d.split("<details>")
            red = lambda x: re.findall(r'<a href="/projekti/(\w+)"><b>.*?</b><span>(.*?)</span><small>(.*?)</small>', x)     # noqa: E731
            mc = P.trziste(NOW)
            kal = [(k["id"], S.kada(e, j), S.esc(e["kratko"][j])) for k, e in sorted(P.kalendar(DAN), key=lambda x: (P._red(x[1]), -mc[x[0]["id"]]["mc"]))]      # of one day the most valuable first
            self.assertEqual((red(otvoreno), red(ostalo)), (kal[:3], kal[3:]))
            self.assertEqual([x[0] for x in kal[:6]], ["lit", "bnb", "hbar", "xrp", "uni", "ldo"])
            self.assertEqual(kal[0][1], "oko 30.12.2026." if j == "hr" else "about 30 Dec 2026")          # nobody has set it for sure, and the list says so too
            self.assertIn(f"<summary>{t['svi_datumi'].format(n=len(kal))}</summary>", ostalo)
            self.assertEqual(re.findall("<h3>(.*?)</h3>", ostalo)[:2], [S._mjesec(m, j, S.MJ_IME) for m in ("2027-01", "2027-02")])      # month by month
            self.assertEqual(h.count("id=datumi"), 1)
        self.assertNotIn("/projekti/lit\"><b>Lighter <small>LIT</small></b><span>oko 30.12.2026.", S.popis(NOW + 3 * D)[1])        # it has passed
        self.assertNotIn("id=datumi", S.popis(NOW + 400 * D)[1])
        self.assertIn("Svi projekti", S.popis(NOW + 400 * D)[1])

    def test_a_hack_links_every_source_it_uses(self):
        h = kopije(S.stranica("bnb", NOW)[1])["hr"]
        for x in ("aa.com.tr", "finwire.io", "cointelegraph.com"):
            self.assertRegex(h, rf'<a href="https://{re.escape(x)}[^"]*" target=_blank rel="noopener nofollow">')

    def test_lido_promises_no_buyback(self):
        for j, h in kopije(S.stranica("ldo", NOW)[1]).items():
            self.assertIn(S.TX[j]["nacin"]["kupovao"], tekst(h))
            self.assertNotIn(S.TX[j]["nacin"]["otkup_drzi"], tekst(h))

    def test_who_holds_it(self):
        self.seed()
        t = {i: tekst(kopije(S.stranica(i, NOW)[1])["hr"]) for i in ("hype", "ena", "near", "uni", "sol")}
        self.assertIn("Tvrtke s burze (4) drže oko 32,6 mil. HYPE (2,3 mlrd. $). Najviše ima Hyperliquid Strategies.", t["hype"].replace("\u00a0", " "))
        self.assertIn("Jedna tvrtka s burze, StablecoinX, drži", t["ena"])
        self.assertIn("Ne znamo za tvrtku s burze koja ga drži.", t["near"])
        self.assertNotRegex(t["uni"], "Tvrtke? s burze|tvrtku s burze")      # the source does not follow it: we say nothing
        self.assertIn("Od 110 velikih računa", t["sol"])
        self.assertNotRegex(" ".join(t.values()), r"0x[0-9a-fA-F]{8}")

    def test_hacks_are_told_apart(self):
        t = S.TX["hr"]
        ocekivano = {"aave": "Da, jednom: 2024. godine. Greška samog projekta jednom je oštetila korisnike (2026.). Bilo je i slučajeva oko njega.",
                     "ray": "Da, dvaput: 2022. i 2026. godine.", "render": "Do prosinca 2026. nismo našli nijedan slučaj.",
                     "link": "Provalu u sam projekt nismo našli. Bilo je i slučajeva oko njega.",
                     "sky": "Provalu u sam projekt nismo našli. Greška samog projekta jednom je oštetila korisnike (2020.).",
                     "hype": "Provalu u sam projekt nismo našli. Bilo je i slučajeva oko njega."}
        for i, x in ocekivano.items():
            self.assertEqual(S.hak_recenica(P.karton(i), t, "hr"), x)

    def test_a_text_that_ran_out_is_gone_the_computed_one_stays(self):
        SJ.seed(self.db, NOW + 800 * D)
        h = tekst(kopije(S.stranica("hype", NOW + 800 * D)[1])["hr"]).split("Provjera činjenica")
        self.assertNotIn("Od čega zarađuje", h[0])
        self.assertIn("Stanje 28.12.2026.: novcem od naknada kupuje se token i trajno se uništava.", h[0].replace(S.N, " "))      # of the day we last looked, not of today
        self.assertNotIn("Kongresa ispituje", h[0])
        self.assertIn("Isteklo: zaraduje", h[1])

    def test_what_holders_get_is_said_of_its_day(self):
        """PUMP's promise ends on 27 April 2027 and nobody has said what comes after: neither its page nor a list may go on telling it as a fact."""
        for dan, j, nacin, kratko in ((NOW, "hr", "Novcem od naknada kupuje se token i trajno se uništava.", True), (NOW + 200 * D, "hr", "Stanje 28.12.2026.: novcem od naknada", False),
                                      (NOW + 200 * D, "en", "As of 28 Dec 2026: ", False)):
            self.assertIn("Što dobivaju vlasnici tokena " + nacin if j == "hr" else "What token holders get " + nacin, self.tekst("pump", j, dan))
            red = re.search(r'<a href="/projekti/pump"><b>.*?</a>', kopije(S.popis(dan)[1])[j].split("<div class=pj-h>")[1]).group(0)
            self.assertEqual(S.TX[j]["kratko"]["otkup_unistenje"] in red, kratko)

    def test_a_broken_block_leaves_the_rest(self):
        k = copy.deepcopy(P.karton("hype"))
        k["ulaganja"] = [{"nista": 1}]
        with mock.patch.object(P, "karton", return_value=k), mock.patch("builtins.print") as log:
            h = S.stranica("hype", NOW)[1]
        self.assertTrue(log.called)
        self.assertIn("Je li bio hakiran", h)
        self.seed()
        with mock.patch.object(KR, "rast_tokena", side_effect=ValueError), mock.patch("builtins.print"):
            self.assertIsNone(self.blok("hype", "cijena"))
            self.assertIsNotNone(self.blok("hype", "drzi"))

    def test_numbers_and_days(self):
        for v, hr, en in ((1.7e9, "1,7 mlrd. $", "$1.7 billion"), (85.2e6, "85,2 mil. $", "$85.2 million"), (193e9, "193 mlrd. $", "$193 billion"),
                          (95000, "95 tisuća $", "$95,000"), (3800, "3.800 $", "$3,800"), (999.9e6, "1 mlrd. $", "$1 billion")):
            self.assertEqual((S.iznos(v, "hr").replace("\u00a0", " "), S.iznos(v, "en")), (hr, en))
        self.assertEqual([S.datum(x, j) for x in ("2026-11-02", "2026-11", "2026") for j in ("hr", "en")],
                         ["2.11.2026.", "2 Nov 2026", "11.2026.", "Nov 2026", "2026.", "2026"])
        self.assertEqual([S._znak(x, "hr").replace(S.N, " ") for x in (.0891, -.2, .0004, 0)] + [S._znak(-.2, "en")], ["+8,9 %", "−20 %", "+0,1 %", "0 %", "−20%"])

    def test_nothing_goes_to_the_translator(self):
        self.seed()
        tok = i18n.LANG.set("en")
        try:
            with mock.patch.object(i18n, "_queue") as q:
                for p in (S.PUT, *(f"{S.PUT}/{k['id']}" for k in P.kartoni())):
                    naslov, h = S.page(p, {}, NOW)
                    i18n.translate(f"<html lang=hr><head><title>{naslov} · MemeSonar</title></head><body>{h}</body></html>")
            q.assert_not_called()
        finally:
            i18n.LANG.reset(tok)


def stoji(**kw):
    """What kretanje.kretanje gives, made up."""
    return {"dan": "2026-12-27", "px": 69.22, "staro": False, "od": "2024-12-28", "cijela": True, "p": {30: .09, 90: -.2, 365: 1.73}, "jace": 1, "ispod": .29, **kw}


class Cijena(Base):
    def test_where_the_price_stands(self):
        for s, hr, en in (
                (stoji(), "Cijena je 28.12. u 1 h bila 69,2 $: 9 % viša nego prije 30 dana i 173 % viša nego prije godinu dana. U zadnjih 90 dana prošla je bolje od Bitcoina, "
                          "a od najviše u zadnjih godinu dana niža je 29 %.",
                 "The price on 28 Dec at 1:00 in Zagreb was $69.2: 9% higher than 30 days ago and 173% higher than a year ago. Over the last 90 days it did better than Bitcoin, "
                 "but it is 29% below its highest of the last 12 months."),
                (stoji(px=1577.64, p={30: -.05, 90: -.41, 365: .78}, jace=0, ispod=.53),
                 "Cijena je 28.12. u 1 h bila 1.580 $: 5 % niža nego prije 30 dana, a 78 % viša nego prije godinu dana. U zadnjih 90 dana prošla je otprilike kao Bitcoin, "
                 "a od najviše u zadnjih godinu dana niža je 53 %.",
                 "The price on 28 Dec at 1:00 in Zagreb was $1,580: 5% lower than 30 days ago, but 78% higher than a year ago. Over the last 90 days it did about the same as Bitcoin, "
                 "and it is 53% below its highest of the last 12 months."),
                (stoji(px=.0033486, p={30: -.013, 90: None, 365: -.386}, jace=-1, ispod=.01),
                 "Cijena je 28.12. u 1 h bila 0,00335 $: gotovo ista kao prije 30 dana i 39 % niža nego prije godinu dana. U zadnjih 90 dana prošla je lošije od Bitcoina, "
                 "a blizu je najviše u zadnjih godinu dana.",
                 "The price on 28 Dec at 1:00 in Zagreb was $0.00335: almost the same as 30 days ago and 39% lower than a year ago. Over the last 90 days it did worse than Bitcoin, "
                 "but it is close to its highest of the last 12 months."),
                (stoji(jace=None), "Cijena je 28.12. u 1 h bila 69,2 $: 9 % viša nego prije 30 dana i 173 % viša nego prije godinu dana. Od najviše u zadnjih godinu dana niža je 29 %.",
                 "The price on 28 Dec at 1:00 in Zagreb was $69.2: 9% higher than 30 days ago and 173% higher than a year ago. It is 29% below its highest of the last 12 months."),
                (stoji(px=.404637, p={30: .037, 90: None, 365: None}, jace=None, cijela=False, od="2026-10-22", ispod=.48),
                 "Cijena je 28.12. u 1 h bila 0,405 $: 3,7 % viša nego prije 30 dana. Pratimo je od 22.10.2026., a od najviše otad niža je 48 %.",
                 "The price on 28 Dec at 1:00 in Zagreb was $0.405: 3.7% higher than 30 days ago. We have followed it since 22 Oct 2026, and it is 48% below its highest since then."),
                (stoji(p={30: None, 90: None, 365: None}, jace=1, cijela=False, od="2026-09-01", staro=True, dan="2026-12-22"),
                 "Cijena je 23.12. u 1 h bila 69,2 $. U zadnjih 90 dana prošla je bolje od Bitcoina. Pratimo je od 1.9.2026., a od najviše otad niža je 29 %.",
                 "The price on 23 Dec at 1:00 in Zagreb was $69.2. Over the last 90 days it did better than Bitcoin. We have followed it since 1 Sep 2026, and it is 29% below "
                 "its highest since then.")):
            self.assertEqual([" ".join(S._stoji(s, S.TX[j], j)).replace(S.N, " ") for j in ("hr", "en")], [hr, en])
        self.assertIn("a od najviše u zadnjih godinu dana niža je 4 %.", S._stoji(stoji(ispod=.04), S.TX["hr"], "hr")[-1].replace(S.N, " "))

    def test_the_chart_and_the_list_under_it_have_the_same_numbers(self):
        self.seed()
        for i, n in (("bnb", 6), ("aave", 3), ("ray", 1), ("sky", 0)):
            for j in ("hr", "en"):
                t, h = S.TX[j], self.blok(i, "cijena", j).group(0)
                graf_n, popis = re.findall(r'class="gf-ev"[^>]*>(\d+)<', h), re.findall(r"<li><b class=nr>(\d+)</b><div><b class=d>(.*?)</b>", h)
                self.assertEqual((sorted(graf_n), [a for a, _b in popis]), ([str(x + 1) for x in range(n)],) * 2, i)
                self.assertEqual([d for _n, d in popis], [S.datum(o[0], j) for o in P.oznake(P.karton(i), "2025-12-27", "2026-12-27")])
                self.assertEqual(f"<summary>{t['tada']} ({n})</summary>" in h, n > 3)              # a longer list is closed
                self.assertEqual(S.esc(t["brojevi"]) in h, n > 0)                                  # events, not causes
                self.assertEqual(h.count("<tr data-x="), 366)                                      # every day of the year, none merged
                self.assertIn(f"<summary>{t['brojke']}</summary>", h)
                self.assertIn(f'<p class="gf-note">{t["crta"]}</p>', h)
                self.assertNotIn("gf-cap", h)                                                      # the sentences above have said it
                self.assertLess(h.index("Bitcoin "), h.index("<thead"))                            # the comparison above the days
            self.assertRegex(h, r'<li>.*?target=_blank rel="noopener nofollow">' if n else "<figure")
        self.assertNotIn(" zbog ", self.tekst("bnb").split("Što dolazi")[0])
        # the chart shows the words the list gives, on the day of the event
        self.assertRegex(self.blok("bnb", "cijena").group(0).replace(S.N, " "), r"<th>29\. 10\. 2026\.<td>[^<]*<td>5 · S burze Binance ukradeno oko 6,3 milijarde \$")
        self.assertIn(graf.EVENTS_CSS, S.stranica("bnb", NOW)[1])

    def test_the_closed_numbers_of_the_chart(self):
        self.seed()
        for i in ("gram", "bnb", "sky"):
            for j in ("hr", "en"):
                h, k = self.blok(i, "cijena", j).group(0), KR.kretanje(SER.niz(i, NOW), SER.niz("btc", NOW), NOW)
                dio = h.split(f'<p class=m>{S.TX[j]["br"]["dani"]}</p>')[1].split("</ul>")[0]
                red = [(a, re.findall("<small class=m>(.*?)</small>", b), c) for a, b, c in re.findall(r"<li class=dv><span>([^<]*)(.*?)</span><span>([^<]*)</span></li>", dio)]
                px = {r[0]: r[1] for r in k["godina"]}
                zadnji = {d[:7]: d for d in px if d < "2026-12"}                                   # the last day of every month that is over; of this one the first row speaks
                dog = P.oznake(P.karton(i), "2025-12-27", "2026-12-27")
                self.assertEqual([x[0] for x in red], [S.datum(d, j) for d in sorted({*zadnji.values(), *(o[0] for o in dog)}, reverse=True)], i)
                self.assertEqual([x[2] for x in red][-1], S.cijena(px["2025-12-31"], j))
                self.assertEqual(sorted(y.split(" · ")[0] for x in red for y in x[1]), sorted(str(n + 1) for n in range(len(dog))))
                self.assertRegex(h, r'<div class="gf-tw nopage" hidden><table')                    # the rows of every day are only for the finger on the chart
                self.assertNotIn("gf-area", h)                                                     # no wash down to an axis that does not start at zero

    def test_the_numbers_of_the_page_agree(self):
        self.seed()
        for i in ("hype", "sol", "lit"):
            k, h = KR.kretanje(SER.niz(i, NOW), SER.niz("btc", NOW), NOW), self.blok(i, "cijena").group(0)
            red = re.findall(r"<tr data-x=[^>]*><th>(.*?)<td>([^<]*)", h)
            self.assertEqual((len(red), red[-1][1].replace(S.N, " ")), (len(k["godina"]), graf.fmt(k["px"], "cijena", "hr").replace(S.N, " ")))
            self.assertIn(S.cijena(k["vrh"][1], "hr"), h)
            self.assertIn(S._znak(k["p"][90], "hr"), h)

    def test_a_short_past_has_no_chart_and_an_old_one_no_block(self):
        self.seed()
        with sqlite3.connect(self.db) as c:
            c.execute("DELETE FROM serija WHERE id='aero' AND dan<'2026-11-01'")            # 57 days
            c.execute("DELETE FROM serija WHERE id='sky' AND dan>'2026-12-18'")
            c.execute("DELETE FROM serija WHERE id='ray' AND dan>'2026-12-22'")
        c.close()
        self.assertEqual(tekst(self.blok("aero", "cijena").group(0)).split("Pratimo")[1], " je tek od 1.11.2026., pa grafa još nema.")
        self.assertIn("We have followed it only since 1 Nov 2026, so there is no chart yet.", self.tekst("aero", "en"))
        self.assertNotIn("<figure", S.stranica("aero", NOW)[1])
        self.assertIsNone(self.blok("sky", "cijena"))
        self.assertIn("Brojke od 28.12.2026. Data by CoinGecko API", self.tekst("eth"))
        self.assertIn("Brojke od 22.12.2026. Data by CoinGecko API", self.tekst("ray"))     # the oldest number of the page
        with sqlite3.connect(self.db) as c:                                                 # a chart alone needs its day and its credit too
            for x in ("DELETE FROM cijene", "DELETE FROM tvrtke", "UPDATE serija SET mc=NULL"):
                c.execute(x)
        c.close()
        self.assertIn("Brojke od 28.12.2026. Data by CoinGecko API", self.tekst("eth"))
        self.assertIn("Cijena je 23.12. u 1 h bila ", self.tekst("ray"))

    def test_the_day_and_the_forecast_stand_between_the_price_and_the_dates(self):
        self.seed()
        blok = mock.Mock(side_effect=lambda i, now, j: f'<section><h2 data-sec="">Raspon {i} {j}</h2>{makrosit.cg_credit(j)}</section>')
        with mock.patch.object(S.prognozastr, "blok", blok):
            for j, h in kopije(S.stranica("hype", NOW)[1]).items():
                self.assertEqual(re.findall(r'data-sec="">([^<]*)', h)[:4], [S.TX[j]["h"]["cijena"], danstr.TX[j]["naslov"], f"Raspon hype {j}", S.TX[j]["h"]["dolazi"]])
                self.assertEqual(h.count("Data by CoinGecko API"), 1)
                self.assertIn("Data by CoinGecko API", h.split("<section class=veze>")[1].split("</section>")[0])         # at its place in the foot, as before
        self.assertEqual(blok.call_args_list, [mock.call("hype", NOW, "hr"), mock.call("hype", NOW, "en")])
        with mock.patch.object(S.prognozastr, "blok", side_effect=ValueError), mock.patch("builtins.print"):
            self.assertIn("Što dolazi", self.tekst("hype"))                                               # a failure takes only its own block

    def test_both_blocks_write_the_price_the_same_way(self):
        """28.12., when the forecast came to the page: "2,2 $" over the chart stood above "2,20 $" on the bar."""
        self.seed()
        with mock.patch.object(FP, "odluci", return_value=(1, 80.0)):
            SG.knjiga(self.fdb, NOW)
        for i, px in (("near", ("2,20 $", "$2.20")), ("lit", ("2,60 $", "$2.60")), ("eth", ("1.580 $", "$1,580"))):
            for j, x in zip(("hr", "en"), px):
                h, t = kopije(S.stranica(i, NOW)[1])[j].replace(S.N, " "), S.TX[j]
                kad = "28.12. u 1 h" if j == "hr" else "28 Dec at 1:00 in Zagreb"                  # and of the same moment, named the same way everywhere
                self.assertIn(t["cij"].format(p=x, d=kad) + ":", h, i)
                self.assertIn(f"{kad}: {x}</b>", h, i)
                self.assertIn(f"<span>{kad}</span><span>{x}</span>", h, i)
                self.assertNotRegex(tekst(h), r"\bdanas (je )?[\d.,]+ \$|Cijena je [\d.,]+ \$|Na kraju dana|The price is")
                self.assertEqual((h.count("Data by CoinGecko API"), h.count(".rp-b{"), h.index("<style>") > h.index("<section class=veze>")), (1, 1, True))      # one credit, the styles last


class Dolazi(Base):
    def test_three_open_the_rest_closed(self):
        for j in ("hr", "en"):
            h = self.blok("bnb", "dolazi", j).group(0)
            otvoreno, ostalo = h.split("<details>")
            self.assertEqual((otvoreno.count("<li>"), ostalo.count("<li>")), (3, 2))
            self.assertIn(S.TX[j]["ostali"].format(n=2), ostalo)
            self.assertIn(S.esc(P.dogadaji(P.karton("bnb"), DAN)[0][j]).replace(" %", S.N + "%"), otvoreno)
            self.assertRegex(otvoreno, r'<a href="https://thepaypers\.com[^"]*" target=_blank rel="noopener nofollow">The Paypers</a>')
            self.assertNotIn("<details>", self.blok("ena", "dolazi", j).group(0))
        self.assertNotIn("BNB Chain</a> <a", self.blok("bnb", "dolazi").group(0))                          # one publisher, one link

    def test_what_has_passed_and_what_may_move(self):
        self.assertIn("oko 30.12.2026. Istječe godina dana", self.tekst("lit"))
        self.assertIn("about 30 Dec 2026 The one-year lock", self.tekst("lit", "en"))
        self.assertIn("Što dolazi oko 28.1.2027. ", self.tekst("lit", now=NOW + 3 * D))
        self.assertIn("Što dolazi 18.1.2027. Otključava se", self.tekst("ondo"))
        self.assertIn("siječanj 2027. Krajem siječnja", self.tekst("ondo"))
        self.assertIn("veljača 2027. Početkom veljače", self.tekst("near"))                                # a month says by itself that it is no day
        self.assertNotIn("Otključana je oko 1,94", self.tekst("ondo").split("Što dolazi")[1])

    def test_no_date_is_said_only_as_far_as_we_looked(self):
        self.assertIn("Što dolazi Ne znamo ni za jedan važan datum do kraja lipnja 2027. Od čega zarađuje", self.tekst("ray"))
        self.assertIn("What is coming We know of no important date up to the end of June 2027. How it earns", self.tekst("ray", "en"))
        self.assertIsNone(self.blok("ray", "dolazi", now=NOW + 200 * D))

    def test_a_release_every_month_is_said_when_no_single_one_is_ahead(self):
        """From 7 January the page of HYPE would have said that we know of no date, above "paid on the 6th of the month"."""
        def dan(iso):
            return time.mktime(time.strptime(iso + " 12:00", "%Y-%m-%d %H:%M"))
        for i, prije, poslije in (("hype", "2026-12-28", "2027-01-07"), ("lit", "2026-12-28", "2027-02-01"), ("xrp", "2027-01-01", "2027-01-02"), ("ena", "2026-12-28", "2027-04-01"),
                                  ("link", None, "2027-04-01"), ("pump", "2027-01-14", "2027-01-15"), ("sol", "2027-01-11", "2027-01-12"), ("gram", "2026-12-28", "2027-04-06")):
            for j in ("hr", "en"):
                r = P.karton(i)["redovito"][j].replace(S.N, " ")
                self.assertIn(r, self.tekst(i, j, dan(poslije)), i)
                self.assertNotIn(S.TX[j]["nema_datuma"].split("{")[0], self.tekst(i, j, dan(poslije)), i)
                if prije:
                    self.assertNotIn(r, self.tekst(i, j, dan(prije)), i)                           # its next one stands there with its day


class Prosireno(Base):
    """What the older blocks say since 28.12.: the growth of the number of tokens, funds on an exchange, similar projects."""
    def test_new_tokens_in_a_year(self):
        self.seed()
        self.assertIn("U godinu dana broj tokena na tržištu porastao je za oko 7,6 % (novi, otključani ili pušteni iz pričuve).", self.tekst("sol"))
        self.assertIn("Over a year the number of tokens on the market grew by about 7.6% (new, unlocked or released from a reserve).", self.tekst("sol", "en"))
        self.assertIn("(otključani ili pušteni iz pričuve).", self.tekst("xlm"))      # no new ones can be made there, and the page says so
        self.assertNotIn("(novi, otključani", self.tekst("xrp"))
        for i in ("hype", "render", "pendle", "aero"):        # two sources disagree; more than its own schedule allows, twice; under a year
            self.assertNotIn("U godinu dana broj tokena", self.tekst(i), i)
        for x, hr in ((-.045, "smanjio se za oko 4,5 %."), (.003, "gotovo se nije promijenio.")):
            with mock.patch.object(KR, "rast_tokena", return_value=x):
                self.assertIn("U godinu dana broj tokena na tržištu " + hr, self.tekst("bnb"))

    def test_funds_on_an_exchange(self):
        u = "Na burzi ima fondova i sličnih proizvoda koji prate njegovu cijenu: "
        for i, n, x in (("hype", "8 fondova", u + "u SAD-u 3 (prvi od 12.5.2026.), u Frankfurtu 5 (prvi od 24.2.2026.)."), ("zec", "1 fond", u + "u SAD-u 1 (od 25.8.2026.), u Frankfurtu nijedan."),
                        ("ada", "5 fondova", u + "u SAD-u 1 koji drži samo ugovore na cijenu, u Frankfurtu 4 (prvi od 23.9.2021.)."),
                        ("link", "8 fondova", u + "u SAD-u 2 (prvi od 2.12.2025.) i 1 koji drži samo ugovore na cijenu, u Frankfurtu 5 (prvi od 6.4.2022.)."),
                        ("ray", "", "Na burzama u SAD-u i u Frankfurtu nema fonda ni sličnog proizvoda koji prati njegovu cijenu (stanje 28.12.2026.).")):
            self.assertIn(" ".join(filter(None, ("Tko ga drži", n, x))), self.tekst(i))
        self.assertIn("Tko ga drži 4 fonda Forbes je 2024. procijenio da osnivač drži oko 64 % BNB-a u opticaju. " + u + "u SAD-u 1 (od 28.5.2026.), u Frankfurtu 3", self.tekst("bnb"))
        h = self.blok("link", "drzi", "en").group(0)
        self.assertIn("in the US 2 (the first since 2 Dec 2025) and 1 that holds only contracts on the price, in Frankfurt 5", h)
        self.assertEqual(len(re.findall("<li class=dv>", h.split("<details>")[2])), 8)                     # the names are closed once more
        self.assertNotIn("Grayscale", h.split("<details>")[1])
        self.assertIn("(CHNL), only contracts on the price</span><span>US", h)
        with mock.patch.dict(P._K, f={}):
            self.assertIsNone(self.blok("ray", "drzi"))                                                    # no file: we do not know, say nothing

    def test_every_project_is_in_one_group(self):
        svi = [i for _h, _e, ids in S.SKUPINE for i in ids]
        self.assertEqual(sorted(svi), sorted(k["id"] for k in P.kartoni()))
        for hr, en, ids in S.SKUPINE:
            self.assertTrue(3 <= len(ids) <= 6 and hr != en, hr)

    def test_similar_projects(self):
        self.seed()
        for i in ("sol", "hbar", "aero"):
            for j in ("hr", "en"):
                h = self.blok(i, "slicni", j).group(0)
                red = re.findall(r'<a href="/projekti/(\w+)"><b>(.*?) <small>.*?</b><span>(.*?)</span><small>(.*?)</small>', h)
                self.assertEqual({x[0] for x in red} | {i}, set(S.skupina(i)[2]))
                self.assertEqual([x[1].lower() for x in red], sorted(x[1].lower() for x in red))            # by name: no places, no winner
                for id, _ime, iznos, sitno in red:
                    k = KR.kretanje(SER.niz(id, NOW), (), NOW)                                             # as on its own page
                    god = S.TX[j]["u_godini"].format(x=S._znak(k["p"][365], j)) + " · " if k["cijela"] else ""
                    self.assertEqual(sitno, god + S.TX[j]["kratko"][P.karton(id)["nacin"]])
                    self.assertEqual(iznos, S.iznos(P.trziste(NOW)[id]["mc"], j))
        self.assertNotIn("u godinu dana · dijeli onima koji zaključaju token", self.tekst("uni").split("Aero (bivši")[1][:90])      # AERO has no year yet


class Ulazi(Base):
    def test_a_copy_older_than_a_quarter_of_an_hour_is_never_shown(self):
        self.seed()
        srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        srv.verbose = False
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        staro = {(p, "", None): (time.time() - 1000, 200, None, gzip.compress(b"<html><body>STARO</body></html>")) for p in ("/projekti", "/projekti/hype")}
        with mock.patch.object(pagecache, "_store", dict(staro)), mock.patch.object(pagecache, "SNAP_DIR", ""), mock.patch.object(run_ui, "AUTH", False):
            for p, _q, _r in staro:
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=60)
                c.request("GET", p)
                r = c.getresponse()
                h = r.read()
                c.close()
                self.assertEqual((r.status, b"STARO" in h, "Projekti".encode() in h), (200, False, True), p)

    def test_addresses(self):
        self.seed()
        for p, code in (("/projekti", 200), ("/projekti/hype", 200), ("/projekti/HYPE", 200), ("/projekti/nema", 404), ("/projekti/", 404)):
            self.assertEqual(run_ui.build(p, {})[0], code, p)
            for uloga in ("osnovni", "prijatelj", "admin"):
                self.assertIsNone(roles.deny_get(p, uloga))
        self.assertEqual(run_ui.canon("/projekti/hype", "a=1"), "")
        self.assertTrue(run_ui._u_oba_jezika("/projekti/hype") and run_ui._u_oba_jezika("/trziste"))
        self.assertFalse(run_ui._u_oba_jezika("/projektil"))
        self.assertEqual(H.top_of("/projekti/hype"), "/trziste")

    def test_only_an_admin_gets_the_check_of_the_facts(self):
        for p in ("/projekti", "/projekti/hype"):
            code, raw = run_ui.build(p, {})
            svi = run_ui._no_admin(code, raw, None)[1].decode()
            self.assertIn("provjer", raw.decode())
            for x in ("Provjera činjenica", "Rokovi provjere", "Nesigurno", "Uncertain"):
                self.assertNotIn(x, svi)
            self.assertIn("ms-app-en", svi)

    def test_search(self):
        for q, prvi in (("hype", "hype"), ("ripple", "xrp"), ("toncoin", "gram"), ("TON", "gram"), ("cardano", "ada"), ("maker", "sky"), ("dai", "sky"), ("lido", "ldo"), ("sol", "sol"), ("$SOL", "sol"), ("pumpfun", "pump"), ("Ether", "eth")):
            self.assertEqual(S.trazi(q)[0]["href"], f"/projekti/{prvi}", q)
        self.assertEqual((S.trazi("x"), S.trazi("nematoga")), ([], []))
        self.assertTrue(all(len(S.trazi(q)) <= 5 for q in ("a", "an", "ne", "pro")))
        with mock.patch.object(search, "_CACHE", {}):
            tok = i18n.LANG.set("en")
            try:
                j = json.loads(run_ui.english_search_json(search.api("maker")))
                self.assertIn("Gram (formerly Toncoin)", run_ui.english_search_json(search.api("toncoin")))
            finally:
                i18n.LANG.reset(tok)
            self.assertEqual((j["projekti"][0]["ime"], j["projekti"][0]["vrsta"]), ("Sky (formerly Maker)", "Dollar token"))
            h = search.page({"q": "sol"})[1]
        self.assertIn('href="/projekti/sol"', h)
        self.assertIn("j.projekti", H.NAV_JS)

    def test_the_thirty_largest_only_in_the_app(self):
        from tests import test_top30_offline as T
        st = T.Page.state(None, [0.1] * 12)
        st["coins"][1]["id"], st["coins"][2]["id"] = "hyperliquid", "dogecoin"
        M = {"now": T.NOW, "top30": st}
        for j in ("hr", "en"):
            veze = {k: v[j] for k, v in S.top30_veze().items()}
            javno, app = makro_top30.html(j, M, T.HIST), makro_top30.html(j, M, T.HIST, projekti=veze)
            self.assertNotIn("/projekti", javno)
            veza = f'<p class=pr-l><a href="/projekti/hype">{S.TX[j]["top"]} →</a></p>'
            self.assertEqual(app.count("/projekti/"), 1)
            self.assertEqual(app.replace(veza, ""), javno)
        with mock.patch.object(trzisteapp, "_top30_stanje", return_value=st):
            self.assertIn("/projekti/hype", trzisteapp.top30(T.NOW))

    def test_the_line_of_a_token(self):
        for i in ("pump", "jup", "ray"):
            h = S.redak(P.karton(i)["mint"])
            self.assertIn(f'href="/projekti/{i}"', h)
        for m in (P.karton("link")["mint"], "neka", "", None):       # on Solana only a small part of its trading
            self.assertEqual(S.redak(m), "")


if __name__ == "__main__":
    unittest.main()
