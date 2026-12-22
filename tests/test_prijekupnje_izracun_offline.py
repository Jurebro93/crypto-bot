"""prijekupnje step 1 (21.12.2026), offline: the numbers, the base table, the job and the owner's list.

No look-ahead (buyers, base, creator; the base never includes the graduation day), one earlier token bought by three
wallets counts once, service and off-curve addresses are not counted, silence (no pool, program-derived creator,
unknown creator, no first-buyer rows, two pool rules, missing or locked files), no wallet in what is stored, the
creator count gate (statement trace), the job imports nothing of ui.* and starts no thread, the pool query matches
the Graduation card's.
"""
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import run_prijekupnje as RP  # noqa: E402
import test_prijekupnje_uzorak as U  # noqa: E402
from longtail import lt2  # noqa: E402
from prijekupnje import izracun, spremi  # noqa: E402

DAY = 86400


def _src(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _run(fn, *a, **k):
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn(*a, **k)
    return buf.getvalue()


class Brojevi(U.World):
    def za(self, mint=U.MINT, web=False, rates=None, baza=True):
        lcon, fcon, pcon = self.cons(baza)
        return izracun.za_mint(mint, lcon, fcon, pcon, izracun.stope() if rates is None else rates, web=web, now=U.NOW)

    def test_creator_counts_only_earlier_graduations(self):
        r = self.za()
        cr = r["javno"]["cr"]
        self.assertEqual((r["stanje"], r["pool"], r["grad_ts"]), ("ok", U.POOL, U.G))
        self.assertEqual((cr["n"], cr["citano"], cr["old_24h"], cr["died_24h"], cr["old_7d"], cr["alive_7d"]),
                         (3, 3, 3, 2, 3, 1))
        self.assertEqual((cr["first_ts"], cr["last_ts"]), (U.G - 40 * DAY, U.G - 20 * DAY))   # nothing after G
        self.assertEqual(cr["expected_died_24h"], 2)        # 3 tokens at the months' rate 0.5 = 1.5, a whole token
        self.assertEqual(cr["read_ts"], U.G + 600)
        self.assertNotIn("stands_out", cr)
        self.assertNotIn("rugs", cr)
        self.assertNotIn("items", cr)

    def test_later_tokens_without_a_creation_time_never_count_as_earlier(self):
        # 21.12. (review 0-P1): the frozen creator_history reads a pool row without created_ts as "created at 0",
        # so the creator's LATER tokens of that kind would enter the earlier record. No creator part then.
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = U.build(tmp.name)
        con = sqlite3.connect(p["lt"])
        for i in range(6):
            tok, pool = U.addr(f"kasni{i}"), U.addr(f"pool-kasni{i}")
            con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, "
                        "peak, launchpad) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (pool, tok, "late", "pumpswap", None, U.G + 2 * DAY, 6e-5, 60000.0, 12000, 6e-5, "pump.fun"))
            con.execute("INSERT INTO obs (pool, ts, age_h, price, vol_h24, fdv) VALUES (?,?,?,?,?,?)",
                        (pool, U.G + 2 * DAY, 1.0, 6e-5, 5000, 60000))
            con.execute("INSERT INTO obs (pool, ts, age_h, price, vol_h24, fdv) VALUES (?,?,?,?,?,?)",
                        (pool, U.G + 4 * DAY, 49.0, 1e-7, 0, 100))
            con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (tok, "curve", U.CREATOR, 0, U.G + 2 * DAY))
        con.commit()
        # the frozen helper does count them (the reason for the guard); if it ever stops, this line says so
        self.assertEqual(lt2.creator_history(con, U.CREATOR, before_ts=U.G, exclude_pool=U.POOL, now=U.NOW)["n"], 9)
        con.close()
        lcon = izracun.ro(p["lt"])
        self.addCleanup(lcon.close)
        r = izracun.za_mint(U.MINT, lcon, None, None, izracun.stope(), now=U.NOW)
        self.assertIsNone(r["javno"]["cr"])
        self.assertEqual(r["stanje"], "prazno")
        self.assertFalse(r["kreator_prevelik"])

    def test_no_month_rates_no_expected_figure(self):
        self.assertIsNone(self.za(rates={})["javno"]["cr"]["expected_died_24h"])
        os.rename(os.path.join(self.tmp.name, lt2.CACHE_NAME), os.path.join(self.tmp.name, "x.json"))
        try:
            izracun._RATES.clear()
            self.assertEqual(izracun.stope(), {})
        finally:
            os.rename(os.path.join(self.tmp.name, "x.json"), os.path.join(self.tmp.name, lt2.CACHE_NAME))

    def test_rates_come_from_the_cache_file_and_never_from_the_summary(self):
        with mock.patch.dict(sys.modules, {"ui.longtailpub": None}):     # importing it would fail
            self.assertEqual(set(izracun.stope().values()), {0.5})
        self.assertNotIn("summary", _src(izracun.__file__).split('"""', 2)[2])

    def test_first_buyers_merged_once_and_no_look_ahead(self):
        fb = self.za()["javno"]["fb"]
        self.assertEqual(fb["k"], 10)                      # twelve rows; the service and the off-curve address are out
        self.assertEqual(fb["span_s"], 11)                 # the last counted buyer is the row of second 11
        self.assertEqual(fb["t0"], U.G - 10 * DAY)         # the start of the period the page names (RA's week end)
        self.assertEqual((fb["j"], fb["n_min"], fb["n_max"]), (3, 1, 2))
        # RA was bought by three wallets and counts once; RC ended its week after the graduation; RS is the service's
        self.assertEqual((fb["n_tok"], fb["n_dead"], fb["n_x2"]), (2, 1, 1))

    def test_buyers_recorded_before_the_pool_time_give_no_timing(self):
        # 21.12. (review 0-P6): a negative difference means our two clocks disagree, not that the buys were at once
        import shutil
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fbp = os.path.join(tmp.name, "fb.db")
        shutil.copy(self.p["fb"], fbp)
        f = sqlite3.connect(fbp)
        self.addCleanup(f.close)
        f.execute("UPDATE fb SET ts = ts - 300 WHERE pool = ?", (U.POOL,))
        f.commit()
        lcon, _f, pcon = self.cons()
        fb = izracun.za_mint(U.MINT, lcon, f, pcon, {}, now=U.NOW)["javno"]["fb"]
        self.assertEqual(fb["k"], 10)
        self.assertIsNone(fb["span_s"])
        f.execute("UPDATE fb SET ts = ? WHERE pool = ?", (U.G, U.POOL))      # truly the same second: a real 0
        f.commit()
        self.assertEqual(izracun.za_mint(U.MINT, lcon, f, pcon, {}, now=U.NOW)["javno"]["fb"]["span_s"], 0)

    def test_buyer_counters_equal_the_frozen_first10_rule(self):
        """PLAN 2.1: one rule for an earlier record, longtail/check._first10 (fin_ts < created, another pool)."""
        from longtail import check
        res = {"pool": U.POOL, "created_ts": U.G}
        con = sqlite3.connect(self.p["lt"])
        self.addCleanup(con.close)
        with mock.patch.dict(os.environ, {"LONGTAIL_SHOW_WALLETS": "1"}):
            check._first10(res, con)
        shown = [b for b in res["first10"]["buyers"] if b["wallet"]]     # the listable ones of the first 10 rows
        self.assertEqual(len(shown), 8)
        per = [b["prior"]["n"] for b in shown if b["prior"]["n"]]
        fb = self.za()["javno"]["fb"]
        # our 10 counted wallets are those 8 and the two next rows (ranks 10 and 11), which have no earlier token
        self.assertEqual((len(per), min(per), max(per)), (fb["j"], fb["n_min"], fb["n_max"]))

    def test_base_is_time_matched_and_never_includes_the_graduation_day(self):
        fb = self.za()["javno"]["fb"]
        n, dead, x2 = U.expected_base(U.G - 10 * DAY, U.G)
        self.assertGreater(n, 50)
        self.assertEqual(fb["base_n"], n)
        self.assertEqual(fb["exp_dead"], round(2 * dead / n))
        self.assertEqual(fb["exp_x2"], round(2 * x2 / n))
        _l, _f, pcon = self.cons()
        last = (U.G // DAY) * DAY - 1                      # the last second of the day before the graduation day
        self.assertEqual(spremi.baza_za(pcon, U.G, U.G - 10 * DAY), spremi.baza_za(pcon, last + 1, U.G - 10 * DAY))
        later = spremi.baza_za(pcon, U.G + DAY, U.G - 10 * DAY)
        self.assertGreater(later[0], n)                    # the graduation day itself holds tokens: they are left out

    def test_without_the_base_table_no_expected_figures(self):
        fb = self.za(baza=False)["javno"]["fb"]
        self.assertEqual((fb["n_tok"], fb["base_n"], fb["exp_dead"], fb["exp_x2"]), (2, None, None, None))

    def test_base_is_rebuilt_only_when_the_file_changed(self):
        pcon = spremi.connect()
        self.addCleanup(pcon.close)
        n = spremi.baza_osvjezi(pcon, self.p["fb"])
        self.assertGreater(n, 30)
        self.assertEqual(pcon.execute("SELECT COUNT(*), MAX(day) - MIN(day) + 1 FROM baza").fetchone(), (n, n))
        self.assertEqual(spremi.baza_osvjezi(pcon, self.p["fb"]), 0)
        os.utime(self.p["fb"], (1, 1))
        self.assertEqual(spremi.baza_osvjezi(pcon, self.p["fb"]), n)
        tot = pcon.execute("SELECT n, dead, x2 FROM baza ORDER BY day DESC LIMIT 1").fetchone()
        self.assertEqual(tot[0], 300 + 4)                  # every measured token once (RA has three rec rows)

    def test_silence(self):
        self.assertIsNone(self.za(U.NIJE))                                  # no graduation pool: no answer
        r = self.za(U.DRUGI)
        self.assertEqual((r["stanje"], r["javno"]), ("drugi_pool", {"cr": None, "fb": None}))
        r = self.za(U.PDA)
        self.assertIsNone(r["javno"]["cr"])                                 # program-derived creator
        self.assertEqual(r["javno"]["fb"]["k"], 3)
        r = self.za(U.NEPOZNAT)
        self.assertEqual((r["stanje"], r["javno"]), ("prazno", {"cr": None, "fb": None}))

    def test_missing_files(self):
        lcon, _f, _p = self.cons()
        r = izracun.za_mint(U.MINT, lcon, None, None, {}, now=U.NOW)
        self.assertIsNone(r["javno"]["fb"])
        self.assertEqual(r["javno"]["cr"]["n"], 3)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.tmp.name, "nema.db")}):
            self.assertEqual(izracun.otvori(), (None, None))
        self.assertIsNone(spremi.ro(os.path.join(self.tmp.name, "nema2.db")))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "nema2.db")))

    def test_first_buyer_file_of_another_version_is_not_read(self):
        con = sqlite3.connect(self.p["fb"])
        con.execute("UPDATE meta SET value = '99' WHERE key = 'v'")
        con.commit()
        try:
            lcon, fcon = izracun.otvori()
            self.addCleanup(lcon.close)
            self.assertIsNone(fcon)
        finally:
            con.execute("UPDATE meta SET value = ? WHERE key = 'v'", (str(izracun.HK.FB_V),))
            con.commit()
            con.close()

    def test_creator_gate_by_statement_trace(self):
        lcon, fcon, pcon = self.cons()
        seen = []
        lcon.set_trace_callback(seen.append)
        walk = "SELECT DISTINCT token FROM creators WHERE creator=?"       # lt2._creator_pools, the start of the walk
        r = izracun.za_mint(U.VELIK, lcon, fcon, pcon, {}, web=True, now=U.NOW)
        self.assertTrue(r["kreator_prevelik"])
        self.assertIsNone(r["javno"]["cr"])
        self.assertTrue(any("COUNT(DISTINCT token)" in s for s in seen))
        self.assertFalse(any(s.startswith("SELECT DISTINCT token FROM creators") for s in seen), seen)
        del seen[:]
        r = izracun.za_mint(U.VELIK, lcon, fcon, pcon, {}, now=U.NOW)       # the job's bound is higher
        self.assertFalse(r["kreator_prevelik"])
        self.assertTrue(any(s.startswith(walk.split("=")[0]) for s in seen))
        del seen[:]
        with mock.patch.object(izracun, "KREATOR_MAX_JOB", 50):
            r = izracun.za_mint(U.VELIK, lcon, fcon, pcon, {}, now=U.NOW)
        self.assertTrue(r["kreator_prevelik"])
        self.assertFalse(any(s.startswith("SELECT DISTINCT token FROM creators") for s in seen))
        self.assertFalse(any("early_trades" in s for s in seen))

    def test_no_statement_reads_early_trades(self):
        lcon, fcon, pcon = self.cons()
        seen = []
        for c in (lcon, fcon, pcon):
            c.set_trace_callback(seen.append)
        izracun.za_mint(U.MINT, lcon, fcon, pcon, {}, now=U.NOW)
        self.assertTrue(seen)
        self.assertFalse([s for s in seen if "early_trades" in s])
        src = _src(izracun.__file__).split('"""', 2)[2]
        self.assertNotIn("early_trades", src)

    def test_web_budget_stops_the_read(self):
        lcon, fcon, pcon = self.cons()
        with mock.patch.object(izracun, "WEB_BUDZET_S", -1.0):
            with self.assertRaises(izracun.Prekoracenje):
                izracun.za_mint(U.MINT, lcon, fcon, pcon, {}, web=True, now=U.NOW)
        r = izracun.za_mint(U.MINT, lcon, fcon, pcon, {}, web=True, now=U.NOW)    # the handler is gone afterwards
        self.assertEqual(r["javno"]["cr"]["n"], 3)

    def test_pool_query_matches_the_graduation_card(self):
        from ui import tokenstranica as T
        lcon, _f, _p = self.cons()
        for mint in (U.MINT, U.DRUGI, U.PDA, U.NEPOZNAT, U.VELIK, U.NIJE):
            T._GRAD.clear()
            card = T._grad_row(mint)
            self.assertEqual(izracun.pool_kartice(lcon, mint), card["pool"] if card else None, mint)
        self.assertEqual(RP.FROZEN_D, T.SITEMAP_FROZEN_D)


REAL_CONFIG = spremi.config


class Posao(U.World):
    def setUp(self):
        super().setUp()
        # the job's behaviour is tested with its switch on; the file ships with it off (test_config_file)
        on = mock.patch.object(spremi, "config", side_effect=lambda path=None: (
            dict(REAL_CONFIG(), ukljuceno=True) if path is None else REAL_CONFIG(path)))
        on.start()
        self.addCleanup(on.stop)

    def test_pass_writes_rows_without_any_wallet(self):
        out = _run(RP.prolaz, now=U.NOW, noc=False)
        self.assertRegex(out, r"prijekupnje: redaka 5, s kreatorom 2, s kupcima 2, drugi_pool 1, kreator_prevelik 0, "
                              r"najsporiji kreator \d+ ms, baza redaka \d+, bez poola 1, grešaka 0")
        con = sqlite3.connect(self.p["pk"])
        self.addCleanup(con.close)
        rows = con.execute("SELECT mint, stanje, pool, grad_ts, javno, v FROM kartica ORDER BY mint").fetchall()
        self.assertEqual({r[0]: r[1] for r in rows},
                         {U.MINT: "ok", U.DRUGI: "drugi_pool", U.PDA: "ok", U.NEPOZNAT: "prazno", U.VELIK: "ok"})
        self.assertEqual([c[1] for c in con.execute("PRAGMA table_info(kartica)")],
                         ["mint", "ts", "stanje", "pool", "grad_ts", "javno", "v"])      # no private column
        dump = "\n".join(str(x) for x in con.iterdump())
        for w in U.ALL_WALLETS:
            for piece in (w, w[:4], w[-4:]):
                self.assertNotIn(piece, "\n".join(r[4] for r in rows), w)
            self.assertNotIn(w, dump)
        main = json.loads(next(r[4] for r in rows if r[0] == U.MINT))
        self.assertEqual(main["fb"]["n_tok"], 2)
        self.assertIsNotNone(main["fb"]["base_n"])          # the base was built in the same pass, before the tokens
        self.assertFalse(re.search(r"[1-9A-HJ-NP-Za-km-z]{32,44}", "\n".join(r[4] for r in rows)))

    def test_second_pass_computes_nothing_and_old_tokens_are_never_redone(self):
        _run(RP.prolaz, now=U.NOW, noc=False)
        self.assertIn("redaka 0,", _run(RP.prolaz, now=U.NOW + 3600, noc=False))
        # a day later: only tokens younger than 14 days after graduation are due; 20 days later none is
        self.assertIn("redaka 2,", _run(RP.prolaz, now=U.NOW + 25 * 3600, noc=False))      # the two youngest
        self.assertIn("redaka 0,", _run(RP.prolaz, now=U.NOW + 20 * DAY, noc=False))
        self.assertTrue(RP.na_redu({"v": izracun.V + 1, "ts": U.NOW, "grad_ts": 0}, U.NOW, izracun.V))

    def _svoj_svijet(self):
        """A world of this test alone (it changes the source files), the environment pointing at it."""
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = U.build(tmp.name)
        for patch in (mock.patch.dict(os.environ, U.env(p)), mock.patch.object(lt2, "NOT_SHOWN_FILE", p["ns"])):
            patch.start()
            self.addCleanup(patch.stop)
        izracun._RATES.clear()
        return p, tmp.name

    def _red(self, p, mint):
        con = sqlite3.connect(p["pk"])
        try:
            r = con.execute("SELECT stanje, javno, ts FROM kartica WHERE mint = ?", (mint,)).fetchone()
        finally:
            con.close()
        return r[0], json.loads(r[1]), r[2]

    def test_old_token_is_redone_once_when_its_missing_rows_arrive(self):
        # 21.12. (review 1-PON-3): creator and first-buyer rows of an old pool still arrive later (night backlog);
        # a row computed without them is redone when they are there, also past 14 days, and then left alone
        p, _d = self._svoj_svijet()
        con = sqlite3.connect(p["lt"])
        con.execute("DELETE FROM creators WHERE token = ?", (U.VELIK,))       # this test's own fixture file
        con.commit()
        t1, t2 = U.G + 20 * DAY, U.G + 50 * DAY
        _run(RP.prolaz, now=t1, noc=False)
        self.assertEqual(self._red(p, U.VELIK)[0], "prazno")
        self.assertIn("redaka 0,", _run(RP.prolaz, now=t1 + 2 * DAY, noc=False))      # nothing arrived: nothing redone
        con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (U.VELIK, "curve", U.CREATOR2, 0, t1 + DAY))
        con.commit()
        con.close()
        f = sqlite3.connect(p["fb"])
        f.executemany("INSERT INTO fb VALUES (?,?,?,?)",
                      [(U.addr("pool-velik"), i, w, U.G - 5 * DAY + i) for i, w in enumerate(U.W[:4])])
        f.commit()
        f.close()
        self.assertIn("redaka 1,", _run(RP.prolaz, now=t2, noc=False))
        stanje, javno, ts = self._red(p, U.VELIK)
        self.assertEqual((stanje, ts, javno["fb"]["k"]), ("ok", t2, 4))
        self.assertIsNotNone(javno["cr"])
        self.assertIn("redaka 0,", _run(RP.prolaz, now=t2 + 2 * DAY, noc=False))      # complete now: never again

    def test_old_token_is_redone_once_when_the_rates_or_the_buyer_file_appear(self):
        # 21.12. (review 0-P7): what was missing at the one moment an old token is computed must not stay missing
        p, d = self._svoj_svijet()
        os.rename(os.path.join(d, lt2.CACHE_NAME), os.path.join(d, "x.json"))
        os.rename(p["fb"], p["fb"] + ".x")
        t1 = U.G + 20 * DAY
        out = _run(RP.prolaz, now=t1, noc=False)
        self.assertIn("stope ne, datoteka kupaca ne", out)
        stanje, javno, _ts = self._red(p, U.MINT)
        self.assertEqual((stanje, javno["cr"]["expected_died_24h"], javno["fb"]), ("ok", None, None))
        self.assertIn("redaka 0,", _run(RP.prolaz, now=t1 + 2 * DAY, noc=False))
        os.rename(os.path.join(d, "x.json"), os.path.join(d, lt2.CACHE_NAME))
        os.rename(p["fb"] + ".x", p["fb"])
        izracun._RATES.clear()
        out = _run(RP.prolaz, now=t1 + 4 * DAY, noc=False)
        self.assertIn("stope da, datoteka kupaca da", out)
        self.assertNotIn("redaka 0,", out)
        stanje, javno, _ts = self._red(p, U.MINT)
        self.assertEqual(javno["cr"]["expected_died_24h"], 2)
        self.assertEqual(javno["fb"]["k"], 10)
        self.assertIsNotNone(javno["fb"]["base_n"])
        self.assertIn("redaka 0,", _run(RP.prolaz, now=t1 + 6 * DAY, noc=False))
        self.assertNotIn("izv", json.dumps(javno["cr"]) + json.dumps(javno["fb"]))
        for w in U.ALL_WALLETS:
            self.assertNotIn(w, json.dumps(javno))

    def test_caps(self):
        self.assertIn("redaka 2,", _run(RP.prolaz, now=U.NOW, noc=False, max_minta=2))
        self.assertIn("redaka 0,", _run(RP.prolaz, now=U.NOW, noc=False, budzet_s=-1))

    def test_off_switch_night_and_missing_database_do_nothing(self):
        with mock.patch.object(spremi, "config", return_value={"ukljuceno": False, "app": True, "plocica_prva": False}):
            self.assertIn("isključeno", _run(RP.prolaz, now=U.NOW, noc=False))
            with mock.patch.object(RP, "_noc", return_value=False):
                self.assertIn("isključeno", _run(RP.main, ["prolaz"]))
            self.assertFalse(os.path.exists(self.p["pk"]))
        # the hand run ignores only that switch
        with mock.patch.object(spremi, "config", return_value={"ukljuceno": False, "app": True, "plocica_prva": False}), \
                mock.patch.object(RP, "_noc", return_value=False):
            self.assertFalse(os.path.exists(self.p["pk"]))
            self.assertIn("noćni prozor", _run(RP.prolaz, now=U.NOW, noc=True, rucno=True))
            self.assertRegex(_run(RP.main, ["prolaz", "--rucno"]), r"redaka \d+, s kreatorom")
        os.remove(self.p["pk"])                             # this test's own file
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.tmp.name, "nema.db")}):
            self.assertIn("nema survival.db", _run(RP.prolaz, now=U.NOW, noc=False))
        self.assertFalse(os.path.exists(self.p["pk"]))
        from ops import heavy
        with mock.patch.object(heavy, "NIGHT", "0-24"):
            self.assertTrue(RP._noc())
        with mock.patch.object(heavy, "NIGHT", ""):
            self.assertFalse(RP._noc())                     # no window set: the job runs at any hour

    def test_an_error_keeps_the_old_rows(self):
        _run(RP.prolaz, now=U.NOW, noc=False)
        con = sqlite3.connect(self.p["pk"])
        self.addCleanup(con.close)
        before = con.execute("SELECT * FROM kartica ORDER BY mint").fetchall()
        with mock.patch.object(izracun, "za_mint", side_effect=sqlite3.OperationalError("database is locked")):
            out = _run(RP.prolaz, now=U.NOW + 25 * 3600, noc=False)
        self.assertIn("redaka 0,", out)
        self.assertIn("grešaka 3", out)                    # the two tokens that were due and the one without a pool
        self.assertEqual(con.execute("SELECT * FROM kartica ORDER BY mint").fetchall(), before)

    def test_locked_survival_db_does_not_raise(self):
        lock = sqlite3.connect(self.p["lt"], isolation_level=None)
        self.addCleanup(lock.close)
        lock.execute("PRAGMA journal_mode=DELETE")
        lock.execute("BEGIN EXCLUSIVE")
        try:
            ro0 = izracun.ro
            with mock.patch.object(izracun, "ro", lambda path, timeout=2.0: ro0(path, 0.2)):
                out = _run(RP.prolaz, now=U.NOW, noc=False)
        finally:
            lock.execute("ROLLBACK")
            lock.execute("PRAGMA journal_mode=WAL")
        self.assertIn("prijekupnje: redaka 0,", out)

    def test_config_file(self):
        # 22.12.: the job and the app tile ship on; the public block has its own switch (PROVJERA_JAVNO), off
        self.assertEqual(REAL_CONFIG(), {"ukljuceno": True, "app": True, "plocica_prva": False})
        self.assertEqual(spremi.config(os.path.join(self.tmp.name, "nema.json")),
                         {"ukljuceno": False, "app": False, "plocica_prva": False})
        bad = os.path.join(self.tmp.name, "c.json")
        with open(bad, "w") as f:
            f.write('{"ukljuceno": 1, "app": "true", "plocica_prva": true}')
        self.assertEqual(spremi.config(bad), {"ukljuceno": False, "app": False, "plocica_prva": True})

    def test_the_job_imports_nothing_of_ui_and_starts_no_thread(self):
        code = ("import sys, threading; sys.path.insert(0, %r); import run_prijekupnje as R; "
                "R.prolaz(now=%d, noc=False, rucno=True); "
                "print('UI', sorted(m for m in sys.modules if m == 'ui' or m.startswith('ui.'))); "
                "print('NITI', threading.active_count())" % (ROOT, U.NOW))
        envv = dict(os.environ, **U.env(self.p))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=envv, timeout=120,
                             cwd=self.tmp.name).stdout
        self.assertIn("redaka 5,", out)
        self.assertIn("UI []", out)
        self.assertIn("NITI 1", out)
        for f in ("izracun.py", "spremi.py", "__init__.py"):
            src = _src(os.path.join(ROOT, "prijekupnje", f))
            self.assertFalse(re.search(r"^\s*(from ui\b|import ui\b)", src, re.M), f)
            self.assertNotIn("Thread(", src)

    def test_popis_prints_the_list_and_writes_nothing(self):
        lines = []
        RP.popis(now=U.NOW, out=lines.append)
        self.assertFalse(os.path.exists(self.p["pk"]))
        self.assertEqual(lines[0].split("\t"), ["slug", "u_jezgri", "snimka", "mijenja_se", "kreator", "kupci", "span_s",
                                                "umrlo", "ocekivano"])
        by = {ln.split("\t")[0]: ln.split("\t") for ln in lines[1:-1]}
        self.assertEqual(sorted(by), ["drugi", "glavni", "nepoznat", "pda", "velik"])
        self.assertEqual(by["glavni"][1:7], ["?", "ne", "ne", "da", "da", "11"])
        self.assertEqual(by["drugi"][-1], "drugi_pool")
        self.assertEqual(by["nepoznat"][4:6], ["ne", "ne"])
        self.assertEqual(by["velik"][4], "0")              # a creator part that only says "no earlier graduation"
        self.assertIn("stranica 6, s poolom bondanja 5, mijenja se uz prekidač 0 ", lines[-1])
        self.assertIn("kreator s ranijim bondanjima 1, od toga s usporedbom 0, kreator bez ranijih 1, s dijelom o "
                      "prvim kupcima 2, kupci s usporedbom 0,", lines[-1])
        self.assertFalse(any(w in "\n".join(lines) for w in U.ALL_WALLETS))

    def test_popis_says_what_the_page_will_show(self):
        # 21.12. (review 0-P4, 1-PON-1): the comparison columns follow the page's own rule, and a page changes only
        # with a snapshot. The main token's buyers have 2 earlier tokens: the page prints no comparison for them.
        from ui import provjeraui as PU
        _run(RP.prolaz, now=U.NOW, noc=False)              # builds the base
        lines = []
        RP.popis(now=U.NOW, out=lines.append)
        g = next(ln.split("\t") for ln in lines if ln.startswith("glavni\t"))
        lcon, fcon, pcon = self.cons()
        fb = izracun.za_mint(U.MINT, lcon, fcon, pcon, izracun.stope(), now=U.NOW)["javno"]["fb"]
        self.assertIsNotNone(fb["exp_dead"])               # computed, yet not shown on the page ...
        self.assertNotIn("Umrlo u prvom tjednu", " ".join(PU.kupci_recenice(fb, "hr")[0]))
        self.assertEqual(g[7:9], ["", ""])                 # ... so not in the list either
        self.assertIn("kupci s usporedbom 0,", lines[-1])
        with mock.patch.object(izracun, "MIN_USPOREDBA", 2), mock.patch.object(izracun, "BAZA_MIN", 50):
            self.assertIn("Umrlo u prvom tjednu: 1.", " ".join(PU.kupci_recenice(fb, "hr")[0]))
            lines = []
            RP.popis(now=U.NOW, out=lines.append)
            g = next(ln.split("\t") for ln in lines if ln.startswith("glavni\t"))
            self.assertEqual(g[7], "1")
            self.assertEqual(g[8], str(fb["exp_dead"]))
            self.assertRegex(lines[-1], r"kupci s usporedbom 2, od toga se umrli razlikuju od očekivanog [012],")
        # a snapshot: the page of the token with first buyers changes, the page with nothing to say does not
        from tokenstranice import store as TS
        con = sqlite3.connect(self.p["ts"])
        con.execute("UPDATE pages SET data = '{}' WHERE mint IN (?, ?)", (U.PDA, U.NEPOZNAT))
        con.commit()
        try:
            lines = []
            RP.popis(now=U.NOW, out=lines.append)
            by = {ln.split("\t")[0]: ln.split("\t") for ln in lines[1:-1]}
            self.assertEqual((by["pda"][2:4], by["nepoznat"][2:4], by["glavni"][2:4], by["velik"][2:4]),
                             (["da", "da"], ["da", "ne"], ["ne", "ne"], ["ne", "ne"]))
            self.assertIn("mijenja se uz prekidač 1 (imaju snimku i blok), blok bez snimke (ne mijenja se) 2,", lines[-1])
        finally:
            con.execute("UPDATE pages SET data = NULL WHERE mint IN (?, ?)", (U.PDA, U.NEPOZNAT))
            con.commit()
            con.close()

    def test_popis_reads_the_stored_core(self):
        con = sqlite3.connect(self.p["pub"])
        con.executescript("CREATE TABLE IF NOT EXISTS seo_core (en TEXT PRIMARY KEY); "
                          "CREATE TABLE IF NOT EXISTS seo_kv (k TEXT PRIMARY KEY, v TEXT);"
                          "INSERT OR REPLACE INTO seo_core VALUES ('/coin/glavni'); "
                          "INSERT OR REPLACE INTO seo_core VALUES ('/coin/pda');"
                          "INSERT OR REPLACE INTO seo_kv VALUES ('jezgra', '[\"/coin/glavni\"]');")
        con.commit()
        con.close()
        try:
            lines = []
            RP.popis(now=U.NOW, out=lines.append)
            by = {ln.split("\t")[0]: ln.split("\t") for ln in lines[1:-1]}
            self.assertEqual((by["glavni"][1], by["pda"][1]), ("da", "ne"))
            self.assertIn("u jezgri (indeksirano) 1, od toga se mijenja 0,", lines[-1])    # no snapshot: no change
        finally:
            con = sqlite3.connect(self.p["pub"])
            con.executescript("DROP TABLE seo_core; DROP TABLE seo_kv;")     # this test's own tables
            con.close()


if __name__ == "__main__":
    unittest.main()
