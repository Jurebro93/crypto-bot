"""29.12.2026. (ui/ekranrijeci.py): what a page of the old look says in the new one, read on pages that the real code drew. Offline.

Three reviews of the new look found old names, a direction and words nobody uses on pages that are built once for both looks. Every change of a word is tried here twice: the old page
has the old one (else the change is dead), the page of a reader of the new look has only the new one.

    python3 -m unittest tests.test_ekranrijeci_offline"""
import json
import os
import re
import sys
import unittest
from html import unescape
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402
from makroinf import appviews, mood  # noqa: E402
from makrosit import collect, top30  # noqa: E402
from tests import test_spoji_trziste_offline as TS, test_top30_offline as T30  # noqa: E402
from ui import ekran, ekranrijeci as R, html as H, i18n, makrosit, prognozastr, trzisteapp  # noqa: E402


def tekst(html):
    return re.sub(r"\s+", " ", unescape(re.sub(r"(?s)<style.*?</style>|<script.*?</script>|<[^>]+>", " ", html))).strip()


def tijelo(html):
    return html[html.index("<main>"):html.rindex("</main>")]


def oba(naslov, sadrzaj, put, lang):
    """(the page of a reader of the old look, the same one of the new look), as run_ui sends them: one language, then the frame."""
    raw = H.page(naslov, sadrzaj, put).encode()
    if run_ui._u_oba_jezika(put):
        raw = run_ui._dio(200, raw, None, False, lang)[1]
    with i18n.jezik(lang), mock.patch.object(i18n, "_queue"):
        stara = i18n.translate(raw.decode())
    with mock.patch.object(ekran, "nacin", return_value="svi"):
        return stara, ekran.okvir(stara, put, lang)


class Trziste(TS.MakroData):
    """The views of Tržište from the fixture of the macro page."""

    def stranice(self):
        d = self.makro()
        data = {"M": d["en"][0], "en": d["en"][1:], "hr": d["hr"][1:]}
        with mock.patch.object(collect, "ro", return_value=mock.MagicMock()), mock.patch.object(top30, "stored", return_value=T30.Page.state(None, [0.1] * 12)):
            t30 = trzisteapp.top30(T30.NOW)
        return data, {"makro": trzisteapp.makro(data), "top30": t30, "sada": makrosit.app_block(dict(data, mkt=None, lt=None), izmedju=trzisteapp.sada(T30.NOW))}

    def test_every_word_of_the_table(self):
        """No word of the table that a drawn view has is left on it, and nobody reads a word that means nothing without the graph: no arrow beside a coin, no name of an exchange as the
        place where people trade, no "why the market moves" over a list of links."""
        _data, st = self.stranice()
        for lang in ("hr", "en"):
            nadjeno = set()
            for ime, sadrzaj in st.items():
                stara, nova = oba("Kripto tržište", sadrzaj, "/trziste", lang)
                for staro, _novo in (p for putevi, po in R.RIJECI if "/trziste" in putevi for p in po[lang]):
                    if staro in tijelo(stara):
                        nadjeno.add(staro)
                    self.assertNotIn(staro, tijelo(nova), (ime, lang))
                self.assertEqual(len(tekst(tijelo(nova))) > .8 * len(tekst(tijelo(stara))), True, ime)
            for x in {"hr": ("<i>↑</i>gore", "<i>↓</i>dolje", ">Trend<", ": trend gore,", ": trend dolje,", "Gore: prosječna", "Dolje: prosječna", "trgovanja na Binanceu", "Broji se samo Binance.",
                             "Zašto se tržište kreće", "<b>Raspoloženje</b>", " (longovi plaćaju shortovima)",
                             "Iznad nule longovi plaćaju shortovima, ispod nule shortovi longovima."),
                      "en": ("<i>↑</i>up", "<i>↓</i>down", ">Trend<", ": trend up,", ": trend down,", "Up: the average", "Down: the average", "of the trading on Binance", "Only Binance is counted.",
                             "Why the market moves", "<b>Mood</b>", " (longs pay shorts)",
                             "Above zero longs pay shorts, below zero shorts pay longs.")}[lang]:
                self.assertIn(x, nadjeno)                        # what the pages of this fixture have of it
            t = tekst(tijelo(oba("x", st["top30"], "/trziste", lang)[1]))
            self.assertIn({"hr": "Bitcoin ispod", "en": "Bitcoin below"}[lang], t)
            self.assertIn({"hr": "Iznad: prosječna cijena zadnjih 50 dana iznad je prosjeka zadnjih 200.", "en": "Above: the average price of the last 50 days is above that of the last 200."}[lang], t)
            self.assertEqual(len(re.findall("[↑↓]", t)), 1)                       # the button back to the top

    def test_the_link_with_the_days_to_come(self):
        """Makro said "Bitcoin je u iduća 3 dana češće išao jače" in a row that shows without a tap, over a block that says the opposite. As on the live page of 28 December."""
        data, _st = self.stranice()
        par = lambda rho, robust=True, strong=False: {"rho": rho, "n": 178, "robust": robust, "strong": strong}   # noqa: E731
        k = {"concl": [{"key": "contra", "sign": 1, "n": 158}, {"key": "inf|btc_p3", "sign": 1, "n": 178, "strong": True}, {"key": "inf|btc0", "sign": 1, "n": 178}, {"key": "fng|sol_f3", "sign": -1, "n": 178},
                       {"key": "exvol|memevol_f3", "sign": 1, "n": 178}],
             "pairs": {"inf|btc_p3": par(.35, strong=True), "inf|btc_f3": par(.05, False), "inf|btc0": par(.2)}, "inf_days": 178}
        for lang, a, b, prvi in (("hr", "Poznati influenceri postaju optimističniji nakon što je Bitcoin već porastao.", " Kamo će cijena, iz toga se ne vidi.", "Kad su makro influenceri bili optimističniji, Bitcoin je"),
                                 ("en", "Well-known influencers turn more optimistic after Bitcoin has already risen.", " It does not show where the price goes.", "When the macro influencers were more bullish, Bitcoin")):
            for korel, linija, ostaje in ((k, a + b, 2), ({**k, "pairs": {**k["pairs"], "inf|btc_f3": par(.3)}}, a, 2), ({**k, "pairs": {"inf|btc0": par(.2)}}, prvi, 2),
                                          ({**k, "concl": k["concl"][:1], "pairs": {"inf|btc0": par(.2)}}, "", 0)):
                M = {**data["M"], "korel": korel}
                stara, nova = oba("x", trzisteapp.makro({"M": M, "en": data["en"], "hr": data["hr"]}), "/trziste", lang)
                s, n = ((x := tijelo(y))[x.index("id=g-kor>"):] for y in (stara, nova))
                self.assertRegex(tekst(s[:s.index("</summary>")]), "iduća 3 dana|next 3 days")
                small = re.search("<small>(.*?)</small></summary>", n)
                self.assertEqual((small[1] if small else "").startswith(linija) and bool(small) == bool(linija), True, small)
                self.assertEqual((n.count("<li>"), bool(R.IDUCI.search(tekst(n.partition("<figure")[0])))), (ostaje, False))
                if linija == a:
                    self.assertEqual(small[1], a)                       # where the days to come were measured as well, nothing is said of them
        bez = {**data["M"], "korel": {**k, "concl": [], "pairs": {"inf|btc0": {"rho": .1, "n": 178, "robust": False}}}}      # nothing found: the row says so, as before
        stara, nova = oba("x", trzisteapp.makro({"M": bez, "en": data["en"], "hr": data["hr"]}), "/trziste", "hr")
        self.assertEqual(*(re.search(r"id=g-kor>.*?</summary>", x)[0] for x in (stara, nova)))
        self.assertIn("Zasad se nijedan par", nova)

    def test_the_styles_stand_before_what_they_dress(self):
        """On a slow phone Sada and Makro came bare, with an icon as wide as the screen, and then jumped: their styles stood behind them. Only their place changes."""
        _data, st = self.stranice()
        for ime, sadrzaj in st.items():
            stara, nova = (tijelo(x) for x in oba("x", sadrzaj, "/trziste", "hr"))
            bez = [re.findall(r"(?s)<noscript>.*?</noscript>", x) for x in (stara, nova)]
            self.assertEqual(bez[0], bez[1], ime)                           # 30.12.: what is for a reader without scripts stays where it was, and whole
            self.assertEqual(bool(bez[0]), ime == "makro")
            stara, nova = (re.sub(r"(?s)<noscript>.*?</noscript>", "", x) for x in (stara, nova))
            stilovi = [re.findall(r"(?s)<style>.*?</style>", x) for x in (stara, nova)]
            self.assertEqual(stilovi[0], stilovi[1], ime)
            self.assertGreater(len(stilovi[0]), 0)
            self.assertLess(nova.rindex("<style>"), nova.index("<h1") if "<h1" in nova else nova.index('class="ms ms-app-hr"'))
            self.assertEqual(re.findall(r"(?s)<script.*?</script>", stara)[-1], re.findall(r"(?s)<script.*?</script>", nova)[-1])


class Raspolozenje(unittest.TestCase):
    """/kol#makro, a view of Tržište: what the accounts expect, counted, in words of everybody."""

    def stranica(self, bik, medvjed, neutralno=0, lang="hr", kad="28.12.2026. u 18:59"):
        st = {f"r{i}": {"s": s, "n": 1, "ids": ["1"], "ts": 1} for i, s in enumerate([1] * bik + [-1] * medvjed + [0] * neutralno)}
        b, prazno = mood.block(st, {}, {}), mood.block({}, {}, {})
        m = {"t": 1798480740, "okviri": {"24h": prazno, "7d": b}, "aktivnih": {"24h": 0, "7d": 30}, "po_imovini": {"BTC": b}, "niz": [(1798416000, b)]}
        with mock.patch("ui.xsvjeze.hint", return_value=""):
            blok = appviews.mood_html(m) + '<h2 class="ms-h2" id="makro-teme">Teme dana</h2>' + appviews.assets_html(m) + appviews.series_html(m)
        s = f"Konsenzus najtočnijih makro influencera o BTC-u je neutralan (0,00, 10 računa sa stavom). Izračun {kad}."
        return oba("Influenceri", f'<h1>Influenceri</h1><div class=kl-pane data-pane=makro id=kl-makro hidden><p class="kl-mak">{s}</p>{blok}</div>', "/kol", lang)

    def test_the_first_sentence_counts_the_accounts(self):
        """"Konsenzus ... je neutralan (0,00, 10 računa sa stavom)" stood over "Jasno bikovski" and "Neutralno"."""
        for (a, b, c), hr, en in (((16, 8, 0), "Od 24 poznata računa koja su zadnjih 7 dana rekla što misle o tržištu, 16 očekuje rast, a 8 pad. To su njihova mišljenja, ne naša procjena. Stanje 28.12. u 18:59.",
                                   "Of 24 well-known accounts that said in the last 7 days what they think of the market, 16 expect a rise and 8 a fall. These are their opinions, not our estimate. As of Dec 28, 17:59 UTC."),
                                  ((3, 7, 11), "Od 21 poznatog računa koji je zadnjih 7 dana rekao što misle o tržištu, 3 očekuju rast, a 7 pad; 11 ne očekuje ni jedno ni drugo.",
                                   "Of 21 well-known accounts that said in the last 7 days what they think of the market, 3 expect a rise and 7 a fall; 11 expect neither.")):
            for lang, s in (("hr", hr), ("en", en)):
                stara, nova = (tekst(tijelo(x)) for x in self.stranica(a, b, c, lang))
                self.assertIn(s, nova)
                self.assertNotIn(s, stara)
                self.assertNotRegex(nova, "Konsenzus najtočnijih makro|consensus on BTC is")
        self.assertIn("ne naša procjena. ", tekst(tijelo(self.stranica(16, 8, kad="uskoro")[1])))                 # no moment that can be read: none is said

    def test_no_bulls_and_no_bears(self):
        for (a, b), hr, en in (((16, 8), "Većina očekuje rast", "Most expect a rise"), ((12, 9), "Nešto više ih očekuje rast", "Somewhat more expect a rise"), ((9, 12), "Nešto više ih očekuje pad", "Somewhat more expect a fall"),
                               ((5, 20), "Većina očekuje pad", "Most expect a fall")):
            for lang, s in (("hr", hr), ("en", en)):
                stara, nova = (tekst(tijelo(x)) for x in self.stranica(a, b, 0, lang))
                self.assertEqual(nova.count(s), 3, nova)                                                          # the card, the row of the asset, the row of the day
                self.assertRegex(nova, rf"{round(100 * a / (a + b))}\W?% (?:očekuje rast|expect a rise) · {round(100 * b / (a + b))}\W?% (?:pad|a fall)")
                self.assertRegex(stara, "(?i)bikovsk|bik ·|bull")
                self.assertNotRegex(nova, r"(?i)bikovsk|\bbik\b|medvjed|medvjeđ|bullish|bearish|Ponderirano točnošću")
                self.assertRegex(nova, {"hr": rf"Očekuju rast {a} .*Očekuju pad {b} ", "en": rf"Expect a rise {a} .*Expect a fall {b} "}[lang])
                self.assertIn({"hr": "Rast i pad: udio među računima", "en": "Rise and fall: the share among"}[lang], nova)

    def test_the_topics_of_the_day_in_the_same_words(self):
        """Seen on the live page of 29 December: "22 računa · 32 objava · jasno bikovski" under a mood that no longer speaks of bulls."""
        tema = lambda p, a, b: {"title_hr": "Tema", "summary_hr": "O čemu pišu.", "n_accounts": 9, "n_posts": 11, "presuda": p, "broj": {"bik": a, "medvjed": b, "neutralno": 1}, "posts": [["1", "racun"]]}   # noqa: E731
        with mock.patch("ui.xsvjeze.hint", return_value=""):
            blok = appviews.topics_html({"n_objava": 88, "n_racuna": 39, "do": 1798480740, "topics": [tema("jasno_bik", 8, 0), tema("blago_medvjed", 3, 5), tema("neizvjesno", 4, 4), tema("premalo", 1, 0)]})
        for lang, hoce in (("hr", ["9 računa · 11 objava · većina očekuje rast", "9 računa · 11 objava · nešto više ih očekuje pad", "9 računa · 11 objava · neizvjesno", "9 računa · 11 objava"]),
                           ("en", ["most expect a rise", "somewhat more expect a fall", "uncertain"])):
            stara, nova = oba("Influenceri", f"<h1>Influenceri</h1><div class=kl-pane data-pane=makro id=kl-makro hidden>{blok}</div>", "/kol", lang)
            redci = [tekst(x) for x in re.findall(r"<div class=m>(.*?)</div>", nova)]
            self.assertEqual(redci if lang == "hr" else [x.rpartition(" · ")[2] for x in redci[:3]], hoce)
            self.assertRegex(tekst(stara), "(?i)bikovsk|bullish")
            self.assertNotRegex(tekst(tijelo(nova)), r"(?i)bikovsk|medvjeđ|bullish|bearish")
            self.assertIn({"hr": "Očekuju rast 8 Očekuju pad 0", "en": "Expect a rise 8 Expect a fall 0"}[lang], tekst(nova))

    def test_the_ten_most_accurate_in_the_same_words(self):
        from makroinf import web
        for lean, hr, en in (("bull", "Očekuju rast", "Expect a rise"), ("bear", "Očekuju pad", "Expect a fall"), ("neutral", "", "")):
            blok = (f'<h2 class="ms-h2 nosec" id="makro-konsenzus"><span>Konsenzus i rang</span></h2><div class="ms-panel"><div class="ms-lbl">Konsenzus najtočnijih o BTC-u</div><div class="ms-name"><span>{web.LEAN_HR[lean][0]}'
                    f'</span></div><p>Od −1 (svi medvjeđi) do +1 (svi bikovski); glasaju samo najtočniji računi koji imaju stav.</p></div>')
            for lang in ("hr", "en"):
                t = tekst(tijelo(oba("Influenceri", f"<h1>Influenceri</h1><div class=kl-pane data-pane=makro id=kl-makro hidden>{blok}</div>", "/kol", lang)[1]))
                self.assertNotRegex(t, r"(?i)bikovsk|medvjeđ|bullish|bearish")
                self.assertIn({"hr": "Od −1 (svi očekuju pad) do +1 (svi očekuju rast)", "en": "(all expect a fall)"}[lang], t)
                self.assertIn({"hr": hr, "en": en}[lang], t)

    def test_half_and_half_and_nobody(self):
        t = tekst(tijelo(self.stranica(10, 10)[1]))
        self.assertIn("Neizvjesno 50\u00a0% očekuje rast · 50\u00a0% pad", re.sub(r"(?<=\d) (?=%)", "\u00a0", t))
        prazna = tekst(tijelo(self.stranica(0, 0)[1]))
        self.assertIn("Konsenzus najtočnijih makro influencera", prazna)                                          # nobody said anything in 7 days: the older sentence stays

    def test_only_that_page(self):
        stara = self.stranica(16, 8)[0]
        for put in ("/kol/ime", "/kol-makro/ime", "/tokens"):
            self.assertIn("Jasno bikovski", ekran.okvir(stara, put, "hr"), put)


class Ostalo(unittest.TestCase):
    def test_the_names_of_the_coins(self):
        """"Dodirni projekt za više", "svi projekti zajedno": the pages of the forecast and of a coin speak of coins, as the menu does; the end of a day has one clock."""
        s = ("<p>U provjeri (86 tjedana, svi projekti zajedno).</p><p>Dodirni projekt za više.</p>", "<p>In our check (86 weeks, all projects together).</p><p>Tap a project for more. Prices are from 28 Dec at 1:00 in Zagreb.</p>")
        for lang, a, b in (("hr", s[0], "(86 tjedana, svi veliki coini zajedno). Dodirni coin za više."), ("en", s[1], "(86 weeks, all big coins together). Tap a coin for more. Prices are from Dec 28, 0:00 UTC.")):
            for put in ("/trziste", "/projekti/eth"):
                self.assertIn(b, tekst(tijelo(oba("x", a, put, lang)[1])))
            self.assertIn(tekst(a), tekst(tijelo(oba("x", a, "/tokens", lang)[1])))

    def test_the_forecast_speaks_of_coins(self):
        """Every sentence its page can say, closed ones too."""
        def sve(x):
            return [x] if isinstance(x, str) else [s for v in (x.values() if isinstance(x, dict) else x) for s in sve(v)] if isinstance(x, (dict, tuple, list)) else []
        for lang, rijec in (("hr", "(?i)projek"), ("en", "(?i)project")):
            zaglavlje = {"hr": "Projekt", "en": "Project"}[lang]                                     # one word, the heading of the table
            stara = "".join(f"<th>{s}</th>" if s == zaglavlje else f"<td>{H.esc(s)}</td>" for s in sve(prognozastr.TX[lang]))
            self.assertGreater(len(re.findall(rijec, stara)), 8)
            self.assertNotRegex(R.zamijeni(stara, "/trziste", lang), rijec)

    def test_an_answer_that_is_no_page_in_english(self):
        """404, 503 and an empty search were Croatian for a reader of English; whatever the dictionaries say later, he reads this."""
        for s, en in ((r[0], r[2]) for _p, redovi in R.PREVEDENO for r in redovi):
            h = H.page("x", f"<h1>{H.esc(s)}</h1>", "/x")
            for kako in (s, i18n.kako_pise(s)):
                self.assertIn(f"<h1>{H.esc(en)}</h1>", ekran.okvir(h.replace(H.esc(s), H.esc(kako)), "/x", "en"))
        self.assertIn("<h1>Nema te stranice</h1>", ekran.okvir(H.page("x", "<h1>Nema te stranice</h1>", "/x"), "/x", "hr"))

    def test_no_word_changes_twice(self):
        """A word put in by one row is not the old word of a later one, and none stands in both languages by mistake."""
        for putevi, po in R.RIJECI:
            self.assertEqual(set(po), {"hr", "en"}, putevi)
            for lang, parovi in po.items():
                for i, (_s, novo) in enumerate(parovi):
                    self.assertFalse([s for s, _n in parovi[i + 1:] if s in novo], (lang, novo))
                if lang == "en":
                    self.assertNotRegex(json.dumps([n for _s, n in parovi], ensure_ascii=False), "[čćžšđ]")


if __name__ == "__main__":
    unittest.main()
