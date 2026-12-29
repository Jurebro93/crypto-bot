"""28.12.2026.: how many bets would break if the price moved, from real positions (makrosit/likvhl.py, ui/makro_hrpe.py). No network."""
import io
import json
import os
import re
import sqlite3
import sys
import unittest
import urllib.error
from html import unescape
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C, kitovi as K, likvhl as L, tumac as T  # noqa: E402
from tests import prekidaci, test_makrosit_offline as TM  # noqa: E402
from ui import makro_hrpe as U, makrosit as MS  # noqa: E402

NOW, H, D = TM.NOW, 3600, 86400
CIJENA = {"BTC": 50000.0, "ETH": 1500.0, "SOL": 60.0}


def adresa(i):
    return "0x" + f"{i:040x}"


def racun(*poz):
    return {"marginSummary": {"accountValue": "1"}, "assetPositions": [{"type": "oneWay", "position": {
        "coin": c, "szi": str(usd / CIJENA[c]), "positionValue": str(abs(usd)), "liquidationPx": None if liq is None else str(liq)}} for c, usd, liq in poz]}


class Burza:
    """The exchange: accounts 0-9 hold bets, the others hold coins and bet nothing."""

    def __init__(self, zasicena=0, sutnja=()):
        self.stanja = {adresa(i): racun() for i in range(200)}
        self.stanja.update({
            adresa(0): racun(("BTC", 80e6, 45500), ("ETH", -5e6, 1700)),     # breaks 9 % lower
            adresa(1): racun(("BTC", 20e6, 47600)),                          # 4.8 % lower
            adresa(2): racun(("BTC", 30e6, 30000)),                          # 40 % lower: too far for the ladder
            adresa(3): racun(("BTC", 10e6, None)),                           # so well covered that it has no such price
            adresa(4): racun(("BTC", -60e6, 54000)),                         # a short, 8 % higher
            adresa(5): racun(("BTC", -5e6, 49000)),                          # a short whose price is already past: being closed now
            adresa(6): racun(("BTC", 5e4, 49900)),                           # too small to be one of the largest
            adresa(7): racun(("ETH", 40e6, 1350)), adresa(8): racun(("SOL", 7e6, 20))})
        self.pitanja, self.zasicena, self.sutnja = [], zasicena, set(sutnja)

    def __call__(self, body):
        self.pitanja.append(body)
        if body["type"] == "metaAndAssetCtxs":
            return [{"universe": [{"name": c} for c in CIJENA]}, [{"midPx": str(p), "markPx": "1", "openInterest": str(4e8 / p)} for p in CIJENA.values()]]
        if self.zasicena:
            self.zasicena -= 1
            raise urllib.error.HTTPError("x", 429, "Too Many Requests", {}, None)
        if body["user"] in self.sutnja:
            raise OSError("ne odgovara")
        return self.stanja[body["user"]]


def ljestvica(n=200):
    red = [{"ethAddress": adresa(i), "accountValue": str(1e6 - i), "windowPerformances": [["day", {"vlm": "1"}], ["month", {"pnl": "0", "roi": "0", "vlm": str(i)}]]} for i in range(n)]
    return io.BytesIO(json.dumps({"leaderboardRows": red}).encode())


class Osnova(unittest.TestCase):
    def setUp(self):
        self.con = C.connect(":memory:")
        self.addCleanup(self.con.close)
        self.spavanja = []

    def posao(self, burza, now=NOW, noc=True):
        return L.posao(now, self.con, burza, self.spavanja.append, noc, None, ljestvica)


class Citanje(Osnova):
    def test_prvi_put_bira_pa_cita(self):
        b = Burza()
        self.assertEqual(self.posao(b, noc=False), {"izbor": "ok", "karta": "ok"})
        a = json.loads(self.con.execute("SELECT v FROM kv WHERE k=?", (L.IZBOR_KV,)).fetchone()[0])
        self.assertEqual(a["a"], sorted(adresa(i) for i in (0, 1, 2, 3, 4, 5, 7, 8)))        # who bets, not who is rich
        b2 = Burza()
        self.assertEqual(self.posao(b2, NOW + H, noc=False), {"karta": "ok"})
        self.assertEqual(len(b2.pitanja), 9)                                                  # eight accounts and the prices
        self.assertEqual(self.posao(Burza(), NOW + 21 * H, noc=False), {"karta": "ok"})       # due, but not at night
        self.assertIn("izbor", self.posao(Burza(), NOW + 22 * H))

    def test_zbroj(self):
        self.posao(Burza())
        x = C.latest(self.con, "hl_karta")[1]["coini"]["BTC"]
        self.assertEqual(x["dolje"], {"5": [20000000, 1], "10": [100000000, 2], "20": [100000000, 2]})
        self.assertEqual(x["gore"], {"5": [0, 0], "10": [60000000, 1], "20": [60000000, 1]})
        self.assertEqual((x["l_usd"], x["l_n"], x["s_usd"], x["s_n"]), (140e6, 4, 65e6, 2))
        self.assertEqual(x["naj"], [["dolje", 80000000, 45500.0], ["dolje", 20000000, 47600.0], ["gore", 60000000, 54000.0]])
        self.assertEqual(x["px"], 50000.0)                                                     # between its own best orders, never the mark price
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM hlk_h").fetchone()[0], 3)

    def test_adresa_ne_izlazi(self):
        self.posao(Burza())
        with prekidaci.sve(novo=("likvidacije",)):
            sve = json.dumps(C.latest(self.con, "hl_karta")[1]) + str(self.con.execute("SELECT * FROM hlk_h").fetchall())
        self.assertNotRegex(sve, r"0x[0-9a-f]{6}")

    def test_zauzeta_burza_se_ceka_a_ne_navaljuje(self):
        self.posao(Burza())
        self.spavanja.clear()
        self.assertEqual(self.posao(Burza(zasicena=1), NOW + H, noc=False), {"karta": "ok"})
        self.assertIn(60, self.spavanja)
        self.spavanja.clear()
        r = self.posao(Burza(zasicena=10 ** 6), NOW + 2 * H, noc=False)
        self.assertIn("javilo se 0", r["karta"])
        self.assertEqual(self.spavanja.count(60), 2)

    def test_pola_odgovora_ne_postaje_manji_zbroj(self):
        self.posao(Burza())
        prije = C.latest(self.con, "hl_karta")
        self.assertIn("javilo se 6 od 8", self.posao(Burza(sutnja=(adresa(0), adresa(4))), NOW + H, noc=False)["karta"])
        self.assertEqual(C.latest(self.con, "hl_karta"), prije)

    def test_los_izbor_ne_brise_stari(self):
        self.posao(Burza())
        a = self.con.execute("SELECT v FROM kv WHERE k=?", (L.IZBOR_KV,)).fetchone()
        r = self.posao(Burza(sutnja=[adresa(i) for i in range(20, 200)]), NOW + D)
        self.assertIn("javilo se", r["izbor"])
        self.assertEqual(self.con.execute("SELECT v FROM kv WHERE k=?", (L.IZBOR_KV,)).fetchone(), a)

    def test_ugasen_izvor_se_ne_pita(self):
        b = Burza()
        with prekidaci.samo(hyperliquid={"dohvat": 0}):
            self.assertEqual(self.posao(b), {})
        self.assertEqual(b.pitanja, [])


class JedanPopis(Osnova):
    """The list of 40 MB is loaded once a day, by kitovi.py; the choice of this block is made out of the same loading (28.12.)."""
    KAND = (20, 20, 40)

    def setUp(self):
        super().setUp()
        p = mock.patch.object(L, "KAND", self.KAND)
        p.start()
        self.addCleanup(p.stop)
        self.skinuto = 0

    def skini(self):
        self.skinuto += 1
        return ljestvica()

    def izbor(self, now, stream_fn=None):
        self.con.execute("DELETE FROM kv WHERE k=?", (L.IZBOR_KV,))              # due again
        dnevnik = []
        r = L.posao(now, self.con, Burza(), lambda s: None, True, dnevnik.append, stream_fn or self.skini)
        self.assertEqual(r, {"izbor": "ok", "karta": "ok"})
        return json.loads(self.con.execute("SELECT v FROM kv WHERE k=?", (L.IZBOR_KV,)).fetchone()[0]), dnevnik[-1]

    def kopija(self, v=None):
        if v is not None:
            self.con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (K.KAND_KV, v))
        r = self.con.execute("SELECT v FROM kv WHERE k=?", (K.KAND_KV,)).fetchone()
        return r and r[0]

    def test_drugi_uzima_ono_sto_je_prvi_ucitao(self):
        bez, dnevnik = self.izbor(NOW)
        self.assertEqual(self.skinuto, 1)
        self.assertIn("popis računa preuzet", dnevnik)
        a, svjeze = K.addresses(self.con, NOW, ljestvica)
        self.assertTrue(svjeze)
        self.assertEqual(a, K.leaderboard_top(ljestvica()))                         # its own 120 are the same as before
        self.assertEqual(json.loads(self.kopija())["a"], K.leaderboard_top(ljestvica(), *self.KAND))
        for h in (0, 5, 23):
            s, dnevnik = self.izbor(NOW + h * H)
            self.assertEqual((s["a"], s["od"]), (bez["a"], bez["od"]))
            self.assertIn("izbor ok, karta ok", dnevnik)
            self.assertIn("bez novog preuzimanja", dnevnik)
        self.assertEqual(self.skinuto, 1)

    def test_bez_dobre_kopije_ucita_se_kao_prije(self):
        K.addresses(self.con, NOW, ljestvica)
        dobra = json.loads(self.kopija())
        bez = K.leaderboard_top(ljestvica(), *self.KAND)
        losa = {"dan stara": (dobra, NOW + D), "iz budućnosti": ({**dobra, "ts": NOW + H}, NOW), "prazna": ({**dobra, "a": []}, NOW), "pola popisa": ({**dobra, "a": dobra["a"][:20]}, NOW),
                "drugi brojevi": ({**dobra, "kand": [10, 30, 40]}, NOW), "bez vremena": ({"a": dobra["a"], "kand": dobra["kand"]}, NOW), "nije popis": ([1, 2], NOW), "ništa": (None, NOW)}
        for ime, (v, now) in losa.items():
            with self.subTest(ime):
                self.skinuto = 0
                self.kopija(json.dumps(v))
                s, dnevnik = self.izbor(now)
                self.assertEqual((self.skinuto, s["od"]), (1, len(bez)))
                self.assertIn("popis računa preuzet", dnevnik)
        self.kopija("{ovo nije json")
        self.izbor(NOW)
        self.con.execute("DELETE FROM kv WHERE k=?", (K.KAND_KV,))
        self.izbor(NOW)
        self.assertEqual(self.skinuto, 3)

    def test_pola_ucitanog_popisa_nije_kopija(self):
        """A connection that breaks in the middle raises nothing: it looks like a shorter list. The whales keep reading what came, as before; nobody else takes it for the whole."""
        sve = ljestvica().read()
        a, _ = K.addresses(self.con, NOW, lambda: io.BytesIO(sve[:len(sve) * 3 // 4]))
        self.assertEqual(a, K.leaderboard_top(io.BytesIO(sve[:len(sve) * 3 // 4])))
        self.assertIsNone(self.kopija())
        K.addresses(self.con, NOW + D, ljestvica)
        jucer = self.kopija()
        K.addresses(self.con, NOW + 2 * D, lambda: io.BytesIO(sve[:-2]))              # only the end is missing
        self.assertEqual(self.kopija(), jucer)
        K.addresses(self.con, NOW + 3 * D, lambda: ljestvica(39))                     # whole, but not as many accounts as the choice wants
        self.assertEqual(self.kopija(), jucer)
        self.izbor(NOW + 3 * D)
        self.assertEqual(self.skinuto, 1)

    def test_kraj_popisa_na_stvarnom_obliku(self):
        sve = TM.fx("hl_leaderboard.json")
        n = len(json.loads(sve)["leaderboardRows"])
        for chunk in (37, 1 << 18):
            (uski, siri), cijela = K.leaderboard_izbori(io.BytesIO(sve), ((2, 2, 4), (n, n, n)), chunk)
            self.assertEqual((uski, len(siri), cijela), (K.leaderboard_top(io.BytesIO(sve), 2, 2, 4), n, True))
        self.assertEqual([len(K.leaderboard_top(ljestvica(), v, m, n)) for v, m, n in ((5, 5, 100), (5, 5, 7), (0, 5, 9), (5, 0, 9))], [10, 7, 5, 5])      # never more than asked for
        for i in range(0, len(sve.rstrip()), 3):
            self.assertFalse(K.leaderboard_izbori(io.BytesIO(sve[:i]), ((2, 2, 4),))[1], i)

    def test_popis_ne_moze_srusiti_kitove(self):
        with mock.patch.object(K, "spremi_kandidate", side_effect=RuntimeError("x")):
            a, svjeze = K.addresses(self.con, NOW, ljestvica)
        self.assertEqual((len(a), svjeze), (120, True))


class Provjera(Osnova):
    def test_prije_60_dana_ne_kaze_nista(self):
        self.con.executescript(L.SCHEMA)
        dn, up = json.dumps({"10": [5, 1]}), json.dumps({"10": [9, 1]})
        for d in range(45):
            self.con.execute("INSERT INTO hlk_h VALUES (?,?,?,?,?,?,?,?,?,?,?)", (NOW - d * D, "BTC", 50000 + d, 1, 1, 1, 1, 1, 1, dn, up))
        p = L.provjera(self.con)
        self.assertEqual(p["razine"]["BTC|3"], "premalo")
        self.assertEqual(p["dana"], 45)

    def test_izmjerena_datoteka(self):
        h = L.povijest()
        self.assertEqual(h["_iz"], ["hyperliquid"])
        for c in L.COINS:
            self.assertEqual(h["coini"][c]["razina"], "nema")
            self.assertGreater(h["coini"][c]["trenutaka"], 4000)


class Stranica(Osnova):
    def M(self, burza=None):
        self.posao(burza or Burza())
        return {"now": NOW, "mjesto": "app", "hrpe": dict(C.latest(self.con, "hl_karta")[1], ts=NOW)}

    @staticmethod
    def tekst(html):
        return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script).*?</\1>", " ", html)))).replace("\u00a0", " ")

    def test_zakljucak_prije_brojki(self):
        t = self.tekst(U.html("hr", self.M()))
        self.assertIn("Od najvećih oklada na jednoj velikoj burzi veći bi dio propao da Bitcoin padne 10 % (100 mil. $) nego da naraste 10 % (60 mil. $).", t)
        self.assertIn("Te su oklade većinom na rast: 140 mil. $ na rast i 65 mil. $ na pad.", t)
        self.assertIn("To ne govori kamo ide cijena. Provjerili smo unatrag, na procijenjenim okladama: cijena nije češće nego slučajno išla na stranu na kojoj bi ih propalo više.", t)
        self.assertIn("Kad je cijena u 3 dana došla do jedne od njih, prvo je došla do veće u 49 od 100 slučajeva, a toliko bi ih bilo i slučajno.", t)
        self.assertIn("procijenili iz trgovanja", t)                                          # what was checked is an estimate, and the page says so
        self.assertLess(t.index("Od najvećih"), t.index("naraste 20 %"))
        self.assertLess(t.index("To ne govori kamo"), t.index("naraste 20 %"))                 # no picture of the piles before this sentence
        self.assertIn("Drže oko 51 % svih oklada na Bitcoin ondje", t)
        self.assertIn("Oklada na rast, 80 mil. $: propala bi na oko 45.500 $ (-9 %).", t)
        self.assertIn("Cijenu na kojoj bi oklada propala procjenjuje burza.", t)               # 86 to 99 % of these bets share their money with the account's other bets
        e = self.tekst(U.html("en", self.M()))
        self.assertIn("Of the largest bets on one large exchange, a larger part would fail if Bitcoin fell 10% ($100M) than if it rose 10% ($60M).", e)
        self.assertNotRegex(e, r"[čćžšđ]")
        self.assertNotIn("\u00a0$", U.html("en", self.M()))                                   # in English the sign stands before the number: nothing to hold together

    def test_uz_grafove_cijelog_trzista(self):
        """The block stands under charts with sums of the whole market: the heading says that this is one exchange, and "account" there is one on X, so here bets are counted."""
        for lang, jedna, racun in (("hr", "na jednoj burzi", r"\d račun"), ("en", "on one exchange", r"\d account")):
            for retku in (True, False):
                h = U.html(lang, self.M(), "g-hrpe", u_retku=retku)
                naslov = re.search(r"<h([23])[^>]* id=g-hrpe>(.*?)</h\1>", h)
                self.assertEqual(naslov[1], "3" if retku else "2")
                self.assertTrue(naslov[2].endswith(jedna), naslov[2])
                self.assertNotRegex(self.tekst(h), r"(?i)hyperliquid")                         # its name stands only among the public page's sources
                self.assertNotRegex(self.tekst(h), racun)
        self.assertIn("100 mil. $ 2 oklade", self.tekst(U.html("hr", self.M())))
        self.assertIn("60 mil. $ 1 oklada", self.tekst(U.html("hr", self.M())))
        self.assertIn(U.TX["hr"]["uvod"], self.tekst(U.html("hr", self.M())))
        self.assertNotIn(U.TX["hr"]["uvod"], self.tekst(U.html("hr", self.M(), uvod=False)))

    def test_bez_skripte_stoje_svi(self):
        h = U.html("hr", self.M())
        self.assertEqual(re.findall(r"<div class=hrp-c data-c=(\w+)( hidden)?>", h), [("BTC", ""), ("ETH", " hidden"), ("SOL", " hidden")])
        self.assertIn("<noscript><style>.hrp-b{display:none}.hrp-c[hidden]{display:block}</style></noscript>", h)

    def test_strana_ima_svoju_boju(self):
        """Up are the bets on a fall, down those on a rise, in the colours the charts above give them (ui/makrosit.CSS: --ms-long, --ms-short)."""
        for lang in ("hr", "en"):
            h, t = U.html(lang, self.M()), U.TX[lang]
            redci = re.findall(r"<li class=(hrp-up|hrp-dn)><span>(.*?)</span>", h)[:6]
            self.assertEqual([(c, unescape(w).replace("\u00a0", " ")) for c, w in redci], [("hrp-up", t["naraste"].format(k=k)) for k in (20, 10, 5)] + [("hrp-dn", t["padne"].format(k=k)) for k in (5, 10, 20)])
            self.assertEqual(re.findall(r"<li class='hrp-n (hrp-up|hrp-dn)'><i aria-hidden=true></i>(.*?)</li>", h)[:2], [("hrp-up", t["n_gore"]), ("hrp-dn", t["n_dolje"])])
        self.assertIn("oklade na pad", U.TX["hr"]["n_gore"])
        for c, boja in (("up", "short"), ("dn", "long")):
            self.assertIn(f".hrp-{c} i b{{background:var(--ms-{boja})}}", U.CSS)
            self.assertIn(f".hrp-n.hrp-{c} i{{background:var(--ms-{boja})}}", U.CSS)

    def test_nista_nema_stupac(self):
        h = U.html("hr", self.M())
        red = re.findall(r"<li class=hrp-(?:up|dn)><span>(.*?)</span><i>(.*?)</i><span>(.*?)</span></li>", h)[:6]
        self.assertEqual([(bool(b), "ništa" in v) for _i, b, v in red], [(True, False), (True, False), (False, True), (True, False), (True, False), (True, False)])

    def test_veci_dio_je_veci_iznos_a_ne_vise_oklada(self):
        """One bet of 100 million weighs more than eight of five: the sentence may not say "more bets"."""
        x = {"dolje": {"10": [100e6, 1]}, "gore": {"10": [40e6, 8]}}
        self.assertIn("veći bi dio propao da Bitcoin padne", U.zakljucak("hr", "BTC", x).replace("\u00a0", " "))
        self.assertIn("a larger part would fail if Bitcoin fell", U.zakljucak("en", "BTC", x))

    def test_cijena_na_tri_znamenke(self):
        self.assertEqual([U._oko(p, "hr") for p in (48639.5, 1542.55, 999.6, 152.4, 59.09, 7.234)], ["48.600 $", "1.540 $", "1.000 $", "152 $", "59,1 $", "7,23 $"])
        self.assertEqual([U._oko(p, "en") for p in (48639.5, 59.09)], ["$48,600", "$59.1"])

    def test_solana_je_zenskog_roda_a_prazno_se_kaze(self):
        x = self.M()["hrpe"]["coini"]
        self.assertIn("those worth $40M in all would fail if Ethereum fell 10%. If it rose 10%, none would.", U.zakljucak("en", "ETH", x["ETH"]))
        self.assertEqual(U.zakljucak("hr", "SOL", x["SOL"]).replace("\u00a0", " "), "Nijedna od najvećih oklada na jednoj velikoj burzi ne bi propala kad bi se cijena Solane pomaknula do 10 %.")
        self.assertIn("propale bi one vrijedne ukupno 5 mil. $ da Solana padne 10 %. Da naraste 10 %, ne bi propala nijedna.", U.zakljucak("hr", "SOL", {**x["SOL"], "dolje": {"10": [5e6, 1]}}).replace("\u00a0", " "))
        self.assertIn("propale bi one vrijedne ukupno 40 mil. $ da Ethereum padne 10 %. Da naraste 10 %, ne bi propala nijedna.", U.zakljucak("hr", "ETH", x["ETH"]).replace("\u00a0", " "))
        jednako = {"dolje": {"10": [50e6, 2]}, "gore": {"10": [45e6, 2]}}
        self.assertIn("propao bi otprilike jednak dio da Bitcoin padne", U.zakljucak("hr", "BTC", jednako).replace("\u00a0", " "))
        self.assertIn("about the same part would fail whether Bitcoin fell 10% ($50M) or rose 10% ($45M).", U.zakljucak("en", "BTC", jednako))
        for lang, sto in (("hr", "jednoj velikoj burzi"), ("en", "one large exchange")):                 # beside sums of the whole market: never without whose bets these are
            for y in (*x.values(), jednako, {"dolje": {"10": [0, 0]}, "gore": {"10": [5e6, 1]}}):
                self.assertIn(sto, U.zakljucak(lang, "BTC", y))

    def test_drugi_ishod_provjere_trazi_druge_rijeci(self):
        """The sentence "chance alone would give the same" belongs to the result "no link" alone: with any other result it is not said until somebody writes the right one."""
        h = L.povijest()
        drugi = {**h, "coini": {**h["coini"], "BTC": {**h["coini"]["BTC"], "razina": "naznaka"}}}
        m = self.M()
        self.assertIn("ne govori kamo ide cijena", U.smjer("hr", "BTC", m)[0])
        with mock.patch.object(L, "povijest", return_value=drugi):
            self.assertEqual(U.smjer("hr", "BTC", m), ("", ""))
            self.assertIn("ne govori kamo ide cijena", U.smjer("hr", "ETH", m)[0])
            self.assertNotIn(U.TX["hr"]["kako"], U._coin("hr", "BTC", m["hrpe"]["coini"]["BTC"], m, True))

    def test_moze_stajati_uz_drugi_blok(self):
        m = self.M()
        self.assertIn("id=g-likv>", U.html("hr", m))
        h = U.html("hr", m, "g-hrpe")
        self.assertIn("id=g-hrpe>", h)
        self.assertNotIn("g-likv", h)                                                   # two blocks, two anchors

    def test_nigdje_savjeta_ni_uzroka(self):
        for lang in ("hr", "en"):
            t = self.tekst(U.html(lang, self.M())).lower()
            for x in ("kupi", "prodaj", "zbog", "because", "buy ", "sell ", "privlač", "magnet"):
                self.assertNotIn(x, t)

    def test_nova_umjesto_stare_karte(self):
        put = os.path.join(TM.tempfile.mkdtemp(), "m.db")
        con = C.connect(put)
        L.posao(NOW, con, Burza(), lambda s: None, True, None, ljestvica)
        con.close()
        with prekidaci.sve():
            self.assertNotIn("hrpe", T.snapshot(NOW, put, "", "app"))
        with prekidaci.sve(novo=("likvidacije",)):
            m = T.snapshot(NOW, put, "", "app")
            self.assertIn("hrpe", m)
            self.assertNotIn("likv", m)
            self.assertNotIn("hrpe", T.snapshot(NOW + 3 * H, put, "", "app"))                 # a reading of three hours ago is not "now"
        with prekidaci.samo(novo=("likvidacije",), hyperliquid={"javno": 0}):
            self.assertNotIn("hrpe", T.snapshot(NOW, put, "", "javno"))
        self.assertTrue(hasattr(MS, "body_html"))


if __name__ == "__main__":
    unittest.main()
