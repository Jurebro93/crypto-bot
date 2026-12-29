"""28.12.2026.: Bitcoin's price for the demo and the pages from a second source, side by side with the first (market/cijene.py), and the tool that says
whether the demo may change over (market/usporedba.py). No network."""
import math
import os
import random
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import izvori  # noqa: E402
from market import cijene as C, makro, store, usporedba as U  # noqa: E402
from tests import prekidaci  # noqa: E402

H, D = 3600, 86400
NOW = 1798459200 + 7 * 60            # 28 Dec 2026, 12:07 UTC
tiho = lambda *a: None   # noqa: E731


def put(t, sum_=0.0, sjeme=1):
    """A price path every five minutes, the same for everybody who asks for the same moment."""
    k = t // 300
    return 48000 * math.exp(0.05 * math.sin(k / 700) + 0.02 * math.sin(k / 37)) * (1 + sum_ * random.Random(k * 7 + sjeme).gauss(0, 1))


class Net:
    """The app's CoinGecko client: the shapes of docs.coingecko.com (28.12.2026.)."""

    def __init__(self, now=NOW, staro=0, bez=()):
        self.now, self.staro, self.bez, self.pozivi = now, staro, bez, []

    def __call__(self, pth, **q):
        self.pozivi.append((pth, q))
        if any(b in pth for b in self.bez):
            raise OSError("ne odgovara")
        if pth == "/simple/price":
            return {i: {"usd": put(self.now) * (1 if i == "bitcoin" else 0.03), "last_updated_at": self.now - self.staro} for i in q["ids"].split(",")}
        korak, n = (300, 288) if q["days"] == 1 else (H, 24 * int(q["days"]))
        do = self.now // korak * korak
        k = 1 if "bitcoin" in pth else 0.03
        return {"prices": [[(do - i * korak) * 1000 + 700, put(do - i * korak) * k] for i in range(n, -1, -1)] + [[self.now * 1000, put(self.now) * k]],
                "market_caps": [], "total_volumes": []}


class Osnova(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        store_schema = store.SCHEMA if hasattr(store, "SCHEMA") else ""
        self.con.executescript(store_schema)
        makro.ensure(self.con)
        C.ensure(self.con)


class Citanje(Osnova):
    def test_prvi_prolaz_pa_jedan_poziv_na_sat(self):
        n = Net()
        self.assertEqual(C.prolaz(self.con, NOW, n, tiho), 5)                    # four pasts, once, and the hourly call
        self.assertGreater(len(C.niz(self.con, "eth")), 2300)
        n2 = Net(NOW + H)
        self.assertEqual(C.prolaz(self.con, NOW + H, n2, tiho), 1)
        self.assertEqual(n2.pozivi[0][0], "/simple/price")
        self.assertEqual(C.niz(self.con, "btc")[-1], ((NOW + H) // H * H, put(NOW + H)))       # under the start of its hour, at the minute of the reading

    def test_rupa_se_popuni_u_minuti_citanja(self):
        C.prolaz(self.con, NOW, Net(), tiho)
        kasnije = NOW + 7 * H                                                    # the server slept for six hours
        n = Net(kasnije)
        self.assertEqual(C.prolaz(self.con, kasnije, n, tiho), 2)
        px = dict(C.niz(self.con, "btc"))
        for k in range(1, 7):
            t = NOW + k * H
            self.assertAlmostEqual(px[t // H * H] / put(t), 1, places=3)         # 07 minutes past, not on the hour
        self.assertEqual(C.prolaz(self.con, kasnije + 60, Net(kasnije + 60), tiho), 1)

    def test_losa_cijena_se_ne_sprema(self):
        C.prolaz(self.con, NOW, Net(), tiho)
        prije = C.niz(self.con, "btc")
        self.assertRaises(ValueError, C.prolaz, self.con, NOW + H, Net(NOW + H, staro=H), tiho)      # an old price is no reading of this hour
        with mock.patch(__name__ + ".put", lambda t: 480.0):
            C.prolaz(self.con, NOW + H, Net(NOW + H), tiho)
        self.assertEqual(C.niz(self.con, "btc"), prije)
        self.assertRaises(OSError, C.prolaz, self.con, NOW + H, Net(NOW + H, bez=("/simple",)), tiho)

    def test_dani_su_u_istom_satu(self):
        C.prolaz(self.con, NOW, Net(), tiho)
        d = C.dani(self.con, "btc", "cg", NOW, 31)
        self.assertEqual(len(d), 31)
        self.assertEqual(d[-1][0], NOW // D * D)
        self.assertAlmostEqual(d[0][1] / put(NOW - 30 * D), 1, places=3)

    def test_oba_izvora_a_demo_cita_stari_dok_se_ne_prebaci(self):
        stari = lambda *a: [(NOW - k * H, put(NOW - k * H) * 1.001) for k in range(48)][::-1]          # noqa: E731
        dani = lambda *a: [(NOW - k * D, 1500.0 + k) for k in range(60)][::-1]                          # noqa: E731
        with mock.patch.object(makro, "fetch_btc_hourly", stari), mock.patch.object(makro, "fetch_eth", dani), mock.patch.object(C, "_cg", Net()), \
                mock.patch.object(C.prolaz, "__defaults__", (None, Net(), tiho)), mock.patch.object(makro, "compute", return_value=None):
            for novo, faktor in (((), 1.001), (("cijene",), 1.0)):
                with prekidaci.sve(novo):
                    makro.collect(self.con, NOW)
                self.assertAlmostEqual(self.con.execute("SELECT usd FROM btc_h WHERE ts=?", (NOW // H * H,)).fetchone()[0] / put(NOW), faktor, places=6)
                self.assertEqual({s for s, in self.con.execute("SELECT DISTINCT src FROM cijena_h WHERE coin='btc'")}, {"cg", "llama"})
            with prekidaci.samo(novo=("cijene",), llama={"dohvat": 0}), mock.patch.object(makro, "fetch_btc_hourly", side_effect=AssertionError("ne smije se pitati")), \
                    mock.patch.object(makro, "fetch_eth", side_effect=AssertionError("ne smije se pitati")), mock.patch("builtins.print", side_effect=AssertionError):
                makro.collect(self.con, NOW)

    def test_pad_novog_izvora_ne_dira_stari(self):
        with mock.patch.object(makro, "fetch_btc_hourly", lambda *a: [(NOW - k * H, 50000.0 + k) for k in range(48)]), mock.patch.object(makro, "fetch_eth", lambda *a: []), \
                mock.patch.object(C.prolaz, "__defaults__", (None, Net(bez=("/",)), tiho)), mock.patch.object(makro, "compute", return_value=None), \
                mock.patch("builtins.print"), prekidaci.sve():
            makro.collect(self.con, NOW)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM btc_h").fetchone()[0], 48)


class Usporedba(Osnova):
    """The three series are made of one path; only what is done to the new one changes."""

    def puni(self, nova=lambda t, p: p, minuta=7):
        v = sqlite3.connect(":memory:")
        self.addCleanup(v.close)
        v.execute("CREATE TABLE btc_h (ts INTEGER PRIMARY KEY, usd REAL)")
        sat = NOW // H * H
        rnd, p, staza = random.Random(5), 48000.0, {}
        for t in range(sat - 80 * D, sat + H, 300):
            p *= 1 + rnd.gauss(0, 0.0013)
            staza[t] = p
        for t in range(sat - 79 * D, sat + 1, H):
            pravo = staza[t + 300 * (minuta // 5)]
            v.execute("INSERT INTO btc_h VALUES (?,?)", (t, staza[t]))
            if t > sat - 14 * D:
                self.con.execute("INSERT INTO btc_h VALUES (?,?)", (t, pravo))
            if t > sat - 7 * D - H:
                C.upisi(self.con, "btc", "llama", [(t, pravo)])
                n = nova(t, pravo)
                if n:
                    C.upisi(self.con, "btc", "cg", [(t, n)])
        self.staza = staza
        return v

    def test_isti_izvor_s_malom_razlikom_prolazi(self):
        rnd = random.Random(1)
        v = self.puni(lambda t, p: p * (1 + rnd.gauss(0, 0.00005)))
        r = U.usporedi(self.con, v, None, NOW)
        self.assertGreaterEqual(r["sati"], 166)
        self.assertEqual(r["smeta"], [], r)

    def test_mirni_dani_nista_ne_dokazuju(self):
        """28.12. (check): the rule speaks only when Bitcoin falls; a week without a fall would pass for nothing."""
        v = self.puni(lambda t, p: p)
        self.assertGreaterEqual(U.usporedi(self.con, v, None, NOW)["padova"], U.PADOVA)
        with mock.patch.object(U, "odluke", lambda px, sati, dnevno=None: {t: {k: False for k in U.IME} for t in sati}):
            r = U.usporedi(self.con, v, None, NOW)
        self.assertEqual(r["padova"], 0)
        self.assertIn("gledaj dulje", " ".join(r["smeta"]))

    def test_pomak_za_jedan_sat_ne_prolazi(self):
        """The mistake that would look right on a chart: every price filed one hour late."""
        zadnja = {}

        def nova(t, p):
            zadnja[t] = p
            return zadnja.get(t - H)
        self.assertTrue(U.usporedi(self.con, self.puni(nova), None, NOW)["smeta"])

    def test_rupa_i_krivi_novcic_ne_prolaze(self):
        v = self.puni(lambda t, p: None if t % (50 * H) == 0 else p)
        self.assertIn("novi izvor nema", " ".join(U.usporedi(self.con, v, None, NOW)["smeta"]))

    def test_trgovina_s_drugim_odgovorom_zaustavlja(self):
        v = self.puni(lambda t, p: p)
        sat = NOW // H * H
        self.con.execute("UPDATE cijena_h SET usd=usd*0.95 WHERE src='cg' AND ts=?", (sat - 10 * H,))
        lc = sqlite3.connect(":memory:")
        self.addCleanup(lc.close)
        lc.execute("CREATE TABLE veliki_trades (id INTEGER, user TEXT, opened_ts INTEGER, closed_ts INTEGER)")
        lc.execute("INSERT INTO veliki_trades VALUES (7,'demo',?,?)", (sat - 10 * H + 60, sat - 2 * H))
        r = U.usporedi(self.con, v, lc, NOW)
        self.assertTrue(any(x[:2] == ("ulaz", 7) for x in r["trgovine"]))
        self.assertIn("demo ulaza ili izlaza", " ".join(r["smeta"]))

    def test_ispis_ne_pada_ni_na_praznom(self):
        red = []
        U.ispis(U.usporedi(self.con, None, None, NOW), red.append)
        self.assertIn("NE još", red[-1])

    def test_odluke_su_iz_koda_koji_trguje(self):
        """No copy of a rule: when the rule changes, the comparison changes with it."""
        from veliki import rule
        v = self.puni(lambda t, p: p)
        with mock.patch.object(rule, "btc_down", lambda cr, t, cfg=None: (t // H % 2 == 0, "")):
            a = U.odluke(sorted(v.execute("SELECT ts, usd FROM btc_h")), [NOW // H * H, NOW // H * H - H])
        self.assertEqual(sorted(x["stop"] for x in a.values()), [False, True])


if __name__ == "__main__":
    unittest.main()
