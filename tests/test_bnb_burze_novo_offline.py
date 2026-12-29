"""28.12.2026.: BNB and SOL prices of the BNB pages from our own hourly CoinGecko call, and "listed on" from CoinGecko alone. No network."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bnb import chain, store as bstore  # noqa: E402
from market import cijene, store as mstore  # noqa: E402
from tests import prekidaci  # noqa: E402
from tokenstranice import podaci as TP  # noqa: E402

NOW, H, D = 1_798_460_400, 3600, 86400


class Cijene(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        p = mock.patch.object(mstore, "DB", os.path.join(self.tmp, "market.db"))
        p.start()
        self.addCleanup(p.stop)
        self.m = sqlite3.connect(mstore.DB)
        cijene.ensure(self.m)
        for c, f in (("bnb", 600), ("sol", 60)):
            cijene.upisi(self.m, c, "cg", [(NOW - k * H, f + k % 10) for k in range(100 * 24)])
        self.m.commit()
        self.addCleanup(self.m.close)
        self.con = sqlite3.connect(":memory:")
        self.con.execute("CREATE TABLE bnb_px (series TEXT, ts INTEGER, usd REAL, PRIMARY KEY (series, ts))")
        self.con.execute("INSERT INTO bnb_px VALUES ('bnb', ?, 555)", (NOW - 150 * D,))
        self.addCleanup(self.con.close)

    def test_prepisuje_bez_ijednog_zahtjeva(self):
        with prekidaci.samo(novo=("bnb",), binance={"dohvat": 0}), mock.patch("bnb.izvor.klines", side_effect=AssertionError("pitana burza")):
            self.assertEqual(chain.fill_prices(self.con, NOW), 2 * 2400)
            self.assertEqual(chain.fill_prices(self.con, NOW), 0)
            px = chain.Px(self.con)
            self.assertEqual(px.at("bnb", NOW), 600)
            self.assertEqual(px.at("sol", NOW - 3 * H + 5), 63)
            self.assertIsNone(px.at("bnb", NOW - 150 * D))                   # before the new series: unknown, never its first price and never the old exchange's
            self.assertEqual(px.at("usd", 0), 1.0)

    def test_dok_nije_prebaceno_cita_staro_a_novo_se_skuplja(self):
        with prekidaci.sve():
            n = chain.fill_prices(self.con, NOW, fetch=lambda *a, **k: [])
            chain.prepisi_cijene(self.con, NOW)
            self.assertEqual(n, 0)
            self.assertEqual(chain.Px(self.con).at("bnb", NOW), 555)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM bnb_px WHERE series='cg:bnb'").fetchone()[0], 2400)


class Burze(unittest.TestCase):
    MINT = "So11111111111111111111111111111111111111112"

    def ctx(self, cg):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT)")
        con.row_factory = sqlite3.Row
        if cg is not None:
            con.execute("INSERT INTO kv VALUES (?,?)", (f"cg:{self.MINT}", json.dumps({"ts": NOW, "ex": cg})))
        self.addCleanup(con.close)
        lista = {"contracts": {self.MINT}, "alpha": set(), "symbols": {"WIF"}}
        return mock.Mock(con=lambda ime: con, lists=lambda: {"binance": lista, "gate": lista, "kucoin": {"contracts": set(), "alpha": set(), "symbols": {"X"}}})

    def test_samo_sto_kaze_coingecko(self):
        with prekidaci.samo(novo=("burze",)):
            r = TP.listing_of(self.ctx(["kucoin", "mexc"]), self.MINT, "WIF")
            self.assertEqual([(x["st"], x["src"]) for x in r], [("da", "cg")] * 2)
            self.assertEqual(TP.listing_of(self.ctx(None), self.MINT, "WIF"), [])       # not known: no sentence, never "not listed"
        with prekidaci.sve():
            self.assertIn("ne", {x["st"] for x in TP.listing_of(self.ctx(["mexc"]), self.MINT, "WIF")})      # as before while the word is not in the list


if __name__ == "__main__":
    unittest.main()
