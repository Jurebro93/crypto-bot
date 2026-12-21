"""14.12. (val 2, helius-webhook): the writers of chain_trades name their columns and can keep a token amount, the
night step copies the deep set's swaps into a long table and ties wallets to its tokens, and the seat rule sits behind
a switch that ships OFF. With both switches off the webhook list is the list of before. Offline, temp dirs only."""
import contextlib
import io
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

from kol import chainwatch, rotacija, vezani, store as kstore  # noqa: E402
from live import store as lstore  # noqa: E402

NOW = 1_800_000_000
D = 86400
MA, MB, MX, MK = "MINTA" + "a" * 39, "MINTB" + "b" * 39, "MINTX" + "c" * 39, "MINTK" + "k" * 39
SKUP = [{"mint": MA, "status": "u_skupu"}, {"mint": MB, "status": "izvan"}, {"mint": MK, "status": "kandidat"}]
quiet = lambda *a, **k: None  # noqa: E731
_SKUP = vezani._skup   # the real reader of the deep set (Base stubs vezani._skup)


def W(i):
    return f"W{i:03d}" + "x" * 36


def swap(sig, w, mint, side, ts, amt, sol=1.0):
    tt = [{"mint": mint, "tokenAmount": amt, "toUserAccount": w if side == "buy" else "POOL",
           "fromUserAccount": "POOL" if side == "buy" else w}]
    nt = [{"amount": int(sol * 1e9), "fromUserAccount": w if side == "buy" else "POOL",
           "toUserAccount": "POOL" if side == "buy" else w}]
    return {"feePayer": w, "signature": sig, "timestamp": ts, "tokenTransfers": tt, "nativeTransfers": nt}


def live_row(sig, mint, w, side, sol, tokens, ts):
    """A live_trades row as live/pumpportal buffers it (sig, mint, wallet, side, sol, tokens, price, mcap, pool, ts, bal)."""
    return (sig, mint, w, side, sol, tokens, 1e-6, 50.0, "pool", ts, None)


def cols(h, table="chain_trades"):
    return [r[1] for r in h.execute(f"PRAGMA table_info({table})")]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        j = lambda n: os.path.join(self.tmp, n)  # noqa: E731
        self.p = {"kol": j("kol.db"), "hype": j("hype.db"), "insajderi": j("insajderi.db"), "early": j("early.db"),
                  "wallets": j("wallets.db"), "league": j("league.db")}
        self.con = kstore.connect(self.p["kol"])
        self.h = sqlite3.connect(self.p["hype"])
        chainwatch._create(self.h)
        self.h.commit()
        lg = sqlite3.connect(self.p["league"])
        lg.execute("CREATE TABLE follows (id INTEGER, user TEXT, kind TEXT, target TEXT, active INTEGER)")
        lg.commit()
        lg.close()
        chainwatch._KOL.clear()
        from league import store as league_store
        from usage import heliuskocnica
        from wallets import kopija_demo
        from insajderi import live as i2
        from kol import precall
        from league import copy as league_copy
        self.insajderi, self.kopija = [], []
        # 21.12.: league.copy.wake writes the tracked file .copy_wake; no test here may touch the repository
        for target, name, val in ((chainwatch._PRUNED, None, None), (league_store, "DB", self.p["league"]),
                                  (league_copy, "wake", lambda *a, **k: None),
                                  (heliuskocnica, "state", lambda *a, **k: "ok"),
                                  (kopija_demo, "kop_wallets", lambda *a, **k: list(self.kopija)),
                                  (i2, "webhook_wallets", lambda *a, **k: list(self.insajderi)),
                                  (precall, "webhook_wallets", lambda *a, **k: []),
                                  (vezani, "_skup", lambda svi=False: [r for r in SKUP if svi or r["status"] == "u_skupu"]),
                                  (rotacija, "night_ok", lambda now=None: True)):
            pt = mock.patch.dict(target, {"ts": time.time()}) if name is None else mock.patch.object(target, name, val)
            pt.start()
            self.addCleanup(pt.stop)
        self.addCleanup(self.con.close)
        self.addCleanup(self.h.close)

    def ingest(self, *txs):
        from league import copy
        with mock.patch.object(copy, "wake"):
            return chainwatch.ingest(list(txs), self.p["hype"], _spool=False)

    def kv(self, key):
        row = self.con.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def noc(self, now=NOW, cfg=None, log=quiet, **kw):
        return vezani.noc(self.con, cfg if cfg is not None else self.cfg, now, self.p, log, **kw)

    # 21.12.: the long copy has its own switch (off by default, class Copy); the tests of the copy turn it on
    cfg = {"max_wallets": 12, "resync_h": 24, "dubina": {"mjesta": 6, "kopija": True}}


# ---------- the parser (step 2) ----------------------------------------------------------------------------------

class Parser(Base):
    def test_seventh_field_is_the_token_amount_and_parse_keeps_six(self):
        txs = [swap("b1", W(1), MA, "buy", NOW, 1000.0), swap("s1", W(1), MA, "sell", NOW, 400.0)]
        r7 = chainwatch._parse(txs)
        self.assertEqual([r[:6] for r in r7], chainwatch.parse(txs))
        self.assertTrue(all(len(r) == 6 for r in chainwatch.parse(txs)))
        self.assertEqual([r[6] for r in r7], [1000.0, 400.0])
        self.assertEqual([r[3] for r in r7], ["buy", "sell"])

    def test_the_existing_fixtures_parse_as_before(self):
        from tests import test_solfill_offline as sf
        tx = sf.hook_sell()
        r7 = chainwatch._parse([tx])
        self.assertEqual([r[:6] for r in r7], chainwatch.parse([tx]))
        self.assertEqual(r7[0][6], 5_000_000.0)
        self.assertEqual(chainwatch.parse([tx])[0][5], 0.7346)

    def test_a_buy_is_net_of_what_the_wallet_gave_of_the_same_token(self):
        tx = swap("n1", W(1), MA, "buy", NOW, 300.0)
        tx["tokenTransfers"].append({"mint": MA, "tokenAmount": 50.0, "fromUserAccount": W(1), "toUserAccount": "POOL"})
        self.assertEqual([(r[3], r[6]) for r in chainwatch._parse([tx])], [("buy", 250.0)])

    def test_two_tokens_sold_each_keep_their_own_amount(self):
        tx = swap("t1", W(1), MA, "sell", NOW, 7.0)
        tx["tokenTransfers"].append({"mint": MB, "tokenAmount": 3.0, "fromUserAccount": W(1), "toUserAccount": "POOL"})
        self.assertEqual({r[2]: r[6] for r in chainwatch._parse([tx])}, {MA: 7.0, MB: 3.0})

    def test_wallet_filter_still_applies(self):
        self.assertEqual(chainwatch._parse([swap("f1", W(1), MA, "buy", NOW, 1.0)], {W(2)}), [])


# ---------- the writers (step 1, 15.9, 15.10) ----------------------------------------------------------------------

class Writers(Base):
    def test_before_the_column_six_fields_and_positional_inserts_still_work(self):
        self.assertEqual(self.ingest(swap("s1", W(1), MA, "buy", NOW - 3 * D, 1000.0)), 1)
        self.assertEqual(cols(self.h), ["sig", "wallet", "mint", "side", "ts", "sol"])
        self.h.execute("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)", ("old", W(2), MA, "buy", NOW, 0.5))
        self.h.commit()
        self.assertEqual(self.h.execute("SELECT COUNT(*) FROM chain_trades").fetchone()[0], 2)
        self.assertEqual(self.ingest(swap("s1", W(9), MA, "buy", NOW, 5.0)), 1)   # first writer wins, as before
        self.assertEqual(self.h.execute("SELECT wallet FROM chain_trades WHERE sig='s1'").fetchone()[0], W(1))

    def test_with_the_column_the_amount_is_stored_and_adding_twice_is_harmless(self):
        self.assertTrue(chainwatch.dodaj_kolicinu(self.h))
        self.assertFalse(chainwatch.dodaj_kolicinu(self.h))
        self.h.commit()
        self.assertIn("token_amount", cols(self.h))
        self.assertTrue(self.h.execute("SELECT 1 FROM sqlite_master WHERE name='chain_trades_kol'").fetchone())
        self.ingest(swap("s2", W(1), MA, "sell", NOW, 400.0))
        self.assertEqual(self.h.execute("SELECT side, token_amount FROM chain_trades").fetchall(), [("sell", 400.0)])

    def test_mirror_first_webhook_second_keeps_the_mirror_and_fills_the_amount(self):
        chainwatch.dodaj_kolicinu(self.h)
        with mock.patch("league.copy.wake"), mock.patch("fast.enqueue.from_live"), mock.patch("events.hooks.wallet_rows"):
            lstore.mirror_chain(self.h, [live_row("s5", MA, W(6), "buy", 0.3, 0, NOW)], {W(6)})
            lstore.mirror_chain(self.h, [live_row("s6", MA, W(6), "sell", 0.3, -20.0, NOW),
                                         live_row("s7", MA, W(7), "buy", 0.3, 9.0, NOW)], {W(6)})
        self.h.commit()
        self.assertEqual(self.h.execute("SELECT sol, token_amount FROM chain_trades WHERE sig='s5'").fetchone(), (0.3, None))
        self.assertEqual(self.h.execute("SELECT sol, token_amount FROM chain_trades WHERE sig='s6'").fetchone(), (None, 20.0))
        self.assertIsNone(self.h.execute("SELECT 1 FROM chain_trades WHERE sig='s7'").fetchone())   # not followed
        rowid = self.h.execute("SELECT rowid FROM chain_trades WHERE sig='s5'").fetchone()[0]
        self.ingest(swap("s5", W(8), MA, "sell", NOW + 5, 55.0, sol=0.9))
        self.assertEqual(self.h.execute("SELECT wallet, side, sol, token_amount, rowid FROM chain_trades WHERE sig='s5'")
                         .fetchone(), (W(6), "buy", 0.3, 55.0, rowid))   # 15.13 k: the rowid is kept (events/sources)
        self.ingest(swap("s5", W(8), MA, "sell", NOW + 5, 77.0))   # an amount once stored is never overwritten
        self.assertEqual(self.h.execute("SELECT token_amount FROM chain_trades WHERE sig='s5'").fetchone()[0], 55.0)

    def test_mirror_without_the_column_writes_six_fields(self):
        with mock.patch("league.copy.wake"), mock.patch("fast.enqueue.from_live"), mock.patch("events.hooks.wallet_rows") as ev:
            lstore.mirror_chain(self.h, [live_row("s5", MA, W(6), "buy", 0.3, 12.0, NOW)], {W(6)})
        self.assertEqual(self.h.execute("SELECT * FROM chain_trades").fetchall(), [("s5", W(6), MA, "buy", NOW, 0.3)])
        self.assertEqual(ev.call_args[0][0], [("s5", W(6), MA, "buy", NOW, 0.3)])   # the hooks keep six fields

    def test_mirror_never_fails_because_of_the_shared_writer(self):
        chainwatch.dodaj_kolicinu(self.h)
        rows = [live_row("s8", MA, W(6), "buy", 0.3, 12.0, NOW)]
        with mock.patch("league.copy.wake"), mock.patch("fast.enqueue.from_live"), mock.patch("events.hooks.wallet_rows"):
            with mock.patch.object(chainwatch, "upisi", side_effect=RuntimeError("x")):
                lstore.mirror_chain(self.h, rows, {W(6)})
            self.assertEqual(self.h.execute("SELECT sig, wallet, sol, token_amount FROM chain_trades").fetchall(),
                             [("s8", W(6), 0.3, None)])
            with mock.patch.object(chainwatch, "upisi", side_effect=sqlite3.OperationalError("database is locked")):
                with self.assertRaises(sqlite3.OperationalError):   # the feed's flush retries on exactly this
                    lstore.mirror_chain(self.h, rows, {W(6)})
            with mock.patch.dict(sys.modules, {"kol.chainwatch": None}):   # an import that fails inside the flush
                lstore.mirror_chain(self.h, [live_row("s9", MA, W(6), "buy", 0.1, 1.0, NOW)], {W(6)})
        self.assertEqual(self.h.execute("SELECT COUNT(*) FROM chain_trades").fetchone()[0], 2)

    def test_a_remembered_path_whose_table_has_no_column_is_forgotten(self):
        chainwatch._KOL.add(self.p["hype"])
        chainwatch.upisi(self.h, [("a", W(1), MA, "buy", NOW, 0.1, 5.0), ("b", W(1), MB, "buy", NOW, 0.1)], self.p["hype"])
        self.assertEqual(self.h.execute("SELECT COUNT(*) FROM chain_trades").fetchone()[0], 2)
        self.assertNotIn(self.p["hype"], chainwatch._KOL)

    def test_any_other_error_of_the_writer_goes_to_the_caller(self):
        ro = sqlite3.connect(f"file:{self.p['hype']}?mode=ro", uri=True)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                chainwatch.upisi(ro, [("a", W(1), MA, "buy", NOW, 0.1, 5.0)])
        finally:
            ro.close()

    def test_the_hazard_a_positional_insert_cannot_write_once_the_column_exists(self):
        chainwatch.dodaj_kolicinu(self.h)
        with self.assertRaises(sqlite3.OperationalError):
            self.h.execute("INSERT OR IGNORE INTO chain_trades VALUES (?,?,?,?,?,?)", ("x", W(1), MA, "buy", NOW, 0.1))

    def test_no_positional_insert_into_chain_trades_is_left_in_production_code(self):
        for rel in ("kol/chainwatch.py", "live/store.py", "kol/vezani.py"):
            with open(os.path.join(ROOT, rel)) as f:
                self.assertIsNone(re.search(r"INTO chain_trades VALUES", f.read()), rel)

    def test_every_hook_of_ingest_gets_six_fields(self):
        chainwatch.dodaj_kolicinu(self.h)
        self.h.commit()
        seen = {}
        from events import hooks
        from fast import enqueue
        from wallets import kopija_demo
        with mock.patch.object(kopija_demo, "note_fills", side_effect=lambda pl, rows: seen.setdefault("kd", rows)), \
                mock.patch.object(hooks, "chain_ingested", side_effect=lambda pl, rows, tr: seen.setdefault("ev", rows)), \
                mock.patch.object(enqueue, "from_chain", side_effect=lambda pl, rows: seen.setdefault("fast", rows)):
            self.ingest(swap("h1", W(1), MA, "buy", NOW, 10.0))
        self.assertEqual(sorted(seen), ["ev", "fast", "kd"])
        for rows in seen.values():
            self.assertEqual([len(r) for r in rows], [6])


# ---------- the night step (step 3, 15.1, 15.2, 15.12) ---------------------------------------------------------------

class Night(Base):
    def seed(self):
        self.h.executemany("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)", [
            ("a1", W(1), MA, "buy", NOW - 5 * D, 0.5), ("a2", W(1), MA, "sell", NOW - 2 * D, None),
            ("b1", W(4), MB, "buy", NOW - 2 * D, 0.2), ("x1", W(5), MX, "buy", NOW - D, 0.9),
            ("k1", W(6), MK, "buy", NOW - D, 0.9)])
        self.h.commit()

    def test_switched_off_does_nothing(self):
        self.seed()
        self.assertEqual(self.noc(cfg=dict(self.cfg, dubina={"on": False, "kolicina": True})), {"status": "iskljuceno"})
        self.assertNotIn("token_amount", cols(self.h))
        self.assertIsNone(self.kv("wh_dugo"))

    def test_outside_the_night_and_without_a_database_nothing_is_written(self):
        self.seed()
        with mock.patch.object(rotacija, "night_ok", lambda now=None: False):
            self.assertEqual(self.noc(cfg=dict(self.cfg, dubina={"kolicina": True})), {"status": "izvan_noci"})
            self.assertNotIn("token_amount", cols(self.h))
            self.assertIsNone(self.kv("wh_dugo"))
            self.assertEqual(self.noc(force=True)["status"], "ok")   # by hand, on purpose
        nema = os.path.join(self.tmp, "nema", "hype.db")
        self.con.execute("DELETE FROM kv")
        self.assertEqual(vezani.noc(self.con, self.cfg, NOW, dict(self.p, hype=nema), quiet), {"status": "nema_baze"})
        self.assertFalse(os.path.exists(nema))

    def test_no_deep_set_one_try_per_gap_and_no_long_table(self):
        self.seed()
        lines = []
        with mock.patch.object(vezani, "_skup", lambda svi=False: []):
            self.assertEqual(self.noc(log=lines.append), {"status": "nema_skupa"})
            self.assertEqual(self.noc(now=NOW + 3600, log=lines.append), {"status": "nije_na_redu"})
        self.assertEqual(len(lines), 1)
        self.assertIsNone(self.h.execute("SELECT 1 FROM sqlite_master WHERE name='chain_trades_dugo'").fetchone())
        self.assertNotIn("token_amount", cols(self.h))   # kolicina ships off
        self.assertIsNone(self.con.execute("SELECT 1 FROM sqlite_master WHERE name='wh_veza'").fetchone())

    def test_one_empty_read_after_a_good_step_is_tried_again_in_the_same_night(self):
        """21.12. (1-HW-B3): the ties must not grow older than veze_max_h because of one unreadable read."""
        self.h.execute("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)", ("s1", W(1), MA, "buy", NOW - D, 0.1))
        self.h.commit()
        self.assertEqual(self.noc()["status"], "ok")
        with mock.patch.object(vezani, "_skup", lambda svi=False: []):
            self.assertEqual(self.noc(now=NOW + D)["status"], "nema_skupa")
            self.assertEqual(self.noc(now=NOW + D + 1200)["status"], "nije_na_redu")   # not every round
        self.assertEqual(self.kv("wh_dugo")["ts"], NOW)
        self.assertEqual(self.noc(now=NOW + D + 3600)["status"], "ok")
        self.assertEqual(self.kv("wh_dugo")["ts"], NOW + D + 3600)
        self.assertNotIn("pokusaj", self.kv("wh_dugo"))

    def test_defaults_ship_both_switches_off(self):
        with open(os.path.join(ROOT, "kol", "config.json")) as f:
            blok = json.load(f)["chain"]["dubina"]
        self.assertEqual(blok, vezani.DEFAULT)
        self.assertEqual((blok["on"], blok["kolicina"], blok["primijeni"], blok["mjesta"]), (True, False, False, 300))
        self.assertEqual(vezani.config({}), vezani.DEFAULT)

    def test_copy_members_and_former_members_only_and_never_touch_the_live_table(self):
        self.seed()
        before = self.h.execute("SELECT * FROM chain_trades ORDER BY sig").fetchall()
        lines = []
        r = self.noc(log=lines.append)
        self.assertEqual((r["status"], r["novih"], r["veza"]), ("ok", 3, 1))
        self.assertNotIn("token_amount", cols(self.h))   # kolicina off: no ALTER
        dugo = self.h.execute("SELECT sig, mint, token_amount FROM chain_trades_dugo ORDER BY sig").fetchall()
        self.assertEqual(dugo, [("a1", MA, None), ("a2", MA, None), ("b1", MB, None)])
        self.assertEqual(self.h.execute("SELECT * FROM chain_trades ORDER BY sig").fetchall(), before)
        # ties: the member's trader only (not the former member's, not the candidate's, not the stranger's)
        self.assertEqual(self.con.execute("SELECT wallet, mint, src, ts, n, updated FROM wh_veza").fetchall(),
                         [(W(1), MA, "webhook", NOW - 2 * D, 2, NOW)])
        st = self.kv("wh_dugo")
        self.assertEqual((st["ts"], st["do"], st["mintovi"], st["clanova"], st["redaka"], st["veza"]),
                         (NOW, NOW, sorted([MA, MB]), 1, 3, 1))
        self.assertTrue(lines[0].startswith("dugo: +3 redaka (ukupno 3, 2 tokena); veze s dubokim skupom: 1 novčanika"))
        self.assertEqual(self.noc(now=NOW + 3600)["status"], "nije_na_redu")
        self.assertEqual(self.noc(now=NOW + D)["novih"], 0)   # the same days again: nothing new

    def test_the_column_comes_with_kolicina_and_a_late_amount_is_filled_by_the_recopy(self):
        self.seed()
        self.h.execute("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)", ("l1", W(1), MA, "sell", NOW - 3600, None))
        self.h.commit()
        self.noc()
        cfg = dict(self.cfg, dubina={"mjesta": 6, "kopija": True, "kolicina": True})
        lines = []
        r = self.noc(now=NOW + D, cfg=cfg, log=lines.append)
        self.assertEqual(r["novih"], 0)
        self.assertIn("dugo: stupac količine dodan, od sada svaki swap čuva količinu tokena", lines)
        self.assertIn("token_amount", cols(self.h))
        self.assertTrue(self.h.execute("SELECT 1 FROM sqlite_master WHERE name='chain_trades_kol'").fetchone())
        self.ingest(swap("l1", W(1), MA, "sell", NOW - 3600, 400.0),    # the amount of a row copied without one
                    swap("a3", W(2), MA, "buy", NOW + D - 60, 70.0))     # a new swap keeps its amount
        lines = []
        r = self.noc(now=NOW + 2 * D, cfg=cfg, log=lines.append)
        self.assertEqual(r["novih"], 1)
        self.assertNotIn("stupac", " ".join(lines))   # said once
        self.assertEqual(dict(self.h.execute("SELECT sig, token_amount FROM chain_trades_dugo")),
                         {"a1": None, "a2": None, "a3": 70.0, "b1": None, "l1": 400.0})

    def test_a_token_new_in_the_set_gets_its_rows_from_the_live_tables_first_day(self):
        self.seed()
        self.noc()
        novi = SKUP + [{"mint": MX, "status": "u_skupu"}]
        self.h.execute("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)", ("x0", W(5), MX, "buy", NOW - 5 * D + 60, 0.1))
        self.h.commit()
        with mock.patch.object(vezani, "_skup", lambda svi=False: novi):
            self.assertEqual(self.noc(now=NOW + D)["novih"], 2)   # x0 is older than kopija_dana, still copied
        self.assertEqual(sorted(s for (s,) in self.h.execute("SELECT sig FROM chain_trades_dugo WHERE mint=?", (MX,))),
                         ["x0", "x1"])
        self.assertEqual(self.con.execute("SELECT mint FROM wh_veza WHERE wallet=?", (W(5),)).fetchone()[0], MX)

    def test_a_tie_older_than_veza_d_is_not_renewed(self):
        self.h.execute("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)", ("a1", W(1), MA, "buy", NOW - D, 0.5))
        self.h.commit()
        self.noc()
        self.noc(now=NOW + 40 * D)
        self.assertEqual(self.con.execute("SELECT updated FROM wh_veza").fetchall(), [(NOW,)])   # the row stays, unrenewed
        self.assertEqual(vezani.veze(self.con, vezani.config(self.cfg), NOW + 40 * D), {})

    def test_the_module_never_removes_a_row(self):
        with open(os.path.join(ROOT, "kol", "vezani.py")) as f:
            src = f.read()
        self.assertIsNone(re.search(r"\b(DELETE|DROP)\b", src))


class Copy(Base):
    """21.12. (1-HW-B1): wallets/potoken and the chart markers read chain_trades_dugo as soon as it exists, so the long
    copy is a user-visible change and has its own switch, off by default."""
    off = {"max_wallets": 12, "resync_h": 24, "dubina": {"mjesta": 6}}
    on = {"max_wallets": 12, "resync_h": 24, "dubina": {"mjesta": 6, "kopija": True}}

    def page(self, now):
        from wallets import potoken
        r = potoken._izracun(MA, now, 0, dict(potoken.putovi(), hype=self.p["hype"])) or {}
        return r.get("dugo"), r.get("pocetak")

    def days(self, cfg, n=10):
        """14 days in the live table, then n days: a new swap, the daily prune to 14 days, the night step."""
        self.h.executemany("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)",
                           [(f"s{i}", W(i), MA, "buy", NOW - i * D - 100, 1.0) for i in range(14)])
        self.h.commit()
        self.noc(cfg=cfg)
        for d in range(1, n + 1):
            self.h.execute("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)",
                           (f"n{d}", W(50 + d), MA, "buy", NOW + d * D - 100, 1.0))
            self.h.execute("DELETE FROM chain_trades WHERE ts < ?", (NOW + d * D - 14 * D,))   # ops/prune, the test's own
            self.h.commit()
            self.assertEqual(self.noc(now=NOW + d * D, cfg=cfg)["status"], "ok")

    def test_by_default_the_coin_page_reads_what_it_reads_today(self):
        self.assertFalse(vezani.DEFAULT["kopija"])
        shema = self.h.execute("SELECT name FROM sqlite_master ORDER BY name").fetchall()
        lines = []
        self.assertEqual(self.noc(cfg=self.off, log=lines.append, now=NOW - D)["novih"], 0)
        self.assertTrue(lines[0].startswith("dugo: duga kopija je isključena, ništa se ne kopira; veze"))
        self.days(self.off)
        self.assertEqual(self.h.execute("SELECT name FROM sqlite_master ORDER BY name").fetchall(), shema)
        dugo, pocetak = self.page(NOW + 10 * D)
        self.assertEqual((dugo["novcanika"], dugo["od_ts"], pocetak), (14, NOW - 3 * D - 100, NOW - 3 * D - 100))
        # the ties and the trial are still made, from the live table
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM wh_veza WHERE updated = ?", (NOW + 10 * D,)).fetchone()[0], 14)
        st = self.kv("wh_dugo")
        self.assertEqual((st["ts"], st["do"], st["mintovi"], st["redaka"], st["kopija"]), (NOW + 10 * D, 0, [], 0, False))

    def test_with_the_switch_the_long_copy_deepens_the_page(self):
        self.days(self.on)
        dugo, pocetak = self.page(NOW + 10 * D)
        self.assertEqual((dugo["novcanika"], dugo["od_ts"]), (24, NOW - 13 * D - 100))
        self.assertTrue(self.kv("wh_dugo")["kopija"])

    def test_turned_on_later_the_first_copy_starts_at_the_live_tables_first_row(self):
        self.days(self.off, n=3)
        r = self.noc(now=NOW + 4 * D, cfg=self.on)
        self.assertEqual(r["novih"], self.h.execute("SELECT COUNT(*) FROM chain_trades").fetchone()[0])
        self.assertEqual(self.kv("wh_dugo")["mintovi"], sorted([MA, MB]))

    def test_off_and_on_again_nothing_is_removed_and_the_gap_is_copied(self):
        self.days(self.on, n=2)
        n = self.h.execute("SELECT COUNT(*) FROM chain_trades_dugo").fetchone()[0]
        for d in (3, 4, 5, 6):
            self.h.execute("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)", (f"g{d}", W(70 + d), MA, "buy", NOW + d * D - 100, 1.0))
            self.h.commit()
            self.assertEqual(self.noc(now=NOW + d * D, cfg=self.off)["novih"], 0)
        self.assertEqual(self.h.execute("SELECT COUNT(*) FROM chain_trades_dugo").fetchone()[0], n)
        self.assertEqual((self.kv("wh_dugo")["do"], self.kv("wh_dugo")["redaka"]), (NOW + 2 * D, n))
        self.assertEqual(self.noc(now=NOW + 7 * D, cfg=self.on)["novih"], 4)


# ---------- the seats (step 4, 15.1, 15.2, 15.4, 15.5, 15.7) -------------------------------------------------------

class Seats(Base):
    def setUp(self):
        super().setUp()
        self.pool = [W(i) for i in range(12)]
        self.con.executemany("INSERT INTO kol_ids (wallet, source, rank) VALUES (?, 'kolscan', ?)",
                             [(w, i) for i, w in enumerate(self.pool)])
        self.con.commit()
        self.on = dict(self.cfg, dubina={"mjesta": 6, "primijeni": True})

    def wanted(self, cfg=None, now=NOW + 3600, **kw):
        return chainwatch.wanted(self.con, cfg or self.cfg, wallet_db=self.p["wallets"], now=now, **kw)

    def tie(self, *idx, ts=NOW):
        self.con.executescript(vezani.VEZA)
        self.con.executemany("INSERT OR REPLACE INTO wh_veza VALUES (?,?,?,?,?,?)",
                             [(W(i), MA, "webhook", ts - 60, 1, ts) for i in idx])
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('wh_dugo', ?)", (json.dumps({"ts": ts, "do": ts}),))
        self.con.commit()

    def follow(self, i):
        lg = sqlite3.connect(self.p["league"])
        lg.execute("INSERT INTO follows VALUES (1, 'igrac', 'wallet', ?, 1)", (W(i),))
        lg.commit()
        lg.close()

    def test_default_off_the_list_is_the_old_list_and_no_tie_is_read(self):
        old = self.wanted(_stari=True)
        self.assertEqual(old, self.pool)
        self.tie(9, 10, 11)
        with mock.patch.object(vezani, "veze", side_effect=AssertionError("read")), \
                mock.patch.object(vezani, "_izvori", side_effect=AssertionError("read")):
            self.assertEqual(self.wanted(), old)                                  # the shipped block
            self.assertEqual(self.wanted({"max_wallets": 12}), old)               # no block at all
        self.assertIsNone(self.kv("wh_mjesta"))

    def test_applied_without_usable_ties_is_the_old_list(self):
        old = self.wanted(_stari=True)
        self.assertEqual(self.wanted(self.on), old)                               # no night step yet
        self.tie(9, ts=NOW - 49 * 3600 + 3600)
        self.assertEqual(self.wanted(self.on, now=NOW + 3600 + 1), old)           # ties older than 48 h
        self.tie(9)
        self.assertEqual(self.wanted(dict(self.on, dubina={"mjesta": 6, "primijeni": True, "on": False})), old)
        self.assertEqual(self.wanted(dict(self.on, dubina={"mjesta": 12, "primijeni": True})), old)   # pool not larger
        with mock.patch.object(vezani, "veze", side_effect=RuntimeError("x")):
            self.assertEqual(self.wanted(self.on), old)                           # any doubt
        self.assertIsNone(self.kv("wh_mjesta"))

    def test_applied_tied_first_then_the_fill_in_the_pools_order(self):
        self.tie(9, 10, 3)
        self.follow(11)
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('rot_pinned', ?)", (json.dumps([W(8)]),))
        self.con.commit()
        pool = self.wanted(_stari=True)
        self.assertEqual(set(pool), set(self.pool))
        lines = io.StringIO()
        with contextlib.redirect_stdout(lines):
            got = self.wanted(self.on)
        sjede = {W(11), W(8), W(9), W(10), W(3)}
        self.assertEqual(len(got), 6)
        self.assertTrue(sjede <= set(got))
        self.assertEqual(got, [w for w in pool if w in set(got)])                 # 15.4: the pool's relative order
        self.assertEqual(len(set(got) - sjede), 1)                                # one fill seat
        rec = self.kv("wh_mjesta")
        self.assertEqual(rec["n"], {"obavezni": 2, "vezani": 3, "popuna": 1})
        self.assertEqual((rec["proba"], rec["mjesta"], rec["razlog"]), (False, 6, vezani.RAZLOG))
        self.assertEqual(rec["wallets"], sorted(set(pool) - set(got)))
        self.assertEqual(sum(v[0] for v in rec["skupine"].values()), 12)
        self.assertEqual(sum(v[1] for v in rec["skupine"].values()), 6)
        self.assertEqual(rec["skupine"]["liga"], [1, 0])
        out = lines.getvalue()
        self.assertIn("chain: mjesta 6 (duboki skup): obavezni 2, vezani 3, popuna 1; bez mjesta 6 od 12:", out)
        self.assertNotIn("PROBA", out)
        for w in self.pool:
            self.assertNotIn(w[:8], out)                                          # counts only, never an address
        lines = io.StringIO()
        with contextlib.redirect_stdout(lines):
            self.assertEqual(self.wanted(self.on, now=NOW + 7200), got)
        self.assertEqual(lines.getvalue(), "")                                    # nothing changed: no line, no write
        self.assertEqual(self.kv("wh_mjesta")["ts"], rec["ts"])

    def test_samo_vezani_seats_only_the_obligatory_and_the_tied(self):
        self.tie(9, 10)
        self.follow(11)
        with contextlib.redirect_stdout(io.StringIO()):
            got = self.wanted(dict(self.on, dubina={"mjesta": 6, "primijeni": True, "samo_vezani": True}))
        self.assertEqual(sorted(got), sorted([W(9), W(10), W(11)]))

    def test_under_the_plan_brake_the_list_is_todays_element_by_element(self):
        from usage import heliuskocnica
        self.tie(9, 10, 11)
        with mock.patch.object(heliuskocnica, "state", lambda *a, **k: "stop"), \
                mock.patch.object(heliuskocnica, "BASE_WALLETS", 6), contextlib.redirect_stdout(io.StringIO()):
            old = self.wanted(_stari=True)
            self.assertEqual(len(old), 6)
            self.assertEqual(self.wanted(self.on), old)

    def test_a_proven_wallet_keeps_its_seat_and_a_new_follow_is_seated_at_once(self):
        from wallets import dokazani
        self.tie(0, 1, 2, 3, 4, 5, 6)                                             # the tied alone would fill 6 seats
        with mock.patch.object(dokazani, "current", lambda path=None: {W(11)}), contextlib.redirect_stdout(io.StringIO()):
            got = self.wanted(self.on)
            self.assertIn(W(11), got)
            self.assertEqual(len(got), 6)
            self.assertEqual(self.kv("wh_mjesta")["skupine"]["dokazani"], [1, 0])
            self.follow(10)                                                       # after the night step
            got = self.wanted(self.on)
            self.assertTrue({W(10), W(11)} <= set(got))
            self.assertEqual(len(got), 6)

    def test_one_hygiene_line_per_call(self):
        from wallets import hygiene

        def screen(groups, where, now=None, wallet_db=None, hype_db=None, r=None, log=print):
            if log:
                log("higijena kopiranja (webhook): izbačeno 1 od 2 novčanika")
            return groups, {}
        self.tie(9, 10)
        with mock.patch.object(hygiene, "screen", screen):
            for cfg in (self.cfg, self.on):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.wanted(cfg)
                self.assertEqual(out.getvalue().count("higijena"), 1, cfg)

    def test_a_kol_db_that_cannot_be_written_still_gives_the_list(self):
        self.tie(9, 10)
        self.con.close()
        self.con = sqlite3.connect(f"file:{self.p['kol']}?mode=ro", uri=True)
        self.addCleanup(self.con.close)
        got = self.wanted(self.on)
        self.assertEqual(len(got), 6)
        self.assertTrue({W(9), W(10)} <= set(got))
        self.assertIsNone(self.kv("wh_mjesta"))

    def test_the_trial_records_and_applies_nothing(self):
        self.insajderi = [W(20), W(21)]                                           # two demo-insider wallets in the pool
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('chain_hook', ?)",
                         (json.dumps({"id": "h", "wallets": ["Z"], "ts": NOW}),))
        self.h.executemany("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)",
                           [(f"s{i}", W(i), MA, "buy", NOW - D, 0.1) for i in (8, 9, 20)])
        self.h.commit()
        self.con.commit()
        hook = self.kv("chain_hook")
        old = self.wanted()
        lines, out = [], io.StringIO()
        with contextlib.redirect_stdout(out):
            r = self.noc(log=lines.append)
        self.assertEqual(out.getvalue(), "")                                      # the trial prints no hygiene line
        rec = self.kv("wh_mjesta")
        self.assertTrue(rec["proba"])
        self.assertEqual(r["proba"], rec)
        self.assertEqual(rec["n"]["vezani"], 3)
        self.assertEqual(rec["mjesta"], 6)
        self.assertEqual(sum(v[0] for v in rec["skupine"].values()), len(old))
        self.assertEqual(sum(v[1] for v in rec["skupine"].values()), len(rec["wallets"]))
        self.assertEqual(rec["skupine"]["demo insajderi"], [2, 1])
        self.assertEqual(len(lines), 2)
        self.assertIn("(duboki skup, PROBA, nije primijenjeno): obavezni 0, vezani 3, popuna 3; bez mjesta 6 od 12: "
                      "demo insajderi 1/2, insider_copy 0/0, KOL ljestvice 5/10,", lines[1])
        self.assertTrue(lines[1].endswith("(ništa se ne briše)"))
        self.assertEqual(self.kv("chain_hook"), hook)
        self.assertEqual(self.wanted(), old)
        # the weekly rotation does not count a tie while the list is only a trial
        self.assertEqual(vezani.korisni(self.p, [W(9), W(10)], NOW - 14 * D), {})
        # report: the daily line says it is a trial
        rotacija.ensure(self.con)
        self.con.commit()
        rep = rotacija.report(self.p["kol"], None, NOW + 3600)
        self.assertEqual(rep["mjesta"]["proba"], True)
        self.assertIn("; mjesta po dubokom skupu (proba): obavezni 0, vezani 3, popuna 3, bez mjesta 6; duga kopija 3 redaka",
                      rotacija.report_line(rep))

    def test_the_trial_is_the_same_without_the_long_copy(self):
        """21.12. (1-HW-B1): the shipped defaults (no long copy) still give the first night's trial its ties."""
        self.h.executemany("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)",
                           [(f"s{i}", W(i), MA, "buy", NOW - D, 0.1) for i in (8, 9, 3)])
        self.h.commit()
        self.noc()
        s_kopijom = self.kv("wh_mjesta")
        self.con.execute("DELETE FROM kv WHERE key IN ('wh_mjesta', 'wh_dugo')")   # the test's own reset
        self.con.execute("DELETE FROM wh_veza")
        self.h.execute("DROP TABLE chain_trades_dugo")
        self.h.commit()
        self.noc(cfg=dict(self.cfg, dubina={"mjesta": 6}))
        rec = self.kv("wh_mjesta")
        self.assertTrue(rec["proba"])
        self.assertEqual(rec["n"]["vezani"], 3)
        self.assertEqual({k: v for k, v in rec.items() if k != "ts"}, {k: v for k, v in s_kopijom.items() if k != "ts"})
        self.assertIsNone(self.h.execute("SELECT 1 FROM sqlite_master WHERE name='chain_trades_dugo'").fetchone())

    def test_the_trial_says_so_when_there_is_nothing_to_try(self):
        lines = []
        r = self.noc(log=lines.append)                                            # a set, but nobody traded it
        self.assertEqual(r["status"], "ok")
        self.assertIsNone(r["proba"])
        self.assertIn("noćas nema zapisa probe", lines[-1])
        self.assertNotIn("nema veza", lines[-1])                                  # the cause is not claimed (a busy file too)
        self.assertIsNone(self.kv("wh_mjesta"))

    def test_a_skipped_write_leaves_no_open_transaction(self):
        """21.12. (0-HW-R1): kol.db busy = the write is skipped at once, and the caller's connection is left clean."""
        for mode in ("delete", "wal"):
            path = os.path.join(self.tmp, f"busy_{mode}.db")
            a = sqlite3.connect(path, timeout=0.2)
            a.execute(f"PRAGMA journal_mode={mode}")
            a.execute("CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT)")
            a.commit()
            b = sqlite3.connect(path, timeout=30)
            a.execute("BEGIN IMMEDIATE")
            a.execute("INSERT INTO kv VALUES ('x', '1')")
            t0 = time.time()
            vezani._zapamti(b, NOW, [W(1), W(2)], [W(1)], {"obavezni": 0, "vezani": 1, "popuna": 0}, {}, True, quiet)
            self.assertLess(time.time() - t0, 5)                                  # never waits
            self.assertFalse(b.in_transaction, mode)
            a.commit()                                                            # the other writer is not held
            b.execute("INSERT INTO kv VALUES ('y', '2')")                         # and the next write works
            b.commit()
            self.assertEqual(vezani._kv(b, "wh_mjesta"), {})
            # a transaction the caller had open before is the caller's: it is not rolled back here
            a.execute("BEGIN IMMEDIATE")
            a.execute("INSERT INTO kv VALUES ('z', '3')")
            a.commit()
            b.execute("INSERT INTO kv VALUES ('mine', '1')")
            b.commit()
            self.assertEqual(b.execute("SELECT COUNT(*) FROM kv WHERE key = 'mine'").fetchone()[0], 1)
            a.close()
            b.close()

    def test_the_trial_line_does_not_blame_the_ties_when_the_write_was_skipped(self):
        self.h.executemany("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)",
                           [(f"s{i}", W(i), MA, "buy", NOW - D, 0.1) for i in (8, 9)])
        self.h.commit()
        lines = []
        with mock.patch.object(vezani, "_zapamti", lambda *a, **k: None):         # as when kol.db is busy
            r = self.noc(log=lines.append)
        self.assertIsNone(r["proba"])
        self.assertIn("zapis nije uspio", lines[-1])
        self.assertNotIn("nema veza", lines[-1])

    def test_a_wallet_on_both_demo_lists_counts_as_demo_insajderi(self):
        """21.12. (1-HW-B4): the groups of the brief keep their order; "demo kopija" only splits "ostali"."""
        self.insajderi, self.kopija = [W(20), W(21)], [W(21), W(22)]
        self.assertEqual(vezani.SKUPINE, ("liga", "dokazani", "demo insajderi", "insider_copy", "zamjene",
                                          "KOL ljestvice", "demo kopija", "ostali"))
        izv = vezani._izvori(self.con, self.cfg, None)
        sk = vezani._skupine([W(20), W(21), W(22), W(0), "X"], {W(20)}, izv)
        self.assertEqual(sk["demo insajderi"], [2, 1])
        self.assertEqual(sk["demo kopija"], [1, 1])
        self.assertEqual(sk["KOL ljestvice"], [1, 1])
        self.assertEqual(sk["ostali"], [1, 1])

    def test_a_failing_trial_is_not_fatal(self):
        lines = []
        with mock.patch.object(vezani, "proba", side_effect=RuntimeError("x")):
            self.assertEqual(self.noc(log=lines.append)["status"], "ok")
        self.assertIn("proba mjesta nije uspjela", lines[-1])
        self.assertEqual(self.kv("wh_dugo")["ts"], NOW)

    def test_sync_with_the_switch_off_sends_the_old_list(self):
        self.tie(9, 10)
        sent = []
        with mock.patch.object(chainwatch, "hook_url", lambda: "https://x/hook/chain"), \
                mock.patch.object(chainwatch.store, "chain_key", lambda: "k"), \
                mock.patch.object(chainwatch, "wanted", wraps=chainwatch.wanted):
            chainwatch.sync(self.con, self.cfg, now=NOW, api=lambda m, path="", body=None: [] if m == "GET" else (sent.append(body) or {"webhookID": "h"}),
                            log=quiet)
        self.assertEqual(sent[-1]["accountAddresses"], self.pool)
        self.assertEqual(self.kv("chain_hook")["wallets"], self.pool)


# ---------- rotation, report, retention (steps 5 and 7) ----------------------------------------------------------------

class Rotation(Base):
    def setUp(self):
        super().setUp()
        self.cur = [W(i) for i in range(10)]
        self.h.executemany("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)",
                           [(f"s{i}", w, MA if i == 3 else MX, "buy", NOW - 10 * D, 0.1) for i, w in enumerate(self.cur)])
        self.h.commit()
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('chain_hook', ?)",
                         (json.dumps({"id": "h", "wallets": self.cur, "ts": NOW - D}),))
        self.con.commit()
        i = sqlite3.connect(self.p["insajderi"])
        i.execute("""CREATE TABLE i2_smart (wallet TEXT PRIMARY KEY, owner TEXT, cluster TEXT, roles TEXT, score REAL,
            n_jumps INTEGER, n_calls INTEGER, holder_profit REAL, last_buy_ts INTEGER, last_token TEXT, updated INTEGER)""")
        i.executemany("INSERT INTO i2_smart (wallet, score) VALUES (?, ?)", [(f"C{k:02d}" + "y" * 38, 100 - k) for k in range(10)])
        i.commit()
        i.close()
        rotacija.ensure(self.con)
        self.rcfg = {"max_wallets": 30, "rotacija": {"night_only": False, "cap_share": 1.0}}

    def rotate(self, p=None):
        return rotacija.rotate(self.con, self.rcfg, NOW + 3600, p or self.p, log=quiet, live_fn=lambda n: [],
                               precall_fn=lambda: [])

    def applied(self, proba):
        self.assertEqual(self.noc(cfg={"dubina": {}})["veza"], 1)                 # no max_wallets: no trial is run
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('wh_mjesta', ?)",
                         (json.dumps({"ts": NOW, "proba": proba, "mjesta": 6, "n": {}, "wallets": []}),))
        self.con.commit()

    def test_a_tied_wallet_is_never_parked_while_the_rule_is_applied(self):
        self.applied(False)
        r = self.rotate()
        self.assertEqual((r["status"], r["van"]), ("ok", 9))
        out = {w for (w,) in self.con.execute("SELECT wallet FROM rot_log WHERE action = 'out'")}
        self.assertEqual(out, set(self.cur) - {W(3)})
        self.assertEqual(rotacija.useful(self.p, self.cur, NOW - 14 * D), {W(3): "trgovao tokenom dubokog skupa"})

    def test_with_the_switch_off_the_rotation_judges_as_before(self):
        self.applied(True)
        self.assertEqual(rotacija.useful(self.p, self.cur, NOW - 14 * D), {})
        self.assertEqual(self.rotate()["van"], 10)

    def test_stale_ties_do_not_count_in_the_rotation(self):
        """21.12. (0-HW-R2): the night step stopped, the list is back on the old rule (veze() None): so is the rotation."""
        self.applied(False)
        c = vezani.config(None)
        self.assertEqual(vezani.korisni(self.p, self.cur, NOW - 14 * D, now=NOW + 47 * 3600),
                         {W(3): "trgovao tokenom dubokog skupa"})
        self.assertIsNotNone(vezani.veze(self.con, c, NOW + 47 * 3600))
        self.assertEqual(vezani.korisni(self.p, self.cur, NOW - 14 * D, now=NOW + 49 * 3600), {})
        self.assertIsNone(vezani.veze(self.con, c, NOW + 49 * 3600))
        with mock.patch.object(vezani.time, "time", lambda: NOW + 3 * D):
            self.assertEqual(rotacija.useful(self.p, self.cur, NOW - 14 * D), {})

    def test_switching_the_rule_off_ends_the_applied_state_at_the_next_night(self):
        """21.12. (0-HW-R2, 1-HW-B2): primijeni back to false, and no trial writes a record (here: no max_wallets, as
        when the pool is not larger than the seats): the stored record becomes a trial again, contents kept."""
        self.applied(False)
        rec = self.kv("wh_mjesta")
        self.assertEqual(self.noc(now=NOW + D, cfg={"dubina": {"primijeni": True}})["status"], "ok")
        self.assertEqual(self.kv("wh_mjesta"), rec)                               # applied: untouched
        self.assertEqual(self.noc(now=NOW + 2 * D, cfg={"dubina": {}})["status"], "ok")
        self.assertEqual(self.kv("wh_mjesta"), dict(rec, proba=True))
        self.assertEqual(rotacija.useful(self.p, self.cur, NOW - 14 * D), {})
        self.assertIn("(proba)", rotacija.report_line(rotacija.report(self.p["kol"], None, NOW + 2 * D + 60)))

    def test_switching_the_module_off_ends_the_applied_state_too(self):
        self.applied(False)
        rec = self.kv("wh_mjesta")
        self.assertEqual(self.noc(now=NOW + D, cfg={"dubina": {"on": False}}), {"status": "iskljuceno"})
        self.assertEqual(self.kv("wh_mjesta"), dict(rec, proba=True))
        self.assertEqual(self.kv("wh_dugo")["ts"], NOW)                           # nothing else ran
        self.assertEqual(rotacija.useful(self.p, self.cur, NOW - 14 * D), {})
        line = rotacija.report_line(rotacija.report(self.p["kol"], None, NOW + 9 * D))
        self.assertNotIn("zastarjele", line)
        self.assertEqual(self.noc(now=NOW + 2 * D, cfg={"dubina": {"on": False}}), {"status": "iskljuceno"})
        self.assertEqual(self.kv("wh_mjesta"), dict(rec, proba=True))             # a trial record is left alone

    def test_without_a_night_step_the_rotation_judges_as_before(self):
        self.assertEqual(rotacija.useful(self.p, self.cur, NOW - 14 * D), {})
        self.assertEqual(self.rotate()["van"], 10)

    def test_an_unreadable_kol_db_is_still_a_source_error(self):
        bad = dict(self.p, kol=os.path.join(self.tmp, "bad.db"))
        with open(bad["kol"], "wb") as f:
            f.write(b"not a database" * 100)
        self.assertEqual(self.rotate(bad)["status"], "greska_izvora")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM rot_log").fetchone()[0], 0)

    def test_candidates_and_replacement_sources_are_as_on_main(self):
        self.applied(False)
        self.assertEqual({s for _w, s in rotacija.candidates(self.p, rotacija.config(self.rcfg)[0], set(), lambda n: [])},
                         {"insajderi"})
        self.assertEqual(sorted(self.rotate()["izvori_zamjena"]), ["groupdisc", "insajderi", "povijest"])

    def test_report_line(self):
        self.assertEqual(rotacija.report(self.p["kol"], None, NOW).get("mjesta"), None)
        base = rotacija.report_line(rotacija.report(self.p["kol"], None, NOW))
        self.assertNotIn("dubok", base)
        self.noc(cfg={"dubina": {}})
        line = rotacija.report_line(rotacija.report(self.p["kol"], None, NOW + 3600))
        self.assertEqual(line, base + "; duga kopija isključena")                 # the copy switch ships off
        self.noc(cfg={"dubina": {"kopija": True}}, force=True)
        line = rotacija.report_line(rotacija.report(self.p["kol"], None, NOW + 3600))
        self.assertEqual(line, base + "; duga kopija 1 redaka")                   # a night step, no seats record yet
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('wh_mjesta', ?)",
                         (json.dumps({"ts": NOW, "proba": False, "mjesta": 6, "n": {}, "wallets": []}),))
        self.con.commit()
        line = rotacija.report_line(rotacija.report(self.p["kol"], None, NOW + 3600))
        self.assertIn("; mjesta po dubokom skupu: obavezni 0, vezani 0, popuna 0, bez mjesta 0; duga kopija 1 redaka", line)
        line = rotacija.report_line(rotacija.report(self.p["kol"], None, NOW + 49 * 3600))
        self.assertTrue(line.endswith("; veze s dubokim skupom zastarjele, webhook po dosadašnjem pravilu"))
        self.con.execute("UPDATE kv SET value = ? WHERE key = 'wh_mjesta'", (json.dumps({"proba": True, "n": {}, "wallets": []}),))
        self.con.commit()
        self.assertEqual(rotacija.report_line(rotacija.report(self.p["kol"], None, NOW + 49 * 3600)), base)

    def test_night_survives_a_failing_step_and_runs_the_rest(self):
        lines, ran = [], []
        with mock.patch.object(rotacija, "paths", lambda over=None: self.p), \
                mock.patch.object(vezani, "noc", side_effect=RuntimeError("pukao")), \
                mock.patch.object(rotacija, "transfers_batch", side_effect=lambda *a, **k: ran.append(1) or {"status": "ok"}):
            out = rotacija.night(self.con, self.rcfg, NOW, log=lines.append)
        self.assertEqual(out["dugo"]["status"], "greska")
        self.assertIn("dugo: nije uspjelo, sve ostaje kao jučer: pukao", lines)
        self.assertEqual(ran, [1])
        self.assertIn("rotacija", out)

    def test_night_runs_the_step_first(self):
        with mock.patch.object(rotacija, "paths", lambda over=None: self.p), \
                mock.patch.object(rotacija, "transfers_batch", lambda *a, **k: {"status": "ok"}):
            out = rotacija.night(self.con, dict(self.rcfg, dubina={"kopija": True}), NOW, log=quiet)
        self.assertEqual(list(out)[0], "dugo")
        self.assertEqual(out["dugo"]["status"], "ok")
        self.assertEqual(self.h.execute("SELECT COUNT(*) FROM chain_trades_dugo").fetchone()[0], 1)


class Kept(Base):
    def test_retention_keeps_the_wallets_without_a_seat(self):
        from ops import retencija
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('chain_hook', ?)", (json.dumps({"wallets": [W(1)]}),))
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('wh_mjesta', ?)", (json.dumps({"wallets": [W(2), W(3)]}),))
        self.con.commit()
        allw, per = retencija.keep_wallets({"kol": self.p["kol"]})
        self.assertTrue({W(1), W(2), W(3)} <= allw)
        self.assertEqual(per["bez mjesta u webhooku"], 2)
        self.assertEqual(per["praćeni (Helius webhook)"], 1)

    def test_the_long_copy_is_never_archived_out_of_hype_db(self):
        from ops import arhiva
        self.assertIsNone(arhiva.key_of("hype", "chain_trades_dugo", {"sig", "wallet", "mint", "side", "ts", "sol"}))
        self.assertIsNone(arhiva.key_of("hype", "chain_trades", {"sig", "wallet", "mint"}))


# ---------- a decided deep set and the one switch of the webhook list (21.12., finding 0-R1) -----------------------------

class OdlucenSkup(Base):
    """A DECIDED deep set in a real dubina.db, read by the real night step. With the block of kol/config.json as
    shipped (chain.dubina.primijeni false) the 20-minute sync sends Helius the same requests with the same wallet list
    in the same order as with no deep set at all, and that list is the old rule's (origin/main's code path). Only
    with `primijeni` true the list becomes the seats by the deep set."""

    def setUp(self):
        super().setUp()
        from kvaliteta import dubina
        self.dubina = dubina
        self.ddb = os.path.join(self.tmp, "dubina.db")
        for pt in (mock.patch.dict(os.environ, {"DUBINA_DB": self.ddb}), mock.patch.object(vezani, "_skup", _SKUP)):
            pt.start()
            self.addCleanup(pt.stop)
        dubina._CACHE.clear()
        self.addCleanup(dubina._CACHE.clear)
        with open(os.path.join(ROOT, "kol", "config.json"), encoding="utf-8") as f:
            self.blok = json.load(f)["chain"]["dubina"]                           # the shipped switches
        self.pool = [W(i) for i in range(12)]
        self.con.executemany("INSERT INTO kol_ids (wallet, source, rank) VALUES (?, 'kolscan', ?)",
                             [(w, i) for i, w in enumerate(self.pool)])
        self.h.executemany("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)",       # the last three of the pool traded MA
                           [(f"s{i}", W(i), MA, "buy", NOW - D, 0.1) for i in (9, 10, 11)])
        self.con.commit()
        self.h.commit()

    def decide(self):
        con = self.dubina.connect(self.ddb)
        con.execute("INSERT INTO skup (mint, simbol, ime, status, kod, vol24, odluka_ts) VALUES (?,?,?,?,?,?,?)",
                    (MA, "A", "A", self.dubina.U_SKUPU, "ok", 1e6, NOW - 3600))
        con.execute("INSERT OR REPLACE INTO kv VALUES ('odluka_ts', ?)", (str(NOW - 3600),))
        con.commit()
        con.close()
        self.dubina._CACHE.clear()
        self.assertEqual(self.dubina.mintovi(), frozenset({MA}))                  # decided and readable

    def cfg_of(self, **dx):
        """The shipped block; only the number of seats is scaled to the 12-wallet fixture."""
        return {"max_wallets": 12, "resync_h": 24, "dubina": dict(self.blok, mjesta=6, **dx)}

    def round(self, cfg):
        """The night step, then two sync rounds: every request sent to Helius, the stored webhook state, the list."""
        sent = []

        def api(m, path="", body=None):
            sent.append((m, path, json.loads(json.dumps(body))))
            return [] if m == "GET" else {"webhookID": "h"}
        night = self.noc(cfg=cfg)
        with mock.patch.object(chainwatch, "hook_url", lambda: "https://x/hook/chain"), \
                mock.patch.object(chainwatch.store, "chain_key", lambda: "k"), \
                mock.patch.object(time, "time", lambda: NOW + 3600), contextlib.redirect_stdout(io.StringIO()):
            r1 = chainwatch.sync(self.con, cfg, now=NOW + 3600, api=api, log=quiet)
            r2 = chainwatch.sync(self.con, cfg, now=NOW + 4800, api=api, log=quiet)
            lista = chainwatch.wanted(self.con, cfg, wallet_db=self.p["wallets"], now=NOW + 3600)
            stara = chainwatch.wanted(self.con, cfg, wallet_db=self.p["wallets"], now=NOW + 3600, _stari=True)
        return {"sent": sent, "sync": (r1, r2), "hook": self.kv("chain_hook"), "lista": lista, "stara": stara}, night

    def test_shipped_switch_sends_helius_exactly_what_it_sends_without_a_deep_set(self):
        self.assertIs(self.blok["primijeni"], False)
        base, night0 = self.round(self.cfg_of())                                  # no dubina.db
        self.assertFalse(os.path.exists(self.ddb))
        self.assertEqual(night0["status"], "nema_skupa")
        self.assertEqual([m for m, _p, _b in base["sent"]], ["GET", "POST"])      # one edit, the second round none
        self.assertEqual(base["sent"][-1][2]["accountAddresses"], self.pool)
        self.setUp()
        self.decide()
        got, night = self.round(self.cfg_of())
        self.assertEqual((night["status"], night["veza"]), ("ok", 3))             # the set was read, three ties exist
        self.assertTrue(night["proba"]["proba"])                                  # and a trial list was recorded
        self.assertEqual(len(night["proba"]["wallets"]), 6)
        self.assertEqual(got, base)                # same requests, same list and order, same stored webhook state
        self.assertEqual(got["lista"], got["stara"])                              # the old rule = origin/main's path
        self.assertEqual(got["lista"], self.pool)
        self.assertTrue(self.kv("wh_mjesta")["proba"])                            # still only a trial after the rounds

    def test_switch_on_seats_the_tied_wallets_first(self):
        self.decide()
        got, night = self.round(self.cfg_of(primijeni=True))
        self.assertEqual((night["status"], night["veza"]), ("ok", 3))
        self.assertNotIn("proba", night)
        lista = got["sent"][-1][2]["accountAddresses"]
        self.assertEqual([m for m, _p, _b in got["sent"]], ["GET", "POST"])
        self.assertEqual(len(lista), 6)
        self.assertTrue({W(9), W(10), W(11)} <= set(lista))                       # the tied ones sit
        self.assertEqual(lista, [w for w in self.pool if w in set(lista)])        # in the pool's order
        self.assertEqual(got["lista"], lista)
        self.assertEqual(got["stara"], self.pool)
        self.assertIs(self.kv("wh_mjesta")["proba"], False)


if __name__ == "__main__":
    unittest.main()
