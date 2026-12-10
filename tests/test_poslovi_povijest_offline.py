"""8.12. (revizija 7.12., paket "poslovi", stavka 1), offline:

  - the history queue read ~86,000-90,000 Helius credits a night and its line said "u plusu 0 od 0 ocijenjenih":
    a queue wallet that the old registry had never seen has no row in wallets.db `wallets`, run_wallets.score_one
    failed on it AFTER its pages were paid, nothing got scored_at, and due() offered the same wallets again on the
    next pass. With the REAL scorer (not the test hook) a pass now scores such a wallet and the next pass does not
    read it again;
  - a wallet whose read fails waits (greska_h) before it is tried again, so an error can never use the day cap
    pass after pass;
  - the queue is paused unless wallets/config.json "povijest" says ukljuceno: a paused pass makes no Helius call,
    keeps the queue and its state, still refreshes the (free, local) class of big holders and prints one line;
  - the day cap is 10,000 credits when it is on; start.sh starts the night loop only when it is on.
  - 10.12. (vlasnik: "Kreni s preporukom za Helius, do 1,0 M"): the config turns the queue on as the history pilot
    (10,000 a day, 40,000 in the cycle, its own stop rules: tests/test_povijest_pilot_offline.py); the switch-off
    cases below set ukljuceno false themselves.

    python3 -m unittest tests.test_poslovi_povijest_offline
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tests.test_povijest_offline import NOW, W, Clock, world  # noqa: E402
from wallets import povijest  # noqa: E402

D = 86400


def swaps_fake(calls, fail=()):
    """A fake wallets/rpc.wallet_swaps: one page (10 credits), one closed round trip that made 0.5 SOL."""
    def swaps(wallet, since_ts=None, max_pages=3, oldest_first=False, on_credits=None, sol_usd=None):
        calls.append(wallet)
        if on_credits:
            on_credits(10)
        if wallet in fail:
            raise RuntimeError("helius")
        mint = "Mint" + "1" * 40
        rows = [{"sig": f"b{wallet[:6]}", "ts": NOW - 3 * D, "mint": mint, "tokens": 1000.0, "sol": -1.0, "kind": "buy"},
                {"sig": f"s{wallet[:6]}", "ts": NOW - 2 * D, "mint": mint, "tokens": -1000.0, "sol": 1.5, "kind": "sell"}]
        return rows, True, NOW - 2 * D, NOW - 3 * D
    return swaps


def on(**kw):
    return dict(povijest.config(), ukljuceno=True, workers=1, **kw)


class RealScorer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p, self.con = world(self.tmp.name)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_wallet_unknown_to_the_registry_is_scored_and_not_read_again(self):
        w = W["Conf"]   # a confirmed pump-group member: in insajderi.db only, no row in wallets.db `wallets`
        self.assertIsNone(self.con.execute("SELECT 1 FROM wallets WHERE wallet=?", (w,)).fetchone())
        calls = []
        r = povijest.run("night", now=NOW, con=self.con, cfg=on(), clock=Clock(), swaps=swaps_fake(calls),
                         log=lambda _m: None, **self.p)
        self.assertIn(w, calls)
        row = self.con.execute("SELECT scored_at, stats FROM wallets WHERE wallet=?", (w,)).fetchone()
        self.assertIsNotNone(row, "the scorer must create the registry row of a queue wallet")
        self.assertEqual(row[0] is not None, True)
        self.assertEqual(json.loads(row[1])["closed"], 1)
        self.assertEqual(self.con.execute("SELECT status FROM povijest_queue WHERE wallet=?", (w,)).fetchone()[0],
                         "ocijenjen")
        self.assertGreaterEqual(r["scored"], 1)
        self.assertGreaterEqual(r["profitable"], 1)
        self.assertRegex(r["line"], r"u plusu [1-9]\d* od [1-9]\d* ocijenjenih")
        self.assertFalse([s for (s,) in self.con.execute("SELECT status FROM povijest_queue") if s.startswith("greška")])
        # the next pass (an hour later): nothing scored is paid for again
        n1 = len(calls)
        povijest.run("night", now=NOW + 3600, con=self.con, cfg=on(), clock=Clock(), swaps=swaps_fake(calls),
                     log=lambda _m: None, **self.p)
        self.assertNotIn(w, calls[n1:])
        self.assertEqual(calls[n1:], [])
        # a first-look queue wallet does not enter the old scorer's own queue by this (it needs a sighting worth one)
        self.assertEqual(self.con.execute("SELECT priority FROM wallets WHERE wallet=?", (w,)).fetchone()[0] or 0, 0)

    def test_failed_wallet_waits_before_the_next_try(self):
        bad = W["Cand"]
        calls = []
        cfg = on(greska_h=24)
        povijest.run("night", now=NOW, con=self.con, cfg=cfg, clock=Clock(), swaps=swaps_fake(calls, fail={bad}),
                     log=lambda _m: None, **self.p)
        self.assertTrue(self.con.execute("SELECT status FROM povijest_queue WHERE wallet=?", (bad,)).fetchone()[0]
                        .startswith("greška"))
        n1 = len(calls)
        povijest.run("night", now=NOW + 3600, con=self.con, cfg=cfg, clock=Clock(),
                     swaps=swaps_fake(calls, fail={bad}), log=lambda _m: None, **self.p)
        self.assertNotIn(bad, calls[n1:], "a failed wallet is not paid for again an hour later")
        n2 = len(calls)
        povijest.run("night", now=NOW + 25 * 3600, con=self.con, cfg=cfg, clock=Clock(), swaps=swaps_fake(calls),
                     log=lambda _m: None, **self.p)
        self.assertIn(bad, calls[n2:], "after greska_h it is tried again")
        self.assertIsNotNone(self.con.execute("SELECT scored_at FROM wallets WHERE wallet=?", (bad,)).fetchone()[0])


class Paused(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p, self.con = world(self.tmp.name)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_default_is_paused_with_a_small_cap(self):
        self.assertIs(povijest.DEFAULT["ukljuceno"], False)
        self.assertEqual(povijest.DEFAULT["kredita_dan"], 10000)
        with open(os.path.join(ROOT, "wallets", "config.json"), encoding="utf-8") as f:
            pv = json.load(f)["povijest"]
        # 10.12. (Helius plan, approved by the owner): on as the pilot, 10k a day, 40k in the cycle, its stop rules
        self.assertIs(pv["ukljuceno"], True)
        self.assertEqual((pv["kredita_dan"], pv["kredita_ciklus"]), (10000, 40000))
        self.assertEqual(pv["pilot"], {"id": "2026-12-10", "dana": 3, "presuda_min": 0.1, "cekaj_d": 3, "min_n": 20,
                                       "do": "2026-12-29"})   # 10.12. (review): wait, min n, the cycle's end
        self.assertFalse(povijest.enabled(dict(pv, ukljuceno=False)))
        self.assertTrue(povijest.enabled({"ukljuceno": True}))
        self.assertFalse(povijest.enabled({"ukljuceno": "da"}))   # only a real true turns a paid job on

    def test_paused_pass_spends_nothing_and_keeps_the_queue(self):
        calls, lines = [], []
        # a queue from an earlier, enabled pass: its rows and state must survive the pause
        povijest.run("night", now=NOW - D, con=self.con, cfg=on(), clock=Clock(), swaps=swaps_fake(calls),
                     log=lambda _m: None, **self.p)
        before = self.con.execute("SELECT wallet, status, done_ts, credits FROM povijest_queue ORDER BY wallet").fetchall()
        credits = self.con.execute("SELECT COALESCE(SUM(credits), 0) FROM helius_credits").fetchone()[0]
        runs = self.con.execute("SELECT COUNT(*) FROM povijest_runs").fetchone()[0]
        self.assertTrue(before)
        n1 = len(calls)
        r = povijest.run("night", now=NOW, con=self.con, cfg=dict(povijest.config(), ukljuceno=False, workers=1),
                         clock=Clock(), swaps=swaps_fake(calls), log=lines.append, **self.p)
        self.assertEqual(calls[n1:], [])
        self.assertTrue(r["paused"])
        self.assertEqual((r["n"], r["credits"]), (0, 0))
        self.assertEqual(self.con.execute("SELECT wallet, status, done_ts, credits FROM povijest_queue ORDER BY "
                                          "wallet").fetchall(), before)
        self.assertEqual(self.con.execute("SELECT COALESCE(SUM(credits), 0) FROM helius_credits").fetchone()[0], credits)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM povijest_runs").fetchone()[0], runs)
        self.assertEqual(len(lines), 1)
        self.assertIn("pauzirano", lines[0])
        self.assertNotIn("Helius 0/", lines[0])
        # the free local part still runs: the class of big holders is rebuilt from holderi.db
        self.assertEqual(r["holders"]["n"], 1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM veliki_holderi WHERE updated = ?", (NOW,)).fetchone()[0], 1)

    def test_status_says_paused(self):
        path = os.path.join(self.tmp.name, "w.db")
        with mock.patch.object(povijest, "config", lambda path=None: dict(povijest.DEFAULT)):
            st = povijest.status(path=path, now=NOW)
        self.assertIs(st["ukljuceno"], False)
        self.assertEqual(st["cap_day"], 10000)
        # 10.12.: the shipped config runs the pilot: on until the pilot stops itself (wallets.db povijest_pilot)
        st = povijest.status(path=path, now=NOW)
        self.assertIs(st["ukljuceno"], True)
        self.assertEqual(st["pilot"]["state"], "još nije počeo")
        povijest.pilot_begin(self.con, povijest.config(), NOW)
        self.con.execute("UPDATE povijest_pilot SET state='ugasen', stop_ts=?, reason='test'", (NOW,))
        self.con.commit()
        st = povijest.status(path=path, now=NOW)
        self.assertIs(st["ukljuceno"], False)
        self.assertEqual((st["pilot"]["state"], st["pilot"]["reason"]), ("ugasen", "test"))


class StartList(unittest.TestCase):
    def test_night_loop_starts_only_when_the_queue_is_on(self):
        with open(os.path.join(ROOT, "start.sh"), encoding="utf-8") as f:
            sh = f.read()
        line = next(ln for ln in sh.splitlines() if "run_wallets.py povijest --kind night" in ln)
        self.assertIn("POVIJEST_ON", line)
        self.assertNotIn("(60k)", sh)

    def test_the_start_check_prints_0_while_paused(self):
        with open(os.path.join(ROOT, "start.sh"), encoding="utf-8") as f:
            sh = f.read()
        code = "from wallets import povijest; print(int(povijest.enabled()))"
        self.assertIn(f"python3 -c '{code}' 2>/dev/null || echo 0", sh)   # unreadable = 0 = not started
        # 10.12. (Helius plan): the shipped config runs the pilot, so the deploy starts the night loop (1); once the
        # pilot stopped itself (persisted in wallets.db) the same check prints 0 and the loop is not started
        from wallets import store as wstore
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "wallets.db")
            env = dict(os.environ, WALLET_DB=db)
            out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60,
                                 env=env)
            self.assertEqual((out.stdout.strip(), out.returncode), ("1", 0))
            con = wstore.connect(db)
            povijest.ensure(con)
            povijest.pilot_begin(con, povijest.config(), NOW)
            con.execute("UPDATE povijest_pilot SET state='ugasen', stop_ts=?, reason='test'", (NOW,))
            con.commit()
            con.close()
            out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60,
                                 env=env)
            self.assertEqual((out.stdout.strip(), out.returncode), ("0", 0))


if __name__ == "__main__":
    unittest.main()
