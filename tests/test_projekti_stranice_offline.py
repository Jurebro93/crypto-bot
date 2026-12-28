"""The pages of the first 20 projects (projekti/zakljucak.py, ui/projektistr.py) and the ways to them. Offline."""
import copy
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402
from league import roles  # noqa: E402
from makrosit import collect  # noqa: E402
from projekti import podaci as P, zakljucak as ZK  # noqa: E402
from scripts import seed_projekti as SJ  # noqa: E402
from ui import html as H, i18n, makro_top30, projektistr as S, search, trzisteapp  # noqa: E402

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
        self.db, self.mdb = os.path.join(d, "projekti.db"), os.path.join(d, "makro_sit.db")
        for p in (mock.patch.dict(os.environ, {"PROJEKTI_DB": self.db}), mock.patch.object(collect, "DB", self.mdb)):
            p.start()
            self.addCleanup(p.stop)

    def seed(self, **kw):
        SJ.seed(self.db, NOW, **kw)
        SJ.kitovi(self.mdb, NOW)


class Zakljucci(Base):
    def test_all_twenty(self):
        self.seed()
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
        for k, naslov, h in self.sve():
            self.assertEqual(naslov, k["ime"])
            c = kopije(h)
            for j, x in c.items():
                t, tx = S.TX[j], tekst(re.sub(r'(?s)<section class="adm.*?</section>', "", x))
                self.assertNotRegex(tx, ZABRANA)
                self.assertNotIn("ms-app-" + ("en" if j == "hr" else "hr") + '"', x)
                self.assertEqual(x.count("<details"), x.count("</details>"))
                self.assertNotIn(" id=", x.split("<style>")[0])
                for b in ("radi", "zar", "iza", "vl", "novi", "hak", "sud", "rizici"):
                    self.assertIn(t["h"][b], tx, (k["id"], b))
                self.assertLess(tx.index(ZK.NATPIS[j][1]), tx.index(t["h"]["radi"]))
                self.assertEqual(x.count("Data by CoinGecko API"), 1)
                self.assertEqual(f"/token/{k['mint']}" in x, bool(k["karta"]), k["id"])

    def test_it_reads_well_without_any_number(self):
        for k, _n, h in self.sve():
            tx = tekst(kopije(h)["hr"])
            self.assertNotIn("CoinGecko", tx.split("Provjera činjenica")[0])
            self.assertNotIn("Brojke od", tx)
            self.assertNotIn("Tko ga drži", tx)
            self.assertIn("Rizik:", tx)
            self.assertIn("Dolaze li novi tokeni", tx)
        self.assertEqual(S.popis(NOW)[0], "Projekti")

    def test_the_list(self):
        self.seed(bez=("uni",))
        for j, h in kopije(S.page(S.PUT, {}, NOW)[1]).items():
            red = re.findall(r'<a href="/projekti/(\w+)"><b>', h)
            self.assertEqual((len(red), red[0], red[-1]), (20, "eth", "uni"))
            self.assertIn(("Kod 16 od 20" if j == "hr" else "At 16 of 20"), tekst(h))
            self.assertRegex(tekst(h), r"\((?=[^)]*Lido)(?=[^)]*Aave)[^)]*\)")       # no running buyback: among those without a part
            self.assertNotRegex(tekst(h), ZABRANA)
            self.assertLess(tekst(h).index(S.TX[j]["desno"]), tekst(h).index("Ethereum"))      # what the amounts are, before the first
        self.assertNotIn(S.TX["hr"]["desno"], tekst(S.popis(NOW + 30 * D)[1]))                  # no amounts, no line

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
        self.assertNotIn("Tko ga drži", t["uni"])            # the source does not follow it: we say nothing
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
        self.assertIn("Novcem od naknada kupuje se token", h[0])
        self.assertNotIn("Kongresa ispituje", h[0])
        self.assertIn("Isteklo: zaraduje", h[1])

    def test_a_broken_block_leaves_the_rest(self):
        k = copy.deepcopy(P.karton("hype"))
        k["ulaganja"] = [{"nista": 1}]
        with mock.patch.object(P, "karton", return_value=k), mock.patch("builtins.print") as log:
            h = S.stranica("hype", NOW)[1]
        self.assertTrue(log.called)
        self.assertIn("Je li bio hakiran", h)

    def test_numbers_and_days(self):
        for v, hr, en in ((1.7e9, "1,7 mlrd. $", "$1.7 billion"), (85.2e6, "85,2 mil. $", "$85.2 million"), (193e9, "193 mlrd. $", "$193 billion"),
                          (95000, "95 tisuća $", "$95,000"), (3800, "3.800 $", "$3,800"), (999.9e6, "1 mlrd. $", "$1 billion")):
            self.assertEqual((S.iznos(v, "hr").replace("\u00a0", " "), S.iznos(v, "en")), (hr, en))
        self.assertEqual([S.datum(x, j) for x in ("2026-11-02", "2026-11", "2026") for j in ("hr", "en")],
                         ["2.11.2026.", "2 Nov 2026", "11.2026.", "Nov 2026", "2026.", "2026"])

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


class Ulazi(Base):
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
        for q, prvi in (("hype", "hype"), ("maker", "sky"), ("dai", "sky"), ("lido", "ldo"), ("sol", "sol"), ("$SOL", "sol"), ("pumpfun", "pump"), ("Ether", "eth")):
            self.assertEqual(S.trazi(q)[0]["href"], f"/projekti/{prvi}", q)
        self.assertEqual((S.trazi("x"), S.trazi("nematoga")), ([], []))
        self.assertTrue(all(len(S.trazi(q)) <= 5 for q in ("a", "an", "ne", "pro")))
        with mock.patch.object(search, "_CACHE", {}):
            tok = i18n.LANG.set("en")
            try:
                j = json.loads(run_ui.english_search_json(search.api("maker")))
            finally:
                i18n.LANG.reset(tok)
            self.assertEqual((j["projekti"][0]["ime"], j["projekti"][0]["vrsta"]), ("Sky (formerly Maker)", "Dollar token"))
            h = search.page({"q": "sol"})[1]
        self.assertIn('href="/projekti/sol"', h)
        self.assertIn("j.projekti", H.NAV_JS)

    def test_the_thirty_largest_only_in_the_app(self):
        from tests import test_top30_offline as T
        st = T.Page.state(None, [0.1] * 12)
        st["coins"][1]["id"], st["coins"][2]["id"] = "hyperliquid", "cardano"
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
