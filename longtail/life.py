"""Day candles after the 7-day hourly path, for survival at 30, 60 and 90 days (Graduation Survival 2, job "life").

  who        graduations with their hourly path stored (the finalize marker), at least 8 days old, that are still
             alive at the end of that path by today's rule (analyze.fate on the hourly candles). A pool that already
             died in its first week needs no day candles. Too many candidates cost a few calls; too few would hide
             survivors, so the test errs on the side of "alive".
  order      first the graduations we saw early (found less than 90 days after creation) and the pools of the
             on-chain sample (table chain_cohort, when it exists), earliest-found first; then the rest, newest first.
  read       /ohlcv/day, limit 1000 (1 call gives the whole life of a pool under about 6 months). Whenever the first
             candle is more than a day after creation the read pages back with before_timestamp, at most 3 calls a
             pool; still short after that: status 'partial'. Every candle goes to `daily`; one row per pool in `life`.
             A day without a trade has no candle: that is zero volume, not a gap.
  again      a pool still alive in its day candles (the last complete day closed above 10 % of the graduation price
             with at least $500 of volume) is read again when its next 30 / 60 / 90-day point has passed, a week
             later at the latest, and never after day 92. A pool dead in its day candles is not read again.
  errors     a failed read is noted (status 'error'), retried after a day, three times at most.

The list of candidates is built once per process (after a deploy) and then once a night; it is kept in memory.
The rule the pages apply to these candles lives in longtail/lt2.py; here they are only collected.
"""
import sqlite3
import time

from longtail import analyze as A
from longtail import collect
from longtail import gecko as G
from longtail import store

DAY = 86400
MIN_AGE_S = 8 * DAY          # the hourly path is stored at 7 days; a day of margin
EARLY_S = 90 * DAY           # "seen early": found less than 90 days after creation
MAX_PAGES = 3                # calls per pool
CPS_D = (30, 60, 90)         # the long checkpoints, in days
REREAD_S = 7 * DAY           # an alive pool is read again after a week at the latest
LAST_S = 92 * DAY            # no read is scheduled after this age
ERR_TRIES = 3
ERR_WAIT_S = DAY
STALE_S = 20 * 3600          # the candidate list is rebuilt once a night
_C = {"t": 0.0, "list": None}


def _launchpad(row):
    if row["launchpad"]:
        return row["launchpad"]
    for name, (dex, suffix) in collect.LAUNCHPADS.items():
        if row["dex"] == dex and (row["token"] or "").endswith(suffix):
            return name
    return None


def hourly(con, pool):
    return con.execute("SELECT ts, o, c, v FROM candles WHERE pool=? AND ts>0 ORDER BY ts", (pool,)).fetchall()


def alive_at_end(row, candles):
    """(alive, p0): is this graduation still alive at the end of its hourly path (analyze.fate, the same points as
    the page builds from candles)? Not a graduation, or no candle: (False, p0)."""
    created = row["created_ts"]
    if not candles or not created:
        return False, row["price0"]
    p0 = row["price0"] or candles[0][1]
    fdv0 = row["fdv0"] or (p0 or 0) * 1e9
    if not p0 or not A.is_grad(fdv0) or _launchpad(row) not in collect.LAUNCHPADS:
        return False, p0
    pts, win, s = [], [], 0.0
    for ts, _o, c, v in candles:
        win.append((ts, v or 0))
        s += v or 0
        while win and win[0][0] <= ts - DAY:
            s -= win.pop(0)[1]
        pts.append(((ts + 3600 - created) / 3600, c, s))
    return A.fate(p0, pts)[0] is None, p0


def alive7(con, row):
    """alive_at_end for one pool row, False until its hourly path is stored (the finalize marker)."""
    if not con.execute("SELECT 1 FROM candles WHERE pool=? AND ts=-1", (row["pool"],)).fetchone():
        return False
    return alive_at_end(row, hourly(con, row["pool"]))[0]


def chain_pools(con):
    """Pools of the on-chain sample days (lane E's table); empty when the table does not exist."""
    try:
        return {r[0] for r in con.execute("SELECT pool FROM chain_cohort")}
    except sqlite3.Error:
        return set()


def candidates(con, now=None):
    """[(pool, created_ts, p0)] in reading order (see the module text)."""
    now = time.time() if now is None else now
    chain = chain_pools(con)
    rows = con.execute(
        "SELECT pool, token, dex, launchpad, created_ts, first_seen_ts, price0, fdv0 FROM pools p WHERE created_ts <= ? "
        "AND EXISTS (SELECT 1 FROM candles c WHERE c.pool = p.pool AND c.ts = -1)", (int(now - MIN_AGE_S),)).fetchall()
    first, rest = [], []
    for r in rows:
        alive, p0 = alive_at_end(r, hourly(con, r["pool"]))
        if not alive:
            continue
        entry = 0 if r["pool"] in chain else max(0, (r["first_seen_ts"] or now) - r["created_ts"])
        item = (r["pool"], r["created_ts"], p0)
        if entry < EARLY_S:
            first.append((entry, -r["created_ts"], item))
        else:
            rest.append((-r["created_ts"], item))
    first += _alive_by_readings(con, now)
    return [x[-1] for x in sorted(first)] + [x[-1] for x in sorted(rest)]


def _alive_by_readings(con, now):
    """22.12. (own key): graduations whose hourly path is not read (longtail/vlastiti.py reads it for a random part
    only) and whose price readings carried them alive through their week, by the same rule."""
    try:
        since = float(store.kv_get(con, "own:since") or 0)
    except (TypeError, ValueError):
        return []
    if not since:
        return []
    from longtail import lt2
    out = []
    for r in con.execute(
            "SELECT * FROM pools p WHERE created_ts <= ? AND created_ts >= ? AND NOT EXISTS (SELECT 1 FROM candles c "
            "WHERE c.pool = p.pool)", (int(now - MIN_AGE_S), int(since - 9 * DAY))).fetchall():
        o = con.execute("SELECT pool, ts, age_h, price, vol_h24, fdv FROM obs WHERE pool=? ORDER BY ts",
                        (r["pool"],)).fetchall()
        s = lt2._obs_state(dict(r), o) if o else None
        if s and s["alive_h"]:
            out.append((max(0, (r["first_seen_ts"] or now) - r["created_ts"]), -r["created_ts"],
                        (r["pool"], r["created_ts"], s["p0"])))
    return out


def refresh(con, now=None):
    """Rebuild the candidate list (one probe of the hourly candles per finalized pool). Returns how many."""
    now = time.time() if now is None else now
    _C.update(t=now, list=candidates(con, now))
    return len(_C["list"])


def ready():
    """True once the candidate list has been built in this process."""
    return _C["list"] is not None


def stale(now=None):
    now = time.time() if now is None else now
    return _C["list"] is None or now - _C["t"] >= STALE_S


def unread(con):
    """The candidates without a `life` row yet, in reading order ([] before the first refresh)."""
    have = {r[0] for r in con.execute("SELECT pool FROM life")}
    return [c for c in (_C["list"] or []) if c[0] not in have]


def pending(con):
    """How many candidates still wait for their first read; None before the list exists (for the backfill flag)."""
    return None if _C["list"] is None else len(unread(con))


def next_read(created, now, alive):
    """When an alive pool is read again: once its next 30 / 60 / 90-day point (+ 1 day) has passed, a week from now
    at the latest, never after day 92. None: not again."""
    if not alive:
        return None
    points = [created + d * DAY + DAY for d in CPS_D]
    nxt = min([t for t in points if t > now] + [now + REREAD_S])
    return int(nxt) if nxt <= created + LAST_S else None


def alive_in_days(rows, p0, now):
    """The last complete UTC day before `now` closed above 10 % of p0 with at least $500 of volume. rows: {ts: candle}.
    A day without a candle had no trade."""
    last = (int(now) // DAY) * DAY - DAY
    c = rows.get(last)
    return bool(c and p0 and c[4] is not None and c[4] > A.DEAD_PRICE * p0 and (c[5] or 0) >= A.DEAD_VOL_USD)


def read_pool(con, gk, pool, created, p0, now=None):
    """Read one pool's day candles into `daily` and write its `life` row. Returns the status. A failed read writes
    status 'error' (what was read before the failure is kept) and raises, so the caller stops its step."""
    now = time.time() if now is None else now
    start, rows, pages, err = gk.calls, {}, 0, None
    try:
        before = None
        for _ in range(MAX_PAGES):
            got = G.ohlcv(gk, pool, "day", 1, limit=1000, before=before)
            pages += 1
            for r in got:
                rows[int(r[0])] = r
            if not got or min(rows) <= created + DAY or min(rows) == before:
                break     # nothing, the creation day is reached, or the page brought nothing older
            before = min(rows)
    except Exception as e:  # noqa: BLE001
        err = e
        pages = max(pages, gk.calls - start)
    con.executemany("INSERT OR REPLACE INTO daily (pool, ts, o, h, l, c, v) VALUES (?,?,?,?,?,?,?)",
                    [(pool, ts, *r[1:6]) for ts, r in sorted(rows.items())])
    if err is not None:
        tries = int(store.kv_get(con, f"life:err:{pool}", 0)) + 1
        store.kv_set(con, f"life:err:{pool}", tries)
        status, nxt = "error", (int(now + ERR_WAIT_S) if tries < ERR_TRIES else None)
    elif not rows:
        status, nxt = "empty", None
    else:
        status = "ok" if min(rows) <= created + DAY else "partial"
        nxt = next_read(created, now, alive_in_days(rows, p0, now))
    con.execute("INSERT OR REPLACE INTO life (pool, read_ts, first_ts, last_ts, n, pages, status, next_ts) "
                "VALUES (?,?,?,?,?,?,?,?)", (pool, int(now), min(rows) if rows else None, max(rows) if rows else None,
                                             len(rows), pages, status, nxt))
    con.commit()
    if err is not None:
        raise err
    return status


def due(con, now=None, limit=40):
    """[(pool, created_ts, p0)] whose scheduled re-read (or retry) has come, oldest schedule first."""
    now = time.time() if now is None else now
    out = []
    for r in con.execute("SELECT l.pool, p.created_ts, p.price0 FROM life l JOIN pools p ON p.pool = l.pool WHERE "
                         "l.next_ts IS NOT NULL AND l.next_ts <= ? ORDER BY l.next_ts LIMIT ?",
                         (int(now), int(limit))).fetchall():
        p0 = r[2]
        if not p0:
            c = con.execute("SELECT o FROM candles WHERE pool=? AND ts>0 ORDER BY ts LIMIT 1", (r[0],)).fetchone()
            p0 = c[0] if c else None
        out.append((r[0], r[1], p0))
    return out


def step(con, gk, now=None, max_calls=40):
    """Up to about max_calls calls (a pool that needs paging may go 2 over): first reads in order, then the re-reads
    that are due. Returns the calls used. The first call of a process builds the candidate list."""
    now = time.time() if now is None else now
    if _C["list"] is None:
        refresh(con, now)
    start = gk.calls
    for todo in (unread(con)[:max(1, max_calls)], due(con, now, max(1, max_calls))):
        for pool, created, p0 in todo:
            if gk.calls - start >= max_calls:
                return gk.calls - start
            read_pool(con, gk, pool, created, p0, now)
    return gk.calls - start
