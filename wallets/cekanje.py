"""Čekanje pada (22.12.2026., vlasnik: "da, napravi mjerenje"): if we are 30 s late anyway, does it pay to wait until
the price falls below the entry of the wallet or influencer we follow, and to take THAT as the buy signal?

Measurement only: local databases, read-only; no network, no paid call, no AI; nothing that trades reads the result.
Everything below was fixed before the first result (the rules of 22.12.); the numbers must not be tuned after it.

Signals   every tracked wallet's first buy while it holds none (kopirljivost.iter_wallet_signals) and every
          influencer's first call of a token (no Telegram), at least MATURE_S old, so every cell below has had its time
His entry the wallet's own fill (SOL per token) when known and the series is in SOL; else the first stored price within
          60 s of his buy; for a call the stored price nearest the post, within 60 s
Arms      A   buy now: the first point at or after signal + 30 s, at most 60 s later (kopirljivost's entry of that day)
          B   wait: from signal + 30 s, at most W, for the first point at or below his entry x (1 - d)
          C   as B, only when raspon.db had WRITTEN a live range before the signal, and the price is in its lower
              third when the level is touched (the range must still be known as live then)
          D   as C, and the wallet has not sold before our fill (wallets only)
          side rows, never deciding: "B_drzi" (B and the wallet has not sold yet), "R" (C with the ranges as computed
          afterwards from older candles: nobody knew them then, and only later midcaps have them)
          W = 6 h (1 h, 24 h beside it), d = 0 % (3 %, 10 % beside it); only 6 h / 0 % decides
Fill      a touch counts when the NEXT stored point is also at or under the level (no one-print wick) and so is the
          first point 30 s or more after the touch (our delay). Price = the level itself: the touching print is at or
          under it and we never fill better than the level. A touch (confirmed the same way) on arm A's own print:
          there is nothing to wait for, so the buy IS arm A's, at its price (settled 22.12., before any result). "stvarna": the same at the print 30 s later, a side number
Unknown   a hole of more than COVER_S without a stored price that starts before the fill or before the end of W: "ne zna
          se", counted apart, never "did not come back". The per-signal number and the paired difference use only the
          signals seen over the whole of W, bought or not: else a dip seen before a hole would count and a run-away not
Exits     glavni: a wallet's first sale + 30 s (sold already before our fill: out 30 s after it), a call's fixed exit
          fiksni: +15 % / -20 % / 1 h (kopirljivost's own, a target reached by one print counts);  zajednicki: +15 % /
          -20 % / 24 h, the same for every arm and source, the target only when the next print holds it too
          he never sold: marked at the last print, "otvoreno"; that print more than COVER_S old = the exit has no price
Cost      trade/cost.round_trip as in kopirljivost, never under 3 %; an exit never takes out more than half the pool
30k       known to be under 30k $ at arm A's entry: out of every arm, counted; at a later arm's fill: out of that arm
Counting  per signal: every wallet's buy counts, the interval's clusters (token x UTC day) hold duplicates together
Newer     the last 40 % of the days with measured signals. Verdict of an arm ("radi" / "ne radi" / "premalo podataka")
          on all sources together, on the newer part only: 100 bought, 20 days, 30 tokens, the 90 % interval of the
          mean above zero, the mean without the best trade above zero, and the paired difference to A over the arm's
          measured signals (not bought = 0) with its interval above zero
          Made stricter on 22.12., still before any result: the mean without the best TOKEN above zero as well (one
          token many wallets buy for weeks is not a rule), and "radi" must survive the strict reading (an exit without a
          price = a total loss, a signal with a hole = not bought), else what we could not see decides: "premalo podataka"
          The same day, the other way round, also before any result: the seen signals leave out every token that went
          quiet within W, even one bought and sold with a known result. So "ne radi" because of the difference needs both
          readings not above zero, and at least 100 signals in the seen one; else "premalo podataka"
          An exit without a price is booked as a total loss only against "radi". "ne radi" because of the difference also
          needs the signals with a known outcome (nothing assumed) not above zero
Copyable  sources whose arm A trades CLOSED before the newer part give kopirljivost.stats "kopirljivo"; shown beside

25.12.2026. (vlasnik: "Na njima ne kupujemo, ne učimo ništa"), after the first results and not a tuning of any number above:
signals made when the health rule had ALREADY found the token unhealthy (kvaliteta/zdravlje.py) are left out of every arm,
A included (stored: van=1). A signal from before that verdict stays, or the losses would leave the measurement afterwards.

cekanje.db (CEKANJE_DB, else DATA_DIR): signali (one row a signal), ulazi (one row a fill), izvori, tokeni, kv. A measured
signal is kept when a later pass finds its dense prices already deleted (snapshots live 3-14 days), so weekly passes
add up. cekanje.json next to it holds the full result (no addresses).

    python3 run_wallets.py cekanje           the last result's lines
    python3 run_wallets.py cekanje --job     run_sched.py's nightly look: 01-06 Zagreb, heavy lock, when due
    python3 run_wallets.py cekanje --force   a pass now, by hand (01-05:45 Zagreb only, takes the heavy lock)

A pass is cut by BUDGET_S, by 05:45 or by MEM_MB; the tokens go in a fixed pseudo-random order, so a cut pass reports
the tokens done as a fair sample ("djelomično") and the next night goes on from there on the same window. Nightly until
one pass is complete, then weekly. Every complete pass is one more look at the same question: the log counts them.
A source database that is configured but cannot be read: nothing is measured that night (else its signals would be
stored for good as "no range known").
"""
import array
import bisect
import json
import math
import operator
import os
import sqlite3
import statistics
import time
import zlib

from wallets import kopija, kopirljivost as K

PREFIX = "čekanje pada: "
VERSION = 1
D, H = 86400, 3600
DELAY = 30
WAITS = (6 * H, H, 24 * H)       # the first one decides
DROPS = (0.0, 0.03, 0.10)        # the first one decides
MAX_DAYS = K.MAX_DAYS
MATURE_S = 48 * H + 900          # the longest wait + the longest exit
TOL_S = 60                       # fixed with the rules of 22.12. (kopirljivost's own follows the pace of our price rows since 28.12.)
COVER_S = 1800                   # a longer hole between two stored prices = we do not know what happened
CONFIRM_GAP_S = kopija.EXIT_GAP_S   # the confirming print at most this much after touch + 30 s
USD_AGE_S = 900                  # the range is in USD: the USD price at a touch may be this old (one 15-min candle)
HOLD_COMMON_S = 24 * H
MIN_BOUGHT, MIN_DAYS, MIN_TOKENS = 100, 20, 30
BUDGET_S = int(os.environ.get("CEKANJE_BUDGET_S", "900"))   # of heavy lane a, the report included
REPORT_S = 120                   # of it kept for the report
MEM_MB = float(os.environ.get("CEKANJE_MEM_MB", "500"))
CHUNK = int(os.environ.get("CEKANJE_CHUNK", "3000"))   # tokens whose swap prints are in memory at once
CHUNK_MIN = 50                   # a chunk that does not fit in MEM_MB is halved down to this
RESUME_S = 6 * D                 # an unfinished pass older than this starts over on a fresh window
WEEK_S = int(6.5 * D)
TRIES = 2                        # starts a night (one killed by the watchdog is tried again): at most 2 x BUDGET_S of the lane
STOP = (5, 45)                   # Zagreb: every pass ends by then
B_BOOT = 500
EXITS = ("glavni", "fiksni", "zajednicki")
RADI, NE, MALO = "radi", "ne radi", "premalo podataka"
S_OK, S_MISSED, S_UNDER = 1, 2, 3
F_UNDER, F_NOEXIT = 1, 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS izvori (sid INTEGER PRIMARY KEY, vrsta INTEGER, izvor TEXT, prolaz INTEGER, UNIQUE (vrsta, izvor));
CREATE TABLE IF NOT EXISTS tokeni (tid INTEGER PRIMARY KEY, mint TEXT UNIQUE, red INTEGER);
CREATE INDEX IF NOT EXISTS tokeni_red ON tokeni (red, mint);
CREATE TABLE IF NOT EXISTS signali (tid INTEGER, t0 INTEGER, sid INTEGER, px0 REAL, sell_ts INTEGER, sell_px REAL,
    van INTEGER DEFAULT 0, kon INTEGER DEFAULT 0, st INTEGER DEFAULT 0, usd INTEGER, mc REAL, trosak REAL, lag INTEGER,
    e REAL, ag REAL, af REAL, az REAL, out_ts INTEGER, kraj INTEGER, c_ok INTEGER, r_ok INTEGER,
    nep0 INTEGER, nep1 INTEGER, nep2 INTEGER, nepr INTEGER,
    PRIMARY KEY (tid, t0, sid)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS signali_izvor ON signali (sid, t0);
CREATE TABLE IF NOT EXISTS ulazi (tid INTEGER, t0 INTEGER, sid INTEGER, krak TEXT, pad INTEGER, lag INTEGER, ts INTEGER,
    g REAL, f REAL, z REAL, stv REAL, fl INTEGER, e REAL, trosak REAL, px REAL, PRIMARY KEY (tid, t0, sid, krak, pad)) WITHOUT ROWID;
"""
RESULT = ("st", "usd", "mc", "trosak", "lag", "e", "ag", "af", "az", "out_ts", "kraj", "c_ok", "r_ok", "nep0", "nep1", "nep2",
          "nepr", "kon")


def db_path():
    if os.environ.get("CEKANJE_DB"):
        return os.environ["CEKANJE_DB"]
    return os.path.join(os.path.dirname(os.path.abspath(K.db_path())), "cekanje.db")


def json_path(path=None):
    return os.path.splitext(path or db_path())[0] + ".json"


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    con.execute("PRAGMA cache_size=-16000")
    con.commit()
    return con


def paths(p=None):
    out = kopija.paths(p)
    if "raspon" not in out:
        from raspon import store
        out["raspon"] = store.db_path()
    return out


# ---------- one signal ----------------------------------------------------------------------------------------------------

def his_entry(ser, usd, call, t0, px0):
    """(his entry in the series' unit, the time it was known), or None (see "His entry" above)."""
    if not call and not usd and px0 and px0 > 0:
        return px0, t0
    i = bisect.bisect_left(ser.ts, t0)
    near = [j for j in ((i - 1, i) if call else (i,)) if 0 <= j < len(ser.ts) and abs(ser.ts[j] - t0) <= TOL_S]
    if not near:
        return None
    j = min(near, key=lambda k: (abs(ser.ts[k] - t0), k))
    return ser.px[j], max(t0, ser.ts[j])


def covered(ser, i0, start, w):
    """How many seconds after `start` the stored prices follow without a hole of more than COVER_S (at most w)."""
    ts, end = ser.ts, start + w
    i1 = bisect.bisect_right(ts, end)
    pts = [start, *ts[i0:i1], end]
    gaps = list(map(operator.sub, pts[1:], pts))
    if max(gaps) <= COVER_S:
        return w
    return pts[next(k for k, g in enumerate(gaps) if g > COVER_S)] - start


def touches(ser, i0, start, w, level, now=None):
    """Yields (k, m): print k touched the level, the next print and the first one at least DELAY later (m, our fill)
    are still at or under it. k at most w after `start`. now: arm A's print; a touch on it is arm A's own buy, (now, now)."""
    ts, px = ser.ts, ser.px
    i1 = bisect.bisect_right(ts, start + w)
    lim = level * (1 + 1e-9)
    if i0 >= i1 or min(px[i0:i1]) > lim:
        return
    for k in range(i0, i1):
        if px[k] <= lim and k + 1 < len(ts) and px[k + 1] <= lim:
            m = bisect.bisect_left(ts, ts[k] + DELAY)
            if m < len(ts) and ts[m] - ts[k] - DELAY <= CONFIRM_GAP_S and px[m] <= lim:
                yield k, now if k == now else m


def range_known(eps, t0):
    """The range the tool had already written down and believed live at t0, or None. eps: raspon episodes
    (od_ts, do_ts, lo, hi, upisano_ts, zatvoreno_ts)."""
    ok = [e for e in eps if e[4] is not None and max(e[0], e[4]) <= t0 and (e[5] is None or e[5] > t0)]
    return max(ok, key=lambda e: e[0]) if ok else None


def range_later(eps, t0):
    """The range live at t0 as the candles say it afterwards (side row R)."""
    ok = [e for e in eps if e[0] <= t0 and (e[1] is None or e[1] > t0)]
    return max(ok, key=lambda e: e[0]) if ok else None


def usd_at(ser, usd, tok, k):
    """The token's USD price known at print k: the print itself, or the newest USD point at most USD_AGE_S old."""
    if usd:
        return ser.px[k]
    u = tok["usd"]
    j = bisect.bisect_right(u.ts, ser.ts[k]) - 1
    return u.px[j] if j >= 0 and ser.ts[k] - u.ts[j] <= USD_AGE_S else None


def range_fill(ser, usd, tok, i0, start, w, level, rng, dead, now=None):
    """((k, m) or None, unknown): the first touch with the price in the lower third of the range. dead: the index in
    `rng` of the moment after which the range is over. unknown: how long after `start` a touch whose USD price we do not
    have came first, else None (a wait that ends before it is still known)."""
    lo, hi = rng[2], rng[3]
    for k, m in touches(ser, i0, start, w, level, now):
        if rng[dead] is not None and ser.ts[k] >= rng[dead]:
            break
        u = usd_at(ser, usd, tok, k)
        if u is None:
            return None, ser.ts[k] - start
        if lo <= u <= lo + (hi - lo) / 3:
            return (k, m), None
    return None, None


class Token:
    """What one token's signals are priced with."""

    def __init__(self, mint, tok, eps, hi, sol_usd, fee=None):
        self.mint, self.tok, self.eps, self.hi, self.sol_usd, self.fee = mint, tok, eps, hi, sol_usd, fee


def _net(T, ser, kind, sol_usd, e_px, s, rt, liq, supply):
    """The net return of simulate()'s / simulate_call()'s trade `s` bought at e_px; None = the exit has no price."""
    from wallets import rang
    j, x = s.get("_j"), s.get("x_px")
    if x is None or j is None:
        return None
    # an isolated print far ABOVE its neighbours is no price; one far below stays: a token that died after our buy may
    # well have one last print, and dropping it would hide the loss
    if ser.px[j] > e_px and kopija.isolated(ser.px, j):
        return None
    if supply and x * supply * (sol_usd if kind == "sol" else 1.0) > kopija.MC_MAX:
        return None
    gross = x / e_px - 1
    pool = kopija.liq_near(T.tok["liq"], s.get("out_ts") or ser.ts[j])
    if pool is None and rang.is_pump(T.mint) and sol_usd:
        pool = rang.pool_liq_usd((x if kind == "sol" else x / sol_usd) * rang.PUMP_SUPPLY, sol_usd)
    pool = pool or liq
    if pool and sol_usd:
        gross = min(gross, pool / 2 / (K.SIZE_SOL * sol_usd) - 1)
    return gross - rt


def his_sale(ser, hi, ts_in, sell_ts):
    """kopija.simulate's rule "on" for a buy filled at `ts_in` whose own print need not be in the series any more: his
    first sale + DELAY (sold already: DELAY after our fill). Not sold by `hi`: the last print, when it is fresh."""
    if sell_ts is not None:
        sell_ts = max(sell_ts, ts_in) if sell_ts + DELAY <= ts_in else sell_ts
    is_open = sell_ts is None or sell_ts + DELAY > hi
    out = hi if is_open else sell_ts + DELAY
    if is_open:
        j = bisect.bisect_right(ser.ts, hi) - 1
        j = j if j >= 0 and hi - ser.ts[j] <= COVER_S else None   # an old last print: nobody could sell at it
    else:
        j = ser.first_from(out, K.EXIT_GAP_S)
    if j is not None and ser.ts[j] <= ts_in:
        j = None
    return {"_j": j, "x_px": None if j is None else ser.px[j], "out_ts": out, "open": is_open}


def _exits(T, ser, kind, sol_usd, call, sell_ts, et, gap, i, e_px, rt, liq, supply):
    """([glavni, fiksni, zajednicki] net returns, out_ts of the main exit, still open) of an entry at e_px on print i,
    ordered at et."""
    fast = K.simulate_call(et - DELAY, DELAY, ser, T.hi, tol=gap, e_px=e_px)
    day = K.simulate_call(et - DELAY, DELAY, ser, T.hi, hold=HOLD_COMMON_S, tol=gap, e_px=e_px, confirm=True)
    f, z = (_net(T, ser, kind, sol_usd, e_px, s, rt, liq, supply) for s in (fast, day))
    if call:
        return [f, f, z], (ser.ts[fast["_j"]] if fast["_j"] is not None else et + K.CALL_HOLD_S), False
    s = his_sale(ser, T.hi, ser.ts[i], sell_ts)
    return [_net(T, ser, kind, sol_usd, e_px, s, rt, liq, supply), f, z], s["out_ts"], s["open"]


def _entry(T, kind, e_px, ts, sol_usd):
    """(cost, market cap or None, liquidity, supply) of an entry at e_px."""
    from trade import cost
    liq, mc, supply = kopija.entry_liq_mc(T.mint, kind, e_px, ts, T.tok, sol_usd)
    return max(K.RT_FLOOR, cost.round_trip(K.SIZE_SOL * sol_usd, liq, T.fee)), mc, liq, supply


def measure(T, call, t0, px0, sell_ts):
    """One signal on every arm: ({signali column: value}, [ulazi row without its key]). The SOL prints first; the USD
    series when they cannot price the entry, or lose sight of the token before the main wait is decided."""
    best = None
    for kind in ("sol", "usd"):
        r = _measure(T, kind, call, t0, px0, sell_ts)
        if r is None:
            continue
        known = r[0]["st"] == S_UNDER or r[0]["kraj"] >= WAITS[0] or any(
            u[0] == "B" and u[1] == 0 and u[2] <= WAITS[0] for u in r[1])
        if best is None or (known and r[0]["st"] == S_OK):
            best = r
        if known:
            break
    return best or ({"st": S_MISSED, "kon": 0}, [])


def _measure(T, kind, call, t0, px0, sell_ts):
    ser, usd, start = T.tok[kind], kind == "usd", t0 + DELAY
    i = ser.first_from(start, TOL_S)
    his = his_entry(ser, usd, call, t0, px0)
    if i is None or his is None or kopija.isolated(ser.px, i):
        return None
    level0, known_ts = his
    e = ser.px[i]
    sol_usd = T.sol_usd(start)
    if max(e / level0, level0 / e) > kopija.SLIP_X:
        return None                               # two prices of one token that cannot both be right
    rt, mc, liq, supply = _entry(T, kind, e, start, sol_usd)
    if supply and e * supply * (1.0 if usd else sol_usd) > kopija.MC_MAX:
        return None
    if mc is not None and mc < K.MIN_MC:
        return {"st": S_UNDER, "usd": int(usd), "mc": mc, "kon": 1}, []
    a, out_ts, is_open = _exits(T, ser, kind, sol_usd, call, sell_ts, start, TOL_S, i, e, rt, liq, supply)
    known, later = range_known(T.eps, t0), range_later(T.eps, t0)
    i0 = max(i, bisect.bisect_left(ser.ts, known_ts))
    now = i if i0 == i else None                  # his entry is known when arm A buys
    kraj = covered(ser, i0, start, max(WAITS))
    row = {"st": S_OK, "usd": int(usd), "mc": mc, "trosak": rt, "lag": ser.ts[i] - t0, "e": e, "ag": a[0], "af": a[1],
           "az": a[2], "out_ts": out_ts, "kraj": kraj, "c_ok": int(known is not None), "r_ok": int(later is not None),
           "kon": int(not is_open)}
    fills = []
    for n, d in enumerate(DROPS):
        level = level0 * (1 - d)
        got = {"B": next(touches(ser, i0, start, kraj, level, now), None)}
        if known:
            got["C"], row[f"nep{n}"] = range_fill(ser, usd, T.tok, i0, start, kraj, level, known, 5, now)
        if later and n == 0:
            got["R"], row["nepr"] = range_fill(ser, usd, T.tok, i0, start, kraj, level, later, 1, now)
        done = {}
        for krak, km in got.items():
            if km is None:
                continue
            if km not in done:
                done[km] = (ser.ts[i], *a, a[0], F_NOEXIT if a[0] is None else 0, e, rt, e) if km[1] == i else _fill(T, ser, kind, sol_usd, call, sell_ts, km[1], level)
            fills.append((krak, n, ser.ts[km[0]] - start, *done[km]))
    return row, fills


def _fill(T, ser, kind, sol_usd, call, sell_ts, m, level):
    """(ts, glavni, fiksni, zajednicki, "stvarna" glavni, flag, level, cost, the print's own price) of a buy at `level`
    on print m."""
    ts, px = ser.ts[m], ser.px[m]
    rt, mc, liq, supply = _entry(T, kind, level, ts, sol_usd)
    if mc is not None and mc < K.MIN_MC:
        return ts, None, None, None, None, F_UNDER, level, rt, px
    x = _exits(T, ser, kind, sol_usd, call, sell_ts, ts, 0, m, level, rt, liq, supply)[0]
    real = _exits(T, ser, kind, sol_usd, call, sell_ts, ts, 0, m, px, rt, liq, supply)[0][0]
    return ts, x[0], x[1], x[2], real, F_NOEXIT if x[0] is None else 0, level, rt, px


# ---------- the pass --------------------------------------------------------------------------------------------------------

def _source(con, vrsta, name):
    con.execute("INSERT OR IGNORE INTO izvori (vrsta, izvor) VALUES (?,?)", (vrsta, name))
    return con.execute("SELECT sid FROM izvori WHERE vrsta=? AND izvor=?", (vrsta, name)).fetchone()[0]


def _put_signals(con, vrsta, name, sigs, lo, hi):
    """One source's signals [(mint, t0, px0, sell_ts, sell_px)] into signali. A stored one it no longer has gets
    van=1 (his older trades arrived, so it was not a first buy); a changed first sale is measured again. A stored one
    from before his oldest trade we still have (the webhook table keeps 14 days) stays, and a "first buy" while he still
    held that one is only an addition to it: it is not a signal, and its sale is the stored one's."""
    sid = _source(con, vrsta, name)
    have = {(t, a): (s, v) for t, a, s, v in con.execute(
        "SELECT tid, t0, sell_ts, van FROM signali WHERE sid=? AND t0 BETWEEN ? AND ?", (sid, lo, hi))}
    first = min((s[1] for s in sigs), default=hi)     # before it his trades may simply be gone (retention): kept
    held = {}
    for t, a, s in con.execute("SELECT tid, t0, sell_ts FROM signali WHERE sid=? AND t0 < ? AND van=0 AND (sell_ts IS NULL OR "
                               "sell_ts > ?) ORDER BY t0", (sid, first, first)):
        held[t] = (a, s)
    for mint, t0, px0, sell_ts, sell_px in sigs:
        con.execute("INSERT OR IGNORE INTO tokeni (mint, red) VALUES (?,?)", (mint, zlib.crc32(mint.encode())))
        tid = con.execute("SELECT tid FROM tokeni WHERE mint=?", (mint,)).fetchone()[0]
        old = have.pop((tid, t0), None)
        was = held.get(tid)
        if old is None and was and (was[1] is None or was[1] > t0):
            if sell_ts is not None and was[1] is None:
                con.execute("UPDATE signali SET sell_ts=?, sell_px=?, kon=0 WHERE tid=? AND t0=? AND sid=?",
                            (sell_ts, sell_px, tid, was[0], sid))
                held[tid] = (was[0], sell_ts)
        elif old is None:
            con.execute("INSERT OR IGNORE INTO signali (tid, t0, sid, px0, sell_ts, sell_px) VALUES (?,?,?,?,?,?)",
                        (tid, t0, sid, px0, sell_ts, sell_px))
        elif old != (sell_ts, 0):
            con.execute("UPDATE signali SET px0=?, sell_ts=?, sell_px=?, van=0, kon=0 WHERE tid=? AND t0=? AND sid=?",
                        (px0, sell_ts, sell_px, tid, t0, sid))
    con.executemany("UPDATE signali SET van=1 WHERE tid=? AND t0=? AND sid=?",
                    [(t, a, sid) for t, a in have if a >= first])
    con.execute("UPDATE izvori SET prolaz=? WHERE sid=?", (hi, sid))


def _collect(con, p, lo, hi, stop):
    """Every signal of [lo, hi - MATURE_S] into signali; False when cut (the sources done are not read again)."""
    top = hi - MATURE_S
    done = {w for (w,) in con.execute("SELECT izvor FROM izvori WHERE vrsta=0 AND prolaz=?", (hi,))}
    for n, (w, eps) in enumerate(K.iter_wallet_signals(p, lo, hi, done)):
        _put_signals(con, 0, w, [(m, t0, px0, st, sp) for m, t0, px0, st, sp, _r in eps if t0 <= top], lo, hi)
        if n % 50 == 49:
            con.commit()
            if stop():
                return False
    con.commit()
    for h, lst in K.call_signals(p, 0, hi).items():   # from the beginning: the first call ever, not in the window
        _put_signals(con, 1, h, [(m, t0, None, None, None) for m, t0 in lst if lo <= t0 <= top], lo, hi)
    from kvaliteta import zdravlje   # 25.12.: also of a source that has no other signal left, so was not read above
    con.executemany("UPDATE signali SET van=1 WHERE van=0 AND t0>=? AND tid=(SELECT tid FROM tokeni WHERE mint=?)",
                    [(od, m) for m, od in zdravlje.nezdrav_od().items()])
    con.commit()
    return True


EPIZODE = ("SELECT e.od_ts, e.do_ts, e.lo, e.hi, e.upisano_ts, e.zatvoreno_ts FROM epizode e JOIN tokeni t ON t.tid = e.tid "
           "WHERE t.mint = ? AND e.hi > e.lo AND e.lo > 0")
# what the pass reads of each source; the last value: the server may lack that file or table (a source never set up)
SOURCES = (("wallets", "trgovine novčanika", ("SELECT wallet, scored_at FROM wallets LIMIT 1",
                                              "SELECT wallet, sig, ts, mint, tokens, sol, kind FROM wallet_trades LIMIT 1"), False),
           ("raspon", "rasponi", (EPIZODE.replace("?", "''"),), False),
           ("kol", "pozivi", ("SELECT handle, token, ts, kind FROM calls LIMIT 1",), False),
           ("midcap", "cijene midcapova", ("SELECT id, mint, mcap FROM tokens LIMIT 1", "SELECT id, ts, px, liq, mc FROM snap LIMIT 1",
                                           "SELECT token, ts, o, c FROM c15 LIMIT 1"), False),
           ("hype", "javljene trgovine", ("SELECT wallet, ts, mint, side, sol FROM chain_trades LIMIT 1",), True),
           ("insajderi", "insajderi", ("SELECT wallet FROM i2_smart LIMIT 1",), True))


def unreadable(p):
    """The first configured source the pass could not read, in words; None when all can be read. kopija._q turns every
    database error into "no rows", which here would be stored for good."""
    for key, name, sqls, optional in SOURCES:
        path = p.get(key)
        if not path or (optional and not (os.path.exists(path) and os.path.getsize(path))):
            continue
        con = kopija._ro(path)
        if con is None:
            return name
        try:
            for q in sqls:
                con.execute(q).fetchall()
        except sqlite3.Error as e:
            if not (optional and "no such table" in str(e)):
                return name
        finally:
            con.close()
    return None


def _store(con, key, row, fills):
    con.execute(f"UPDATE signali SET {', '.join(c + '=?' for c in RESULT)} WHERE tid=? AND t0=? AND sid=?",
                (*(row.get(c) for c in RESULT), *key))
    con.execute("DELETE FROM ulazi WHERE tid=? AND t0=? AND sid=?", key)
    con.executemany(f"INSERT INTO ulazi VALUES ({','.join('?' * 15)})", [(*key, *f) for f in fills])


def _again(con, T, key, usd, lag, e, rt, sell_ts):
    """An already measured signal he had not sold: the entries stay as measured, only his exit is read again."""
    kind, t0 = "usd" if usd else "sol", key[1]
    ser, sol_usd = T.tok[kind], T.sol_usd(t0 + DELAY)

    def net(ts_in, asked, price, level, cost_):
        s = his_sale(ser, T.hi, ts_in, sell_ts)
        _rt, _mc, liq, supply = _entry(T, kind, level, asked, sol_usd)
        return _net(T, ser, kind, sol_usd, price, s, cost_, liq, supply), s
    ag, s = net(t0 + lag, t0 + DELAY, e, e, rt)
    con.execute("UPDATE signali SET ag=?, out_ts=?, kon=? WHERE tid=? AND t0=? AND sid=?",
                (ag, s["out_ts"], int(not s["open"]), *key))
    for krak, pad, ts, level, cost_, px in con.execute("SELECT krak, pad, ts, e, trosak, px FROM ulazi WHERE tid=? AND t0=? AND "
                                                       f"sid=? AND fl != {F_UNDER}", key).fetchall():
        asked = t0 + DELAY if ts == t0 + lag else ts        # arm A's own buy
        g = net(ts, asked, level, level, cost_)[0]
        con.execute("UPDATE ulazi SET g=?, stv=?, fl=? WHERE tid=? AND t0=? AND sid=? AND krak=? AND pad=?",
                    (g, net(ts, asked, px, level, cost_)[0], F_NOEXIT if g is None else 0, *key, krak, pad))


def _signal(con, T, key, call, px0, sell_ts):
    """Measures one signal into the database. The dense prices are deleted after 3-14 days, so an entry once measured
    is replaced only by one that sees further; otherwise only the exit is new."""
    st, kraj, usd, lag, e, rt = con.execute("SELECT st, kraj, usd, lag, e, trosak FROM signali WHERE tid=? AND t0=? AND sid=?",
                                            key).fetchone()
    if st == S_UNDER:
        con.execute("UPDATE signali SET kon=1 WHERE tid=? AND t0=? AND sid=?", key)
        return
    row, fills = measure(T, call, key[1], px0, sell_ts) if st != S_OK or kraj < max(WAITS) else ({"st": S_MISSED}, [])
    if st == S_OK and not (row["st"] == S_OK and row["kraj"] > kraj):
        _again(con, T, key, usd, lag, e, rt, sell_ts)
    else:
        _store(con, key, row, fills)


NEXT_SQL = ("SELECT tid, mint, red FROM tokeni t WHERE (red, mint) > (?, ?) AND EXISTS (SELECT 1 FROM signali s WHERE "
            "s.tid = t.tid AND s.t0 BETWEEN ? AND ? AND s.kon = 0 AND s.van = 0) ORDER BY red, mint LIMIT ?")


def _price(con, p, cur, stop, cut, fee, log):
    """Measures the tokens after the cursor; True when none is left. The cursor moves with every stored chunk part."""
    from ops import mem
    from wallets import rang
    lo, hi = cur["lo"], cur["hi"]
    sols = rang.sol_usd_days(p.get("market"))
    rcon = kopija._ro(p.get("raspon"))
    try:
        while True:
            last = cur.get("last") or [-1, ""]
            chunk = con.execute(NEXT_SQL, (*last, lo, hi, cur.get("komad") or CHUNK)).fetchall()
            if not chunk:
                return True
            pr, n0 = kopija.Prices(p, lo - 60, hi), cur.get("done", 0)
            over = False
            try:
                wcon = kopija._ro(p.get("wallets"))
                if wcon is not None:
                    try:
                        pr.load_prints(wcon, [c[1] for c in chunk])   # one scan; the budget is checked right after it
                    finally:
                        wcon.close()
                for tid, mint, red in chunk:
                    if stop():
                        over = True
                        break
                    try:
                        eps = rcon.execute(EPIZODE, (mint,)).fetchall() if rcon is not None else []
                    except sqlite3.Error:            # never "no range known" for good: the pass goes on another night
                        cut["zasto"], over = "rasponi se ne čitaju", True
                        break
                    try:
                        T = Token(mint, pr.token(mint), eps, hi, lambda t: rang.sol_at(sols, t), fee)
                        for t0, sid, px0, sell_ts, vrsta in con.execute(
                                "SELECT s.t0, s.sid, s.px0, s.sell_ts, i.vrsta FROM signali s JOIN izvori i ON i.sid = "
                                "s.sid WHERE s.tid=? AND s.t0 BETWEEN ? AND ? AND s.kon=0 AND s.van=0",
                                (tid, lo, hi)).fetchall():
                            _signal(con, T, (tid, t0, sid), vrsta == 1, px0, sell_ts)
                    except MemoryError:
                        raise
                    except Exception as e:  # noqa: BLE001 - one token's bad rows never stop the pass
                        cur["greske"] = cur.get("greske", 0) + 1
                        if cur["greske"] == 1:
                            log(PREFIX + f"jedan token preskočen ({type(e).__name__})")
                    cur["last"], cur["done"] = [red, mint], cur.get("done", 0) + 1
                    if cur["done"] % 100 == 0:
                        K._kv(con, "rad", cur)
                        con.commit()
            finally:
                pr.close()
                K._kv(con, "rad", cur)
                con.commit()
            del pr
            mem.trim()
            if over:
                if cut["zasto"] != "memorija" or cur.get("done", 0) > n0 or len(chunk) <= CHUNK_MIN:
                    return False
                cur["komad"] = max(CHUNK_MIN, len(chunk) // 2)   # these tokens' prints do not fit: fewer at once
                K._kv(con, "rad", cur)
                con.commit()
                if stop():
                    return False
    finally:
        if rcon is not None:
            rcon.close()


# ---------- the numbers ------------------------------------------------------------------------------------------------------

def interval(s, n, boot=False):
    """The 90 % interval (fractions) of sum(s) / sum(n) over the clusters: kopija's cluster bootstrap for the cells
    the verdict can rest on, the cluster-robust normal interval for the side cells (thousands of clusters, seconds)."""
    g, N = len(s), sum(n)
    if g < 3 or not N:
        return None
    if boot:
        b = max(200, min(B_BOOT, int(1e7 / g)))
        lo, hi = kopija.boot_groups(list(zip(s, n)), b)
        return [lo / 100, hi / 100]
    m = sum(s) / N
    se = math.sqrt(g / (g - 1) * sum((a - m * k) ** 2 for a, k in zip(s, n))) / N
    return [m - 1.645 * se, m + 1.645 * se]


class Mean:
    """A mean with its token x day clusters; the rows must come cluster by cluster."""
    __slots__ = ("s", "n", "key")

    def __init__(self):
        self.s, self.n, self.key = array.array("d"), array.array("l"), None

    def add(self, key, x):
        if key != self.key:
            self.key = key
            self.s.append(0.0)
            self.n.append(0)
        self.s[-1] += x
        self.n[-1] += 1

    def out(self, boot=False):
        N = sum(self.n)
        ci = interval(self.s, self.n, boot)
        return {"n": N, "prosjek_pct": _pct(sum(self.s) / N) if N else None,
                "int90_pct": [_pct(ci[0]), _pct(ci[1])] if ci else None}


def _pct(x):
    return round(x * 100, 2) if x is not None else None


class Cell:
    """One arm, wait, drop, exit and group of sources."""

    def __init__(self):
        self.x = array.array("d")
        # by token x day: the bought, the paired difference, both in the strict reading, the difference at the market
        # price, the difference over every signal with a known outcome; by token: the bought
        self.mean, self.diff, self.mean_s, self.diff_s, self.diff_r, self.diff_k, self.tok = (Mean() for _ in range(7))
        self.days = set()
        self.c = {k: 0 for k in ("signala", "nije_dosao", "ne_zna_se", "ispod_30k", "bez_izlaza", "otvoreno", "prodao_prije",
                                 "vec_ispod")}
        self.a_no, self.a_unk, self.a_same, self.sig, self.real = ([0.0, 0] for _ in range(5))

    def buy(self, tid, day, x):
        self.x.append(x)
        self.mean.add((tid, day), x)
        self.mean_s.add((tid, day), x)
        self.tok.add(tid, x)
        self.days.add(day)

    def out(self, boot=False):
        n, s, t = len(self.x), sum(self.x), self.tok
        avg = lambda a: _pct(a[0] / a[1]) if a[1] else None   # noqa: E731
        k = max(range(len(t.s)), key=lambda j: t.s[j], default=None)
        return {**self.c, "kupljeno": n, "dana": len(self.days), "tokena": len(t.s), **{
            k_: v for k_, v in self.mean.out(boot).items() if k_ != "n"},
            "po_signalu_pct": avg(self.sig), "medijan_pct": _pct(statistics.median(self.x)) if n else None,
            "u_plusu": round(sum(1 for v in self.x if v > 0) / n, 3) if n else None,
            "bez_najboljeg_pct": _pct((s - max(self.x)) / (n - 1)) if n > 1 else None,
            "bez_najboljeg_tokena_pct": _pct((s - t.s[k]) / (n - t.n[k])) if len(t.s) > 1 else None,
            "int90_po_tokenu_pct": t.out(boot)["int90_pct"],
            "strogo": self.mean_s.out(boot), "razlika_strogo": self.diff_s.out(boot),
            "razlika_poznato": self.diff_k.out(boot),
            "stvarna_pct": avg(self.real), "razlika_stvarna": self.diff_r.out(boot),
            "odmah_na_istima_pct": avg(self.a_same), "odmah_kad_nije_dosao_pct": avg(self.a_no),
            "odmah_kad_se_ne_zna_pct": avg(self.a_unk), "razlika": self.diff.out(boot)}


def _plus(m):
    return bool(m["int90_pct"]) and m["int90_pct"][0] > 0


def _price_note(c):
    """How much of a lost difference is only the declared fill price (his entry, never the market's lower one)."""
    if not _plus(c["razlika"]) and _plus(c["razlika_stvarna"]):
        return ["po njegovoj cijeni lošije, po zabilježenoj tržišnoj (blaža mjera, ne odlučuje) bolje od kupnje odmah"]
    return []


def judge(c):
    """(the verdict of one cell's out() on the newer part, [what the reader must know about it])."""
    if c["kupljeno"] < MIN_BOUGHT or c["dana"] < MIN_DAYS or c["tokena"] < MIN_TOKENS:
        return MALO, []
    if not (_plus(c) and (c["bez_najboljeg_pct"] or 0) > 0):
        return NE, _price_note(c)
    if (c["bez_najboljeg_tokena_pct"] or 0) <= 0:
        return NE, ["zaradu nosi jedan token"]
    # the difference: signals seen over the whole wait, and every signal (unseen = not bought). The first loses the
    # tokens that went quiet, the second hides the unseen run-aways: only what both say counts. The second also books
    # an exit without a price as a total loss: a guess must not prove a loss, so the known outcomes have to agree
    seen, every = _plus(c["razlika"]), _plus(c["razlika_strogo"])
    if seen != every or not _plus(c["strogo"] if seen else c["razlika_poznato"]) == seen:
        return MALO, ["ishod ovisi o kupnjama i signalima kojima nemamo cijenu"]
    if c["razlika"]["n"] < MIN_BOUGHT:
        return MALO, ["premalo signala s cijenama kroz cijelo čekanje za usporedbu s kupnjom odmah"]
    if not seen:
        return NE, _price_note(c)
    return RADI, [] if (c["int90_po_tokenu_pct"] or [0])[0] > 0 else ["malo različitih tokena, sigurnost po tokenu nije iznad nule"]


WHERE = ("s.van = 0 AND s.st > 0 AND s.t0 BETWEEN :lo AND :hi AND (:red IS NULL OR (SELECT (t.red, t.mint) <= (:red, :mint) "
         "FROM tokeni t WHERE t.tid = s.tid))")


def _copyable(con, args, split):
    """The sources that were copyable before the split: their arm A trades closed by then, kopirljivost's own verdict
    (the shortfall of the estimate measured on the same older part)."""
    q = ("SELECT s.sid, i.vrsta, s.tid, s.t0, s.st, s.ag, s.trosak, s.lag, s.out_ts, s.px0, s.sell_ts, s.sell_px FROM signali s "
         f"JOIN izvori i ON i.sid = s.sid WHERE {WHERE} AND s.t0 < :split AND s.st != {S_UNDER}")

    def rows(order=""):
        for sid, vrsta, tid, t0, st, ag, rt, lag, out_ts, px0, sell_ts, sell_px in con.execute(q + order,
                                                                                         {**args, "split": split}):
            closed_his = sell_ts is not None and sell_ts < split
            his = K.his_gross({"px0": px0, "sell_ts": sell_ts, "sell_px": sell_px}) if closed_his else None
            ret = ag if st == S_OK and out_ts is not None and out_ts < split else None
            if st == S_OK and out_ts is not None and out_ts >= split:
                continue                          # not closed yet on the last day of the older part
            yield sid, vrsta, {"token": tid, "ts": t0 + DELAY, "ret": ret, "missed": ret is None, "cost": rt, "lag": lag,
                               "his": his}
    sf = K.shortfall((DELAY, t["his"] - t["ret"]) for _s, v, t in rows() if v == 0 and t["ret"] is not None
                     and t["his"] is not None).get(DELAY)
    good, sid0, acc = set(), None, []

    def close():
        if len(acc) >= K.MIN_N and K.stats(acc, sf=sf)["verdict"] == "kopirljivo":
            good.add(sid0)
    for sid, _v, t in rows(" ORDER BY s.sid"):
        if sid != sid0:
            close()
            sid0, acc = sid, []
        acc.append(t)
    close()
    return good


GROUPS = ("sve", "novcanici", "influenceri", "kopirljivi")
ARM_SQL = ("SELECT s.tid, s.t0, s.sid, i.vrsta, s.kraj, s.ag, s.af, s.az, s.c_ok, s.r_ok, s.{nep}, s.sell_ts, u.lag, u.ts, "
           "u.g, u.f, u.z, u.stv, u.fl, u.trosak, s.kon, s.lag FROM signali s CROSS JOIN izvori i ON i.sid = s.sid LEFT JOIN ulazi u ON u.tid = "
           f"s.tid AND u.t0 = s.t0 AND u.sid = s.sid AND u.krak = :krak AND u.pad = :pad WHERE {WHERE} AND s.st = {S_OK} "
           "ORDER BY s.tid, s.t0, s.sid")


def _name(krak, w, pad, ex):
    return f"{krak} | {w // H} h | {DROPS[pad] * 100:.0f} % | {EXITS[ex]}"


def _groups(vrsta, sid, good):
    return ("sve", GROUPS[1 + vrsta]) + (("kopirljivi",) if sid in good else ())


def _arm(con, args, krak, pad, split, good):
    """{(part, cell name, group): Cell} of one arm and drop, every wait; one stream over the signals."""
    base = {"D": "C", "B_drzi": "B"}.get(krak, krak)
    need = {"C": 8, "R": 9}.get(base)
    cells = {}
    combos = [(w, ex) for w in WAITS for ex in range(3) if ex == 0 or (pad == 0 and w == WAITS[0])]
    for r in con.execute(ARM_SQL.replace("{nep}", "nepr" if base == "R" else f"nep{pad}"), {**args, "krak": base, "pad": pad}):
        tid, t0, sid, vrsta, kraj, nep, lag, fl = r[0], r[1], r[2], r[3], r[4], r[10], r[12], r[18]
        if (need and not r[need]) or (krak in ("D", "B_drzi") and vrsta == 1):
            continue
        day = t0 // D
        key = (tid, day)
        parts = ("sve", "novije") if t0 >= split else ("sve",)
        sold = krak in ("D", "B_drzi") and r[11] is not None and lag is not None and r[11] <= r[13]
        for w, ex in combos:
            a, x, seen = r[5 + ex], None, kraj >= w        # seen: the prices are known over the whole wait
            if lag is not None and lag <= w:
                if sold:
                    what, x = "prodao_prije", 0.0
                elif fl == F_UNDER:
                    what = "ispod_30k"
                else:
                    x = r[14 + ex]
                    what = "bez_izlaza" if x is None else None
            elif lag is None and base in ("C", "R") and nep is not None and nep <= w:
                what = "ne_zna_se"
            elif seen:
                what, x = "nije_dosao", 0.0
            else:
                what = "ne_zna_se"
            strict = 0.0 if what == "ne_zna_se" else -1 - r[19] if what == "bez_izlaza" else x
            for part in parts:
                for g in _groups(vrsta, sid, good):
                    if g == "kopirljivi" and part != "novije":
                        continue                  # chosen on the older part: only the newer one is a test
                    c = cells.get((part, w, ex, g)) or cells.setdefault((part, w, ex, g), Cell())
                    c.c["signala"] += 1
                    if what is None:
                        c.buy(tid, day, x)
                        c.c["vec_ispod"] += lag == r[21] - DELAY      # under his entry already when arm A buys
                        if ex == 0 and r[17] is not None:
                            c.real[0] += r[17]
                            c.real[1] += 1
                    else:
                        c.c[what] += 1
                    if what == "bez_izlaza":
                        c.mean_s.add(key, strict)
                    if ex == 0 and r[20] == 0 and what in (None, "bez_izlaza"):
                        c.c["otvoreno"] += 1
                    if a is None:
                        continue
                    if strict is not None:
                        c.diff_s.add(key, strict - a)
                    if x is not None:
                        c.diff_k.add(key, x - a)
                    if x is not None and seen:
                        c.diff.add(key, x - a)
                        c.sig[0] += x
                        c.sig[1] += 1
                        c.a_same[0] += a
                        c.a_same[1] += 1
                        if ex == 0 and (what or r[17] is not None):
                            c.diff_r.add(key, (x if what else r[17]) - a)
                    side = c.a_no if what == "nije_dosao" else c.a_unk if what == "ne_zna_se" else None
                    if side is not None:
                        side[0] += a
                        side[1] += 1
    return {(part, _name(krak, w, pad, ex), g): c for (part, w, ex, g), c in cells.items()}


def _now_arm(con, args, split, good):
    """Arm A over every priced signal: the same shape as _arm's cells."""
    cells = {}
    for tid, t0, sid, vrsta, kon, rt, *rets in con.execute(
            f"SELECT s.tid, s.t0, s.sid, i.vrsta, s.kon, s.trosak, s.ag, s.af, s.az FROM signali s CROSS JOIN izvori i ON i.sid = "
            f"s.sid WHERE {WHERE} AND s.st = {S_OK} ORDER BY s.tid, s.t0, s.sid", args):
        for part in (("sve", "novije") if t0 >= split else ("sve",)):
            for g in _groups(vrsta, sid, good):
                if g == "kopirljivi" and part != "novije":
                    continue
                for ex, x in enumerate(rets):
                    key = (part, f"A | {EXITS[ex]}", g)
                    c = cells.get(key) or cells.setdefault(key, Cell())
                    c.c["signala"] += 1
                    c.c["otvoreno"] += ex == 0 and kon == 0
                    if x is None:
                        c.c["bez_izlaza"] += 1
                        c.mean_s.add((tid, t0 // D), -1 - rt)
                    else:
                        c.buy(tid, t0 // D, x)
    return cells


MAIN = {k: _name(k, WAITS[0], 0, 0) for k in ("B", "C", "D")}


def report(con, cur, partial):
    """The full result from the stored rows of the pass's window (a cut pass: only the tokens it reached)."""
    last = (cur.get("last") or [None, None]) if partial else [None, None]
    args = {"lo": cur["lo"], "hi": cur["hi"], "red": last[0], "mint": last[1]}
    days = [r[0] for r in con.execute(f"SELECT DISTINCT s.t0 / {D} FROM signali s WHERE {WHERE} AND s.st = {S_OK}", args)]
    old, new, split = kopija.split_days(days)
    cnt = {}
    for st, vrsta, n, src in con.execute(f"SELECT s.st, i.vrsta, COUNT(*), COUNT(DISTINCT s.sid) FROM signali s JOIN izvori i "
                                         f"ON i.sid = s.sid WHERE {WHERE} GROUP BY 1, 2", args):
        cnt.setdefault(GROUPS[1 + vrsta], {})[{S_OK: "s_cijenom", S_MISSED: "bez_cijene", S_UNDER: "ispod_30k"}[st]] = n
    sources = dict(con.execute(f"SELECT i.vrsta, COUNT(DISTINCT s.sid) FROM signali s JOIN izvori i ON i.sid = s.sid WHERE "
                               f"{WHERE} GROUP BY 1", args))
    res = {"verzija": VERSION, "ts": cur["hi"], "djelomicno": bool(partial), "tokena_u_prolazu": cur.get("done", 0),
           "greske": cur.get("greske", 0), "prozor": [cur["lo"], cur["hi"] - MATURE_S], "dana": len(days),
           "dana_starije": len(old), "dana_novije": len(new), "rez_ts": split, "signali": cnt,
           "novcanika": sources.get(0, 0), "influencera": sources.get(1, 0),
           "trazi_se": {"kupljeno": MIN_BOUGHT, "dana": MIN_DAYS, "tokena": MIN_TOKENS},
           "glavno": dict(MAIN), "celije": {"sve": {}, "novije": {}}, "napomene": {}}
    if split is None:
        res["presuda"] = {k: MALO for k in MAIN}
        res["presuda_kopirljivi"] = dict(res["presuda"])
        return res
    good = _copyable(con, args, split)
    res["kopirljivih_prije_reza"] = len(good)

    def put(cells):
        for (part, name, g), c in cells.items():
            boot = part == "novije" and g in ("sve", "kopirljivi") and (name in MAIN.values() or name == "A | glavni")
            res["celije"][part].setdefault(name, {})[g] = c.out(boot)
    put(_now_arm(con, args, split, good))
    for krak in ("B", "C", "D", "B_drzi", "R"):
        for pad in range(1 if krak in ("B_drzi", "R") else len(DROPS)):
            put(_arm(con, args, krak, pad, split, good))
    empty = Cell().out()
    for key, g in (("presuda", "sve"), ("presuda_kopirljivi", "kopirljivi")):
        got = {k: judge((res["celije"]["novije"].get(n) or {}).get(g, empty)) for k, n in MAIN.items()}
        res[key] = {k: v for k, (v, _why) in got.items()}
        if g == "sve":
            res["napomene"] = {k: why for k, (_v, why) in got.items() if why}
    return res


def _hr(x, d=1):
    return "nema" if x is None else f"{x:+.{d}f} %".replace(".", ",").replace("-", "−")


def _int(ci):
    return f"90 % sigurno između {_hr(ci[0])} i {_hr(ci[1])}" if ci else "sigurnost nepoznata, premalo podataka"


def lines(res):
    """At most 12 plain Croatian lines, each with PREFIX: no address, no environment name."""
    empty = Cell().out()
    new = res["celije"]["novije"]
    get = lambda name, g="sve": (new.get(name) or {}).get(g) or empty   # noqa: E731
    v, sig = res["presuda"], res["signali"]
    tot = {k: sum(x.get(k, 0) for x in sig.values()) for k in ("s_cijenom", "bez_cijene", "ispod_30k")}
    a, b, c, dd = get("A | glavni"), get(MAIN["B"]), get(MAIN["C"]), get(MAIN["D"])
    same = get(_name("B", WAITS[0], 0, 2))
    day = time.strftime("%d.%m.", time.gmtime(res["rez_ts"])) if res.get("rez_ts") else "?"
    names = {"B": "čekanje", "C": "uz raspon", "D": "dok on drži"}
    why = "".join(f"; {names[k]}: {', '.join(x)}" for k, x in (res.get("napomene") or {}).items())
    out = [f"PRESUDA{' (djelomično, uzorak tokena)' if res['djelomicno'] else ''}: čekati cijenu ispod njegove: "
           f"{v['B'].upper()}; čekati i donji dio raspona: {v['C'].upper()}; i da on još nije prodao: {v['D'].upper()}"
           f"{why}",
           f"signala {sum(tot.values())} ({res['novcanika']} novčanika, {res['influencera']} influencera, {res['dana']} dana); bez "
           f"cijene {tot['bez_cijene']}, ispod 30 tisuća $ {tot['ispod_30k']}, mjereno {tot['s_cijenom']}"]
    if res.get("rez_ts"):
        def of(x):
            return f"{x['razlika']['n']} od {x['signala']} signala"

        def arm(name, x):
            return (f"{name}: od {x['signala']} signala kupljeno {x['kupljeno'] + x['bez_izlaza']} (izlaz bez cijene "
                    f"{x['bez_izlaza']}, još otvoreno {x['otvoreno']}), po kupnji {_hr(x['prosjek_pct'])} (medijan "
                    f"{_hr(x['medijan_pct'])}, {_int(x['int90_pct'])}), uz izlaze bez cijene kao potpuni gubitak "
                    f"{_hr(x['strogo']['prosjek_pct'])}; po signalu {_hr(x['po_signalu_pct'])} (samo {of(x)}, s "
                    f"cijenama kroz cijelo čekanje), na istima kupnja odmah {_hr(x['odmah_na_istima_pct'])}")
        out += [f"dalje samo noviji dio (od {day}); kupi odmah: {a['kupljeno'] + a['bez_izlaza']} kupnji (izlaz "
                f"bez cijene {a['bez_izlaza']}, još otvoreno {a['otvoreno']}), prosjek {_hr(a['prosjek_pct'])}, medijan "
                f"{_hr(a['medijan_pct'])}, u plusu {round(100 * (a['u_plusu'] or 0))} %, {_int(a['int90_pct'])}",
                arm("čekaj do 6 h", b),
                f"cijena čekanja: {b['nije_dosao']} puta cijena nije došla; kupnja odmah bi tu donijela "
                f"{_hr(b['odmah_kad_nije_dosao_pct'])}",
                f"čekanje prema kupnji odmah: {_hr(b['razlika']['prosjek_pct'])} po signalu, {_int(b['razlika']['int90_pct'])}, na "
                f"{of(b)}; na {b['razlika_strogo']['n']} signala, rupa = nije kupljeno, izlaz bez cijene = gubitak: "
                f"{_hr(b['razlika_strogo']['prosjek_pct'])}, {_int(b['razlika_strogo']['int90_pct'])} "
                f"(novčanici {_hr(get(MAIN['B'], 'novcanici')['razlika']['prosjek_pct'])}, influenceri "
                f"{_hr(get(MAIN['B'], 'influenceri')['razlika']['prosjek_pct'])}); uz isti izlaz za sve, do 24 h: "
                f"{_hr(same['razlika']['prosjek_pct'])}, {_int(same['razlika']['int90_pct'])}",
                arm("čekaj uz raspon", c),
                f"uz raspon i dok on drži: kupljeno {dd['kupljeno']}, po kupnji {_hr(dd['prosjek_pct'])}, prodao prije nas "
                f"{dd['prodao_prije']} puta",
                "ostala čekanja, po kupnji: " + ", ".join(
                    f"{w // H} h {_hr(get(_name('B', w, 0, 0))['prosjek_pct'])}" for w in WAITS[1:]) + "; pad još "
                + ", ".join(f"{DROPS[n] * 100:.0f} % {_hr(get(_name('B', WAITS[0], n, 0))['prosjek_pct'])}" for n in (1, 2)) +
                f"; po cijeni na tržištu 30 s nakon pada umjesto po njegovoj {_hr(b['stvarna_pct'])}, prema kupnji odmah "
                f"{_hr(b['razlika_stvarna']['prosjek_pct'])}, {_int(b['razlika_stvarna']['int90_pct'])}; već ispod njegove cijene "
                f"nakon 30 s: {b['vec_ispod']} kupnji",
                f"samo izvori koji su prije bili kopirljivi ({res['kopirljivih_prije_reza']}): odmah "
                f"{_hr(get('A | glavni', 'kopirljivi')['prosjek_pct'])}, čekaj {_hr(get(MAIN['B'], 'kopirljivi')['prosjek_pct'])} "
                f"({get(MAIN['B'], 'kopirljivi')['kupljeno']} kupnji): {res['presuda_kopirljivi']['B']}",
                f"nije se moglo izmjeriti (rupa u cijenama): 1 h {get(_name('B', H, 0, 0))['ne_zna_se']}, 6 h {b['ne_zna_se']} (kupnja "
                f"odmah bi tu donijela {_hr(b['odmah_kad_se_ne_zna_pct'])}), "
                f"24 h {get(_name('B', 24 * H, 0, 0))['ne_zna_se']} signala; uz raspon 6 h {c['ne_zna_se']}"]
    before = res.get("ranije") or []
    out.append((f"{len(before) + 1}. potpuni pregled istog pitanja (čekanje ranije: {', '.join(before[-4:]) or 'ništa'}); "
                if not res["djelomicno"] else "") + f"tokena u prolazu {res['tokena_u_prolazu']}, preskočeno zbog greške {res['greske']}, "
               f"{res.get('sekundi', 0):.0f} s, memorija {res.get('memorija_mb') or 0} MB; ništa ne trguje po ovome")
    return [PREFIX + x for x in out]


# ---------- the run ------------------------------------------------------------------------------------------------------------

def _peak_mb():
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    except Exception:  # noqa: BLE001
        return None


def compute(con, p, now, deadline=None, fee=None, log=print):
    """One pass (or the rest of one) into `con` and its result; see the module text. {}: a source cannot be read;
    only "prekid": cut before the first token."""
    from ops import mem
    t_start = time.time()
    cut = {}

    def stop():
        cut.clear()
        if deadline and time.time() > deadline:
            cut["zasto"] = "vrijeme"
        elif (mem.rss_mb() or 0) > MEM_MB:
            cut["zasto"] = "memorija"
        return bool(cut)
    bad = unreadable(p)
    if bad:
        log(PREFIX + f"izvor se ne može pročitati ({bad}), ništa nije mjereno, pokušava se opet")
        return {}
    cur = K._kv(con, "rad")
    if not (isinstance(cur, dict) and cur.get("v") == VERSION and 0 <= now - cur["hi"] < RESUME_S):
        cur = {"v": VERSION, "hi": int(now), "lo": int(now) - MAX_DAYS * D, "last": None, "done": 0, "signali": False}
        K._kv(con, "rad", cur)
        con.commit()
    if not cur["signali"]:
        cur["signali"] = _collect(con, p, cur["lo"], cur["hi"], stop)
        K._kv(con, "rad", cur)
        con.commit()
        mem.trim()
    whole = cur["signali"] and _price(con, p, cur, stop, cut, fee, log)
    if not whole and not cur.get("last"):
        log(PREFIX + f"prekinuto prije prvog tokena ({cut.get('zasto')}), nastavak sljedeće noći")
        return {"prekid": cut.get("zasto")}
    res = report(con, cur, not whole)
    res.update(prekid=cut.get("zasto"), sekundi=round(time.time() - t_start, 1), memorija_mb=_peak_mb())
    res["ranije"] = [x["presuda"]["B"] for x in K._kv(con, "povijest") or []]
    res["redovi"] = lines(res)
    return res


def save(con, res, path=None):
    """The result file (atomically), then the stamps; a complete pass spends the cursor."""
    out = json_path(path)
    with open(out + ".tmp", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    os.replace(out + ".tmp", out)
    K._kv(con, "zadnji", {"ts": res["ts"], "djelomicno": res["djelomicno"], "redovi": res["redovi"]})
    if not res["djelomicno"]:
        if res["dana"]:                            # nothing measured (a database that could not be read): not a result
            K._kv(con, "zadnji_potpun", res["ts"])
            K._kv(con, "povijest", (K._kv(con, "povijest") or []) + [{"ts": res["ts"], "presuda": res["presuda"]}])
        # this file's own rows without a measurement, now older than any window: nothing reads them again
        con.execute(f"DELETE FROM signali WHERE t0 < ? AND st IN (0, {S_MISSED})", (res["ts"] - MAX_DAYS * D,))
        con.execute("DELETE FROM kv WHERE key='rad'")
    con.commit()


def run(now=None, log=print, p=None, path=None, budget_s=None, until=None, fee=None):
    """One bounded pass; never raises. The result, only {"prekid": why} when cut before the first
    token, {} when it failed (the cursor keeps what was measured)."""
    now, con = int(now or time.time()), None
    budget_s = BUDGET_S if budget_s is None else budget_s
    end = min([x for x in (time.time() + budget_s if budget_s else None, until) if x], default=None)
    if end:
        end -= min(REPORT_S, max(0, end - time.time()) / 4)      # the report is made under the same lock
    try:
        con = connect(path)
        res = compute(con, paths(p), now, end, fee, log)
        if "redovi" not in res:
            return res
        save(con, res, path)
        for x in res["redovi"]:
            log(x)
        return res
    except Exception as e:  # noqa: BLE001 - a measurement never takes its caller down
        log(PREFIX + f"nije uspjelo ({type(e).__name__}: {e})"[:300])
        return {}
    finally:
        if con is not None:
            con.close()


def _zagreb(now):
    import datetime as dt
    from zoneinfo import ZoneInfo
    return dt.datetime.fromtimestamp(now, ZoneInfo("Europe/Zagreb"))


def due(now, path=None):
    """True when tonight should run: no complete pass yet, a pass under way, or the last complete one a week old; once
    a night, at most TRIES starts. An unreadable database: False."""
    path = path or db_path()
    if not os.path.exists(path):
        return True
    con = kopija._ro(path)
    if con is None:
        return not os.path.getsize(path)
    try:
        day = _zagreb(now).date().isoformat()
        n = K._kv(con, "noc") or {}
        if n.get("dan") == day and (n.get("gotovo") or n.get("pokusaja", 0) >= TRIES):
            return False
        last = K._kv(con, "zadnji_potpun")
        return last is None or K._kv(con, "rad") is not None or now - last >= WEEK_S
    finally:
        con.close()


def _night(now, path, done):
    """Counts tonight's start (done=False) or closes the night (done=True)."""
    con = connect(path)
    try:
        day = _zagreb(now).date().isoformat()
        n = K._kv(con, "noc") or {}
        n = n if n.get("dan") == day else {"dan": day, "pokusaja": 0}
        n["pokusaja"] += 0 if done else 1
        n["gotovo"] = done
        K._kv(con, "noc", n)
        con.commit()
    finally:
        con.close()


def _at(now, h, m):
    return _zagreb(now).replace(hour=h, minute=m, second=0, microsecond=0).timestamp()


def night(now):
    from ops import heavy
    return 1 <= _zagreb(now).hour < 6 and heavy.night_now(_zagreb(now)) and now < _at(now, *STOP)


def job(log=print, path=None, p=None, clock=time.time):
    """run_sched.py's look, every hour of 01-06 Zagreb: ends at once when nothing is due. Waits for the heavy lane like
    everyone, never ahead of the others, until 05:15, and stops by 05:45. Never raises."""
    from ops import heavy
    try:
        now = clock()
        left = _at(now, 5, 15) - now
        if not night(now) or left <= 0 or not due(now, path):
            return 0
        with heavy.slot(wait=left, label="run_wallets.py cekanje") as got:
            if not got:
                log(PREFIX + "noćas nije došlo na red, pokušava se sljedeće noći")
            elif night(clock()) and due(clock(), path):      # a pass by hand may have ended while this one queued
                _night(now, path, False)
                if run(now=clock(), log=log, p=p, path=path, until=_at(now, *STOP)):
                    _night(now, path, True)
    except Exception as e:  # noqa: BLE001 - the scheduler's thread goes on
        log(PREFIX + f"posao nije uspio ({type(e).__name__}: {e})"[:300])
    return 0


def force(log=print, path=None, p=None, clock=time.time):
    """A pass by hand, due or not: the same night window, lock and end as the job."""
    from ops import heavy
    if not night(clock()):
        log(PREFIX + "težak posao, pokreće se samo između 01:00 i 05:45")
        return {}
    with heavy.slot(wait=600, label="run_wallets.py cekanje --force") as got:
        if got and night(clock()):
            return run(now=clock(), log=log, p=p, path=path, until=_at(clock(), *STOP))
        log(PREFIX + "drugi teški posao drži bravu, pokušaj kasnije")
    return {}


def last_lines(path=None):
    con = kopija._ro(path or db_path())
    if con is None:
        return []
    try:
        return (K._kv(con, "zadnji") or {}).get("redovi") or []
    finally:
        con.close()
