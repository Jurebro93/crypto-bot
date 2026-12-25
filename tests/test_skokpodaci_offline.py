"""ui/skokpodaci.py (25.12.): which wallets bought a token before a jump and sold into it, and one wallet's jumps.

    * every wallet in exactly one group, the groups add up, the rows are min(limit, all)
    * two events holding the same buy never double an amount; "before the jump" is t0 - buy_ts, not lead_s
    * each source of the result on this token, and none where it would be a guess
    * the status is the wallet page's own number
    * no database / empty / locked / the old schema: None, never an error; nothing is written
    * every query goes through an index
Offline: temporary databases."""
import json
import os
import random
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from insajderi import store as IS  # noqa: E402
from ui import skokpodaci as S  # noqa: E402
from wallets import store as WS  # noqa: E402

NOW = 1_798_000_000
H, D = 3600, 86400
T, T2, T3 = "Tok1" + "a" * 39, "Tok2" + "b" * 39, "Tok3" + "c" * 39


def w(i):
    return f"Wa{i:03d}".replace("0", "z") + "Q7mZkP3vN8rT2yLc5hJ9dF4gB6sXeU1RwAqMnKpT"


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(dir="/dev/shm" if os.path.isdir("/dev/shm") else None)
        self.addCleanup(shutil.rmtree, self.d, True)
        self.p = {"insajderi": os.path.join(self.d, "i.db"), "wallets": os.path.join(self.d, "w.db")}
        self.i = IS.connect(self.p["insajderi"])
        self.addCleanup(self.i.close)
        self.w = sqlite3.connect(self.p["wallets"])
        self.addCleanup(self.w.close)
        self.w.executescript(WS.SCHEMA)
        self.n = 0

    def ev(self, eid, token=T, t0=NOW - 10 * D, kind="jump", n_part=1, **k):
        self.i.execute("INSERT INTO i2_events (eid, kind, token, symbol, t0, win_end, n_part, mcap0, peak_mc, peak_x, peak_ts)"
                       " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (eid, kind, token, k.get("symbol", "SYM"), t0, k.get("end", t0 + 6 * H), n_part, 1e6, 3e6, 2.0, t0 + H))
        self.i.commit()

    def part(self, eid, wallet, buy=None, si=None, so=None, bb=None, inn=None, lead=None):
        self.i.execute("INSERT INTO i2_part (eid, wallet, buy_ts, sol_in, n_sells, sol_out, first_sell_ts, bought_before, "
                       "sold_into, lead_s) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (eid, wallet, buy, si, int(so is not None), so, None, int(buy is not None) if bb is None else bb,
                        int(so is not None) if inn is None else inn, lead))
        self.i.commit()

    def scored(self, wallet, closed, pnl, ts=NOW - D):
        self.w.execute("INSERT INTO wallets (wallet, stats, scored_at) VALUES (?,?,?)",
                       (wallet, json.dumps({"closed": closed, "closed_pnl_sol": pnl}), ts))
        self.w.commit()

    def own(self, wallet, kind, tokens, sol, ts, mint=T):
        self.n += 1
        self.w.execute("INSERT INTO wallet_trades VALUES (?,?,?,?,?,?,?)", (wallet, f"s{self.n}", ts, mint, tokens, sol, kind))
        self.w.commit()

    def read(self, wallet, side, sol, tokens, ts, mint=T):
        self.n += 1
        self.i.execute("INSERT INTO i2_trades (mint, wallet, sig, ts, side, sol, tokens) VALUES (?,?,?,?,?,?,?)",
                       (mint, wallet, f"r{self.n}", ts, side, sol, tokens))
        self.i.commit()

    def tok(self, **k):
        return S.token(T, now=NOW, paths=self.p, **k)

    def row(self, wallet):
        return next(r for r in self.tok()["redovi"] if r["wallet"] == wallet)


class Counts(Base):
    def test_every_wallet_in_one_group_and_the_sum_is_a_hand_count(self):
        rnd = random.Random(5)
        for e in range(6):
            self.ev(f"e{e}", t0=NOW - (e + 2) * D, kind="call" if e == 3 else "jump")
        hand = {}
        for e in range(6):
            for i in rnd.sample(range(120), 40):
                bb, so = rnd.choice([(1, 1), (1, 0), (0, 1)])
                self.part(f"e{e}", w(i), buy=NOW - (e + 3) * D if bb else None, si=1.0 if bb else None, so=2.0 if so else None)
                hand.setdefault(w(i), []).append((bb, so))
        self.ev("other", token=T2)
        self.part("other", w(500), buy=NOW - 11 * D)
        t = self.tok()
        self.assertEqual(t["ukupno"], len(hand))
        self.assertEqual(t["oba"] + t["samo_prije"] + t["samo_prodao"], len(hand))
        self.assertEqual(t["oba"], sum(1 for v in hand.values() if (1, 1) in v))
        self.assertEqual((t["skokova"], t["poziva"], t["procitano"]), (5, 1, 6))
        self.assertEqual(len(t["redovi"]), min(50, len(hand)))
        self.assertTrue(t["odrezano"])
        full = self.tok(limit=999)
        self.assertFalse(full["odrezano"])
        for v, k in (("oba", "oba"), ("prije", "samo_prije"), ("prodao", "samo_prodao")):
            self.assertEqual(sum(1 for r in full["redovi"] if r["vrsta"] == v), t[k], v)
        self.assertEqual([r["wallet"] for r in full["redovi"]][:50], [r["wallet"] for r in t["redovi"]])

    def test_order_both_first_then_profit_then_unknown_then_loss(self):
        self.ev("e")
        b = NOW - 11 * D
        for i, (bought, sold) in enumerate(((1, 1), (1, 1), (1, 1), (1, 0), (0, 1))):
            self.part("e", w(i + 1), buy=b if bought else None, si=1.0 if bought else None, so=2.0 if sold else None)
        self.part("e", w(6), buy=b, si=1.0, so=9.0)
        self.scored(w(1), 5, -3.0)
        self.scored(w(3), 5, 4.0)
        self.assertEqual([r["wallet"] for r in self.tok()["redovi"]], [w(3), w(6), w(2), w(1), w(4), w(5)])

    def test_future_events_and_rows_without_a_flag_do_not_count(self):
        self.ev("e")
        self.ev("f", t0=NOW + H)
        self.part("e", w(1), buy=NOW - 11 * D, si=1.0)
        self.part("f", w(2), buy=NOW - H, si=1.0)
        self.part("e", w(3), bb=0, inn=0)
        t = self.tok()
        self.assertEqual((t["skokova"], t["ukupno"]), (1, 1))

    def test_an_event_without_read_trades(self):
        self.ev("e", n_part=None)
        t = self.tok()
        self.assertEqual((t["skokova"], t["procitano"], t["ukupno"], t["redovi"]), (1, 0, 0, []))
        self.assertIsNone(S.token(T2, now=NOW, paths=self.p))
        self.assertTrue(S.ima(T, NOW, self.p))
        self.assertFalse(S.ima(T2, NOW, self.p))

    def test_other_tokens_where_it_did_the_same(self):
        self.ev("e")
        self.ev("x1", token=T2)
        self.ev("x2", token=T2, t0=NOW - 5 * D)
        self.ev("y", token=T3)
        b = NOW - 11 * D
        for e in ("e", "x1", "x2"):
            self.part(e, w(1), buy=b, si=1.0, so=2.0)
        self.part("y", w(1), buy=b, si=1.0)          # only bought before: not the same
        self.assertEqual(self.row(w(1))["drugih"], 1)


class Result(Base):
    def test_the_same_buy_in_two_events_counts_once_and_lead_s_is_ignored(self):
        t0 = NOW - 10 * D
        self.ev("e1", t0=t0)
        self.ev("e2", t0=t0 + D)
        for e in ("e1", "e2"):
            self.part(e, w(1), buy=t0 - 2 * H, si=1.0, so=3.0, lead=99)
        self.read(w(1), "buy", 1.0, 100, t0 - 2 * H)
        self.read(w(1), "sell", 3.0, 100, t0 + D + H)
        r = self.row(w(1))
        self.assertEqual((r["rez_sol"], r["sol_in"], r["sol_out"], r["izvor"]), (2.0, 1.0, 3.0, "citanje"))
        self.assertEqual(r["prije_s"], D + 2 * H)       # the newest event's t0 minus the buy
        self.assertIsNone(r["drzi"])

    def test_two_events_without_read_trades_give_no_result(self):
        self.ev("e1")
        self.ev("e2", t0=NOW - 9 * D)
        for e in ("e1", "e2"):
            self.part(e, w(1), buy=NOW - 11 * D, si=1.0, so=3.0)
        r = self.row(w(1))
        self.assertEqual((r["rez_sol"], r["izvor"], r["sol_in"], r["sol_out"]), (None, None, 1.0, 3.0))

    def test_one_event_with_both_sides(self):
        self.ev("e")
        self.part("e", w(1), buy=NOW - 11 * D, si=1.5, so=1.0)
        self.part("e", w(2), buy=NOW - 11 * D, si=1.5)
        r = self.row(w(1))
        self.assertEqual((r["rez_sol"], r["izvor"]), (-0.5, "skok"))
        self.assertIsNone(self.row(w(2))["rez_sol"])

    def test_the_saved_history_comes_first_and_says_whether_it_holds(self):
        self.ev("e")
        b = NOW - 11 * D
        for i, sells in ((1, ()), (2, ((50, 4.0),)), (3, ((100, 5.0),))):
            self.part("e", w(i), buy=b, si=9.0, so=sum(s for _t, s in sells) or None)
            self.scored(w(i), 3, 1.0)
            self.own(w(i), "buy", 100, -2.0, b)
            for tok, sol in sells:
                self.own(w(i), "sell", -tok, sol, b + 2 * D)
        a, c, e = (self.row(w(i)) for i in (1, 2, 3))
        self.assertEqual((a["drzi"], a["rez_sol"], a["izvor"], a["sol_in"]), ("da", None, "povijest", 2.0))
        self.assertEqual((c["drzi"], c["rez_sol"]), ("dio", 3.0))
        self.assertEqual((e["drzi"], e["rez_sol"], e["drzi_ts"]), ("ne", 3.0, NOW - D))

    def test_tokens_moved_away_give_no_result(self):
        self.ev("e")
        self.part("e", w(1), buy=NOW - 11 * D, si=2.0, so=1.0)
        self.scored(w(1), 3, 1.0)
        self.own(w(1), "buy", 100, -2.0, NOW - 11 * D)
        self.own(w(1), "transfer_out", -80, 0.0, NOW - 11 * D + 60)
        self.own(w(1), "sell", -20, 1.0, NOW - 10 * D + 60)
        r = self.row(w(1))
        self.assertEqual((r["rez_sol"], r["izvor"], r["drzi"]), (None, None, None))

    def test_a_history_older_than_the_sale_does_not_say_it_still_holds(self):
        self.ev("e")
        self.part("e", w(1), buy=NOW - 11 * D, si=2.0, so=5.0)
        self.scored(w(1), 3, 1.0)
        self.own(w(1), "buy", 100, -2.0, NOW - 11 * D)
        r = self.row(w(1))
        self.assertEqual((r["drzi"], r["rez_sol"], r["izvor"]), (None, 3.0, "skok"))

    def test_read_trades_without_amounts_or_without_a_buy_are_not_used(self):
        self.ev("e")
        for i in (1, 2):
            self.part("e", w(i), buy=NOW - 11 * D if i == 1 else None, si=1.0 if i == 1 else None, so=4.0)
        self.read(w(1), "buy", 1.0, None, NOW - 11 * D)
        self.read(w(1), "sell", 4.0, 10, NOW - 10 * D + 9)
        self.read(w(2), "sell", 4.0, 10, NOW - 10 * D + 9)
        self.assertEqual((self.row(w(1))["izvor"], self.row(w(1))["rez_sol"]), ("skok", 3.0))
        r = self.row(w(2))
        self.assertEqual((r["izvor"], r["rez_sol"], r["buy_ts"], r["vrsta"]), (None, None, None, "prodao"))

    def test_status_is_the_wallet_pages_number(self):
        self.ev("e")
        for i in range(1, 5):
            self.part("e", w(i), buy=NOW - 11 * D, si=1.0)
        self.scored(w(1), 4, 12.3)
        self.scored(w(2), 4, -4.1)
        self.scored(w(3), 0, 0.0)
        self.w.execute("INSERT INTO wallets (wallet) VALUES (?)", (w(4),))
        self.w.commit()
        got = {r["wallet"]: (r["status"], r["ukupno_sol"], r["zatvorenih"]) for r in self.tok()["redovi"]}
        self.assertEqual(got, {w(1): ("plus", 12.3, 4), w(2): ("minus", -4.1, 4), w(3): ("nista", None, 0),
                               w(4): ("nije", None, None)})


class Wallet(Base):
    def test_one_row_a_token_both_first(self):
        b = NOW - 20 * D
        self.ev("a1", t0=NOW - 9 * D)
        self.ev("a2", t0=NOW - 3 * D)
        self.ev("b", token=T2, t0=NOW - 2 * D)
        self.ev("c", token=T3, t0=NOW - 1 * D)
        self.part("a1", w(1), buy=b, si=1.0, so=2.0)
        self.part("a2", w(1), buy=b, si=1.0)
        self.part("b", w(1), buy=b, si=1.0, lead=5)
        self.part("c", w(1), so=1.0)
        n = S.novcanik(w(1), now=NOW, paths=self.p)
        self.assertEqual((n["tokena_oba"], n["tokena_prije"], n["tokena_prodao"], n["odrezano"]), (1, 1, 1, False))
        self.assertEqual([(s["token"], s["vrsta"], s["t0"]) for s in n["skokovi"]],
                         [(T, "oba", NOW - 9 * D), (T3, "prodao", NOW - D), (T2, "prije", NOW - 2 * D)])
        self.assertTrue(all(s["lead_s"] is None for s in n["skokovi"]))
        from ui import novkartice
        self.assertEqual(novkartice._jump(n["skokovi"][0])["res_sol"], 1.0)
        self.assertEqual(novkartice._jump(n["skokovi"][2])["lead"], 18 * D)
        cut = S.novcanik(w(1), now=NOW, limit=2, paths=self.p)
        self.assertEqual((len(cut["skokovi"]), cut["odrezano"], cut["tokena_prodao"]), (2, True, 1))
        self.assertIsNone(S.novcanik(w(9), now=NOW, paths=self.p))

    def test_names_from_every_source(self):
        self.ev("a", symbol="$INS ")
        with mock.patch("ui.pages._syms_for", lambda ms: {T2: "HYPE"}), \
                mock.patch("ui.midcaplist.paths", side_effect=OSError("x")):
            self.assertEqual(S.imena([T, T2, T3, None, T], self.p), {T: "INS", T2: "HYPE"})
        self.assertEqual(S.imena([]), {})


class Broken(Base):
    def none(self, paths):
        self.assertIsNone(S.token(T, now=NOW, paths=paths))
        self.assertIsNone(S.novcanik(w(1), now=NOW, paths=paths))
        self.assertFalse(S.ima(T, NOW, paths))
        self.assertFalse(S.dostupno(paths))

    def test_missing_empty_damaged_and_without_tables(self):
        j = lambda n: os.path.join(self.d, n)  # noqa: E731
        open(j("empty.db"), "w").close()
        with open(j("bad.db"), "w") as f:
            f.write("not a database" * 100)
        sqlite3.connect(j("t.db")).executescript("CREATE TABLE x (y)")
        for n in ("no.db", "empty.db", "bad.db", "t.db"):
            self.none({"insajderi": j(n), "wallets": j(n)})
        self.none({})

    def test_locked(self):
        self.ev("e")
        self.part("e", w(1), buy=NOW - 11 * D, si=1.0)
        self.scored(w(1), 4, 2.0)
        with mock.patch.object(S, "WAIT_S", 0.05):
            self.w.execute("BEGIN EXCLUSIVE")
            t = self.tok()                          # the list stays, and says it could not look at the scores
            self.assertEqual((t["ukupno"], t["ocjene"]), (1, False))
            self.w.rollback()
            self.assertTrue(self.tok()["ocjene"])
            self.i.execute("BEGIN EXCLUSIVE")
            self.none(self.p)
            self.i.rollback()

    def test_the_schema_before_tier_and_peak_mc(self):
        p = os.path.join(self.d, "old.db")
        con = sqlite3.connect(p)
        con.executescript(IS.SCHEMA)                # without IS.migrate
        con.execute("INSERT INTO i2_events (eid, kind, token, t0) VALUES ('e','jump',?,?)", (T, NOW - D))
        con.execute("INSERT INTO i2_part (eid, wallet, buy_ts, sol_in, bought_before) VALUES ('e',?,?,1,1)", (w(1), NOW - 2 * D))
        con.commit()
        con.close()
        old = {"insajderi": p, "wallets": None}
        self.assertEqual(S.token(T, now=NOW, paths=old)["samo_prije"], 1)
        n = S.novcanik(w(1), now=NOW, paths=old)
        self.assertIsNone(n["skokovi"][0]["tier"])

    def test_nothing_is_written(self):
        self.ev("e")
        self.part("e", w(1), buy=NOW - 11 * D, si=1.0)
        before = [open(p, "rb").read() for p in self.p.values()]
        self.tok()
        S.novcanik(w(1), now=NOW, paths=self.p)
        self.assertEqual(before, [open(p, "rb").read() for p in self.p.values()])


class Plans(Base):
    def test_no_query_reads_a_whole_table(self):
        q = "?,?"
        plans = {}
        for name, con, n in (("Q_EVENTS", self.i, 2), ("Q_PART", self.i, 2), ("Q_OTHER", self.i, 4), ("Q_READ", self.i, 3),
                             ("Q_WALLET", self.i, 2), ("Q_NAMES", self.i, 2), ("Q_STATS", self.w, 2), ("Q_OWN", self.w, 3)):
            sql = getattr(S, name).format(q=q, tier="e.tier", pmc="e.peak_mc")
            plans[name] = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, ("x",) * n))
            self.assertNotRegex(plans[name], r"\bSCAN\b", name)
        for name, index in (("Q_PART", "i2_events_token"), ("Q_READ", "i2_trades_wallet"), ("Q_OTHER", "i2_part_wallet"),
                            ("Q_WALLET", "i2_part_wallet"), ("Q_OWN", "trades_wallet"), ("Q_NAMES", "i2_events_token")):
            self.assertIn(index, plans[name], name)
        self.assertTrue(re.search(r"p USING (PRIMARY KEY|INDEX sqlite_autoindex_i2_part_1)", plans["Q_PART"]), plans["Q_PART"])


if __name__ == "__main__":
    unittest.main()
