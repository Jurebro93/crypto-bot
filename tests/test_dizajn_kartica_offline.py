"""25.12. (design check, item 9): the same wallet last bought "prije 46 min" on Pregled and "prije 24 d" on /wallets,
and a wallet with 0 of 2 wins stood under "Novčanici koje vrijedi pratiti". No network."""
import os
import sqlite3
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import test_raspon_stranice_offline as RB  # noqa: E402
from tests.test_novkartice_v2_offline import Base, D, H  # noqa: E402
from ui import data, novkartice as K, pages  # noqa: E402

DOBRO = [(1.0, 3.0, H, "pumpa15", "ALFA"), (1.0, 2.0, H, "pumpa15", "BETA")]
GUBI = [(3.0, 1.5, H, "pumpa15", "GAMA"), (3.0, 1.6, H, "pumpa15", "DELTA")]


class Kartica(Base):
    def setUp(self):
        super().setUp()
        self.hype, self.wdb = os.path.join(self.d, "hype.db"), os.path.join(self.d, "wallets.db")
        for p in (mock.patch.object(data, "HYPE_DB", self.hype), mock.patch.dict(data.GROUPS, {"wallets": [self.wdb]})):
            p.start()
            self.addCleanup(p.stop)

    def feed(self, *rows):
        con = sqlite3.connect(self.hype)
        con.execute("CREATE TABLE chain_trades (sig TEXT, wallet TEXT, mint TEXT, side TEXT, ts INTEGER, sol REAL, "
                    "PRIMARY KEY (sig, mint))")
        con.executemany("INSERT INTO chain_trades VALUES (?,?,'M',?,?,1)",
                        [(str(i), w, side, self.now - ago) for i, (w, side, ago) in enumerate(rows)])
        con.commit()
        con.close()

    def red(self, html, owner):
        return html.split(f'data-owner="{owner}">')[1].split("</article>")[0]

    def test_fresh_buy_on_both_pages(self):
        self.group("AAAAowner", 24 * D, DOBRO)
        self.assertIn("<b>prije 24 d</b><i>zadnja kupnja</i>", self.card())
        self.feed(("AAAAownerw1", "buy", 46 * 60), ("AAAAownerw1", "sell", 60), ("netko", "buy", 30))
        want = "<b>prije 46 min</b><i>zadnja kupnja</i>"
        wallets, pregled = str(pages._vrijedi_pratiti()), self.card(active_s=K.INACTIVE_S, activity={})
        self.assertIn(want, self.red(wallets, "AAAAowner"))
        self.assertIn(want, self.red(pregled, "AAAAowner"))
        self.assertNotIn("Prikaži neaktivne", pregled)

    def test_a_buy_older_than_the_feed_comes_from_the_stored_trades(self):
        self.group("AAAAowner", 24 * D, DOBRO)
        con = sqlite3.connect(self.wdb)
        con.execute("CREATE TABLE wallet_trades (wallet TEXT, sig TEXT, ts INTEGER, mint TEXT, tokens REAL, sol REAL, kind TEXT)")
        con.execute("INSERT INTO wallet_trades VALUES ('AAAAownerw1', 's', ?, 'M', 1, 1, 'buy')", (self.now - 5 * D,))
        con.commit()
        con.close()
        self.assertIn("<b>prije 5 d</b><i>zadnja kupnja</i>", self.card())

    def test_no_losing_wallet_anywhere_in_the_card(self):
        self.group("AAAAowner", 2 * H, DOBRO)
        self.group("GGGGowner", H, GUBI)
        self.group("HHHHowner", 20 * D, GUBI)                   # not under "Prikaži neaktivne" either
        self.group("IIIIowner", H, GUBI[:1])                    # nor under "Ostali potvrđeni"
        self.group("JJJJowner", H, DOBRO)                       # earned on the jumps, loses over the whole history
        self.con.execute("CREATE TABLE IF NOT EXISTS i2_pp_hist (owner TEXT PRIMARY KEY, n_members INTEGER, n_scored "
                         "INTEGER, realized_sol REAL, profitable_share REAL, pump_pnl_sol REAL, agrees INTEGER)")
        self.con.execute("INSERT INTO i2_pp_hist (owner, n_members, n_scored, realized_sol) VALUES ('JJJJowner', 1, 1, -12)")
        self.con.commit()
        for h in (self.card(), self.card(active_s=K.INACTIVE_S)):
            self.assertIn('data-owner="AAAAowner"', h)
            for o in ("GGGG", "HHHH", "IIII", "JJJJ"):
                self.assertNotIn(o, h)
            self.assertNotIn("nk-old>", h.split("</style>")[1])

    def test_only_losing_wallets(self):
        self.group("GGGGowner", H, GUBI)
        h = self.card()
        self.assertIn("Trenutačno nijedan potvrđeni novčanik nije u plusu.", h)
        self.assertNotIn("<article", h)
        self.assertEqual(RB.walk_en("<p>Trenutačno nijedan potvrđeni novčanik nije u plusu.</p>")[0], [])


if __name__ == "__main__":
    unittest.main()
