"""How complete our list of graduations is (Graduation Survival 2, job "capture").

For every creation hour since 1 Dec 2026 that the live collector watched, and every launchpad's DEX, CoinGecko's list
is asked again for the pools created in that hour, and the answer is compared with what the live collector found:

  ours          graduations of that hour the live collector found (first seen within an hour of creation)
  found         graduations of that hour the list returns now (the same filter as the history read, collect.backfill)
  ours_found    ours that the list still returns
  extra         listed, but not found live (what live discovery missed)
  ours_alive7   ours alive at the end of their 7-day hourly path (the same test as the day-candle candidates; 0 until
                the path is stored)
  alive7_found  of those, still listed

Each hour is read once when it is a day old, again after 7 days and after 30 days: one row per read in `capture`.
The second and third read show whether the list drops dead pools later, which is what the survival numbers assume.

An hour counts as watched when the live collector found at least one graduation created in it within an hour.
CoinGecko's hour filter is relative to now ("created between h and h + 1 hours ago"), so the list is asked for a
two-hour window that covers the whole clock hour and the pools are then filtered by their creation time here. The list
comes newest first, PAGES pages at most: when every page came back full, the older hour of the window is asked again
on its own, so a busy DEX is not cut short. One read is at least 2 calls (a page and the empty page that ends it).
The window is counted from the time the loop's pass began, CoinGecko counts from the moment the request arrives: in
the last minutes before a whole hour the two can differ by enough to leave the first seconds of the clock hour out of
the window, and a pool created then would read as "no longer listed". So no read starts in the last EDGE_S seconds of
a clock hour; the reads that are due wait those few minutes.

`found` uses the history read's filter (no liquidity floor), live discovery asks for real liquidity: `extra` therefore
also counts graduations the live filter left out on purpose.
"""
import time
from datetime import datetime, timezone

from longtail import collect
from longtail import gecko as G
from longtail import life
from longtail import store

HOUR, DAY = 3600, 86400
SINCE_TS = int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp())
# (age of the hour's end, stage): the hourly path is stored at 7 days, so the second read waits 3 hours more
STAGES = ((30 * DAY, 3), (7 * DAY + 3 * HOUR, 2), (DAY, 1))
PAGES = 10            # megafilter pages per read, as the history read uses
LIVE_S = 3600         # "found live": first seen within an hour of creation
ERR_TRIES = 3         # a read that failed this many times is given up (no row), so it is never retried forever
FRESH_S = 2 * HOUR    # a read that became due less than this ago is not a backlog yet (for the backfill flag)
EDGE_S = 300          # no read starts this close before a whole hour (the window could miss the hour's first seconds)
DEX_ORDER = ("pumpswap", "raydium", "meteora-damm-v2")


def dexes():
    known = [dex for dex, _suffix in collect.LAUNCHPADS.values()]
    return [d for d in DEX_ORDER if d in known] + [d for d in known if d not in DEX_ORDER]


def launchpad_of_dex(dex):
    return next((lp for lp, (d, _s) in collect.LAUNCHPADS.items() if d == dex), None)


def stage(age_s):
    """Which read an hour is due for at this age of its end: 0 (not yet), 1 (a day), 2 (7 days), 3 (30 days)."""
    return next((st for lim, st in STAGES if age_s >= lim), 0)


def watched_hours(con, now):
    """Starts of the clock hours since SINCE_TS, at least a day old, in which the live collector found a graduation."""
    last = int(now) - DAY - HOUR
    rows = con.execute("SELECT DISTINCT created_ts / 3600 FROM pools WHERE created_ts >= ? AND created_ts < ? AND "
                       "first_seen_ts - created_ts < ?", (SINCE_TS, last + HOUR, LIVE_S)).fetchall()
    return sorted(int(r[0]) * HOUR for r in rows if int(r[0]) * HOUR >= SINCE_TS and int(r[0]) * HOUR <= last)


def _read_stages(con):
    """{(hour_ts, dex): highest stage already read}."""
    out = {}
    for hour_ts, dex, read_ts in con.execute("SELECT hour_ts, dex, read_ts FROM capture WHERE hour_ts >= ?",
                                             (SINCE_TS,)):
        st = stage(read_ts - (hour_ts + HOUR))
        if st > out.get((hour_ts, dex), 0):
            out[(hour_ts, dex)] = st
    return out


def _given_up(con):
    out = set()
    for key, value in con.execute("SELECT key, value FROM kv WHERE key LIKE 'capture:err:%'"):
        try:
            if int(value) >= ERR_TRIES:
                _a, _b, hour_ts, dex, st = key.split(":")
                out.add((int(hour_ts), dex, int(st)))
        except ValueError:
            continue
    return out


def due(con, now=None):
    """[(hour_ts, dex, stage)] to read now: pump.fun's DEX first, oldest hour first."""
    now = time.time() if now is None else now
    done, gone = _read_stages(con), _given_up(con)
    hours = watched_hours(con, now)
    out = []
    for dex in dexes():
        for h in hours:
            st = stage(now - (h + HOUR))
            if st and done.get((h, dex), 0) < st and (h, dex, st) not in gone:
                out.append((h, dex, st))
    return out


def pending(con, now=None):
    return len(due(con, now))


def backlog(con, now=None):
    """Reads that have been due for more than FRESH_S (new hours become due all the time; those are not a backlog)."""
    now = time.time() if now is None else now
    return len(due(con, now - FRESH_S))


def window_safe(now):
    """False in the last EDGE_S seconds of a clock hour. read() asks for "created between h and h + 2 hours ago" with
    h counted from `now`; the list counts back from the moment each request arrives, which is later (the pass's
    earlier steps, the reads before this one, the pages of this one). The window's old end therefore sits that much
    later than planned, and close to a whole hour it would pass the start of the clock hour that is being read."""
    return now % HOUR < HOUR - EDGE_S


def _listed(gk, dex, hmin, hmax):
    """(pool JSONs created between hmin and hmax hours ago, True when every page came back full)."""
    start = gk.calls
    rows = gk.graduations(dex=dex, pages=PAGES, created_hour_min=hmin, created_hour_max=hmax)
    return rows, gk.calls - start >= PAGES


def read(con, gk, hour_ts, dex, now=None):
    """One read of one hour and DEX: a `capture` row. Returns the row as a dict."""
    now = time.time() if now is None else now
    h = int((now - (hour_ts + HOUR)) // HOUR)          # whole hours since the hour's end
    listed = set()
    # created between h and h + 2 hours ago: [now - (h + 2) h, now - h h] contains the whole clock hour
    rows, cut = _listed(gk, dex, h, h + 2)
    if cut:            # newest first: what did not fit is in the older hour of the window
        rows = rows + _listed(gk, dex, h + 1, h + 2)[0]
    for p in rows:
        s = G.snapshot(p)
        if not s["pool"] or not collect.is_graduation(s, check_liq=False):
            continue
        created = collect._ts(s["created"])
        if created is not None and hour_ts <= created < hour_ts + HOUR:
            listed.add(s["pool"])
    ours = con.execute("SELECT * FROM pools WHERE dex = ? AND launchpad = ? AND created_ts >= ? AND created_ts < ? AND "
                       "first_seen_ts - created_ts < ?",
                       (dex, launchpad_of_dex(dex), hour_ts, hour_ts + HOUR, LIVE_S)).fetchall()
    mine = {r["pool"] for r in ours}
    alive = {r["pool"] for r in ours if life.alive7(con, r)}
    row = {"hour_ts": int(hour_ts), "dex": dex, "read_ts": int(now), "ours": len(mine), "found": len(listed),
           "ours_found": len(mine & listed), "extra": len(listed - mine), "ours_alive7": len(alive),
           "alive7_found": len(alive & listed)}
    con.execute("INSERT OR REPLACE INTO capture (hour_ts, dex, read_ts, ours, found, ours_found, extra, ours_alive7, "
                "alive7_found) VALUES (:hour_ts, :dex, :read_ts, :ours, :found, :ours_found, :extra, :ours_alive7, "
                ":alive7_found)", row)
    con.commit()
    return row


def step(con, gk, now=None, max_calls=40):
    """Reads that are due, until about max_calls calls are used (one read is 1 call per page of the list, plus the
    empty page that ends it). Returns the calls used. A failed read is counted and raises; after ERR_TRIES failures
    that read is given up. No read starts in the last EDGE_S seconds of a clock hour (see the module text): the step
    then returns what it has used so far and the rest waits for a later turn."""
    now = time.time() if now is None else now
    start, t0 = gk.calls, time.monotonic()
    for hour_ts, dex, st in due(con, now):
        if gk.calls - start >= max_calls:
            break
        if not window_safe(now + (time.monotonic() - t0)):     # `now` plus the time this step has already taken
            break
        try:
            read(con, gk, hour_ts, dex, now)
        except Exception:  # noqa: BLE001
            key = f"capture:err:{hour_ts}:{dex}:{st}"
            store.kv_set(con, key, int(store.kv_get(con, key, 0)) + 1)
            raise
    return gk.calls - start
