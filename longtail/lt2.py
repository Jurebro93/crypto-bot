"""Graduation Survival 2: one fate per graduation, by one rule, and the facts joined to it.

Everything a page says about a graduation comes from here, so no page recomputes the rule:

  * the hourly fate of the first week (longtail/analyze: hourly_points + fate; live pools from their readings),
  * R2, after the first week: one point per complete UTC day from the day candles, to 90 days. Dead when the day's
    close is at or under 10 % of the graduation price or the day's volume is under $500; a day without a candle is a
    day without a trade. Day candles count only when the day series reaches back to the last hourly candle; a read
    that came back empty or short is a gap in the source, and the graduation is then only known to the end of its
    hourly path,
  * R3, the cause: a rug (the crash read of its first 6 hours) or a slow death,
  * entry: the age at which we first saw the graduation. Survival counts a graduation only from that age
    (analyze.km(..., entry=)); one that was found weeks later says nothing about the weeks before,
  * the creator wallet and how many earlier graduations of the sample the same wallet launched.

From those rows compute() builds the one data block the tracker, the hackathon page, the token check and the public
data files read (the shape is tests/data/lt2_ugovor.json); public_json() and survival_csv() turn the cached block
into /graduation-survival/data.json and /graduation-survival/survival.csv; write_cache() / read_cache() let the
collector compute the block instead of the web process; `python3 -m longtail.lt2 --counts` prints the numbers behind
it for a person to check.

Reads only: every function takes the caller's connection and never writes to the database (write_cache writes one
small file next to it). A table that does not exist yet (the collection of day candles, crash reads, creators,
sellers and the on-chain sample fills them) reads as empty, and the rows are then exactly the rows of 8 Dec 2026.
Standard library and SQLite only; this module never imports the pages.
"""
import bisect
import calendar
import collections
import csv
import io
import json
import math
import os
import re
import sqlite3
import statistics
import threading
import time
from collections import Counter

from longtail import analyze as A

H = 3600
DAY = 86400
# Internal rules of the analysis. They are never shown to a user: pages print results with their n and dates.
CPS2 = (1, 6, 24, 72, 168, 720, 1440, 2160)
LONG_CPS = (720, 1440, 2160)
LONG_H = 2160             # the fate is followed to 90 days
LIFE_DONE = 0.95
REPEAT_MIN = 3
SELL_RUGS_MIN = 3
SELL_LIFT = 3.0
TOP_N = 20
RUG_MIN_AGE_H = 170
COMPLETE_ENTRY_H = 1
HIST_MAX = 500            # creator_history reads at most this many of a wallet's graduations (the newest)
STAND_Z = 1.64
STAND_MIN = 1.5
SYSTEM_PROGRAM = "11111111111111111111111111111111"
NOT_SHOWN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "not_shown.txt")
CREATOR_SRC = ("gt", "curve", "launchlab", "dbc")   # the order in which a token's creator rows are preferred
LIFE_OK = ("ok", "empty", "partial")                 # a day-candle read that is finished (an 'error' is retried)
_LP = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk"), "bags": ("meteora-damm-v2", "BAGS")}
EXTRA_KEYS = ("entry_h", "chain", "ours", "rug", "cause", "crash_min", "pre_fdv", "peak_fdv", "long", "known_h",
              "creator", "creator_src", "prior", "fin", "alive_h", "life", "px")
# 9.12. (HK5, "alive but below its graduation price"): the ages at which the price is set against the graduation price.
# Here the graduation price is one thing for every token: the open of its first hourly candle, when that candle starts
# within its first hour (the live collector's own price0 is a reading taken when it found the pool, so it is not used).
BELOW_CPS = (24, 72, 168)
OBS_WEEK_H = 167.0      # 22.12.: readings that reach this age carried the pool through its week (longtail/vlastiti.py)


# ---------- reading ---------------------------------------------------------------------------------------------------

def _missing(e):
    """9.12. (review POGON-2, SEAM-A-DB-1): only a table or column that is not there (yet) reads as no rows. Any other
    SQLite error (above all "database is locked" while the collector writes) is raised, so the caller keeps its last
    good copy instead of storing a summary computed from empty reads."""
    m = str(e).lower()
    return "no such table" in m or "no such column" in m


def _rows(con, sql, args=()):
    """The rows of a query as tuples; a table or column that does not exist reads as no rows."""
    try:
        return [tuple(r) for r in con.execute(sql, args)]
    except sqlite3.Error as e:
        if _missing(e):
            return []
        raise


def _dicts(con, sql, args=()):
    try:
        cur = con.execute(sql, args)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur]
    except sqlite3.Error as e:
        if _missing(e):
            return []
        raise


def _groups(con, sql):
    """(key, [rows as tuples]) from one query ordered by its first column; a missing table yields nothing."""
    try:
        cur = con.execute(sql)
    except sqlite3.Error as e:
        if _missing(e):
            return
        raise
    key, rows = None, []
    for r in cur:
        if r[0] != key:
            if key is not None:
                yield key, rows
            key, rows = r[0], []
        rows.append(tuple(r))
    if key is not None:
        yield key, rows


def _candle_groups(con):
    """(pool, finalized, [(ts, o, c, v)]) for every pool with a candles row, in one ordered pass. finalized = the
    marker row ts = -1 (the pool's week was read)."""
    try:
        cur = con.execute("SELECT pool, ts, o, c, v FROM candles ORDER BY pool, ts")
    except sqlite3.Error as e:
        if _missing(e):
            return
        raise
    pool, fin, rows = None, False, []
    for p, ts, o, c, v in cur:
        if p != pool:
            if pool is not None:
                yield pool, fin, rows
            pool, fin, rows = p, False, []
        if ts > 0:
            rows.append((ts, o, c, v))
        elif ts == -1:
            fin = True
    if pool is not None:
        yield pool, fin, rows


def _launchpad(row):
    lp = row.get("launchpad")
    if lp:
        return lp
    for name, (dex, suffix) in _LP.items():
        if row.get("dex") == dex and (row.get("token") or "").endswith(suffix):
            return name
    return None


# ---------- one pool's fate ------------------------------------------------------------------------------------------

def _hourly_state(row, c, fin, sz):
    """The small state of a pool with hourly candles `c`, or None when it is not a graduation of the sample."""
    created = row["created_ts"]
    p0 = row["price0"] or c[0][1]
    f0 = row["fdv0"] or (p0 or 0) * 1e9
    if not (p0 and A.is_grad(f0)):
        return None
    pts = A.hourly_points(c, created, p0, fin, sz)
    ev, last, peak = A.fate(p0, pts)
    return {"p0": p0, "f0": f0, "ev": ev, "last": last, "peak_h": peak, "peak": peak, "last_c": c[-1][2],
            "last_c_ts": c[-1][0], "end_ts": int(round(created + pts[-1][0] * H)), "fin": fin, "alive_h": ev is None,
            "long": False, "px": _px(c, created, pts)}


def _px(c, created, pts):
    """{"24": x, "72": x, "168": x}: the close at each age (the last hourly point at or before it) as a multiple of the
    open of the first hourly candle; None for an age the path does not reach. None for the whole pool when its first
    candle does not start within its first hour or has no price (then its graduation price is not that open)."""
    o0 = c[0][1]
    if not (o0 and o0 > 0 and created and c[0][0] < created + H):
        return None
    out = {}
    for cp in BELOW_CPS:
        x = None
        if pts and pts[-1][0] >= cp:
            for age, price, _v in pts:
                if age > cp:
                    break
                if price is not None and price > 0:
                    x = round(price / o0, 4)
        out[str(cp)] = x
    return out


def _own_from(con):
    """The first created_ts of the graduations collected with the own key, of which only a random part gets its hourly
    path (longtail/vlastiti.py); None before that key took over."""
    r = _rows(con, "SELECT value FROM kv WHERE key='own:since'")
    try:
        return float(r[0][0]) - 168 * H if r else None
    except (TypeError, ValueError):
        return None


def uzorak(con, od=0, do=None):
    """The times in which the tracker followed only a random part of the new graduations (longtail/vlastiti.py, kv
    own:uzorak) and that touch [od, do): [{"since_ts", "share", "until_ts" (once it is over)}], [] when every one was
    followed. A graduation created in such a time is in the numbers only when the hash of its address chose it; all of
    them are counted. Every reader asks for its own day or period: a day followed in full is no sample, also after one."""
    r = _rows(con, "SELECT value FROM kv WHERE key = 'own:uzorak'")
    parts = json.loads(r[0][0]) if r else []
    return [{"since_ts": a, "share": p, **({"until_ts": b} if b else {})}
            for (a, p), b in zip(parts, [t for t, _p in parts[1:]] + [None])
            if p < 1 and (do is None or a < do) and (b is None or b > od)]


def _drawn(uz, launchpad, ts):
    """Was this graduation drawn by its address, in one of the times `uz` of uzorak()? Then nobody was left out for having
    died before our first look: Solana's list is whole, and every one drawn from it is read back to its start."""
    return launchpad == "pump.fun" and any(x["since_ts"] <= (ts or 0) < x.get("until_ts", math.inf) for x in uz)


def kada(uz, lang, fmt):
    """Those times in words, "since 15 Jan 2027" or "from ... to ..." once over; two that touch are one. fmt(ts, lang): a
    day as the caller writes it."""
    rub = []
    for x in uz:
        if rub and rub[-1][1] == x["since_ts"]:
            rub[-1][1] = x.get("until_ts")
        else:
            rub.append([x["since_ts"], x.get("until_ts")])
    en = lang == "en"
    return (" and " if en else " i ").join(
        (("from " if b else "since ") if en else "od ") + fmt(a, lang) + ((" to " if en else " do ") + fmt(b, lang) if b else "")
        for a, b in rub)


def dio(uz, lang, fmt):
    """Which part, as it stands after "a random sample, " / "na slučajnom uzorku, "; a later change of it with its day."""
    en, out, prije = lang == "en", "", None
    for x in uz:
        k = round(x["share"] * 100)
        if k != prije:
            out += f", {'since' if en else 'od'} {fmt(x['since_ts'], lang)} " if out else ""
            out += (("about one in ten" if en else "otprilike svakom desetom") if k == 10
                    else f"about {k} of 100" if en else f"otprilike {k} od 100")
            prije = k
    return out


def _outside(con, creator=None):
    """{creator: [created_ts]} of the graduations outside that sample. They are counted from Solana and their creator is
    read, but nobody follows their price, so fates() has no row of them. creator: of this wallet only."""
    by, out = {}, {}
    mine = "+n.state = 'izvan' AND n.token IN (SELECT token FROM creators WHERE creator = ?)"     # by the token's index
    for tok, ts, *row in _rows(con, "SELECT n.token, n.created_ts, c.src, c.creator, c.pda FROM own_new n JOIN creators c "
                               "ON c.token = n.token WHERE " + (mine if creator else "n.state = 'izvan'"),
                               (creator,) if creator else ()):
        by.setdefault((tok, ts), []).append(row)
    for (_tok, ts), rows in by.items():
        who = _pick_creator(rows)[0]
        if who and (not creator or who == creator):
            out.setdefault(who, []).append(ts or 0)
    return out


def _obs_state(row, o, own_from=None):
    """The same for a pool without candles: its live readings `o` = [(pool, ts, age_h, price, vol_h24, fdv)].
    own_from (_own_from): from there on a death is booked at the end of its clock hour, exactly as an hourly path books
    it. Otherwise the months in which part of the pools has no hourly path would look worse than those before."""
    p0 = row["price0"]
    f0 = row["fdv0"] or (p0 or 0) * 1e9
    pts = [(x[2], A.obs_price(x[3], x[5], p0, f0), x[4]) for x in o if x[2] is not None]
    if not (p0 and pts and A.is_grad(f0)):
        return None
    ev, last, peak = A.fate(p0, pts)
    if ev is not None and own_from is not None and (row["created_ts"] or 0) >= own_from:
        created = row["created_ts"]
        ev = last = (-(-(created + ev * H) // H) * H - created) / H
    out = {"p0": p0, "f0": f0, "ev": ev, "last": last, "peak_h": peak, "peak": peak, "last_c": None,
           "last_c_ts": None, "end_ts": None, "fin": False, "alive_h": False, "long": False, "px": None}
    if ev is None and last >= OBS_WEEK_H:   # 22.12. (own key): alive to the end of its week in the readings alone
        out.update(last_c=pts[-1][1], last_c_ts=int(o[-1][1] - H), end_ts=int(o[-1][1]), fin=True, alive_h=True)
    return out


def _extend(s, created, days, life):
    """R2: carry a pool that is alive at the end of its hourly path through its day candles.

    days = [(pool, ts, c, v)] of the pool; life = (read_ts, status) of its day-candle read. Nothing happens (the pool
    stays known only to its hourly end) unless the read is 'ok' and the day series starts on or before the UTC day of
    the last hourly candle: a pool that traded that day must have that day's candle, so a series that starts later
    is a gap in the source and its missing days are not days without a trade."""
    if not s or s["ev"] is not None or s["last_c_ts"] is None or not life or life[1] != "ok" or not life[0] or not days:
        return
    by = {}
    for x in days:
        if x[1] and x[1] > 0:
            by[x[1] - x[1] % DAY] = (x[2], x[3])
    if not by or min(by) > s["last_c_ts"] - s["last_c_ts"] % DAY:
        return
    d = -(-(s["end_ts"]) // DAY) * DAY          # the first UTC midnight at or after the end of the hourly path
    carry, p0, read_ts = s["last_c"], s["p0"], life[0]
    while d + DAY <= read_ts and s["last"] < LONG_H:
        age = (d + DAY - created) / H
        cv = by.get(d)
        price = cv[0] if cv and cv[0] is not None else carry
        vol = (cv[1] or 0) if cv else 0
        if price is not None and price > 0:
            s["peak"] = max(s["peak"], price / p0)
        s["long"] = True
        s["last"] = age
        if (price is not None and price <= A.DEAD_PRICE * p0) or vol < A.DEAD_VOL_USD:
            s["ev"] = age
            return
        carry = price
        d += DAY


def _pick_creator(rows):
    """(creator, src) of one token from its creators rows [(src, creator, pda)]: the first non-empty address that is
    not a program-derived address, CoinGecko's "launched by" before the launchpad's own account; else (None, None)."""
    by = {r[0]: r for r in rows}
    for src in CREATOR_SRC:
        r = by.get(src)
        if r and r[1] and not r[2]:
            return r[1], src
    return None, None


def _row(row, s, last_obs, crash, creator, chain, life, uz):
    """The public row of one graduation from its pools row, its state and the joined facts; uz: uzorak()."""
    created = row["created_ts"]
    fnow, fts = last_obs or (None, None)
    if s["last_c_ts"] and (not fts or s["last_c_ts"] + H > fts):
        fnow, fts = (s["last_c"] or 0) * 1e9, s["last_c_ts"] + H
    seen = row.get("first_seen_ts")
    entry = max(0.0, (seen - created) / H) if seen and created else 0.0
    rug = None
    if crash is not None and (crash[0] or 0) > 0:      # a crash read with minute candles; n_min = 0 = nothing to read
        rug = bool(crash[1])
    dead = s["ev"] is not None
    who, src = creator or (None, None)
    return {"pool": row["pool"], "launchpad": _launchpad(row), "name": row["name"], "token": row["token"],
            "created_ts": created, "event": s["ev"], "last": s["last"], "peak_x": round(s["peak_h"], 2),
            "fdv0": row["fdv0"], "fdv_now": fnow, "last_ts": fts,
            "entry_h": 0.0 if chain is not None or _drawn(uz, _launchpad(row), created) else entry, "chain": chain is not None,
            "ours": not (chain is not None and not chain),
            "rug": rug, "cause": "rug" if rug else ("slow" if dead and rug is False else None),
            "crash_min": crash[2] if rug else None,
            "pre_fdv": crash[3] * s["f0"] if rug and crash[3] is not None else None,
            "peak_fdv": s["peak"] * s["f0"], "long": s["long"],
            "known_h": s["ev"] if dead else s["last"], "creator": who, "creator_src": src, "prior": None,
            "fin": s["fin"], "alive_h": s["alive_h"], "life": life[1] if life else None, "px": s.get("px")}


def fates(con, silent_zero=None, now=None):
    """One row per graduation of the sample, by the one rule.

    The keys of 8 Dec (pool, launchpad, name, token, created_ts, event, last, peak_x, fdv0, fdv_now, last_ts) keep
    their meaning; `event` and `last` now reach past the first week where day candles exist. New keys:
      entry_h      the age in hours at which we first saw the graduation (0 for the pools of a complete on-chain day, and
                   for those drawn by their address, _drawn: counted from a late first look they would live too long)
      chain, ours  listed in the complete on-chain sample; ours = False only for a pool that sample found and we had not
      rug          True / False from the crash read of the first 6 hours, None when there is no such read
      cause        'rug', 'slow' (dead and the crash read found no rug) or None (alive, or dead without a crash read)
      crash_min    the minute of the crash (rugs only); pre_fdv = FDV just before it
      peak_fdv     the highest FDV at an hourly or daily close up to the death (or to date)
      long         it has day points; known_h = the age to which its fate is known (the death, else the last point)
      creator, creator_src   the creator wallet and where it was read ('gt', 'curve' ...); None when unknown or a
                   program-derived address
      prior        earlier graduations from the same creator (created strictly before), also the ones the tracker only
                   counts (_outside); None if unknown
      fin, alive_h, life     week read (marker), alive at the end of the hourly path, status of the day-candle read
      px           {"24", "72", "168": price against the open of the first hourly candle, or None}, or None (_px)
    Each pool's fate is computed while its rows stream past; only this small row is kept, never a path. silent_zero:
    None = analyze.SILENT_ZERO. `now` is accepted for the callers' convenience; no fate depends on it."""
    sz = A.SILENT_ZERO if silent_zero is None else bool(silent_zero)
    pools = {r["pool"]: r for r in _dicts(con, "SELECT * FROM pools")}
    if not pools:
        return []
    st = {}
    for pool, fin, c in _candle_groups(con):
        row = pools.get(pool)
        if row is None or not row["created_ts"] or not c:
            continue
        st[pool] = _hourly_state(row, c, fin, sz)
    last_obs, own_from = {}, _own_from(con)
    for pool, o in _groups(con, "SELECT pool, ts, age_h, price, vol_h24, fdv FROM obs ORDER BY pool, ts"):
        row = pools.get(pool)
        if row is None:
            continue
        last_obs[pool] = (o[-1][5], o[-1][1])
        if pool not in st:
            st[pool] = _obs_state(row, o, own_from)
    life = {r[0]: (r[1], r[2]) for r in _rows(con, "SELECT pool, read_ts, status FROM life")}
    if life:
        for pool, d in _groups(con, "SELECT pool, ts, c, v FROM daily ORDER BY pool, ts"):
            s = st.get(pool)
            if s:
                _extend(s, pools[pool]["created_ts"], d, life.get(pool))
    crash = {r[0]: r[1:] for r in _rows(con, "SELECT pool, n_min, crash, crash_min, pre_x FROM crash")}
    by_tok = {}
    for tok, src, who, pda in _rows(con, "SELECT token, src, creator, pda FROM creators"):
        by_tok.setdefault(tok, []).append((src, who, pda))
    chain = {r[0]: r[1] for r in _rows(con, "SELECT pool, ours FROM chain_cohort")}
    out, uz = [], uzorak(con)
    for pool, s in st.items():
        if s is None:
            continue
        row = pools[pool]
        cr = by_tok.get(row["token"])
        out.append(_row(row, s, last_obs.get(pool), crash.get(pool), _pick_creator(cr) if cr else None,
                        chain.get(pool), life.get(pool), uz))
    out = A.first_per_token(out)   # one graduation per token (its earliest pool)
    _set_prior(out, _outside(con))
    return out


def _set_prior(rows, outside):
    by = {}
    for r in rows:
        if r["creator"]:
            by.setdefault(r["creator"], []).append(r)
    for who, items in by.items():
        ts = sorted([x["created_ts"] or 0 for x in items] + outside.get(who, []))
        for x in items:
            x["prior"] = bisect.bisect_left(ts, x["created_ts"] or 0)


# ---------- one pool, with per-pool queries (the token check) ----------------------------------------------------------

def _pool_row(con, pool):
    r = _dicts(con, "SELECT * FROM pools WHERE pool=?", (pool,))
    return r[0] if r else None


def _light(con, row):
    """(in the sample, order) of one pool without reading its path: the same test fates() applies (a price at
    graduation, at least one point, a graduation-sized FDV). order = its place among pools of one token created in
    the same second (pools with candles first, then by address), as fates() meets them."""
    c1 = _rows(con, "SELECT o FROM candles WHERE pool=? AND ts>0 ORDER BY ts LIMIT 1", (row["pool"],))
    if c1 and row["created_ts"]:
        p0 = row["price0"] or c1[0][0]
        return bool(p0 and A.is_grad(row["fdv0"] or (p0 or 0) * 1e9)), (0, row["pool"])
    p0 = row["price0"]
    has = _rows(con, "SELECT 1 FROM obs WHERE pool=? AND age_h IS NOT NULL LIMIT 1", (row["pool"],))
    return bool(p0 and has and A.is_grad(row["fdv0"] or (p0 or 0) * 1e9)), (1, row["pool"])


def _token_pool(con, token):
    """The pools row that stands for a token in the sample (its earliest graduation-sized pool), or None."""
    best = None
    for r in _dicts(con, "SELECT * FROM pools WHERE token=?", (token,)):
        ok, order = _light(con, r)
        if not ok:
            continue
        key = (r["created_ts"] or 0, order)
        if best is None or key < best[0]:
            best = (key, r)
    return best[1] if best else None


def _creator_of(con, token):
    cr = _rows(con, "SELECT src, creator, pda FROM creators WHERE token=?", (token,))
    return _pick_creator(cr) if cr else (None, None)


def _creator_pools(con, creator):
    """The pools rows of the sample's graduations whose creator is this wallet, oldest first."""
    out = []
    for (tok,) in _rows(con, "SELECT DISTINCT token FROM creators WHERE creator=?", (creator,)):
        if not tok or _creator_of(con, tok)[0] != creator:
            continue
        r = _token_pool(con, tok)
        if r is not None:
            out.append(r)
    out.sort(key=lambda r: (r["created_ts"] or 0, r["pool"]))
    return out


def _one(con, row, sz):
    """The fates() row of one pools row (prior not set), or None when the pool is not a graduation of the sample."""
    pool = row["pool"]
    c, fin = [], False
    for ts, o, cl, v in _rows(con, "SELECT ts, o, c, v FROM candles WHERE pool=? ORDER BY ts", (pool,)):
        if ts > 0:
            c.append((ts, o, cl, v))
        elif ts == -1:
            fin = True
    o = _rows(con, "SELECT pool, ts, age_h, price, vol_h24, fdv FROM obs WHERE pool=? ORDER BY ts", (pool,))
    if c and row["created_ts"]:
        s = _hourly_state(row, c, fin, sz)
    else:
        s = _obs_state(row, o, _own_from(con)) if o else None
    if s is None:
        return None
    lf = _rows(con, "SELECT read_ts, status FROM life WHERE pool=?", (pool,))
    lf = lf[0] if lf else None
    if lf:
        _extend(s, row["created_ts"], _rows(con, "SELECT pool, ts, c, v FROM daily WHERE pool=? ORDER BY ts", (pool,)),
                lf)
    cr = _rows(con, "SELECT n_min, crash, crash_min, pre_x FROM crash WHERE pool=?", (pool,))
    ch = _rows(con, "SELECT ours FROM chain_cohort WHERE pool=?", (pool,))
    who = _creator_of(con, row["token"]) if row["token"] else None
    return _row(row, s, (o[-1][5], o[-1][1]) if o else None, cr[0] if cr else None, who, ch[0][0] if ch else None, lf,
                uzorak(con))


def fate_one(con, pool, silent_zero=None, prior=True):
    """The row fates() gives for this pool, read with per-pool queries (the token check runs it on a request). None
    when the pool is unknown or is not the graduation of its token in the sample. prior=False leaves the count of the
    creator's earlier graduations out (None): it walks every token of that wallet, and the app's tile prints none."""
    sz = A.SILENT_ZERO if silent_zero is None else bool(silent_zero)
    row = _pool_row(con, pool)
    if row is None:
        return None
    out = _one(con, row, sz)
    if out is None:
        return None
    if row["token"]:
        best = _token_pool(con, row["token"])
        if best is None or best["pool"] != pool:
            return None
    if prior and out["creator"]:
        mine = row["created_ts"] or 0
        out["prior"] = sum(1 for t in [r["created_ts"] or 0 for r in _creator_pools(con, out["creator"])]
                           + _outside(con, out["creator"]).get(out["creator"], []) if t < mine)
    return out


# ---------- a creator's earlier graduations ------------------------------------------------------------------------

def _month(ts):
    return time.strftime("%Y-%m", time.gmtime(ts))


def month_rates(d_lt2):
    """{'YYYY-MM': share of that month's graduations that died within a day}, as found, from the data block's months
    (only months whose 24-hour value is shown). The base rate a creator's record is compared with."""
    out = {}
    for m in (d_lt2 or {}).get("months") or []:
        try:
            s = m["cp"]["24"]
            if m["ripe"]["24"] and s is not None:
                out[m["key"]] = round(1 - s, 4)
        except (KeyError, TypeError):
            continue
    return out


def _fate_word(r, now):
    if r["rug"]:
        return "rug"
    if r["event"] is not None:
        return "slow"
    return "alive" if now - (r["created_ts"] or 0) >= 168 * H else "young"


def _history(rows, now, limit=5, rates=None):
    """The counts of creator_history() from fates rows (any order)."""
    rows = sorted(rows, key=lambda r: (-(r["created_ts"] or 0), r["pool"]))
    died = old24 = alive7 = old7 = rugs = known = 0
    exp, var, exp_ok = 0.0, 0.0, rates is not None
    for r in rows:
        age = (now - (r["created_ts"] or 0)) / H
        ev, kn = r["event"], r["known_h"]
        if age >= 24 and ((ev is not None and ev <= 24) or (kn is not None and kn >= 24)):
            old24 += 1
            died += 1 if ev is not None and ev <= 24 else 0
            p = (rates or {}).get(_month(r["created_ts"] or 0))
            if p is None:
                exp_ok = False
            else:
                exp += p
                var += p * (1 - p)
        if age >= 168 and ((ev is not None and ev <= 168) or (kn is not None and kn >= 168)):
            old7 += 1
            alive7 += 0 if ev is not None and ev <= 168 else 1
        if r["rug"] is not None:
            known += 1
            rugs += 1 if r["rug"] else 0
    expected = round(exp, 2) if exp_ok and old24 else None
    stands = bool(expected is not None and old24 >= REPEAT_MIN and died - exp >= STAND_MIN
                  and died - exp >= STAND_Z * (var ** 0.5))
    ts = [r["created_ts"] for r in rows if r["created_ts"]]
    return {"n": len(rows), "died_24h": died, "old_24h": old24, "expected_died_24h": expected, "stands_out": stands,
            "rugs": rugs, "rugs_known": known, "alive_7d": alive7, "old_7d": old7,
            "first_ts": min(ts) if ts else None, "last_ts": max(ts) if ts else None,
            "items": [{"pool": r["pool"], "name": safe_name(r["name"]), "created_ts": r["created_ts"],
                       "fate": _fate_word(r, now)} for r in rows[:max(0, limit)]]}


# A token name sits next to a listed wallet address: the creator chose it, so it must not put a label word, an X handle
# or a link beside the address (review F6). Words in English and Croatian; a name that carries one is not shown.
LABEL_WORDS = ("scam", "rug", "fraud", "thief", "steal", "ponzi", "honeypot", "prevar", "lopov", "varalic", "krad",
               "prijevar")
_NAME_DROP = re.compile(r"(?i)https?://\S+|www\.\S+|@\w+|\b[\w-]+\.(?:com|io|xyz|net|org|app|fun|me|gg)\b\S*")


def safe_name(name):
    """The token name as it may stand next to a wallet address: handles and links removed; None when what is left is
    empty or carries a label word."""
    if not isinstance(name, str):
        return None
    s = " ".join(_NAME_DROP.sub(" ", name).split())
    if not s or any(w in s.lower() for w in LABEL_WORDS):
        return None
    return s


def creator_history(con, creator, before_ts=None, limit=5, exclude_pool=None, month_rates=None, now=None):
    """The graduations of the sample launched by one creator wallet, as counts and the newest `limit` rows.

    Only graduations created strictly before `before_ts` (None = all) and never `exclude_pool`: for a token being
    checked this is what the wallet had launched before it, nothing later. Counts:
      n                  graduations we tracked from this wallet; with "outside" (only when there are any) as the part
                         of them that is only counted, outside the random sample (_outside): the rest of the counts
                         knows nothing of those
      old_24h, died_24h  of them, at least a day old with a known first day, and how many died within that day
      expected_died_24h  how many of those would have died within a day at the rate of all graduations of the same
                         months (month_rates(...)); None without the rates
      stands_out         the record is clearly worse than that base rate (the rule is internal)
      rugs, rugs_known   rugs in the first 6 hours, among those with a crash read
      alive_7d, old_7d   alive after 7 days, among those at least 7 days old with a known first week
      items[].fate       'rug', 'slow' (dead, no rug measured), 'alive', 'young' (alive, younger than 7 days)
    A wallet with more than HIST_MAX graduations is read for its newest HIST_MAX only (`n` stays the full count)."""
    now = time.time() if now is None else now
    empty = _history([], now)
    if not creator:
        return empty
    rows = [r for r in _creator_pools(con, creator)
            if r["pool"] != exclude_pool and (before_ts is None or (r["created_ts"] or 0) < before_ts)]
    n = len(rows)
    sz = A.SILENT_ZERO
    got = [x for x in (_one(con, r, sz) for r in rows[-HIST_MAX:]) if x is not None]
    out = _history(got, now, limit, month_rates)
    if n > len(got):
        out["n"] = n
        out["stands_out"] = False
        ts = [r["created_ts"] for r in rows if r["created_ts"]]
        out["first_ts"] = min(ts) if ts else out["first_ts"]
    return _with_outside(out, [t for t in _outside(con, creator).get(creator, []) if before_ts is None or t < before_ts])


def _with_outside(h, ts):
    """A creator's counts `h` with its graduations outside the random sample (their creation times)."""
    if not ts:
        return h
    span = [t for t in (h["first_ts"], h["last_ts"], *ts) if t]
    return dict(h, n=h["n"] + len(ts), outside=len(ts), first_ts=min(span), last_ts=max(span))


# ---------- which wallets may be listed ------------------------------------------------------------------------------

def show_wallets():
    """The owner's switch for wallet addresses on the pages and in the public data: on unless it is set to "0"."""
    return os.environ.get("LONGTAIL_SHOW_WALLETS", "1") != "0"


# 9.12. (review F4, main session): seller addresses go on no public surface before 11 Dec 2026 (00:00 CET) and only
# after the review of the listed wallets: the owner turns LONGTAIL_SHOW_SELLERS on once it is done. Until both hold,
# the sellers' counts stay and every seller address is blank, whether or not the tables have rows.
SELLERS_FROM_TS = 1796943600


def sellers_public(now=None):
    """May seller addresses be listed? Not before SELLERS_FROM_TS and only with the owner's switch on (off by default),
    and never with the wallet switch off."""
    now = time.time() if now is None else now
    return (show_wallets() and now >= SELLERS_FROM_TS
            and os.environ.get("LONGTAIL_SHOW_SELLERS", "0") == "1")


def not_shown():
    """The addresses that are never listed (service, router, exchange and market-maker wallets): one per line in
    longtail/not_shown.txt, `#` starts a comment. A missing file is an empty list."""
    out = set()
    try:
        with open(NOT_SHOWN_FILE, encoding="utf-8") as f:
            for line in f:
                w = line.split("#", 1)[0].strip()
                if w:
                    out.add(w)
    except OSError:
        pass
    return out


def _on_curve(wallet):
    """True when the address is an ordinary key (a point on the ed25519 curve), False for a program-derived address
    or anything that is not a 32-byte base58 address."""
    try:
        from longtail import pumpcurve
        raw = pumpcurve.b58decode(wallet)
        return len(raw) == 32 and pumpcurve.on_curve(raw)
    except Exception:  # noqa: BLE001  not an address: not listable
        return False


def _listable(wallet, kind, hidden):
    """kind = (owner, executable) of the wallet's account as read on-chain, or None when it was never read."""
    if not wallet or wallet in hidden or kind is None or not _on_curve(wallet):
        return False
    owner, executable = kind
    if executable:
        return False
    return owner == SYSTEM_PROGRAM or not owner   # an ordinary wallet, or an emptied one (its account is gone)


def listable(con, wallet):
    """May this wallet's address be listed? Only an ordinary wallet: not in not_shown.txt, not a program-derived
    address, and its account as read on-chain is owned by the System Program and not executable, or no longer exists
    (an emptied wallet). A wallet whose account was never read is not listable."""
    k = _rows(con, "SELECT owner, executable FROM wallet_kind WHERE wallet=?", (wallet,))
    return _listable(wallet, (k[0][0] or "", k[0][1]) if k else None, not_shown())


# ---------- groups: survival per checkpoint with its counts --------------------------------------------------------

def _complete(r):
    """Seen from the start: found within the first hour, or a pool of a complete on-chain day."""
    return r["entry_h"] < COMPLETE_ENTRY_H or r["chain"]


def _age_h(r, now):
    return (now - (r["created_ts"] or 0)) / H


def _life_cov(rows, now, cp, entry=True):
    """(due, done) day-candle reads for a checkpoint after the first week: due = pools whose week was read, alive at
    its end, seen before the checkpoint and at least a day past it; done = the read is finished."""
    due = done = 0
    for r in rows:
        if r["fin"] and r["alive_h"] and (not entry or r["entry_h"] < cp) and _age_h(r, now) >= cp + 24:
            due += 1
            done += 1 if r["life"] in LIFE_OK else 0
    return due, done


def _table(rows, now, cps=CPS2, entry=True):
    """Kaplan-Meier of a group at each checkpoint with the counts that decide whether a value is shown.

    entry=True: delayed entry (each row counts from the age at which we saw it); entry=False: every row from age 0,
    "as found". Per checkpoint: s (None when not shown), lo, hi (95 % band), n_risk, min_risk (the smallest risk set
    at a death since the previous checkpoint; 0 when, after the first week, a whole day had nobody at risk), old (rows
    seen before the checkpoint that are at least that old), known (of those that entered, the ones whose state at
    the checkpoint is settled), ripe. Internal rule for ripe: to 7 days, enough rows are old enough; after 7 days also enough rows
    with a settled state, no thin risk set since the previous checkpoint, nearly all due day-candle reads finished,
    and every earlier checkpoint from 7 days on shown as well."""
    items = [(r["event"], r["last"]) for r in rows]
    ent = [r["entry_h"] for r in rows] if entry else None
    res, curve = A.km(items, cps, entry=ent)
    steps, exits, entries = A._km_prep(items, ent)
    band = A.km_band(steps, cps)
    out, chain_ok, cov = {}, True, {}
    for cp in cps:
        old = known = 0
        for r in rows:
            en = r["entry_h"] if entry else 0.0
            if en >= cp:
                continue
            if _age_h(r, now) >= cp:
                old += 1
            ev, kn = r["event"], r["known_h"]
            if kn is not None and kn > en and ((ev is not None and ev <= cp) or kn >= cp):
                known += 1
        n_risk = res[cp]["at_risk"]
        min_risk = res[cp].get("min_risk", n_risk)
        ripe = old >= A.MIN_GROUP
        if cp > 168:
            # a stretch with nobody at risk has no death to show it: look at every whole day since the previous
            # checkpoint, and read an empty day as a risk set of zero
            t = max((c for c in cps if c < cp), default=0) + 24
            while t < cp and min_risk:
                if not A._risk(exits, entries, t):
                    min_risk = 0
                t += 24
            due, done = cov[cp] = _life_cov(rows, now, cp, entry)
            ripe = bool(ripe and chain_ok and known >= A.MIN_GROUP and min_risk >= A.MIN_GROUP and due > 0
                        and done >= LIFE_DONE * due)
        if cp >= 168:
            chain_ok = chain_ok and ripe
        lo, hi = band[cp]
        out[cp] = {"s": round(res[cp]["survival"], 4) if ripe else None,
                   "lo": round(lo, 4) if ripe and lo is not None else None,
                   "hi": round(hi, 4) if ripe and hi is not None else None,
                   "n_risk": n_risk, "min_risk": min_risk, "old": old, "known": known, "ripe": ripe}
    n_entered = sum(1 for r in rows if r["known_h"] is not None and r["known_h"] > (r["entry_h"] if entry else 0.0))
    return {"cp": out, "raw": res, "curve": curve, "steps": steps, "n_entered": n_entered, "life": cov}


def _last_ripe(tab):
    ripe = [cp for cp, v in tab["cp"].items() if v["ripe"]]
    return max(ripe) if ripe else None


def _dropped(rows):
    """(dead, unread): the graduations that never enter the risk set under delayed entry. dead = already dead at the
    age we found them (coverage.entry_dropped). unread = still alive at the end of what is read of them, which ends
    before we found them: not dead, only not followed that far yet (day candles not read, or a gap before them)."""
    dead = sum(1 for r in rows if r["event"] is not None and r["event"] <= r["entry_h"])
    never = sum(1 for r in rows if r["known_h"] is None or r["known_h"] <= r["entry_h"])
    return dead, never - dead


def _pts(tab, cap=200):
    """The step curve of a group as [[age_h, survival], ...] from [0, 1], cut at its last shown checkpoint (with a
    closing point there) and thinned to at most `cap` points; the last step before each checkpoint is always kept
    (so a cap smaller than the checkpoints plus the two end points cannot be met; the pages ask for 200 and 60)."""
    cut = _last_ripe(tab)
    pts = [[0.0, 1.0]]
    if cut is None:
        return pts
    curve = [(t, s) for t, s in tab["curve"] if t <= cut]
    room = max(0, cap - 2)                                  # the start above and the closing point below
    if len(curve) > room:
        ts = [t for t, _s in curve]
        idx = {len(curve) - 1} | {j for j in (bisect.bisect_right(ts, cp) - 1 for cp in tab["cp"]) if j >= 0}
        free = max(0, room - len(idx))                      # what is left after the steps that are always kept
        idx |= {int(i * len(curve) / free) for i in range(free)}
        curve = [curve[i] for i in sorted(idx)]
    pts += [[round(t, 3), round(s, 4)] for t, s in curve]
    if pts[-1][0] < cut:
        pts.append([float(cut), pts[-1][1]])
    return pts


def _kinds(con):
    return {r[0]: (r[1] or "", r[2]) for r in _rows(con, "SELECT wallet, owner, executable FROM wallet_kind")}


def _creator_groups(rows):
    by = {}
    for r in rows:
        if r["creator"]:
            by.setdefault(r["creator"], []).append(r)
    return by


def _sens_shares(con, rows):
    """{variant: rugs} over `rows` (which all have a crash read) for the crash rule's sensitivity variants, read from
    crash.sens ("70/5:1,90/5:0,80/3:1,80/10:1"). Internal: it only decides whether a rug share is printed as "about"."""
    want = {r["pool"] for r in rows}
    out = {}
    for pool, sens in _rows(con, "SELECT pool, sens FROM crash WHERE n_min > 0"):
        if pool not in want:
            continue
        for part in (sens or "").split(","):
            k, _, v = part.partition(":")
            if k and v in ("0", "1"):
                out[k] = out.get(k, 0) + int(v)
    return out


# ---------- the data block every page reads ------------------------------------------------------------------------

LAUNCHPADS = ("pump.fun", "letsbonk", "bags")
FDV_BANDS = ("<$50k", "$50-100k", ">=$100k")              # analyze.bucket_fdv
SHORT_CPS = (1, 6, 24, 72, 168)
SMALL_N = 100
ABOUT_MARGIN = 0.05       # the variants of the crash rule may differ by this much before a rug share reads "about"
MONTH_COMPLETE = 0.9      # a month is "seen from the start" when this share of its graduations is
WHERE = (("lt30k", 30_000), ("30to50k", 50_000), ("50to100k", 100_000), ("100to250k", 250_000),
         ("250kto1m", 1_000_000), ("ge1m", float("inf")))
DEATH_BINS = (("lt1h", 0, 1), ("1to6h", 1, 6), ("6to24h", 6, 24), ("1to3d", 24, 72), ("3to7d", 72, 168),
              ("7to30d", 168, 720), ("30to90d", 720, 2160))
RUG_MINUTES = (("lt5", 5), ("5to15", 15), ("15to30", 30), ("30to60", 60), ("60to120", 120),
               ("120to360", float("inf")))
LATEST_N = 30


def _band(v, bands=WHERE):
    for i, (_k, top) in enumerate(bands):
        if v < top:
            return i
    return len(bands) - 1


def _since(rows):
    """Start of the first UTC day of the latest unbroken run of days on which we saw graduations from the start."""
    days = {r["created_ts"] // DAY for r in rows if r["created_ts"] and r["entry_h"] < COMPLETE_ENTRY_H}
    if not days:
        return None
    d = max(days)
    while d - 1 in days:
        d -= 1
    return d * DAY


def _group_block(rows, now):
    tab = _table(rows, now)
    return {"n": len(rows), "n_entered": tab["n_entered"], "small": tab["n_entered"] < SMALL_N,
            "pts": _pts(tab), "cp": {str(cp): v for cp, v in tab["cp"].items()}}, tab


def _half_dead(tab):
    cut = _last_ripe(tab)
    for t, s in tab["curve"]:
        if cut is None or t > cut:
            break
        if s <= 0.5:
            return round(t, 2)
    return None


def _eta(tab, comp, since, now):
    """When a checkpoint after the first week can first be shown: the day enough graduations seen from the start
    are old enough for about MIN_GROUP of them to be still alive there (never earlier than the next daily read)."""
    ripe = [cp for cp in (168,) + LONG_CPS if tab["cp"][cp]["ripe"]]
    s_last = tab["raw"][max(ripe)]["survival"] if ripe else None
    olds = sorted(r["created_ts"] for r in comp if r["created_ts"])
    out = {}
    for cp in LONG_CPS:
        out[str(cp)] = None
        if tab["cp"][cp]["ripe"] or not s_last or s_last <= 0 or not olds:
            continue
        k = int(math.ceil(A.MIN_GROUP / s_last))
        if len(olds) >= k:
            base = olds[k - 1]
        elif since is not None:
            per_day = sum(1 for c in olds if c >= since) / max(1.0, (now - since) / DAY)
            if per_day <= 0:
                continue
            base = since + k / per_day * DAY
        else:
            continue
        out[str(cp)] = int(max(base + (cp + 24) * H, now + DAY))
    return out


def _deaths(tab, rows, comp):
    span = [(r["entry_h"], r["known_h"]) for r in rows if r["known_h"] is not None and r["known_h"] > r["entry_h"]]
    share, deaths, n_risk = [], [], []
    for _k, a, b in DEATH_BINS:
        s_a = 1.0 if a == 0 else tab["raw"][a]["survival"]
        share.append(round(s_a - tab["raw"][b]["survival"], 4) if tab["cp"][b]["ripe"] else None)
        deaths.append(sum(d for t, d, _n in tab["steps"] if a < t <= b))
        # 9.12. (review N3): "at risk at its start" is the risk set at the window start (seen before it and alive at
        # it); the first hour has no earlier age, so it counts the graduations followed during it
        n_risk.append(tab["raw"][a]["at_risk"] if a > 0 and a in tab["raw"] else
                      sum(1 for en, ex in span if en < b and ex > a))
    mins = sorted(r["crash_min"] for r in comp if r["rug"] and r["crash_min"] is not None)
    per = [0] * len(RUG_MINUTES)
    for m in mins:
        per[_band(m, RUG_MINUTES)] += 1
    q = [round(mins[min(len(mins) - 1, int(i * (len(mins) - 1) / 20))], 1) for i in range(21)] if mins else []
    return {"bins": [k for k, _a, _b in DEATH_BINS], "share": share, "deaths": deaths, "n_risk": n_risk,
            "n": len(rows),
            "rug_minutes": {"bins": [k for k, _t in RUG_MINUTES], "n": per, "total": len(mins),
                            "median_min": round(statistics.median(mins), 1) if mins else None, "q": q}}


def _where_counts(rows):
    rug, slow = [0] * len(WHERE), [0] * len(WHERE)
    for r in rows:
        if r["rug"]:
            if r["pre_fdv"] is not None:
                rug[_band(r["pre_fdv"])] += 1
        elif r["cause"] == "slow" and r["peak_fdv"] is not None:
            slow[_band(r["peak_fdv"])] += 1
    return {"rug": rug, "slow": slow, "n_rug": sum(rug), "n_slow": sum(slow)}


def _where(rows, comp):
    w = _where_counts(comp)

    def top(counts):
        return WHERE[counts.index(max(counts))][0] if any(counts) else None
    return {"bands": [k for k, _t in WHERE], "rug": w["rug"], "slow": w["slow"], "n_rug": w["n_rug"],
            "n_slow": w["n_slow"], "top_rug_band": top(w["rug"]), "top_slow_band": top(w["slow"]),
            # 9.12. (review N6): only the graduations found later, so the row labelled that way does not hold the
            # complete cohort of the row above it a second time
            "as_found": _where_counts([r for r in rows if not _complete(r)])}


def _settled7(r):
    """The fate at 7 days is known: a rug, a death by 7 days, or followed to at least 7 days (review N10: an obs-only
    pool last read at 162 h is not 'alive at 7 days')."""
    return bool(r["rug"]) or (r["event"] is not None and r["event"] <= 168) \
        or r.get("known_h") is None or r["known_h"] >= 168


def _rug_row(key, rows, **more):
    rows = [r for r in rows if _settled7(r)]
    rug = sum(1 for r in rows if r["rug"])
    slow = sum(1 for r in rows if not r["rug"] and r["event"] is not None and r["event"] <= 168)
    return {"key": key, "n": len(rows), "rug": rug, "slow": slow, "alive": len(rows) - rug - slow, **more}


def _month_complete(rows):
    """{month: True when nearly all of its graduations were seen from the start}."""
    by = {}
    for r in rows:
        if r["created_ts"]:
            m = by.setdefault(_month(r["created_ts"]), [0, 0])
            m[0] += 1
            m[1] += 1 if _complete(r) else 0
    return {k: v[1] >= MONTH_COMPLETE * v[0] for k, v in by.items()}


def _rugs(con, rows, comp, now, month_ok):
    c6 = [r for r in comp if _age_h(r, now) >= 6 and r["rug"] is not None]
    rug6 = sum(1 for r in c6 if r["rug"])
    shares = [rug6 / len(c6)] + [v / len(c6) for v in _sens_shares(con, c6).values()] if c6 else []
    old = [r for r in rows if r["rug"] is not None and _age_h(r, now) >= RUG_MIN_AGE_H]
    old_c = [r for r in old if _complete(r)]
    by = {}
    for r in old:
        by.setdefault(_month(r["created_ts"] or 0), []).append(r)
    return {"min_age_h": RUG_MIN_AGE_H,
            "share6h": {"n": len(c6), "rug": rug6, "about": bool(shares and max(shares) - min(shares) > ABOUT_MARGIN)},
            "rows": [_rug_row("all", old_c)] + [_rug_row(lp, [r for r in old_c if r["launchpad"] == lp])
                                                for lp in LAUNCHPADS],
            "months": [_rug_row(m, by[m], complete=bool(month_ok.get(m))) for m in sorted(by)]}


def _below(comp, now):
    """9.12. (HK5): alive above, alive below or dead against the graduation price at 1, 3 and 7 days. One group: the
    graduations seen from the start (the complete cohort) whose graduation price is the open of their first hourly
    candle (px, the same definition for every token). At each age only the tokens old enough that we know how they
    stood: dead by the tracker's rule by then, or alive with a price at that age (a path that stops short is not
    counted). above + below + dead = n; ripe once n reaches the tracker's smallest group."""
    out = []
    for cp in BELOW_CPS:
        above = below = dead = 0
        for r in comp:
            px = r.get("px")
            if not isinstance(px, dict) or _age_h(r, now) < cp:
                continue
            if r["event"] is not None and r["event"] <= cp:
                dead += 1
                continue
            x = px.get(str(cp))
            if x is None:
                continue
            if x >= 1:
                above += 1
            else:
                below += 1
        n = above + below + dead
        out.append({"h": cp, "n": n, "above": above, "below": below, "dead": dead, "ripe": n >= A.MIN_GROUP})
    return {"cps": out}


def _examples(rows, kinds, hidden):
    """9.12. (HK5): two real graduations for the one-click examples of the judges' page (the page itself never shows
    their addresses; the check resolves them): the newest rug in its first 6 hours, and the newest graduation from a
    wallet with at least REPEAT_MIN earlier graduations whose address the check may show. None where there is none."""
    rug = [r for r in rows if r["rug"] and r["pool"] and r["created_ts"]]
    rug_pool = max(rug, key=lambda r: r["created_ts"])["pool"] if rug else None
    rep = [r for r in rows if r["pool"] and r["created_ts"] and (r["prior"] or 0) >= REPEAT_MIN
           and _listable(r["creator"], kinds.get(r["creator"]), hidden)]
    # review 9.12.: two links that open the same token read as a mistake; the creator example is another pool when
    # there is one
    best = max(rep, key=lambda r: (r["pool"] != rug_pool, r["created_ts"])) if rep else None
    return {"rug": rug_pool, "creator": {"pool": best["pool"], "prior": best["prior"]} if best else None}


def _months(con, rows, now, window, month_ok):
    """Per graduation month, the graduations we hold ourselves, as found (no entry): what the capture looked like,
    never a trend. coverage = ours against the pump.fun migrations counted on-chain on the same days."""
    cap = {"migr": {}, "onchain": {}}
    for day, src, n in _rows(con, "SELECT day, src, n FROM capture_days WHERE src IN ('migr', 'onchain')"):
        if day and n is not None:
            cap[src][day] = n
    by, per_day = {}, Counter()
    for r in rows:
        if r["ours"] and r["created_ts"]:
            by.setdefault(_month(r["created_ts"]), []).append(r)
            if r["launchpad"] == "pump.fun":
                per_day[time.strftime("%Y-%m-%d", time.gmtime(r["created_ts"]))] += 1
    outside = Counter(time.strftime("%Y-%m-%d", time.gmtime(t)) for t, in
                      _rows(con, "SELECT created_ts FROM own_new WHERE state = 'izvan'"))
    per_day.update(outside)       # "found per day" and the coverage count the ones outside the random sample too
    out = []
    for m in sorted(by):
        items = by[m]
        tab = _table(items, now, CPS2, entry=False)
        y, mo = int(m[:4]), int(m[5:7])
        start = calendar.timegm((y, mo, 1, 0, 0, 0))
        end = calendar.timegm((y + (mo == 12), mo % 12 + 1, 1, 0, 0, 0))
        lo = max(start, (window["first_ts"] or start) // DAY * DAY)
        hi = min(end, ((window["last_ts"] or end) // DAY + 1) * DAY, max(lo + DAY, int(now)))   # today counts as elapsed
        days = max(1.0, (hi - lo) / DAY)
        src = next((s for s in ("migr", "onchain") if any(d.startswith(m) for d in cap[s])), None)
        cov = migr_day = ours_day = None
        if src:
            counted = [d for d in cap[src] if d.startswith(m)]
            total = sum(cap[src][d] for d in counted)
            ours = sum(per_day[d] for d in counted)
            cov = round(ours / total, 4) if total else None
            if cov is not None:   # both counted over the same days: what the coverage sentence prints
                migr_day, ours_day = round(total / len(counted), 1), round(ours / len(counted), 1)
        found = len(items) + sum(k for d, k in outside.items() if d.startswith(m))
        out.append({"key": m, "n": len(items), "per_day": round(found / days, 1),
                    "migr_per_day": migr_day, "ours_per_day": ours_day,
                    "cp": {str(cp): v["s"] for cp, v in tab["cp"].items()},
                    "ripe": {str(cp): v["ripe"] for cp, v in tab["cp"].items()},
                    "coverage": cov, "coverage_src": src if cov is not None else None,
                    "complete": bool(month_ok.get(m))})
    return out


def _creators(con, rows, comp, now, since, rates, show, kinds, hidden):
    by, outside = _creator_groups(rows), _outside(con)
    all_of = {w: len(by.get(w, ())) + len(outside.get(w, ())) for w in {**by, **outside}}
    n_known = sum(all_of.values())
    multi = {w: by.get(w, []) for w, n in all_of.items() if n >= REPEAT_MIN}
    known_c = [r for r in comp if r["creator"]]
    repeat_n = sum(1 for r in known_c if (r["prior"] or 0) >= 1)
    base = _table(comp, now, SHORT_CPS)
    groups = {}
    for key, lo, hi in (("first", 0, 0), ("1to2", 1, 2), ("3plus", 3, 10 ** 9)):
        g = [r for r in known_c if lo <= (r["prior"] or 0) <= hi]
        t = _table(g, now, SHORT_CPS)
        groups[key] = {"n": len(g), "s24": t["cp"][24]["s"], "s168": t["cp"][168]["s"],
                       "ripe24": t["cp"][24]["ripe"], "ripe168": t["cp"][168]["ripe"], "pts": _pts(t, 60)}
    top = []
    for w, rs in sorted(multi.items(), key=lambda kv: (-all_of[kv[0]], -sum(1 for r in kv[1] if r["rug"]), kv[0])):
        if len(top) >= TOP_N:
            break
        if not _listable(w, kinds.get(w), hidden):
            continue
        h = _with_outside(_history(rs, now, 3, rates), outside.get(w))
        top.append({"wallet": w if show else None, **({"outside": h["outside"]} if "outside" in h else {}),
                    "src": Counter([r["creator_src"] for r in rs] or ["curve"]).most_common(1)[0][0], "n": h["n"],
                    "died_24h": h["died_24h"], "old_24h": h["old_24h"],   # 9.12. (review N4): died of old_24h
                    "expected_died_24h": h["expected_died_24h"], "rugs": h["rugs"],
                    "rugs_known": h["rugs_known"], "alive_7d": h["alive_7d"], "old_7d": h["old_7d"],
                    "first_ts": h["first_ts"], "last_ts": h["last_ts"], "recent": h["items"] if show else []})
    out = {"n_known": n_known, "n_creators": len(all_of),
           "repeat_share": round(repeat_n / len(known_c), 4) if known_c else None, "repeat_n": repeat_n,
           "multi_share": round(sum(all_of[w] for w in multi) / n_known, 4) if n_known else None,
           "multi_wallets": len(multi),
           "base": {"n": len(comp), "s24": base["cp"][24]["s"], "s168": base["cp"][168]["s"], "since_ts": since},
           "groups": groups, "top": top}
    rug_of = {r["pool"]: r["creator"] for r in rows if r["rug"]}
    with_trades, dev_sold, any_row = set(), set(), False
    try:
        for pool, wallet, win in con.execute("SELECT pool, wallet, win FROM crash_sellers"):
            any_row = True
            if pool in rug_of:
                if win == "crash":
                    with_trades.add(pool)
                if wallet and wallet == rug_of[pool]:
                    dev_sold.add(pool)
    except sqlite3.Error as e:
        if not _missing(e):
            raise
        any_row = False
    if any_row:
        out["rug_dev_sold"] = {"rugs_with_trades": len(with_trades), "dev_sold": len(dev_sold & with_trades)}
    return out


def _sellers(con, rows, show, kinds, hidden):
    """Wallets that sold just before the crash in several rugs, far more often than sellers do on average."""
    early = {r[0] for r in _rows(con, "SELECT DISTINCT pool FROM crash_sellers WHERE src = 'early'")}
    mine = [r for r in rows if r["pool"] in early]
    ts = [r["created_ts"] for r in mine if r["created_ts"]]
    tot = _rows(con, "SELECT SUM(rugs_window), SUM(pools_sold), COUNT(*) FROM seller_stats")
    rugs_w, sold, n_stats = (tot[0][0] or 0, tot[0][1] or 0, tot[0][2] or 0) if tot else (0, 0, 0)
    top = []
    if n_stats and rugs_w and sold:
        need = SELL_LIFT * rugs_w / sold
        for w, p_s, r_w, usd, first, last in _rows(
                con, "SELECT wallet, pools_sold, rugs_window, usd_window, first_ts, last_ts FROM seller_stats "
                     "WHERE rugs_window >= ? AND pools_sold > 0 ORDER BY rugs_window DESC, pools_sold, wallet",
                (SELL_RUGS_MIN,)):
            if len(top) >= TOP_N:
                break
            if r_w / p_s < need or not _listable(w, kinds.get(w), hidden):
                continue
            top.append({"wallet": w if show else None, "rugs": r_w, "pools_sold": p_s, "usd": round(usd or 0, 2),
                        "first_ts": first, "last_ts": last})
    block = {"pools": len(mine),
             "rugs": sum(1 for r in mine if r["rug"] and r["crash_min"] is not None and r["crash_min"] <= 29),
             "first_ts": min(ts) if ts else None, "last_ts": max(ts) if ts else None,
             "base": {"rugs_window": rugs_w, "pools_sold": sold}, "top": top}
    # 9.12. (review UX-F8, BR-4, N16): the window is the tokens whose first 30 minutes of trades are stored (what the
    # night pass reads), so the section says what is being collected before the first pass has counted any wallet
    # 10.12. (Helius plan): early_trades now also holds only the first buys of the first 10 buyers of graduations
    # whose trades were never stored (their first buyers read on their own, table fb_read). Such a pool is not a
    # stored first 30 minutes: it counts only if it also has a sell row (an older trades read of the same pool). The
    # same one pass over the table as before (DISTINCT over at most two rows per pool: no sort of the trades), plus
    # the small fb_read.
    fb_only = {r[0] for r in _rows(con, "SELECT pool FROM fb_read")}
    stored = {r[0] for r in _rows(con, "SELECT DISTINCT pool, side = 'sell' FROM early_trades")
              if r[1] or r[0] not in fb_only}
    win = [r for r in rows if r["pool"] in stored] or mine
    wts = [r["created_ts"] for r in win if r["created_ts"]]
    cover = {"pools": len(win), "first_ts": min(wts) if wts else None, "last_ts": max(wts) if wts else None,
             "ready": bool(n_stats)}
    return block, cover


def _similar(rows, now):
    out = {}
    for lp in LAUNCHPADS:
        for b in FDV_BANDS:
            g = [r for r in rows if r["launchpad"] == lp and A.bucket_fdv(r["fdv0"]) == b]
            if not g:
                continue
            t = _table(g, now)
            comp = [r for r in g if _complete(r)]
            c6 = [r for r in comp if _age_h(r, now) >= 6 and r["rug"] is not None]
            out[f"{lp}|{b}"] = {
                "n": len(g),
                "cp": {str(cp): t["cp"][cp]["s"] for cp in LONG_CPS},
                "lo": {str(cp): t["cp"][cp]["lo"] for cp in LONG_CPS},
                "hi": {str(cp): t["cp"][cp]["hi"] for cp in LONG_CPS},
                "ripe": {str(cp): t["cp"][cp]["ripe"] for cp in LONG_CPS},
                "rug_share": round(sum(1 for r in c6 if r["rug"]) / len(c6), 4) if len(c6) >= A.MIN_GROUP else None,
                "n_rug_known": len(c6), "where_rug": _where_counts(comp)["rug"]}
    return out


def _min_read(con, table):
    r = _rows(con, f"SELECT MIN(read_ts) FROM {table}")
    return r[0][0] if r else None


def compute(con, now, rows):
    """The data block of Graduation Survival 2 (summary()["lt2"]) from the fates rows; plain JSON-able data.

    Survival under curve.groups, curve.cond7, deaths, similar and creators.groups is Kaplan-Meier with delayed entry:
    a graduation counts from the age at which we first saw it. Every key named as_found, and months, holds the
    pooled values of graduations as we found them (the method text, the month table and a grey reference line).
    A value that cannot be shown yet is None. Reads the small tables once; no network; writes nothing."""
    now = int(now)
    comp = [r for r in rows if _complete(r)]
    since = _since(rows)
    created = [r["created_ts"] for r in rows if r["created_ts"]]
    window = {"first_ts": min(created) if created else None, "last_ts": max(created) if created else None}
    show, kinds, hidden = show_wallets(), _kinds(con), not_shown()
    groups, tab = {}, None
    for key in ("all",) + LAUNCHPADS:
        groups[key], t = _group_block(rows if key == "all" else [r for r in rows if r["launchpad"] == key], now)
        tab = tab or t
    found = _table(rows, now, CPS2, entry=False)
    older = [r["created_ts"] for r in rows
             if r["created_ts"] and r["known_h"] is not None and r["known_h"] > max(168.0, r["entry_h"])]
    raw168 = tab["raw"][168]["survival"]
    cond_ok = {cp: bool(tab["cp"][cp]["ripe"] and raw168 > 0) for cp in LONG_CPS}
    month_ok = _month_complete(rows)
    months = _months(con, rows, now, window, month_ok)
    rates = month_rates({"months": months})
    sellers, sellers_cover = _sellers(con, rows, show and sellers_public(now), kinds, hidden)
    chain_days = _rows(con, "SELECT COUNT(DISTINCT day) FROM chain_cohort")
    long_due = long_done = 0
    for r in rows:
        if r["fin"] and r["alive_h"] and any(r["entry_h"] < cp and _age_h(r, now) >= cp + 24 for cp in LONG_CPS):
            long_due += 1
            long_done += 1 if r["life"] in LIFE_OK else 0
    c6 = [r for r in comp if _age_h(r, now) >= 6]
    a6 = [r for r in rows if _age_h(r, now) >= 6]
    gt = {r[0] for r in _rows(con, "SELECT token FROM creators WHERE src = 'gt'")}
    out = {
        "v": BLOCK_V, "computed": now, "window": window, "n": len(rows), "show_wallets": show,
        "cohort": {"since_ts": since, "n": len(comp), "n_6h": len(c6),
                   "n_7d": sum(1 for r in comp if _age_h(r, now) >= 168),
                   "chain_days": (chain_days[0][0] or 0) if chain_days else 0,
                   "chain_n": sum(1 for r in rows if r["chain"]),
                   "chain_only": sum(1 for r in rows if r["chain"] and not r["ours"])},
        "coverage": {
            "long": {"due": long_due, "done": long_done, "since_ts": _min_read(con, "life")},
            "rug": {"due": len(c6), "done": sum(1 for r in c6 if r["rug"] is not None),
                    "since_ts": _min_read(con, "crash")},
            "rug_all": {"due": len(a6), "done": sum(1 for r in a6 if r["rug"] is not None)},
            "creator": {"due": len(rows), "done": sum(1 for r in rows if r["creator"] or r["token"] in gt),
                        "since_ts": _min_read(con, "creators")},
            "sellers": sellers_cover,
            "entry_dropped": _dropped(rows)[0]},
        "curve": {
            "cps": list(CPS2), "older_from_h": 168,
            "older_window": {"first_ts": min(older) if older else None, "last_ts": max(older) if older else None},
            "half_dead_h": _half_dead(tab), "groups": groups,
            "as_found": {"n": len(rows), "cp": {str(cp): v["s"] for cp, v in found["cp"].items()},
                         "pts": _pts(found)},
            "cond7": {"n": tab["cp"][168]["n_risk"],
                      "cp": {str(cp): round(tab["raw"][cp]["survival"] / raw168, 4) if cond_ok[cp] else None
                             for cp in LONG_CPS},
                      "ripe": {str(cp): cond_ok[cp] for cp in LONG_CPS}},
            "eta_ts": _eta(tab, comp, since, now)},
        "deaths": _deaths(tab, rows, comp),
        "where": _where(rows, comp),
        "rugs": _rugs(con, rows, comp, now, month_ok),
        "creators": _creators(con, rows, comp, now, since, rates, show, kinds, hidden),
        "sellers": sellers,
        "months": months,
        "similar": _similar(rows, now),
        "below": _below(comp, now),
        "examples": _examples(rows, kinds, hidden),
        "latest": {r["pool"]: {"rug": r["rug"], "crash_min": r["crash_min"], "prior": r["prior"]}
                   for r in sorted(rows, key=lambda r: -(r["created_ts"] or 0))[:LATEST_N]},
    }
    cap = _capture(con)
    if cap:
        out["capture"] = cap
    uz = uzorak(con)
    if uz:       # 28.12.: when only a random part was followed, and of how many graduations of that time
        mine = sum(1 for r in rows if _drawn(uz, r["launchpad"], r["created_ts"]))
        out["sample"] = {"periods": uz, "followed": mine, "counted": mine + _rows(
            con, "SELECT COUNT(*) FROM own_new WHERE state = 'izvan'")[0][0]}
    return out


# ---------- the public data files (data.json, survival.csv) ---------------------------------------------------------

METHOD_URL = "https://memesonar.app/graduation-survival#method"
# 9.12. (review F7, CoinGecko API terms): the line also names where the prices and market caps come from. CoinGecko and
# GeckoTerminal are public data sources; they may appear in this field only (tests/test_lt2_json_offline).
PAGE_ONLY = ("latest", "examples")   # parts of the block for the pages only, not in data.json (per-token pointers)
ATTRIBUTION = ("MemeSonar, memesonar.app/graduation-survival. Prices and market caps: CoinGecko on-chain API "
               "(GeckoTerminal)")
CSV_HEADER = "group,checkpoint_h,survival,lo,hi,n_risk,old,ripe"
NOT_READY = "computing, try again in a few minutes"
TOO_MANY = "too many requests, try again later"
JSON_PATH, CSV_PATH = "/graduation-survival/data.json", "/graduation-survival/survival.csv"
DATA_PATHS = (JSON_PATH, CSV_PATH)
DATA_LIMIT, DATA_WINDOW_S = 60, 3600      # requests per visitor
DATA_MAX_AGE = 600


def _block(data, state):
    """The data block inside the tracker pages' cached summary, or None when there is none to give yet (the summary
    is still being computed, the store is empty, or it was computed before the block existed)."""
    blk = data.get("lt2") if isinstance(data, dict) else None
    if state not in (None, "ok") or not isinstance(blk, dict) or not isinstance(blk.get("curve"), dict):
        return None
    return blk


def _without_wallets(blk):
    """The block as it reads with the owner's switch off: no address, and no token list of a listed wallet."""
    out = dict(blk, show_wallets=False)
    for key in ("creators", "sellers"):
        part = dict(out.get(key) or {})
        part["top"] = [dict(t, wallet=None, **({"recent": []} if "recent" in t else {})) for t in part.get("top") or []]
        out[key] = part
    return out


def _hide_at_serve(blk):
    """9.12. (review F2, F4): what is decided when the block is served, not only when it was computed: an address
    added to not_shown.txt since then is blank (its token list too), and seller addresses are blank while
    sellers_public() says no."""
    hidden, sellers_ok = not_shown(), sellers_public()
    out = dict(blk)
    for key in ("creators", "sellers"):
        part = out.get(key)
        if not isinstance(part, dict) or not part.get("top"):
            continue
        top = []
        for t in part["top"]:
            if isinstance(t, dict) and t.get("wallet") and (t["wallet"] in hidden
                                                            or (key == "sellers" and not sellers_ok)):
                t = dict(t, wallet=None, **({"recent": []} if "recent" in t else {}))
            top.append(t)
        out[key] = dict(part, top=top)
    return out


def public_json(data, state=None):
    """(status, body) of /graduation-survival/data.json from the cached summary `data` (no database is read here):
    the data block without the per-token list, plus when it was computed, the method link and the attribution line.
    503 and a small "computing" answer while there is no block."""
    blk = _block(data, state)
    if blk is None:
        return 503, json.dumps({"status": "computing", "message": NOT_READY}).encode("utf-8") + b"\n"
    out = {k: v for k, v in blk.items() if k not in PAGE_ONLY}
    if not show_wallets():       # turned off after this block was computed
        out = _without_wallets(out)
    else:
        out = _hide_at_serve(out)
    out["generated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(blk.get("computed") or 0))
    out["method"] = METHOD_URL
    out["attribution"] = ATTRIBUTION
    return 200, json.dumps(out, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def survival_csv(data, state=None):
    """(status, body) of /graduation-survival/survival.csv: one row per group (all, each launchpad) and checkpoint.
    survival, lo and hi are empty while a checkpoint is not shown; ripe is 1 or 0."""
    blk = _block(data, state)
    if blk is None:
        return 503, (NOT_READY + "\n").encode("utf-8")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_HEADER.split(","))

    def num(v):
        return "" if v is None else v
    for name, g in (blk["curve"].get("groups") or {}).items():
        for cp, v in ((g or {}).get("cp") or {}).items():
            w.writerow([name, cp, num(v.get("s")), num(v.get("lo")), num(v.get("hi")), num(v.get("n_risk")),
                        num(v.get("old")), 1 if v.get("ripe") else 0])
    return 200, buf.getvalue().encode("utf-8")


class Limiter:
    """At most `limit` requests per `window_s` seconds per visitor, kept in memory (a restart forgets it)."""

    def __init__(self, limit=DATA_LIMIT, window_s=DATA_WINDOW_S, max_clients=20_000):
        self.limit, self.window_s, self.max_clients = limit, window_s, max_clients
        self._hits, self._lock = {}, threading.Lock()

    def take(self, client, now=None):
        """0 when this request is allowed (it is then counted), else the seconds until the visitor's next free one."""
        now = time.time() if now is None else now
        with self._lock:
            q = self._hits.get(client)
            if q is None:
                if len(self._hits) >= self.max_clients:
                    self._prune(now)
                q = self._hits[client] = collections.deque()
            while q and q[0] <= now - self.window_s:
                q.popleft()
            if len(q) >= self.limit:
                return max(1, int(math.ceil(q[0] + self.window_s - now)))
            q.append(now)
            return 0

    def _prune(self, now):
        for k in [k for k, q in self._hits.items() if not q or q[-1] <= now - self.window_s]:
            del self._hits[k]
        if len(self._hits) >= self.max_clients:    # a flood of addresses: start again rather than grow
            self._hits.clear()


_LIMITER = Limiter()


def data_answer(path, client, summary, now=None, limiter=None):
    """(status, body, [(header, value)]) for one of the two public data addresses; None for any other path.

    client: the visitor's address (the limit is per visitor). summary: a function that returns the tracker pages'
    cached (data, state); it is not called for a visitor over the limit, and an error in it is a 503, never a 500.
    Both files are for readers and tools, not for search: noindex, nofollow, readable from any origin."""
    if path not in DATA_PATHS:
        return None
    is_json = path == JSON_PATH
    headers = [("Content-Type", "application/json; charset=utf-8" if is_json else "text/csv; charset=utf-8"),
               ("X-Robots-Tag", "noindex, nofollow"), ("Access-Control-Allow-Origin", "*")]
    wait = (limiter or _LIMITER).take(client or "", now)
    if wait:
        body = (json.dumps({"status": "limited", "message": TOO_MANY}) if is_json else TOO_MANY) + "\n"
        return 429, body.encode("utf-8"), headers + [("Cache-Control", "no-store"), ("Retry-After", str(wait))]
    try:
        data, state = summary()
    except Exception as e:  # noqa: BLE001  the files are "not ready", never a server error
        print(f"lt2 data: {type(e).__name__}: {e}"[:200], flush=True)
        data, state = None, "error"
    code, body = (public_json if is_json else survival_csv)(data, state)
    if code == 200:
        return code, body, headers + [("Cache-Control", f"public, max-age={DATA_MAX_AGE}")]
    return code, body, headers + [("Cache-Control", "no-store"), ("Retry-After", "120")]


# ---------- the block computed in the collector (used only when the web process should not compute it) -----------

BLOCK_V = 1
CACHE_NAME = "ui_lt2.json"


def cache_path(db=None):
    """The file the collector writes the data block to: next to the tracker database (where the pages keep their own
    ui_survival.json). db: the database file; None = the tracker's database as the pages resolve it."""
    # the real file on both sides: the collector names it from its connection (PRAGMA database_list, a resolved path)
    # and the pages from LONGTAIL_DB, which can be a symlink in another folder (review SEAM-A-CACHE-1)
    return os.path.join(os.path.dirname(os.path.realpath(db or db_path())) or ".", CACHE_NAME)


def _db_file(con):
    """The file behind a connection (its main database), or None for a database in memory."""
    try:
        for _seq, name, file in con.execute("PRAGMA database_list"):
            if name == "main" and file:
                return file
    except sqlite3.Error:
        pass
    return None


def write_cache(con, now=None, path=None):
    """Compute the data block (fates + compute) from `con` and write it next to that database, atomically (a temp
    file, then os.replace: a reader sees the old file or the new one, never half of one). Returns the block. The
    database is only read; this file is the only thing written."""
    now = int(time.time() if now is None else now)
    block = compute(con, now, fates(con))
    path = path or cache_path(_db_file(con))
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(block, f, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return block


def read_cache(max_age_s, path=None, now=None):
    """The block the collector wrote, or None when the file is missing, unreadable, of another version, or was
    computed more than `max_age_s` seconds ago."""
    try:
        with open(path or cache_path(), encoding="utf-8") as f:
            block = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(block, dict) or block.get("v") != BLOCK_V or not isinstance(block.get("computed"), (int, float)):
        return None
    now = time.time() if now is None else now
    return block if now - block["computed"] <= max_age_s else None


# ---------- the counts command (console only, for the main session) -------------------------------------------------

def db_path():
    """The tracker's database: the path the pages use when it is set, else the path of longtail/store.py. Nothing is
    created (store.path() would create the folder)."""
    if os.environ.get("LONGTAIL_DB"):
        return os.environ["LONGTAIL_DB"]
    base = os.environ.get("LONGTAIL_DIR") or os.path.join(os.environ.get("DATA_DIR", "."), "longtail_data")
    return os.path.join(base, "survival.db")


def _ro(path):
    """A read-only connection (never creates a file); None when the database is not there."""
    if not os.path.isfile(path):
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
        return con
    except sqlite3.Error:
        return None


def _rss_mb():
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0   # Linux reports kilobytes
    except Exception:  # noqa: BLE001
        return 0.0


def _quart(vals):
    v = sorted(vals)
    if not v:
        return None
    return tuple(round(v[min(len(v) - 1, int(q * (len(v) - 1)))], 1) for q in (0.25, 0.5, 0.75))


def _pc(x):
    return "-" if x is None else f"{100 * x:.1f}%"


def counts(con, now=None, out=print):
    """Print what the main session reads before the numbers go public: sizes, how old graduations were when we found
    them, survival as found against delayed entry (with the switch for silent pools off and on), how far each
    collection is, the top creators and sellers with full addresses (for the not_shown.txt review), time and memory.
    Reads only."""
    now = int(time.time() if now is None else now)
    rss0, t0 = _rss_mb(), time.perf_counter()
    rows = fates(con, silent_zero=False)
    t_f, rss1 = time.perf_counter() - t0, _rss_mb()
    out(f"graduations (n): {len(rows)}")
    b = [0, 0, 0, 0, 0]
    for r in rows:
        e = r["entry_h"]
        b[0 if e < 1 else 1 if e < 168 else 2 if e < 720 else 3 if e < 2160 else 4] += 1
    out(f"entry buckets: <1 h {b[0]} | 1 h-7 d {b[1]} | 7-30 d {b[2]} | 30-90 d {b[3]} | >90 d {b[4]}")
    out("discovery age per month (hours: quartile 1, median, quartile 3; n):")
    months = {}
    for r in rows:
        months.setdefault(_month(r["created_ts"] or 0), []).append(r["entry_h"])
    for m in sorted(months):
        q = _quart(months[m])
        out(f"  {m}: {q[0]} / {q[1]} / {q[2]}  (n {len(months[m])})")
    dead, unread = _dropped(rows)
    out(f"entry_dropped: {dead} (already dead when we found them)")
    out(f"not followed past the age we found them yet: {unread} (alive at the end of what is read of them)")
    t0 = time.perf_counter()
    A.km([(r["event"], r["last"]) for r in rows], CPS2, entry=[r["entry_h"] for r in rows])
    t_km = time.perf_counter() - t0
    shown = {}
    for sz in (False, True):
        rs = rows if not sz else fates(con, silent_zero=True)
        found, honest = _table(rs, now, CPS2, entry=False), _table(rs, now, CPS2, entry=True)
        shown[sz] = (found, honest)
        out(f"survival, silent_zero={'on' if sz else 'off'} (as found | delayed entry):")
        for cp in CPS2:
            f, h = found["cp"][cp], honest["cp"][cp]
            out(f"  {cp:>4} h: as found {_pc(found['raw'][cp]['survival'])} n_risk {f['n_risk']} old {f['old']} "
                f"ripe {int(f['ripe'])} | delayed {_pc(honest['raw'][cp]['survival'])} "
                f"band {_pc(h['lo'])}..{_pc(h['hi'])} n_risk {h['n_risk']} min_risk {h['min_risk']} old {h['old']} "
                f"known {h['known']} ripe {int(h['ripe'])}")
    out("shift from silent pools (R1), delayed entry, in points: " + ", ".join(
        f"{cp} h {100 * (shown[True][1]['raw'][cp]['survival'] - shown[False][1]['raw'][cp]['survival']):+.1f}"
        for cp in CPS2))
    out("life (day candles) due / done per long checkpoint: " + ", ".join(
        f"{cp} h {d} / {k}" for cp, (d, k) in shown[False][1]["life"].items()))
    n_life = _rows(con, "SELECT status, COUNT(*) FROM life GROUP BY status")
    out("life rows by status: " + (", ".join(f"{s} {n}" for s, n in n_life) or "none"))
    n_daily = _rows(con, "SELECT COUNT(*) FROM daily")
    out(f"daily rows: {n_daily[0][0] if n_daily else 0}")
    cr = _rows(con, "SELECT COUNT(*), SUM(n_min > 0), SUM(crash = 1 AND n_min > 0) FROM crash")
    out(f"crash rows: {cr[0][0] if cr else 0} (with minute candles {(cr[0][1] or 0) if cr else 0}, "
        f"rug {(cr[0][2] or 0) if cr else 0})")
    coh = [r for r in rows if _complete(r) and _age_h(r, now) >= 6]
    read = [r for r in coh if r["rug"] is not None]
    rug = sum(1 for r in read if r["rug"])
    out(f"rug share of the complete cohort >= 6 h: {rug} of {len(read)} = {_pc(rug / len(read) if read else None)} "
        f"(cohort {len(coh)})")
    sens = _sens_shares(con, read)
    out("rug share by sensitivity variant: " + (", ".join(
        f"{k} {_pc(v / len(read))}" for k, v in sorted(sens.items())) if read and sens else "none"))
    by_src = _rows(con, "SELECT src, COUNT(*), SUM(creator <> ''), SUM(pda = 1) FROM creators GROUP BY src")
    out("creators rows by src (rows, with an address, program-derived): " + (", ".join(
        f"{s} {n} / {k or 0} / {p or 0}" for s, n, k, p in by_src) or "none"))
    both = _rows(con, "SELECT SUM(a.creator = b.creator), SUM(a.creator <> b.creator) FROM creators a JOIN creators b "
                      "ON a.token = b.token WHERE a.src = 'gt' AND b.src = 'curve' AND a.creator <> '' "
                      "AND b.creator <> ''")
    out(f"'gt' vs 'curve' creator: same {(both[0][0] or 0) if both else 0}, different "
        f"{(both[0][1] or 0) if both else 0}")
    known = sum(1 for r in rows if r["creator"])
    out(f"graduations with a known creator: {known} of {len(rows)}")
    kinds = _kinds(con)
    out(f"wallet_kind rows: {len(kinds)}")
    ss = _rows(con, "SELECT COUNT(*), SUM(rugs_window), SUM(pools_sold) FROM seller_stats")
    n_ss, rw, ps = (ss[0][0], ss[0][1] or 0, ss[0][2] or 0) if ss else (0, 0, 0)
    out(f"seller_stats rows: {n_ss}; base share (rugs in the window / tokens sold early): {rw} / {ps} = "
        f"{_pc(rw / ps if ps else None)}")
    cs = _rows(con, "SELECT COUNT(*), COUNT(DISTINCT pool) FROM crash_sellers")
    out(f"crash_sellers rows: {cs[0][0] if cs else 0} (pools {cs[0][1] if cs else 0})")
    cap = _capture(con)
    out("capture: " + (", ".join(f"{k} {v}" for k, v in cap.items()) if cap else "none"))
    capn = _rows(con, "SELECT COUNT(*), MIN(read_ts - hour_ts), MAX(read_ts - hour_ts) FROM capture")
    out(f"capture rows: {capn[0][0] if capn else 0}"
        + (f" (read {capn[0][1] // 3600} to {capn[0][2] // 3600} h after the hour)" if capn and capn[0][0] else ""))
    ch = _rows(con, "SELECT COUNT(*), SUM(ours = 1), COUNT(DISTINCT day) FROM chain_cohort")
    out(f"chain_cohort rows: {ch[0][0] if ch else 0} (ours {(ch[0][1] or 0) if ch else 0}, days "
        f"{ch[0][2] if ch else 0}); in the sample: {sum(1 for r in rows if r['chain'])}, chain-only "
        f"{sum(1 for r in rows if not r['ours'])}")
    out("capture_days per month (src: days, sum):")
    cd = _rows(con, "SELECT substr(day, 1, 7), src, COUNT(*), SUM(n) FROM capture_days GROUP BY 1, 2 ORDER BY 1, 2")
    for m, src, nd, sn in cd:
        out(f"  {m} {src}: {nd} days, {sn}")
    if not cd:
        out("  none")
    hidden = not_shown()
    out(f"top {TOP_N} creators (address, graduations, died within a day, rugs / with a crash read, listable):")
    top = sorted(_creator_groups(rows).items(), key=lambda kv: (-len(kv[1]), kv[0]))[:TOP_N]
    for w, items in top:
        h = _history(items, now, 0)
        out(f"  {w} {h['n']} {h['died_24h']}/{h['old_24h']} {h['rugs']}/{h['rugs_known']} "
            f"listable={int(_listable(w, kinds.get(w), hidden))}")
    if not top:
        out("  none")
    out(f"top {TOP_N} sellers (address, rugs in the window, tokens sold early, usd, listable):")
    sel = _rows(con, "SELECT wallet, rugs_window, pools_sold, usd_window FROM seller_stats WHERE rugs_window > 0 "
                     "ORDER BY rugs_window DESC, pools_sold, wallet LIMIT ?", (TOP_N,))
    for w, r_w, p_s, usd in sel:
        out(f"  {w} {r_w} {p_s} {round(usd or 0)} listable={int(_listable(w, kinds.get(w), hidden))}")
    if not sel:
        out("  none")
    out(f"time: fates {t_f:.2f} s, one km call on all rows {t_km:.3f} s")
    block = globals().get("compute")
    if block is not None:
        t0 = time.perf_counter()
        block(con, now, rows)
        out(f"time: compute {time.perf_counter() - t0:.2f} s")
    out(f"peak RSS: {rss0:.0f} MB at start, {rss1:.0f} MB after fates, {_rss_mb():.0f} MB at the end")


def _capture(con):
    """What the list still returned a week after the hours we watched live (the capture reads at 7 days or later, the
    earliest such read per hour and DEX), or None when there is no such read yet."""
    best = {}
    for hour, dex, read, ours, _found, ours_found, extra, alive7, alive7_found in _rows(
            con, "SELECT hour_ts, dex, read_ts, ours, found, ours_found, extra, ours_alive7, alive7_found FROM capture "
                 "ORDER BY hour_ts, dex, read_ts"):
        if read - hour >= 7 * DAY and (hour, dex) not in best:
            best[(hour, dex)] = (ours or 0, ours_found or 0, extra or 0, alive7 or 0, alive7_found or 0)
    if not best:
        return None
    ours, ours_found, extra, alive7, alive7_found = (sum(v[i] for v in best.values()) for i in range(5))
    dead7 = ours - alive7

    def share(a, b):
        return round(a / b, 4) if b else None
    return {"since_ts": min(h for h, _d in best), "hours": len({h for h, _d in best}), "ours": ours,
            "still_listed_7d": share(ours_found, ours), "alive7_still_listed": share(alive7_found, alive7),
            "dead7_still_listed": share(ours_found - alive7_found, dead7), "missed_live": share(extra, ours + extra),
            # 9.12. (review N8, BR-1): the counts behind the two shares, so the page shows each with its n
            "alive7": alive7, "alive7_found": alive7_found, "dead7": dead7, "dead7_found": ours_found - alive7_found}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m longtail.lt2",
                                 description="Graduation Survival: read-only counts of the tracker database.")
    ap.add_argument("--counts", action="store_true", help="print the counts (the only command)")
    ap.add_argument("--db", help="path of survival.db (default: the tracker's own database)")
    a = ap.parse_args(argv)
    if not a.counts:
        ap.print_help()
        return 2
    path = a.db or db_path()
    con = _ro(path)
    if con is None:
        print(f"no readable database at {path}")
        return 1
    try:
        counts(con)
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
