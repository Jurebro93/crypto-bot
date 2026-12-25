"""5.12. (vlasnik: "Ne sviđa mi se ovaj početni ekran na novčanici ... piše samo kupio je prije 1000 minuta i nije
prodao u rast. Što mi znači ta informacija? ... isfiltrirano i sa konkretnim podacima, vizualima, grafovima, da se može
otvoriti, proširiti"): ui/novkartice.card_html on a small hand-made insajderi.db / league.db (made-up data, no network).

    python3 -m unittest tests.test_novkartice_v2_offline
"""
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from insajderi import store as istore  # noqa: E402
from league import mjera, store as lstore  # noqa: E402
from ui import novkartice as K  # noqa: E402

H, D = 3600, 86400
EVIL = '<img src=x onerror=alert(1)>'


def _text(html):
    return re.sub(r"[ \t\n]+", " ", re.sub(r"<style>.*?</style>|<script>.*?</script>|<[^>]+>", " ", html, flags=re.S))


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.ins = os.path.join(self.d, "insajderi.db")
        self.league = os.path.join(self.d, "league.db")
        for p in (mock.patch.dict(os.environ, {"INSAJDERI_DB": self.ins}), mock.patch.object(lstore, "DB", self.league)):
            p.start()
            self.addCleanup(p.stop)
        self.now = int(time.time())
        self.con = istore.connect(self.ins)
        self.n_ev = 0

    def group(self, owner, last_ago, jumps, members=None):
        """jumps: [(sol_in, sol_out or None, lead_s, tier, symbol)] newest first; the token jumps 2 M -> 8 M $."""
        members = members or [owner + "w1"]
        last = self.now - last_ago
        self.con.execute("INSERT INTO i2_pp VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (owner, json.dumps(members), len(members), "prije_pumpe", "x",
                          sum(1 for j in jumps if j[3] == "pumpa15"), sum(1 for j in jumps if j[3] != "pumpa15"),
                          len(jumps), 30.0, 1.0, self.now - 2 * D, last, self.now))
        for i, (si, so, lead, tier, sym) in enumerate(jumps):
            self.n_ev += 1
            t0 = last + lead - i * 2 * D
            tok = f"Tok{owner}{i}pump"
            eid = f"e{self.n_ev}"
            self.con.execute("INSERT INTO i2_events (eid, kind, token, symbol, t0, mcap0, peak_ts, peak_x, win_end, tier, "
                             "peak_mc) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                             (eid, "jump", tok, sym, t0, 2e6, t0 + 3 * H, 3.0, t0 + 7 * H, tier, 8e6))
            sold = so is not None
            self.con.execute("INSERT INTO i2_part VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                             (eid, members[0], owner, t0 - lead, si, 1 if sold else 0, so, t0 + 3 * H - 600 if sold else None,
                              1, 1 if sold else 0, lead, "helius"))
            # 25.12.: a result needs the trades with their amounts, a jump's money alone is not one (insajderi/rezultat)
            for side, ts, sol in (("buy", t0 - lead, si), ("sell", t0 + 3 * H - 600, so)) if sold else ():
                self.con.execute("INSERT INTO i2_trades (mint, wallet, sig, ts, side, sol, tokens) VALUES (?,?,?,?,?,?,100)",
                                 (tok, members[0], f"{eid}{side}", ts, side, sol))
        self.con.commit()

    def card(self, **kw):
        return K.card_html(now=self.now, **kw)


class Ranking(Base):
    def setUp(self):
        super().setUp()
        self.group("AAAAowner", 2 * H, [(1.0, 3.0, 17 * H, "pumpa15", "ALFA"), (1.0, 2.0, 45 * 60, "pumpa15", "BETA"),
                                       (1.0, 1.5, 3 * D, "pumpa2", "GAMA"), (1.0, 4.0, 2 * H, "pumpa15", EVIL)])
        self.group("BBBBowner", 5 * H, [(1.0, 9.0, 3 * H, "pumpa15", "DELTA"), (1.0, 0.5, 3 * H, "pumpa2", "EPSI"),
                                       (1.0, 4.0, 3 * H, "pumpa2", "ZETA")])
        self.group("CCCCowner", 10 * D, [(1.0, 5.0, H, "pumpa15", "ETA")] * 5)
        self.group("DDDDowner", H, [(1.0, 2.0, H, "pumpa15", "THETA"), (1.0, None, H, "pumpa15", "IOTA")])
        lc = sqlite3.connect(self.league)
        mjera.ensure(lc)
        for i, net in enumerate((0.12, -0.05, 0.30, None)):
            lc.execute("INSERT INTO signal_mjera (source, gid, token, symbol, seen_ts, guard, status, exit_ts, ret_net_01) "
                       "VALUES (?,?,?,?,?,?,?,?,?)", ("prije_pumpe", "AAAAowner", f"MT{i}pump", f"MJ{i}",
                                                     self.now - (i + 1) * H, "ok", "open" if net is None else "closed",
                                                     None if net is None else self.now - i * H, net))
        lc.execute("INSERT INTO signal_mjera (source, gid, token, symbol, seen_ts, guard, status, ret_net_01) VALUES "
                   "(?,?,?,?,?,?,?,?)", ("prije_pumpe", "AAAAowner", "MISSpump", "MISS", self.now - H, "MC ispod 30k",
                                         "miss", None))
        lc.commit()
        lc.close()

    def order(self, html):
        return re.findall(r'<article class=nk-row data-owner="([^"]+)"', html)

    def test_best_first_active_first_and_rows_without_numbers_in_ostali(self):
        h = self.card()
        top = h.split("<details class=nk-old>")[0]
        # active first; among them more profitable exits beats a bigger single win; the 10-day-old one after
        self.assertEqual(self.order(top), ["AAAAowner", "BBBBowner", "CCCCowner"])
        self.assertNotIn('data-owner="DDDDowner"', top)                  # one sold jump: not on top
        self.assertIn("Ostali potvrđeni (1)", h)
        self.assertIn('class="nk-row nk-o" data-owner="DDDDowner"', h)
        self.assertIn("brojke se još skupljaju", h)

    def test_pregled_folds_the_inactive(self):
        h = self.card(active_s=K.INACTIVE_S)
        top = h.split("<details class=nk-old>")[0]
        self.assertEqual(self.order(top), ["AAAAowner", "BBBBowner"])
        self.assertIn("Prikaži neaktivne (1)", h)
        self.assertIn("Ostali potvrđeni (1)", h)

    def test_row_figures_bars_and_verdict(self):
        row = self.card().split('<article class=nk-row data-owner="AAAAowner">')[1].split("</article>")[0]
        self.assertIn("<b>+6,5\xa0SOL</b><i>zarada na skokovima</i>", row)
        self.assertIn("<b>4 od 4</b><i>prodaja s dobiti</i>", row)
        self.assertIn("<b>+300\xa0%</b><i>tipičan skok tokena</i>", row)
        self.assertIn("<b>prije 2 h</b><i>zadnja kupnja</i>", row)
        self.assertIn("<i>naše praćenje</i>", row)                         # 3 measured entries
        self.assertEqual(row.count('class="nk-g"'), 4)                      # a green bar per profitable jump
        self.assertIn("Ulazi rano i izlazi u rast: izlaz s dobiti na 4 od 4 tokena (ukupno +6,5\xa0SOL), kupnja "
                      "obično oko 10 sati prije skoka", _text(row))

    def test_fold_concrete_jumps_human_lead_and_following(self):
        row = self.card().split('<article class=nk-row data-owner="AAAAowner">')[1].split("</article>")[0]
        fold = row.split("<details class=nk-more>")[1]
        t = _text(fold)
        self.assertIn("<svg class=nk-cum", fold)
        self.assertIn('href="/token/TokAAAAowner0pump"', fold)
        self.assertIn("+200\xa0% (+2,00\xa0SOL)", t)
        self.assertIn("uložio 1,00\xa0SOL · izašlo 3,00\xa0SOL · token 2,0M\xa0$ → 8,0M\xa0$ (+300\xa0%)", t)
        self.assertIn("kupio oko 17 sati prije skoka · prva prodaja blizu vrha", t)
        self.assertIn("kupio oko 45 minuta prije skoka", t)
        self.assertIn("kupio oko 3 dana prije skoka", t)
        self.assertIn("class=nk-tl", fold)                                  # buy-peak-sale line
        self.assertIn("Kad smo pratili njegove kupnje (bez pravog novca, nakon troška): 3 zatvorena ulaza, 2 u plusu, "
                      "prosječno +12,3\xa0%; još 1 otvoreno.", t)
        self.assertNotIn("MISS", t)                                         # a miss is never in the mean

    def test_no_raw_minutes_flags_or_recipe(self):
        h = self.card()
        t = _text(h)
        self.assertIsNone(re.search(r"\d{3,} ?min", t))
        for w in ("min prije", "prodao u rastu: ", "težin", "prag", "formula", "bodov", "score", "MIN_SOLD", "lead_s",
                  "sold_into", "rank"):
            self.assertNotIn(w, t, w)

    def test_hostile_symbol_is_escaped(self):
        h = self.card()
        self.assertNotIn(EVIL, h)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", h)

    def test_without_league_db_no_following_chip(self):
        os.remove(self.league)
        h = self.card()
        self.assertNotIn("<i>naše praćenje</i>", h)
        self.assertIn("Naše praćenje (bez pravog novca) još nije uhvatilo njegovu kupnju.", h)


class Empty(Base):
    def test_no_database(self):
        os.environ["INSAJDERI_DB"] = os.path.join(self.d, "nema.db")
        h = self.card()
        self.assertIn(K.CARD_EMPTY, h)
        self.assertNotIn("<article class=nk-row", h)

    def test_no_confirmed_group(self):
        h = self.card()
        self.assertIn(K.CARD_EMPTY, h)

    def test_only_groups_without_numbers(self):
        self.group("EEEEowner", H, [(1.0, None, H, "pumpa15", "KAPA")] * 3)
        h = self.card()
        self.assertIn("Potvrđeni novčanici još nemaju dovoljno brojki za usporedbu", h)
        self.assertNotIn("<article class=nk-row", h)
        self.assertIn("Ostali potvrđeni (1)", h)

    def test_only_inactive_on_pregled(self):
        self.group("FFFFowner", 20 * D, [(1.0, 2.0, H, "pumpa15", "LAMBDA")] * 3)
        h = self.card(active_s=K.INACTIVE_S)
        self.assertIn("Nijedan potvrđeni novčanik nije kupovao u zadnjih 7 dana.", h)
        self.assertIn("Prikaži neaktivne (1)", h)


class Units(unittest.TestCase):
    def test_human_durations(self):
        self.assertEqual(K._dur(60000), "oko 17 sati")
        self.assertEqual(K._dur(2700), "oko 45 minuta")
        self.assertEqual(K._dur(3 * D), "oko 3 dana")
        self.assertEqual(K._peak_txt(-1200), "blizu vrha")
        self.assertEqual(K._peak_txt(-2 * H), "oko 2 sata prije vrha")
        self.assertEqual(K._peak_txt(5 * H), "oko 5 sati nakon vrha")


if __name__ == "__main__":
    unittest.main()
