"""The screens of projects with income (27.12., ui/prihodistr.py): the view /trziste?v=prihodi, the facts in the app's table
of the 30 largest coins, the block of a token page, and a memecoin's place among the tokens we follow (ui/ocjenastr.mjesta).
Offline: seed() writes made-up numbers for the real list of projects."""
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kvaliteta import ocjena as O, ocjena2 as T2  # noqa: E402
from makrosit import collect, top30 as T3  # noqa: E402
from prihodi import podaci as P  # noqa: E402
from ui import html as H, makro_top30, ocjenastr as OC, prihodistr as S, search, tkotrgujestr, trziste, zakljucci as Z  # noqa: E402

D = 86400
NOW = 1798359000            # 27 December 2026, 09:10 in Zagreb
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None
PUMP = "pumpCmXqMfrsAkQ5r49WcJnRayYRqmXz6ae8H7H9Dfn"
SAVJET = re.compile(r"(?i)jeftin|\bskup[aoi]?\b|\bcheap|expensive|\bkupi\b|prodaj\b|\bbuy\b|\bsell\b|llama|dobra prilika")


def setUpModule():
    """These tests are about the switched-on state; the shipped one is off (tests/test_prihodi_prekidac_offline.py)."""
    global _ON
    _ON = tempfile.TemporaryDirectory()
    p = os.path.join(_ON.name, "config.json")
    with open(p, "w") as f:
        f.write('{"ukljuceno": true}')
    os.environ["PRIHODI_CONFIG"] = p


def tearDownModule():
    os.environ.pop("PRIHODI_CONFIG", None)
    _ON.cleanup()


def seed(path, now=NOW, bez=(), stari=()):
    """One good day for every project of the list: the i-th costs about i $ per $1. The income falls, rises (every fourth in
    a few days) or stays; bez: no row; stari: a reading ten days old."""
    import sqlite3
    con = sqlite3.connect(path)
    con.executescript(P.SCHEMA)
    for i, p in enumerate(P.popis(), 1):
        if p["id"] in bez:
            continue
        ts = int(now) - (10 * D if p["id"] in stari else 0)
        p30, prije = 1e6, {0: 1e6, 1: 1.5e6, 2: 0.5e6}[i % 3]
        p90 = p30 + prije + 1e6
        mc = i * p90 * 365 / 90
        con.execute("INSERT INTO dan (id, dan, ts, stanje, px, mc, u_optjecaju, ukupno, najvise, p30, p30_prije, p90, d30, d90, mlad, skok) "
                    "VALUES (?,?,?,'ok',?,?,?,?,NULL,?,?,?,?,?,?,?)",
                    (p["id"], time.strftime("%Y-%m-%d", time.gmtime(ts)), ts, mc / 1e6, mc, 1e6, 1e6 * (1 + i % 4), p30, prije, p90, p30 * .4,
                     p90 * (0, .5, 1.2)[i % 3], int(i == 7), int(i % 4 == 1)))
    con.commit()
    con.close()


def tekst(html):
    html = re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'").strip()


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = os.path.join(self.dir, "prihodi.db")
        e = mock.patch.dict(os.environ, {"PRIHODI_DB": self.db})
        e.start()
        self.addCleanup(e.stop)


class Pogled(Base):
    def test_every_project_once_and_the_sentence_first(self):
        seed(self.db)
        d = P.citaj(NOW)
        for lang, h in S.pogled(NOW).items():
            self.assertEqual(sorted(re.findall(r"<details class=t3d id=p-([\w.-]+)", h)), sorted(p["id"] for p in P.popis()))
            self.assertEqual(h.count("<details"), h.count("</details>"))
            t = tekst(h)
            self.assertTrue(t.startswith("Kod polovice projekata" if lang == "hr" else "At half of the projects"), t[:80])
            self.assertNotRegex(t, SAVJET)
            self.assertNotIn("{", t)
            self.assertNotIn("None", t)
            self.assertEqual(h.count("Data by CoinGecko API"), 1)
            prvih = h.split("<div class=pr-p>")[1].split("<details class='t3m pr-o'>")[0]
            self.assertEqual(prvih.count("<details class=t3d "), S.PRVIH)
        s = P.sazetak(d)
        z = S.zakljucak(d, NOW)
        self.assertIn(f"kod {s['smjer']['pada']} od {s['n']} projekata", z["hr"])
        self.assertLessEqual(len(z["hr"]), 125)
        self.assertNotRegex(z["hr"] + z["en"], "znak|sign|:")          # the count is not offered as proof that a low number is bad
        self.assertIn(f"Kod {s['drzatelji']['nista']} od {s['drzatelji']['od']} projekata u 90 dana nismo izmjerili ništa", tekst(S.pogled(NOW)["hr"]))
        self.assertIn("10 $ znači da svi tokeni", tekst(S.pogled(NOW)["hr"]))

    def test_nothing_measured_is_never_said_as_nothing_given(self):
        for lang in ("hr", "en"):
            t = S.TX[lang]
            for x in (t["zak"], t["zak_d"], t["uz"]["nista"], t["drz"]["nista"]):
                self.assertNotRegex(x, "ne dobivaju|nisu dobili|get nothing|got nothing")
            self.assertRegex(t["uz"]["nista"] + t["drz"]["nista"], "{d}.*{d}")

    def test_a_few_days_are_not_shown_as_growth(self):
        seed(self.db)
        d = P.citaj(NOW)
        for r in d["projekti"]:
            r["naglo"] = True
        s, n = (next(r for r in d["projekti"] if r["skok"] is x and r["smjer"] == "raste") for x in (True, False))
        self.assertNotIn("sada", S._redak(s, "hr", None, ()))
        self.assertIn("u par dana", S._redak(s, "hr", None, ()))
        self.assertIn("sada", S._redak(n, "hr", None, ()))
        self.assertNotIn("zadnjih 30 dana:", str(S.cinjenice(s, "hr")) + S.recenica(s, "hr"))
        s["promjena"] = 99.0
        red = [r["id"] for r in P.poredaj(d["projekti"], "rast")]
        zadnji = [r["id"] for r in d["projekti"] if r["skok"] and (r["promjena"] or 0) > 0]
        self.assertEqual(set(red[-len(zadnji):]), set(zadnji))
        self.assertEqual(red[-len(zadnji)], s["id"])

    def test_the_four_orders(self):
        seed(self.db, stari=("aave",))
        red = P.citaj(NOW)["projekti"]
        rb = S.rangovi(red)
        for k, po in enumerate(S.PO):
            self.assertEqual(sorted(abs(x[k]) for x in rb.values()), list(range(1, len(red) + 1)))
            self.assertEqual([r["id"] for r in P.poredaj(red, po)], sorted(rb, key=lambda i: abs(rb[i][k])))
        self.assertTrue(all(x < 0 for x in rb["aave"]))                                  # an old reading has no place
        self.assertLess(rb[next(r["id"] for r in red if r["drzatelji"] is None)][3], 0)   # nor an unknown share
        self.assertNotIn("'", S.JS)

    def test_unknown_is_not_zero(self):
        seed(self.db)
        d = P.citaj(NOW)
        r = next(x for x in d["projekti"] if x["drzatelji_stanje"] == "nepoznato")
        self.assertIn("Ne znamo koliko ide držateljima.", str(S.cinjenice(r, "hr")))
        self.assertIn("We do not know", str(S.cinjenice(r, "en")))
        self.assertEqual((S._pc(None, "hr"), S._pc(0.0, "hr"), S._pc(0.001, "en")), ("–", "0\u00a0%", "<1%"))
        vise = next(x for x in d["projekti"] if x["drzatelji_stanje"] == "vise")
        self.assertIn("više nego što je projekt zaradio", str(S.cinjenice(vise, "hr")))

    def test_numbers_in_both_languages(self):
        self.assertEqual((S._usd(32.5e6, "hr"), S._usd(32.5e6, "en"), S._usd(702e3, "en")), ("32,5M\u00a0$", "$32.5M", "$702k"))
        self.assertEqual((S._x(0.94, "hr"), S._x(341.8, "en"), S._x(1909, "hr")), ("0,9\u00a0$", "$342", "1\u00a0909\u00a0$"))

    def test_old_missing_and_few(self):
        self.assertIn("još se skupljaju", S.pogled(NOW)["hr"])                 # no database at all
        seed(self.db)
        self.assertIn("danas ne donosimo zaključak", S.pogled(NOW + 9 * D)["hr"])
        self.assertIn("Zadnji podatak je od 27.12.", S.pogled(NOW + 9 * D)["hr"])

    def test_the_past_is_said_at_its_level(self):
        """11 separate months are too few by the app's own rule, so the sentence may not say more than that."""
        self.assertEqual(Z.level(S.POVIJEST), "premalo")
        self.assertIn("Premalo je podataka", S.POVIJEST_T["premalo"][0])

    def test_the_view_and_its_ways_in(self):
        if not H.PRIHODI:       # the menu and the views are fixed when the program starts: the same test in one that starts switched on
            import subprocess
            r = subprocess.run([sys.executable, "-m", "unittest", "tests.test_prihodi_stranice_offline.Pogled.test_the_view_and_its_ways_in"],
                               cwd=ROOT, env=dict(os.environ), capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            return
        seed(self.db)
        coins = [{"s": "HYPE", "id": "hyperliquid", "name": "Hyperliquid"}]
        with mock.patch.object(collect, "ro", return_value=mock.Mock()), mock.patch.object(T3, "stored", return_value={"coins": coins}):
            naslov, h = trziste.page({"v": "prihodi"}, now=NOW)
        self.assertEqual(naslov, "Projekti s prihodom")
        self.assertEqual(h.count("/trziste?v=top30#t30-hyperliquid"), 2)       # once per language
        self.assertIn(f'href="/token/{PUMP}"', h)
        self.assertNotIn('href="/token/So1111', h)
        self.assertIn(("/trziste?v=prihodi", "Prihodi"), H.RED["/trziste"])
        self.assertEqual(search.pages("prihodi")[0]["href"], S.PUT)
        self.assertIn(S.PUT, [x["href"] for x in json.loads(H._pages_json().replace("<\\/", "</"))])


class Najvecih30(Base):
    def test_only_the_app_adds_it(self):
        from tests import test_top30_offline as T
        seed(self.db, NOW)
        st = T.Page.state(None, [0.1] * 12)
        st["coins"][1]["id"] = "hyperliquid"
        st["coins"][2]["id"] = "solana"
        M = {"now": T.NOW, "top30": st}
        dod = S.top30_dodatak(NOW)
        for lang in ("hr", "en"):
            javno = makro_top30.html(lang, M, T.HIST)
            app = makro_top30.html(lang, M, T.HIST, {k: v[lang] for k, v in dod.items()})
            self.assertNotIn("prihodi", javno)
            self.assertNotIn("t30-", javno)
            self.assertIn('id="t30-hyperliquid"', app)
            self.assertIn("/trziste?v=prihodi#p-hype", app)
            self.assertNotIn("od 6 projekata", app)
        self.assertNotRegex(str(dod["solana"]["hr"]), "za 1 \\$|na godinu stoji")      # a network's number is no price of $1
        self.assertIn("uništava", str(dod["solana"]["hr"]))


class Kartica(Base):
    def test_the_block(self):
        seed(self.db)
        h = S.kartica(PUMP, NOW)
        r = P.jedan(mint=PUMP, now=NOW)
        self.assertIn(f"Manje stoji kod {r['mjesto'] - 1} od {r['od']} projekata.", tekst(h))
        self.assertIn(f"It costs less at {r['mjesto'] - 1} of {r['od']} projects.", tekst(h))
        self.assertIn("To je najmanje od svih 5 projekata.", S.recenica(dict(r, mjesto=1, od=5), "hr"))
        self.assertNotRegex(tekst(h), SAVJET)
        self.assertIn('href="/trziste?v=prihodi#p-pump"', h)

    def test_nobody_else_gets_one(self):
        seed(self.db)
        self.assertEqual(S.kartica("x" * 40, NOW), "")
        self.assertEqual(S.kartica("So11111111111111111111111111111111111111112", NOW), "")     # a network
        self.assertEqual(S.kartica(None, NOW), "")
        with mock.patch.object(P, "jedan", side_effect=RuntimeError("x")), mock.patch("builtins.print"):
            self.assertEqual(S.kartica(PUMP, NOW), "")

    def test_what_to_look_at(self):
        r = {"razdoblje": 90, "smjer": "pada", "skok": False, "ponuda": .2, "zakljucano": False, "drzatelji_stanje": "nista"}
        self.assertEqual(S.oprez(r, "hr"), ["prihod pada", "80\u00a0% tokena još nije na tržištu", "u 90 dana nismo izmjerili ništa za držatelje"])
        self.assertEqual(S.oprez(dict(r, smjer="raste", skok=True, zakljucano=True, drzatelji_stanje="dio"), "en"), ["the growth came from a few days"])
        self.assertEqual(S.oprez(dict(r, smjer="raste", ponuda=None, drzatelji_stanje="nepoznato"), "hr"), [])

    def test_an_old_reading_is_not_compared(self):
        seed(self.db, stari=("pump",))
        t = tekst(S.kartica(PUMP, NOW))
        self.assertIn("pa ga danas ne uspoređujemo", t)
        self.assertNotIn("Manje stoji", t)

    def test_the_first_panel_says_what_it_earned(self):
        seed(self.db)
        r, h = P.jedan(mint=PUMP, now=NOW), tekst(S.vrh(PUMP, NOW))
        self.assertIn("Projekt je u 30 dana zaradio 1,0M $, 100 % više nego u 30 dana prije.", h)
        self.assertIn(tekst(S._drz(r, "hr")), h)
        self.assertIn("The project earned $1.0M in 30 days, 100% more than", h)
        self.assertNotRegex(h, SAVJET)
        self.assertIn("Zadnji podatak o prihodu je od", S.vrh(PUMP, NOW + 9 * D))
        self.assertEqual(S.vrh("x" * 40, NOW), "")


class Mjesta(unittest.TestCase):
    F = {"rast": {f"t{i}": i / 100 for i in range(20)}, "najveci": {f"t{i}": i for i in range(20)}, "dob": {f"t{i}": 100 for i in range(10)}}

    def test_places(self):
        self.assertEqual(OC.mjesta("t19", f=self.F), [("rast", 1, 20), ("najveci", 20, 20)])       # too few have the age
        self.assertEqual(OC.mjesta("t0", f=self.F, ljudi=(3, 40)), [("rast", 20, 20), ("ljudi", 3, 40), ("najveci", 1, 20)])
        self.assertEqual(OC.mjesta("t0", f=self.F, ljudi=(3, O.PRAG["min_skup"] - 1))[1][0], "najveci")
        self.assertEqual(OC.mjesta("namjesten", f=self.F, ljudi=(1, 40)), [])                        # the daily pass refused it
        self.assertEqual(OC.mjesta("t0", f={}), [])

    def test_equal_values_share_a_place(self):
        f = {"dob": {f"t{i}": 5 if i < 3 else 1 for i in range(20)}}
        self.assertEqual([OC.mjesta(f"t{i}", f=f)[0][1] for i in (0, 2, 3)], [1, 1, 4])

    def test_words(self):
        h = OC.mjesta_html([("rast", 1, 20), ("najveci", 20, 20)])
        self.assertIn("najbolje stoji po rastu broja holdera, a najslabije po tome koliko malo drži 10 najvećih.", tekst(h))
        self.assertIn("1 of 20", h)
        self.assertNotRegex(tekst(h), SAVJET)
        self.assertEqual(OC.mjesta_html([]), "")
        self.assertIn("boljoj je polovici", OC.mjesta_html([("rast", 1, 20), ("dob", 2, 20)]))
        self.assertIn("slabijoj je polovici", OC.mjesta_html([("rast", 19, 20), ("dob", 18, 20)]))

    def test_without_databases(self):
        self.assertEqual(T2.za_mjesta(NOW, "/nema/ocjena.db"), {})
        with mock.patch.object(tkotrgujestr.K, "citaj", return_value={"red": {}, "sredina": None, "granice": None}):
            self.assertIsNone(tkotrgujestr.mjesto("x", NOW))
        with mock.patch.object(tkotrgujestr.K, "citaj", return_value={"red": {"a": {"udio": .5}, "b": {"udio": .9}}, "udjeli": [.1, .5, .7]}):
            self.assertEqual(tkotrgujestr.mjesto("a", NOW), (2, 3))
            self.assertIsNone(tkotrgujestr.mjesto("b", NOW))                    # measured, but not on the list


class SvakaStranica(unittest.TestCase):
    def test_places_on_seeded_tokens(self):
        """On the made-up tokens of the score: a refused token is in no comparison, and the numbers are the page's own."""
        from scripts import seed_ocjena as SO
        d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, d, True)
        with mock.patch.dict(os.environ, SO.okolina(d)):
            m = SO.seed(d, NOW)
            SO.seed2(d, NOW)
            j = lambda n: os.path.join(d, n)   # noqa: E731
            p = {"midcap": j("midcap.db"), "dugo": j("dugo.db"), "public": j("public.db"), "kvaliteta": j("kvaliteta.db"), "holderi": j("holderi.db"),
                 "zapis": j("zapis.db"), "tokenstranice": j("tokenstranice.db"), "wallets": j("wallets.db"), "kol_db": j("kol.db"), "moc": j("moc.db"),
                 "kol": j("kol.db"), "insajderi": j("insajderi.db")}
            self.assertEqual(set(T2.putevi()) - set(p), set())
            self.assertTrue(T2.prolaz(NOW, j("ocjena.db"), p, log=lambda *_a, **_k: None))
            f = T2.za_mjesta(NOW, j("ocjena.db"))
            det = T2.detalji(m["VELIKI"], NOW, j("ocjena.db"))
        self.assertNotIn(m["NAMJESTEN"], {x for v in f.values() for x in v})
        self.assertAlmostEqual(f["rast"][m["VELIKI"]], det["holderi"]["n"] / det["holderi"]["p30"] - 1)
        self.assertEqual(OC.mjesta(m["VELIKI"], f=f)[-1][:2], ("dob", 1))
        self.assertEqual(T2.za_mjesta(NOW + 30 * D, j("ocjena.db")), {})           # an old pass gives no places


if __name__ == "__main__":
    unittest.main()
