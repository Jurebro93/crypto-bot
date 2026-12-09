"""Graduation Survival 2, the analysis (longtail/analyze.py and longtail/lt2.py), offline.

One rule in one place: the fast Kaplan-Meier equals the old one float for float, delayed entry counts a graduation
only from the age at which it was first seen, silent pools die on an hourly grid (R1, behind SILENT_ZERO), day candles
carry the fate to 90 days with the gap rule (R2), the rug / creator / seller joins (R3), the data block every page
reads (compute) and the read-only counts command. No network, no key; every database is a temporary file."""
import calendar
import json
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

from unittest import mock  # noqa: E402

from longtail import analyze as A  # noqa: E402
from longtail import lt2, pumpcurve, store  # noqa: E402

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


# ---------- lt2.fates ------------------------------------------------------------------------------------------------

def _q(con, sql, *a):
    try:
        return con.execute(sql, a).fetchall()
    except sqlite3.Error:
        return []


def _launchpad_ref(r):
    lp = r["launchpad"] if "launchpad" in r.keys() else None
    if lp:
        return lp
    L = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk"), "bags": ("meteora-damm-v2", "BAGS")}
    for name, (dex, suffix) in L.items():
        if r["dex"] == dex and (r["token"] or "").endswith(suffix):
            return name
    return None


def _stream_ref(con, sql):
    cur, rows = None, []
    try:
        it = con.execute(sql)
    except sqlite3.Error:
        return
    for r in it:
        if r[0] != cur:
            if cur is not None:
                yield cur, rows
            cur, rows = r[0], []
        rows.append(r)
    if cur is not None:
        yield cur, rows


def pool_fates_ref(con):
    """The body of ui.longtailpub.pool_fates as it was on 8 Dec 2026 (with its helpers), frozen here: the page will
    call lt2.fates, so comparing with the page's own function would compare lt2 with itself."""
    pools = {}
    for r in _q(con, "SELECT * FROM pools"):
        pools[r["pool"]] = r
    if not pools:
        return []
    fates = {}
    for pool, c in _stream_ref(con, "SELECT pool, ts, o, c, v FROM candles WHERE ts>0 ORDER BY pool, ts"):
        row = pools.get(pool)
        if row is None or not row["created_ts"]:
            continue
        pts, win, s = [], [], 0.0
        for x in c:
            win.append((x[1], x[4] or 0))
            s += x[4] or 0
            while win and win[0][0] <= x[1] - 86400:
                s -= win.pop(0)[1]
            pts.append(((x[1] + 3600 - row["created_ts"]) / 3600, x[3], s))
        p0 = row["price0"] or c[0][2]
        fates[pool] = (p0, pts, c[-1][3], c[-1][1])
    last_obs = {}
    for pool, o in _stream_ref(con, "SELECT pool, ts, age_h, price, vol_h24, fdv FROM obs ORDER BY pool, ts"):
        row = pools.get(pool)
        if row is None:
            continue
        last_obs[pool] = (o[-1][5], o[-1][1])
        if pool not in fates:
            p0 = row["price0"]
            f0 = row["fdv0"] or (p0 or 0) * 1e9
            pts = [(x[2], A.obs_price(x[3], x[5], p0, f0), x[4]) for x in o if x[2] is not None]
            fates[pool] = (p0, pts, None, None)
    out = []
    for pool, (p0, pts, last_c, last_c_ts) in fates.items():
        row = pools[pool]
        fdv0 = row["fdv0"] or (p0 or 0) * 1e9
        if not (p0 and pts and A.is_grad(fdv0)):
            continue
        ev, last, peak = A.fate(p0, pts)
        fnow, fts = last_obs.get(pool, (None, None))
        if last_c_ts and (not fts or last_c_ts + 3600 > fts):
            fnow, fts = (last_c or 0) * 1e9, last_c_ts + 3600
        out.append({"pool": pool, "launchpad": _launchpad_ref(row), "name": row["name"], "token": row["token"],
                    "created_ts": row["created_ts"], "event": ev, "last": last, "peak_x": round(peak, 2),
                    "fdv0": row["fdv0"], "fdv_now": fnow, "last_ts": fts})
    return A.first_per_token(out)


def _strip(rows):
    return [{k: v for k, v in r.items() if k not in lt2.EXTRA_KEYS} for r in rows]


def _by_pool(rows):
    return {r["pool"]: r for r in rows}


def _wallet(seed, pda=False):
    """A made-up address (not a real account): an ordinary key on the curve, or a program-derived address."""
    if pda:
        return pumpcurve.find_pda([b"lt2-test", str(seed).encode()], pumpcurve.PUMP_PROGRAM)[0]
    rng = random.Random(f"w{seed}")
    while True:
        raw = bytes(rng.randrange(256) for _ in range(32))
        if pumpcurve.on_curve(raw):
            return pumpcurve.b58encode(raw)


class OldRows(Db):
    """With none of the new tables and the switch off, the rows are exactly the rows of 8 Dec."""

    def _odd_pools(self):
        cr = T0 + 600
        self.pool("A1", cr, token="TokOne")                          # two pools of one token: the earlier one counts
        self.candles("A1", cr, range(0, 170))
        self.pool("A2", cr + 5 * H, token="TokOne")
        self.candles("A2", cr + 5 * H, range(5, 100))
        self.pool("TIE1", cr, token="TokTie")                         # created in the same second
        self.obs("TIE1", cr, (0.1, 1, 2))
        self.pool("TIE0", cr, token="TokTie")
        self.candles("TIE0", cr, range(0, 60))
        self.pool("BIG", cr, p0=9e-4)                                 # 900k $ at its start: not a graduation
        self.candles("BIG", cr, range(0, 50))
        self.pool("DUST", cr, p0=1e-6)
        self.obs("DUST", cr, (0.1, 1))
        self.pool("HIST", cr, seen=cr + 300 * H, p0=None, fdv0=None)  # history row: price from its first candle
        self.candles("HIST", cr, range(0, 170), vol=lambda h: 5000 if h < 40 else 1)
        self.pool("LIVE", cr + 200 * H)
        self.obs("LIVE", cr + 200 * H, (0.1, 0.5, 1, 2, 30), price=lambda a: 1.5 if a < 2 else 0.05)
        self.pool("GONE", cr)                                         # the week was read and held no candle
        self.con.execute("INSERT INTO candles VALUES ('GONE', -1, 0, 0, 0, 0, 0)")
        self.obs("GONE", cr, (0.1, 1, 5, 30), vol24=100)
        self.pool("NOPATH", cr)
        self.con.execute("INSERT INTO pools (pool, name, dex, created_ts, price0, fdv0) VALUES "
                         "('NOTOKEN', 'x', 'pumpswap', ?, ?, ?)", (cr, P0, P0 * 1e9))
        self.obs("NOTOKEN", cr, (0.2, 3))
        self.con.commit()

    def test_equal_to_the_frozen_page_function(self):
        self._odd_pools()
        want = pool_fates_ref(self.con)
        self.assertEqual({r["pool"] for r in want}, {"A1", "TIE0", "HIST", "LIVE", "GONE", "NOTOKEN"})
        self.assertEqual(_strip(lt2.fates(self.con, silent_zero=False)), want)
        self.assertEqual(_strip(lt2.fates(self.con)), want)           # the constant is off
        for r in lt2.fates(self.con):
            self.assertEqual((r["rug"], r["cause"], r["creator"], r["prior"], r["chain"], r["ours"], r["long"]),
                             (None, None, None, None, False, True, False), r["pool"])
            self.assertEqual(r["known_h"], r["event"] if r["event"] is not None else r["last"])

    def test_equal_on_the_page_fixture_and_one_rule_with_analyze(self):
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        from test_longtailui_offline import build_db
        self.con.close()
        build_db(self.path)
        self.con = sqlite3.connect(self.path)
        self.con.row_factory = sqlite3.Row
        want = pool_fates_ref(self.con)
        self.assertGreater(len(want), 200)
        got = lt2.fates(self.con)
        self.assertEqual(_strip(got), want)
        self.assertEqual(A.paths(self.con), paths_ref(self.con))
        for sz in (False, True):                                       # analyze.paths, fates and fate_one agree
            rows = _by_pool(lt2.fates(self.con, silent_zero=sz))
            paths = A.paths(self.con, silent_zero=sz)
            self.assertEqual(set(rows), set(paths))
            for pool, (_row, p0, pts) in paths.items():
                ev, last, peak = A.fate(p0, pts)
                self.assertEqual((rows[pool]["event"], rows[pool]["last"], rows[pool]["peak_x"]),
                                 (ev, last, round(peak, 2)), pool)
            for pool in list(rows)[:40]:
                self.assertEqual(lt2.fate_one(self.con, pool, silent_zero=sz), rows[pool])

    def test_a_plain_connection_without_row_names_works(self):
        self._odd_pools()
        plain = sqlite3.connect(self.path)
        try:
            self.assertEqual(lt2.fates(plain), lt2.fates(self.con))
        finally:
            plain.close()

    def test_empty_database(self):
        self.assertEqual(lt2.fates(self.con), [])
        self.assertIsNone(lt2.fate_one(self.con, "nope"))

    def test_silent_zero_changes_only_finalized_pools(self):
        self._odd_pools()
        off, on = _by_pool(lt2.fates(self.con, silent_zero=False)), _by_pool(lt2.fates(self.con, silent_zero=True))
        self.assertEqual(set(off), set(on))
        self.assertEqual(off["LIVE"], on["LIVE"])
        self.assertEqual(off["GONE"], on["GONE"])                      # marker without a candle: its readings, as before
        self.assertEqual(off["HIST"]["event"], on["HIST"]["event"])    # it has a candle every hour


class Week(Db):
    """A pool with a full first week of hourly candles, created at 00:10 on day 0 (T0)."""
    lt2_tables = True

    def week(self, pool, created=T0 + 600, hours=range(0, 170), **kw):
        self.pool(pool, created, **{k: v for k, v in kw.items() if k in ("seen", "token", "p0", "lp", "name")})
        self.candles(pool, created, hours, **{k: v for k, v in kw.items() if k in ("close", "vol", "marker")})

    def daily(self, pool, days, close=1.0, vol=5000.0, base=T0):
        for k in days:
            c = (close(k) if callable(close) else close) * P0
            v = vol(k) if callable(vol) else vol
            self.con.execute("INSERT INTO daily VALUES (?,?,?,?,?,?,?)", (pool, base + k * DAY, c, c, c, c, v))

    def life(self, pool, status="ok", read_day=40.0):
        self.con.execute("INSERT INTO life VALUES (?,?,?,?,?,?,?,?)",
                         (pool, int(T0 + read_day * DAY), None, None, 0, 1, status, None))

    def row(self, pool, **kw):
        return _by_pool(lt2.fates(self.con, **kw)).get(pool)

    def crash(self, pool, crash, crash_min=None, pre_x=None, n_min=300, sens="70/5:1,90/5:0,80/3:1,80/10:1"):
        self.con.execute("INSERT INTO crash VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (pool, T0 + 9 * DAY, "reread", n_min, crash, crash_min, pre_x, 0.02, 0.2, 3.0, sens))

    def creator(self, pool, who, src="curve", pda=0):
        tok = self.con.execute("SELECT token FROM pools WHERE pool=?", (pool,)).fetchone()[0]
        self.con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (tok, src, who, pda, T0 + 9 * DAY))


HOURLY_END = (169 * H + H - 600) / H        # the age at the end of the hour-169 candle: 169.83 h
def day_end(k):                              # noqa: E302  the age at the end of UTC day k for a pool created at T0 + 600
    return ((k + 1) * DAY - 600) / H


class AfterTheFirstWeek(Week):
    """R2: day candles carry the fate past the hourly path, with the gap rule."""

    def test_no_day_candles_is_censored_at_the_hourly_end_as_before(self):
        self.week("P")
        r = self.row("P")
        self.assertEqual((r["event"], r["last"], r["long"], r["known_h"]), (None, HOURLY_END, False, HOURLY_END))
        self.assertEqual(_strip([r]), pool_fates_ref(self.con))

    def test_a_dead_day_close_on_day_20_is_the_death_at_that_days_end(self):
        self.week("P")
        self.daily("P", range(0, 31), close=lambda k: 0.05 if k == 20 else 1.0)
        self.life("P")
        r = self.row("P")
        self.assertEqual(r["event"], day_end(20))
        self.assertEqual((r["last"], r["known_h"], r["long"]), (day_end(20), day_end(20), True))

    def test_a_missing_day_inside_the_series_is_a_day_without_volume(self):
        self.week("P")
        self.daily("P", [k for k in range(0, 31) if k != 12])
        self.life("P")
        self.assertEqual(self.row("P")["event"], day_end(12))

    def test_a_low_volume_day_is_the_death(self):
        self.week("P")
        self.daily("P", range(0, 31), vol=lambda k: 499.0 if k == 9 else 5000.0)
        self.life("P")
        self.assertEqual(self.row("P")["event"], day_end(9))

    def test_the_first_day_point_is_the_first_complete_day_after_the_hourly_path(self):
        # the hourly path ends on day 7 at 02:00; day 7 itself is only partly after it and is not a point
        self.week("P")
        self.daily("P", range(0, 41), vol=lambda k: 0.0 if k == 7 else 5000.0)
        self.life("P")
        self.assertIsNone(self.row("P")["event"])
        self.con.execute("UPDATE daily SET v = 0 WHERE pool = 'P' AND ts = ?", (T0 + 8 * DAY,))
        self.assertEqual(self.row("P")["event"], day_end(8))

    def test_censored_at_the_last_complete_day_before_the_read(self):
        self.week("P")
        self.daily("P", range(0, 16))
        self.life("P", read_day=15.2)                                  # read on day 15 at 04:48: day 14 is complete
        r = self.row("P")
        self.assertEqual((r["event"], r["last"], r["long"]), (None, day_end(14), True))

    def test_gap_rule_empty_partial_error_or_a_late_first_candle_censor_at_the_hourly_end(self):
        for i, status in enumerate(("empty", "partial", "error")):
            self.week(f"S{i}")
            self.daily(f"S{i}", range(0, 12))                          # would read as dead on day 12
            self.life(f"S{i}", status=status)
        self.week("LATE")
        self.daily("LATE", range(9, 31))                               # the series starts after the hourly path
        self.life("LATE")
        self.week("NOLIFE")
        self.daily("NOLIFE", range(0, 12))
        self.week("OKNOROWS")
        self.life("OKNOROWS")
        rows = _by_pool(lt2.fates(self.con))
        for pool in ("S0", "S1", "S2", "LATE", "NOLIFE", "OKNOROWS"):
            self.assertEqual((rows[pool]["event"], rows[pool]["last"], rows[pool]["long"]),
                             (None, HOURLY_END, False), pool)
        self.assertEqual([rows[p]["life"] for p in ("S0", "S1", "S2", "NOLIFE")], ["empty", "partial", "error", None])

    def test_the_series_may_start_on_the_day_of_the_last_hourly_candle(self):
        self.week("P")
        self.daily("P", range(7, 12))                                  # the last hourly candle is on day 7
        self.life("P")
        self.assertEqual(self.row("P")["event"], day_end(12))

    def test_followed_to_ninety_days_and_no_further(self):
        self.week("P")
        self.daily("P", range(0, 130))
        self.life("P", read_day=125)
        r = self.row("P")
        self.assertIsNone(r["event"])
        self.assertEqual(r["last"], day_end(90))                       # the first day end at or past 2160 h
        self.assertGreaterEqual(r["last"], lt2.LONG_H)

    def test_dead_in_the_hourly_path_stays_dead_there(self):
        self.week("P", close=lambda h: 1.0 if h < 50 else 0.05)
        self.daily("P", range(0, 31))
        self.life("P")
        r = self.row("P")
        self.assertEqual((r["event"], r["long"], r["alive_h"]), ((50 * H + H - 600) / H, False, False))

    def test_peak_fdv_uses_day_closes_up_to_the_death_and_peak_x_stays_the_week(self):
        self.week("P", close=lambda h: 2.0 if h == 10 else 1.0)
        self.daily("P", range(0, 31), close=lambda k: 6.0 if k == 15 else (0.05 if k == 20 else (9.0 if k == 25 else 1.0)))
        self.life("P")
        r = self.row("P")
        self.assertEqual(r["peak_x"], 2.0)
        self.assertAlmostEqual(r["peak_fdv"], 6.0 * P0 * 1e9)

    def test_fate_one_equals_the_fates_row(self):
        self.week("P")
        self.daily("P", range(0, 31), close=lambda k: 0.05 if k == 20 else 1.0)
        self.life("P")
        self.week("Q")
        self.week("X", hours=range(0, 31))
        self.con.commit()
        for sz in (False, True):
            rows = _by_pool(lt2.fates(self.con, silent_zero=sz))
            for pool in ("P", "Q", "X"):
                self.assertEqual(lt2.fate_one(self.con, pool, silent_zero=sz), rows[pool], (pool, sz))
        # with day candles a silent pool is caught at day resolution even while the hourly switch is off
        self.life("X")
        self.daily("X", range(0, 2))
        self.assertEqual(self.row("X", silent_zero=False)["event"], day_end(2))
        self.assertAlmostEqual(self.row("X", silent_zero=True)["event"], (30 * H + H - 600) / H + 24)


class Joins(Week):
    """R3 and the facts joined to a fate: entry, the on-chain sample, the rug read, the creator."""

    def test_cause_rug_wins_slow_needs_a_read_and_no_read_is_no_cause(self):
        dying = dict(close=lambda h: 1.0 if h < 3 else 0.05)
        self.week("RUG", **dying)
        self.crash("RUG", 1, crash_min=14.0, pre_x=1.6)
        self.week("SLOW", **dying)
        self.crash("SLOW", 0)
        self.week("UNREAD", **dying)
        self.week("TOOOLD", **dying)
        self.crash("TOOOLD", 0, n_min=0)                               # no minute candles could be read
        self.week("ALIVE")
        self.crash("ALIVE", 0)
        self.week("RUGALIVE")                                          # crashed from its high, still trades
        self.crash("RUGALIVE", 1, crash_min=40.0, pre_x=5.0)
        rows = _by_pool(lt2.fates(self.con))
        self.assertEqual([(rows[p]["rug"], rows[p]["cause"]) for p in ("RUG", "SLOW", "UNREAD", "TOOOLD", "ALIVE",
                                                                       "RUGALIVE")],
                         [(True, "rug"), (False, "slow"), (None, None), (None, None), (False, None), (True, "rug")])
        self.assertEqual(rows["RUG"]["crash_min"], 14.0)
        self.assertAlmostEqual(rows["RUG"]["pre_fdv"], 1.6 * P0 * 1e9)
        self.assertEqual((rows["SLOW"]["crash_min"], rows["SLOW"]["pre_fdv"]), (None, None))

    def test_entry_live_history_and_the_on_chain_sample(self):
        cr = T0 + 600
        self.week("LIVE", seen=cr + 120)
        self.week("HISTORY", seen=cr + 200 * H)
        self.week("CHAINOURS", seen=cr + 300 * H)
        self.week("CHAINONLY", seen=cr + 400 * H)
        self.week("EARLY", seen=cr - 50)                               # a clock difference never gives a negative age
        self.con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, price0, fdv0, launchpad) VALUES "
                         "('NOSEEN', 'MintNOSEENpump', 'n', 'pumpswap', ?, ?, ?, 'pump.fun')", (cr, P0, P0 * 1e9))
        self.candles("NOSEEN", cr, range(0, 170))
        for pool, ours in (("CHAINOURS", 1), ("CHAINONLY", 0)):
            self.con.execute("INSERT INTO chain_cohort VALUES (?,?,?,?,?,?,?)",
                             (pool, "Mint" + pool + "pump", "2025-12-01", "sig", cr, ours, T0 + 20 * DAY))
        rows = _by_pool(lt2.fates(self.con))
        self.assertAlmostEqual(rows["LIVE"]["entry_h"], 120 / H)
        self.assertEqual(rows["HISTORY"]["entry_h"], 200.0)
        self.assertEqual([(rows[p]["entry_h"], rows[p]["chain"], rows[p]["ours"]) for p in ("CHAINOURS", "CHAINONLY")],
                         [(0.0, True, True), (0.0, True, False)])
        self.assertEqual((rows["EARLY"]["entry_h"], rows["NOSEEN"]["entry_h"]), (0.0, 0.0))
        self.assertEqual((rows["LIVE"]["chain"], rows["LIVE"]["ours"]), (False, True))

    def test_creator_gt_before_curve_and_a_program_address_is_unknown(self):
        a, b, pda = _wallet(1), _wallet(2), _wallet(3, pda=True)
        for pool in ("BOTH", "CURVE", "PDA", "GTEMPTY", "GTPDA", "NONE"):
            self.week(pool)
        self.creator("BOTH", a, "gt")
        self.creator("BOTH", b, "curve")
        self.creator("CURVE", b, "curve")
        self.creator("PDA", pda, "curve", pda=1)
        self.creator("GTEMPTY", "", "gt")
        self.creator("GTEMPTY", b, "curve")
        self.creator("GTPDA", pda, "gt", pda=1)
        rows = _by_pool(lt2.fates(self.con))
        self.assertEqual([(rows[p]["creator"], rows[p]["creator_src"]) for p in ("BOTH", "CURVE", "PDA", "GTEMPTY",
                                                                                 "GTPDA", "NONE")],
                         [(a, "gt"), (b, "curve"), (None, None), (b, "curve"), (None, None), (None, None)])
        self.assertEqual([rows[p]["prior"] for p in ("PDA", "NONE")], [None, None])

    def test_prior_counts_only_graduations_created_before(self):
        w, other = _wallet(7), _wallet(8)
        for i, day in enumerate((0, 3, 3, 9)):                         # two created in the same second
            self.week(f"C{i}", created=T0 + 600 + day * DAY)
            self.creator(f"C{i}", w)
        self.week("OTHER", created=T0 + 600 + DAY)
        self.creator("OTHER", other)
        self.pool("NOTGRAD", T0 + 600, p0=9e-4)                        # the same creator, but not in the sample
        self.candles("NOTGRAD", T0 + 600, range(0, 20), p0=9e-4)
        self.creator("NOTGRAD", w)
        rows = _by_pool(lt2.fates(self.con))
        self.assertEqual([rows[f"C{i}"]["prior"] for i in range(4)], [0, 1, 1, 3])
        self.assertEqual(rows["OTHER"]["prior"], 0)
        for pool in ("C0", "C1", "C2", "C3", "OTHER"):
            self.assertEqual(lt2.fate_one(self.con, pool), rows[pool], pool)
        self.assertIsNone(lt2.fate_one(self.con, "NOTGRAD"))
        # a graduation that comes later changes nothing about the earlier ones (no look-ahead)
        before = {p: rows[p]["prior"] for p in ("C0", "C1", "C2", "C3")}
        self.week("C9", created=T0 + 600 + 30 * DAY)
        self.creator("C9", w)
        after = _by_pool(lt2.fates(self.con))
        self.assertEqual({p: after[p]["prior"] for p in before}, before)
        self.assertEqual(after["C9"]["prior"], 4)

    def test_fate_one_equals_fates_with_every_join(self):
        w = _wallet(4)
        dying = dict(close=lambda h: 1.0 if h < 3 else 0.05)
        self.week("R1", **dying)
        self.crash("R1", 1, crash_min=9.0, pre_x=2.0)
        self.creator("R1", w, "gt")
        self.week("R2", created=T0 + 600 + DAY, seen=T0 + 600 + 9 * DAY)
        self.crash("R2", 0)
        self.creator("R2", w)
        self.daily("R2", range(1, 31), base=T0)
        self.life("R2")
        self.con.execute("INSERT INTO chain_cohort VALUES ('R2', 'MintR2pump', '2025-12-02', 's', ?, 1, ?)",
                         (T0 + DAY, T0 + 20 * DAY))
        self.week("TWIN", created=T0 + 600 + 2 * DAY, token="MintR1pump")   # a later pool of R1's token
        rows = _by_pool(lt2.fates(self.con))
        self.assertEqual(set(rows), {"R1", "R2"})
        self.assertTrue(rows["R2"]["long"])
        for pool in ("R1", "R2", "TWIN", "MISSING"):
            self.assertEqual(lt2.fate_one(self.con, pool), rows.get(pool), pool)


class CreatorHistory(Week):
    def setUp(self):
        super().setUp()
        self.w = _wallet(21)
        self.now = T0 + 60 * DAY
        dying = dict(close=lambda h: 1.0 if h < 3 else 0.05)
        # eight graduations of one wallet over two months: six die in their first hours, two live
        self.days = (0, 2, 4, 6, 8, 33, 35, 37)
        for i, day in enumerate(self.days):
            self.week(f"G{i}", created=T0 + 600 + day * DAY, **({} if i in (3, 6) else dying))
            self.creator(f"G{i}", self.w)
            if i < 5:
                self.crash(f"G{i}", 1 if i < 2 else 0, crash_min=7.0, pre_x=1.5)
        self.con.commit()

    def hist(self, **kw):
        return lt2.creator_history(self.con, self.w, now=self.now, **kw)

    def test_counts_dates_and_newest_items(self):
        h = self.hist()
        self.assertEqual((h["n"], h["old_24h"], h["died_24h"], h["old_7d"], h["alive_7d"]), (8, 8, 6, 8, 2))
        self.assertEqual((h["rugs"], h["rugs_known"]), (2, 5))
        self.assertEqual((h["first_ts"], h["last_ts"]), (T0 + 600, T0 + 600 + 37 * DAY))
        self.assertEqual([i["pool"] for i in h["items"]], ["G7", "G6", "G5", "G4", "G3"])
        self.assertEqual([i["fate"] for i in h["items"]], ["slow", "alive", "slow", "slow", "alive"])
        self.assertEqual(self.hist(limit=8)["items"][-1]["fate"], "rug")
        self.assertEqual(set(h["items"][0]), {"pool", "name", "created_ts", "fate"})
        self.assertIsNone(h["expected_died_24h"])                      # no month rates given
        self.assertFalse(h["stands_out"])

    def test_only_earlier_graduations_and_never_the_pool_itself(self):
        cut = T0 + 600 + 8 * DAY                                        # checking G4: what was launched before it
        h = self.hist(before_ts=cut, exclude_pool="G4")
        self.assertEqual((h["n"], h["died_24h"], h["alive_7d"]), (4, 3, 1))
        self.assertEqual([i["pool"] for i in h["items"]], ["G3", "G2", "G1", "G0"])
        self.assertEqual(self.hist(exclude_pool="G7")["n"], 7)
        self.assertEqual(self.hist(before_ts=T0)["n"], 0)

    def test_expected_from_the_month_rates_and_stands_out(self):
        rates = {"2025-12": 0.5, "2026-01": 0.25}
        h = self.hist(month_rates=rates)
        self.assertEqual(h["expected_died_24h"], 5 * 0.5 + 3 * 0.25)   # five in December, three in January
        self.assertTrue(h["stands_out"])                                # 6 died where about 3.25 would be expected
        usual = self.hist(month_rates={"2025-12": 0.8, "2026-01": 0.7})
        self.assertEqual(usual["expected_died_24h"], 6.1)
        self.assertFalse(usual["stands_out"])                           # 6 against about 6: the usual rate
        self.assertIsNone(self.hist(month_rates={"2025-12": 0.5})["expected_died_24h"])   # a month without a rate
        self.assertFalse(self.hist(month_rates={"2025-12": 0.5})["stands_out"])
        few = self.hist(before_ts=T0 + 600 + 3 * DAY, month_rates={"2025-12": 0.01})
        self.assertEqual((few["n"], few["stands_out"]), (2, False))    # two graduations never stand out

    def test_young_graduations_are_not_counted_as_a_first_day_or_week(self):
        h = lt2.creator_history(self.con, self.w, now=T0 + 600 + 37 * DAY + 5 * H)
        self.assertEqual((h["n"], h["old_24h"], h["old_7d"]), (8, 7, 5))
        self.assertEqual(h["items"][0]["fate"], "slow")                # G7 died in its first hours
        h6 = lt2.creator_history(self.con, self.w, now=T0 + 600 + 35 * DAY + 30 * H, before_ts=T0 + 36 * DAY)
        self.assertEqual(h6["items"][0], {"pool": "G6", "name": "G6 / SOL", "created_ts": T0 + 600 + 35 * DAY,
                                          "fate": "young"})

    def test_unknown_wallet_and_month_rates_reader(self):
        h = lt2.creator_history(self.con, _wallet(99), now=self.now)
        self.assertEqual((h["n"], h["items"], h["stands_out"], h["first_ts"]), (0, [], False, None))
        self.assertEqual(lt2.creator_history(self.con, None)["n"], 0)
        block = {"months": [{"key": "2026-10", "cp": {"24": 0.4}, "ripe": {"24": True}},
                            {"key": "2026-11", "cp": {"24": 0.3}, "ripe": {"24": False}},
                            {"key": "2026-12", "cp": {"24": None}, "ripe": {"24": True}}, {"key": "bad"}]}
        self.assertEqual(lt2.month_rates(block), {"2026-10": 0.6})
        self.assertEqual(lt2.month_rates(None), {})
        self.assertEqual(lt2.month_rates({}), {})

    def test_a_wallet_with_very_many_graduations_is_read_for_its_newest_only(self):
        with mock.patch.object(lt2, "HIST_MAX", 3):
            h = self.hist(month_rates={"2025-12": 0.1, "2026-01": 0.1})
        self.assertEqual((h["n"], h["old_24h"], h["first_ts"]), (8, 3, T0 + 600))
        self.assertFalse(h["stands_out"])


class Listable(Db):
    lt2_tables = True

    def kind(self, wallet, owner, executable=0):
        self.con.execute("INSERT INTO wallet_kind VALUES (?,?,?,?)", (wallet, owner, executable, T0))

    def test_only_an_ordinary_wallet_is_listable(self):
        plain, prog, gone, pda_gone, hidden, unread, token_acct = (_wallet(i) for i in range(31, 38))
        pda = _wallet(40, pda=True)
        self.kind(plain, lt2.SYSTEM_PROGRAM)
        self.kind(prog, lt2.SYSTEM_PROGRAM, executable=1)
        self.kind(gone, "")                                             # the account no longer exists: emptied wallet
        self.kind(pda, "")
        self.kind(pda_gone, None)
        self.kind(hidden, lt2.SYSTEM_PROGRAM)
        self.kind(token_acct, "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA")
        nofile = os.path.join(self.dir, "none.txt")
        with mock.patch.object(lt2, "NOT_SHOWN_FILE", nofile):
            self.assertEqual(lt2.not_shown(), set())                    # a missing file is an empty list
            self.assertTrue(lt2.listable(self.con, hidden))
        listed = os.path.join(self.dir, "not_shown.txt")
        with open(listed, "w") as f:
            f.write(f"# service wallets\n\n{hidden}   # a router\n")
        with mock.patch.object(lt2, "NOT_SHOWN_FILE", listed):
            self.assertEqual(lt2.not_shown(), {hidden})
            got = [lt2.listable(self.con, w) for w in (plain, prog, gone, pda, pda_gone, hidden, unread, token_acct)]
        self.assertEqual(got, [True, False, True, False, True, False, False, False])
        self.assertFalse(lt2.listable(self.con, "not an address"))
        self.assertFalse(lt2.listable(self.con, ""))

    def test_no_wallet_kind_table_means_nothing_is_listable(self):
        self.con.execute("DROP TABLE wallet_kind")                      # a temporary test database
        self.assertFalse(lt2.listable(self.con, _wallet(31)))

    def test_the_switch_is_on_unless_set_to_zero(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LONGTAIL_SHOW_WALLETS", None)
            self.assertTrue(lt2.show_wallets())
            os.environ["LONGTAIL_SHOW_WALLETS"] = "0"
            self.assertFalse(lt2.show_wallets())
            os.environ["LONGTAIL_SHOW_WALLETS"] = "1"
            self.assertTrue(lt2.show_wallets())


# ---------- a synthetic tracker with every table (counts, compute) -----------------------------------------------

NOW2 = T0 + 100 * DAY + 7 * H                # "now" of the big fixture
DEATH_SHAPE = ((1, 0.42), (6, 0.25), (24, 0.12), (72, 0.09), (168, 0.05))   # share dying in each window; rest alive


def _death(rng):
    u, a = rng.random(), 0.0
    for b, share in DEATH_SHAPE:
        if u < share:
            return a + (b - a) * rng.uniform(0.05, 0.95)
        u -= share
        a = b
    return None


def build_lt2(con, now=NOW2, seed=1, life_ok=1.0, live_days=12, per_day=26, hist_per_day=6, hist_days=97,
              long_mean=500.0):
    """A synthetic tracker database with every LT2 table (made-up pools and wallets, no real account):
    a live cohort seen from its first minutes (the last `live_days` days), history rows found 8 to 100 days after they
    graduated (mostly survivors, with day candles), two complete on-chain days, crash reads, creators (a few wallets
    come back), wallet kinds, sellers, capture reads and migration counts. Deterministic for a seed."""
    rng = random.Random(seed)
    con.executescript(LT2_DDL)
    repeat = [_wallet(f"rep{i}") for i in range(10)]
    seq = [0]

    def add(prefix, created, seen, death, lp="pump.fun", daily_death=None, life=None, chain=None):
        seq[0] += 1
        pool = f"{prefix}{seq[0]:04d}"
        dex, suf = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk"),
                    "bags": ("meteora-damm-v2", "BAGS")}[lp]
        tok = f"Mint{pool}{suf}"
        p0 = rng.choice((3e-5, 4.5e-5, 7e-5, 1.3e-4))
        peak_x = rng.choice((1.0, 1.2, 1.5, 2.5, 6.0))
        con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, launchpad) "
                    "VALUES (?,?,?,?,?,?,?,?,?)", (pool, tok, f"{pool} / SOL", dex, created, seen, p0, p0 * 1e9, lp))
        age = (now - created) / H

        def px(a):
            if death is not None and a >= death:
                return 0.04 * p0
            return p0 * (peak_x if 0.2 <= a < (death or 9e9) * 0.5 else 1.0)
        if age >= 169:
            base = created - created % H
            rows = []
            for h in range(0, 170):
                a = (base + h * H + H - created) / H
                if base + h * H + H <= created:
                    continue
                rows.append((pool, base + h * H, px(a), px(a), px(a), px(a), 4000.0 if death is None or a < death else 3.0))
            con.executemany("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", rows)
            con.execute("INSERT INTO candles VALUES (?,-1,0,0,0,0,0)", (pool,))
            if death is None and life is not None:
                read = now - 2 * H
                con.execute("INSERT INTO life VALUES (?,?,?,?,?,?,?,?)", (pool, read, None, None, 0, 1, life, None))
                if life == "ok":
                    d0 = created - created % DAY
                    k, rows = 0, []
                    while d0 + k * DAY < read:
                        end_age = (d0 + (k + 1) * DAY - created) / H
                        dead = daily_death is not None and end_age >= daily_death
                        rows.append((pool, d0 + k * DAY, p0, p0, p0, (0.05 if dead else 1.1) * p0, 2500.0))
                        k += 1
                        if dead:
                            break
                    con.executemany("INSERT INTO daily VALUES (?,?,?,?,?,?,?)", rows)
        else:
            a = 0.1
            while a <= age:
                pr = px(a)
                con.execute("INSERT INTO obs VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (pool, int(created + a * H), a, pr, pr * 1e9, 9000, 300,
                             8000.0 if death is None or a < death else 20.0, 5, 50))
                a += 1 / 3 if a < 6 else 2
        if age >= 6 and rng.random() < 0.96:
            rug = death is not None and death < 6 and rng.random() < 0.6
            cmin = round(death * 60, 1) if rug else None
            sens = f"70/5:{int(rug or rng.random() < 0.02)},90/5:{int(rug and rng.random() < 0.9)},80/3:{int(rug)},80/10:{int(rug)}"
            con.execute("INSERT INTO crash VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (pool, now - H, "reread", 300, int(rug), cmin, peak_x * rng.uniform(0.6, 1.0) if rug else None,
                         0.03, 0.2, peak_x, sens))
        u = rng.random()
        who = rng.choice(repeat) if u < 0.2 else _wallet(f"one{seq[0]}", pda=u > 0.97)
        con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (tok, "curve", who, int(u > 0.97), now - H))
        if u < 0.1 or 0.5 < u < 0.7:
            con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (tok, "gt", who, 0, now - H))
        if chain is not None:
            con.execute("INSERT INTO chain_cohort VALUES (?,?,?,?,?,?,?)",
                        (pool, tok, time.strftime("%Y-%m-%d", time.gmtime(created)), "sig", created, chain, now - DAY))
        return pool, who, death

    made = []
    for d in range(live_days):                                          # the live cohort: seen within minutes
        for _ in range(per_day):
            created = int(now - (d + rng.random()) * DAY)
            lp = "bags" if rng.random() < 0.02 else "pump.fun"
            made.append(add("L", created, created + rng.randint(40, 900), _death(rng), lp=lp, life="ok"))
    day0 = now - now % DAY
    chain_days = (day0 - 50 * DAY, day0 - 62 * DAY)
    for d in range(live_days + 1, hist_days):                           # history: found 8 to 100 days later
        day = day0 - d * DAY
        for _ in range(hist_per_day):
            created = int(day + rng.random() * DAY)
            found_after = rng.uniform(8, min(d - 1, 100)) * DAY if d > 9 else 8.1 * DAY
            alive7 = rng.random() < 0.5                                 # as found, half are survivors of the week
            death = None if alive7 else _death(rng) or 100.0
            dd = None
            if alive7 and rng.random() < 0.85:
                dd = 170 + rng.expovariate(1 / long_mean)
            life = None
            if alive7:
                life = "ok" if rng.random() < life_ok else rng.choice(("empty", "partial", None))
            made.append(add("H", created, int(created + found_after), death, daily_death=dd, life=life,
                            chain=1 if day in chain_days else None))
        if day in chain_days:                                           # pools only the on-chain sample found
            for _ in range(24):
                created = int(day + rng.random() * DAY)
                death = _death(rng)
                made.append(add("C", created, now - 3 * DAY, death, daily_death=170 + rng.expovariate(1 / 500.0),
                                life="ok", chain=0))
    for w in repeat[:7]:
        con.execute("INSERT INTO wallet_kind VALUES (?,?,?,?)", (w, lt2.SYSTEM_PROGRAM, 0, now - H))
    con.execute("INSERT INTO wallet_kind VALUES (?,?,?,?)", (repeat[7], lt2.SYSTEM_PROGRAM, 1, now - H))
    con.execute("INSERT INTO wallet_kind VALUES (?,?,?,?)", (repeat[8], "", 0, now - H))      # repeat[9]: never read
    rugs = [r[0] for r in con.execute("SELECT c.pool FROM crash c JOIN pools p ON p.pool = c.pool WHERE c.crash = 1 "
                                      "AND c.crash_min <= 29 AND p.created_ts > ?", (now - 30 * DAY,))]
    sellers = [_wallet(f"sell{i}") for i in range(6)]
    for i, pool in enumerate(rugs):
        for j, w in enumerate(sellers[:2] if i % 2 else sellers[:1]):
            con.execute("INSERT OR IGNORE INTO crash_sellers VALUES (?,?,?,?,?,?)", (pool, w, "crash", 900.0, 3, "early"))
        tok = con.execute("SELECT token FROM pools WHERE pool=?", (pool,)).fetchone()[0]
        dev = con.execute("SELECT creator FROM creators WHERE token=? AND src='curve'", (tok,)).fetchone()[0]
        if i % 3 == 0:
            con.execute("INSERT OR IGNORE INTO crash_sellers VALUES (?,?,?,?,?,?)", (pool, dev, "dev30", 400.0, 1, "early"))
    # 0 and 1: listed; 2: an active bot (many rugs, a low share); 3: in not_shown.txt; 4: executable; 5: never read
    stats = ((sellers[0], 30, 24, 21000.0), (sellers[1], 12, 6, 5000.0), (sellers[2], 900, 40, 90000.0),
             (sellers[3], 12, 9, 800.0), (sellers[4], 9, 7, 4000.0), (sellers[5], 8, 8, 3000.0),
             (_wallet('sell-few'), 2, 2, 100.0))
    for w, sold, rw, usd in stats:
        con.execute("INSERT INTO seller_stats VALUES (?,?,?,?,?,?,?)", (w, sold, rw, usd, now - 20 * DAY, now - DAY, now))
    for w in sellers[:4]:
        con.execute("INSERT INTO wallet_kind VALUES (?,?,?,?)", (w, lt2.SYSTEM_PROGRAM, 0, now - H))
    con.execute("INSERT INTO wallet_kind VALUES (?,?,?,?)", (sellers[4], lt2.SYSTEM_PROGRAM, 1, now - H))
    # a program-derived address that a source reported as an ordinary creator: counted, never listed
    odd = _wallet("odd", pda=True)
    for (tok,) in con.execute("SELECT token FROM pools WHERE pool LIKE 'H%' ORDER BY pool LIMIT 5").fetchall():
        con.execute("INSERT OR REPLACE INTO creators VALUES (?,?,?,?,?)", (tok, "gt", odd, 0, now - H))
    con.execute("INSERT INTO wallet_kind VALUES (?,?,?,?)", (odd, lt2.SYSTEM_PROGRAM, 0, now - H))
    for hcount in range(48):
        hour = day0 - 12 * DAY + hcount * H
        con.execute("INSERT INTO capture VALUES (?,?,?,?,?,?,?,?,?)", (hour, "pumpswap", hour + DAY, 10, 11, 10, 1, 0, 0))
        con.execute("INSERT INTO capture VALUES (?,?,?,?,?,?,?,?,?)",
                    (hour, "pumpswap", hour + 7 * DAY + H, 10, 7, 6, 1, 2, 2))
    for day in chain_days:
        ds = time.strftime("%Y-%m-%d", time.gmtime(day))
        con.execute("INSERT INTO capture_days VALUES (?,?,?,?)", (ds, "migr", 60, now))
        con.execute("INSERT INTO capture_days VALUES (?,?,?,?)", (ds, "sigs", 75, now))
        con.execute("INSERT INTO capture_days VALUES (?,?,?,?)", (ds, "ours_missing", 0, now))
    for d in range(0, 20):
        ds = time.strftime("%Y-%m-%d", time.gmtime(day0 - d * DAY))
        con.execute("INSERT INTO capture_days VALUES (?,?,?,?)", (ds, "onchain", 40, now))
    con.commit()
    return {"repeat": repeat, "sellers": sellers, "made": made, "chain_days": chain_days, "odd": odd}


class Big(unittest.TestCase):
    """The big synthetic tracker, built once per class."""
    life_ok = 1.0
    more = {}

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.path = os.path.join(cls.dir, "survival.db")
        con = store.connect(cls.path)
        cls.info = build_lt2(con, life_ok=cls.life_ok, **cls.more)
        con.close()
        cls.con = lt2._ro(cls.path)
        cls.hidden = os.path.join(cls.dir, "not_shown.txt")
        with open(cls.hidden, "w") as f:
            f.write(cls.info["repeat"][0] + "\n" + cls.info["sellers"][3] + "\n")
        cls.patch = mock.patch.object(lt2, "NOT_SHOWN_FILE", cls.hidden)
        cls.patch.start()
        cls.rows = lt2.fates(cls.con)

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()
        cls.con.close()
        shutil.rmtree(cls.dir, ignore_errors=True)


COUNT_LABELS = ("graduations (n):", "entry buckets:", "discovery age per month", "entry_dropped:",
                "survival, silent_zero=off", "survival, silent_zero=on", "shift from silent pools (R1)",
                "life (day candles) due / done", "life rows by status:", "daily rows:", "crash rows:",
                "rug share of the complete cohort >= 6 h:", "rug share by sensitivity variant:",
                "creators rows by src", "'gt' vs 'curve' creator:", "graduations with a known creator:",
                "wallet_kind rows:", "seller_stats rows:", "crash_sellers rows:", "capture:", "capture rows:",
                "chain_cohort rows:", "capture_days per month", "top 20 creators", "top 20 sellers", "time: fates",
                "time: compute", "peak RSS:")


class Counts(Big):
    def lines(self, con=None):
        out = []
        lt2.counts(con or self.con, now=NOW2, out=out.append)
        return out

    def test_prints_every_label_with_real_counts(self):
        out = self.lines()
        text = "\n".join(out)
        for label in COUNT_LABELS:
            self.assertIn(label, text)
        self.assertIn(f"graduations (n): {len(self.rows)}", text)
        live = sum(1 for r in self.rows if r["entry_h"] < 1)
        self.assertIn(f"entry buckets: <1 h {live} |", text)
        for cp in lt2.CPS2:
            self.assertEqual(sum(1 for line in out if line.startswith(f"  {cp:>4} h: as found")), 2)   # off and on
        self.assertIn("n_risk", text)
        self.assertIn("min_risk", text)
        self.assertIn("band", text)
        self.assertIn("2026-", text)                                    # discovery age per month
        dead = sum(1 for r in self.rows if r["event"] is not None and r["event"] <= r["entry_h"])
        unread = sum(1 for r in self.rows if r["event"] is None and r["known_h"] <= r["entry_h"])
        self.assertIn(f"entry_dropped: {dead} (", text)
        self.assertIn(f"not followed past the age we found them yet: {unread} (", text)
        # the top lists carry full addresses and the listing check (console only)
        rep = self.info["repeat"]
        top = [line for line in out if line.startswith("  ") and "listable=" in line]
        self.assertTrue(any(line.split()[0] == rep[1] and line.endswith("listable=1") for line in top))
        self.assertTrue(any(line.split()[0] == rep[0] and line.endswith("listable=0") for line in top))   # not_shown
        self.assertTrue(any(line.split()[0] == self.info["sellers"][2] for line in top))
        self.assertIn("70/5", text)

    def test_reads_only(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.con.execute("INSERT INTO kv VALUES ('x', 'y')")
        with self.assertRaises(sqlite3.OperationalError):
            self.con.execute("CREATE TABLE t (a)")
        before = sorted(os.listdir(self.dir))
        self.lines()
        self.assertEqual(sorted(os.listdir(self.dir)), before)          # no journal, no cache, nothing new

    def test_command_line_runs_read_only_and_never_creates_a_database(self):
        import subprocess
        run = subprocess.run([sys.executable, "-m", "longtail.lt2", "--counts", "--db", self.path], cwd=ROOT,
                             capture_output=True, text=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stderr)
        for label in COUNT_LABELS:
            self.assertIn(label, run.stdout)
        gone = os.path.join(self.dir, "nowhere", "survival.db")
        run = subprocess.run([sys.executable, "-m", "longtail.lt2", "--counts", "--db", gone], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 1)
        self.assertIn("no readable database", run.stdout)
        self.assertFalse(os.path.exists(os.path.dirname(gone)))
        env = dict(os.environ, DATA_DIR=os.path.join(self.dir, "data"), LONGTAIL_DIR="", LONGTAIL_DB="")
        run = subprocess.run([sys.executable, "-m", "longtail.lt2", "--counts"], cwd=ROOT, env=env,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 1)                              # the default path, as longtail/store resolves it
        self.assertIn(os.path.join(self.dir, "data", "longtail_data", "survival.db"), run.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "data")))

    def test_works_with_every_new_table_missing(self):
        d = tempfile.mkdtemp()
        try:
            sys.path.insert(0, os.path.join(ROOT, "tests"))
            from test_longtailui_offline import NOW, build_db
            build_db(os.path.join(d, "survival.db"))
            con = lt2._ro(os.path.join(d, "survival.db"))
            out = []
            lt2.counts(con, now=NOW, out=out.append)
            con.close()
            text = "\n".join(out)
            for label in COUNT_LABELS:
                self.assertIn(label, text)
            self.assertIn("crash rows: 0", text)
            self.assertIn("capture: none", text)
        finally:
            shutil.rmtree(d, ignore_errors=True)


# ---------- the data block (compute) -----------------------------------------------------------------------------

CONTRACT = os.path.join(ROOT, "tests", "data", "lt2_ugovor.json")
DATA_KEYED = ("curve.groups", "curve.groups.*.cp", "similar", "latest")   # dicts whose keys are data, not fields
OPTIONAL = ("capture", "creators.rug_dev_sold")


def shape_errors(got, want, path=""):
    """Where `got` leaves the shape of the contract example `want`: same keys at every level, the same kind of value
    (a number for a number, a list for a list ...), None allowed for any value, lists may be empty."""
    if want is None or got is None:
        return []
    if isinstance(want, dict):
        if not isinstance(got, dict):
            return [f"{path}: not an object"]
        out = []
        if path in DATA_KEYED:
            ex = max(want.values(), key=lambda v: len(json.dumps(v)))
            for k, v in got.items():
                if not isinstance(k, str):
                    out.append(f"{path}: key {k!r} is not a string")
                out += shape_errors(v, ex, path + ".*")
            return out
        for k in want:
            sub = f"{path}.{k}" if path else k
            if k == "_note":
                continue
            if k not in got:
                if sub not in OPTIONAL:
                    out.append(f"{sub}: missing")
                continue
            out += shape_errors(got[k], want[k], sub)
        return out + [f"{path}.{k}: not in the contract" for k in got if k not in want]
    if isinstance(want, list):
        if not isinstance(got, list):
            return [f"{path}: not a list"]
        if not want:
            return []
        ex = max(want, key=lambda v: len(json.dumps(v)))
        return [e for i, v in enumerate(got) for e in shape_errors(v, ex, f"{path}[]")]
    if isinstance(want, bool):
        return [] if isinstance(got, bool) else [f"{path}: not true/false"]
    if isinstance(want, (int, float)):
        return [] if isinstance(got, (int, float)) and not isinstance(got, bool) else [f"{path}: not a number"]
    if isinstance(want, str):
        return [] if isinstance(got, str) else [f"{path}: not text"]
    return [f"{path}: unexpected example"]


def frow(event=None, last=200.0, entry=0.0, age_h=5000.0, now=NOW2, fin=True, alive_h=None, life="ok", **more):
    """A fates row with only the keys the group tables read."""
    r = {"event": event, "last": last, "entry_h": entry, "known_h": event if event is not None else last,
         "created_ts": now - int(age_h * H), "fin": fin, "alive_h": (event is None or event > 170) if alive_h is None
         else alive_h, "life": life, "chain": False}
    r.update(more)
    return r


class BelowGraduationPrice(Db):
    """9.12. (HK5): alive above / alive below / dead against the graduation price at 1, 3 and 7 days. One group: the
    graduations seen from the start whose graduation price is the open of their first hourly candle (px); the three
    counts add up to n at every age; a token whose path stops short of an age is not counted there."""

    def test_px_is_the_close_at_each_age_against_the_first_open(self):
        c0 = T0 + 600
        self.pool("A", c0, p0=P0 * 2)                       # the live reading (price0) is not the price used here
        self.candles("A", c0, range(0, 170), close=lambda h: 1.0 if h == 0 else 0.5 if h < 30 else 1.5)
        self.pool("B", c0 + 7200, seen=c0 + 7200 + 60)      # its path ends at 50 h: no 72 h or 168 h value
        self.candles("B", c0 + 7200, range(0, 50), close=1.2)
        self.pool("C", c0, seen=c0 + 5 * H)                 # found late: in the rows, never in the group below
        self.candles("C", c0, range(5, 170), close=0.9)
        rows = _by_pool(lt2.fates(self.con))
        self.assertEqual(rows["A"]["px"], {"24": 0.5, "72": 1.5, "168": 1.5})
        self.assertEqual(rows["B"]["px"], {"24": 1.0, "72": None, "168": None})
        self.assertIsNone(rows["C"]["px"])                  # its first candle starts at hour 5, not in the first hour
        self.assertIn("px", lt2.EXTRA_KEYS)
        one = lt2.fate_one(self.con, "A")
        self.assertEqual(one["px"], rows["A"]["px"])         # the token check reads the same value

    def test_counts_add_up_and_follow_the_group(self):
        px = {"24": 1.2, "72": 0.8, "168": 0.4}
        rows = [frow(px=px), frow(px=dict(px, **{"168": None}), last=100.0),          # stops short of 7 days
                frow(event=30.0, px=px), frow(event=5.0, px=px),                       # dead by 3 days, by 1 day
                frow(px={"24": 1.0, "72": 1.0, "168": 1.0}),                           # exactly 1x: not below
                frow(px=px, age_h=40.0),                                               # 40 h old: only at 1 day
                frow(px=None), frow(event=2.0, px=None)]                               # not in the group
        out = {c["h"]: c for c in lt2._below(rows, NOW2)["cps"]}
        self.assertEqual([c["h"] for c in lt2._below(rows, NOW2)["cps"]], [24, 72, 168])
        self.assertEqual({k: out[24][k] for k in ("n", "above", "below", "dead")},
                         {"n": 6, "above": 5, "below": 0, "dead": 1})     # dead at 30 h: alive at 1 day
        self.assertEqual({k: out[72][k] for k in ("n", "above", "below", "dead")},
                         {"n": 5, "above": 1, "below": 2, "dead": 2})
        self.assertEqual({k: out[168][k] for k in ("n", "above", "below", "dead")},
                         {"n": 4, "above": 1, "below": 1, "dead": 2})
        for c in out.values():
            self.assertEqual(c["above"] + c["below"] + c["dead"], c["n"])
            self.assertFalse(c["ripe"])                     # fewer than the tracker's smallest group
        many = [frow(px=px) for _ in range(A.MIN_GROUP)]
        self.assertTrue(all(c["ripe"] for c in lt2._below(many, NOW2)["cps"]))
        self.assertEqual(lt2._below([], NOW2)["cps"][0], {"h": 24, "n": 0, "above": 0, "below": 0, "dead": 0,
                                                          "ripe": False})


class Examples(Db):
    """9.12. (HK5): the two one-click examples of the judges' page: the newest rug in its first 6 hours and the newest
    graduation from a wallet with at least REPEAT_MIN earlier ones whose address may be shown."""

    def test_newest_of_each_kind_and_none_without(self):
        w_ok, w_pda, w_hidden = _wallet("ex-ok"), _wallet("ex-pda", pda=True), _wallet("ex-hidden")
        kinds = {w_ok: (lt2.SYSTEM_PROGRAM, 0), w_hidden: (lt2.SYSTEM_PROGRAM, 0), w_pda: (lt2.SYSTEM_PROGRAM, 0)}

        def r(pool, ts, rug=None, prior=None, creator=None):
            return {"pool": pool, "created_ts": ts, "rug": rug, "prior": prior, "creator": creator}
        rows = [r("R1", T0 + 100, rug=True), r("R2", T0 + 900, rug=True), r("R3", T0 + 5000, rug=False),
                r("C1", T0 + 200, prior=lt2.REPEAT_MIN, creator=w_ok), r("C2", T0 + 800, prior=7, creator=w_ok),
                r("C3", T0 + 9000, prior=2, creator=w_ok),                       # too few earlier graduations
                r("C4", T0 + 9100, prior=9, creator=w_hidden), r("C5", T0 + 9200, prior=9, creator=w_pda),
                r("C6", T0 + 9300, prior=9, creator=_wallet("ex-unread"))]       # its account was never read
        ex = lt2._examples(rows, kinds, {w_hidden})
        self.assertEqual(ex, {"rug": "R2", "creator": {"pool": "C2", "prior": 7}})
        self.assertEqual(lt2._examples([r("X", T0, rug=False)], kinds, set()), {"rug": None, "creator": None})
        # review 9.12.: the creator example is not the rug example's pool when another one exists
        both = r("B", T0 + 9900, rug=True, prior=5, creator=w_ok)
        self.assertEqual(lt2._examples(rows + [both], kinds, {w_hidden}),
                         {"rug": "B", "creator": {"pool": "C2", "prior": 7}})
        self.assertEqual(lt2._examples([both], kinds, set()), {"rug": "B", "creator": {"pool": "B", "prior": 5}})

    def test_in_the_block_but_not_in_data_json(self):
        self.assertIn("examples", lt2.PAGE_ONLY)
        self.assertIn("latest", lt2.PAGE_ONLY)


class Ripe(unittest.TestCase):
    """When a checkpoint of a group is shown (the rule is internal; the pages only read `ripe`)."""

    def cp(self, rows, cp, entry=True):
        return lt2._table(rows, NOW2, lt2.CPS2, entry=entry)["cp"][cp]

    def test_first_week_needs_twenty_rows_old_enough(self):
        dead = [frow(event=0.5, last=0.5, age_h=30) for _ in range(10)]
        young = [frow(last=10, age_h=10) for _ in range(50)]             # none of them has reached a day yet
        self.assertFalse(self.cp(dead + [frow(last=30, age_h=30)] * 9 + young, 24)["ripe"])
        self.assertIsNone(self.cp(dead + [frow(last=30, age_h=30)] * 9 + young, 24)["s"])
        c = self.cp(dead + [frow(last=30, age_h=30)] * 10 + young, 24)
        self.assertTrue(c["ripe"])
        self.assertEqual(c["old"], 20)
        self.assertIsNotNone(c["s"])
        self.assertLessEqual(c["lo"], c["s"])
        self.assertLessEqual(c["s"], c["hi"])
        # a row found after the checkpoint is not one of its old rows, however old it is
        late = [frow(last=900, entry=200.0) for _ in range(60)]
        self.assertEqual(self.cp(late, 24)["old"], 0)
        self.assertFalse(self.cp(late, 24)["ripe"])
        self.assertIsNone(self.cp(late, 24)["s"])

    def week(self, n=30):
        return [frow(event=1.0, last=1.0) for _ in range(40)] + [frow(last=800.0) for _ in range(n)]

    def test_after_the_week_it_also_needs_the_day_reads(self):
        rows = self.week()
        c = self.cp(rows, 720)
        self.assertTrue(c["ripe"])
        self.assertEqual((c["n_risk"], c["min_risk"], c["known"]), (30, 30, 70))
        self.assertEqual(c["s"], round(30 / 70, 4))
        # one of thirty reads missing is still nearly all of them; two are not (below 95 %)
        rows[-1]["life"] = None
        self.assertTrue(self.cp(rows, 720)["ripe"])
        rows[-2]["life"] = "error"
        c = self.cp(rows, 720)
        self.assertFalse(c["ripe"])
        self.assertIsNone(c["s"])
        self.assertIsNone(c["lo"])
        rows[-2]["life"] = "partial"                 # a finished read, even a short one, counts as done
        self.assertTrue(self.cp(rows, 720)["ripe"])
        self.assertFalse(self.cp(rows, 1440)["ripe"])    # nobody is known to 60 days

    def test_after_the_week_it_needs_enough_rows_at_risk_all_the_way(self):
        # 40 rows seen from the start and known to 400 h, 40 more found at 600 h: the risk set is empty in between
        rows = [frow(event=1.0, last=1.0) for _ in range(40)] + [frow(last=400.0) for _ in range(40)] \
            + [frow(last=900.0, entry=600.0) for _ in range(40)]
        c = self.cp(rows, 720)
        self.assertEqual((c["n_risk"], c["min_risk"]), (40, 0))
        self.assertFalse(c["ripe"])
        self.assertIsNone(c["s"])
        for r in rows[40:80]:
            r["last"] = r["known_h"] = 650.0                             # now somebody is at risk on every day
        c = self.cp(rows, 720)
        self.assertEqual((c["n_risk"], c["min_risk"]), (40, 40))
        self.assertTrue(c["ripe"])

    def test_a_later_checkpoint_is_never_shown_past_a_hidden_one(self):
        rows = [frow(event=1.0, last=1.0) for _ in range(40)] + [frow(last=800.0, age_h=900) for _ in range(30)] \
            + [frow(last=1500.0, entry=730.0) for _ in range(30)]
        tab = lt2._table(rows, NOW2, lt2.CPS2)["cp"]
        self.assertTrue(tab[720]["ripe"])
        for r in rows[40:70]:
            r["life"] = None
        tab = lt2._table(rows, NOW2, lt2.CPS2)["cp"]
        self.assertFalse(tab[720]["ripe"])
        self.assertFalse(tab[1440]["ripe"])
        self.assertEqual(tab[1440]["n_risk"], 30)

    def test_the_curve_is_cut_at_the_last_shown_checkpoint(self):
        rows = self.week() + [frow(event=900.0, last=900.0, entry=850.0) for _ in range(5)]
        tab = lt2._table(rows, NOW2, lt2.CPS2)
        pts = lt2._pts(tab)
        self.assertEqual(pts[0], [0.0, 1.0])
        self.assertEqual(pts[-1][0], 720.0)
        self.assertTrue(all(t <= 720 for t, _s in pts))
        many = [frow(event=0.001 * i, last=0.001 * i, age_h=30) for i in range(1, 900)] + [frow(last=30, age_h=30)] * 30
        tab = lt2._table(many, NOW2, lt2.CPS2)
        pts = lt2._pts(tab, 200)
        self.assertLessEqual(len(pts), 200)
        self.assertGreater(len(pts), 190)
        self.assertEqual(pts[-1], [24.0, round(tab["raw"][24]["survival"], 4)])
        self.assertEqual(lt2._pts(lt2._table([], NOW2, lt2.CPS2)), [[0.0, 1.0]])


class Thinned(unittest.TestCase):
    """The curve a page draws: never more points than asked for, and still exact where the tables read it."""

    def rows(self, n=4000):
        rnd = random.Random(7)
        dead = [frow(event=e, last=e) for e in (rnd.uniform(0.01, 2100.0) for _ in range(n))]
        return dead + [frow(last=2300.0) for _ in range(60)]

    def test_never_more_points_than_the_cap(self):
        tab = lt2._table(self.rows(), NOW2, lt2.CPS2)
        self.assertTrue(tab["cp"][2160]["ripe"])
        self.assertGreater(len(tab["curve"]), 3000)
        for cap in (200, 60, 30, 12):
            pts = lt2._pts(tab, cap)
            self.assertLessEqual(len(pts), cap, cap)
            self.assertGreater(len(pts), cap - 10, cap)
            self.assertEqual(pts[0], [0.0, 1.0])
            self.assertEqual(pts[-1][0], 2160.0)
            self.assertEqual(pts, sorted(pts, key=lambda p: p[0]))
            self.assertTrue(all(a[1] >= b[1] for a, b in zip(pts, pts[1:])))
            for cp in lt2.CPS2:                              # the step in force at each checkpoint is the table's value
                at = [s for t, s in pts if t <= cp][-1]
                self.assertEqual(at, round(tab["raw"][cp]["survival"], 4), (cap, cp))

    def test_a_short_curve_is_not_thinned(self):
        rows = [frow(event=float(i), last=float(i)) for i in range(1, 41)] + [frow(last=2300.0) for _ in range(40)]
        tab = lt2._table(rows, NOW2, lt2.CPS2)
        pts = lt2._pts(tab, 200)
        self.assertEqual(len(pts), 1 + len([1 for t, _s in tab["curve"] if t <= 2160]) + 1)
        self.assertEqual(pts[1:-1], [[round(t, 3), round(s, 4)] for t, s in tab["curve"] if t <= 2160])


class Locked(Db):
    """Review POGON-2 / SEAM-A-DB-1: a table that is not there reads as no rows, but a store locked by the collector
    longer than the reader waits raises, so no summary is ever computed from empty reads."""
    lt2_tables = True

    def test_a_locked_store_raises_and_a_missing_table_reads_as_nothing(self):
        self.pool("P1", NOW2 - 3 * 86400)
        self.candles("P1", NOW2 - 3 * 86400, range(0, 30))
        self.con.commit()
        ro = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=0.05)
        try:
            self.assertEqual(lt2._rows(ro, "SELECT * FROM no_such_table_here"), [])
            self.assertEqual(lt2._dicts(ro, "SELECT no_such_column FROM pools"), [])
            self.assertEqual(len(lt2.fates(ro)), 1)
            w = store.connect(self.path)
            try:
                w.execute("BEGIN EXCLUSIVE")
                for fn in (lambda: lt2._rows(ro, "SELECT * FROM pools"), lambda: lt2._dicts(ro, "SELECT * FROM pools"),
                           lambda: list(lt2._groups(ro, "SELECT pool, ts FROM candles ORDER BY pool")),
                           lambda: list(lt2._candle_groups(ro)), lambda: lt2.fates(ro)):
                    with self.assertRaises(sqlite3.OperationalError):
                        fn()
            finally:
                w.rollback()
                w.close()
        finally:
            ro.close()


class SellersWindow(Db):
    """Review UX-F8 / BR-4 / N16: before the first night pass (crash_sellers and seller_stats empty) the sellers'
    window is the tokens whose first 30 minutes of trades are stored, so the page can say what is being collected."""
    lt2_tables = True

    def test_the_window_comes_from_the_stored_trades(self):
        base = NOW2 - 20 * 86400
        for i in range(5):
            self.pool(f"S{i}", base + i * 86400)
            self.candles(f"S{i}", base + i * 86400, range(0, 30))
        for i in (1, 2, 3):
            self.con.execute("INSERT INTO early_trades (pool, tx, wallet, ts, side, usd, sol) VALUES (?,?,?,?,?,?,?)",
                             (f"S{i}", f"tx{i}", "W" * 44, base + i * 86400 + 60, "buy", 10.0, 0.1))
        self.con.commit()
        rows = lt2.fates(self.con)
        block, cover = lt2._sellers(self.con, rows, False, {}, set())
        self.assertEqual(block["pools"], 0)
        self.assertEqual(cover, {"pools": 3, "first_ts": base + 86400, "last_ts": base + 3 * 86400, "ready": False})


class Dropped(unittest.TestCase):
    """coverage.entry_dropped: graduations that were already dead at the age we found them, and only those."""

    def test_alive_but_not_read_past_discovery_is_not_dropped(self):
        rows = [frow(event=50.0, last=50.0, entry=200.0),      # dead long before we found it
                frow(event=200.0, last=200.0, entry=200.0),    # dead exactly at the age we found it: never at risk
                frow(event=201.0, last=201.0, entry=200.0),    # died after we found it: counted
                frow(last=170.0, entry=200.0),                 # alive after its first week, day candles not read
                frow(last=170.0, entry=170.0),                 # the same, found exactly where the reading ends
                frow(last=900.0, entry=200.0),                 # alive and followed
                frow(event=3.0, last=3.0, entry=0.0)]          # seen from the start
        none = dict(frow(last=None, entry=10.0), known_h=None)  # nothing read of it at all
        self.assertEqual(lt2._dropped(rows + [none]), (2, 3))
        self.assertEqual(lt2._dropped([]), (0, 0))
        tab = lt2._table(rows, NOW2, lt2.CPS2)
        self.assertEqual(tab["n_entered"], 3)
        self.assertEqual(len(rows) - tab["n_entered"], sum(lt2._dropped(rows)))


class Block(Big):
    """lt2.compute on the big fixture: the contract, and what each part counts."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with mock.patch.object(lt2, "sellers_public", return_value=True):   # the seller gate open (after review)
            cls.d = lt2.compute(cls.con, NOW2, cls.rows)
        cls.comp = [r for r in cls.rows if r["entry_h"] < 1 or r["chain"]]

    def test_below_and_examples_on_the_big_fixture(self):
        b = self.d["below"]["cps"]
        self.assertEqual([c["h"] for c in b], list(lt2.BELOW_CPS))
        group = [r for r in self.comp if isinstance(r.get("px"), dict)]
        self.assertTrue(group)
        for c in b:
            self.assertEqual(c["above"] + c["below"] + c["dead"], c["n"])
            self.assertLessEqual(c["n"], sum(1 for r in group if (NOW2 - r["created_ts"]) / H >= c["h"]))
            self.assertEqual(c["ripe"], c["n"] >= A.MIN_GROUP)
        ex = self.d["examples"]
        rows = {r["pool"]: r for r in self.rows}
        if ex["rug"] is not None:
            self.assertTrue(rows[ex["rug"]]["rug"])
        if ex["creator"] is not None:
            self.assertGreaterEqual(rows[ex["creator"]["pool"]]["prior"], lt2.REPEAT_MIN)
            self.assertEqual(ex["creator"]["prior"], rows[ex["creator"]["pool"]]["prior"])

    def test_matches_the_contract(self):
        with open(CONTRACT, encoding="utf-8") as f:
            want = json.load(f)
        self.assertEqual(shape_errors(self.d, want), [])
        self.assertEqual(json.loads(json.dumps(self.d)), self.d)             # plain JSON, string keys
        self.assertEqual(list(self.d["curve"]["groups"]), ["all", "pump.fun", "letsbonk", "bags"])
        for g in self.d["curve"]["groups"].values():
            self.assertEqual(list(g["cp"]), [str(c) for c in lt2.CPS2])
        self.assertIn("capture", self.d)
        self.assertIn("rug_dev_sold", self.d["creators"])
        self.assertEqual((self.d["v"], self.d["computed"], self.d["n"]), (1, NOW2, len(self.rows)))
        self.assertEqual(len(self.d["latest"]), 30)
        newest = sorted(self.rows, key=lambda r: -r["created_ts"])[:30]
        self.assertEqual(set(self.d["latest"]), {r["pool"] for r in newest})
        self.assertEqual(self.d["latest"][newest[0]["pool"]],
                         {"rug": newest[0]["rug"], "crash_min": newest[0]["crash_min"], "prior": newest[0]["prior"]})

    def test_the_shape_check_itself_sees_a_difference(self):
        with open(CONTRACT, encoding="utf-8") as f:
            want = json.load(f)
        bad = json.loads(json.dumps(self.d))
        bad["cohort"]["extra"] = 1
        del bad["deaths"]["share"]
        bad["curve"]["groups"]["all"]["cp"]["24"]["ripe"] = "yes"
        bad["months"][0]["n"] = "many"
        errs = shape_errors(bad, want)
        self.assertEqual(len(errs), 4, errs)

    def test_cohort_is_what_we_saw_from_the_start(self):
        c = self.d["cohort"]
        self.assertEqual(c["n"], len(self.comp))
        self.assertEqual(c["n_6h"], sum(1 for r in self.comp if NOW2 - r["created_ts"] >= 6 * H))
        self.assertEqual(c["n_7d"], sum(1 for r in self.comp if NOW2 - r["created_ts"] >= 168 * H))
        self.assertEqual((c["chain_days"], c["chain_n"], c["chain_only"]), (2, 60, 48))
        # the live cohort is the last 12 days: its first UTC day, never one of the two older on-chain days
        day0 = NOW2 - NOW2 % DAY
        self.assertEqual(c["since_ts"], day0 - 12 * DAY)
        self.assertEqual(self.d["window"], {"first_ts": min(r["created_ts"] for r in self.rows),
                                            "last_ts": max(r["created_ts"] for r in self.rows)})

    def test_main_curve_counts_each_graduation_from_the_age_we_saw_it(self):
        items = [(r["event"], r["last"]) for r in self.rows]
        entry = [r["entry_h"] for r in self.rows]
        honest, _c = km_entry_ref(items, entry, lt2.CPS2)
        found, _c = km_ref(items, lt2.CPS2)
        g = self.d["curve"]["groups"]["all"]
        for cp in lt2.CPS2:
            c = g["cp"][str(cp)]
            self.assertEqual(c["n_risk"], honest[cp]["at_risk"])
            self.assertEqual(c["min_risk"], honest[cp]["min_risk"])
            if c["ripe"]:
                self.assertEqual(c["s"], honest[cp]["survival"])
                self.assertLessEqual(c["lo"], c["s"])
                self.assertLessEqual(c["s"], c["hi"])
            else:
                self.assertEqual((c["s"], c["lo"], c["hi"]), (None, None, None))
            af = self.d["curve"]["as_found"]["cp"][str(cp)]
            if af is not None:
                self.assertEqual(af, found[cp]["survival"])
        self.assertTrue(g["cp"]["24"]["ripe"])
        self.assertTrue(g["cp"]["720"]["ripe"])
        self.assertFalse(g["cp"]["2160"]["ripe"])
        # as found reads about twice as high at a day: the survivors found weeks later are pooled in
        self.assertGreater(self.d["curve"]["as_found"]["cp"]["24"], 1.8 * g["cp"]["24"]["s"])
        self.assertEqual(self.d["curve"]["as_found"]["n"], len(self.rows))
        self.assertEqual(g["n"], len(self.rows))
        self.assertEqual(g["n_entered"], sum(1 for r in self.rows if r["known_h"] > r["entry_h"]))
        # dropped = already dead at the age we found it; one still alive that is not read past that age is not "dropped"
        dead = sum(1 for r in self.rows if r["event"] is not None and r["event"] <= r["entry_h"])
        unread = sum(1 for r in self.rows if r["event"] is None and r["known_h"] <= r["entry_h"])
        self.assertGreater(dead, 0)
        self.assertGreater(unread, 0)
        self.assertEqual(self.d["coverage"]["entry_dropped"], dead)
        self.assertEqual(len(self.rows) - g["n_entered"], dead + unread)
        self.assertFalse(g["small"])
        self.assertTrue(self.d["curve"]["groups"]["bags"]["small"])
        self.assertEqual(self.d["curve"]["groups"]["letsbonk"],
                         {"n": 0, "n_entered": 0, "small": True, "pts": [[0.0, 1.0]],
                          "cp": {str(cp): {"s": None, "lo": None, "hi": None, "n_risk": 0, "min_risk": 0, "old": 0,
                                           "known": 0, "ripe": False} for cp in lt2.CPS2}})
        self.assertEqual(g["pts"][0], [0.0, 1.0])
        self.assertEqual(g["pts"][-1], [720.0, g["cp"]["720"]["s"]])
        self.assertLessEqual(len(g["pts"]), 200)
        hon_curve = km_entry_ref(items, entry, lt2.CPS2)[1]
        self.assertEqual(self.d["curve"]["half_dead_h"], next(round(t, 2) for t, sv in hon_curve if sv <= 0.5))

    def test_after_the_week(self):
        cv = self.d["curve"]
        g = cv["groups"]["all"]["cp"]
        self.assertEqual(cv["cond7"]["n"], g["168"]["n_risk"])
        self.assertEqual(cv["cond7"]["ripe"], {"720": True, "1440": False, "2160": False})
        self.assertAlmostEqual(cv["cond7"]["cp"]["720"], g["720"]["s"] / g["168"]["s"], places=3)
        self.assertEqual((cv["cond7"]["cp"]["1440"], cv["cond7"]["cp"]["2160"]), (None, None))
        self.assertIsNone(cv["eta_ts"]["720"])                               # shown already: nothing to wait for
        for cp in ("1440", "2160"):
            self.assertIsInstance(cv["eta_ts"][cp], int)
            self.assertGreaterEqual(cv["eta_ts"][cp], NOW2 + DAY)
        older = [r["created_ts"] for r in self.rows if r["known_h"] > max(168, r["entry_h"])]
        self.assertEqual(cv["older_window"], {"first_ts": min(older), "last_ts": max(older)})
        self.assertEqual((cv["cps"], cv["older_from_h"]), (list(lt2.CPS2), 168))
        cov = self.d["coverage"]["long"]
        self.assertEqual(cov["due"], cov["done"])
        self.assertGreater(cov["due"], 100)

    def test_deaths_per_window(self):
        dd = self.d["deaths"]
        g = self.d["curve"]["groups"]["all"]["cp"]
        self.assertEqual(dd["bins"], ["lt1h", "1to6h", "6to24h", "1to3d", "3to7d", "7to30d", "30to90d"])
        self.assertEqual(dd["share"][0], round(1 - g["1"]["s"], 4))
        self.assertEqual(dd["share"][5], round(g["168"]["s"] - g["720"]["s"], 4))
        self.assertIsNone(dd["share"][6])                                    # 90 days is not shown yet
        self.assertAlmostEqual(sum(dd["share"][:6]), 1 - g["720"]["s"], places=3)
        kept = [(r["entry_h"], r["known_h"], r["event"]) for r in self.rows if r["known_h"] > r["entry_h"]]
        edges = (0, 1, 6, 24, 72, 168, 720, 2160)
        for i in range(7):
            a, b = edges[i], edges[i + 1]
            self.assertEqual(dd["deaths"][i], sum(1 for en, ex, ev in kept if ev is not None and a < ev <= b))
            if a == 0:   # the first hour: the graduations followed during it
                self.assertEqual(dd["n_risk"][i], sum(1 for en, ex, ev in kept if en < b and ex > a))
            else:        # review N3: at risk at the window's start (seen before it, alive at it), the KM risk set
                self.assertEqual(dd["n_risk"][i], sum(
                    1 for r in self.rows if r["entry_h"] < a <= (r["event"] if r["event"] is not None else r["last"])))
        self.assertEqual(dd["n"], len(self.rows))
        rm = dd["rug_minutes"]
        mins = sorted(r["crash_min"] for r in self.comp if r["rug"])
        self.assertEqual(rm["total"], len(mins))
        self.assertEqual(sum(rm["n"]), len(mins))
        self.assertEqual(rm["n"][0], sum(1 for m in mins if m < 5))
        self.assertEqual(rm["n"][2], sum(1 for m in mins if 15 <= m < 30))
        self.assertEqual(len(rm["q"]), 21)
        self.assertEqual((rm["q"][0], rm["q"][-1]), (round(mins[0], 1), round(mins[-1], 1)))
        self.assertEqual(rm["q"], sorted(rm["q"]))

    def test_where_they_die_and_the_rug_tables(self):
        w = self.d["where"]
        rugs = [r for r in self.comp if r["rug"]]
        slow = [r for r in self.comp if r["cause"] == "slow"]
        self.assertEqual((w["n_rug"], w["n_slow"]), (len(rugs), len(slow)))
        self.assertEqual(w["rug"][1], sum(1 for r in rugs if 30_000 <= r["pre_fdv"] < 50_000))
        self.assertEqual(w["slow"][3], sum(1 for r in slow if 100_000 <= r["peak_fdv"] < 250_000))
        self.assertEqual(w["top_rug_band"], w["bands"][w["rug"].index(max(w["rug"]))])
        later = [r for r in self.rows if not lt2._complete(r)]        # review N6: the found-later rows only
        self.assertEqual(w["as_found"]["n_rug"], sum(1 for r in later if r["rug"]))
        self.assertEqual(w["as_found"]["n_rug"] + w["n_rug"], sum(1 for r in self.rows if r["rug"]))
        self.assertGreater(w["as_found"]["n_slow"], 0)
        rg = self.d["rugs"]
        c6 = [r for r in self.comp if NOW2 - r["created_ts"] >= 6 * H and r["rug"] is not None]
        self.assertEqual((rg["share6h"]["n"], rg["share6h"]["rug"]), (len(c6), sum(1 for r in c6 if r["rug"])))
        self.assertIs(rg["share6h"]["about"], True)       # one variant of the rule finds clearly fewer rugs here
        old = [r for r in self.comp if NOW2 - r["created_ts"] >= 170 * H and r["rug"] is not None
               and lt2._settled7(r)]
        self.assertEqual([x["key"] for x in rg["rows"]], ["all", "pump.fun", "letsbonk", "bags"])
        a = rg["rows"][0]
        self.assertEqual(a["n"], len(old))
        self.assertEqual(a["rug"], sum(1 for r in old if r["rug"]))
        self.assertEqual(a["slow"], sum(1 for r in old if not r["rug"] and r["event"] is not None and r["event"] <= 168))
        self.assertEqual(a["n"], a["rug"] + a["slow"] + a["alive"])
        self.assertEqual(sum(x["n"] for x in rg["rows"][1:]), a["n"])
        self.assertEqual([m["complete"] for m in rg["months"]], [False, False, False, True])
        self.assertEqual(sum(m["n"] for m in rg["months"]),
                         sum(1 for r in self.rows if NOW2 - r["created_ts"] >= 170 * H and r["rug"] is not None))
        cov = self.d["coverage"]
        self.assertEqual(cov["rug"], {"due": self.d["cohort"]["n_6h"], "done": len(c6), "since_ts": NOW2 - H})
        self.assertGreater(cov["rug_all"]["due"], cov["rug"]["due"])
        self.assertNotIn("sens", json.dumps(self.d))

    def test_a_name_next_to_an_address_carries_no_label_handle_or_link(self):
        # review F6: the creator picks the token name; next to a listed wallet it must not say "scammer" or @someone
        for name, want in (("Elon Musk is a SCAMMER @elonmusk", None), ("RUGPULL", None), ("prevarant", None),
                           ("Moon cat x.com/mooncat", "Moon cat"), ("@handle", None), ("Pepe 2.0", "Pepe 2.0"),
                           (None, None)):
            self.assertEqual(lt2.safe_name(name), want, name)
        rows = [dict(r, name="Elon Musk is a SCAMMER @elonmusk") for r in self.rows[:3]]
        self.assertEqual([i["name"] for i in lt2._history(rows, NOW2)["items"]], [None, None, None])

    def test_alive_at_7_days_needs_a_fate_known_to_7_days(self):
        # review N10: not a rug, no death, but only known to 162 h: left out of the rug / slow / alive row
        base = {"rug": False, "event": None, "known_h": 200.0}
        rows = [dict(base, rug=True), dict(base, event=50.0), dict(base), dict(base, known_h=162.1),
                dict(base, event=400.0, known_h=400.0)]
        r = lt2._rug_row("all", rows)
        self.assertEqual((r["n"], r["rug"], r["slow"], r["alive"]), (4, 1, 1, 2))

    def test_months_are_as_found_and_hold_only_our_own_rows(self):
        ms = self.d["months"]
        ours = [r for r in self.rows if r["ours"]]
        self.assertEqual(sum(m["n"] for m in ms), len(ours))
        self.assertEqual(len(self.rows) - len(ours), 48)                     # the on-chain sample's own finds
        for m in ms:
            items = [(r["event"], r["last"]) for r in ours
                     if time.strftime("%Y-%m", time.gmtime(r["created_ts"])) == m["key"]]
            ref, _c = km_ref(items, lt2.CPS2)
            self.assertEqual(m["n"], len(items))
            for cp in (1, 6, 24, 72, 168):
                self.assertTrue(m["ripe"][str(cp)])
                self.assertEqual(m["cp"][str(cp)], ref[cp]["survival"])
            for cp in lt2.CPS2:
                self.assertEqual(m["cp"][str(cp)] is not None, m["ripe"][str(cp)])
        self.assertEqual([m["complete"] for m in ms], [False, False, False, True])
        jan = next(m for m in ms if m["key"] == "2026-01")
        # the two on-chain days counted 60 pump.fun migrations each; we hold 6 a day of them ourselves
        self.assertEqual((jan["coverage"], jan["coverage_src"]), (0.1, "migr"))
        self.assertEqual(ms[-1]["coverage_src"], "onchain")
        self.assertEqual((ms[0]["coverage"], ms[0]["coverage_src"]), (None, None))
        # review N7: ten whole days of March in the window and 7 hours of today (a part day is not a whole day)
        self.assertEqual(ms[-1]["per_day"], round(ms[-1]["n"] / (10 + 7 / 24), 1))
        # review N7: the coverage sentence's two numbers are counted over the same on-chain days
        self.assertEqual((jan["migr_per_day"], jan["ours_per_day"]), (60.0, 6.0))
        self.assertEqual((ms[0]["migr_per_day"], ms[0]["ours_per_day"]), (None, None))
        self.assertEqual(lt2.month_rates(self.d), {m["key"]: round(1 - m["cp"]["24"], 4) for m in ms})

    def test_creators(self):
        c = self.d["creators"]
        known = [r for r in self.rows if r["creator"]]
        by = {}
        for r in known:
            by.setdefault(r["creator"], []).append(r)
        self.assertEqual((c["n_known"], c["n_creators"]), (len(known), len(by)))
        multi = {w: v for w, v in by.items() if len(v) >= 3}
        self.assertEqual(c["multi_wallets"], len(multi))
        self.assertEqual(c["multi_share"], round(sum(len(v) for v in multi.values()) / len(known), 4))
        ck = [r for r in self.comp if r["creator"]]
        self.assertEqual(c["repeat_n"], sum(1 for r in ck if r["prior"] >= 1))
        self.assertEqual(c["repeat_share"], round(c["repeat_n"] / len(ck), 4))
        self.assertEqual(c["base"]["n"], len(self.comp))
        self.assertEqual(c["base"]["since_ts"], self.d["cohort"]["since_ts"])
        self.assertEqual(sum(g["n"] for g in c["groups"].values()), len(ck))         # inside the complete cohort only
        first = [r for r in ck if r["prior"] == 0]
        ref, _c = km_entry_ref([(r["event"], r["last"]) for r in first], [r["entry_h"] for r in first], (24, 168))
        self.assertEqual(c["groups"]["first"]["n"], len(first))
        self.assertEqual(c["groups"]["first"]["s24"], ref[24]["survival"])
        self.assertTrue(c["groups"]["first"]["ripe168"])
        self.assertEqual((c["groups"]["1to2"]["s24"], c["groups"]["1to2"]["ripe24"]), (None, False))
        self.assertEqual(c["groups"]["1to2"]["pts"], [[0.0, 1.0]])
        self.assertLessEqual(len(c["groups"]["first"]["pts"]), 70)
        self.assertEqual(self.d["coverage"]["creator"]["due"], len(self.rows))
        self.assertGreaterEqual(self.d["coverage"]["creator"]["done"], len(known))
        rugs = {r["pool"]: r for r in self.rows if r["rug"]}
        cs = self.con.execute("SELECT pool, wallet, win FROM crash_sellers").fetchall()
        with_tr = {p for p, _w, win in cs if win == "crash" and p in rugs}
        dev = {p for p, w, _win in cs if p in with_tr and w == rugs[p]["creator"]}
        self.assertEqual(c["rug_dev_sold"], {"rugs_with_trades": len(with_tr), "dev_sold": len(dev)})
        self.assertGreater(len(dev), 0)

    def test_only_ordinary_wallets_are_listed(self):
        rep, top = self.info["repeat"], self.d["creators"]["top"]
        listed = [t["wallet"] for t in top]
        # 0 is in not_shown.txt, 7 is a program, 9 was never read; 8 is an emptied ordinary wallet
        self.assertEqual(set(listed), set(rep[1:7]) | {rep[8]})
        self.assertNotIn(self.info["odd"], listed)       # a program-derived address is counted but never listed
        self.assertEqual(sum(1 for r in self.rows if r["creator"] == self.info["odd"]), 5)
        for w in listed:
            self.assertTrue(lt2.listable(self.con, w))
        self.assertEqual([t["n"] for t in top], sorted((t["n"] for t in top), reverse=True))
        rates = lt2.month_rates(self.d)
        for t in top:
            h = lt2.creator_history(self.con, t["wallet"], month_rates=rates, limit=3, now=NOW2)
            self.assertEqual({k: t[k] for k in ("n", "died_24h", "old_24h", "expected_died_24h", "rugs", "rugs_known", "alive_7d",
                                                "old_7d", "first_ts", "last_ts")},
                             {k: h[k] for k in ("n", "died_24h", "old_24h", "expected_died_24h", "rugs", "rugs_known", "alive_7d",
                                                "old_7d", "first_ts", "last_ts")})
            self.assertEqual(t["recent"], h["items"])
            self.assertGreaterEqual(t["n"], 3)
            self.assertIn(t["src"], ("gt", "curve"))
            self.assertIsNotNone(t["expected_died_24h"])
        text = json.dumps(self.d)
        for w in (rep[0], rep[7], rep[9], self.info["odd"]):
            self.assertNotIn(w, text)

    def test_seller_addresses_wait_for_the_date_and_the_review_switch(self):
        """Review F4 (main session): no seller address before 11 Dec 2026 00:00 CET and without the owner's switch
        after the review, whether or not the tables have rows; the counts stay."""
        sel = self.info["sellers"]
        cases = (({}, lt2.SELLERS_FROM_TS + 1, False), ({"LONGTAIL_SHOW_SELLERS": "1"}, lt2.SELLERS_FROM_TS - 1, False),
                 ({"LONGTAIL_SHOW_SELLERS": "1", "LONGTAIL_SHOW_WALLETS": "0"}, lt2.SELLERS_FROM_TS + 1, False),
                 ({"LONGTAIL_SHOW_SELLERS": "1"}, lt2.SELLERS_FROM_TS, True))
        for env, now, shown in cases:
            with mock.patch.dict(os.environ, env):
                self.assertIs(lt2.sellers_public(now), shown, (env, now))
        self.assertEqual(lt2.SELLERS_FROM_TS, calendar.timegm((2026, 12, 10, 23, 0, 0)))   # 11.12. 00:00 CET
        with mock.patch.object(lt2, "sellers_public", return_value=False):
            d = lt2.compute(self.con, NOW2, self.rows)
        self.assertEqual([(t["wallet"], t["rugs"]) for t in d["sellers"]["top"]], [(None, 24), (None, 6)])
        self.assertTrue(all(t["wallet"] for t in d["creators"]["top"]))          # creators are not held back
        text = json.dumps(d)
        for w in sel:
            self.assertNotIn(w, text)

    def test_sellers_are_listed_by_share_not_by_count(self):
        sel, s = self.info["sellers"], self.d["sellers"]
        self.assertEqual([t["wallet"] for t in s["top"]], [sel[0], sel[1]])
        # sel[2] sold just before the crash in 40 rugs, but it sells in 900 tokens: an active bot, not listed
        self.assertEqual(s["top"][0], {"wallet": sel[0], "rugs": 24, "pools_sold": 30, "usd": 21000.0,
                                       "first_ts": NOW2 - 20 * DAY, "last_ts": NOW2 - DAY})
        tot = self.con.execute("SELECT SUM(rugs_window), SUM(pools_sold) FROM seller_stats").fetchone()
        self.assertEqual(s["base"], {"rugs_window": tot[0], "pools_sold": tot[1]})
        text = json.dumps(self.d)
        for w in sel[2:]:
            self.assertNotIn(w, text)
        pools = {r[0] for r in self.con.execute("SELECT DISTINCT pool FROM crash_sellers WHERE src='early'")}
        mine = [r for r in self.rows if r["pool"] in pools]
        self.assertEqual(s["pools"], len(mine))
        self.assertEqual(s["rugs"], sum(1 for r in mine if r["rug"] and r["crash_min"] <= 29))
        self.assertEqual((s["first_ts"], s["last_ts"]), (min(r["created_ts"] for r in mine),
                                                         max(r["created_ts"] for r in mine)))
        self.assertEqual(self.d["coverage"]["sellers"], {"pools": s["pools"], "first_ts": s["first_ts"],
                                                         "last_ts": s["last_ts"], "ready": True})

    def test_switch_off_hides_every_wallet(self):
        with mock.patch.dict(os.environ, {"LONGTAIL_SHOW_WALLETS": "0"}):
            d = lt2.compute(self.con, NOW2, self.rows)
        self.assertIs(d["show_wallets"], False)
        self.assertIs(self.d["show_wallets"], True)
        self.assertEqual(len(d["creators"]["top"]), len(self.d["creators"]["top"]))
        self.assertEqual(len(d["sellers"]["top"]), 2)
        for t in d["creators"]["top"]:
            self.assertIsNone(t["wallet"])
            self.assertEqual(t["recent"], [])            # a wallet's tokens would name the wallet
        for t in d["sellers"]["top"]:
            self.assertIsNone(t["wallet"])
        text = json.dumps(d)
        for w in self.info["repeat"] + self.info["sellers"]:
            self.assertNotIn(w, text)
        with open(CONTRACT, encoding="utf-8") as f:
            self.assertEqual(shape_errors(d, json.load(f)), [])

    def test_similar_starts_and_capture(self):
        sim = self.d["similar"]
        self.assertTrue(set(sim) <= {f"{lp}|{b}" for lp in ("pump.fun", "letsbonk", "bags")
                                     for b in ("<$50k", "$50-100k", ">=$100k")})
        self.assertEqual(sum(g["n"] for g in sim.values()), len(self.rows))
        key = "pump.fun|<$50k"
        g = [r for r in self.rows if r["launchpad"] == "pump.fun" and r["fdv0"] < 50_000]
        c6 = [r for r in g if (r["entry_h"] < 1 or r["chain"]) and NOW2 - r["created_ts"] >= 6 * H
              and r["rug"] is not None]
        self.assertEqual(sim[key]["n"], len(g))
        self.assertEqual(sim[key]["n_rug_known"], len(c6))
        self.assertEqual(sim[key]["rug_share"], round(sum(1 for r in c6 if r["rug"]) / len(c6), 4))
        self.assertEqual(sum(sim[key]["where_rug"]), sum(1 for r in g if (r["entry_h"] < 1 or r["chain"]) and r["rug"]))
        self.assertIsNone(sim["bags|<$50k"]["rug_share"])                    # five graduations are not a share
        for v in sim.values():
            for cp in ("720", "1440", "2160"):
                self.assertEqual(v["cp"][cp] is not None, v["ripe"][cp])
        self.assertEqual(self.d["capture"], {"since_ts": NOW2 - NOW2 % DAY - 12 * DAY, "hours": 48, "ours": 480,
                                             "still_listed_7d": 0.6, "alive7_still_listed": 1.0,
                                             "dead7_still_listed": 0.5, "missed_live": 0.0909,
                                             "alive7": 96, "alive7_found": 96, "dead7": 384, "dead7_found": 192})


class BlockNinetyDays(Big):
    """A longer history with slower deaths: every checkpoint to 90 days is shown."""
    more = {"hist_days": 230, "long_mean": 6000.0, "hist_per_day": 5}

    def test_death_shares_add_up_to_everything_that_died(self):
        d = lt2.compute(self.con, NOW2, self.rows)
        g = d["curve"]["groups"]["all"]["cp"]
        for cp in lt2.CPS2:
            self.assertTrue(g[str(cp)]["ripe"], cp)
        self.assertEqual(d["curve"]["eta_ts"], {"720": None, "1440": None, "2160": None})
        self.assertEqual(d["curve"]["cond7"]["ripe"], {"720": True, "1440": True, "2160": True})
        share = d["deaths"]["share"]
        self.assertTrue(all(x is not None and x >= 0 for x in share))
        self.assertAlmostEqual(sum(share), 1 - g["2160"]["s"], places=6)
        self.assertEqual(g["2160"]["s"], round(g["2160"]["s"], 4))
        self.assertEqual(d["curve"]["groups"]["all"]["pts"][-1][0], 2160.0)
        with open(CONTRACT, encoding="utf-8") as f:
            self.assertEqual(shape_errors(d, json.load(f)), [])


class BlockReadsUnfinished(Big):
    """Four in ten day-candle reads have not come back in full: nothing after the first week is shown."""
    life_ok = 0.6

    def test_nothing_after_the_week_is_shown(self):
        d = lt2.compute(self.con, NOW2, self.rows)
        g = d["curve"]["groups"]["all"]["cp"]
        self.assertTrue(g["168"]["ripe"])
        cov = d["coverage"]["long"]
        self.assertGreater(cov["due"], 100)
        self.assertLess(cov["done"], 0.95 * cov["due"])
        for cp in ("720", "1440", "2160"):
            self.assertFalse(g[cp]["ripe"])
            self.assertEqual((g[cp]["s"], g[cp]["lo"], g[cp]["hi"]), (None, None, None))
            self.assertIsNone(d["curve"]["cond7"]["cp"][cp])
            self.assertIsNone(d["curve"]["as_found"]["cp"][cp])
        self.assertEqual(d["deaths"]["share"][5:], [None, None])
        self.assertIsNotNone(d["deaths"]["share"][4])
        self.assertEqual(d["curve"]["groups"]["all"]["pts"][-1][0], 168.0)
        for m in d["months"]:
            self.assertEqual([m["ripe"][cp] for cp in ("720", "1440", "2160")], [False, False, False])
        for cp in ("720", "1440", "2160"):
            self.assertGreaterEqual(d["curve"]["eta_ts"][cp], NOW2 + DAY)


class BlockEmpty(Db):
    """Missing, empty and partly filled tables: the block keeps its shape and says "not yet"."""

    def contract(self):
        with open(CONTRACT, encoding="utf-8") as f:
            return json.load(f)

    def test_no_rows_at_all(self):
        d = lt2.compute(self.con, NOW2, lt2.fates(self.con))
        self.assertEqual(shape_errors(d, self.contract()), [])
        self.assertEqual((d["n"], d["cohort"]["n"], d["cohort"]["since_ts"]), (0, 0, None))
        self.assertEqual(d["window"], {"first_ts": None, "last_ts": None})
        self.assertEqual((d["months"], d["similar"], d["latest"], d["creators"]["top"], d["sellers"]["top"]),
                         ([], {}, {}, [], []))
        self.assertNotIn("capture", d)
        self.assertNotIn("rug_dev_sold", d["creators"])
        self.assertEqual(d["curve"]["eta_ts"], {"720": None, "1440": None, "2160": None})
        self.assertEqual(d["deaths"]["share"], [None] * 7)
        self.assertEqual(d["deaths"]["rug_minutes"]["q"], [])
        self.assertIs(d["coverage"]["sellers"]["ready"], False)
        self.assertEqual(lt2.month_rates(d), {})
        json.dumps(d)

    def test_the_tables_of_8_dec_only(self):
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        from test_longtailui_offline import NOW, build_db
        self.con.close()
        build_db(self.path)
        self.con = lt2._ro(self.path)
        rows = lt2.fates(self.con)
        d = lt2.compute(self.con, NOW, rows)
        self.assertEqual(shape_errors(d, self.contract()), [])
        self.assertEqual(d["n"], len(rows))
        self.assertGreater(d["n"], 100)
        self.assertNotIn("capture", d)
        self.assertNotIn("rug_dev_sold", d["creators"])
        self.assertEqual(d["coverage"]["rug"]["done"], 0)
        self.assertEqual(d["coverage"]["long"], {"due": 0, "done": 0, "since_ts": None})
        self.assertEqual((d["rugs"]["share6h"], d["where"]["n_rug"], d["where"]["top_rug_band"]),
                         ({"n": 0, "rug": 0, "about": False}, 0, None))
        self.assertEqual((d["creators"]["n_known"], d["creators"]["repeat_share"], d["cohort"]["chain_days"]),
                         (0, None, 0))
        self.assertEqual(d["sellers"], {"pools": 0, "rugs": 0, "first_ts": None, "last_ts": None,
                                        "base": {"rugs_window": 0, "pools_sold": 0}, "top": []})
        found, _c = km_ref([(r["event"], r["last"]) for r in rows], lt2.CPS2)
        for cp in (1, 6, 24):
            self.assertEqual(d["curve"]["as_found"]["cp"][str(cp)], found[cp]["survival"])
        for m in d["months"]:
            self.assertEqual((m["coverage"], m["coverage_src"]), (None, None))

    def test_tables_created_but_still_empty(self):
        self.con.executescript(LT2_DDL)
        for i in range(30):
            self.pool(f"P{i}", T0 + i * 600)
            self.obs(f"P{i}", T0 + i * 600, [0.2, 2.0])
        self.con.commit()
        d = lt2.compute(self.con, T0 + 3 * H + 30 * 600, lt2.fates(self.con))
        self.assertEqual(shape_errors(d, self.contract()), [])
        self.assertEqual((d["n"], d["cohort"]["n"], d["cohort"]["since_ts"]), (30, 30, T0))
        self.assertTrue(d["curve"]["groups"]["all"]["cp"]["1"]["ripe"])
        self.assertEqual(d["curve"]["groups"]["all"]["cp"]["1"]["s"], 1.0)
        self.assertFalse(d["curve"]["groups"]["all"]["cp"]["6"]["ripe"])
        self.assertNotIn("capture", d)
        self.assertNotIn("rug_dev_sold", d["creators"])
        self.assertEqual(d["coverage"]["rug_all"], {"due": 13, "done": 0})   # thirteen are six hours old


class Cache(Big):
    """The block written by the collector and read by the pages (used only when the web process should not compute)."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.path})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.file = os.path.join(self.dir, "ui_lt2.json")
        self.addCleanup(lambda: os.path.exists(self.file) and os.remove(self.file))

    def test_round_trip_next_to_the_database(self):
        from ui import longtailpub
        self.assertEqual(lt2.cache_path(), self.file)
        self.assertEqual(os.path.dirname(lt2.cache_path()), os.path.dirname(longtailpub._cache_file(self.path)))
        self.assertIsNone(lt2.read_cache(7200, now=NOW2))                    # nothing written yet
        before = set(os.listdir(self.dir))
        block = lt2.write_cache(self.con, NOW2)
        self.assertEqual(set(os.listdir(self.dir)) - before, {"ui_lt2.json"})    # this file and nothing else
        self.assertEqual(block, lt2.compute(self.con, NOW2, self.rows))
        got = lt2.read_cache(7200, now=NOW2 + 100)
        self.assertEqual(got, json.loads(json.dumps(block)))
        self.assertEqual(got["cohort"], block["cohort"])
        with open(CONTRACT, encoding="utf-8") as f:
            self.assertEqual(shape_errors(got, json.load(f)), [])
        self.assertEqual(lt2.public_json({"lt2": got}, "ok")[0], 200)

    def test_a_symlinked_database_reads_what_the_collector_wrote(self):
        # review SEAM-A-CACHE-1: LONGTAIL_DB a symlink in another folder; both sides name the file next to the real DB
        other = tempfile.mkdtemp(dir=self.dir)
        link = os.path.join(other, "survival.db")
        os.symlink(self.path, link)
        self.addCleanup(lambda: (os.remove(link), os.rmdir(other)))
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": link}):
            lt2.write_cache(self.con, NOW2)
            self.assertIsNotNone(lt2.read_cache(7200, now=NOW2 + 100))
            self.assertEqual(os.path.realpath(lt2.cache_path()), os.path.realpath(self.file))

    def test_an_old_block_is_not_used(self):
        lt2.write_cache(self.con, NOW2)
        self.assertIsNotNone(lt2.read_cache(7200, now=NOW2 + 7200))
        self.assertIsNone(lt2.read_cache(7200, now=NOW2 + 7201))
        self.assertIsNone(lt2.read_cache(60, now=NOW2 + 61))
        self.assertIsNone(lt2.read_cache(7200))                              # read today: written long ago

    def test_missing_broken_or_foreign_files_read_as_nothing(self):
        self.assertIsNone(lt2.read_cache(7200, now=NOW2))
        self.assertIsNone(lt2.read_cache(7200, path=os.path.join(self.dir, "nowhere", "ui_lt2.json"), now=NOW2))
        for text in ("", "{not json", "[1, 2]", '"text"', json.dumps({"v": 0, "computed": NOW2, "curve": {}}),
                     json.dumps({"v": 1}), json.dumps({"v": 1, "computed": "today"})):
            with open(self.file, "w") as f:
                f.write(text)
            self.assertIsNone(lt2.read_cache(7200, now=NOW2), text)

    def test_a_failed_write_keeps_the_last_good_file(self):
        lt2.write_cache(self.con, NOW2)
        with open(self.file) as f:
            good = f.read()
        with mock.patch.object(lt2, "compute", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                lt2.write_cache(self.con, NOW2 + 3600)
        with mock.patch.object(lt2.os, "replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                lt2.write_cache(self.con, NOW2 + 3600)
        with open(self.file) as f:
            self.assertEqual(f.read(), good)
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".tmp")], [])
        self.assertEqual(lt2.read_cache(7200, now=NOW2 + 60)["computed"], NOW2)

    def test_the_file_goes_next_to_the_database_that_was_read(self):
        d = tempfile.mkdtemp()
        try:
            other = os.path.join(d, "survival.db")
            con = store.connect(other)
            con.close()
            con = lt2._ro(other)
            lt2.write_cache(con, NOW2)                                       # LONGTAIL_DB points elsewhere
            con.close()
            self.assertTrue(os.path.exists(os.path.join(d, "ui_lt2.json")))
            self.assertFalse(os.path.exists(self.file))
            self.assertEqual(lt2.read_cache(7200, path=os.path.join(d, "ui_lt2.json"), now=NOW2)["n"], 0)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Speed(unittest.TestCase):
    """The web process shares its memory with the whole site: the fates are computed while the rows stream past.
    2,000 finalized pools with 170 hourly candles each (340,000 rows), 300 of them with 60 day candles."""
    N, HOURS = 2000, 170

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        con = store.connect(os.path.join(cls.dir, "survival.db"))
        con.executescript(LT2_DDL)
        rng = random.Random(3)
        now = T0 + 300 * DAY
        pools, candles, daily, life = [], [], [], []
        for i in range(cls.N):
            created = int(now - rng.uniform(9, 250) * DAY)
            p0 = rng.uniform(3e-5, 2e-4)
            death = None if i % 4 == 0 else _death(rng)
            pool = f"S{i:05d}"
            pools.append((pool, f"Mint{pool}pump", f"{pool} / SOL", "pumpswap", created,
                          created + 60 if i % 5 == 0 else created + 200 * H, p0, p0 * 1e9, "pump.fun"))
            base = created - created % H
            for h in range(cls.HOURS):
                dead = death is not None and (base + h * H + H - created) / H >= death
                pr = 0.04 * p0 if dead else p0
                candles.append((pool, base + h * H, pr, pr, pr, pr, 2.0 if dead else 300.0))
            candles.append((pool, -1, 0.0, 0.0, 0.0, 0.0, 0.0))
            if death is None and len(life) < 300:
                d0 = created - created % DAY
                daily.extend((pool, d0 + k * DAY, p0, p0, p0, p0, 2500.0) for k in range(60))
                life.append((pool, d0 + 60 * DAY, d0, d0 + 59 * DAY, 60, 1, "ok", None))
        con.executemany("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, launchpad) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", pools)
        con.executemany("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", candles)
        con.executemany("INSERT INTO daily VALUES (?,?,?,?,?,?,?)", daily)
        con.executemany("INSERT INTO life VALUES (?,?,?,?,?,?,?,?)", life)
        con.commit()
        con.close()
        cls.con = lt2._ro(os.path.join(cls.dir, "survival.db"))

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_two_thousand_pools_in_seconds(self):
        t0 = time.perf_counter()
        rows = lt2.fates(self.con)
        t1 = time.perf_counter()
        items = [(r["event"], r["last"]) for r in rows]
        entry = [r["entry_h"] for r in rows]
        for _ in range(20):                                   # a stand-in for the groups of the data block
            A.km(items, lt2.CPS2, entry=entry)
        t2 = time.perf_counter()
        self.assertEqual(len(rows), self.N)
        self.assertEqual(sum(1 for r in rows if r["long"]), 300)
        self.assertLess(t1 - t0, 20.0)                        # measured about 0.7 s; the bound is generous
        self.assertLess(t2 - t1, 5.0)                         # measured about 0.02 s

    def test_no_path_is_kept_in_memory(self):
        import tracemalloc
        tracemalloc.start()
        try:
            rows = lt2.fates(self.con)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(len(rows), self.N)
        # one (age, price, volume) point per candle costs about 150 bytes; every path at once would be over 50 MB here
        self.assertLess(peak, self.N * self.HOURS * 40)


if __name__ == "__main__":
    unittest.main()
