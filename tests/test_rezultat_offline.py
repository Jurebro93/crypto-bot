"""25.12.: one trade is counted once, however many price jumps of its token hold it (insajderi/rezultat.py), on the
wallet cards, in the stored group profit and on the BNB pages. The class of a group never depends on the result.
Made-up data, no network.

    python3 -m unittest tests.test_rezultat_offline
"""
import importlib.util
import itertools
import os
import random
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bnb import chain, klasa, store as bstore  # noqa: E402
from insajderi import events as iev, prijepumpe, rezultat as R, score, store as istore  # noqa: E402
from ui import novadmin, novjasno, novkartice as K, novpodaci as P  # noqa: E402
from wallets import store as wstore  # noqa: E402

H, D = 3600, 86400
NOW = 1_800_000_000


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.wdb = os.path.join(self.d, "wallets.db")
        ins = os.path.join(self.d, "insajderi.db")
        for p in (mock.patch.object(wstore, "DB", self.wdb), mock.patch.dict(os.environ, {"INSAJDERI_DB": ins})):
            p.start()
            self.addCleanup(p.stop)
        self.con = istore.connect(ins)
        self.addCleanup(self.con.close)
        self.n = 0

    def jump(self, tok, t0, rows, tier="pumpa2", owner="OWN"):
        """rows: [(wallet, buy_ts, in, out, first_sell_ts, bought_before, sold_into)]"""
        self.n += 1
        eid = f"e{self.n}"
        self.con.execute("INSERT INTO i2_events (eid, kind, token, symbol, t0, mcap0, peak_ts, peak_x, win_end, tier, "
                         "peak_mc, n_part) VALUES (?,'jump',?,?,?,2e6,?,3,?,?,8e6,1)",
                         (eid, tok, tok[:6], t0, t0 + 2 * H, t0 + 3 * H, tier))
        for w, b, i, o, fs, bb, inn in rows:
            self.con.execute("INSERT INTO i2_part VALUES (?,?,?,?,?,?,?,?,?,?,?,'helius')",
                             (eid, w, owner, b, i, 1 if o else 0, o, fs, bb, inn, t0 - b if b else None))
        self.con.commit()
        return eid

    def trade(self, tok, w, ts, side, sol, tokens):
        self.n += 1
        self.con.execute("INSERT INTO i2_trades (mint, wallet, sig, ts, side, sol, tokens) VALUES (?,?,?,?,?,?,?)",
                         (tok, w, f"s{self.n}", ts, side, sol, tokens))
        self.con.commit()

    def history(self, w, tok, rows, scored=True):
        con = wstore.connect(self.wdb)
        con.execute("INSERT OR REPLACE INTO wallets (wallet, stats, scored_at) VALUES (?,?,?)",
                    (w, '{"closed": 1}' if scored else None, NOW))
        for k, (ts, tokens, sol, kind) in enumerate(rows):
            con.execute("INSERT INTO wallet_trades VALUES (?,?,?,?,?,?,?)", (w, f"h{w}{tok}{k}", ts, tok, tokens, sol, kind))
        con.commit()
        con.close()

    def one_trade_three_jumps(self, tok="BANTpump", w="W1", sol_in=2.0, sol_out=10.0, owner="OWN", trades=True):
        t0 = NOW - 5 * D
        if trades:
            self.trade(tok, w, t0 - H, "buy", sol_in, 100)
            self.trade(tok, w, t0 + 3 * H, "sell", sol_out, 100)
        for k in range(3):
            self.jump(tok, t0 + k * H, [(w, t0 - H, sol_in, sol_out, t0 + 3 * H, 1, 1)], "pumpa15" if k == 1 else "pumpa2",
                      owner)


class Karta(Base):
    def test_one_trade_in_three_jumps_is_one_result(self):
        self.one_trade_three_jumps()
        self.jump("DRUGIpump", NOW - 9 * D, [("W1", NOW - 9 * D - H, 1.0, 0.5, NOW - 9 * D + H, 1, 1)])
        self.trade("DRUGIpump", "W1", NOW - 9 * D - H, "buy", 1.0, 50)
        self.trade("DRUGIpump", "W1", NOW - 9 * D + H, "sell", 0.5, 50)
        self.assertEqual(len(P.pumps_of(self.con, ["OWN"])["OWN"]), 4)             # as stored, per jump
        rows = P.trades_of(self.con, ["OWN"])["OWN"]
        self.assertEqual([(r["token"], r["rez_sol"], r["skokova"], r["tier15"]) for r in rows],
                         [("BANTpump", 8.0, 3, True), ("DRUGIpump", -0.5, 1, False)])
        s = K.stats({"last_seen": NOW}, rows, now=NOW)
        self.assertEqual((s["n"], s["n15"], s["sold"], s["wins"], s["profit"], s["sol_in"]), (2, 1, 2, 1, 7.5, 3.0))
        self.assertIn("izlaz s dobiti na 1 od 2 tokena (ukupno +7,5\xa0SOL)", K.verdict(s))
        self.assertEqual(K.bars_svg(s["jumps"]).count("nk-g"), 1)
        self.assertEqual(novjasno._pump_lines(rows).count("<li>"), 2)
        self.assertEqual(novjasno._tokens(rows), [("BANTpu", True), ("DRUGIp", False)])
        self.assertEqual(novadmin._pump_rows(rows, NOW).count("/token/BANTpump"), 1)

    def test_different_sales_in_overlapping_jumps_come_from_the_trades(self):
        t0 = NOW - 5 * D
        self.jump("HaPNpump", t0, [("W1", t0 - H, 2.0, 3.0, t0 + H, 1, 1)])
        self.jump("HaPNpump", t0 + 2 * H, [("W1", t0 - H, 2.0, 7.0, t0 + H, 1, 1)])
        r = P.trades_of(self.con, ["OWN"])["OWN"][0]
        self.assertIsNone(r["rez_sol"])                                          # not known: never a guess, never a sum
        s = K.stats({"last_seen": NOW}, [r], now=NOW)
        self.assertEqual((s["sold"], s["profit"]), (0, None))
        self.assertIn("rezultat nije poznat", K._jump_li(s["jumps"][0]))
        self.trade("HaPNpump", "W1", t0 - H, "buy", 2.0, 100)
        self.trade("HaPNpump", "W1", t0 + H, "sell", 3.0, 40)
        self.trade("HaPNpump", "W1", t0 + 4 * H, "sell", 4.0, 60)
        r = P.trades_of(self.con, ["OWN"])["OWN"][0]
        self.assertEqual((r["sol_in"], r["sol_out"], r["rez_sol"]), (2.0, 7.0, 5.0))

    def test_saved_history_of_a_scored_wallet_comes_first(self):
        self.one_trade_three_jumps()
        rows = [(NOW - 6 * D, 100, -4.0, "buy"), (NOW - 4 * D, -100, 9.0, "sell")]
        self.history("W1", "BANTpump", rows, scored=False)
        self.assertEqual(P.trades_of(self.con, ["OWN"])["OWN"][0]["rez_sol"], 8.0)
        con = wstore.connect(self.wdb)
        con.execute("UPDATE wallets SET stats = '{}'")
        con.commit()
        con.close()
        self.assertEqual(P.trades_of(self.con, ["OWN"])["OWN"][0]["rez_sol"], 5.0)

    def test_two_wallets_of_a_group_add_up_once_each(self):
        t0 = NOW - 5 * D
        for k in range(2):
            self.jump("TOKpump", t0 + k * H, [("W1", t0 - H, 1.0, 3.0, t0 + 2 * H, 1, 1), ("W2", t0 - H, 2.0, 5.0, t0 + 2 * H, 1, 1),
                                              ("W3", t0 - H, 9.0, None, None, 1, 0)])
        for w, i, o in (("W1", 1.0, 3.0), ("W2", 2.0, 5.0)):
            self.trade("TOKpump", w, t0 - H, "buy", i, 10)
            self.trade("TOKpump", w, t0 + 2 * H, "sell", o, 10)
        r = P.trades_of(self.con, ["OWN"])["OWN"]
        self.assertEqual([(x["sol_in"], x["sol_out"], x["rez_sol"]) for x in r], [(3.0, 8.0, 5.0)])

    def test_a_part_of_the_trades_never_hides_the_rest(self):
        """The events are built from more sources than i2_trades: a partial read is not the result, and the events' own
        money is none either (it does not say how much is left)."""
        t0 = NOW - 60 * D
        self.jump("DIOpump", t0, [("W1", t0 - H, 2.0, 10.0, t0 + H, 1, 1)])                  # 3 read by us, 7 elsewhere
        self.trade("DIOpump", "W1", t0 - H, "buy", 2.0, 100)
        self.trade("DIOpump", "W1", t0 + H, "sell", 3.0, 30)
        r = P.trades_of(self.con, ["OWN"])["OWN"][0]
        self.assertEqual((r["sol_in"], r["sol_out"], r["rez_sol"]), (2.0, 10.0, None))
        # two separate trades 50 days apart, only the first one read by us: +1 and -4
        self.jump("DVApump", t0, [("W1", t0 - H, 1.0, 2.0, t0 + H, 1, 1)])
        self.jump("DVApump", t0 + 50 * D, [("W1", t0 + 50 * D - H, 5.0, 1.0, t0 + 50 * D + H, 1, 1)])
        self.trade("DVApump", "W1", t0 - H, "buy", 1.0, 10)
        self.trade("DVApump", "W1", t0 + H, "sell", 2.0, 10)
        r = {x["token"]: x for x in P.trades_of(self.con, ["OWN"])["OWN"]}["DVApump"]
        self.assertIsNone(r["rez_sol"])
        self.trade("DVApump", "W1", t0 + 50 * D - H, "buy", 5.0, 10)
        self.trade("DVApump", "W1", t0 + 50 * D + H, "sell", 1.0, 10)
        r = {x["token"]: x for x in P.trades_of(self.con, ["OWN"])["OWN"]}["DVApump"]
        self.assertEqual((r["sol_in"], r["sol_out"], r["rez_sol"]), (6.0, 3.0, -3.0))
        # overlapping jumps with different sales and only a part read: not known
        self.jump("TRIpump", t0, [("W1", t0 - H, 2.0, 3.0, t0 + H, 1, 1)])
        self.jump("TRIpump", t0 + 2 * H, [("W1", t0 - H, 2.0, 7.0, t0 + H, 1, 1)])
        self.trade("TRIpump", "W1", t0 - H, "buy", 2.0, 100)
        self.trade("TRIpump", "W1", t0 + H, "sell", 3.0, 40)
        r = {x["token"]: x for x in P.trades_of(self.con, ["OWN"])["OWN"]}["TRIpump"]
        self.assertIsNone(r["rez_sol"])

    def test_a_partly_sold_position_says_so(self):
        t0 = NOW - 5 * D
        self.jump("POLApump", t0, [("W1", t0 - H, 10.0, 8.0, t0 + H, 1, 1)])
        self.trade("POLApump", "W1", t0 - H, "buy", 10.0, 100)
        self.trade("POLApump", "W1", t0 + H, "sell", 8.0, 50)
        j = K._jump(P.trades_of(self.con, ["OWN"])["OWN"][0])
        self.assertEqual((j["res_sol"], round(j["res_pct"], 6), j["dio"]), (3.0, 0.6, True))
        self.assertIn("prodao samo dio", K._jump_li(j))
        self.trade("POLApump", "W1", t0 + 2 * H, "sell", 8.0, 50)
        j = K._jump(P.trades_of(self.con, ["OWN"])["OWN"][0])
        self.assertEqual((j["res_sol"], j["dio"]), (6.0, False))
        self.assertNotIn("prodao samo dio", K._jump_li(j))

    def test_a_jumps_money_alone_never_decides_the_card(self):
        """10 in / 1.5 out and 5 in / 1 out around the jump: it may still hold the rest, so no loss, no total, no verdict."""
        for k, (tok, i, o) in enumerate((("Apump", 10.0, 1.5), ("Bpump", 5.0, 1.0))):
            t0 = NOW - (k + 2) * D
            self.jump(tok, t0, [("W1", t0 - H, i, o, t0 + H, 1, 1)])
        s = K.stats({"last_seen": NOW}, P.trades_of(self.con, ["OWN"])["OWN"], now=NOW)
        self.assertEqual((s["n"], s["sold"], s["profit"], s["has_data"]), (2, 0, None, False))
        self.assertNotIn("SOL)", K.verdict(s))
        li = K._jump_li(s["jumps"][0])
        self.assertIn("rezultat nije poznat", li)
        self.assertNotIn("−", li)

    def test_a_busy_history_is_said_on_the_card(self):
        import sqlite3
        from ui import pagecache
        self.one_trade_three_jumps()
        self.history("W1", "BANTpump", [(NOW - 6 * D, 100, -4.0, "buy"), (NOW - 4 * D, -100, 9.0, "sell")])
        self.con.execute("INSERT INTO i2_pp VALUES ('OWN','[\"W1\"]',1,'prije_pumpe','x',1,0,1,30.0,1.0,?,?,?)", (NOW, NOW, NOW))
        self.con.commit()
        self.assertNotIn(pagecache.PRIVREMENO, K.card_html(self.con, now=NOW))
        lock = sqlite3.connect(self.wdb)
        with mock.patch.object(R, "WAIT_S", 0.05):
            lock.execute("BEGIN EXCLUSIVE")
            row, h = P.trades_of(self.con, ["OWN"])["OWN"][0], K.card_html(self.con, now=NOW)
            lock.rollback()
        lock.close()
        self.assertEqual((row["rez_sol"], row["privremeno"]), (None, True))           # not the read trades' +8
        self.assertIn(pagecache.PRIVREMENO, h)
        self.assertIn("Rezultate trenutačno ne možemo učitati", h)

    def test_bought_and_never_sold_has_no_result(self):
        self.jump("TOKpump", NOW - D, [("W1", NOW - D - H, 1.0, None, None, 1, 0)])
        r = P.trades_of(self.con, ["OWN"])["OWN"][0]
        self.assertIsNone(r["rez_sol"])
        self.assertIn("bez prodaje dok je rastao", K._jump_li(K._jump(r)))


class IstiBrojevi(Base):
    def test_card_token_page_and_wallet_page_say_the_same(self):
        """Many made-up wallets, every source and every kind of overlap: the group's card on /wallets, the token page's
        list and the wallet page give one result for one wallet and token."""
        from ui import skokpodaci as S
        rnd = random.Random(7)
        paths = {"insajderi": os.environ["INSAJDERI_DB"], "wallets": self.wdb}
        tok, t0s = "ZAJEDNOpump", [NOW - 40 * D, NOW - 5 * D, NOW - 5 * D + 2 * H]
        jumps = {t: [] for t in t0s}
        for i in range(1, 121):
            w, si, so = f"W{i:03d}", rnd.choice([0.5, 2.0, 5.0]), rnd.choice([0.3, 2.0, 9.0])
            for t in rnd.sample(t0s, rnd.randint(1, 3)):
                bb, inn = rnd.choice([(1, 1), (1, 1), (1, 1), (1, 0)])
                at = t0s[1] if t == t0s[2] else t        # the last two jumps hold the same buy
                more = rnd.choice([0, 0, 1.0]) if t == t0s[2] else 0
                jumps[t].append((w, at - H, si, so + more if inn else rnd.choice([None, 0.01]), t0s[2] + H if at != t else t + H,
                                 bb, inn))
            kind = rnd.choice(["none", "read", "all", "all", "all", "part", "own", "own+", "own+", "unscored"])
            t = t0s[1]
            if kind == "all":                            # every trade its jumps hold
                mine = [(j, r) for j, rows in jumps.items() for r in rows if r[0] == w]
                for b, x in {(r[1], r[2]) for _j, r in mine}:
                    self.trade(tok, w, b, "buy", x, 100)
                for f, x in {(r[4], max(q[3] or 0 for _k, q in mine if q[4] == r[4])) for _j, r in mine if r[3]}:
                    self.trade(tok, w, f, "sell", x, rnd.choice([40, 100]))
                continue
            if kind in ("read", "part"):
                self.trade(tok, w, t - H, "buy", si, 100)
                self.trade(tok, w, t + H, "sell", so * (1 if kind == "read" else 0.3), rnd.choice([40, 100, 300]))
            elif kind != "none":
                end = t0s[2] + H if kind == "own+" else t + H
                self.history(w, tok, [(t - H, 100, -si, "buy"), (end, -rnd.choice([40, 100]), so + 0.1, "sell")],
                             scored=kind != "unscored")
        for t, rows in jumps.items():
            self.jump(tok, t, rows)
            self.con.execute("UPDATE i2_part SET owner = wallet")
        self.con.commit()
        rows = {r["wallet"]: r for r in S.token(tok, now=NOW, limit=500, paths=paths)["redovi"]}
        cards = P.trades_of(self.con, list(rows))
        self.assertEqual(len(rows), 120)
        known = 0
        for w, r in rows.items():
            card, page = cards[w][0], S.novcanik(w, now=NOW, paths=paths)["skokovi"][0]
            self.assertEqual((r["rez_sol"], r["izvor"], r["sol_in"], r["sol_out"], r["rez_dio"]),
                             (page["rez_sol"], page["izvor"], page["sol_in"], page["sol_out"], page["rez_dio"]), w)
            if not card["sold_into"]:                      # the card has no result for a wallet that sold into no jump
                self.assertIn(r["izvor"], (None, "povijest", "citanje"), w)
                continue
            self.assertEqual(card["rez_sol"], r["rez_sol"], w)
            if r["rez_sol"] is not None:
                known += 1
                self.assertEqual((card["sol_in"], card["sol_out"]), (r["sol_in"], r["sol_out"]), w)
        self.assertGreater(known, 50)
        self.assertEqual({r["izvor"] for r in rows.values()}, {None, "povijest", "citanje"})


class Grupe(Base):
    def test_stored_profit_is_once_a_token_and_the_class_stays(self):
        cfg = istore.config({})
        for k in range(4):
            self.one_trade_three_jumps(f"T{k}pump", "W1", 1.0, 3.0, "W1", trades=k > 0)
        evs = iev.load(self.con)
        parts = score.load_parts(self.con)
        st = prijepumpe.classify(parts, evs, NOW, cfg)["W1"]
        self.assertEqual(st["pnl_sol"], 8.0)                                     # 4 tokens x 2 SOL, not 12 jumps x 2
        self.assertEqual(st["n_tokens"], 4)
        before = {k: v for k, v in st.items() if k != "pnl_sol"}
        self.trade("T0pump", "W1", NOW - 5 * D - H, "buy", 1.0, 10)              # the trades know better: 1 -> 6
        self.trade("T0pump", "W1", NOW - 5 * D + 3 * H, "sell", 6.0, 10)
        full = {"W1": dict(st, cls="prije_pumpe")}
        prijepumpe.results(self.con, full, parts, evs)
        self.assertEqual(full["W1"]["pnl_sol"], 11.0)
        self.assertEqual({k: v for k, v in full["W1"].items() if k not in ("pnl_sol", "cls")},
                         {k: v for k, v in before.items() if k != "cls"})
        # the class with every result thrown away is the same class
        with mock.patch.object(R, "jednom", lambda evs: None):
            other = prijepumpe.classify(parts, evs, NOW, cfg)["W1"]
            s2 = score.classify(parts, evs, NOW, cfg)["W1"]
        self.assertEqual({k: v for k, v in other.items() if k != "pnl_sol"}, before)
        s1 = score.classify(parts, evs, NOW, cfg)["W1"]
        self.assertEqual(s1["pnl_sol"], 8.0)
        self.assertEqual({k: v for k, v in s1.items() if k != "pnl_sol"}, {k: v for k, v in s2.items() if k != "pnl_sol"})


    def test_an_unknown_result_neither_agrees_nor_disagrees(self):
        self.history("W1", "X", [(1, 1, -1.0, "buy")])
        st = {"W1": {"cls": "prije_pumpe", "members": ["W1"], "confirmed": False, "pnl_sol": None}}
        out = prijepumpe.history(self.con, st, NOW, self.wdb)
        self.assertEqual((out["with_history"], out["agree"], out["disagree"]), (1, 0, 0))
        h = {"n_scored": 1, "n_members": 1, "profitable_share": 1.0, "realized_sol": 2.0, "agrees": None}
        self.assertIn("rezultat na skokovima nije poznat", novadmin.hist_sentence(h))


class Bnb(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.con = bstore.connect(os.path.join(self.d, "bnb.db"))
        self.addCleanup(self.con.close)

    def test_one_trade_in_two_pumps_and_the_swaps_when_they_differ(self):
        same, less = (50.0, 150.0, 0, 1, 2, 1, 2, 1), (50.0, 90.0, 0, 1, 1, 1, 1, 1)
        got = klasa.results(self.con, {("0xa", "0xt"): [same, same], ("0xb", "0xt"): [same, less]})
        self.assertEqual(got[("0xa", "0xt")][2], 100.0)
        self.assertIsNone(got[("0xb", "0xt")])
        for li, (side, amt, usd) in enumerate((("buy", 10, 50.0), ("sell", 5, 90.0), ("sell", 5, 60.0))):
            self.con.execute("INSERT INTO bnb_trades (chain, token, tx, li, ts, trader, side, amt, usd) VALUES "
                             "('bsc','0xt','x',?,?,'0xb',?,?,?)", (li, li, side, amt, usd))
        got = klasa.results(self.con, {("0xb", "0xt"): [same, less]})
        self.assertEqual(got[("0xb", "0xt")][:3], (50.0, 150.0, 100.0))

    def swap(self, k, ts, side, amt, usd):
        self.con.execute("INSERT INTO bnb_trades (chain, token, tx, li, ts, trader, side, amt, usd) VALUES "
                         "('bsc','0xt','y',?,?,'0xb',?,?,?)", (k, ts, side, amt, usd))

    def test_the_result_stays_when_old_swaps_are_removed(self):
        """chain.prune_trades keeps 3 days of swaps; what is left must never pass for the whole result."""
        a, b = NOW - 20 * D, NOW - D
        for k, (ts, side, usd) in enumerate(((a - H, "buy", 1000), (a + H, "sell", 9000), (b - H, "buy", 1000),
                                             (b + H, "sell", 400))):
            self.swap(k, ts, side, 10, usd)
        evs = {("0xb", "0xt"): [(1000.0, 9000.0, a - H, a + H, 1, a, a + 3 * H, 1),
                                (1000.0, 400.0, b - H, b + H, 1, b, b + 3 * H, 1)]}
        key = ("0xb", "0xt")
        self.assertEqual(klasa.results(self.con, evs)[key][:4], (2000.0, 9400.0, 7400.0, "citanje"))
        self.assertEqual(chain.prune_trades(self.con, bstore.config({}), [], NOW), 2)
        self.assertEqual(klasa.results(self.con, evs)[key][:4], (2000.0, 9400.0, 7400.0, "skok"))
        self.con.execute("DELETE FROM bnb_trades")
        self.assertEqual(klasa.results(self.con, evs)[key][2], 7400.0)
        # overlapping pumps with different sales, a part of the swaps gone: not known, never the rest alone
        self.swap(9, b - H, "buy", 10, 1000)
        self.swap(10, b + 5 * H, "sell", 5, 700)
        evs = {key: [(1000.0, 900.0, b - H, b + H, 1, b, b + 3 * H, 1),
                     (1000.0, 1600.0, b - H, b + 2 * H, 2, b + 2 * H, b + 6 * H, 1)]}
        self.assertIsNone(klasa.results(self.con, evs)[key])

    def test_token_page_shows_a_wallets_trade_once(self):
        from bnb import pogled
        tok = "0x" + "a" * 40
        con = self.con
        con.execute("INSERT INTO bnb_tokens (chain, token, symbol, name, mcap, meme) VALUES ('bsc', ?, 'CAKEDOG', 'Cake Dog', "
                    "5e6, 1)", (tok,))
        for k in range(3):
            con.execute("INSERT INTO bnb_events (chain, eid, kind, token, symbol, t0, peak_ts, peak_x, tier, peak_mc, mcap0, "
                        "fetched) VALUES ('bsc', ?, 'pumpa', ?, 'CAKEDOG', ?, ?, 2, 'pumpa2', 9e6, 3e6, 1)",
                        (f"e{k}", tok, NOW - D + k * H, NOW))
            con.execute("INSERT INTO bnb_part (chain, eid, wallet, owner, buy_ts, n_sells, first_sell_ts, bought_before, "
                        "sold_into, lead_s, usd_in, usd_out) VALUES ('bsc', ?, '0xw', '0xw', 5, 1, 9, 1, 1, 60, 1000, 3000)",
                        (f"e{k}",))
        con.commit()
        d = pogled.token(tok, path=os.path.join(self.d, "bnb.db"), now=NOW)
        self.assertEqual((d["buyers"]["usd_in"], d["buyers"]["usd_out"]), (1000.0, 3000.0))
        self.assertEqual([(w["usd_in"], w["usd_out"], w["pumps"]) for w in d["wallets"]], [(1000.0, 3000.0, 3)])


class Ljestvica(unittest.TestCase):
    def test_same_answers_as_the_token_page(self):
        """The token page's wallet list came on another branch with the same ladder: when both are here they must agree. Its
        own _result takes a part of the trades for the whole (25.12.): let it call insajderi/rezultat.py (zbroj, ishod with
        evs) instead."""
        if importlib.util.find_spec("ui.skokpodaci") is None:
            self.skipTest("ui/skokpodaci.py is not on this branch")
        from ui import skokpodaci
        if not hasattr(skokpodaci, "_result"):
            self.skipTest("ui/skokpodaci.py has no ladder of its own")
        compare(self, skokpodaci._result)

    def test_the_events_alone_are_no_result(self):
        self.assertIsNone(R.ishod(None, None, (10.0, 1.5), True))
        self.assertEqual(R.razlika((10.0, 1.5)), (10.0, 1.5, -8.5, "skok", None))          # the BNB pages only
        self.assertIsNone(R.razlika((None, 1.5)))

    def test_a_dead_rest_is_lost_only_in_the_saved_history(self):
        own = [(1, 1000, -10.0, "buy"), (2, -400, 8.0, "sell")]
        self.assertEqual(R.ishod(own, None, None), (10.0, 8.0, 4.0, "povijest", "dio"))
        self.assertEqual(R.ishod(own, None, None, mrtav=True), (10.0, 8.0, -2.0, "povijest", "dio"))
        self.assertEqual(R.dio(10.0, 8.0, -2.0), (10.0, False))                            # -20 % of all it put in
        self.assertEqual(R.ishod(own[:1], None, None, mrtav=True)[2:], (None, "povijest", "da"))
        self.assertEqual(R.mrtvi("not json"), frozenset())

    def test_the_scoring_notes_the_dead_rest(self):
        import run_wallets
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        con = wstore.connect(os.path.join(d, "w.db"))
        self.addCleanup(con.close)
        ts = int(NOW - D)
        rows = [{"sig": f"s{k}", "ts": ts + k, "mint": m, "tokens": t, "sol": s, "kind": kind} for k, (m, t, s, kind) in enumerate((
            ("MRTAV", 1000, -10.0, "buy"), ("MRTAV", -400, 8.0, "sell"), ("ZIV", 1000, -1.0, "buy"), ("ZIV", -400, 1.0, "sell"),
            ("NIKAD", 10, -1.0, "buy")))]
        got = {"rows": rows, "complete": True, "newest": ts + 4, "oldest": ts, "credits": []}
        with mock.patch("wallets.pnl.prices_sol", return_value=({"MRTAV": 0.0, "ZIV": 0.001, "NIKAD": 0.0}, 100.0)):
            run_wallets.score_one(con, "W1", now=NOW, fetched=got)
        text = con.execute("SELECT json_extract(stats, '$.mrtvi') FROM wallets").fetchone()[0]
        self.assertEqual(R.mrtvi(text), {"MRTAV"})

    def test_sold_before_the_first_known_buy_has_no_result(self):
        self.assertEqual(R.ishod([(1, -5, 3.0, "sell"), (2, 10, -1.0, "buy")], None, None)[2:4], (None, "povijest"))

    def test_separate_trades_are_added_and_unclear_ones_are_not(self):
        a = (1.0, 2.0, 90, 110, 1, 100, 200)
        self.assertEqual(R.zbroj([a, a[:5] + (105, 205)]), (1.0, 2.0))                   # the same trade, two jumps
        self.assertEqual(R.zbroj([(5.0, 1.0, 290, 310, 1, 300, 400), a]), (6.0, 3.0))
        self.assertIsNone(R.zbroj([a, (5.0, 1.0, 95, 310, 1, 300, 400)]))                # its buys may be the same
        self.assertIsNone(R.zbroj([a, (5.0, 1.0, 150, 180, 1, 160, 400)]))               # its sales may be the same
        self.assertIsNone(R.zbroj([a, (5.0, None, 290, None, 0, 300, 400)]))             # one part not known
        self.assertIsNone(R.zbroj([a[:6] + (None,), (5.0, 1.0, 290, 310, 1, 300, 400)]))
        self.assertIsNone(R.zbroj([]))

    def test_one_event_or_the_same_trade_seen_twice(self):
        self.assertEqual(R.jedan([(1.0, 2.0, 5)]), (1.0, 2.0))
        self.assertEqual(R.jedan([(1.0, 2.0, 5), (1.0, 2.0, 5)]), (1.0, 2.0))
        self.assertIsNone(R.jedan([(1.0, 2.0, 5), (1.0, 2.0, 6)]))
        self.assertIsNone(R.jedan([(None, 2.0)]))
        self.assertIsNone(R.jedan([]))
        self.assertIsNone(R.skupina([(1.0, 2.0, 1.0, "skok", None), None]))


def compare(case, other):
    buy, sell, out, unk = (1, 10, -2.0, "buy"), (2, -10, 5.0, "sell"), (3, -10, 0.0, "transfer_out"), (1, None, -2.0, "buy")
    books = [None, [], [buy], [buy, sell], [buy, (2, -4, 5.0, "sell")], [buy, out], [sell], [unk, sell],
             [buy, (2, -4, 1.0, "sell")]]                                                # less than the event's 3 SOL
    for own, read, one, sold in itertools.product(books, books, (None, (1.0, 3.0), (None, 3.0), (1.0, None)), (False, True)):
        case.assertEqual(R.ishod(own, read, one, sold), other(own, read, one, sold), (own, read, one, sold))


if __name__ == "__main__":
    unittest.main()
