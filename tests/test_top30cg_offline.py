"""28.12.2026.: the table of the 30 largest from CoinGecko's list and daily closes (makrosit/top30cg.py). No network."""
import datetime as dt
import json
import math
import os
import re
import sqlite3
import sys
import unittest
from html import unescape
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C, top30 as T3, top30cg as G, tumac as T  # noqa: E402
from projekti import podaci as P, serija as S  # noqa: E402
from tests import prekidaci, test_makrosit_offline as TM  # noqa: E402
from ui import makro_top30 as U  # noqa: E402

NOW, H, D = TM.NOW, 3600, 86400
PROJEKTI = [("ethereum", "ETH"), ("solana", "SOL"), ("ripple", "XRP"), ("chainlink", "LINK"), ("tron", "TRX")]


def red(cg, s, mc, vol=1e9, ime=None, d7=4.0, d30=-9.0, px=10.0):
    return {"id": cg, "symbol": s.lower(), "name": ime or s.title(), "current_price": px, "market_cap": mc, "total_volume": vol,
            "price_change_percentage_7d_in_currency": d7, "price_change_percentage_30d_in_currency": d30, "price_change_percentage_200d_in_currency": 40.0}


def popis_cg():
    svi = [("bitcoin", "BTC")] + PROJEKTI + [("monero", "XMR")] + [(f"coin-{i}", f"C{i}") for i in range(30)]
    out = [red(cg, s, 1e12 / (i + 1)) for i, (cg, s) in enumerate(svi)]
    out.insert(3, red("tether", "USDT", 1.5e11, ime="Tether", d7=0.0, d30=0.1, px=1.0))
    out.insert(8, red("leo-token", "LEO", 1.1e11, vol=8e5))                 # large, but hardly trades
    return out


class Osnova(TM.Base):
    def setUp(self):
        super().setUp()
        self.pdb = os.path.join(self.tmp, "projekti.db")
        p = mock.patch.object(P, "db_path", return_value=self.pdb)
        p.start()
        self.addCleanup(p.stop)
        self.con = C.connect(self.db)
        self.addCleanup(self.con.close)
        self.poziva = []

    def cg(self, path):
        self.poziva.append(path)
        return popis_cg()

    def niz(self, id, dana=300, faza=0.0, rupa=None, do=NOW):
        con = sqlite3.connect(self.pdb)
        con.executescript(S.SCHEMA)
        z = do // D * D
        for k in range(dana, 0, -1):
            if rupa and k == rupa:
                continue
            t = z - k * D
            con.execute("INSERT OR REPLACE INTO serija VALUES (?,?,?,?,?)", (id, dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat(),
                                                                             10 * (1 + .3 * math.sin(t / (60 * D) + faza)), 1e9, 1e8))
        con.commit()
        con.close()

    def napuni(self, **kw):
        for i, (cg, _s) in enumerate([("bitcoin", "BTC")] + PROJEKTI + [("monero", "XMR")] + [(f"coin-{i}", "") for i in range(30)]):
            self.niz(G.serija_id(cg), faza=i / 5, **kw)

    def prolaz(self, now=NOW):
        with mock.patch.object(C, "cg", side_effect=self.cg):
            r = G.src_top30cg(now, self.con)
        C._store(self.con, "top30cg", now, r)
        return r


class Lista(Osnova):
    def test_jedan_poziv_na_dan(self):
        self.prolaz()
        self.prolaz(NOW + H)
        self.assertEqual(self.poziva, [T3.CG])

    def test_tko_ulazi(self):
        lista, van = G.odaberi(popis_cg())
        s = [c["s"] for c in lista]
        self.assertEqual((len(s), s[0]), (30, "BTC"))
        self.assertIn("XMR", s)                                      # no pair on the old exchange was needed: it can be in
        self.assertNotIn("USDT", s)
        self.assertNotIn("LEO", s)
        self.assertEqual(van, ["LEO"])                               # and the page can still say who was left out
        self.assertRaises(ValueError, G.odaberi, popis_cg()[:20])

    def test_bez_promjena_cijene_nema_nove_liste(self):
        """28.12., seen in a live answer asked without them: Dai (a digital dollar whose name says nothing) came in as one of the 30 largest coins."""
        self.assertIn("DAI", [c["s"] for c in G.odaberi(popis_cg()[:-1] + [red("dai", "DAI", 9e11, ime="Dai", px=1.0)])[0]])
        self.assertNotIn("DAI", [c["s"] for c in G.odaberi(popis_cg() + [{**red("dai", "DAI", 9e11, ime="Dai", d7=.01, d30=.02, px=1.0), "price_change_percentage_200d_in_currency": .1}])[0]])
        self.prolaz()
        prije = T3._load(self.con, "t30_lista")
        bez = [{k: v for k, v in x.items() if "percentage" not in k} for x in popis_cg() + [red("dai", "DAI", 9e11, ime="Dai", px=1.0)]]
        with mock.patch(__name__ + ".popis_cg", return_value=bez):
            r = self.prolaz(NOW + D)
        self.assertIn("bez promjena cijene", r["_errs"][0])
        self.assertEqual(T3._load(self.con, "t30_lista"), prije)

    def test_dodatni_su_samo_oni_bez_kartona(self):
        self.prolaz()
        with mock.patch.object(G, "popis", side_effect=lambda path=None, f=G.popis: f(self.db)):
            d = S.dodatni()
        self.assertEqual({x["id"] for x in d} & {"cg:bitcoin", "cg:ethereum", "cg:solana"}, set())
        self.assertIn({"id": "cg:monero", "cg": "monero", "simbol": "XMR"}, d)
        self.assertLessEqual(len(d), S.DODATNIH)
        self.assertEqual(G.serija_id("bitcoin"), "btc")
        self.assertEqual(G.serija_id("ethereum"), "eth")
        self.assertEqual(G.popis(os.path.join(self.tmp, "nema.db")), [])


class Stanje(Osnova):
    def test_brojke_iz_dnevnih_zatvaranja(self):
        self.napuni()
        self.prolaz()
        st = G.stored(self.con, NOW)
        self.assertEqual(st["at"], NOW // D * D)
        eth = next(c for c in st["coins"] if c["s"] == "ETH")
        r = G.svijece("ethereum", NOW)
        self.assertAlmostEqual(eth["ch"][1], r[-1][4] / r[-31][4] - 1)
        self.assertIsNone(eth["net"])
        self.assertEqual({k for c in st["coins"] for k, _t in c["sig"]} - {"up", "down"}, set())      # no sign that needs highs and lows

    def test_rupa_prekida_niz_umjesto_da_se_preskoci(self):
        self.niz("eth", rupa=20)
        self.assertEqual(len(G.svijece("ethereum", NOW)), 19)

    def test_dan_ide_dalje_tek_kad_ga_vecina_ima(self):
        self.napuni(do=NOW - D)
        self.prolaz()
        self.assertEqual(G.stored(self.con, NOW)["at"], NOW // D * D - D)
        self.niz("btc")                                              # only Bitcoin has the new day
        self.prolaz(NOW + H)
        self.assertEqual(G.stored(self.con, NOW)["at"], NOW // D * D - D)
        self.assertIsNone(G.stored(self.con, NOW + 2 * D))           # and old numbers are not shown


class Stranica(Osnova):
    def M(self, novo=("top30",), **kw):
        with prekidaci.samo(novo=novo, **kw):
            return T.snapshot(NOW, self.db, self.mdb, "app")

    def test_vrijednost_umjesto_kupaca(self):
        self.napuni()
        self.prolaz()
        m = self.M()
        for lang, ima, nema in (("hr", ("Vrijednost", "coina kojima se jedva trguje", "mlrd. $"), ("Kupci", "Binance", "Tko pokreće")),
                                ("en", ("Value", "coins that hardly trade", "$1"), ("Buyers", "Binance", "Who starts"))):
            t = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script).*?</\1>", " ", U.html(lang, m, {}))))).replace("\u00a0", " ")
            for x in ima:
                self.assertIn(x, t)
            for x in nema:
                self.assertNotIn(x, t)

    def test_prekidac(self):
        self.napuni()
        self.prolaz()
        self.assertIsNone(self.M(novo=())["top30"])                  # still the old source, which has nothing here
        self.assertIsNone(self.M(coingecko={"app": 0})["top30"])
        self.assertEqual(len(self.M()["top30"]["coins"]), 30)
        self.assertNotRegex(json.dumps(self.M()["top30"]), "serija|coingecko")


if __name__ == "__main__":
    unittest.main()
