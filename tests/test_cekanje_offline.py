"""22.12. (vlasnik: "da, napravi mjerenje"; wallets/cekanje.py), offline, synthetic databases only: does waiting for a
price below the followed wallet's / influencer's entry beat buying 30 s after him.

  - one signal: a token that never comes back, one that falls to zero after our fill, a one-print wick, the price back
    above the level before our 30 s are over, a wallet that sells before our fill, a range that only formed (or was
    only written down) after the signal, holes in the prices, under 30k; never a fill better than the level
  - arm A is kopirljivost's own copy at 30 s
  - the whole pass: counts by hand, duplicates of several wallets are one cluster and one token, the sources stay
    byte-identical, the verdict's conditions, a cut pass goes on the next night and ends like an uncut one, a
    measured signal outlives its prices, at most 12 lines without an address
  - the schedule: first night after the deploy, nightly until complete, then weekly, never by day

    python3 -m unittest tests.test_cekanje_offline
"""
import contextlib
import datetime as dt
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402
import run_wallets  # noqa: E402
from ops import cpuguard, heavy  # noqa: E402
from raspon import store as rstore  # noqa: E402
from wallets import cekanje as C, kopija, kopirljivost as K, store as wstore  # noqa: E402

D, H = 86400, 3600
NOW = 1795600000 // D * D
NOPATHS = {k: None for k in ("hype", "kol", "league", "market", "fast", "minute", "events", "early", "insajderi",
                             "range", "momentum", "midcap", "raspon")}
T0 = 1_000_000
MM = "Market" + "m" * 38


def wal(name):
    return (name + "w" * 44)[:44]


def tok(k):
    return f"Tok{k:05d}" + "x" * 33          # not a pump.fun mint: no supply, no pool estimate -> the 3 % floor


def ser(points):
    return kopija.Series([(T0 + t, p, 0) for t, p in points])


def path(*parts, step=60):
    """[(from s, to s, price)] -> a print every `step` seconds."""
    return [(t, p) for a, b, p in parts for t in range(a, b, step)]


def one(points, sell=None, px0=1.0, call=False, eps=(), usd=None, supply=None, mint=None):
    t = C.Token(mint or tok(1), {"sol": ser(points), "usd": ser(usd or []), "liq": [], "supply": supply}, eps,
                T0 + 5 * D, lambda _t: 100.0, 0.0)
    row, fills = C.measure(t, call, T0, px0, T0 + sell if sell is not None else None)
    return row, {(f[0], f[1]): dict(zip(("lag", "ts", "g", "f", "z", "stv", "fl"), f[2:])) for f in fills}


class OneSignal(unittest.TestCase):
    def test_never_comes_back(self):
        row, f = one(path((30, 3 * D, 1.5)), sell=10 * H)
        self.assertEqual((row["st"], f), (C.S_OK, {}))
        self.assertEqual(row["kraj"], 24 * H)                          # seen all the time: it really did not come
        self.assertAlmostEqual(row["ag"], -0.03)                       # A: bought and sold at 1.5

    def test_falls_to_zero_after_our_fill(self):
        row, f = one(path((30, H, 1.2), (H, H + 600, 0.99), (H + 600, 3 * D, 0.0001)), sell=5 * H)
        b = f["B", 0]
        self.assertAlmostEqual(b["g"], 0.0001 - 1 - 0.03, places=6)    # the whole loss, never dropped as a bad price
        self.assertLess(b["f"], -0.9)                                  # the stop fills where the price was, not at -20 %
        # the same with a single last print after the fall: still a loss, not "no price"
        row, f = one(path((30, H, 1.2), (H, H + 600, 0.99)) + [(5 * H + 40, 0.0001)], sell=5 * H)
        self.assertLess(f["B", 0]["g"], -0.99)

    def test_wick_and_the_30_s_rule(self):
        wick = [(t, 0.5 if t == 30 + 60 * 60 else 1.3) for t, _p in path((30, 3 * D, 1))]
        self.assertEqual(one(wick, sell=5 * H)[1], {})
        # two prints under the level, but 30 s after the touch it is above again: we would not have got it
        pts = path((30, H, 1.3)) + [(H, 0.9), (H + 10, 0.9), (H + 31, 1.3)] + path((H + 60, 3 * D, 1.3))
        self.assertEqual(one(pts, sell=5 * H)[1], {})

    def test_fill_is_the_level_never_better(self):
        row, f = one(path((30, H, 1.3), (H, 3 * D, 0.7)), sell=5 * H)
        self.assertAlmostEqual(f["B", 0]["g"], 0.7 / 1.0 - 1 - 0.03)   # paid 1.0 although the print said 0.7
        self.assertAlmostEqual(f["B", 1]["g"], 0.7 / 0.97 - 1 - 0.03)
        self.assertAlmostEqual(f["B", 2]["g"], 0.7 / 0.90 - 1 - 0.03)
        self.assertAlmostEqual(f["B", 0]["stv"], -0.03)                # the side number: the print's own price
        self.assertEqual(f["B", 0]["ts"], T0 + H + 60)                 # the first print 30 s or more after the touch

    def test_wallet_sold_before_our_fill(self):
        rng = [(T0 - D, None, 0.9, 2.0, T0 - D, None)]
        pts = path((30, H, 1.3), (H, 3 * D, 0.95))
        row, f = one(pts, sell=1800, eps=rng, usd=pts)
        self.assertAlmostEqual(f["B", 0]["g"], 0.95 - 1 - 0.03)        # he is out: we are out 30 s after the buy
        self.assertIn(("C", 0), f)
        self.assertLess(T0 + 1800, f["C", 0]["ts"])                    # arm D refuses it (report: "prodao_prije")

    def test_range_as_known_then(self):
        pts = path((30, H, 1.3), (H, 3 * D, 0.95))
        known = (T0 - D, None, 0.9, 2.0, T0 - D, None)
        later = (T0 + 1800, None, 0.9, 2.0, T0 + 1800, None)           # formed after the signal
        backfilled = (T0 - D, None, 0.9, 2.0, T0 + 5 * H, None)        # declared for the past, written later
        over = (T0 - 3 * D, T0 - D, 0.9, 2.0, T0 - 3 * D, T0 - D)      # ended before the signal
        breaks = (T0 - D, T0 + 1000, 0.9, 2.0, T0 - D, T0 + 1000)      # known to be broken before the touch
        for eps, c_ok, r_ok, fill in (([known], 1, 1, True), ([later], 0, 0, False), ([backfilled], 0, 1, False),
                                      ([over], 0, 0, False), ([breaks], 1, 1, False)):
            row, f = one(pts, sell=5 * H, eps=eps, usd=pts)
            self.assertEqual((row["c_ok"], row["r_ok"], ("C", 0) in f), (c_ok, r_ok, fill), eps)
            self.assertIn(("B", 0), f)                                 # B does not ask for a range
        # at his entry but not in the lower third
        self.assertNotIn(("C", 0), one(pts, sell=5 * H, eps=[(T0 - D, None, 0.5, 1.1, T0 - D, None)], usd=pts)[1])
        # no USD price at the touch: unknown, not "did not come"
        row, f = one(pts, sell=5 * H, eps=[known])
        self.assertEqual((row["c_nep"] & 1, ("C", 0) in f), (1, False))

    def test_missing_prices(self):
        self.assertEqual(one([])[0]["st"], C.S_MISSED)
        self.assertEqual(one(path((200, D, 1.0)))[0]["st"], C.S_MISSED)          # nothing within 60 s of our entry
        row, f = one(path((30, H, 1.3), (3 * H, 3 * D, 0.9)), sell=5 * H)        # a two-hour hole before the dip
        self.assertEqual((f, row["kraj"] < H), ({}, True))                       # what came after it is not used
        # the SOL prints end, the USD series goes on: the signal is measured in USD, his entry = the price at his buy
        row, f = one(path((30, H, 1.3)), sell=5 * H, usd=path((0, H, 7.0), (H, 3 * D, 6.0)))
        self.assertEqual(row["usd"], 1)
        self.assertAlmostEqual(f["B", 0]["g"], 6 / 7 - 1 - 0.03)

    def test_under_30k(self):
        row, f = one(path((30, 3 * D, 1.0)), sell=5 * H, supply=200)             # 200 x 1 SOL x 100 $ = 20k
        self.assertEqual((row["st"], f), (C.S_UNDER, {}))
        row, f = one(path((30, H, 1.6), (H, 3 * D, 0.9)), sell=5 * H, supply=200)   # 32k at A, 20k at the dip
        self.assertEqual((row["st"], f["B", 0]["fl"], f["B", 0]["g"]), (C.S_OK, C.F_UNDER, None))

    def test_a_call(self):
        pts = [(-20, 1.0), (40, 1.4)] + path((90, H, 1.4), (H, 2 * H, 0.98), (2 * H, 3 * D, 1.3))
        row, f = one([], call=True, px0=None, usd=pts)
        self.assertAlmostEqual(f["B", 0]["g"], 0.15 - 0.03)            # below the price at the post, then the +15 % target
        self.assertAlmostEqual(row["ag"], 0.98 / 1.4 - 1 - 0.03)       # bought at once: the -20 % stop, where it crossed

    def test_arm_a_is_kopirljivost_at_30_s(self):
        pts = path((5, H, 1.2), (H, 2 * H, 1.8), (2 * H, 3 * D, 1.1), step=45)
        t = {"sol": ser(pts), "usd": ser([]), "liq": [(T0, 50_000.0)], "supply": 10_000}
        for sell in (300, H + 7, 2 * H + 1):
            w = K.wallet_trade("w", (tok(1), T0, 1.0, T0 + sell, 1.0, None), 30, t, 100.0, T0 + 5 * D, 0.01)
            row, _f = C.measure(C.Token(tok(1), t, (), T0 + 5 * D, lambda _t: 100.0, 0.01), False, T0, 1.0, T0 + sell)
            self.assertAlmostEqual(row["ag"], w["ret"])
        c = K.call_trade(tok(1), T0, 30, t, 100.0, T0 + 5 * D, 0.01)
        row, _f = C.measure(C.Token(tok(1), t, (), T0 + 5 * D, lambda _t: 100.0, 0.01), True, T0, None, None)
        self.assertAlmostEqual(row["ag"], c["ret"])


class Verdict(unittest.TestCase):
    def cell(self, **k):
        c = {"kupljeno": 100, "dana": 20, "tokena": 30, "int90_pct": [0.1, 5], "bez_najboljeg_pct": 1.0,
             "razlika": {"int90_pct": [0.1, 2]}}
        return {**c, **k}

    def test_every_condition(self):
        self.assertEqual(C.verdict(self.cell()), "radi")
        for k in ({"kupljeno": 99}, {"dana": 19}, {"tokena": 29}):
            self.assertEqual(C.verdict(self.cell(**k)), "premalo podataka")
        for k in ({"int90_pct": [-0.1, 5]}, {"bez_najboljeg_pct": -1.0}, {"razlika": {"int90_pct": [-0.1, 2]}},
                  {"int90_pct": None}):
            self.assertEqual(C.verdict(self.cell(**k)), "ne radi")

    def test_the_two_intervals_agree(self):
        s = [((k * 37) % 11 - 4) / 50 for k in range(400)]
        a, b = C.interval(s, [1] * 400), C.interval(s, [1] * 400, boot=True)
        self.assertAlmostEqual(a[0], b[0], places=2)
        self.assertAlmostEqual(a[1], b[1], places=2)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Pass(unittest.TestCase):
    """30 days, 5 tokens a day. Two wallets buy each token at 1.0 within a minute (duplicates) and sell 5 h later at
    1.5; the market prints 1.2 at once. On 4 tokens of 5 it dips to 0.95 after an hour, the fifth never comes back."""
    N_DAYS, PER = 30, 5

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.wdb, self.rdb, self.out = (os.path.join(d, n) for n in ("wallets.db", "raspon.db", "cekanje.db"))
        con, rcon = wstore.connect(self.wdb), rstore.connect(self.rdb)
        for w in ("prvi", "drugi"):
            con.execute("INSERT INTO wallets (wallet, first_seen, last_seen, scored_at) VALUES (?,?,?,?)",
                        (wal(w), NOW - 60 * D, NOW, NOW - D))
        rows, k = [], 0
        for day in range(self.N_DAYS):
            for j in range(self.PER):
                k += 1
                m, t0 = tok(k), NOW - (self.N_DAYS + 4 - day) * D + 2 * H + j * 60
                for n, w in enumerate(("prvi", "drugi")):
                    rows += [(wal(w), f"b{k}{w}", t0 + 5 * n, m, 1e6, -1e6, "buy"),
                             (wal(w), f"s{k}{w}", t0 + 5 * H + 5 * n, m, -1e6, 1.5e6, "sell")]
                back = j < 4
                for s in range(20, 30 * H, 600):
                    px = 1.5 if s >= 5 * H else 0.95 if back and H <= s < 3 * H else 1.2
                    for e in (0, 35):
                        rows.append((MM, f"m{k}-{s + e}", t0 + s + e, m, 1e5, -1e5 * px, "buy"))
        con.executemany("INSERT INTO wallet_trades VALUES (?,?,?,?,?,?,?)", rows)
        con.commit()
        con.close()
        rcon.commit()
        rcon.close()
        self.p = dict(NOPATHS, wallets=self.wdb, raspon=self.rdb)

    def go(self, now=NOW, out=None, **k):
        logs = []
        res = C.run(now=now, log=logs.append, p=self.p, path=out or self.out, budget_s=k.pop("budget_s", 0), fee=0.0, **k)
        return res, logs

    def test_whole_pass(self):
        before = [sha(x) for x in (self.wdb, self.rdb)]
        res, logs = self.go()
        self.assertEqual([sha(x) for x in (self.wdb, self.rdb)], before)             # read-only
        self.assertFalse(res["djelomicno"])
        self.assertEqual(res["signali"], {"novcanici": {"s_cijenom": 300}})
        self.assertEqual((res["dana_starije"], res["dana_novije"]), (18, 12))
        b = res["celije"]["sve"][C.MAIN["B"]]["sve"]
        self.assertEqual((b["signala"], b["kupljeno"], b["nije_dosao"], b["ne_zna_se"]), (300, 240, 60, 0))
        self.assertEqual((b["tokena"], b["dana"]), (120, 30))                        # duplicates: one token, not two
        self.assertAlmostEqual(b["prosjek_pct"], 47.0)                               # 1.0 -> 1.5, minus 3 %
        self.assertAlmostEqual(b["po_signalu_pct"], 47.0 * 0.8)
        self.assertAlmostEqual(b["odmah_kad_nije_dosao_pct"], 22.0)                  # the price of waiting: 1.2 -> 1.5
        self.assertAlmostEqual(b["razlika"]["prosjek_pct"], 47.0 * 0.8 - 22.0)
        self.assertEqual(res["celije"]["sve"][C._name("B", C.H, 0, 0)]["sve"]["kupljeno"], 240)
        self.assertEqual(res["celije"]["sve"][C._name("B", C.WAITS[0], 2, 0)]["sve"]["kupljeno"], 0)   # -10 %: never
        # the newer part has 12 days: under the declared 20, whatever the numbers say
        self.assertEqual(res["presuda"], {k: "premalo podataka" for k in "BCD"})
        self.assertEqual(res["kopirljivih_prije_reza"], 2)
        self.assertIn("kopirljivi", res["celije"]["novije"][C.MAIN["B"]])
        self.assertNotIn("kopirljivi", res["celije"]["sve"][C.MAIN["B"]])            # chosen there: no test there
        self.assertTrue(0 < len(logs) <= 12)
        self.assertTrue(all(x.startswith(C.PREFIX) and "\n" not in x for x in logs))
        with open(C.json_path(self.out), encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(json.loads(text)["redovi"], logs)
        for x in (text, "\n".join(logs)):
            self.assertNotIn(wal("prvi"), x)
            self.assertNotIn("Tok0", x)
        self.assertEqual(C.last_lines(self.out), logs)

    def test_duplicates_are_one_cluster(self):
        self.go()
        con = sqlite3.connect(self.out)
        args = {"lo": 0, "hi": NOW, "red": None, "mint": None}
        cells, _ = C._arm(con, args, "B", 0, NOW, set())
        con.close()
        c = cells["sve", C.MAIN["B"], "sve"]
        self.assertEqual((len(c.x), len(c.mean.s), set(c.mean.n)), (240, 120, {2}))

    def test_radi_with_enough_days_and_sold_before(self):
        with mock.patch.object(C, "MIN_DAYS", 10), mock.patch.object(C, "MIN_BOUGHT", 90):   # 12 days, 96 bought
            res, _ = self.go()
        self.assertEqual(res["presuda"]["B"], "radi")
        self.assertEqual(res["presuda"]["C"], "premalo podataka")
        con = sqlite3.connect(self.wdb)                         # now he sells after half an hour, before the dip
        con.execute("UPDATE wallet_trades SET ts = ts - ? WHERE sig LIKE 's%'", (5 * H - 1800,))
        con.commit()
        con.close()
        res, _ = self.go(out=os.path.join(self.tmp.name, "b.db"))
        x = res["celije"]["sve"][C._name("B_drzi", C.WAITS[0], 0, 0)]["sve"]
        self.assertEqual((x["kupljeno"], x["prodao_prije"], x["nije_dosao"]), (0, 240, 60))
        self.assertLess(res["celije"]["sve"][C.MAIN["B"]]["sve"]["prosjek_pct"], 0)

    def test_a_cut_pass_goes_on_and_ends_the_same(self):
        ref, _ = self.go(out=os.path.join(self.tmp.name, "ref.db"))
        real, n = C.measure, {"n": 0}

        def slow(*a):
            n["n"] += 1
            return real(*a)
        rss = lambda: 9999 if n["n"] >= 100 else 1   # noqa: E731
        with mock.patch.object(C, "measure", slow), mock.patch("ops.mem.rss_mb", rss), mock.patch.object(C, "CHUNK", 20):
            res, logs = self.go()
        self.assertTrue(res["djelomicno"])
        self.assertEqual((res["prekid"], res["tokena_u_prolazu"]), ("memorija", 50))
        self.assertEqual(res["celije"]["sve"][C.MAIN["B"]]["sve"]["signala"], 100)   # only the tokens it reached
        self.assertIn("djelomično", logs[0])
        self.assertTrue(C.due(NOW + D, self.out))
        res, _ = self.go(now=NOW + D)                           # the next night: the rest, on the same window
        self.assertFalse(res["djelomicno"])
        self.assertEqual((res["ts"], res["celije"], res["presuda"]), (ref["ts"], ref["celije"], ref["presuda"]))

    def test_a_measured_signal_outlives_its_prices(self):
        self.go()
        con = sqlite3.connect(self.wdb)
        con.execute("DELETE FROM wallet_trades WHERE wallet = ?", (MM,))
        con.execute("DELETE FROM wallet_trades WHERE wallet = ?", (wal("drugi"),))
        con.commit()
        con.close()
        res, _ = self.go(now=NOW + D)
        self.assertEqual(res["signali"]["novcanici"]["s_cijenom"], 300)

    def test_nothing_readable_is_not_a_result(self):
        self.p["wallets"] = None
        res, logs = self.go()
        self.assertEqual((res["dana"], res["presuda"]["B"]), (0, "premalo podataka"))
        self.assertLessEqual(len(logs), 12)
        self.assertTrue(C.due(NOW + D, self.out))               # not a week of silence: the next night again

    def test_first_call_ever(self):
        kdb = os.path.join(self.tmp.name, "kol.db")
        con = sqlite3.connect(kdb)
        con.execute("CREATE TABLE calls (tweet_id TEXT, token TEXT, handle TEXT, ts INTEGER, kind TEXT)")
        con.executemany("INSERT INTO calls VALUES ('x',?,?,?,?)", [
            (tok(1), "a", NOW - 90 * D, "call"), (tok(1), "a", NOW - 10 * D, "call"),      # called long before
            (tok(2), "a", NOW - 10 * D, "call"), (tok(3), "tg:x", NOW - 10 * D, "call"), (tok(4), "a", NOW - H, "call")])
        con.commit()
        con.close()
        self.p.update(kol=kdb, wallets=None)
        self.go()
        con = sqlite3.connect(self.out)
        self.assertEqual(con.execute("SELECT t.mint FROM signali s JOIN tokeni t USING (tid)").fetchall(), [(tok(2),)])
        con.close()


def zg(day, hh, mm=0):
    return dt.datetime(2026, 12, day, hh, mm, tzinfo=ZoneInfo("Europe/Zagreb")).timestamp()


class Schedule(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "cekanje.db")
        self.slots, self.runs, self.logs = [], [], []

    def look(self, t, whole=True, got=(True,), fail=False):
        got = list(got)

        @contextlib.contextmanager
        def slot(wait=None, priority=False, label=None, lane="a"):
            self.slots.append((round(wait), priority))
            yield got.pop(0) if got else False

        def run(now, log, p, path, until):
            self.runs.append((now, until))
            if fail:
                return {}
            con = C.connect(path)
            K._kv(con, "zadnji_potpun" if whole else "rad", int(now) if whole else {"hi": int(now)})
            con.commit()
            con.close()
            return {"ok": 1}
        n = len(self.runs)
        with mock.patch.object(heavy, "slot", slot), mock.patch.object(C, "run", run):
            C.job(log=self.logs.append, path=self.db, clock=lambda: t)
        return len(self.runs) - n

    def test_first_night_nightly_then_weekly(self):
        self.assertEqual(self.look(zg(22, 14)), 0)                       # deployed by day: nothing
        self.assertEqual(self.look(zg(23, 1, 5), whole=False), 1)        # the first night
        self.assertEqual(self.runs[0][1], zg(23, 5, 45))
        self.assertEqual(self.look(zg(23, 2, 5)), 0)                     # once a night
        self.assertEqual(self.look(zg(24, 1, 5)), 1)                     # not complete: the next night again
        con = C.connect(self.db)
        con.execute("DELETE FROM kv WHERE key = 'rad'")
        con.commit()
        con.close()
        self.assertEqual([self.look(zg(d, 1, 5)) for d in range(25, 32)], [0, 0, 0, 0, 0, 0, 1])   # then weekly

    def test_waits_like_everyone_then_with_the_ticket(self):
        self.assertEqual(self.look(zg(23, 1), got=(False, True)), 1)
        self.assertEqual(self.slots, [(9000, False), (15300, True)])
        self.slots.clear()
        self.assertEqual(self.look(zg(24, 5, 30)), 0)                    # too late tonight
        self.assertEqual(self.slots, [])

    def test_a_failing_pass_stops_after_three_starts(self):
        self.assertEqual([self.look(zg(23, h, 5), fail=True) for h in (1, 2, 3, 4)], [1, 1, 1, 0])
        self.assertEqual(self.look(zg(24, 1, 5)), 1)

    def test_a_job_never_raises(self):
        with mock.patch.object(C, "due", side_effect=OSError("disk")):
            self.assertEqual(C.job(log=self.logs.append, path=self.db, clock=lambda: zg(23, 2)), 0)
        self.assertTrue(self.logs[-1].startswith(C.PREFIX))

    def test_the_entry(self):
        e = [x for x in run_sched.VAL2 if x[0] == "cekanje"]
        self.assertEqual(e, [("cekanje", run_sched.every, (["run_wallets.py", "cekanje", "--job"], 60.0, True, True),
                              "wallets/cekanje.py")])
        self.assertIn("cekanje", [j[0] for j in run_sched.JOBS])
        got = cpuguard.classify([sys.executable, os.path.join(ROOT, "run_wallets.py"), "cekanje", "--job"])
        self.assertIn("wallets", got)

    def test_the_commands(self):
        with mock.patch.object(C, "job") as j, mock.patch.object(C, "run") as r, mock.patch("os.nice", return_value=10), \
                mock.patch.dict(os.environ, {"CEKANJE_DB": self.db}), mock.patch("builtins.print") as pr:
            run_wallets.main(["cekanje", "--job"])
            self.assertEqual((j.call_count, r.call_count), (1, 0))
            run_wallets.main(["cekanje"])
            self.assertEqual((j.call_count, r.call_count), (1, 0))       # only shows the last result
            self.assertIn("još nema rezultata", pr.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
