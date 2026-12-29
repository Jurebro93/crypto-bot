"""28.12.2026.: "what moves together" from series that may stand on a page (makrosit/korelacije.nove). No network."""
import datetime as dt
import math
import os
import sqlite3
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C, izvori as I, korelacije as K, male, oklade  # noqa: E402
from projekti import podaci as P, serija as S  # noqa: E402
from tests import prekidaci, test_makrosit_offline as TM  # noqa: E402

NOW, H, D = TM.NOW, 3600, 86400


class Nove(TM.Base):
    def setUp(self):
        super().setUp()
        self.pdb = os.path.join(self.tmp, "projekti.db")
        p = mock.patch.object(P, "db_path", return_value=self.pdb)
        p.start()
        self.addCleanup(p.stop)
        con = sqlite3.connect(self.pdb)
        con.executescript(S.SCHEMA)
        z = NOW // D * D
        for id, f in (("btc", 9), ("sol", 7)):
            con.executemany("INSERT INTO serija VALUES (?,?,?,?,?)", [(id, dt.datetime.fromtimestamp(z - k * D, dt.timezone.utc).date().isoformat(),
                                                                      100 * (1 + .1 * math.sin(k / f)), 1, 1) for k in range(200, 0, -1)])
        con.commit()
        con.close()
        self.con = C.connect(self.db)
        self.addCleanup(self.con.close)
        self.pitanja = []

    def net(self, b):
        self.pitanja.append(b)
        t, out = b["startTime"], []
        while t < b["endTime"] and len(out) < 500:
            out.append({"coin": "BTC", "time": t, "fundingRate": str(1e-5 * (1 + math.sin(t / 8e8))), "premium": "0"})
            t += H * 1000
        return out

    def racun(self, *novo, **kw):
        with prekidaci.samo(novo=novo, **kw), mock.patch.object(C, "_json", side_effect=lambda url, body=None: self.net(body)):
            return K.compute(NOW, self.con, self.mdb, os.path.join(self.tmp, "nema.db"), b=50)

    def test_dopuna_jednom_devet_zahtjeva(self):
        self.racun()
        self.assertEqual(len(self.pitanja), 9)
        self.racun()
        self.assertEqual(len(self.pitanja), 9)
        n, najv = self.con.execute("SELECT COUNT(*), MAX(value) FROM kor_d WHERE key='fund_hl'").fetchone()
        self.assertGreaterEqual(n, 178)
        self.assertLess(najv, 1.7e-4)                                                       # for eight hours, as the page shows it

    def test_dnevni_prosjek_je_za_osam_sati(self):
        for k in range(1, 73):
            C._store(self.con, "hyperliquid", NOW // D * D - k * H, {"BTC": {"funding_h": 1e-5, "oi_usd": 1e9, "mark": 5e4}})
        K.spremi_nove(self.con, NOW)
        r = self.con.execute("SELECT value FROM kor_d WHERE key='fund_hl'").fetchall()
        self.assertEqual(len(r), 3)
        for (v,) in r:
            self.assertAlmostEqual(v, 8e-5)                                                 # an hour there, eight hours in the row the page and the correlations read

    def test_nove_serije_nose_svoje_izvore(self):
        oklade_red = [(NOW - k * H, "BTC", "hl", 50000 + k % 9, 1e-5, None, 1e9) for k in range(40 * 24)]
        self.con.execute(oklade.SCHEMA)
        self.con.executemany("INSERT INTO okl VALUES (?,?,?,?,?,?,?)", oklade_red)
        self.con.executescript(male.SCHEMA)
        self.con.executemany("INSERT INTO stab_d VALUES (?,?,'sve',?)", [(NOW // D * D - k * D, s, 1e11 * 1.001 ** -k) for k in range(100) for s in ("USDT", "USDC")])
        self.con.commit()
        stari = self.racun()
        self.assertNotIn("_niz", stari)
        self.assertEqual(stari["pairs"]["fund|btc0"]["n"], 0)                                # the old rows have nothing here, and nothing is borrowed from the new ones
        r = self.racun("korelacije")
        self.assertGreater(r["pairs"]["fund|btc0"]["n"], 170)
        self.assertGreater(r["pairs"]["stable|btc0"]["n"], 90)
        self.assertGreaterEqual(r["pairs"]["oi|btc0"]["n"], 35)
        self.assertNotIn("liq|btc0", r["pairs"])                                              # the estimated pools left with the map (branch app/likvx)
        self.assertEqual(I.od_veze("fund|btc_f3", r), ["coingecko", "hyperliquid"])

    def test_ugasen_izvor_odnosi_svoje_parove(self):
        r = self.racun("korelacije")
        with prekidaci.samo(hyperliquid={"javno": 0}):
            k = I.procisti("korel", r, "javno")
        self.assertFalse([x for x in k["pairs"] if x.startswith(("fund|", "oi|"))])
        self.assertTrue([x for x in k["pairs"] if x.startswith("fng|")])
        with prekidaci.samo(binance={"javno": 0}, okx={"javno": 0}, llama={"javno": 0}):
            k = I.procisti("korel", r, "javno")
        self.assertIn("fund|btc0", k["pairs"])                                              # what the old sources lose does not touch the new rows


class Novac(Nove):
    """The US and euro money supply next to Bitcoin: with our own daily closes there are too few months, and the page says so instead of "no link"."""

    def test_premalo_mjeseci_nije_nema_veze(self):
        from makrosit import novac
        from ui import makro_likv as ML
        red = {"m2": [(novac.month0(NOW - k * 30 * D), 20000 * 1.004 ** -k) for k in range(60)]}
        with prekidaci.samo(novo=("novac",)), mock.patch.object(novac, "mcap_backfill", return_value=0):
            btc = novac.btc_iz_serije(NOW)
            m, zadnji = sorted(btc)[2], sqlite3.connect(self.pdb)                            # a month whose last day is missing is no month
            kraj = dt.datetime.fromtimestamp(novac.month0(m + 32 * D) - D, dt.timezone.utc).date().isoformat()
            zadnji.execute("DELETE FROM serija WHERE id='btc' AND dan=?", (kraj,))
            zadnji.commit()
            zadnji.close()
            self.assertEqual(set(btc) - set(novac.btc_iz_serije(NOW)), {m})
            self.assertGreaterEqual(len(btc), 5)
            self.assertNotIn(novac.month0(NOW), btc)                                        # the running month is not a month yet
            red |= {"btc": sorted(btc.items()), "test": {"m2": novac.lag_stats(dict(red["m2"]), btc, b=20)}, "_dijelovi": {"btc": ["coingecko"], "test": ["sluzbeno", "coingecko"]}}
            m = {"novac": I.procisti("novac", red, "javno")}
            hr, en = ML.money_lines("hr", m)[0], ML.money_lines("en", m)[0]
            self.assertIn("Količina novca M2: +", hr)
            self.assertRegex(hr, r"imamo \d+ od potrebnih 36 mjeseci")
            self.assertNotIn("veza nije pouzdana", hr)
            self.assertIn("We do not compare it with Bitcoin yet", en)
        with prekidaci.samo(novo=("novac",), coingecko={"javno": 0}):
            x = ML.money_lines("hr", {"novac": I.procisti("novac", red, "javno")})[0]
            self.assertIn("Količina novca M2: +", x)                                         # the official number stays when the price's source goes
            self.assertNotIn("Bitcoin", x)


if __name__ == "__main__":
    unittest.main()
