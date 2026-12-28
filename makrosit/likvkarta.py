"""Liquidation heat map (17.12.2026., vlasnik: "heat mapu koja prikazuje nekoliko vremenskih raspona i gdje su najveći
liquidation poolsi i gdje bi prema tome svemu tržište trebalo ići po nekoj logici i prema povijesnim podacima kako se
do sada kretalo i sve to korelirati sa svim ostalim podacima na makro stranici").

An ESTIMATE, as every public liquidation heat map is: no exchange publishes where other traders' positions would be
liquidated. The estimate is built from what Binance does publish for its USDT perpetuals of BTC and SOL, per hour:
  open interest (USD)      a rise in an hour = new positions opened at that hour's typical price ((high+low+close)/3)
  long/short account ratio splits the new positions between longs and shorts (r / (1 + r) long)
  hourly candles           the price path that liquidates the levels it crosses
Each new position is spread over common leverages (LEV) and gets its liquidation price: a long at L x below the entry
by 1/L less the maintenance margin MM, a short above. Walking forward hour by hour: a long level is gone once the low
reaches it, a short level once the high does; a FALL in open interest closes the remaining positions in proportion
(the part the model already liquidated that hour is not closed twice). What is left are the "pools": the prices where
many estimated positions would be closed by force. Every window (WINDOWS) counts only positions opened inside it.

Hyperliquid's REAL liquidation prices of its biggest accounts (makrosit/kitovi.py) are shown next to the estimate,
never mixed into it.

History: the live hours come from fapi (6 requests an hour; blocked from the US, works from the EU server); the past
year from Binance's public archive data.binance.vision (daily "metrics" files with the 5-minute open interest and the
account ratio, monthly / daily 1 h kline files), at most FILES_PER_PASS files a pass, newest first, each file once
(lk_files). Only the hourly rows are kept (lk_h: never pruned, ~9,000 rows a coin a year).

"Where the price went": test(): every 4 hours of the stored history, the 7-day pools; the biggest pool above and below
within TEST_RANGE; which of the two the price reached first in the next HORIZON_H hours, against what a price that moves
at random would do (in log space the chance to reach the upper level first is d_down / (d_up + d_down)); a 99 %
moving-block bootstrap interval of the difference and the same sign in both halves before anything is called
reliable. The daily pool imbalance (more above than below within IMB_RANGE) is a row of the correlation table
(makrosit/korelacije.py "liq").

ANALYSIS ONLY: nothing here feeds an entry, an exit, the demo or real money; the page says it is not a signal.

28.12.2026.: OFF. The pages no longer show the estimate, nor anything that came from it (the correlation row, the sign of the
bounces, the reason in the conclusion); they show what named accounts publish on X (likvidacije/). Collected again only with
MAKRO_LIKV_KARTA=1 (collect.KARTA). What is stored stays: lk_h, lk_files, the last maps in kv and the rows of the test. Only
src_oi() still runs: BTC's open interest by the hour, for "Bitcoin in a minute" (makrosit/btcminuta.py).
"""
import bisect
import calendar
import csv
import io
import json
import math
import time
import zipfile

from makrosit import collect as C

H, D = 3600, 86400
SYMS = {"BTC": "BTCUSDT", "SOL": "SOLUSDT"}
LEV = ((5, 0.10), (10, 0.25), (20, 0.25), (25, 0.15), (50, 0.15), (100, 0.10))
MM = 0.005
WINDOWS = (("24h", 24, 1), ("7d", 168, 4), ("30d", 720, 12))   # key, hours, hours per column of the map
RANGE = {"BTC": 0.12, "SOL": 0.20}      # the map shows +- this share of the price
N_ROWS = 48                             # price rows of the map
IMB_RANGE = {"BTC": 0.05, "SOL": 0.08}  # the imbalance counts the pools within +- this share
TEST_RANGE = {"BTC": 0.08, "SOL": 0.12}
TEST_BIN = 0.005                        # pools of the test: log-price bins of 0.5 %
TEST_WINDOW_H = 168
TEST_STEP_H = 4
HORIZON_H = 72
TEST_BLOCK = 18                         # samples in one bootstrap block (3 days of 4-hour samples)
TEST_MIN = 60                           # decided samples before anything is said
BACK_D = 365
FILES_PER_PASS = 120
FAPI = "https://fapi.binance.com"
ARCH = "https://data.binance.vision/data/futures/um"
Q = "0123456789abcdefghijklmnopqrstuvwxyz"   # one character per map cell: 0 (none) .. z (the map's largest)

SCHEMA = """
CREATE TABLE IF NOT EXISTS lk_h (sym TEXT, hour INTEGER, oi REAL, ls REAL, o REAL, h REAL, l REAL, c REAL,
    PRIMARY KEY (sym, hour));
CREATE TABLE IF NOT EXISTS lk_files (name TEXT PRIMARY KEY, ts INTEGER, ok INTEGER);
"""


def ensure(con):
    con.executescript(SCHEMA)


# ---------- storing ---------------------------------------------------------------------------------------------------

def put_oi(con, coin, pts):
    """pts: [(hour, oi_usd, long/short account ratio or None)]."""
    con.executemany("INSERT INTO lk_h (sym, hour, oi, ls) VALUES (?,?,?,?) ON CONFLICT(sym, hour) DO UPDATE SET "
                    "oi = excluded.oi, ls = COALESCE(excluded.ls, lk_h.ls)",
                    [(coin, int(h), float(v), r) for h, v, r in pts if v and v > 0])


def put_ls(con, coin, pts):
    con.executemany("INSERT INTO lk_h (sym, hour, ls) VALUES (?,?,?) ON CONFLICT(sym, hour) DO UPDATE SET "
                    "ls = excluded.ls", [(coin, int(h), float(r)) for h, r in pts if r and r > 0])


def put_k(con, coin, rows):
    """rows: [(hour, o, h, l, c)]."""
    con.executemany("INSERT INTO lk_h (sym, hour, o, h, l, c) VALUES (?,?,?,?,?,?) ON CONFLICT(sym, hour) DO UPDATE "
                    "SET o = excluded.o, h = excluded.h, l = excluded.l, c = excluded.c",
                    [(coin, int(r[0]), *map(float, r[1:5])) for r in rows if all(x and x > 0 for x in r[1:5])])


def load(con, coin, since=None):
    """[(hour, oi, ls, o, h, l, c)] ascending; the hours with a candle (oi / ls may be None)."""
    q = "SELECT hour, oi, ls, o, h, l, c FROM lk_h WHERE sym = ? AND c IS NOT NULL"
    args = [coin]
    if since is not None:
        q += " AND hour >= ?"
        args.append(int(since))
    return [tuple(r) for r in con.execute(q + " ORDER BY hour", args)]


# ---------- live (fapi) and the archive --------------------------------------------------------------------------------

def _hour(ms):
    return int(ms) // 1000 // H * H


def _oi(get, sym):
    """[(hour, open interest in USD, None)] of the last 48 hours."""
    return [(_hour(r["timestamp"]), C._f(r.get("sumOpenInterestValue")), None)
            for r in get(f"{FAPI}/futures/data/openInterestHist?symbol={sym}&period=1h&limit=48") if isinstance(r, dict) and r.get("timestamp")]


def live(con, now, get=None):
    """The last 48 hours of open interest, the account ratio and the finished candles of each coin (6 requests)."""
    get = get or C._json
    ensure(con)
    errs = []
    for coin, sym in SYMS.items():
        try:
            put_oi(con, coin, _oi(get, sym))
            ls = get(f"{FAPI}/futures/data/globalLongShortAccountRatio?symbol={sym}&period=1h&limit=48")
            put_ls(con, coin, [(_hour(r["timestamp"]), C._f(r.get("longShortRatio"))) for r in ls
                               if isinstance(r, dict) and r.get("timestamp")])
            kl = get(f"{FAPI}/fapi/v1/klines?symbol={sym}&interval=1h&limit=48")
            put_k(con, coin, [(_hour(k[0]), C._f(k[1]), C._f(k[2]), C._f(k[3]), C._f(k[4])) for k in kl
                              if isinstance(k, list) and len(k) > 4 and _hour(k[0]) + H <= now])
        except Exception as e:  # noqa: BLE001 - one coin never stops the other; the archive fills the gap later
            errs.append(f"{coin}: {C._err(e)}")
    con.commit()
    return errs


def _csv_rows(raw):
    """The rows of the one CSV inside a zip archive."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    name = z.namelist()[0]
    return list(csv.reader(io.StringIO(z.read(name).decode("utf-8", "replace"))))


def parse_metrics(raw):
    """A daily metrics file: [(hour, oi_usd, account ratio)] of the rows taken on the hour."""
    out = []
    for r in _csv_rows(raw):
        if len(r) < 7 or not r[0][:1].isdigit():
            continue
        try:
            tm = time.strptime(r[0][:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if tm.tm_min or tm.tm_sec:
            continue
        out.append((calendar.timegm(tm), C._f(r[3]), C._f(r[6])))
    return out


def parse_klines(raw):
    """A kline file (with or without the header row): [(hour, o, h, l, c)]."""
    out = []
    for r in _csv_rows(raw):
        if len(r) < 5 or not r[0].strip().isdigit():
            continue
        ms = int(r[0])
        if ms > 1e14:   # microseconds (Binance's files from 2025 on some markets)
            ms //= 1000
        out.append((_hour(ms), C._f(r[1]), C._f(r[2]), C._f(r[3]), C._f(r[4])))
    return out


def wanted(now, back_d=BACK_D):
    """[(name, url, kind, coin)] of the archive files for the last back_d days, newest first: the daily metrics, the
    monthly klines of every finished month and the daily klines of the current month (the monthly file of a month
    appears a few days after it ends: until then its days come from the daily files)."""
    out = []
    today = int(now) // D * D
    g = time.gmtime(today)
    month0 = calendar.timegm((g.tm_year, g.tm_mon, 1, 0, 0, 0))
    prev_month0 = calendar.timegm(((g.tm_year - 1, 12) if g.tm_mon == 1 else (g.tm_year, g.tm_mon - 1)) + (1, 0, 0, 0))
    for coin, sym in SYMS.items():
        for k in range(1, back_d + 1):
            d = today - k * D
            ds = time.strftime("%Y-%m-%d", time.gmtime(d))
            out.append((d, f"m:{sym}:{ds}", f"{ARCH}/daily/metrics/{sym}/{sym}-metrics-{ds}.zip", "metrics", coin))
            if d >= prev_month0:   # the daily klines of this month and the last (its monthly file may not exist yet)
                out.append((d, f"k:{sym}:{ds}", f"{ARCH}/daily/klines/{sym}/1h/{sym}-1h-{ds}.zip", "klines", coin))
        y, m = g.tm_year, g.tm_mon
        for _i in range(back_d // 28 + 2):
            y, m = (y - 1, 12) if m == 1 else (y, m - 1)
            m0 = calendar.timegm((y, m, 1, 0, 0, 0))
            if m0 < today - (back_d + 31) * D:
                break
            if m0 >= month0:
                continue
            ym = f"{y:04d}-{m:02d}"
            out.append((m0, f"km:{sym}:{ym}", f"{ARCH}/monthly/klines/{sym}/1h/{sym}-1h-{ym}.zip", "klines", coin))
    out.sort(key=lambda x: -x[0])
    return [x[1:] for x in out]


def backfill(con, now, get=None, max_files=FILES_PER_PASS):
    """Downloads the archive files not yet read (newest first, at most max_files). A missing file of the last 3 days
    is tried again later (it may not be published yet); an older one is marked and never asked again."""
    get = get or C._get
    ensure(con)
    done = {r[0] for r in con.execute("SELECT name FROM lk_files")}
    n, got = 0, 0
    for name, url, kind, coin in wanted(now):
        if name in done:
            continue
        if n >= max_files:
            break
        n += 1
        try:
            raw = get(url)
            if kind == "metrics":
                pts = parse_metrics(raw)
                put_oi(con, coin, pts)
            else:
                pts = parse_klines(raw)
                put_k(con, coin, pts)
            con.execute("INSERT OR REPLACE INTO lk_files VALUES (?,?,1)", (name, int(now)))
            got += 1
        except Exception as e:  # noqa: BLE001
            recent = name.count("-") >= 2 and name.rsplit(":", 1)[1] >= time.strftime(
                "%Y-%m-%d", time.gmtime(now - 3 * D))
            if getattr(e, "code", None) == 404 and not recent:
                con.execute("INSERT OR REPLACE INTO lk_files VALUES (?,?,0)", (name, int(now)))
    con.commit()
    left = sum(1 for x in wanted(now) if x[0] not in done) - got
    return {"files": got, "tried": n, "left": max(0, left)}


# ---------- the model --------------------------------------------------------------------------------------------------

class Book:
    """The estimated open positions' liquidation levels: two sorted price lists with their USD (a lazy common scale
    per side, so closing a share of every position is O(1))."""

    def __init__(self):
        self.lp, self.lu, self.sp, self.su = [], [], [], []   # long prices/raw usd (ascending), short prices/raw usd
        self.ls, self.ss = 1.0, 1.0
        self.gone = 0.0   # the USD the last candle liquidated (its part of the next open interest fall)

    def add(self, price, usd, share_long):
        for lev, w in LEV:
            if share_long > 0:
                p = price * (1 - 1 / lev + MM)
                i = bisect.bisect_left(self.lp, p)
                self.lp.insert(i, p)
                self.lu.insert(i, usd * share_long * w / self.ls)
            if share_long < 1:
                p = price * (1 + 1 / lev - MM)
                i = bisect.bisect_left(self.sp, p)
                self.sp.insert(i, p)
                self.su.insert(i, usd * (1 - share_long) * w / self.ss)

    def cross(self, high, low):
        """Removes the levels the candle reached; the USD removed."""
        gone = 0.0
        i = bisect.bisect_left(self.lp, low)
        if i < len(self.lp):
            gone += sum(self.lu[i:]) * self.ls
            del self.lp[i:], self.lu[i:]
        j = bisect.bisect_right(self.sp, high)
        if j:
            gone += sum(self.su[:j]) * self.ss
            del self.sp[:j], self.su[:j]
        return gone

    def scale(self, f):
        if 0 <= f < 1:
            self.ls *= f
            self.ss *= f
            if self.ls < 1e-9 or self.ss < 1e-9:   # renormalise before the floats underflow
                self.lu = [u * self.ls for u in self.lu]
                self.su = [u * self.ss for u in self.su]
                self.ls = self.ss = 1.0

    def levels(self):
        """[(price, usd, +1 short above / -1 long below)]."""
        return ([(p, u * self.ls, -1) for p, u in zip(self.lp, self.lu)]
                + [(p, u * self.ss, 1) for p, u in zip(self.sp, self.su)])


def _share_long(ls):
    return ls / (1 + ls) if ls and ls > 0 else 0.5


def step(book, prev, row):
    """One hour. The open interest change from prev's hour to row's happened during prev's candle: a rise opens
    positions at prev's typical price, a fall closes a share of the rest (less what prev's candle already liquidated).
    Then row's candle liquidates the levels it reaches."""
    if prev is not None and prev[1] and row[1]:
        d = row[1] - prev[1]
        if d > 0:
            book.add((prev[4] + prev[5] + prev[6]) / 3, d, _share_long(prev[2] if prev[2] else row[2]))
        elif d < 0:
            book.scale(min(1.0, (row[1] + book.gone) / prev[1]))
    book.gone = book.cross(row[4], row[5])


def run(rows, start, end, snap_every=None, on_snap=None):
    """Walks rows[start:end] from an empty book; on_snap(book, row) after every snap_every-th hour and the last."""
    book = Book()
    prev = None
    for i in range(start, end):
        step(book, prev, rows[i])
        prev = rows[i]
        if on_snap and ((snap_every and (i - start + 1) % snap_every == 0) or i == end - 1):
            on_snap(book, rows[i])
    return book


def _grid(price, rng, n=N_ROWS):
    lo, hi = price * (1 - rng), price * (1 + rng)
    return lo, hi, (hi - lo) / n


def window_map(rows, coin, hours, per_col):
    """The heat map of the last `hours` hours: {"lo", "hi", "t" (column end times), "px" (closes), "m" (N_ROWS x cols
    characters, row 0 the lowest price), "mx" (USD of a "z" cell), "up" / "dn" (the 3 largest pools above / below:
    [price, usd, distance]), "imb", "n_h"}; None with too little data."""
    if len(rows) < 3:
        return None
    end = len(rows)
    start = max(0, end - hours)
    # the 24 h of a gap (an hour without open interest) keep the map honest: n_h says how much it saw
    price = rows[-1][6]
    rng = RANGE[coin]
    lo, hi, st = _grid(price, rng)
    cols, ts, px = [], [], []

    def snap(book, row):
        cell = [0.0] * N_ROWS
        for p, u, _s in book.levels():
            if lo <= p < hi:
                cell[int((p - lo) / st)] += u
        cols.append(cell)
        ts.append(row[0] + H)
        px.append(row[6])
    book = run(rows, start, end, per_col, snap)
    mx = max((v for c in cols for v in c), default=0.0)
    chars = []
    for r in range(N_ROWS):
        chars.append("".join(Q[min(35, int(math.ceil(c[r] / mx * 35)))] if mx > 0 and c[r] > 0 else "0" for c in cols))
    last = cols[-1] if cols else [0.0] * N_ROWS
    mid = [lo + (r + 0.5) * st for r in range(N_ROWS)]
    up = sorted(((mid[r], last[r]) for r in range(N_ROWS) if mid[r] > price and last[r] > 0), key=lambda x: -x[1])[:3]
    dn = sorted(((mid[r], last[r]) for r in range(N_ROWS) if mid[r] < price and last[r] > 0), key=lambda x: -x[1])[:3]
    return {"lo": lo, "hi": hi, "t": ts, "px": px, "m": chars, "mx": mx,
            "up": [[round(p, 6), round(u), round(p / price - 1, 4)] for p, u in up],
            "dn": [[round(p, 6), round(u), round(p / price - 1, 4)] for p, u in dn],
            "imb": imbalance(book.levels(), price, IMB_RANGE[coin]), "n_h": end - start,
            "n_oi": sum(1 for r in rows[start:end] if r[1])}


def imbalance(levels, price, rng):
    """(USD above - USD below) / (both) within +- rng of the price; None without pools."""
    up = sum(u for p, u, s in levels if s > 0 and price < p <= price * (1 + rng))
    dn = sum(u for p, u, s in levels if s < 0 and price * (1 - rng) <= p < price)
    return round((up - dn) / (up + dn), 4) if up + dn > 0 else None


def maps(con, now):
    """{"ts", "coins": {coin: {"price", "hour", "win": {key: window_map}}}} of the stored hours."""
    out = {"ts": int(now), "coins": {}}
    for coin in SYMS:
        rows = load(con, coin, since=int(now) - 32 * D)
        if len(rows) < 3:
            continue
        win = {}
        for key, hours, per in WINDOWS:
            m = window_map(rows, coin, hours, per)
            if m:
                win[key] = m
        out["coins"][coin] = {"price": rows[-1][6], "hour": rows[-1][0], "win": win}
    return out


# ---------- "where the price went": the history test --------------------------------------------------------------------

def _biggest(levels, price, rng, side):
    """(price, usd) of the 0.5 % log bin with the most USD on one side (+1 above, -1 below) within rng."""
    bins = {}
    for p, u, s in levels:
        if s != side or not (price * (1 - rng) <= p <= price * (1 + rng)):
            continue
        k = int(math.floor(math.log(p / price) / TEST_BIN))
        a = bins.setdefault(k, [0.0, 0.0])
        a[0] += u
        a[1] += u * p
    if not bins:
        return None
    k, (u, pu) = max(bins.items(), key=lambda kv: kv[1][0])
    return (pu / u, u) if u > 0 else None


def samples(rows, coin, window=TEST_WINDOW_H, every=TEST_STEP_H, horizon=HORIZON_H):
    """[{"t", "big" (+1 / -1), "hit" (+1 / -1 / 0 none / None tie), "p_big" (the random-walk chance), "imb",
    "f24", "f72"}] every `every` hours of the history (hours on a multiple of `every` since the epoch)."""
    out = []
    idx = {r[0]: i for i, r in enumerate(rows)}
    rng, irng = TEST_RANGE[coin], IMB_RANGE[coin]
    for i in range(window, len(rows)):
        t = rows[i][0]                      # the sample's time: the start of hour i (rows[:i] are known)
        if t % (every * H):
            continue
        if rows[i - window][0] != t - window * H:   # a gap in the window: skip the sample
            continue
        book = run(rows, i - window, i)
        price = rows[i - 1][6]
        lv = book.levels()
        a, b = _biggest(lv, price, rng, 1), _biggest(lv, price, rng, -1)
        s = {"t": t, "imb": imbalance(lv, price, irng), "big": None, "hit": None, "p_big": None}
        for k, key in ((24, "f24"), (72, "f72")):
            j = idx.get(t + (k - 1) * H)
            s[key] = math.log(rows[j][6] / price) if j is not None else None
        if a and b:
            s["big"] = 1 if a[1] >= b[1] else -1
            du, dd = math.log(a[0] / price), math.log(price / b[0])
            p_up = dd / (du + dd) if du + dd > 0 else 0.5
            s["p_big"] = p_up if s["big"] > 0 else 1 - p_up
            hit = 0
            for k in range(horizon):
                j = idx.get(t + k * H)
                if j is None:
                    hit = None
                    break
                up, dn = rows[j][4] >= a[0], rows[j][5] <= b[0]
                if up and dn:
                    hit = None
                    break
                if up or dn:
                    hit = 1 if up else -1
                    break
            s["hit"] = hit
        out.append(s)
    return out


def test(rows, coin, b=1000):
    """The summary of samples(): the share of decided samples where the price reached the bigger pool first, the share
    a random walk would give, the difference with a 99 % block-bootstrap interval and both halves; the rank correlation
    of the imbalance with the next 24 h and 72 h; the daily imbalance for the correlation table."""
    from makrosit import korelacije as K
    ss = samples(rows, coin)
    dec = [s for s in ss if s["big"] is not None and s["hit"] in (1, -1)]
    out = {"n_samples": len(ss), "n": len(dec), "first": rows[0][0] if rows else None,
           "last": rows[-1][0] if rows else None, "robust": False}
    if len(dec) >= TEST_MIN:
        hits = [1.0 if s["hit"] == s["big"] else 0.0 for s in dec]
        exp = [s["p_big"] for s in dec]
        out["share"] = sum(hits) / len(hits)
        out["expected"] = sum(exp) / len(exp)
        diff = [h - e for h, e in zip(hits, exp)]
        out["diff"] = sum(diff) / len(diff)
        ci = K.boot_ci(lambda ix: sum(diff[i] for i in ix) / len(ix), len(diff), b=b, block=TEST_BLOCK)
        half = len(diff) // 2
        h1, h2 = sum(diff[:half]) / max(1, half), sum(diff[half:]) / max(1, len(diff) - half)
        out.update(lo=ci[0] if ci else None, hi=ci[1] if ci else None, h1=h1, h2=h2)
        out["robust"] = bool(ci and (ci[0] > 0 or ci[1] < 0) and (h1 > 0) == (out["diff"] > 0) == (h2 > 0))
    for key in ("f24", "f72"):
        pts = [(s["imb"], s[key]) for s in ss if s["imb"] is not None and s[key] is not None]
        r = {"n": len(pts), "rho": None, "robust": False}
        if len(pts) >= TEST_MIN:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            rho = K.spearman(xs, ys)
            ci = K.boot_ci(lambda ix: K.spearman([xs[i] for i in ix], [ys[i] for i in ix]), len(pts), b=b,
                           block=TEST_BLOCK)
            half = len(pts) // 2
            h1, h2 = K.spearman(xs[:half], ys[:half]), K.spearman(xs[half:], ys[half:])
            r.update(rho=rho, lo=ci[0] if ci else None, hi=ci[1] if ci else None)
            r["robust"] = bool(rho is not None and ci and (ci[0] > 0 or ci[1] < 0) and h1 is not None
                               and h2 is not None and (h1 > 0) == (rho > 0) == (h2 > 0))
        out[f"imb_{key}"] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}
    out["daily_imb"] = [(s["t"] - D, s["imb"]) for s in ss if s["t"] % D == 0 and s["imb"] is not None]
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out.items()}


def tests(con, b=1000):
    """{coin: test()} over the whole stored history."""
    ensure(con)
    return {coin: test(load(con, coin), coin, b=b) for coin in SYMS}


# ---------- the collector's sources ------------------------------------------------------------------------------------

def src_oi(now, con, get=None):
    """Hourly, one request: BTC's open interest (table lk_h), all that is still read of this module while the map is off."""
    ensure(con)
    pts = [p for p in _oi(get or C._json, SYMS["BTC"]) if p[1]]
    if not pts:
        raise ValueError("prazno")
    put_oi(con, "BTC", pts)
    con.commit()
    return {"n": len(pts), "hour": pts[-1][0]}


def src_likv(now, con):
    """Hourly: the live hours, then up to FILES_PER_PASS archive files, then the maps (stored in kv "likv_karta"; the
    snap row keeps only the summary)."""
    errs = live(con, now)
    bf = backfill(con, now)
    mp = maps(con, now)
    con.execute("INSERT OR REPLACE INTO kv VALUES ('likv_karta', ?)", (json.dumps(mp, separators=(",", ":")),))
    con.commit()
    if not mp["coins"]:
        raise ValueError("još nema sati za kartu" + (f" ({'; '.join(errs)})" if errs else ""))
    summ = {c: {"price": v["price"], "hour": v["hour"],
                "win": {k: {"up": w["up"][:1], "dn": w["dn"][:1], "imb": w["imb"], "n_h": w["n_h"]}
                        for k, w in v["win"].items()}} for c, v in mp["coins"].items()}
    return {"coins": summ, "backfill": bf, "errs": errs}


def src_likv_test(now, con):
    """Nightly: the history test (a few seconds of CPU a coin)."""
    return {"tests": tests(con), "hours": {c: con.execute("SELECT COUNT(*) FROM lk_h WHERE sym = ? AND c IS NOT NULL",
                                                          (c,)).fetchone()[0] for c in SYMS}}
