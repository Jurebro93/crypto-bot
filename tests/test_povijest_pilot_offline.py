"""10.12. (vlasnik: "Kreni s preporukom za Helius, do 1,0 M"; the history pilot of that plan), offline:

  - the scorer scores a wallet the registry never saw from a getTransactionsForAddress page through the real request
    path (wallets/rpc -> event_calendar/http, only urlopen is faked), and the pass books its Helius calls in usage.db
    under the job name "povijest". The page (tests/fixtures/povijest/gtfa_wallet.json: full, jsonParsed, desc) is
    SYNTHETIC, written in Helius's response shape with made-up addresses and signatures, not a captured production
    answer. Before 8.12. score_one read wallets.history_from of a row that did not exist and raised TypeError AFTER the
    page was paid and stored; the old code itself is not run here (the test shows only that read on such a wallet);
  - trades already stored (the pages paid 2.-8.12.) are scored from wallet_trades first, 0 credits; a fast wallet's
    separate stored windows from its newest unbroken stretch only;
  - the pilot's own rules, persisted in wallets.db povijest_pilot and read by enabled() (start.sh too), counted from the
    stored rows: the first night with min_n paid wallets that scores 0 of them stops it; dana (3) days after the first
    paid read fewer than presuda_min (10 %) of the paid wallets the last COMPLETE kopirljivost pass had with a verdict
    stops it; without such a pass it waits, paying nothing, cekaj_d days, then stops; it ends on its date; one line when
    it stops, then paused passes without a Helius call (stored pages still scored); a new pilot id starts again;
  - under a pilot only the night pass pays, and not after the night window;
  - the cycle cap counts this job's credits from the pilot's start (never the 630k paid before it), and a newer Helius
    cycle before the pilot's end does not free it again; the approved pilot's caps are ceilings in the code;
  - the "before pump" wallets (prije pumpe: confirmed and unconfirmed pump groups, Birdeye's top traders, bundles) are
    read first when their pages are not stored; those with stored pages are scored locally and shown apart.

    python3 -m unittest tests.test_povijest_pilot_offline
"""
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from insajderi import store as istore  # noqa: E402
from tests.test_povijest_offline import NOW, W, Clock, world  # noqa: E402
from tests.test_poslovi_povijest_offline import swaps_fake  # noqa: E402
from wallets import povijest, store as wstore  # noqa: E402

D, H = 86400, 3600
FX = os.path.join(ROOT, "tests", "fixtures", "povijest", "gtfa_wallet.json")
REC_NOW = 1796697000          # 2026-12-08 02:10 UTC: the last night the old code paid and scored nobody (the page's clock)
NIGHT1 = NOW + 15 * H         # 01:00 UTC = 02:00 Zagreb: inside the night window (01-06 Zagreb)
MORNING = NOW + 21 * H        # 07:00 UTC = 08:00 Zagreb: the first pass after that night


def pilot_cfg(**kw):
    c = dict(povijest.config(), ukljuceno=True, workers=1, kredita_dan=10000, kredita_ciklus=40000,
             pilot={"id": "t-1", "dana": 3, "presuda_min": 0.1, "min_n": 3})
    c.update(kw)
    return c


def buys_only(calls):
    """A fake wallets/rpc.wallet_swaps whose page has only an open buy: the wallet gets a score row but nothing
    closed ("ocijenjenih" counts wallets with a closed position)."""
    def swaps(wallet, since_ts=None, max_pages=3, oldest_first=False, on_credits=None, sol_usd=None):
        calls.append(wallet)
        on_credits(10)
        return [{"sig": "b" + wallet[:8], "ts": NOW - D, "mint": "Mint" + "2" * 40, "tokens": 5.0, "sol": -0.5,
                 "kind": "buy"}], True, NOW - D, NOW - D
    return swaps


class At:
    """wallets/store's clock (helius_credits ts, scored_at) at the pass's own `now`."""

    def __init__(self, t):
        self.t = t

    def time(self):
        return self.t


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_a):
        self.close()


class RecordedHistory(unittest.TestCase):
    """The real request path with one synthetic answer in Helius's shape; no network."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        with open(FX, encoding="utf-8") as f:
            self.fx = json.load(f)
        self.w = self.fx["wallet"]
        self.sent = []
        from event_calendar import http
        from market import sources
        from usage import meter
        from wallets import pnl
        self.usage_db = os.path.join(self.tmp.name, "usage.db")

        def urlopen(req, timeout=None):
            self.sent.append((req.full_url, json.loads(req.data)))
            return FakeResp(json.dumps(self.fx["answer"]).encode())
        self.patches = [mock.patch.dict(os.environ, {"HELIUS_API_KEY": "test-key"}),
                        mock.patch.object(http, "CACHE_DIR", os.path.join(self.tmp.name, "cache")),
                        mock.patch.object(http.urllib.request, "urlopen", urlopen),
                        mock.patch.object(http, "_pace", lambda url: None),
                        mock.patch.object(sources, "sol_prices", lambda days: []),
                        mock.patch.object(pnl, "prices_sol", lambda m, c: ({}, None)),
                        mock.patch.object(meter, "DB", self.usage_db)]
        with meter._lock:   # nothing counted by an earlier test lands in this test's usage.db
            meter._tally.clear()
        for p in self.patches:
            p.start()

    def tearDown(self):
        from usage import meter
        with meter._lock:
            meter._tally.clear()
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def queue_world(self):
        """insajderi.db with one confirmed pump group of this wallet (the queue's first source)."""
        ip = os.path.join(self.tmp.name, "i.db")
        ic = istore.connect(ip)
        ic.execute("INSERT INTO i2_pp (owner, members, cls, confirmed_ts, n_pumps15, n_tokens) VALUES (?,?,?,?,?,?)",
                   ("grp", json.dumps([self.w]), "prije_pumpe", REC_NOW - D, 3, 3))
        ic.commit()
        ic.close()
        return {"insajderi_db": ip, "holderi_db": os.path.join(self.tmp.name, "none.db")}

    def test_fixed_scorer_scores_an_unknown_wallet_from_a_helius_shaped_page(self):
        import run_wallets as rw
        con = wstore.connect(os.path.join(self.tmp.name, "w.db"))
        self.assertIsNone(con.execute("SELECT 1 FROM wallets WHERE wallet=?", (self.w,)).fetchone())
        s, tier, pos = rw.score_one(con, self.w, 5, now=REC_NOW, method="povijest", lookback_d=90)
        # one page asked for the way the queue asks: 90 days back, newest first, full parsed transactions
        self.assertEqual(len(self.sent), 1)
        url, body = self.sent[0]
        self.assertTrue(url.startswith("https://mainnet.helius-rpc.com/"))
        self.assertEqual((body["method"], body["params"][0]), ("getTransactionsForAddress", self.w))
        opts = body["params"][1]
        self.assertEqual((opts["transactionDetails"], opts["encoding"], opts["sortOrder"], opts["limit"]),
                         ("full", "jsonParsed", "desc", 100))
        self.assertEqual(opts["filters"]["blockTime"], {"gt": REC_NOW - 90 * D})
        # two closed round trips (a pump.fun curve, a PumpSwap pool settled in wSOL), one open buy, one airdrop
        self.assertEqual((s["closed"], s["open"], s["realized_sol"]), (2, 1, 0.97))
        self.assertEqual(s["win_rate"], 1.0)
        m = self.fx["mints"]
        self.assertEqual({k for k, p in pos.items() if p["status"] == "closed"}, {m["A"], m["D"]})
        self.assertEqual(pos[m["E"]]["status"], "no_cost")
        row = con.execute("SELECT scored_at, last_tx_ts, credits FROM wallets WHERE wallet=?", (self.w,)).fetchone()
        self.assertIsNotNone(row[0])
        self.assertEqual(row[1], max(tx["blockTime"] for tx in self.fx["answer"]["result"]["data"]))
        self.assertEqual(con.execute("SELECT SUM(credits) FROM helius_credits WHERE method='povijest' AND wallet=?",
                                     (self.w,)).fetchone()[0], 10)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM wallet_trades WHERE wallet=?", (self.w,)).fetchone()[0], 6)
        con.close()

    def test_the_old_read_raises_on_a_wallet_the_registry_never_saw(self):
        """Before 8.12. score_one read `SELECT history_from FROM wallets WHERE wallet=?` with fetchone()[0]: for a
        queue wallet the registry never saw that is None[0] -> TypeError, raised AFTER the page's credits were logged
        and its trades saved; the pass committed both, marked the wallet "greška" and offered it again next pass.
        This shows only that read on such a wallet; it does not run the old score_one."""
        con = wstore.connect(os.path.join(self.tmp.name, "w.db"))
        self.assertIsNone(con.execute("SELECT history_from FROM wallets WHERE wallet=?", (self.w,)).fetchone())
        with self.assertRaises(TypeError):
            con.execute("SELECT history_from FROM wallets WHERE wallet=?", (self.w,)).fetchone()[0]
        con.close()

    def test_pass_scores_it_books_the_job_name_and_does_not_pay_twice(self):
        from usage import meter
        p = self.queue_world()
        for workers in (1, 6):
            self.sent.clear()
            # wallets/rpc keeps an answer 10 min (a repeat in that time is free): each round reads afresh
            shutil.rmtree(os.path.join(self.tmp.name, "cache"), ignore_errors=True)
            con = wstore.connect(os.path.join(self.tmp.name, f"w{workers}.db"))
            cfg = dict(povijest.config(), ukljuceno=True, workers=workers, pilot=None, kredita_ciklus=None)
            lines = []
            r = povijest.run("night", now=REC_NOW, con=con, cfg=cfg, clock=Clock(), log=lines.append, **p)
            self.assertEqual((r["n"], r["scored"], r["profitable"], r["credits"]), (1, 1, 1, 10))
            self.assertRegex(lines[-1], r"obrađeno 1 \(red 0: prije pumpe 0, .*\), u plusu 1 od 1 ocijenjenih, "
                                        r"Helius 10/10,000")
            self.assertEqual(con.execute("SELECT status FROM povijest_queue WHERE wallet=?", (self.w,)).fetchone()[0],
                             "ocijenjen")
            r2 = povijest.run("night", now=REC_NOW + H, con=con, cfg=cfg, clock=Clock(), log=lines.append, **p)
            self.assertEqual((r2["n"], r2["credits"], len(self.sent)), (0, 0, 1))   # scored: not paid for again
            con.close()
            meter.flush()
            uc = sqlite3.connect(self.usage_db)
            got = uc.execute("SELECT script, method, SUM(amount), SUM(calls) FROM usage WHERE service='helius' "
                             "GROUP BY script, method").fetchall()
            uc.execute("DELETE FROM usage")
            uc.commit()
            uc.close()
            self.assertEqual(got, [("povijest", "getTransactionsForAddress", 10.0, 1)])   # the job's own name

    def test_stored_pages_are_scored_first_without_a_call(self):
        """The 2.-8.12. state: the page is in wallet_trades (paid, saved), no registry row, the queue says greška."""
        from wallets import rpc
        p = self.queue_world()
        con = wstore.connect(os.path.join(self.tmp.name, "w.db"))
        rows = [r for tx in self.fx["answer"]["result"]["data"] for r in rpc.parse(tx, self.w, 150.0)]
        wstore.save_trades(con, self.w, rows)
        wstore.log_credits(con, "povijest", 10, self.w)
        povijest.build_queue(con, p, povijest.config(), REC_NOW - 2 * D)
        con.execute("UPDATE povijest_queue SET status='greška: TypeError', done_ts=? WHERE wallet=?",
                    (REC_NOW - 2 * D, self.w))
        con.commit()
        self.assertEqual([w for w, *_x in povijest.stored_due(con, povijest.config(), REC_NOW)], [self.w])
        cfg = dict(povijest.config(), ukljuceno=True, workers=1, pilot=None, kredita_ciklus=None)
        lines = []
        r = povijest.run("night", now=REC_NOW, con=con, cfg=cfg, clock=Clock(), log=lines.append, **p)
        self.assertEqual(self.sent, [])                                     # no Helius call
        self.assertEqual((r["n"], r["credits"]), (0, 0))
        self.assertEqual(r["local"], {"n": 1, "scored": 1, "profitable": 1, "cut": 0})
        self.assertIn("iz već spremljenih tradeova bez Helius poziva: obrađeno 1, u plusu 1 od 1 ocijenjenih", lines[-1])
        st = json.loads(con.execute("SELECT stats FROM wallets WHERE wallet=?", (self.w,)).fetchone()[0])
        self.assertEqual((st["closed"], st["realized_sol"], st["credits"]), (2, 0.97, 0))
        self.assertEqual(con.execute("SELECT status FROM povijest_queue WHERE wallet=?", (self.w,)).fetchone()[0],
                         "ocijenjen")
        self.assertEqual(con.execute("SELECT SUM(credits) FROM helius_credits").fetchone()[0], 10)   # only the old page
        # its next read is a recheck from the newest stored trade, not a new 90-day first look
        import run_wallets as rw
        plan = rw.swap_plan(con, self.w, 5, REC_NOW + 8 * D, 90)
        self.assertEqual((plan["recheck"], plan["since_ts"]), (True, max(x["ts"] for x in rows)))
        con.close()

    def test_a_stored_wallet_is_never_paid_for_while_it_waits(self):
        """No time left for the local scoring in this pass: the wallet waits for a later pass, it is not paid again."""
        from wallets import rpc
        p = self.queue_world()
        con = wstore.connect(os.path.join(self.tmp.name, "w.db"))
        wstore.save_trades(con, self.w, [r for tx in self.fx["answer"]["result"]["data"]
                                         for r in rpc.parse(tx, self.w, 150.0)])
        con.commit()
        cfg = dict(povijest.config(), ukljuceno=True, workers=1, pilot=None, kredita_ciklus=None, lokalno_max_s=0)
        lines = []
        r = povijest.run("night", now=REC_NOW, con=con, cfg=cfg, clock=Clock(), log=lines.append, **p)
        self.assertEqual((r["n"], r["credits"], r["local"]["n"], self.sent), (0, 0, 0, []))
        self.assertIn("iz već spremljenih tradeova bez Helius poziva: obrađeno 0, u plusu 0 od 0 ocijenjenih, čeka "
                      "još 1", lines[-1])
        r = povijest.run("day", now=REC_NOW + H, con=con, cfg=dict(cfg, lokalno_max_s=600), clock=Clock(),
                         log=lambda _m: None, **p)
        self.assertEqual((r["local"]["n"], r["local"]["scored"], r["credits"], self.sent), (1, 1, 0, []))
        con.close()

    def test_switch_off_for_stored_pages_pays_as_before(self):
        from wallets import rpc
        p = self.queue_world()
        con = wstore.connect(os.path.join(self.tmp.name, "w.db"))
        wstore.save_trades(con, self.w, [r for tx in self.fx["answer"]["result"]["data"]
                                         for r in rpc.parse(tx, self.w, 150.0)])
        con.commit()
        cfg = dict(povijest.config(), ukljuceno=True, workers=1, pilot=None, kredita_ciklus=None, lokalno_prvo=False)
        r = povijest.run("night", now=REC_NOW, con=con, cfg=cfg, clock=Clock(), log=lambda _m: None, **p)
        self.assertEqual((r["n"], r["credits"], r["local"]["n"], len(self.sent)), (1, 10, 0, 1))
        con.close()


class Pilot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p, self.con = world(self.tmp.name)
        self.p["kopirljivost_db"] = os.path.join(self.tmp.name, "kop.db")
        self.wpath = os.path.join(self.tmp.name, "w.db")
        self.calls = []
        self.reading = mock.patch("usage.heliuskocnica._reading", lambda path=None: None)
        self.reading.start()

    def tearDown(self):
        self.reading.stop()
        self.con.close()
        self.tmp.cleanup()

    def run_(self, now, swaps=None, cfg=None, lines=None):
        with mock.patch.object(wstore, "time", At(now)):
            return povijest.run("night" if povijest.night_window(now) else "day", now=now, con=self.con,
                                cfg=cfg or pilot_cfg(), clock=Clock(), swaps=swaps or swaps_fake(self.calls),
                                log=(lines.append if lines is not None else (lambda _m: None)), **self.p)

    def kop(self, ts, verdicts, partial=False):
        """A kopirljivost pass as wallets/kopirljivost.save writes it: kv zadnji always, zadnji_potpun only when the
        pass was not cut."""
        from wallets import kopirljivost
        kc = kopirljivost.connect(self.p["kopirljivost_db"])
        for w, v in verdicts.items():
            for d in (5, 30, 120):
                kc.execute("INSERT OR REPLACE INTO kopirljivost (kind, source, delay, verdict, updated) VALUES "
                           "(?,?,?,?,?)", ("novcanik", w, d, v if d == 5 else "malo", ts))
        kc.execute("INSERT OR REPLACE INTO kv VALUES ('zadnji', ?)", (json.dumps({"ts": ts, "partial": partial}),))
        if not partial:
            kc.execute("INSERT OR REPLACE INTO kv VALUES ('zadnji_potpun', ?)", (json.dumps(ts),))
        kc.commit()
        kc.close()

    def test_night_window(self):
        self.assertIsNone(povijest.night_window(NOW))                       # 11:00 Zagreb
        s, e, day = povijest.night_window(NIGHT1)
        self.assertEqual((s, e, day), (NOW + 14 * H, NOW + 19 * H, "2026-11-19"))   # 01-06 Zagreb = 00-05 UTC

    def test_first_night_that_scores_nobody_stops_it_once_and_for_good(self):
        lines = []
        r = self.run_(NIGHT1, swaps=buys_only(self.calls), lines=lines)
        self.assertGreaterEqual(r["n"], 3)
        self.assertEqual(r["scored"], 0)
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["night_date"], row["night_n"], row["night_scored"], row["state"]),
                         ("2026-11-19", r["n"], 0, "radi"))
        self.assertEqual(row["first_paid_ts"], NIGHT1)
        self.assertIn("pilot t-1 (radi): ciklus", lines[-1])
        # a second pass the same night adds to it; nothing is judged before the night is over
        self.run_(NIGHT1 + H, swaps=buys_only(self.calls))
        self.assertEqual(povijest.pilot_row(self.con, "t-1")["state"], "radi")
        n_calls = len(self.calls)
        lines = []
        r = self.run_(MORNING, swaps=buys_only(self.calls), lines=lines)
        self.assertTrue(r["paused"] and r["stopped"])
        self.assertEqual(len(self.calls), n_calls)                          # no Helius call on the pass that stops it
        self.assertEqual(len(lines), 1)                                     # one clear line
        self.assertRegex(lines[0], r"^novčanici povijest: PILOT UGAŠEN SAM \(t-1\): prve noći \(2026-11-19\) plaćeno "
                                   r"\d+ novčanika, ocijenjeno 0 .*dok vlasnik ne pokrene novi pilot")
        # persisted: a new connection, start.sh's check and the status say off; later passes pay nothing
        self.assertFalse(povijest.enabled(pilot_cfg(), path=self.wpath))
        self.assertIsNotNone(povijest.stop_of(pilot_cfg(), path=self.wpath))
        lines = []
        r = self.run_(MORNING + 2 * H, lines=lines)
        self.assertTrue(r["paused"])
        self.assertEqual(len(self.calls), n_calls)
        self.assertRegex(lines[0], r"pauzirano \(pilot se sam ugasio .*: prve noći")
        # the owner starts a new pilot with a new id: it runs again
        r = self.run_(NIGHT1 + D, cfg=pilot_cfg(pilot={"id": "t-2", "dana": 3, "presuda_min": 0.1, "min_n": 3}))
        self.assertFalse(r["paused"])
        self.assertGreater(povijest.budget(self.con, pilot_cfg(pilot={"id": "t-2"}), NIGHT1 + D, "night"), 0)

    def test_first_night_with_scores_goes_on(self):
        self.run_(NIGHT1)
        lines = []
        r = self.run_(MORNING, lines=lines)
        self.assertFalse(r["paused"])
        self.assertTrue(any("pilot t-1: prva noć (2026-11-19) ocijenila" in ln and "nastavlja" in ln for ln in lines))
        self.assertEqual(povijest.pilot_row(self.con, "t-1")["night_ok"], 1)

    def test_a_handful_of_paid_wallets_is_no_verdict(self):
        """Review 10.12.: the first night judged only from min_n paid wallets; fewer: the next night adds to them."""
        cfg = pilot_cfg(kredita_dan=80)                                     # 70 reserved, 10 spent: two wallets a night
        self.run_(NIGHT1, swaps=buys_only(self.calls), cfg=cfg)
        self.assertEqual(len(self.calls), 2)
        lines = []
        r = self.run_(MORNING, swaps=buys_only(self.calls), cfg=cfg, lines=lines)
        self.assertFalse(r["paused"])                                       # 2 of min_n 3: not judged
        self.assertEqual(len(self.calls), 2)                                # and a day pass pays nothing
        self.assertIn("ocijenjeno 0 od 2 plaćenih (presuda od 3 plaćenih, broji i sljedeće noći)", lines[-1])
        self.run_(NIGHT1 + D, swaps=buys_only(self.calls), cfg=cfg)         # the next night: 4 together
        r = self.run_(MORNING + D, swaps=buys_only(self.calls), cfg=cfg)
        self.assertTrue(r["stopped"])
        self.assertIn("prve noći (2026-11-19 do 2026-11-20) plaćeno 4 novčanika, ocijenjeno 0",
                      povijest.pilot_row(self.con, "t-1")["reason"])

    def test_counts_come_from_the_stored_rows(self):
        """Review 10.12.: a night pass killed after it paid (a deploy, the memory watchdog) wrote no pass line; its
        credits are in helius_credits, and that is what the first-night rule reads."""
        povijest.pilot_begin(self.con, pilot_cfg(), NIGHT1 - H)
        with mock.patch.object(wstore, "time", At(NIGHT1)):
            for w in (W["Conf"], W["Cand"], W["Kand"], W["Bund"]):
                wstore.log_credits(self.con, "povijest", 10, w)
        self.con.commit()
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM povijest_runs").fetchone()[0], 0)
        r = self.run_(MORNING)
        self.assertTrue(r["stopped"])
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["first_paid_ts"], row["night_n"], row["night_scored"]), (NIGHT1, 4, 0))
        self.assertIn("plaćeno 4 novčanika, ocijenjeno 0", row["reason"])

    def test_a_pass_without_a_paid_read_does_not_start_the_night_or_the_clock(self):
        r = self.run_(NIGHT1, cfg=pilot_cfg(kredita_dan=0))
        self.assertEqual(r["credits"], 0)
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["night_date"], row["first_paid_ts"]), (None, None))

    def test_day_passes_pay_nothing_under_a_pilot(self):
        """Review 10.12.: heavy Helius reads only 01-06; a day pass ran beside the night pass with its own `left`."""
        cfg = pilot_cfg(dan_udio=1.0)
        r = self.run_(NOW, cfg=cfg)
        self.assertEqual((r["credits"], self.calls), (0, []))
        self.assertEqual(povijest.budget(self.con, cfg, NOW, "day"), 0)
        self.assertEqual(povijest.budget(self.con, cfg, NIGHT1, "night"), 10000)
        self.assertEqual(povijest.budget(self.con, dict(cfg, pilot=None), NOW, "day"), 10000)   # no pilot: as before

    def test_a_night_pass_stops_paying_when_the_window_closes(self):
        cfg = pilot_cfg()
        end = povijest.night_window(NIGHT1)[1]
        self.assertEqual(povijest.pass_max_s(cfg, "night", NIGHT1), 3600)
        self.assertEqual(povijest.pass_max_s(cfg, "night", end - 600), 600)     # started at 05:50: 10 min
        self.assertEqual(povijest.pass_max_s(dict(cfg, pilot=None), "night", end - 600), 3600)
        self.assertEqual(povijest.pass_max_s(cfg, "day", NOW), 300)
        r = self.run_(end - 1, cfg=cfg)
        self.assertEqual(r["credits"], len(self.calls) * 10)

    def paid_by_night(self):
        r = self.run_(NIGHT1)                                               # the first night: the clock starts
        self.assertGreater(r["n"], 3)
        return sorted(povijest.piloted(self.con, NIGHT1))

    def test_three_days_with_few_verdicts_stop_it(self):
        paid = self.paid_by_night()
        self.kop(NIGHT1 + 2 * D, {w: "malo" for w in paid})               # everyone "premalo podataka"
        lines = []
        r = self.run_(NIGHT1 + 3 * D - H, lines=lines)                       # before day 3: still running
        self.assertFalse(r["paused"])
        r = self.run_(NIGHT1 + 3 * D + H, lines=lines)
        self.assertTrue(r["stopped"])
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["state"], row["seen"], row["piloted"]), ("ugasen", len(paid), len(paid)))
        self.assertLess(row["share"], 0.1)
        self.assertIn("presudu kopirljivosti ima", row["reason"])
        self.assertTrue(lines[-1].startswith("novčanici povijest: PILOT UGAŠEN SAM (t-1): nakon 3 dana presudu"))

    def test_three_days_with_enough_verdicts_go_on_to_the_cycle_cap(self):
        paid = self.paid_by_night()
        self.kop(NIGHT1 + 2 * D, {w: ("nije" if i == 0 else "kopirljivo" if i == 1 else "malo")
                                  for i, w in enumerate(paid)})
        lines = []
        r = self.run_(NIGHT1 + 3 * D + H, lines=lines)
        self.assertFalse(r["paused"])
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["state"], row["with_verdict"], row["seen"]), ("prosao", 2, len(paid)))
        self.assertTrue(any("nakon 3 dana presudu ima 2 od" in ln and "nastavlja" in ln for ln in lines))
        # judged once
        self.run_(NIGHT1 + 4 * D)
        self.assertEqual(povijest.pilot_row(self.con, "t-1")["check_ts"], NIGHT1 + 3 * D + H)

    def test_a_cut_measurement_does_not_judge(self):
        """Review 10.12.: a cut kopirljivost pass wrote kv zadnji but rows only for the tokens it reached; its time
        must not count the paid wallets it never measured."""
        paid = self.paid_by_night()
        self.kop(NIGHT1 - H, {})                                            # the last complete pass: before the reads
        self.kop(NIGHT1 + 2 * D, {w: "malo" for w in paid[:1]}, partial=True)
        n_calls = len(self.calls)
        lines = []
        r = self.run_(NIGHT1 + 3 * D + H, lines=lines)
        self.assertFalse(r["paused"])
        self.assertEqual((r["credits"], len(self.calls)), (0, n_calls))     # waits: pays nothing
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["state"], row["check_ts"], row["seen"]), ("ceka", None, 0))
        self.assertTrue(any("potpuno mjerenje kopirljivosti ima 0 od" in ln and "dotad bez plaćenih čitanja" in ln
                            for ln in lines))
        self.assertIn("čeka potpuno mjerenje kopirljivosti", lines[-1])
        # the next complete pass judges, and the pilot pays again
        self.kop(NIGHT1 + 3 * D + 2 * H, {w: "kopirljivo" for w in paid})
        self.run_(NIGHT1 + 3 * D + 3 * H)
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["state"], row["with_verdict"], row["seen"]), ("prosao", len(paid), len(paid)))
        self.assertEqual(povijest.budget(self.con, pilot_cfg(), NIGHT1 + 3 * D + 3 * H, "night"), 10000)   # pays again

    def test_no_measurement_waits_then_stops(self):
        self.paid_by_night()
        n_calls = len(self.calls)
        r = self.run_(NIGHT1 + 3 * D + H)
        self.assertFalse(r["stopped"])
        self.assertEqual((r["credits"], len(self.calls)), (0, n_calls))
        self.assertEqual(povijest.pilot_row(self.con, "t-1")["state"], "ceka")
        r = self.run_(NIGHT1 + 5 * D + H)                                   # 2 of cekaj_d 3 days: still waiting
        self.assertFalse(r["stopped"])
        r = self.run_(NIGHT1 + 6 * D + H)
        self.assertTrue(r["stopped"])
        self.assertEqual(len(self.calls), n_calls)
        self.assertIn("i još 3 dana čekanja potpuno mjerenje kopirljivosti ima 0 od",
                      povijest.pilot_row(self.con, "t-1")["reason"])
        self.assertIn("zadnje potpuno: nema", povijest.pilot_row(self.con, "t-1")["reason"])

    def test_the_pilot_ends_on_its_date(self):
        """Review 10.12.: the cycle cap renews with every Helius cycle; the approved 40k is for the current one."""
        cfg = pilot_cfg(pilot={"id": "t-1", "dana": 3, "presuda_min": 0.1, "min_n": 3, "do": "2026-11-21"})
        self.run_(NIGHT1, cfg=cfg)
        self.assertEqual(povijest.pilot_cfg(cfg)["do"], NOW + 2 * D + 13 * H)   # 21.11. 00:00 Zagreb = 20.11. 23:00 UTC
        n_calls = len(self.calls)
        r = self.run_(NOW + 2 * D + 13 * H + 30 * 60, cfg=cfg)
        self.assertTrue(r["stopped"])
        self.assertEqual(len(self.calls), n_calls)
        self.assertIn("pilot je došao do kraja (21.11.2026.)", povijest.pilot_row(self.con, "t-1")["reason"])
        self.assertFalse(povijest.enabled(cfg, path=self.wpath))

    def test_stored_pages_are_still_scored_after_the_stop(self):
        """Review 10.12.: the local scoring costs nothing; a stopped pilot does not leave paid pages unscored."""
        cfg = pilot_cfg(kredita_dan=80, pilot={"id": "t-1", "dana": 3, "presuda_min": 0.1, "min_n": 2})
        self.run_(NIGHT1, swaps=buys_only(self.calls), cfg=cfg)
        paid = set(self.calls)
        rest = next(w for w, _s in povijest.due(self.con, cfg, NIGHT1) if w not in paid)
        wstore.save_trades(self.con, rest, swaps_fake([])(rest)[0])
        self.con.commit()
        r = self.run_(MORNING, swaps=buys_only(self.calls), cfg=cfg)
        self.assertTrue(r["stopped"])
        self.assertEqual((r["local"]["n"], r["local"]["scored"], set(self.calls)), (1, 1, paid))
        self.assertIsNotNone(self.con.execute("SELECT scored_at FROM wallets WHERE wallet=?", (rest,)).fetchone()[0])

    def test_cycle_cap_counts_from_the_pilot_start(self):
        # 630k credits of this job before the pilot (2.-8.12.) do not use the pilot's cap
        wstore.log_credits(self.con, "povijest", 630_000, None)
        self.con.execute("UPDATE helius_credits SET ts = ? WHERE credits = 630000", (NIGHT1 - 3 * D,))
        self.con.commit()
        cfg = pilot_cfg(kredita_ciklus=100)                                 # 70 reserved a wallet, 10 spent each
        r = self.run_(NIGHT1, cfg=cfg)
        self.assertEqual(r["credits"], 40)   # a wallet is sent while spent + 70 <= 100: 0, 10, 20, 30 -> 40
        r = self.run_(NIGHT1 + D, cfg=cfg)                                  # a new UTC day: the cycle cap stays
        self.assertEqual(r["credits"], 0)
        self.assertEqual(povijest.budget(self.con, cfg, NIGHT1 + D, "night"), 60)
        self.assertIn("ciklus 40/100", r["line"])
        # 10.12. (review): a newer Helius cycle (account reading) before the pilot's end does not free the cap again
        start = povijest.pilot_row(self.con, "t-1")["start_ts"]
        with mock.patch("usage.heliuskocnica._reading",
                        lambda path=None: (NIGHT1 + 2 * D, 1, 2, NIGHT1 + 2 * D, NIGHT1 + 32 * D)):
            self.assertEqual(povijest.cycle_since(self.con, cfg, NIGHT1 + 2 * D + H), start)
            self.assertEqual(povijest.budget(self.con, cfg, NIGHT1 + 2 * D + H, "night"), 60)
            # without a pilot the cap is the Helius cycle's, as before
            self.assertEqual(povijest.cycle_since(self.con, dict(cfg, pilot=None), NIGHT1 + 2 * D + H), NIGHT1 + 2 * D)

    def test_the_approved_pilot_caps_are_ceilings_in_the_code(self):
        """Review 10.12.: the owner approved 10k a day, 40k in all, to 29.12. for pilot 2026-12-10; a config edit can
        lower them, never raise or drop them. Another pilot id is another decision."""
        approved = {"id": "2026-12-10", "dana": 3, "presuda_min": 0.1, "min_n": 20, "do": "2026-12-29"}
        c = povijest.approved(dict(povijest.DEFAULT, kredita_dan=60000, kredita_ciklus=None,
                                   pilot=dict(approved, do="2027-03-01")))
        self.assertEqual((c["kredita_dan"], c["kredita_ciklus"], c["pilot"]["do"]), (10000, 40000, "2026-12-29"))
        c = povijest.approved(dict(povijest.DEFAULT, kredita_dan=5000, kredita_ciklus=20000,
                                   pilot=dict(approved, do="2026-12-20")))
        self.assertEqual((c["kredita_dan"], c["kredita_ciklus"], c["pilot"]["do"]), (5000, 20000, "2026-12-20"))
        c = povijest.approved(dict(povijest.DEFAULT, kredita_dan="x", pilot={k: v for k, v in approved.items()
                                                                             if k != "do"}))
        self.assertEqual((c["kredita_dan"], c["kredita_ciklus"], c["pilot"]["do"]), (10000, 40000, "2026-12-29"))
        other = dict(povijest.DEFAULT, kredita_dan=60000, pilot=dict(approved, id="2027-01-05"))
        self.assertIs(povijest.approved(other), other)
        # the shipped config reads as approved, and the pass's budget holds the ceilings whatever config it is given
        self.assertEqual(povijest.config()["kredita_dan"], 10000)
        cfg = pilot_cfg(kredita_dan=60000, kredita_ciklus=None, pilot=approved)
        self.assertEqual(povijest.budget(self.con, cfg, NIGHT1, "night"), 10000)
        wstore.log_credits(self.con, "povijest", 35_000, None)
        self.con.execute("UPDATE helius_credits SET ts = ? WHERE credits = 35000", (NIGHT1 - 2 * D,))
        self.con.commit()
        povijest.pilot_begin(self.con, cfg, NIGHT1 - 3 * D)
        self.assertEqual(povijest.budget(self.con, cfg, NIGHT1, "night"), 5000)        # 40k - 35k since its start
        self.assertEqual(povijest.budget(self.con, dict(cfg, kredita_ciklus=0), NIGHT1, "night"), 0)

    def test_before_pump_wallets_are_paid_for_first_when_their_pages_are_not_stored(self):
        self.run_(NIGHT1, cfg=pilot_cfg(kredita_dan=4 * 70))
        first = self.calls[:4]
        self.assertEqual(set(first), {W["Conf"], W["Cand"], W["Kand"], W["Bund"]})
        self.assertEqual({povijest.GROUP[s] for s in ("prije_pumpe", "prije_pumpe_kandidat", "birdeye", "bundle")},
                         {"prije pumpe"})

    def test_stored_before_pump_wallets_are_scored_locally_and_shown_apart(self):
        """Review 10.12.: the "before pump" wallets whose pages were stored 2.-8.12. are scored from them (0 credits),
        so the paid reads go to the next wallets of the queue; the pilot's rules judge the paid ones, and the verdicts
        of the locally scored ones are kept and shown apart."""
        stored = (W["Conf"], W["Cand"])
        for w in stored:
            wstore.save_trades(self.con, w, swaps_fake([])(w)[0])
        self.con.commit()
        lines = []
        r = self.run_(NIGHT1, lines=lines)
        self.assertEqual((r["local"]["n"], r["local"]["scored"]), (2, 2))
        self.assertFalse(set(stored) & set(self.calls))                     # never paid for
        self.assertEqual(set(self.calls[:2]), {W["Kand"], W["Bund"]})       # the paid reads go on down the queue
        self.assertEqual(set(povijest.local_scored(self.con, NIGHT1)), set(stored))
        paid = sorted(povijest.piloted(self.con, NIGHT1))
        self.kop(NIGHT1 + 2 * D, dict({w: "kopirljivo" for w in paid}, **{W["Conf"]: "nije", W["Cand"]: "malo"}))
        lines = []
        self.run_(NIGHT1 + 3 * D + H, lines=lines)
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["state"], row["seen"], row["with_verdict"]), ("prosao", len(paid), len(paid)))
        self.assertEqual((row["lok_n"], row["lok_seen"], row["lok_verdict"]), (2, 2, 1))
        self.assertTrue(any("lokalno ocijenjeni iz reda (bez kredita, nisu u pravilu): presudu ima 1 od 2" in ln
                            for ln in lines))
        self.assertIn("(lokalno ocijenjeni, nisu u pravilu: 1 od 2)", lines[-1])

    def test_a_night_pass_scores_stored_pages_for_a_minute_at_most(self):
        """Review 10.12.: a night pass holds the heavy-job lock, so its local scoring (0 credits) stops after
        LOKALNO_NOC_S; the lock-free day passes go on with the rest of the stored wallets."""
        stored = (W["Conf"], W["Cand"], W["Kand"], W["Bund"])
        for w in stored:
            wstore.save_trades(self.con, w, swaps_fake([])(w)[0])
        self.con.commit()
        cfg = pilot_cfg()
        povijest.build_queue(self.con, self.p, cfg, NIGHT1)
        self.assertEqual({w for w, *_x in povijest.stored_due(self.con, cfg, NIGHT1)}, set(stored))
        got = {}
        for kind, now in (("night", NIGHT1), ("day", MORNING)):
            t = [0.0]

            def tick():
                t[0] += 25.0                       # every wallet scored takes 25 s of the pass
                return t[0]
            clk = povijest.Clock(povijest.pass_max_s(cfg, kind, now), tick)
            with mock.patch.object(wstore, "time", At(now)):
                got[kind] = povijest.local_first(self.con, cfg, now, clk, lambda _m: None, kind)[0]
        self.assertEqual(povijest.LOKALNO_NOC_S, 60)
        self.assertEqual(got, {"night": 2, "day": 2})      # without the night limit the night pass took all 4
        self.assertEqual(set(povijest.local_scored(self.con, NIGHT1)), set(stored))
        self.assertEqual(self.calls, [])

    def test_status_shows_the_pilot(self):
        self.run_(NIGHT1)
        cfg = pilot_cfg()
        with mock.patch.object(povijest, "config", lambda path=None: cfg):
            st = povijest.status(self.wpath, NIGHT1)
        self.assertIs(st["ukljuceno"], True)
        self.assertEqual((st["pilot"]["id"], st["pilot"]["state"], st["pilot"]["ciklus_strop"]), ("t-1", "radi", 40000))
        self.assertEqual(st["pilot"]["first_paid_ts"], NIGHT1)
        from ui import novadmin                                             # the owner's wallet admin page
        html = novadmin.povijest_html(st, NIGHT1)
        self.assertIn("Pilot povijesti (t-1)", html)
        self.assertRegex(html, r"Pilot povijesti \(t-1\)</span><b>radi</b><small>u ovom ciklusu 90 od 40\W000 jedinica")
        self.assertIn("plaća samo noću", html)


class NewestBlock(unittest.TestCase):
    """Review 10.12.: 2.-8.12. a fast wallet got one page (its newest ~100 transactions, under 2 h) a night."""

    def test_a_fast_wallets_windows_are_cut_a_slow_wallets_pauses_are_not(self):
        win_a = [NOW - 5 * D + 30 * i for i in range(40)]
        win_b = [NOW - D + 30 * i for i in range(40)]
        self.assertEqual(povijest.newest_block(win_a + win_b), (win_b[0], True))
        self.assertEqual(povijest.newest_block(win_b), (win_b[0], False))
        bursty = [NOW - k * 3 * D + 300 * i for k in range(5) for i in range(3)]   # 3 trades in 10 min every 3 days
        self.assertEqual(povijest.newest_block(bursty), (min(bursty), False))
        self.assertEqual(povijest.newest_block([]), (None, False))

    def test_local_scoring_reads_the_newest_window_only(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p, con = world(tmp.name)
        self.addCleanup(con.close)
        w = W["R15"]
        x, y = "MintX" + "1" * 39, "MintY" + "1" * 39
        old = [{"sig": f"a{i}", "ts": NOW - 5 * D + 30 * i, "mint": x, "tokens": 10.0, "sol": -0.1, "kind": "buy"}
               for i in range(40)]                                          # its sells fell in the hole
        new = [{"sig": f"b{i}", "ts": NOW - D + 30 * i, "mint": y, "tokens": (10.0 if i % 2 == 0 else -10.0),
                "sol": (-0.1 if i % 2 == 0 else 0.12), "kind": ("buy" if i % 2 == 0 else "sell")} for i in range(40)]
        wstore.save_trades(con, w, old + new)
        con.commit()
        cfg = dict(pilot_cfg(), pilot=None, kredita_ciklus=None, kredita_dan=0)
        with mock.patch("wallets.pnl.prices_sol", lambda m, c: ({}, None)):
            r = povijest.run("night", now=NOW, con=con, cfg=cfg, clock=Clock(), swaps=swaps_fake([]),
                             log=lambda _m: None, **p)
        self.assertGreaterEqual(r["local"]["cut"], 1)
        hist, stats = con.execute("SELECT history_from, stats FROM wallets WHERE wallet=?", (w,)).fetchone()
        self.assertEqual(hist, new[0]["ts"])
        self.assertEqual(json.loads(stats)["open"], 0)                      # mint X is not an open position
        self.assertEqual(con.execute("SELECT cut FROM povijest_lokalno WHERE wallet=?", (w,)).fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
