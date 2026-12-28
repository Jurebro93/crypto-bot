"""25.12. (pregled dizajna, stavka 4): "Skočili nedavno" had one coin on all five rows with "+4 280 603 % u 1 h". A jump
whose starting price is a hole in the candles is left out, and each coin is listed once, with its biggest real jump.
No network; temporary databases (scripts/seed_tokeni.py)."""
import os
import re
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.autopilot_staro import setUpModule, tearDownModule  # noqa: E402,F401

from tests.test_stranice_fokus_offline import Base  # noqa: E402
from tests.test_top20_offline import na_popis  # noqa: E402
from ui import midcaplist, pocetna, redak as R  # noqa: E402

H = 3600


class Skokovi(Base):
    def setUp(self):
        super().setUp()
        self.mints = [t["mint"] for t in midcaplist.load(self.now)["tokens"]]
        con = sqlite3.connect(self.paths["insajderi"])
        con.execute("DELETE FROM i2_events")
        con.commit()
        con.close()

    def jump(self, mint, ago_h, px, kind="j", dur=1):
        t0 = self.now - ago_h * H
        con = sqlite3.connect(self.paths["insajderi"])
        con.execute("INSERT INTO i2_events (eid, kind, token, symbol, t0, mcap0, peak_ts, peak_x, win_end, src, tier, "
                    "peak_mc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (f"{kind}:{mint}:{t0}", "jump", mint, "S", t0, 3e6,
                                                                 t0 + dur * H, px, t0 + 9 * H, "midcap 6h", "pumpa2", 5e6))
        con.commit()
        con.close()
        return t0

    def candles(self, mint, t0, closes):
        """closes: the hourly closes that end at t0."""
        con = sqlite3.connect(self.paths["midcap"])
        con.execute("CREATE TABLE IF NOT EXISTS c1h (token TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, "
                    "PRIMARY KEY (token, ts))")
        con.executemany("INSERT OR REPLACE INTO c1h (token, ts, c) VALUES (?,?,?)",
                        [(mint, t0 - (len(closes) - 1 - i) * H, c) for i, c in enumerate(closes)])
        con.commit()
        con.close()

    def rows(self, html):
        return re.findall(r'href="/token/(\w+)"', html)

    def test_one_broken_coin_does_not_fill_the_block(self):
        a, b, c = self.mints[:3]
        for k in range(5):
            self.jump(a, 10 + 3 * k, 42806.03)
        self.jump(b, 60, 0.7)
        self.jump(c, 90, 1.45)
        na_popis(self, (c, a, b))                                              # 28.12.: the screens show only the 20
        h = pocetna.jumped_html(self.now, midcaplist.load20(self.now))
        self.assertEqual(self.rows(h), [b, c])
        self.assertNotIn("4\u00a0280", h)
        self.assertEqual(self.rows(self.page({"t": "skok"})), [b, c])
        na_popis(self, (a, b))
        self.assertEqual(self.rows(self.page({"t": "skok"})), [b])

    def test_each_coin_once_with_its_biggest_jump(self):
        a, b = self.mints[:2]
        self.jump(a, 30, 0.7)
        best = self.jump(a, 90, 1.51)
        self.jump(a, 100, 1.07)
        self.jump(b, 60, 0.9)
        d = midcaplist.load(self.now)
        self.assertEqual([(x["token"], round(x["pct"])) for x in d["pumps"]], [(b, 90), (a, 151)])
        self.assertEqual(d["pumps"][1]["t0"], best)
        na_popis(self, (a, b))
        h = self.page({"t": "skok"})
        self.assertIn(R.h(R.pct(151)), h)
        self.assertIn("U zadnjih 7 dana skočila su 2 od 2 tokena koje pratimo.", h)
        self.assertEqual(d["pumped7"], 2)
        self.assertEqual(round(d["by_mint"][a]["pct"]), 70)   # on the other lists: still its newest jump

    def test_a_hole_in_the_candles_is_not_a_start(self):
        a, b, c = self.mints[:3]
        t = self.jump(a, 30, 8.0)                             # 1.0 -> 0.1 -> 0.9: the price only came back
        self.candles(a, t, [1.0, 1.02, 0.99, 0.1])
        t = self.jump(b, 40, 8.0)                             # a real one: it lay at 0.1 the whole day before
        self.candles(b, t, [0.12, 0.11, 0.1, 0.1])
        self.jump(c, 50, 8.0)                                 # no candles to check: kept
        self.assertEqual([x["token"] for x in midcaplist.load(self.now)["pumps"]], [b, c])

    def test_no_size_is_no_jump(self):
        self.jump(self.mints[0], 30, None)
        d = midcaplist.load(self.now)
        self.assertEqual((d["pumps"], d["pumped7"]), ([], 0))
        self.assertIn("nije skočio", pocetna.jumped_html(self.now, d))


if __name__ == "__main__":
    unittest.main()
