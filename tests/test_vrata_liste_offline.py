"""The quality gate on the app's token lists (8.12., audit app-a-1, app-a-4, app-a-8, liste-2): /tokens, the Pregled
blocks and "Skočili nedavno" read one filtered list; the row shows the 24 h volume; a fully diluted value says so.
No network."""
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kvaliteta import vrata  # noqa: E402
from ui import midcaplist, pregledsvjeze, tokens  # noqa: E402
from ui import redak as R  # noqa: E402
from veliki import midcap  # noqa: E402
from tests.test_fokus_midcap_offline import NOW, pair  # noqa: E402
from tests.test_top20_offline import na_popis  # noqa: E402

NB = R.NBSP


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mdb = os.path.join(self.tmp.name, "midcap.db")
        env = {"MIDCAP_DB": self.mdb, "VELIKI_DB": os.path.join(self.tmp.name, "v.db"),
               "KVALITETA_DB": os.path.join(self.tmp.name, "kvaliteta.db"),
               "INSAJDERI_DB": os.path.join(self.tmp.name, "i.db"),
               "TOKENSTRANICE_DB": os.path.join(self.tmp.name, "t.db")}
        self.pairs = {}
        for p in (mock.patch.dict(os.environ, env),
                  mock.patch.dict(midcap.FETCH, {"dex_tokens": lambda ms: [p for m in ms for p in self.pairs.get(m, [])]},
                                  clear=True),
                  mock.patch.object(midcap, "_archived", lambda: frozenset())):
            p.start()
            self.addCleanup(p.stop)
        midcap._MEM["ts"] = 0.0
        vrata._SVJEZA.update(path=None, at=0.0, ts=None)
        self.addCleanup(lambda: vrata._SVJEZA.update(path=None, at=0.0, ts=None))
        self.c = midcap.config()
        self.con = midcap.connect(self.mdb)
        self.addCleanup(self.con.close)
        self.paths = {"midcap": self.mdb, "insajderi": None, "tokenstranice": None, "kol": None}

    def put(self, mint, sym, liq, mcap, vol):
        self.pairs[mint] = [pair(mint, sym, liq, mcap, vol=vol)]

    def snap(self, now, cand=None):
        return midcap.snapshot(self.con, self.c, now, {m: {"jup": 1} for m in (cand or [])}, log=lambda s: None)

    def load(self, now=NOW):
        return midcaplist.load(now, self.paths)


class Popis(Base):
    def test_owner_example_is_on_no_list(self):
        self.put("OKAY", "OKAY", 400_000, 30e6, 1e6)
        self.put("MALI", "MALI", 300_000, 5e6, 200_000)
        self.put("DEAD", "DEAD", 400_000, 118e6, 1e6)
        self.snap(NOW, ["OKAY", "MALI", "DEAD"])
        d = self.load()
        self.assertEqual({t["mint"] for t in d["tokens"]}, {"OKAY", "MALI", "DEAD"})
        self.assertEqual((d["n15"], d["n2"], d["hidden"]), (2, 1, 0))
        # "likvidnost 30.000, market cap 118 milijuna i 0 voljoma": still a member in its grace, already off the lists
        self.put("DEAD", "DEAD", 30_000, 118e6, 0)
        self.snap(NOW + 90)
        self.assertEqual(self.con.execute("SELECT member FROM tokens WHERE mint='DEAD'").fetchone()[0], 1)
        d = self.load(NOW + 90)
        self.assertEqual({t["mint"] for t in d["tokens"]}, {"OKAY", "MALI"})
        self.assertEqual((d["n15"], d["n2"], d["hidden"]), (1, 1, 1))
        # 28.12.: the screens show the 20 of a list that changes once a day; what the gate hides now is missing at once
        na_popis(self, ("DEAD", "OKAY"), klupa=("MALI",))
        d = midcaplist.load20(NOW + 90, self.paths)
        self.assertEqual([t["mint"] for t in d["tokens"]], ["OKAY"])
        h = tokens.page({}, now=NOW + 90, d=d)[1]
        self.assertIn("/token/OKAY", h)
        self.assertNotIn("/token/DEAD", h)
        self.assertIn('<p class="mc-ans">1 Solana meme', h)
        self.assertIn("DEAD (1. mjesto) trenutno ne prikazujemo.", h)      # the review of 28.12.: a missing place is said, without a way to the token
        # the Pregled block "Tokeni koji se sada miču" reads the same list
        moving = pregledsvjeze.micu_se(d, NOW + 90, window_s=3600)
        self.assertNotIn("DEAD", {t["mint"] for t in moving})

    def test_thin_token_kept_for_learning_is_not_shown(self):
        self.put("THIN", "THIN", 109_400, 117.1e6, 1.9e6)      # inside the demo's floors: stays a member
        self.put("OKAY", "OKAY", 400_000, 30e6, 1e6)
        self.snap(NOW, ["THIN", "OKAY"])
        self.assertEqual({x["mint"] for x in midcap.members(self.mdb)}, {"THIN", "OKAY"})   # the demo still sees it
        d = self.load()
        self.assertEqual([t["mint"] for t in d["tokens"]], ["OKAY"])
        self.assertEqual(d["hidden"], 1)

    def test_jump_of_a_hidden_token_is_not_listed(self):
        self.put("DEAD", "DEAD", 400_000, 118e6, 1e6)
        self.put("OKAY", "OKAY", 400_000, 30e6, 1e6)
        self.snap(NOW, ["DEAD", "OKAY"])
        idb = os.path.join(self.tmp.name, "i.db")
        con = sqlite3.connect(idb)
        con.executescript("CREATE TABLE i2_events (eid INTEGER PRIMARY KEY, token TEXT, symbol TEXT, t0 INTEGER, "
                          "peak_ts INTEGER, peak_x REAL, peak_mc REAL, tier TEXT);")
        con.executemany("INSERT INTO i2_events VALUES (?,?,?,?,?,?,?,?)",
                        [(1, "DEAD", "DEAD", NOW - 3600, NOW - 1800, 1.4, 150e6, "pumpa15"),
                         (2, "OKAY", "OKAY", NOW - 7200, NOW - 3600, 0.8, 40e6, "pumpa15")])
        con.commit()
        con.close()
        self.paths["insajderi"] = idb
        self.assertEqual({x["token"] for x in self.load()["pumps"]}, {"DEAD", "OKAY"})
        self.put("DEAD", "DEAD", 30_000, 118e6, 0)
        self.snap(NOW + 90)
        d = self.load(NOW + 90)
        self.assertEqual({x["token"] for x in d["pumps"]}, {"OKAY"})
        self.assertEqual(d["pumped7"], 1)
        self.assertEqual(d["pumps"][0]["vol24"], 1e6)

    def test_database_from_before_the_gate_lists_as_before(self):
        path = os.path.join(self.tmp.name, "staro.db")
        con = sqlite3.connect(path)
        con.executescript("""CREATE TABLE tokens (mint TEXT PRIMARY KEY, id INTEGER UNIQUE, symbol TEXT, pool TEXT, dex TEXT,
            mcap REAL, liq REAL, vol24 REAL, created_ts INTEGER, first_ts INTEGER, last_ts INTEGER, out_since INTEGER,
            src TEXT, trend INTEGER, member INTEGER DEFAULT 0, why TEXT);
            CREATE TABLE snap (id INTEGER, ts INTEGER, c24 REAL, mc REAL, liq REAL, c1h REAL);
            INSERT INTO tokens (mint, id, symbol, mcap, liq, vol24, member) VALUES ('STARI', 1, 'STARI', 20e6, 3e5, 0, 1);""")
        con.commit()
        con.close()
        d = midcaplist.load(NOW, dict(self.paths, midcap=path))
        self.assertEqual([t["mint"] for t in d["tokens"]], ["STARI"])
        self.assertEqual((d["hidden"], d["tokens"][0]["fdv_only"]), (0, False))


class Redak(unittest.TestCase):
    def row(self, **kw):
        t = {"mint": "MINT", "symbol": "TOK", "mcap": 30e6, "liq": 400_000, "vol24": 1_200_000, "promet": 1_900_000, "c24": 2.0}
        t.update(kw)
        return tokens.mid_row(t)

    def cells(self, h):
        import re
        return re.findall(r'<span class="mc-l[^"]*">([^<]*)</span>', h)

    def test_volume_is_on_the_row(self):
        # 28.12.: the volume is the usual day of all exchanges (kvaliteta/top20.py), not the last 24 h on the chain
        self.assertEqual(self.cells(self.row()), [f"1,9M{NB}$", f"400k{NB}$"])          # volume, then liquidity
        h = tokens.page({}, now=NOW, d={"tokens": [dict(mint="M", symbol="T", mcap=30e6, liq=4e5, vol24=1e6, promet=2.5e6, mjesto=1)]})[1]
        self.assertIn("Promet na dan", h)
        self.assertIn(f'<span class="mc-r1">promet 2,5M{NB}$ na dan</span>', h)            # and under the name on a phone

    def test_real_zero_reads_zero_and_missing_reads_a_dash(self):
        self.assertEqual(self.cells(self.row(promet=0, liq=0)), [f"0{NB}$", f"0{NB}$"])
        self.assertEqual(self.cells(self.row(promet=None, liq=None)), [R.DASH, R.DASH])

    def test_fully_diluted_value_says_so(self):
        self.assertIn(f"30,0M{NB}$ FDV</span>", self.row(fdv_only=True))
        self.assertNotIn("FDV", self.row())

    def test_the_sentence_counts_the_rows(self):
        self.assertTrue(tokens.answer({"tokens": [{"mint": "A"}] * 19}).startswith("19 Solana meme coina s najviše stvarnog prometa i vrijednosti."))
        self.assertEqual(tokens.answer({"tokens": []}), tokens.EMPTY)


if __name__ == "__main__":
    unittest.main()
