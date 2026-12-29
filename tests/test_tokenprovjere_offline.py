"""22.12.2026, offline: the three checks on the app's token page (ui/tokenprovjere, topcheck/promet, topcheck/jupred).

  - traffic: flagged, real and silent cases by the rules of topcheck/safety; a crash is never told as circular volume;
    another check's warning is never contradicted; one row a token a day, bounded, the price a day later;
  - round trip: what is sent to Jupiter, cache, one at a time, the hour's caps, 429 and its back-off, the queue shared
    with run_top.py across processes, no route, impossible answers, no transaction anywhere;
  - new high: what $100 became, only for a comparable healthy token, never a forecast (kvaliteta/vrh_tablica.json);
  - trading on Solana back at its record: the same, one past rise, separate (kvaliteta/volumen_tablica.json);
  - namesake: after the page, never in it; a second visitor waits for the running look-up; failures are silent;
  - the page and the two endpoints: both languages, no limits in the text, login, Origin and form token.

    python3 -m unittest tests.test_tokenprovjere_offline
"""
import email.message
import importlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from event_calendar import http  # noqa: E402
from league import namesake  # noqa: E402
from topcheck import jupred as J, promet as P, safety, store  # noqa: E402
from ui import i18n, tokenprovjere as TP  # noqa: E402
from tests import prekidaci  # noqa: E402

def setUpModule():
    """28.12.: these tests speak of the blocks as they were before a word of makrosit/izvori.json was flipped; the new ones have tests of their own. So they do not run with the real file."""
    global _STANJE
    _STANJE = prekidaci.sve(novo=("signali",))
    _STANJE.start()


def tearDownModule():
    _STANJE.stop()

MINT = "Q9CzZ4iT5XTkrMq18opv2WB1PFEmtu7yJZ1Sr4sTpump"
VELIKI = "GtDZKAqvMZMnti46ZewMiXCa4oXF4bZxwQPoKzXPFxZn"
NOW = 1_797_000_000
LIMITI = re.compile(r"granic|limit|threshold|wash|/100", re.I)


def par(liq=60_000, h1=(120, 100, 9_000.0), h24=(1500, 1400, 120_000.0), chg=None, mint=MINT, cijena="0.0004", mcap=400_000):
    return {"baseToken": {"address": mint, "symbol": "FROG", "name": "Giga Frog"}, "chainId": "solana",
            "priceUsd": cijena, "marketCap": mcap, "liquidity": {"usd": liq} if liq is not None else None,
            "txns": {"h1": {"buys": h1[0], "sells": h1[1]}, "h24": {"buys": h24[0], "sells": h24[1]}},
            "volume": {"h1": h1[2], "h24": h24[2]}, "priceChange": chg or {"h1": 3, "h6": 5, "h24": 10}}


class Promet(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.db = os.path.join(self.d, "topcheck.db")
        store.connect(self.db).close()

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_the_same_rules_as_the_safety_check(self):
        for p in (par(), par(h1=(100, 90, 1.6e6)), par(h24=(9, 9, 13e6)), par(h1=(200, 200, 9e3), h24=(2000, 2000, 1e5)),
                  par(h1=(400, 300, 2_000.0)), par(h1=(0, 0, 0.0)), None):
            st, _k, text = safety.pair_volume(p)
            self.assertEqual(safety.volume_check(p), (st, text))

    def test_verdicts(self):
        for p, ocjena, vrsta in (
                (par(), "stvaran", ""),
                (par(h1=(100, 90, 1.8e6)), "vrti", "sat"),
                (par(h24=(900, 900, 15e6)), "vrti", "dan"),
                (par(h1=(200, 200, 9e3), h24=(2000, 2000, 1e5)), "vrti", "par"),
                (par(h1=(400, 300, 2_000.0)), "vrti", "sitno"),
                (par(h1=(3, 2, 90.0)), "nejasno", ""),                      # too few trades to call it real
                (par(liq=None), "nejasno", ""),                             # still on its curve: nothing to compare with
                (par(h1=(0, 0, 0.0), h24=(0, 0, 0.0)), "nejasno", "")):
            o = P.ocijeni(p)
            self.assertEqual((o["ocjena"], o["vrsta"]), (ocjena, vrsta))
        self.assertIsNone(P.ocijeni(None))

    def test_a_crash_is_not_circular_volume(self):
        for ch in ({"h24": -99.5}, {"h1": 16, "h6": -99.9}, {"h1": -71}):
            self.assertEqual(P.ocijeni(par(liq=1_200, h24=(900, 700, 587_000.0), h1=(1, 1, 5.0), chg=ch))["ocjena"], "nejasno")
        self.assertEqual(P.ocijeni(par(h1=(400, 300, 2_000.0), chg={"h24": -80}))["ocjena"], "vrti")   # tiny trades stay

    def test_never_contradicts_another_check(self):
        top = {"safety": {"checks": {"volumen": ["warn", "x"]}}}
        self.assertEqual(P.ocijeni(par(), top)["ocjena"], "nejasno")
        self.assertEqual(P.ocijeni(par(), None, 50)["ocjena"], "nejasno")
        self.assertEqual(P.ocijeni(par(), {"safety": {"checks": {"volumen": ["ok", "x"]}}}, 5)["ocjena"], "stvaran")

    def rows(self):
        con = sqlite3.connect(self.db)
        try:
            return con.execute("SELECT token, ocjena, cijena, ts24, cijena24 FROM promet_ocjena ORDER BY ts").fetchall()
        finally:
            con.close()

    def test_one_row_a_day_and_bounded(self):
        o = P.ocijeni(par())
        self.assertTrue(P.zapisi(MINT, par(), o, NOW, self.db))
        self.assertFalse(P.zapisi(MINT, par(), {**o, "ocjena": "vrti"}, NOW + 60, self.db))    # the first one stays
        self.assertFalse(P.zapisi(VELIKI, par(cijena=None), o, NOW, self.db))                 # no price, no measurement
        self.assertEqual([r[:3] for r in self.rows()], [(MINT, "stvaran", 0.0004)])
        with mock.patch.object(P, "KEEP_N", 3):
            for i in range(1, 6):
                P.zapisi(MINT, par(), o, NOW + i * 86400, self.db)
        self.assertEqual(len(self.rows()), 3)
        P.zapisi(MINT, par(), o, NOW + 200 * 86400, self.db)
        self.assertEqual(len(self.rows()), 1)

    def test_never_creates_the_database(self):
        p = os.path.join(self.d, "nema.db")
        self.assertFalse(P.zapisi(MINT, par(), P.ocijeni(par()), NOW, p))
        self.assertEqual((P.popuni(NOW, p), P.usporedi(p), os.path.exists(p)), (0, {}, False))

    def test_the_price_a_day_later(self):
        P.zapisi(MINT, par(), {"ocjena": "vrti", "vrsta": "sat"}, NOW, self.db)
        P.zapisi(VELIKI, par(), {"ocjena": "stvaran", "vrsta": ""}, NOW, self.db)
        zvano = []

        def dohvat(_c, adrese):
            zvano.append(adrese)
            return [par(mint=VELIKI, cijena="0.0006")]
        self.assertEqual(P.popuni(NOW + 23 * 3600, self.db, dohvat), 0)                  # not due yet
        self.assertEqual(P.popuni(NOW + 31 * 3600, self.db, dohvat), 0)                  # too late: never a wrong hour
        self.assertEqual(zvano, [])
        self.assertEqual(P.popuni(NOW + 25 * 3600, self.db, lambda *_a: []), 0)          # an empty answer kills nobody
        self.assertEqual(P.popuni(NOW + 25 * 3600, self.db, dohvat), 2)
        self.assertEqual(P.popuni(NOW + 25 * 3600, self.db, dohvat), 0)
        self.assertEqual(len(zvano), 1)
        u = P.usporedi(self.db)
        self.assertEqual((u["vrti"]["nestalo"], u["vrti"]["pola"]), (1, 1.0))
        self.assertAlmostEqual(u["stvaran"]["medijan"], 0.5)

    def test_page_view_writes_in_the_background_once(self):
        with mock.patch.object(store, "DB", self.db), mock.patch.object(P, "_VIDEN", {}), \
                mock.patch.object(P, "_ZADNJE", [NOW + 0.0]):
            t = P.zabiljezi(MINT, par(), P.ocijeni(par()), NOW)
            t.join(5)
            self.assertIsNone(P.zabiljezi(MINT, par(), P.ocijeni(par()), NOW + 5))
        self.assertEqual(len(self.rows()), 1)

    def test_text(self):
        with mock.patch.object(P, "zabiljezi"):
            for p, hr, en in ((par(), "Promet izgleda stvaran.", "The trading looks real."),
                              (par(h1=(100, 90, 1.8e6)), "Promet se vrti u krug.", "The volume goes round"),
                              (par(h1=(400, 300, 2_000.0)), "Promet izgleda umjetno.", "The trading looks artificial.")):
                h = TP.promet_html(MINT, p)
                for x in (hr, en, "ne vidimo tko trguje", "do not see who is trading"):
                    self.assertIn(x, h)
                self.assertIsNone(LIMITI.search(h))
            self.assertIn(">Promet se vrti u krug.</b> U zadnjem satu protrgovano je oko 30 puta", TP.promet_html(MINT, par(h1=(100, 90, 1.8e6))))
            self.assertEqual(TP.promet_html(MINT, par(h1=(1, 1, 5.0))), "")
            self.assertEqual(TP.promet_html(MINT, None), "")
        with mock.patch.object(P, "ocijeni", side_effect=RuntimeError("x")), mock.patch("builtins.print"):
            self.assertEqual(TP.promet_html(MINT, par()), "")


class Jupiter:
    """A stand-in for event_calendar.http.get_json: a pool that takes 10 % on each side."""

    def __init__(self, *greske, udio=0.9):
        self.greske, self.udio, self.urls = list(greske), udio, []

    def __call__(self, url, **kw):
        self.urls.append(dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)))
        g = self.greske.pop(0) if self.greske else None
        if isinstance(g, int):
            raise urllib.error.HTTPError(url, g, "x", email.message.Message(), None)
        if isinstance(g, Exception):
            raise g
        if g is not None:
            return g
        return {"outAmount": str(int(int(self.urls[-1]["amount"]) * self.udio))}


class Natrag(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        J._MEM.clear()
        J._PO.clear()
        self.spava = []
        for p in (mock.patch.object(http, "GATE_DIR", self.d), mock.patch.object(J.time, "sleep", self.spava.append),
                  mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.d)
        self.addCleanup(J._MEM.clear)
        self.addCleanup(J._PO.clear)

    def pitaj(self, jup, *a, **kw):
        with mock.patch.object(http, "get_json", jup):
            return J.natrag(*a, **kw)

    def test_round_trip_in_dollars(self):
        jup = Jupiter()
        r = self.pitaj(jup, MINT, 500, "Ana")
        self.assertEqual((r["stanje"], round(r["natrag"])), ("ok", 405))
        self.assertEqual([(u["inputMint"], u["outputMint"], u["amount"]) for u in jup.urls],
                         [(J.USDC, MINT, "500000000"), (MINT, J.USDC, "450000000")])
        self.pitaj(jup, MINT, 500, "Marko")
        self.assertEqual(len(jup.urls), 2)                      # the minute's cache
        self.pitaj(jup, MINT, 500, "Ana", now=time.time() + J.TTL_S + 1)
        self.assertEqual(len(jup.urls), 4)

    def test_bad_input_makes_no_call(self):
        jup = Jupiter()
        for m, i in ((MINT, 250), (MINT, 0), ("0x" + "a" * 40, 100), ("", 100), (None, 100), (J.WSOL, 100), (J.USDC, 100),
                     (MINT + "&x=1", 100)):
            self.assertEqual(self.pitaj(jup, m, i)["stanje"], "neispravno")
        self.assertEqual(jup.urls, [])

    def test_answers_that_are_no_number(self):
        for greske, stanje in (([400], "nema_kupnje"), ([None, 400], "nema_prodaje"), ([{"outAmount": "0"}], "nema_kupnje"),
                               ([TimeoutError()], "greska"), ([None, 500], "greska"), ([[]], "greska"),
                               ([None, {"outAmount": "900000000"}], "greska")):     # more back than paid
            J._MEM.clear()
            self.assertEqual(self.pitaj(Jupiter(*greske), MINT, 500)["stanje"], stanje, greske)
            with open(os.path.join(self.d, "jupiter-ponude"), "w"):
                pass
        self.assertNotIn((MINT, 500), J._MEM)                   # a failure is not kept

    def test_429_stops_the_visitors_longer_each_time(self):
        jup = Jupiter(429)
        self.assertEqual(self.pitaj(jup, MINT, 100)["stanje"], "zauzet")
        self.assertEqual(self.pitaj(jup, MINT, 100)["stanje"], "zauzet")
        self.assertEqual(len(jup.urls), 1)                      # the second one did not ask
        t = time.time()
        for sek in (120, 240, 480, 900, 900):
            J.odbijen(t)
            t += sek - 1
            self.assertIsNone(J.mjesto(1, 6, t))
            t += 2
            self.assertIsNotNone(J.mjesto(1, 6, t))
        J.proslo()
        J.odbijen(t)
        self.assertIsNotNone(J.mjesto(1, 6, t + 61))            # after an answer it starts from a minute again

    def pauza(self, t):
        return round(J._stanje(lambda st: (st, st))[1] - t)

    def test_refusals_days_apart_are_not_in_a_row(self):
        for i in range(4):
            J.odbijen(NOW + i * 86400)
            self.assertEqual(self.pauza(NOW + i * 86400), 60)
        J.odbijen(NOW + 3 * 86400 + 61)                         # right after the pause: still the same row
        self.assertEqual(self.pauza(NOW + 3 * 86400 + 61), 120)

    def test_an_answer_to_run_top_ends_the_row(self):
        import run_top
        zovi = lambda: run_top._jup({"inputMint": "a", "outputMint": "b", "amount": 5})  # noqa: E731
        for odgovor in ((), (400,)):                            # "no route" is an answer too
            J.odbijen()
            J.odbijen()
            with mock.patch.object(http, "get_json", Jupiter(*odgovor)):
                zovi()
            self.assertEqual(J._stanje(lambda st: (st, st))[2], 0)
        J.odbijen()
        with mock.patch.object(http, "get_json", Jupiter(500)):
            self.assertIsNone(zovi())
        self.assertEqual(J._stanje(lambda st: (st, st))[2], 1)  # a broken server is not an answer

    def test_never_more_back_than_paid(self):
        for udio, stanje, natrag in ((1.0, "ok", 500), (1.003, "ok", 500), (1.04, "greska", None), (1.2, "greska", None)):
            J._MEM.clear()
            jup = Jupiter({"outAmount": "7"}, {"outAmount": str(int(500e6 * udio))})
            with mock.patch.object(J, "mjesto", return_value=0.0):
                r = self.pitaj(jup, MINT, 500)
            self.assertEqual((r["stanje"], r.get("natrag")), (stanje, natrag), udio)

    def test_a_trickling_answer_is_given_up(self):
        pusti, urls = threading.Event(), []
        self.addCleanup(pusti.set)
        self.addCleanup(J._VISI.clear)

        def kaplje(url, **_kw):
            urls.append(url)
            pusti.wait(20)
            return {"outAmount": "5"}
        t0 = time.monotonic()
        with mock.patch.object(J, "UKUPNO_S", 0.1), mock.patch.object(J, "mjesto", return_value=0.0):
            self.assertEqual(self.pitaj(kaplje, MINT, 100)["stanje"], "greska")
            self.assertFalse(J._JEDAN.locked())
            self.assertEqual(self.pitaj(Jupiter(), VELIKI, 100)["stanje"], "ok")      # the next visitor is served
            self.assertEqual(self.pitaj(kaplje, MINT, 100)["stanje"], "greska")
            self.assertEqual(self.pitaj(kaplje, MINT, 100)["stanje"], "zauzet")       # hanging calls do not pile up
            self.assertLess(time.monotonic() - t0, 5)
            self.assertEqual(len(urls), 2)
            visi = list(J._VISI)
            pusti.set()
            for t in visi:
                t.join(5)
            self.assertEqual((len(urls), (MINT, 100) in J._MEM), (2, False))          # no late sale quote, nothing kept
            self.assertEqual(self.pitaj(Jupiter(), MINT, 100)["stanje"], "ok")

    def test_the_script_gives_up_later_than_the_server(self):
        ms = int(re.search(r"c\.abort\(\)},(\d+)\)", TP.JS)[1])
        self.assertGreater(ms / 1000, J.CEKAJ_S + J.UKUPNO_S)

    def test_the_queue(self):
        self.assertEqual(J.mjesto(2, 6, NOW), 0.0)
        self.assertEqual(J.mjesto(1, None, NOW), 6.0)           # run_top waits for its turn ...
        self.assertIsNone(J.mjesto(2, 6, NOW))                  # ... and a visitor does not queue up behind it
        self.assertEqual(J.mjesto(1, None, NOW), 9.0)           # nor did he take a place
        J.odbijen(NOW)
        self.assertEqual(J.mjesto(1, None, NOW + 20), 0.0)      # a pause is for visitors only
        self.assertEqual(J.mjesto(1, None, NOW - 9000), 0.0)    # a clock that jumped does not stop the safety test

    def test_another_process_sees_the_same_queue(self):
        self.assertEqual(J.mjesto(2, 6, NOW), 0.0)
        out = subprocess.run([sys.executable, "-c", f"from topcheck import jupred as J; print(J.mjesto(1, None, {NOW}))"],
                             cwd=ROOT, env={**os.environ, "HTTP_GATE_DIR": self.d}, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip(), "6.0", out.stderr)

    def test_run_top_uses_the_queue(self):
        import run_top
        J.mjesto(2, 6)
        with mock.patch.object(http, "get_json", Jupiter()), mock.patch.object(run_top, "_LAST_JUP", [0.0]):
            run_top._jup({"inputMint": "a", "outputMint": "b", "amount": 5})
        self.assertTrue(4 < self.spava[-1] <= 6)
        with mock.patch.object(http, "get_json", Jupiter(429)), self.assertRaises(run_top.JupiterBusy):
            run_top._jup({"inputMint": "a", "outputMint": "b", "amount": 5})
        self.assertEqual(self.pitaj(Jupiter(), MINT, 100)["stanje"], "zauzet")

    def test_no_queue_file_no_visitor_call(self):
        jup = Jupiter()
        with mock.patch.object(http, "GATE_DIR", os.path.join(self.d, "x\0")), mock.patch.object(J, "_stanje", side_effect=OSError):
            self.assertEqual(self.pitaj(jup, MINT, 100)["stanje"], "greska")
            import run_top
            with mock.patch.object(http, "get_json", jup):
                self.assertIn("outAmount", run_top._jup({"inputMint": "a", "outputMint": "b", "amount": 5}))
        self.assertEqual(len(jup.urls), 1)

    def test_hour_caps(self):
        jup, t = Jupiter(), time.time()
        with mock.patch.object(J, "mjesto", return_value=0.0):
            for i in range(J.KORISNIK_H):
                J._MEM.clear()
                self.assertEqual(self.pitaj(jup, MINT, 100, "Ana", now=t + i * 61)["stanje"], "ok")
            t1 = t + J.KORISNIK_H * 61
            J._MEM.clear()
            self.assertEqual(self.pitaj(jup, MINT, 100, "Ana", now=t1)["stanje"], "previse")
            self.assertEqual(self.pitaj(jup, MINT, 100, "Marko", now=t1)["stanje"], "ok")
            self.assertEqual(self.pitaj(jup, MINT, 100, "Ana", now=t + 3700)["stanje"], "ok")
            J._PO.clear()
            with mock.patch.object(J, "UKUPNO_H", 1):
                J._MEM.clear()
                self.assertEqual(self.pitaj(jup, MINT, 100, "Ana", now=t1)["stanje"], "ok")
                self.assertEqual(self.pitaj(jup, MINT, 500, "Marko", now=t1)["stanje"], "previse")

    def test_a_refusal_without_a_call_costs_nothing(self):
        with mock.patch.object(J, "mjesto", return_value=None):
            self.assertEqual(self.pitaj(Jupiter(), MINT, 100, "Ana")["stanje"], "zauzet")
        self.assertEqual([len(q) for q in J._PO.values()], [0, 0])

    def test_one_at_a_time(self):
        with J._JEDAN:
            self.assertEqual(self.pitaj(Jupiter(), MINT, 100)["stanje"], "ceka")
        self.assertEqual(self.pitaj(Jupiter(), MINT, 100)["stanje"], "ok")

    def test_quotes_only(self):
        for ime in ("topcheck/jupred.py", "ui/tokenprovjere.py"):
            with open(os.path.join(ROOT, ime), encoding="utf-8") as f:
                src = f.read()
            self.assertIsNone(re.search(r"^\s*(from|import) trade|PRIVATE_KEY|/swap/v1/swap|JUP_API_KEY", src, re.M))

    def test_text(self):
        def oba(r):
            with mock.patch.object(J, "natrag", **r) as n:
                hr = TP.natrag({"m": MINT}, "Ana")
                n.assert_called_with(MINT, TP.ULOG, "Ana")
                tok = i18n.LANG.set("en")
                try:
                    return hr, TP.natrag({"m": MINT}, "Ana")
                finally:
                    i18n.LANG.reset(tok)
        hr, en = oba({"return_value": {"stanje": "ok", "iznos": 100, "natrag": 97.8, "ts": NOW}})
        self.assertIn("Kupnja pa prodaja košta oko 2,2\u00a0%.</b> Cijena mora narasti barem 2,2\u00a0% da budeš na nuli (za ulog od 100\u00a0$).", hr)
        self.assertIn("costs about 2.2%.</b> The price must rise by at least 2.2% for you to break even (for a stake of $100).", en)
        self.assertNotIn("To je puno", hr)
        self.assertIn("<p class=m>", hr)       # 25.12.: the small line under the one about Bitcoin's new high
        hr, en = oba({"return_value": {"stanje": "ok", "iznos": 100, "natrag": 75.0, "ts": NOW}})
        for x in ("class=w", "oko 25\u00a0%", "barem 33\u00a0%", "To je puno"):
            self.assertIn(x, hr)
        self.assertIn("That is a lot", en)
        hr, en = oba({"return_value": {"stanje": "nema_prodaje"}})
        self.assertIn("ne nalazimo gdje bi se ovaj token prodao", hr)
        self.assertIn("Careful", en)
        for st in ("zauzet", "ceka", "previse", "greska", "neispravno"):       # nobody asked, so nothing is said
            self.assertEqual(oba({"return_value": {"stanje": st}}), ("", ""), st)
        with mock.patch("builtins.print"):
            self.assertEqual(oba({"side_effect": RuntimeError}), ("", ""))
        self.assertEqual(set(TP.T["hr"]), set(TP.T["en"]))

    def test_a_token_that_cannot_be_sold_loses_the_100_dollars_line(self):
        """The script hides #tkx-vrh only on the "cannot be sold" answer; the warning takes its place."""
        def oba(st):
            out = []
            with mock.patch.object(J, "natrag", return_value={"stanje": st, "iznos": 100, "natrag": 97.8, "ts": NOW}):
                for j in ("hr", "en"):
                    tok = i18n.LANG.set(j)
                    try:
                        out.append(TP.natrag({"m": MINT}, "Ana"))
                    finally:
                        i18n.LANG.reset(tok)
            return out
        odg = {st: oba(st) for st in ("nema_prodaje", "nema_kupnje", "ok")}
        for st, hs in odg.items():
            for h in hs:
                self.assertEqual("data-nema-prodaje" in h, st == "nema_prodaje", st)
        self.assertIn("var v=document.getElementById('tkx-vrh');if(v&&h.indexOf('data-nema-prodaje')>=0)v.hidden=true", TP.JS)
        if not shutil.which("node"):
            return
        js = TP.JS[len("<script>"):-len("</script>")]
        for st, hs in odg.items():
            kod = ("var el={'tkx-vrh':{hidden:false},'tkx-natrag':{hidden:true,getAttribute:function(){return 'x'}}};"
                   "global.document={cookie:'',getElementById:function(i){return el[i]||null}};"
                   "global.window={fetch:1,URLSearchParams:1};"
                   f"global.fetch=function(){{return Promise.resolve({{ok:true,text:function(){{return {json.dumps(hs[0])}}}}})}};"
                   + js + "setTimeout(function(){console.log(el['tkx-vrh'].hidden,el['tkx-natrag'].hidden);process.exit()},50)")
            r = subprocess.run(["node", "-e", kod], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.stdout.split(), ["true" if st == "nema_prodaje" else "false", "false"], (st, r.stderr[:300]))

    def test_no_line_without_a_market_or_off_solana(self):
        h = TP.natrag_mjesto(MINT, par())
        self.assertIn(f'data-m="{MINT}" hidden', h)
        self.assertNotIn("<button", h)
        self.assertEqual(TP.natrag_mjesto(MINT, None), "")
        self.assertEqual(TP.natrag_mjesto("0x" + "a" * 40, par()), "")


class Vrh(unittest.TestCase):
    """25.12.: what $100 became in similar memes when Bitcoin reached a new high. Conditions, both texts, no network."""

    def setUp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        self.f = lambda n: os.path.join(d, n)
        env = mock.patch.dict(os.environ, {"MIDCAP_DB": self.f("midcap.db"), "KVALITETA_DB": self.f("k.db")})
        from kvaliteta import zdravlje
        from market import store as mstore
        self.Z = zdravlje
        for p in (env, mock.patch.object(mstore, "DB", self.f("market.db")),
                  mock.patch("urllib.request.urlopen", side_effect=AssertionError("mreža"))):
            p.start()
            self.addCleanup(p.stop)
        zdravlje._SVI.clear()
        self.addCleanup(zdravlje._SVI.clear)
        from veliki import midcap
        c = midcap.connect(self.f("midcap.db"))
        c.executescript(zdravlje.SCHEMA)
        c.commit()
        c.close()
        self.zdravlje(zdravlje.ZDRAV)
        self.btc(50_000)

    def zdravlje(self, ishod, kod=None, znakovi="[]"):
        """The stored verdict of MINT; None: no row."""
        c = sqlite3.connect(self.f("midcap.db"))
        c.execute("DELETE FROM zdravlje")
        if ishod:
            c.execute("INSERT INTO zdravlje (mint, ishod, kod, znakovi, od) VALUES (?,?,?,?,?)", (MINT, ishod, kod, znakovi, NOW))
        c.commit()
        c.close()
        self.Z._SVI.clear()

    def btc(self, usd, ts=NOW - 1800, zatvaranja=((NOW - 86400, 50_000.0),)):
        if os.path.exists(self.f("market.db")):
            os.remove(self.f("market.db"))
        c = sqlite3.connect(self.f("market.db"))
        c.execute("CREATE TABLE btc_h (ts INTEGER PRIMARY KEY, usd REAL)")
        c.execute("CREATE TABLE btc (day INTEGER PRIMARY KEY, usd REAL)")
        c.execute("CREATE TABLE trziste_btc (day INTEGER PRIMARY KEY, close REAL)")
        if usd:
            c.execute("INSERT INTO btc_h VALUES (?,?)", (ts, usd))
        c.executemany("INSERT INTO trziste_btc VALUES (?,?)", zatvaranja)
        c.commit()
        c.close()

    def par(self, mcap=20e6, dana=200, **kw):
        return {**par(mcap=mcap, liq=900_000), "pairCreatedAt": (NOW - dana * 86400) * 1000, **kw}

    def html(self, p, rug=None, mint=MINT):
        return TP.vrh_html(mint, p, rug, NOW)

    def test_text_of_both_sizes_in_both_languages(self):
        for mcap, hr, en in ((20e6, ("između 70 i 250\u00a0$ (sredina 140\u00a0$).</b>", "Pola godine poslije sredina je bila 70\u00a0$."),
                              ("into $70 to $250 (middle $140).</b>", "Half a year later the middle was $70.")),
                             (1e6, ("između 30 i 160\u00a0$ (sredina 90\u00a0$).</b>", "Pola godine poslije sredina je bila 40\u00a0$."),
                              ("into $30 to $160 (middle $90).</b>", "Half a year later the middle was $40."))):
            h = self.html(self.par(mcap))
            dijelovi = {j: re.search(rf"<div class=tkx-{j} lang={j} translate=no>(.*?)</div>", h, re.S).group(1) for j in ("hr", "en")}
            for j, xs, nije in (("hr", hr, "Nije prognoza ni financijski savjet."), ("en", en, "Not a forecast, not financial advice.")):
                prvo, dodir = dijelovi[j].split("<details>", 1)   # the range and half a year later are not behind a tap
                for x in (*xs, nije):
                    self.assertIn(x, prvo)
                self.assertNotIn("**", h)
                self.assertIn("Trošak kupnje i prodaje nije uračunat." if j == "hr" else "Trading costs are not included.", dodir)
            self.assertNotRegex(h, "(?i)dobit ćeš|you will|zaradit ćeš|će vrijediti|could have")
            self.assertIsNone(LIMITI.search(h))

    def test_the_size(self):
        for mcap, ima in ((999_999, ""), (1e6, "30 i 160"), (9_999_999, "30 i 160"), (10e6, "70 i 250"), (3e8, "70 i 250")):
            self.assertEqual(ima in self.html(self.par(mcap)) if ima else self.html(self.par(mcap)) == "", True, mcap)
        self.assertIn("70 i 250", self.html(self.par(None, fdv=20e6)))        # only the fully diluted value is known

    def test_the_age(self):
        self.assertEqual(self.html(self.par(dana=89)), "")
        self.assertIn("70 i 250", self.html(self.par(dana=90)))

    def test_bitcoin_and_its_high(self):
        vrh = TP._vrh_tablica()["btc_vrh"]
        for x, ima in ((0.51, False), (0.499, True), (0.29, True), (0.27, False), (1.01, False)):
            self.btc(vrh * x)
            self.assertEqual(bool(self.html(self.par())), ima, x)
        self.btc(vrh * 0.6, zatvaranja=((NOW - 9 * 86400, vrh * 1.4),))       # a newer, higher close moves the high
        self.assertTrue(self.html(self.par()))

    def test_a_source_switched_off_takes_its_row(self):
        """28.12. (makrosit/izvori.json): the row goes with the source of the prices it was measured on."""
        from tests import prekidaci
        self.assertTrue(self.html(self.par()))
        with prekidaci.samo(binance={"app": 0}):
            self.assertNotIn("70 i 250", self.html(self.par()))             # the Bitcoin table; the one of the trading has another source
        with prekidaci.samo(llama={"app": 0}):
            self.assertEqual(self.html(self.par()), "")

    def test_no_bitcoin_price_says_nothing(self):
        self.btc(None)
        self.assertEqual(self.html(self.par()), "")
        self.btc(50_000, ts=NOW - 3 * 86400)
        self.assertEqual(self.html(self.par()), "")
        os.remove(self.f("market.db"))
        self.assertEqual(self.html(self.par()), "")

    def test_health_gate_and_rug(self):
        self.zdravlje(self.Z.NEZDRAV, self.Z.NAMJESTENO)
        self.assertEqual(self.html(self.par()), "")
        self.zdravlje(self.Z.ZDRAV)
        self.assertTrue(self.html(self.par()))
        with mock.patch.object(self.Z, "javno_svi", return_value=(frozenset(), False)):     # the rule could not be read
            self.assertEqual(self.html(self.par()), "")
        for v in ("ODBAČEN", "VISOK RIZIK"):
            self.assertEqual(self.html(self.par(), {"verdict": v}), "")
        self.assertTrue(self.html(self.par(), {"verdict": "PROLAZI"}))
        self.assertEqual(self.html(self.par(volume={"h24": 50.0})), "")                    # nobody trades it
        self.assertEqual(self.html(self.par(liquidity={"usd": 900})), "")
        self.assertEqual(self.html(self.par(), mint="6p6xgHyF7AeE6TZkSmFsko444wqoP15icUSqi2jfGiPN"), "")   # no proof it is a meme

    def test_only_a_token_found_healthy(self):
        """Not one that waits with a sign, was not checked yet, or was never looked at."""
        for x in ((self.Z.NEPROVJEREN, self.Z.MALO_TRG, '["malo_trgovaca"]'), (self.Z.NEPROVJEREN, self.Z.NEPROVJERENO), (None,)):
            self.zdravlje(*x)
            self.assertEqual(self.html(self.par()), "", x)
        self.zdravlje(self.Z.ZDRAV)
        self.assertTrue(self.html(self.par()))

    def test_the_middle_is_explained_once(self):
        for k in TP._vrh_tablica()["klase"].values():
            for j, x in (("hr", "Sredina znači: pola coina prošlo je lošije, pola bolje."),
                         ("en", "The middle means: half of the coins did worse, half better.")):
                self.assertEqual((k[f"tekst_{j}"] + k[f"metoda_{j}"]).count(x), 1)
                self.assertIn(x, k[f"tekst_{j}"])                                   # at first sight, not behind the tap

    def test_coins_without_a_price_are_told(self):
        """25.12.: the volume scenario said only what happens to a coin that lost its price later."""
        for k in TP._vol_tablica()["klase"].values():
            self.assertIn("Manje od pola coina s tih popisa (na njima nisu samo memeovi) imalo je cijenu na dan kupnje; ostale nismo mogli brojiti", k["metoda_hr"])
            self.assertIn("Less than half of the coins on those lists (not only memes) had a price on the buying day; we could not count the rest", k["metoda_en"])

    def test_missing_data_and_errors(self):
        for p in (None, {}, self.par(None), self.par(pairCreatedAt=None), self.par(liquidity=None), self.par(volume=None)):
            self.assertEqual(self.html(p), "")
        self.assertEqual(self.html(self.par(), mint="0x" + "a" * 40), "")
        with mock.patch.object(TP, "_vrh_tablica", side_effect=OSError), mock.patch.object(TP, "_vol_tablica", side_effect=OSError), \
                mock.patch("builtins.print"):
            self.assertEqual(self.html(self.par()), "")

    def test_a_busy_database_does_not_hold_the_page(self):
        c = sqlite3.connect(self.f("market.db"), isolation_level=None)
        c.execute("BEGIN EXCLUSIVE")
        t = time.time()
        with mock.patch("builtins.print"):
            self.assertEqual(self.html(self.par()), "")
        self.assertLess(time.time() - t, 1.5)
        c.close()

    def test_only_on_the_apps_token_page(self):
        gdje = []
        for ime in sorted(os.listdir(os.path.join(ROOT, "ui"))):
            if ime.endswith(".py"):
                with open(os.path.join(ROOT, "ui", ime), encoding="utf-8") as f:
                    if "vrh_html" in f.read():
                        gdje.append(ime)
        self.assertEqual(gdje, ["pages.py", "tokenprovjere.py"])


class Promet(Vrh):
    """25.12.: the second line, trading on Solana back at its record. Runs every rule of the Bitcoin line again with both on
    the page (the inherited tests), then its own conditions."""

    def setUp(self):
        super().setUp()
        self.t = TP._vol_tablica()
        TP._VOL_LOG.clear()
        self.addCleanup(TP._VOL_LOG.clear)
        p = mock.patch("builtins.print")
        self.print = p.start()
        self.addCleanup(p.stop)

    def btc(self, *a, volumen=1.2e9, dana=30, zadnji=1, **kw):
        super().btc(*a, **kw)
        c = sqlite3.connect(self.f("market.db"))
        c.execute("CREATE TABLE daily (day INTEGER, slug TEXT, volume REAL, PRIMARY KEY (day, slug))")
        for i in range(dana):
            dan = (NOW // 86400 - zadnji - i) * 86400
            c.executemany("INSERT INTO daily VALUES (?,?,?)", ((dan, "all:solana", volumen), (dan, "all:dex", 9e9)))
        c.commit()
        c.close()

    def samo(self, **kw):
        """Only the trading applies: Bitcoin has no price."""
        self.btc(None, **kw)
        return self.html(self.par())

    # the inherited cases in which Bitcoin does not apply say "" there; here the other line may stand alone
    def test_bitcoin_and_its_high(self):
        self.btc(TP._vrh_tablica()["btc_vrh"] * 0.9)
        h = self.html(self.par())
        self.assertNotIn("Kad je Bitcoin", h)
        self.assertIn("Kad je promet na Solani", h)

    def test_no_bitcoin_price_says_nothing(self):
        self.assertIn("Kad je promet na Solani", self.samo())
        os.remove(self.f("market.db"))
        self.assertEqual(self.html(self.par()), "")

    def test_two_separate_scenarios(self):
        h = self.html(self.par())
        hr = h[:h.index("<div class=tkx-en")]
        self.assertLess(hr.index("Kad je Bitcoin"), hr.index("Kad je promet na Solani"))
        self.assertEqual(hr.count("Ne zbrajaj ih i ne množi."), 1)
        self.assertEqual(h.count("Do not add or multiply them."), 1)
        self.assertEqual(hr.count("Sredina znači"), 1)                         # explained once
        self.assertEqual(h.count("<div class=tkx-hr"), 1)

    def test_alone_it_explains_the_middle_and_has_no_word_of_two(self):
        h = self.samo()
        self.assertEqual((h.count("Sredina znači"), h.count("The middle means")), (1, 1))
        self.assertNotIn("dvije odvojene", h)
        self.assertNotIn("Kad je Bitcoin", h)

    def test_the_level_of_trading(self):
        lo, hi = self.t["uvjet_promet"]
        for x, ima in ((lo * .98, False), (lo * 1.02, True), (hi * .98, True), (hi * 1.02, False), (self.t["promet_rekord"], False)):
            self.assertEqual(bool(self.samo(volumen=x)), ima, x)
        self.assertIn("Sada je oko 1,2 mlrd\u00a0$ dnevno".replace("\u00a0", " "), self.samo())
        self.assertIn("now about $1.2 billion a day", self.samo())

    def test_too_few_or_old_days_say_nothing(self):
        self.assertTrue(self.samo(dana=25))
        self.assertEqual(self.samo(dana=24), "")
        self.assertTrue(self.samo(zadnji=3))
        self.assertEqual(self.samo(zadnji=6), "")

    def test_one_broken_table_leaves_the_other_line(self):
        with mock.patch.object(TP, "_vol_tablica", side_effect=OSError):
            h = self.html(self.par())
        self.assertIn("Kad je Bitcoin", h)
        self.assertNotIn("Kad je promet", h)

    def test_the_bad_the_middle_and_the_good_outcome_and_one_rise(self):
        for mcap, x, n in ((5e6, "između 10 i 70\u00a0$ (sredina 30\u00a0$)", 185), (20e6, "između 20 i 70\u00a0$ (sredina 40\u00a0$)", 72)):
            self.btc(None)
            h = self.html(self.par(mcap))
            prvo = h.split("<details>")[0]
            for y in (x, "Više od 8 od 10 vrijedilo je manje od uloženog", "Pola godine poslije", f"samo jednom, mjereno na {n} coina",
                      "Nije prognoza ni financijski savjet."):
                self.assertIn(y, prvo)
            self.assertIn("bez cijene računamo kao 0\u00a0$", h)                  # the dead are counted
            self.assertNotIn("{sad}", h)
            self.assertIsNone(LIMITI.search(h))
            self.assertNotRegex(h, "(?i)dobit ćeš|you will|zaradit ćeš|će vrijediti|could have")

    def test_the_texts_are_the_measured_numbers(self):
        self.assertEqual(self.t["uspona"], 1)
        for k in self.t["klase"].values():
            self.assertGreaterEqual(k["coina"], 30)
            for u, m in (("usd_nisko", "p25"), ("usd_sredina", "p50"), ("usd_visoko", "p75")):
                self.assertLessEqual(abs(k[u] - 100 * k["mjereno"][m]), 5)
                self.assertIn(f"${k[u]}", k["tekst_en"])
            self.assertGreater(k["ispod_uloga"], .8)

    def test_a_busy_database_is_waited_for_once(self):
        with mock.patch.object(TP, "_btc", side_effect=sqlite3.OperationalError("database is locked")), \
                mock.patch.object(TP, "_promet") as v:
            self.assertEqual(self.html(self.par()), "")
        v.assert_not_called()

    def test_the_log_says_the_coverage_once_a_day(self):
        self.html(self.par())
        self.html(self.par())
        x = [str(c.args[0]) for c in self.print.call_args_list if "promet Solane: " in str(c.args[0])]
        self.assertEqual(x, ["tokenprovjere promet Solane: 30 dana, prosjek 1.20 mlrd $, redak da"])

    def test_nothing_that_trades_reads_it(self):
        gdje = []
        for d, mape, imena in os.walk(ROOT):
            mape[:] = [m for m in mape if not m.startswith(".") and m not in ("tests", "node_modules", "__pycache__")]
            for ime in imena:
                if ime.endswith(".py"):
                    with open(os.path.join(d, ime), encoding="utf-8", errors="replace") as f:
                        if "volumen_tablica" in f.read():
                            gdje.append(os.path.relpath(os.path.join(d, ime), ROOT))
        self.assertEqual(sorted(gdje), [os.path.join("makrosit", "izvori.py"), os.path.join("ui", "tokenprovjere.py")])       # 28.12.: izvori only knows whose it is


class Dvojnik(unittest.TestCase):
    def setUp(self):
        for d in (TP._TRAZI, namesake._CACHE):
            d.clear()
            self.addCleanup(d.clear)
        self.trazi = mock.Mock(return_value=[{**par(mint=VELIKI, liq=900_000, mcap=30e6), "url": "u"}])
        self.sad = {MINT: par(), VELIKI: self.trazi.return_value[0]}      # what DexScreener says now
        for p in (mock.patch.object(namesake, "_pairs", self.trazi), mock.patch("builtins.print"),
                  mock.patch("ui.evidence.live_pair", side_effect=lambda m: self.sad.get(m))):
            p.start()
            self.addCleanup(p.stop)

    def test_the_line(self):
        h = TP.dvojnik(MINT)
        for x in ("Postoji puno veći token istog imena: provjeri adresu.", "Giga Frog (FROG) vrijedi oko 30,0M\u00a0$",
                  "a ovaj oko 400k\u00a0$", f'href="/token/{VELIKI}"'):
            self.assertIn(x, h)
        TP.dvojnik(MINT)
        self.assertEqual(self.trazi.call_count, 1)
        tok = i18n.LANG.set("en")
        try:
            self.assertIn("much bigger token with the same name", TP.dvojnik(MINT))
        finally:
            i18n.LANG.reset(tok)

    def test_the_value_of_now_not_of_the_search(self):
        self.sad[MINT] = par(mcap=30_000)
        self.sad[VELIKI] = par(mint=VELIKI, liq=900_000, mcap=3e6)
        self.trazi.return_value = [self.sad[VELIKI]]
        self.assertIn("vrijedi oko 3,0M\u00a0$, a ovaj oko 30k\u00a0$", TP.dvojnik(MINT))
        for mcap, ima in ((60_000, "a ovaj oko 60k\u00a0$"), (900_000, ""), (2e6, ""), (40_000, "a ovaj oko 40k\u00a0$")):
            self.sad[MINT] = par(mcap=mcap)
            h = TP.dvojnik(MINT)
            self.assertTrue(ima in h if ima else h == "", (mcap, h))
        self.sad[VELIKI] = par(mint=VELIKI, liq=900_000, mcap=5e6)
        self.assertIn("vrijedi oko 5,0M\u00a0$", TP.dvojnik(MINT))
        self.sad[VELIKI] = par(mint=VELIKI, liq=900, mcap=5e6)                 # its pool was emptied meanwhile
        self.assertEqual(TP.dvojnik(MINT), "")
        self.sad[VELIKI] = None                                                # no fresh answer: the search still counts
        self.assertIn("vrijedi oko 3,0M\u00a0$", TP.dvojnik(MINT))
        self.assertEqual(self.trazi.call_count, 1)

    def test_a_token_that_fell_gets_the_line(self):
        self.sad[MINT] = par(mcap=900_000)
        self.sad[VELIKI] = par(mint=VELIKI, liq=900_000, mcap=3e6)
        self.trazi.return_value = [self.sad[VELIKI]]
        self.assertEqual(TP.dvojnik(MINT), "")
        self.sad[MINT] = par(mcap=30_000)
        self.assertIn("a ovaj oko 30k\u00a0$", TP.dvojnik(MINT))
        self.assertEqual(self.trazi.call_count, 1)

    def test_a_remembered_search_needs_no_free_place(self):
        TP.dvojnik(MINT)
        with mock.patch.object(TP, "_RADI", threading.BoundedSemaphore(1)) as s:
            s.acquire()
            self.assertIn("provjeri adresu", TP.dvojnik(MINT))
            namesake._CACHE.clear()
            self.assertEqual(TP.dvojnik(MINT), "")

    def test_names_are_escaped(self):
        self.trazi.return_value[0]["baseToken"]["name"] = "<img src=x>"
        self.assertNotIn("<img", TP.dvojnik(MINT))

    def test_nothing_to_say(self):
        self.trazi.return_value = []
        self.assertEqual(TP.dvojnik(MINT), "")
        TP.dvojnik(MINT)
        self.assertEqual(self.trazi.call_count, 1)              # "none" is remembered too
        self.assertEqual(TP.dvojnik("0x1"), "")

    def test_a_failure_rests_a_minute_then_tries_again(self):
        self.trazi.side_effect = OSError("down")
        self.assertEqual((TP.dvojnik(MINT), TP.dvojnik(MINT), self.trazi.call_count), ("", "", 1))
        self.trazi.side_effect = None
        TP._TRAZI[MINT] = (time.monotonic() - 61, *TP._TRAZI[MINT][1:])
        self.assertIn("provjeri adresu", TP.dvojnik(MINT))

    def test_a_slow_search_never_holds_the_request_and_is_shared(self):
        pusti, par_ = threading.Event(), self.trazi.return_value
        self.trazi.side_effect = lambda _s: (pusti.wait(10), par_)[1]
        with mock.patch.object(TP, "IME_ROK_S", 0.05):
            self.assertEqual(TP.dvojnik(MINT), "")
        out = []
        t = threading.Thread(target=lambda: out.append(TP.dvojnik(MINT)))
        t.start()
        time.sleep(0.05)
        pusti.set()
        t.join(5)
        self.assertIn("provjeri adresu", out[0])                # the second visitor waited for the same look-up
        self.assertEqual(self.trazi.call_count, 1)

    def test_place_only_where_a_mix_up_is_possible(self):
        self.assertIn("/token-provjera/ime?m=" + MINT, TP.dvojnik_mjesto(MINT, "FROG", 400_000))
        for a in ((MINT, "FROG", 5e6), (MINT, "", 4e5), (MINT, "FROG", None), ("0x1", "FROG", 4e5)):
            self.assertEqual(TP.dvojnik_mjesto(*a), "")


class Stranica(unittest.TestCase):
    def test_inside_the_blocks_of_the_page(self):
        import test_tokeni_offline as TT
        klasa = next(v for v in vars(TT).values() if isinstance(v, type) and hasattr(v, "_render"))
        with mock.patch.object(P, "zabiljezi"), mock.patch.object(namesake, "_pairs", side_effect=AssertionError("mreža")), \
                mock.patch.object(J, "_ponuda", side_effect=AssertionError("mreža")):
            _t, h = klasa._render(klasa())
        mk = h[h.index('<section class="tkp-mk">'):h.index("<div class=tkv-t>")]
        self.assertIn("id=tkx-natrag", mk)
        self.assertLess(h.index("id=tkx-ime"), h.index('<section class="tkp-mk">'))
        self.assertEqual(h.count("tkx-ime')"), 1)
        with mock.patch.object(TP, "_par", side_effect=RuntimeError), mock.patch("builtins.print"), \
                mock.patch.object(P, "zabiljezi"):
            self.assertIn(">Provjera ruga<", klasa._render(klasa())[1])


    def test_the_new_high_line_and_who_does_not_get_it(self):
        import test_tokeni_offline as TT
        klasa = next(v for v in vars(TT).values() if isinstance(v, type) and hasattr(v, "_render"))
        with mock.patch.object(P, "zabiljezi"), mock.patch.object(TP, "vrh_html", return_value="<i id=tkx-vrh></i>") as v:
            h = klasa._render(klasa())[1]
            self.assertLess(h.index("id=tkx-vrh"), h.index("id=tkx-natrag"))       # the cost is the small line under it
            v.reset_mock()
            h = klasa._render(klasa(), verdict="ODBAČEN", fails=["mint"])[1]
            v.assert_not_called()
            self.assertNotIn("id=tkx-vrh", h)
            self.assertIn("id=tkx-natrag", h)                                      # "cannot be sold" is still asked

    def test_script_has_nothing_the_translator_reads_as_a_tag(self):
        self.assertIsNone(re.search(r"<[a-zA-Z]", TP.JS[len("<script>"):-len("</script>")]))


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import run_ui
        from league import roles, store as lstore
        cls.run_ui, cls.roles, cls.lstore = run_ui, roles, lstore
        cls.env, cls.db = dict(os.environ), lstore.DB
        cls.tmp = tempfile.mkdtemp()
        lstore.DB = os.path.join(cls.tmp, "league.db")
        os.environ.update(DATA_DIR=cls.tmp, UI_USERS="Ana", UI_PASS_ANA="anapw", UI_SNAP_DIR=os.path.join(cls.tmp, "snap"))
        roles.reset_cache()
        importlib.reload(run_ui)
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        r = cls.zovi("/prijava", {"name": "Ana", "pw": "anapw", "next": "/"}, {"Origin": cls.base})
        cls.kol = r[1]["Set-Cookie"].split(";")[0]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.lstore.DB = cls.db
        os.environ.clear()
        os.environ.update(cls.env)
        cls.roles.reset_cache()
        importlib.reload(cls.run_ui)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def zovi(cls, path, form=None, hdr=None):
        class Ne(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        req = urllib.request.Request(cls.base + path, headers=hdr or {},
                                     data=urllib.parse.urlencode(form).encode() if form is not None else None)
        try:
            r = urllib.request.build_opener(Ne).open(req, timeout=60)
        except urllib.error.HTTPError as e:
            r = e
        return r.status, r.headers, r.read().decode("utf-8", "replace")

    def test_round_trip_needs_login_origin_and_token(self):
        tok = self.run_ui.csrf_token(self.kol.split("=", 1)[1])
        puno = {"m": MINT, "ajax": "1", "_csrf": tok}
        with mock.patch.object(J, "natrag", return_value={"stanje": "ok", "iznos": 100, "natrag": 63.1, "ts": NOW}) as n:
            self.assertNotIn("37\u00a0%", self.zovi(TP.NATRAG, puno, {"Origin": self.base})[2])
            self.assertEqual(self.zovi(TP.NATRAG, puno, {"Cookie": self.kol})[0], 403)
            self.assertEqual(self.zovi(TP.NATRAG, puno, {"Cookie": self.kol, "Origin": "https://evil.example"})[0], 403)
            self.assertEqual(self.zovi(TP.NATRAG, {**puno, "_csrf": "x"}, {"Cookie": self.kol, "Origin": self.base})[0], 403)
            n.assert_not_called()
            kod, _h, body = self.zovi(TP.NATRAG, puno, {"Cookie": self.kol, "Origin": self.base})
            self.assertEqual((kod, "37\u00a0%" in body, "<html" in body), (200, True, False))
            n.assert_called_once_with(MINT, TP.ULOG, "Ana")
            del puno["ajax"]                                       # without scripts: a page with the answer
            kod, _h, body = self.zovi(TP.NATRAG, puno, {"Cookie": self.kol, "Origin": self.base})
            self.assertEqual((kod, "37\u00a0%" in body, "<html" in body), (200, True, True))

    def test_namesake_needs_login(self):
        with mock.patch.object(TP, "dvojnik", return_value="<p>RED</p>"):
            self.assertNotIn("RED", self.zovi(f"{TP.IME}?m={MINT}")[2])
            self.assertEqual(self.zovi(f"{TP.IME}?m={MINT}", None, {"Cookie": self.kol})[::2], (200, "<p>RED</p>"))


if __name__ == "__main__":
    unittest.main()
