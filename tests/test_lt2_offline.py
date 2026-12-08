"""Graduation Survival 2, the analysis (longtail/analyze.py and longtail/lt2.py), offline.

One rule in one place: the fast Kaplan-Meier equals the old one float for float, delayed entry counts a graduation
only from the age at which it was first seen, silent pools die on an hourly grid (R1, behind SILENT_ZERO), day candles
carry the fate to 90 days with the gap rule (R2), the rug / creator / seller joins (R3), the data block every page
reads (compute) and the read-only counts command. No network, no key; every database is a temporary file."""
import math
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from longtail import analyze as A  # noqa: E402
from longtail import store  # noqa: E402

H = 3600
DAY = 86400
T0 = 1_764_547_200          # 2025-12-01 00:00 UTC, a UTC midnight; every fixture time is counted from here
P0 = 5e-5                   # graduation price: FDV 50k $ at 1e9 supply
# the tables lanes C and E create (SPEC E1); the analysis only reads them and must work without any of them
LT2_DDL = """
CREATE TABLE IF NOT EXISTS daily (pool TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY(pool, ts));
CREATE TABLE IF NOT EXISTS life (pool TEXT PRIMARY KEY, read_ts INTEGER, first_ts INTEGER, last_ts INTEGER, n INTEGER,
  pages INTEGER, status TEXT, next_ts INTEGER);
CREATE TABLE IF NOT EXISTS crash (pool TEXT PRIMARY KEY, read_ts INTEGER, src TEXT, n_min INTEGER, crash INTEGER,
  crash_min REAL, pre_x REAL, bottom_x REAL, after_x REAL, peak_x REAL, sens TEXT);
CREATE TABLE IF NOT EXISTS creators (token TEXT, src TEXT, creator TEXT, pda INTEGER, read_ts INTEGER,
  PRIMARY KEY(token, src));
CREATE TABLE IF NOT EXISTS wallet_kind (wallet TEXT PRIMARY KEY, owner TEXT, executable INTEGER, read_ts INTEGER);
CREATE TABLE IF NOT EXISTS capture (hour_ts INTEGER, dex TEXT, read_ts INTEGER, ours INTEGER, found INTEGER,
  ours_found INTEGER, extra INTEGER, ours_alive7 INTEGER, alive7_found INTEGER, PRIMARY KEY(hour_ts, dex, read_ts));
CREATE TABLE IF NOT EXISTS crash_sellers (pool TEXT, wallet TEXT, win TEXT, usd REAL, n INTEGER, src TEXT,
  PRIMARY KEY(pool, wallet, win));
CREATE TABLE IF NOT EXISTS seller_stats (wallet TEXT PRIMARY KEY, pools_sold INTEGER, rugs_window INTEGER,
  usd_window REAL, first_ts INTEGER, last_ts INTEGER, read_ts INTEGER);
CREATE TABLE IF NOT EXISTS chain_cohort (pool TEXT PRIMARY KEY, token TEXT, day TEXT, sig TEXT, created_ts INTEGER,
  ours INTEGER, read_ts INTEGER);
CREATE TABLE IF NOT EXISTS capture_days (day TEXT, src TEXT, n INTEGER, read_ts INTEGER, PRIMARY KEY(day, src));
"""


class Db(unittest.TestCase):
    """A temporary tracker database per test; `lt2=True` also creates the tables of lanes C and E."""
    lt2_tables = False

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "survival.db")
        self.con = store.connect(self.path)
        if self.lt2_tables:
            self.con.executescript(LT2_DDL)

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def pool(self, pool, created, seen=None, token=None, p0=P0, lp="pump.fun", name=None, fdv0="p0"):
        """One pools row. seen=None: found one minute after creation (a live row)."""
        dex, suf = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk"),
                    "bags": ("meteora-damm-v2", "BAGS")}[lp]
        self.con.execute(
            "INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, launchpad) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (pool, token or ("Mint" + pool + suf), name or (pool + " / SOL"), dex, created,
             created + 60 if seen is None else seen, p0, (p0 * 1e9 if p0 else None) if fdv0 == "p0" else fdv0, lp))

    def candles(self, pool, created, hours, close=1.0, vol=5000.0, marker=True, p0=P0):
        """Hourly candles for the hour indexes in `hours` (0 = the hour the pool was created in). close and vol are
        numbers or functions of the hour index; close is a multiple of the graduation price."""
        base = created - created % H
        for h in hours:
            c = (close(h) if callable(close) else close) * p0
            v = vol(h) if callable(vol) else vol
            self.con.execute("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", (pool, base + h * H, c, c, c, c, v))
        if marker:
            self.con.execute("INSERT OR IGNORE INTO candles VALUES (?,?,0,0,0,0,0)", (pool, -1))

    def obs(self, pool, created, ages, price=1.0, vol24=9000.0, p0=P0):
        for a in ages:
            pr = (price(a) if callable(price) else price) * p0
            self.con.execute("INSERT INTO obs VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (pool, int(created + a * H), a, pr, pr * 1e9, 9000, vol24 / 24, vol24, 5, 50))


def km_ref(items, checkpoints=A.CHECKPOINTS):
    """The body of analyze.km as it was on 8 Dec 2026 (one pass over every item per event time), kept as the
    reference the fast version must equal."""
    times = sorted({e for e, _ in items if e is not None})
    s, curve = 1.0, []
    for t in times:
        at_risk = sum(1 for e, last in items if (e if e is not None else last) >= t)
        deaths = sum(1 for e, _ in items if e == t)
        if at_risk:
            s *= 1 - deaths / at_risk
        curve.append((t, s))
    res = {}
    for cp in checkpoints:
        val = 1.0
        for t, sv in curve:
            if t <= cp:
                val = sv
        at_risk = sum(1 for e, last in items if (e if e is not None else last) >= cp)
        res[cp] = {"survival": round(val, 4), "at_risk": at_risk}
    return res, curve


def km_entry_ref(items, entry, checkpoints):
    """Delayed entry by the definition, one pass per event time: at risk at t when entry < t <= exit; an item whose
    exit is at or before its entry never counts."""
    kept = [(e, last, en) for (e, last), en in zip(items, entry) if (e if e is not None else last) > en]
    times = sorted({e for e, _l, _en in kept if e is not None})
    s, curve, risk = 1.0, [], {}
    for t in times:
        n = sum(1 for e, last, en in kept if en < t <= (e if e is not None else last))
        d = sum(1 for e, _l, _en in kept if e == t)
        s *= 1 - d / n
        curve.append((t, s))
        risk[t] = n
    res, prev = {}, None
    for cp in sorted(checkpoints):
        val = 1.0
        for t, sv in curve:
            if t <= cp:
                val = sv
        n = sum(1 for e, last, en in kept if en < cp <= (e if e is not None else last))
        between = [risk[t] for t in times if (prev is None or t > prev) and t <= cp]
        res[cp] = {"survival": round(val, 4), "at_risk": n, "min_risk": min([n] + between)}
        prev = cp
    return res, curve


def _random_items(rng, n, ties=True):
    items = []
    for _ in range(n):
        last = rng.choice((0.5, 1, 2, 6, 24, 24.0, 30, 72, 168, 170)) if ties else rng.uniform(0.01, 400)
        if rng.random() < 0.6:
            items.append((last, last))
        else:
            items.append((None, last))
    return items


class Km(unittest.TestCase):
    def test_equal_to_the_old_body_on_random_inputs(self):
        rng = random.Random(11)
        cases = [[], [(3, 3)], [(None, 3)], [(None, 5)] * 7, [(2, 2)] * 5, [(0, 0), (None, 0)]]
        for k in range(60):
            cases.append(_random_items(rng, rng.randint(1, 120), ties=k % 2 == 0))
        for items in cases:
            for cps in (A.CHECKPOINTS, (1, 6, 24, 72, 168, 720, 1440, 2160), (5000,), (0.25, 0.5)):
                want, got = km_ref(items, cps), A.km(items, cps)
                self.assertEqual(got, want, (items[:5], cps))   # same floats, same keys, same curve
                self.assertEqual(A.km(items, cps, entry=None), want)

    def test_steps_are_the_sweep_km_multiplies(self):
        items = [(2, 2), (2, 2), (None, 30), (50, 50), (None, 1)]
        self.assertEqual(A.km_steps(items), [(2, 2, 4), (50, 1, 1)])
        self.assertEqual(A.km_steps([]), [])
        self.assertEqual(A.km_steps([(None, 9)]), [])

    def test_fast_on_a_production_sized_group(self):
        rng = random.Random(3)
        items = _random_items(rng, 11_400, ties=False)
        entry = [0 if rng.random() < 0.3 else rng.uniform(0, 300) for _ in items]
        t0 = time.perf_counter()
        A.km(items, (1, 6, 24, 72, 168, 720, 1440, 2160))
        t1 = time.perf_counter()
        A.km(items, (1, 6, 24, 72, 168, 720, 1440, 2160), entry=entry)
        t2 = time.perf_counter()
        self.assertLess(t1 - t0, 0.5)
        self.assertLess(t2 - t1, 0.5)


class KmEntry(unittest.TestCase):
    def test_dead_before_entry_never_counts(self):
        # found at 10 h, already dead at 5 h: no death, no risk; the other two decide the curve
        items = [(5, 5), (20, 20), (None, 40)]
        res, curve = A.km(items, (6, 24, 72), entry=[10, 0, 0])
        self.assertEqual(curve, [(20, 0.5)])
        self.assertEqual(res[6]["survival"], 1.0)
        self.assertEqual(res[6]["at_risk"], 2)
        self.assertEqual(res[24]["survival"], 0.5)
        # an event exactly at the entry age is "at or before": dropped as well
        res2, curve2 = A.km([(10, 10), (None, 40)], (24,), entry=[10, 0])
        self.assertEqual(curve2, [])
        self.assertEqual(res2[24]["at_risk"], 1)

    def test_risk_set_is_entry_lt_t_le_exit(self):
        # three watched from the start, two found at 100 h (history): they join the risk set only after 100 h
        items = [(1, 1), (None, 200), (None, 200), (150, 150), (None, 300)]
        entry = [0, 0, 0, 100, 100]
        self.assertEqual(A.km_steps(items, entry), [(1, 1, 3), (150, 1, 4)])
        res, _curve = A.km(items, (24, 100, 168, 250), entry=entry)
        self.assertEqual(res[24]["at_risk"], 2)
        self.assertEqual(res[100]["at_risk"], 2)    # entry < t: an item found at exactly 100 h is not yet at risk at 100
        self.assertEqual(res[168]["at_risk"], 3)
        self.assertEqual(res[250]["at_risk"], 1)
        self.assertAlmostEqual(res[168]["survival"], round((2 / 3) * (3 / 4), 4))
        # without entry the two late finds would count as watched from minute 0 (the inflated number)
        self.assertGreater(A.km(items, (168,))[0][168]["survival"], res[168]["survival"])

    def test_min_risk_is_the_smallest_risk_set_since_the_previous_checkpoint(self):
        items = [(2, 2)] * 3 + [(None, 10)] + [(30, 30)] + [(None, 60)] * 5
        entry = [0] * 4 + [20] * 6
        res, _ = A.km(items, (6, 24, 72), entry=entry)
        self.assertEqual(res[6]["min_risk"], 1)      # at 6 h only the one censored at 10 h is still watched
        self.assertEqual(res[24]["min_risk"], 6)     # nothing dies in (6, 24]; six are at risk at 24 h
        self.assertEqual(res[72]["min_risk"], 0)     # nobody is watched to 72 h
        self.assertNotIn("min_risk", A.km(items, (6,))[0][6])

    def test_equal_to_the_definition_on_random_inputs(self):
        rng = random.Random(5)
        for k in range(80):
            items = _random_items(rng, rng.randint(1, 90), ties=k % 2 == 0)
            entry = [rng.choice((0, 0, 0.5, 2, 24, 168, 200)) for _ in items]
            cps = (1, 6, 24, 72, 168, 720)
            want = km_entry_ref(items, entry, cps)
            got = A.km(items, cps, entry=entry)
            self.assertEqual(got[1], want[1])
            self.assertEqual(got[0], want[0])

    def test_none_entry_reads_as_zero(self):
        items = [(3, 3), (None, 9)]
        self.assertEqual(A.km(items, (6,), entry=[None, None])[1], A.km(items, (6,), entry=[0, 0])[1])


class Band(unittest.TestCase):
    def test_single_step_by_hand(self):
        # 10 at risk, 2 die: S = 0.8; Greenwood sum 2 / (10 * 8) = 0.025; se on the log(-log) scale = sqrt(0.025) /
        # |ln 0.8| = 0.70857; k = exp(1.96 * se) = 4.0100; lo = 0.8 ** k = 0.4087, hi = 0.8 ** (1 / k) = 0.9459
        steps = A.km_steps([(1, 1)] * 2 + [(None, 5)] * 8)
        lo, hi = A.km_band(steps, (1,))[1]
        self.assertAlmostEqual(lo, 0.4087, places=3)
        self.assertAlmostEqual(hi, 0.9459, places=3)

    def test_lo_le_s_le_hi_and_none_at_zero_or_one(self):
        rng = random.Random(9)
        for _ in range(40):
            items = _random_items(rng, rng.randint(5, 200), ties=False)
            entry = [0 if rng.random() < 0.5 else rng.uniform(0, 100) for _ in items]
            cps = (1, 6, 24, 72, 168, 720)
            res, _ = A.km(items, cps, entry=entry)
            band = A.km_band(A.km_steps(items, entry), cps)
            for cp in cps:
                lo, hi = band[cp]
                s = res[cp]["survival"]
                if s in (0.0, 1.0) and lo is None:
                    self.assertIsNone(hi)
                    continue
                self.assertIsNotNone(lo, (cp, s))
                self.assertLessEqual(lo, s + 1e-4)
                self.assertGreaterEqual(hi, s - 1e-4)
                self.assertTrue(0 < lo <= hi < 1)
        self.assertEqual(A.km_band([], (24,)), {24: (None, None)})                     # nobody died: S = 1
        self.assertEqual(A.km_band(A.km_steps([(1, 1)]), (24,)), {24: (None, None)})   # everybody died: S = 0
        self.assertTrue(all(math.isfinite(x) for x in A.km_band(A.km_steps([(1, 1), (None, 2)]), (24,))[24]))


def paths_ref(con):
    """The body of analyze.paths as it was on 8 Dec 2026 (before hourly_points), kept as the reference."""
    pools = {r["pool"]: r for r in con.execute("SELECT * FROM pools")}
    out = {}
    for pool, row in pools.items():
        c = con.execute("SELECT ts, o, c, v FROM candles WHERE pool=? AND ts>0 ORDER BY ts", (pool,)).fetchall()
        pts = []
        if c:
            vols = []
            for x in c:
                vols.append((x["ts"], x["v"] or 0))
                v24 = sum(v for t, v in vols if t > x["ts"] - 86400)
                age = (x["ts"] + 3600 - row["created_ts"]) / 3600
                pts.append((age, x["c"], v24))
            p0 = row["price0"] or c[0]["o"]
        else:
            p0 = row["price0"]
            f0 = row["fdv0"] or (p0 or 0) * 1e9
            for x in con.execute("SELECT age_h, price, vol_h24, fdv FROM obs WHERE pool=? ORDER BY ts", (pool,)):
                if x["age_h"] is not None:
                    pts.append((x["age_h"], A.obs_price(x["price"], x["fdv"], p0, f0), x["vol_h24"]))
        fdv0 = row["fdv0"] or (p0 or 0) * 1e9
        if p0 and pts and A.is_grad(fdv0):
            out[pool] = (dict(row), p0, pts)
    keep = {r["pool"] for r, _p0, _pts in A.first_per_token(list(out.values()), key=lambda v: v[0])}
    return {k: v for k, v in out.items() if k in keep}


class SilentPools(Db):
    """R1: a finalized pool is read on an hourly grid, so an hour without a trade is zero volume (behind SILENT_ZERO)."""

    def setUp(self):
        super().setUp()
        self.cr = T0 + 600                                     # created 00:10
        self.pool("SIL", self.cr)
        self.candles("SIL", self.cr, range(0, 31))             # trades every hour to hour 30, then nothing
        self.pool("NOMARK", self.cr)
        self.candles("NOMARK", self.cr, range(0, 31), marker=False)
        self.pool("FULL", self.cr)
        self.candles("FULL", self.cr, range(0, 170))
        self.pool("EMPTY", self.cr, p0=None)                   # the week was read and held no candle
        self.con.execute("INSERT INTO candles VALUES ('EMPTY', -1, 0, 0, 0, 0, 0)")
        self.con.commit()

    def test_the_switch_is_off_until_the_shift_is_told(self):
        self.assertIs(A.SILENT_ZERO, False)

    def test_silent_from_hour_30_dies_24_hours_later_by_volume(self):
        on = A.paths(self.con, silent_zero=True)
        ev, last, _peak = A.fate(P0, on["SIL"][2])
        last_candle_age = (30 * H + H - 600) / H               # the end of the hour-30 candle
        self.assertAlmostEqual(ev, last_candle_age + 24)       # the first hour whose trailing 24 h hold no trade
        self.assertAlmostEqual(last, ev)
        off = A.paths(self.con, silent_zero=False)
        self.assertEqual(A.fate(P0, off["SIL"][2])[:2], (None, last_candle_age))   # today: alive to its last candle

    def test_grid_points_are_zero_volume_with_the_close_carried_forward(self):
        c = self.con.execute("SELECT ts, o, c, v FROM candles WHERE pool='SIL' AND ts>0 ORDER BY ts").fetchall()
        pts = A.hourly_points(c, self.cr, P0, True, True)
        self.assertEqual(len(pts), 169)                         # hours 0..168: the pool turns 168 h old in hour 168
        self.assertEqual(pts[:31], A.hourly_points(c, self.cr, P0, True, False))
        self.assertEqual(pts[31][1], P0)                        # no candle: the last close
        self.assertEqual(pts[31][2], 23 * 5000.0)               # the trailing window lost one traded hour
        self.assertEqual(pts[54][2], 0)
        self.assertAlmostEqual(pts[-1][0], 169 - 600 / H)
        self.assertLess(pts[-1][0] - 1, A.GRID_H)               # never an hour that starts after the pool was 168 h

    def test_without_marker_or_without_the_switch_the_points_are_exactly_the_candles(self):
        ref = paths_ref(self.con)
        self.assertEqual(A.paths(self.con), ref)                # the constant is off
        self.assertEqual(A.paths(self.con, silent_zero=False), ref)
        on = A.paths(self.con, silent_zero=True)
        self.assertEqual(on["NOMARK"], ref["NOMARK"])           # no marker: the week may not be read yet
        self.assertEqual(on["FULL"], ref["FULL"])               # a candle every hour: the grid adds nothing
        self.assertNotEqual(on["SIL"], ref["SIL"])

    def test_a_finalized_pool_without_a_candle_stays_out(self):
        for sz in (False, True):
            self.assertNotIn("EMPTY", A.paths(self.con, silent_zero=sz))

    def test_a_gap_inside_the_path_counts_as_silence(self):
        self.pool("GAP", self.cr)
        self.candles("GAP", self.cr, list(range(0, 26)) + list(range(60, 170)))
        self.con.commit()
        on = A.paths(self.con, silent_zero=True)["GAP"][2]
        self.assertAlmostEqual(A.fate(P0, on)[0], (25 * H + H - 600) / H + 24)
        self.assertIsNone(A.fate(P0, A.paths(self.con, silent_zero=False)["GAP"][2])[0])

    def test_the_grid_never_ends_before_the_last_candle(self):
        c = [(T0 + h * H, P0, P0, 5000.0) for h in (0, 1, 180)]
        pts = A.hourly_points(c, self.cr, P0, True, True)
        self.assertEqual(len(pts), 181)
        self.assertAlmostEqual(pts[-1][0], 181 - 600 / H)
        self.assertEqual(pts[-1][2], 5000.0)


if __name__ == "__main__":
    unittest.main()
