"""10.12. (vlasnik: "Kreni s preporukom za Helius, do 1,0 M"; the history pilot of that plan), offline:

  - the proof the pilot cannot pay for nothing again: the scorer scores a wallet the registry never saw from a
    recorded-shape getTransactionsForAddress page (tests/fixtures/povijest/gtfa_wallet.json: full, jsonParsed, desc)
    through the real request path (wallets/rpc -> event_calendar/http, only urlopen is faked), and the pass books its
    Helius calls in usage.db under the job name "povijest". Before 8.12. the same page ended in "greška: TypeError"
    AFTER the page was paid and stored: score_one read wallets.history_from of a row that did not exist;
  - trades already stored (the pages paid 2.-8.12.) are scored from wallet_trades first, 0 credits;
  - the pilot's own rules, persisted in wallets.db povijest_pilot and read by enabled() (start.sh too): the first night
    that scores 0 of the wallets it paid for stops it; dana (3) days after the first paid read fewer than presuda_min
    (10 %) of the paid wallets with a kopirljivost verdict stops it (no measurement stops it too), else it goes on;
    one line when it stops, then paused passes without a Helius call; a new pilot id starts again;
  - the cycle cap counts this job's credits from the pilot's start (never the 630k paid before it), from a newer Helius
    cycle start when the account reading has one;
  - the "before pump" wallets (prije pumpe: confirmed and unconfirmed pump groups, Birdeye's top traders, bundles) are
    read first.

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
REC_NOW = 1796697000          # 2026-12-08 02:10 UTC: the last night the old code paid and scored nobody
NIGHT1 = NOW + 15 * H         # 01:00 UTC = 02:00 Zagreb: inside the night window (01-06 Zagreb)
MORNING = NOW + 21 * H        # 07:00 UTC = 08:00 Zagreb: the first pass after that night


def pilot_cfg(**kw):
    c = dict(povijest.config(), ukljuceno=True, workers=1, kredita_dan=10000, kredita_ciklus=40000,
             pilot={"id": "t-1", "dana": 3, "presuda_min": 0.1})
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
    """The real request path with one recorded-shape answer; no network."""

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

    def test_fixed_scorer_scores_an_unknown_wallet_from_a_recorded_page(self):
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

    def test_the_old_failure_and_why_it_scored_nobody(self):
        """Before 8.12. score_one read `SELECT history_from FROM wallets WHERE wallet=?` with fetchone()[0]: for a
        queue wallet the registry never saw that is None[0] -> TypeError, raised AFTER the page's credits were logged
        and its trades saved; the pass committed both, marked the wallet "greška" and offered it again next pass."""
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
        self.assertEqual(r["local"], {"n": 1, "scored": 1, "profitable": 1})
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

    def kop(self, ts, verdicts):
        from wallets import kopirljivost
        kc = kopirljivost.connect(self.p["kopirljivost_db"])
        for w, v in verdicts.items():
            for d in (5, 30, 120):
                kc.execute("INSERT OR REPLACE INTO kopirljivost (kind, source, delay, verdict, updated) VALUES "
                           "(?,?,?,?,?)", ("novcanik", w, d, v if d == 5 else "malo", ts))
        kc.execute("INSERT OR REPLACE INTO kv VALUES ('zadnji', ?)", (json.dumps({"ts": ts}),))
        kc.commit()
        kc.close()

    def test_night_window(self):
        self.assertIsNone(povijest.night_window(NOW))                       # 11:00 Zagreb
        s, e, day = povijest.night_window(NIGHT1)
        self.assertEqual((s, e, day), (NOW + 14 * H, NOW + 19 * H, "2026-11-19"))   # 01-06 Zagreb = 00-05 UTC

    def test_first_night_that_scores_nobody_stops_it_once_and_for_good(self):
        lines = []
        r = self.run_(NIGHT1, swaps=buys_only(self.calls), lines=lines)
        self.assertGreater(r["n"], 0)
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
        r = self.run_(MORNING + 3 * H, cfg=pilot_cfg(pilot={"id": "t-2", "dana": 3, "presuda_min": 0.1}))
        self.assertFalse(r["paused"])

    def test_first_night_with_scores_goes_on(self):
        self.run_(NIGHT1)
        lines = []
        r = self.run_(MORNING, lines=lines)
        self.assertFalse(r["paused"])
        self.assertTrue(any("pilot t-1: prva noć (2026-11-19) ocijenila" in ln and "nastavlja" in ln for ln in lines))
        self.assertEqual(povijest.pilot_row(self.con, "t-1")["night_ok"], 1)

    def test_a_pass_without_a_paid_read_does_not_start_the_night_or_the_clock(self):
        r = self.run_(NIGHT1, cfg=pilot_cfg(kredita_dan=0))
        self.assertEqual(r["credits"], 0)
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["night_date"], row["first_paid_ts"]), (None, None))

    def paid_by_day(self):
        r = self.run_(NOW)                                                 # a day pass: the clock starts, no night
        self.assertGreater(r["n"], 3)
        return sorted(povijest.piloted(self.con, NOW))

    def test_three_days_with_few_verdicts_stop_it(self):
        paid = self.paid_by_day()
        self.kop(NOW + 2 * D, {w: "malo" for w in paid})                  # everyone "premalo podataka"
        lines = []
        r = self.run_(NOW + 3 * D - H, lines=lines)                          # before day 3: still running
        self.assertFalse(r["paused"])
        r = self.run_(NOW + 3 * D + H, lines=lines)
        self.assertTrue(r["stopped"])
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["state"], row["seen"], row["piloted"]), ("ugasen", len(paid), len(paid)))
        self.assertLess(row["share"], 0.1)
        self.assertIn("presudu kopirljivosti ima", row["reason"])
        self.assertTrue(lines[-1].startswith("novčanici povijest: PILOT UGAŠEN SAM (t-1): nakon 3 dana presudu"))

    def test_three_days_with_enough_verdicts_go_on_to_the_cycle_cap(self):
        paid = self.paid_by_day()
        self.kop(NOW + 2 * D, {w: ("nije" if i == 0 else "kopirljivo" if i == 1 else "malo")
                               for i, w in enumerate(paid)})
        lines = []
        r = self.run_(NOW + 3 * D + H, lines=lines)
        self.assertFalse(r["paused"])
        row = povijest.pilot_row(self.con, "t-1")
        self.assertEqual((row["state"], row["with_verdict"], row["seen"]), ("prosao", 2, len(paid)))
        self.assertTrue(any("nakon 3 dana presudu ima 2 od" in ln and "nastavlja" in ln for ln in lines))
        # judged once
        self.run_(NOW + 4 * D)
        self.assertEqual(povijest.pilot_row(self.con, "t-1")["check_ts"], NOW + 3 * D + H)

    def test_only_wallets_the_measurement_had_count(self):
        paid = self.paid_by_day()
        self.kop(NOW - H, {w: "nije" for w in paid})                       # the last measurement is older
        r = self.run_(NOW + 3 * D + H)
        self.assertTrue(r["stopped"])
        self.assertIn("nijedan od", povijest.pilot_row(self.con, "t-1")["reason"])

    def test_no_measurement_at_all_stops_it(self):
        self.paid_by_day()
        r = self.run_(NOW + 3 * D + H)
        self.assertTrue(r["stopped"])
        self.assertIn("zadnje mjerenje: nema", povijest.pilot_row(self.con, "t-1")["reason"])

    def test_cycle_cap_counts_from_the_pilot_start(self):
        # 630k credits of this job before the pilot (2.-8.12.) do not use the pilot's cap
        wstore.log_credits(self.con, "povijest", 630_000, None)
        self.con.execute("UPDATE helius_credits SET ts = ? WHERE credits = 630000", (NOW - 3 * D,))
        self.con.commit()
        cfg = pilot_cfg(kredita_ciklus=100, dan_udio=1.0)                   # 70 reserved a wallet, 10 spent each
        r = self.run_(NOW, cfg=cfg)
        self.assertEqual(r["credits"], 40)   # a wallet is sent while spent + 70 <= 100: 0, 10, 20, 30 -> 40
        r = self.run_(NOW + D, cfg=cfg)                                     # a new UTC day: the cycle cap stays
        self.assertEqual(r["credits"], 0)
        self.assertEqual(povijest.budget(self.con, cfg, NOW + D, "night"), 60)
        self.assertIn("ciklus 40/100", r["line"])
        # a newer Helius cycle (account reading) counts from its own start
        with mock.patch("usage.heliuskocnica._reading", lambda path=None: (NOW + 2 * D, 1, 2, NOW + 2 * D, NOW + 32 * D)):
            self.assertEqual(povijest.cycle_since(self.con, cfg, NOW + 2 * D + H), NOW + 2 * D)
            self.assertEqual(povijest.budget(self.con, cfg, NOW + 2 * D + H, "night"), 100)

    def test_before_pump_wallets_are_paid_for_first(self):
        cfg = pilot_cfg(kredita_dan=4 * 70)                                 # room for four wallets
        self.run_(NOW + 2 * H, cfg=dict(cfg, kredita_dan=4 * 70 + 0, dan_udio=1.0))
        first = self.calls[:4]
        self.assertEqual(set(first), {W["Conf"], W["Cand"], W["Kand"], W["Bund"]})
        self.assertEqual({povijest.GROUP[s] for s in ("prije_pumpe", "prije_pumpe_kandidat", "birdeye", "bundle")},
                         {"prije pumpe"})

    def test_status_shows_the_pilot(self):
        self.run_(NOW)
        cfg = pilot_cfg()
        with mock.patch.object(povijest, "config", lambda path=None: cfg):
            st = povijest.status(self.wpath, NOW)
        self.assertIs(st["ukljuceno"], True)
        self.assertEqual((st["pilot"]["id"], st["pilot"]["state"], st["pilot"]["ciklus_strop"]), ("t-1", "radi", 40000))
        self.assertEqual(st["pilot"]["first_paid_ts"], NOW)
        from ui import novadmin                                             # the owner's wallet admin page
        html = novadmin.povijest_html(st, NOW)
        self.assertIn("Pilot povijesti (t-1)", html)
        self.assertRegex(html, r"Pilot povijesti \(t-1\)</span><b>radi</b><small>u ovom ciklusu 90 od 40\W000 jedinica")


if __name__ == "__main__":
    unittest.main()
