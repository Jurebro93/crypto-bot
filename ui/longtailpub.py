"""Graduation Survival Tracker on the public site (CoinGecko x Superteam "Long Tail" hackathon, 2.12.2026).

  /graduation-survival, /hr/prezivljavanje-nakon-bondanja    survival of pump.fun / letsbonk / bags graduations
  /graduation-survival/api-usage                             the judges' card: where the CoinGecko API calls went
  /graduation-survival/sample.tsv                            the judges' sample list (plain text; run_ui sends it)

Data: the tracker's own database (longtail/, run_longtail.py jobs), read only, never created here. The numbers use the
tracker's one death rule (longtail/analyze.fate, Kaplan-Meier from longtail/analyze.km); the per-pool paths are read
in one ordered pass (no query per pool) and the result is kept in memory and in a small JSON copy next to the database,
so a page view never recomputes a large history.

Indexing (owner's rule after the crawl-budget problem): every page here is noindex (meta + X-Robots-Tag from run_ui),
not in the sitemap and not in robots.txt Allow lines; ui/seoindex.py is unchanged.
Never shown: the API key, request headers, file paths, wallet addresses. Inline SVG only, no chart library.
"""
import ast
import bisect
import calendar
import importlib
import inspect
import json
import math
import os
import re
import sqlite3
import statistics
import sys
import threading
import time
from datetime import datetime, timezone

from longtail.analyze import MIN_GROUP
from ui.html import esc

PUB = {"en": "/graduation-survival", "hr": "/hr/prezivljavanje-nakon-bondanja"}
API = {"en": "/graduation-survival/api-usage"}   # the judges' card, English only
LAUNCHPADS = ("pump.fun", "letsbonk", "bags")
# categorical slots 1-3 of the reference palette (validated all-pairs in light mode), fixed per launchpad
COLOR = {"pump.fun": "#257de0", "letsbonk": "#f47230", "bags": "#00b894"}
JOB_COLOR = {"live": "#257de0", "hist": "#f47230", "deep_hist": "#8e5bd6", "wallet": "#00b894", "meta": "#f2a600",
             "makro": "#8a94a6", "research": "#8a94a6",
             "check": "#d6457a"}   # 8.12.: "check" = the token check page (longtail/check.py)
# 9.12. (LT2): the reads of Graduation Survival 2. Each job has its own row on the judges' card (JOBS); in the chart,
# its legend and the daily table they are one stack in one colour (a darker step of the live collector's blue, no new
# hue), so the chart keeps few colours. The counts are only summed for the drawing: every total stays the same.
LT2_JOBS = ("life", "crash", "creator", "capture", "cohort", "dumpers")
STACK = {j: "lt2" for j in LT2_JOBS}
STACKS = {"lt2": "Graduation Survival 2 reads"}
JOB_COLOR.update({"lt2": "#0f4a96", **{j: "#0f4a96" for j in LT2_JOBS}})
# 8.12. (HK-KARTICA, H6): the jobs that do not drive these pages are one entry on the judges' card, one colour in the
# chart and one column in the table; their counts are summed, so every total stays the same. With GROUP empty the card
# shows them as separate entries again (the owner's merge question H15).
GROUP = {"wallet": "research", "makro": "research"}
GROUPS = {"research": ("Other MemeSonar research (not part of this tracker)",
                       "Both used the same key until 14 December 2026. The market page reads with MemeSonar's own "
                       "key since; the wallet research reads Solana instead since 23 December 2026; nothing of either is shown on these pages.")}
# The track's attribution rule (CoinGecko attribution guide): the credit with this link, next to the data it credits.
CG_API_URL = "https://www.coingecko.com/en/api/"
CPS = (1, 6, 24, 72, 168)
# MIN_GROUP (imported above from longtail/analyze.py, 8.12. HK-UZORAK: one value for the page, the static report and
# longtail/provjera.py): a split (FDV bucket, snipers) with fewer pools says "too few" instead of a number
SMALL_N = 100             # a launchpad with fewer graduations carries a "small sample" note
# 8.12. (HK-UZORAK, H16b): the night history fills older months backwards, so an older month may hold fewer of its
# graduations than the days the live collector saw. HK-PROVJERA's production count (graduations per day of each month
# against the live-collected days) does not exist before this merge: the page takes the safe side and says above the
# month section that older months are a partial sample. Set False only once that count shows the older months as full
# as the live-collected days.
PARTIAL_MONTHS = True
TTL_S = int(os.environ.get("LONGTAIL_UI_TTL_S", "600"))
RETRY_S = 60   # 9.12.: after a failed refresh (a locked store) the copy shown is computed again this soon
SYNC_MAX_POOLS = 5000     # bigger databases are computed in a background thread, never on the request
# 8.12.: the shape of compute()'s data. A copy on disk written by an older version (without the "old enough" counts)
# is not shown: the page says "computing" until the first computation of this version is done.
# 3 (HK-UZORAK): the comparison row of the first 30 minutes (first30_all, first30_win).
# 4 (LT2, 9.12.): survival counts each graduation from the age at which we first saw it (entry_h), each checkpoint
# carries "ripe", and the Graduation Survival 2 block sits under "lt2" (longtail/lt2.py).
DATA_V = 4
# 9.12. (LT2, critique M10): a copy of these versions is shown while the first copy of DATA_V is computed. A version 3
# copy has no "lt2" block: the page shows today's sections and the "collecting" line, never "computing" after a deploy.
SHOWN_V = (3, DATA_V)
# 9.12. (LT2): the day the Graduation Survival 2 reads (rugs, creators, day candles) started; the page says
# "collecting since" this day while no block has been computed yet
LT2_SINCE = "2026-12-09"
_lock = threading.Lock()
_mem = {"t": 0.0, "data": None, "busy": False, "db": None}


# ---------- reading ---------------------------------------------------------------------------------------------------

def db_path():
    """The tracker's database (same rule as longtail/store.path, without creating anything)."""
    if os.environ.get("LONGTAIL_DB"):
        return os.environ["LONGTAIL_DB"]
    base = os.environ.get("LONGTAIL_DIR") or os.path.join(os.environ.get("DATA_DIR", "."), "longtail_data")
    return os.path.join(base, "survival.db")


def _ro(path=None):
    path = path or db_path()
    if not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        con.row_factory = sqlite3.Row
        return con
    except sqlite3.Error:
        return None


def _q(con, sql, *a):
    try:
        return con.execute(sql, a).fetchall()
    except sqlite3.Error:
        return []


def _launchpad(r):
    lp = r["launchpad"] if "launchpad" in r.keys() else None
    if lp:
        return lp
    try:
        from longtail.collect import LAUNCHPADS as L
    except Exception:  # noqa: BLE001
        L = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk"), "bags": ("meteora-damm-v2", "BAGS")}
    for name, (dex, suffix) in L.items():
        if r["dex"] == dex and (r["token"] or "").endswith(suffix):
            return name
    return None


def _stream(con, sql):
    """(pool, [rows]) grouped from one query ordered by pool."""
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


def _entry_h(row):
    """The age (hours) at which we first saw the graduation: live discovery sees it within minutes, the night history
    a week or more later (longtail/collect.py). 0 when either time is missing."""
    try:
        seen, created = row["first_seen_ts"], row["created_ts"]
    except (IndexError, KeyError):
        return 0.0
    if not seen or not created:
        return 0.0
    return round(max(0.0, (seen - created) / 3600), 4)


def _lt2():
    """longtail/lt2.py (Graduation Survival 2, lane A) or None when it is not there or does not import. Read through
    importlib every time, so a missing module is never an error and a test can take it away."""
    try:
        return importlib.import_module("longtail.lt2")
    except Exception:  # noqa: BLE001 - not merged, or broken: every reader falls back to today's code
        return None


def pool_fates(con):
    """The graduations with their fate, one row per token. 9.12. (LT2): longtail/lt2.fates when it is there (the one
    rule of Graduation Survival 2: day candles to 90 days, rugs, creators; every row carries entry_h); without it, or
    when it fails, today's rule below (_pool_fates_today), whose rows carry entry_h as well."""
    fates = getattr(_lt2(), "fates", None)
    if fates is None:
        return _pool_fates_today(con)
    try:
        rows = fates(con)
    except sqlite3.OperationalError:
        # 9.12. (review UX-F2, POGON-4): "database is locked" while the collector writes. Today's rule on the same
        # locked file would read nothing (or, a moment later, cost ~340 MB and drop the LT2 block): the refresh fails
        # instead, the copy shown stays as it is and is computed again a minute later
        raise
    except Exception as e:  # noqa: BLE001 - a failing new reader never takes the page down
        print(f"longtailpub: lt2.fates: {type(e).__name__}: {e}"[:200], flush=True)
        return _pool_fates_today(con)
    for r in rows:   # every reader of these rows may rely on the key
        r.setdefault("entry_h", 0.0)
    return rows


def _pool_fates_today(con):
    """[{pool, launchpad, name, created_ts, event, last, peak_x, fdv0, fdv_now, last_ts, entry_h}] with the tracker's
    own rule: the same pools and the same fate as longtail/analyze.summary, read in two ordered passes."""
    from longtail import analyze as A
    pools = {}
    for r in _q(con, "SELECT * FROM pools"):
        pools[r["pool"]] = r
    if not pools:
        return []
    fates = {}
    for pool, c in _stream(con, "SELECT pool, ts, o, c, v FROM candles WHERE ts>0 ORDER BY pool, ts"):
        row = pools.get(pool)
        if row is None or not row["created_ts"]:
            continue
        pts, win, s = [], [], 0.0
        for x in c:   # trailing 24 h volume, the same window as analyze.paths (t > ts - 86400), kept as a running sum
            win.append((x[1], x[4] or 0))
            s += x[4] or 0
            while win and win[0][0] <= x[1] - 86400:
                s -= win.pop(0)[1]
            pts.append(((x[1] + 3600 - row["created_ts"]) / 3600, x[3], s))
        p0 = row["price0"] or c[0][2]
        fates[pool] = (p0, pts, c[-1][3], c[-1][1])
    last_obs = {}
    for pool, o in _stream(con, "SELECT pool, ts, age_h, price, vol_h24, fdv FROM obs ORDER BY pool, ts"):
        row = pools.get(pool)
        if row is None:
            continue
        last_obs[pool] = (o[-1][5], o[-1][1])
        if pool not in fates:
            # 8.12. (HK-UZORAK, H17): each reading's price as analyze.paths reads it (obs_price): a pool whose liquidity
            # was pulled keeps a meaningless pool price while the FDV of the same reading shows the fall
            p0 = row["price0"]
            f0 = row["fdv0"] or (p0 or 0) * 1e9
            pts = [(x[2], A.obs_price(x[3], x[5], p0, f0), x[4]) for x in o if x[2] is not None]
            fates[pool] = (p0, pts, None, None)
    out = []
    for pool, (p0, pts, last_c, last_c_ts) in fates.items():
        row = pools[pool]
        fdv0 = row["fdv0"] or (p0 or 0) * 1e9
        if not (p0 and pts and A.is_grad(fdv0)):   # 7.12.: also not > 500k $ at the start (not a graduation)
            continue
        ev, last, peak = A.fate(p0, pts)
        fnow, fts = last_obs.get(pool, (None, None))
        if last_c_ts and (not fts or last_c_ts + 3600 > fts):
            fnow, fts = (last_c or 0) * 1e9, last_c_ts + 3600
        out.append({"pool": pool, "launchpad": _launchpad(row), "name": row["name"], "token": row["token"],
                    "created_ts": row["created_ts"], "event": ev, "last": last, "peak_x": round(peak, 2),
                    "fdv0": row["fdv0"], "fdv_now": fnow, "last_ts": fts, "entry_h": _entry_h(row)})
    return A.first_per_token(out)   # 7.12.: one graduation per token (its earliest pool), never the same mint twice


def _km_median(curve):
    for t, s in curve:
        if s <= 0.5:
            return round(t, 2)
    return None


def _ripe(n_old):
    """A checkpoint (24 h, 7 d ...) of a group is shown once MIN_GROUP of its tokens are old enough to have reached
    it (longtail/analyze.old_enough); until then the page shows a dash, never the value carried forward from a
    younger age. A missing count (data built by hand, an old copy) reads as "not yet"."""
    return n_old is not None and n_old >= MIN_GROUP


def _km_takes_entry():
    """True when longtail/analyze.km counts delayed entry (its `entry` argument, LT2 lane A)."""
    from longtail import analyze as A
    try:
        return "entry" in inspect.signature(A.km).parameters
    except (TypeError, ValueError):
        return False


def _survival(items, now, cps, entry):
    """(km result, km curve, old) of a group. 9.12. (LT2, critique M1): with `entry` each graduation counts only from
    the age at which we first saw it (analyze.km's delayed entry), so graduations the night history found weeks later
    (mostly survivors) no longer lift the early ages, and `old` counts only the graduations that were seen before the
    checkpoint and are at least that old. Without `entry`, or while analyze.km has no delayed entry, today's numbers
    (every graduation from its start; old = analyze.old_enough)."""
    from longtail import analyze as A
    pairs = [(r["event"], r["last"]) for r in items]
    if entry and _km_takes_entry():
        ent = [r.get("entry_h") or 0 for r in items]
        res, curve = A.km(pairs, cps, entry=ent)
        old = {cp: sum(1 for r, e in zip(items, ent) if e < cp and r["created_ts"] and now - r["created_ts"] >= cp * 3600)
               for cp in cps}
        return res, curve, old
    res, curve = A.km(pairs, cps)
    return res, curve, A.old_enough([r["created_ts"] for r in items], now, cps)


def _group(items, now, entry=True):
    from longtail import analyze as A
    if not items:
        return None
    res, curve, old = _survival(items, now, A.CHECKPOINTS, entry)
    peaks = [r["peak_x"] for r in items]
    dead = [r["event"] for r in items if r["event"] is not None]
    created = [r["created_ts"] for r in items]
    return {"n": len(items), "cp": {str(k): {**v, "old": old[k], "ripe": _ripe(old[k])} for k, v in res.items()},
            "span_h": round(max(0.0, (now - min(created)) / 3600), 1),   # the age of the group's oldest graduation
            "curve": _thin(curve), "half_dead_h": _km_median(curve),
            "median_death_h": round(statistics.median(dead), 2) if dead else None,
            "share_2x": round(sum(p >= 2 for p in peaks) / len(peaks), 4),
            "median_peak_x": round(statistics.median(peaks), 2),
            "first_ts": min(created), "last_ts": max(created)}


def _thin(curve, cap=400):
    """The step curve with about `cap` points (enough for a 700 px wide chart), always keeping the last one and the
    last step at or before each checkpoint (8.12., HK-UZORAK H18: without it the thinned line read 18 % at 7 days
    where the table, from the full curve, read 17 %: the steps just before 7 d had been dropped)."""
    if len(curve) <= cap:
        return [(round(t, 3), round(s, 4)) for t, s in curve]
    step = len(curve) / cap
    idx = {int(i * step) for i in range(cap)} | {len(curve) - 1}
    ts = [t for t, _s in curve]   # ascending (km)
    idx |= {j for j in (bisect.bisect_right(ts, cp) - 1 for cp in CPS) if j >= 0}
    return [(round(curve[i][0], 3), round(curve[i][1], 4)) for i in sorted(idx)]


def _bucket_fdv(v):
    if not v:
        return None
    return "<$50k" if v < 50_000 else ("$50-100k" if v < 100_000 else ">=$100k")


def _lite(items, now, entry=True):
    """Survival at 24 h and 7 d (Kaplan-Meier, the tracker's rule) and the half-dead age, without the curve.
    old24 / old168: how many of the group graduated at least that long before `now` (see _ripe); with `entry`
    (9.12., LT2) counted from the age at which we first saw each graduation, as in _survival."""
    if not items:
        return None
    res, curve, old = _survival(items, now, (24, 168), entry)
    return {"n": len(items), "s24": res[24]["survival"], "s168": res[168]["survival"], "at24": res[24]["at_risk"],
            "at168": res[168]["at_risk"], "old24": old[24], "old168": old[168], "half_dead_h": _km_median(curve)}


def _month(ts):
    return time.strftime("%Y-%m", time.gmtime(ts))


# the first-30-minute splits (7.12.): three groups each, shown once a group has MIN_GROUP tokens
SPLITS = {"top5": ("top5_buy_share", (("lt30", 0, 0.3), ("30to60", 0.3, 0.6), ("ge60", 0.6, 1.01))),
          "sold": ("sold_30m_share", (("lt30", 0, 0.3), ("30to60", 0.3, 0.6), ("ge60", 0.6, 1.01)))}


def _quantiles(vals, k=100):
    """k+1 quantiles of a list (for a percentile on the token page without shipping every value)."""
    v = sorted(vals)
    if not v:
        return []
    return [round(v[min(len(v) - 1, int(i * (len(v) - 1) / k))], 4) for i in range(k + 1)]


def percentile(q, x):
    """Share (0..1) of graduations below x, from the quantiles in compute()["top5_q"]."""
    if not q or x is None:
        return None
    below = sum(1 for v in q if v < x)
    return round(below / len(q), 2)


def first30_rows(con):
    """{pool: {"top5_buy_share", "sold_30m_share", "n_buyers", "src"}}: the first 30 minutes of every graduation that
    has a read of them. 10.12. (Helius plan): a trades read that reached the graduation (snipers.complete = 1) first,
    then the summary read from Solana's history (early30, status 'ok': the whole window, with deep.snipers' two
    definitions), then an incomplete trades read with trades in it (what the page counted before). Two small tables
    (one row per pool), never early_trades: the refresh stays as cheap as before."""
    out = {}
    for r in _q(con, "SELECT pool, top5_buy_share, sold_30m_share, n_buyers, complete FROM snipers WHERE n_trades > 0"):
        out[r[0]] = {"top5_buy_share": r[1], "sold_30m_share": r[2], "n_buyers": r[3], "src": "trades",
                     "_complete": bool(r[4])}
    for r in _q(con, "SELECT pool, top5_share, sold30_share, n_buyers FROM early30 WHERE status = 'ok' "
                     "AND COALESCE(n_buys, 0) + COALESCE(n_sells, 0) > 0"):
        old = out.get(r[0])
        if old is None or not old["_complete"]:
            out[r[0]] = {"top5_buy_share": r[1], "sold_30m_share": r[2], "n_buyers": r[3], "src": "early30",
                         "_complete": True}
    return out


def top5_of(con, pool):
    """The top-5 share of one pool's first 30 minutes (first30_rows' order: a complete trades read, early30, an
    incomplete trades read), or None. Two primary-key reads."""
    sn = _q(con, "SELECT top5_buy_share, complete FROM snipers WHERE pool=? AND n_trades > 0", pool)
    if sn and sn[0][1]:
        return sn[0][0]
    e = _q(con, "SELECT top5_share FROM early30 WHERE pool=? AND status = 'ok' "
                "AND COALESCE(n_buys, 0) + COALESCE(n_sells, 0) > 0", pool)
    if e:
        return e[0][0]
    return sn[0][0] if sn else None


def compute(con, now=None):
    """Everything the two pages show, as plain JSON-able data.

    9.12. (LT2, critique M1): the survival of `launchpads`, `all`, `fdv` and `similar` counts each graduation from the
    age at which we first saw it (entry=True), so the check page, the token card and /hackathon read honest numbers
    through the same keys. `months`, `snipers`, `first30` and `first30_all` compare graduations of the same days as we
    found them (entry=False): the months show our capture, the first-30-minute groups have their own comparison row.
    The Graduation Survival 2 block (longtail/lt2.compute, the data contract) is under "lt2" when lt2 is there."""
    now = int(now or time.time())
    rows = pool_fates(con)
    out = {"v": DATA_V, "computed": now, "n": len(rows), "launchpads": {}, "fdv": {}, "snipers": {}, "latest": [],
           "n_snipers": 0}
    for lp in LAUNCHPADS:
        g = _group([r for r in rows if r["launchpad"] == lp], now, entry=True)
        if g:
            out["launchpads"][lp] = g
    if rows:
        out["all"] = _group(rows, now, entry=True)
    for b in ("<$50k", "$50-100k", ">=$100k"):
        g = _group([r for r in rows if _bucket_fdv(r["fdv0"]) == b], now, entry=True)
        if g:
            out["fdv"][b] = g
    sn = first30_rows(con)   # 10.12. (Helius plan): with the first 30 minutes read from Solana (early30)
    with_sn = [r for r in rows if r["pool"] in sn]
    out["n_snipers"] = len(with_sn)
    for key, col in (("top5", "top5_buy_share"), ("sold", "sold_30m_share")):
        for lab, test in (("lt50", lambda v: v < 0.5), ("ge50", lambda v: v >= 0.5)):
            g = _group([r for r in with_sn if sn[r["pool"]][col] is not None and test(sn[r["pool"]][col])], now,
                       entry=False)
            if g:
                out["snipers"][f"{key}_{lab}"] = g
    # 7.12.: the first 30 minutes in three groups each, by graduation month and launchpad, similar starts, totals
    out["first30"] = {}
    for key, (col, groups) in SPLITS.items():
        for lab, lo, hi in groups:
            g = _lite([r for r in with_sn if sn[r["pool"]][col] is not None and lo <= sn[r["pool"]][col] < hi], now,
                      entry=False)
            if g:
                out["first30"][f"{key}_{lab}"] = g
    # 8.12. (HK-UZORAK, H16a): the first-30-minute groups only hold graduations whose trades could still be read, so
    # they span fewer days than the rest of the page; every graduation of the same days, with the same rule, is the
    # row they are compared with (never the all-time numbers)
    win = [r["created_ts"] for r in with_sn if r["created_ts"]]
    if win:
        out["first30_win"] = [min(win), max(win)]
        # 10.12. (Helius plan): how many graduations and months the section covers, and how many of them were read
        # from Solana (early30: a sample spread over the older months)
        n_chain = sum(1 for r in with_sn if sn[r["pool"]]["src"] == "early30")
        out["first30_cover"] = {"n": len(with_sn), "months": len({_month(t) for t in win}), "from_ts": min(win),
                                "to_ts": max(win), "n_chain": n_chain}
        if n_chain:
            # the section is no longer a run of days: a sample of older months next to the newest weeks, so "every
            # graduation of the same days" would be every graduation, with another mix of months. The row to compare
            # with is then the section's own graduations without the split (same months, same mix).
            out["first30_all"] = _lite(with_sn, now, entry=False)
            out["first30_all_kind"] = "section"
        else:
            out["first30_all"] = _lite([r for r in rows if r["created_ts"] and min(win) <= r["created_ts"] <= max(win)],
                                       now, entry=False)
    out["top5_q"] = _quantiles([sn[r["pool"]]["top5_buy_share"] for r in with_sn
                                if sn[r["pool"]]["top5_buy_share"] is not None])
    months = {}
    for r in rows:
        months.setdefault(_month(r["created_ts"]), {}).setdefault(r["launchpad"], []).append(r)
    out["months"] = {m: {lp: _lite(items, now, entry=False) for lp, items in by.items() if lp in LAUNCHPADS}
                     for m, by in sorted(months.items())}
    out["similar"] = {}
    for lp in LAUNCHPADS:
        for b in ("<$50k", "$50-100k", ">=$100k"):
            g = _lite([r for r in rows if r["launchpad"] == lp and _bucket_fdv(r["fdv0"]) == b], now, entry=True)
            if g:
                out["similar"][f"{lp}|{b}"] = g
    calls = (_q(con, "SELECT SUM(n) FROM calls") or [[0]])[0][0] or 0
    # 8.12. (audit liste-10, ostalo-4): the page said "7.830 tracked" and under it "8.173 with minute candles": this
    # count was the whole table, the tiles are the filtered graduations (one per token, a real graduation size).
    # Both now count the same rows.
    early = {r["pool"] for r in _q(con, "SELECT pool FROM early WHERE n_min > 0")}
    minute = sum(1 for r in rows if r["pool"] in early)
    out["totals"] = {"n": len(rows), "launchpads": len({r["launchpad"] for r in rows if r["launchpad"]}),
                     "months": len(months), "calls": int(calls), "minute": int(minute), "snipers": len(with_sn),
                     "first_ts": min((r["created_ts"] for r in rows), default=None),
                     "last_ts": max((r["created_ts"] for r in rows), default=None)}
    for r in sorted(rows, key=lambda r: -r["created_ts"])[:30]:
        out["latest"].append({k: r[k] for k in ("launchpad", "name", "pool", "created_ts", "event", "peak_x",
                                                 "fdv0", "fdv_now", "last_ts")})
    blk = _lt2_block(con, now, rows)
    if blk is not None:
        out["lt2"] = blk
    return out


def _lt2_block(con, now, rows):
    """The Graduation Survival 2 block (the data contract of longtail/lt2.compute) or None. 9.12. (critique M8): the
    copy the collector wrote (lt2.read_cache, at most two hours old) when there is one, else computed here from the
    rows compute() already holds. A missing module or function, or any error, means no block: the page then shows
    today's sections and the "collecting" lines."""
    m = _lt2()
    if m is None:
        return None
    try:
        blk = None
        read = getattr(m, "read_cache", None)
        if read is not None:
            try:
                blk = read(7200)
            except Exception as e:  # noqa: BLE001 - an unreadable copy: compute instead
                print(f"longtailpub: lt2.read_cache: {type(e).__name__}: {e}"[:200], flush=True)
                blk = None
        if not isinstance(blk, dict):
            blk = m.compute(con, now, rows)
        return blk if isinstance(blk, dict) else None
    except sqlite3.OperationalError:
        raise   # a locked file: the refresh fails and the copy shown (with its block) stays, see pool_fates
    except Exception as e:  # noqa: BLE001 - no block; every other key of compute() is already there
        print(f"longtailpub: lt2.compute: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def _cache_file(path):
    return os.path.join(os.path.dirname(path) or ".", "ui_survival.json")


def _drop_pages():
    """9.12. (review UX-F1, POGON-1): the rendered tracker pages ui/public keeps for PUBLIC_CACHE_S (900 s) are dropped
    once a new summary is stored, so the page built from the previous copy (after a deploy: the old layout and its
    "collecting since" line, or "The numbers are being computed") is not served for 15 more minutes. Only when
    ui/public is loaded in this process (the web process); never an error."""
    P = sys.modules.get("ui.public")
    if P is None:
        return
    try:
        with P._lock:
            for p in list(PUB.values()) + list(API.values()):
                P._cache.pop(p, None)
    except Exception as e:  # noqa: BLE001 - the copies then live out their cache time
        print(f"longtailpub: page copies not dropped: {type(e).__name__}: {e}"[:200], flush=True)


def _refresh(path):
    """Compute the summary of `path` into the memory copy and the file copy; returns what it computed (None on an
    error), so a caller that waits reads its own result even if a background refresh of another database lands in
    the memory copy at the same moment (8.12.: seen in tests that switch databases)."""
    data = None
    try:
        con = _ro(path)
        if con is None:
            data = None
        else:
            try:
                data = compute(con)
            finally:
                con.close()
        with _lock:
            prev = _mem["data"] if _mem["db"] == path else None
        if data is not None and not data.get("n") and isinstance(prev, dict) and prev.get("n"):
            # 9.12. (review POGON-2, SEAM-A-DB-1): "0 graduations" where the copy shown has some is a store that could
            # not be read (locked while the collector writes), never stored: the copy shown stays
            raise RuntimeError(f"0 graduations read where the copy shown has {prev.get('n')}: not stored")
        soon = bool(data) and "lt2" not in data and _lt2() is not None
        if soon and isinstance(prev, dict) and isinstance(prev.get("lt2"), dict):
            # 9.12. (review UX-F2): the new block failed; the previous one (with its own "computed") stays, so the
            # pages do not fall back to the old layout and its "collecting" line
            data["lt2"] = prev["lt2"]
        with _lock:   # a failed block is tried again after RETRY_S, not after TTL_S
            _mem.update(t=time.time() - (TTL_S - RETRY_S if soon else 0), data=data, db=path)
        if data:
            try:
                tmp = _cache_file(path) + ".tmp"
                with open(tmp, "w") as f:
                    json.dump(data, f)
                os.replace(tmp, _cache_file(path))
            except OSError:
                pass
            _drop_pages()
    except Exception as e:  # noqa: BLE001
        print(f"longtailpub: {type(e).__name__}: {e}"[:200], flush=True)
        with _lock:   # the copy shown stays; the next view after RETRY_S computes again (not on every view)
            if _mem["db"] == path and _mem["data"] is not None:
                _mem["t"] = time.time() - TTL_S + RETRY_S
        data = None
    finally:
        with _lock:
            _mem["busy"] = False
    return data


def summary():
    """(data or None, state): state "ok", "empty" (no database / no graduations) or "computing"."""
    path = db_path()
    with _lock:
        if _mem["db"] != path:
            _mem.update(t=0.0, data=None, db=path)
        fresh = _mem["data"] is not None and time.time() - _mem["t"] < TTL_S
        data = _mem["data"]
    if fresh:
        return data, "ok"
    con = _ro(path)
    if con is None:
        return None, "empty"
    try:
        r = _q(con, "SELECT COUNT(*) FROM pools")
    finally:
        con.close()
    if not r and data is not None:   # 9.12.: a store locked right now keeps the copy shown, never "empty"
        return data, ("ok" if data.get("n") else "empty")
    n = (r or [[0]])[0][0]
    if not n:
        return None, "empty"
    if data is None:   # after a restart: the last copy on disk, refreshed in the background
        try:
            with open(_cache_file(path)) as f:
                data = json.load(f)
            if not isinstance(data, dict) or data.get("v") not in SHOWN_V:
                data = None   # written by an older version: computed again before anything is shown
            else:
                with _lock:
                    _mem.update(data=data, t=0.0)
        except (OSError, ValueError):
            data = None
    if data is None and n <= SYNC_MAX_POOLS:
        with _lock:
            _mem["busy"] = True
        data = _refresh(path)
        return (data, "ok") if data and data.get("n") else (None, "empty")
    with _lock:
        start = not _mem["busy"]
        _mem["busy"] = True
    if start:
        threading.Thread(target=_refresh, args=(path,), daemon=True, name="longtail-ui").start()
    if data is None:
        return None, "computing"
    return data, ("ok" if data.get("n") else "empty")


def drop_cache():
    with _lock:
        _mem.update(t=0.0, data=None, db=None, busy=False)
    with _sample_lock:
        _sample_mem.update(t=0.0, db=None, body=None)


# ---------- the judges' sample list ----------------------------------------------------------------------------------
# 8.12. (HK-LISTA, owner: "napravi sve što treba za hackathon"): /graduation-survival/sample.tsv is one past UTC day of
# graduations as `longtail/sample.py export_list` writes it (pool, token mint, launchpad, created_ts: public on-chain
# identifiers, no wallet, holder, name or price), so `run_longtail.py sample --fetch-list` gets the judges' list from
# the live site and nobody has to open a shell. Read only (the same _ro connection as the pages), never a network call;
# run_ui sends it as text/plain, noindex, nofollow, public for an hour; it is not in the sitemap or robots.txt.
SAMPLE = {"en": "/graduation-survival/sample.tsv"}   # English only, no HR twin
SAMPLE_MIN_AGE_D = 9      # every graduation of the chosen day is at least this many days old (7-day path + margin)
SAMPLE_CAP = 200          # rows, oldest first (export_list's cut)
SAMPLE_TTL_S = 3600       # the body is kept in memory this long
SAMPLE_LOOKBACK = 45      # past days with graduations tried, newest first
SAMPLE_MIN_ROWS = 50      # 9.12.: the newest old-enough day with at least this many rows wins, else the fullest day
SAMPLE_UNAVAILABLE = b"The sample list is not available right now, please try again later.\n"
_sample_lock = threading.Lock()
_sample_mem = {"t": 0.0, "db": None, "body": None}


def sample_text(path=None, now=None):
    """The list text (comment line + export_list) for one UTC day whose graduations are all at least SAMPLE_MIN_AGE_D
    days old: 9.12. (the live list had 1 row) the newest such day with at least SAMPLE_MIN_ROWS rows among the last
    SAMPLE_LOOKBACK days that have graduations, else the one with the most rows (the newer on a tie). None when the
    store is missing, empty or has no such day. 28.12.: a day of the random sample has a tenth of the rows, so MIN_GROUP
    of them are enough there; with SAMPLE_MIN_ROWS the list would stay on the last day followed in full."""
    from longtail import lt2, sample as S   # not at import: longtail/sample.py imports this module
    now = int(now if now is not None else time.time())
    con = _ro(path or db_path())
    if con is None:
        return None
    try:
        # the start of the UTC day that holds now - 9 days: a day that ends at or before it is wholly old enough
        limit = (now - SAMPLE_MIN_AGE_D * 86400) // 86400 * 86400
        best = None   # (rows, day, text)
        for _ in range(SAMPLE_LOOKBACK):
            r = _q(con, "SELECT MAX(created_ts) FROM pools WHERE created_ts < ?", limit)
            if not r or r[0][0] is None:
                break
            start = int(r[0][0]) // 86400 * 86400
            day = time.strftime("%Y-%m-%d", time.gmtime(start))
            text = S.export_list(con, day, cap=SAMPLE_CAP, now=now)
            n = sum(1 for ln in text.splitlines() if ln and not ln.startswith("#"))
            if n and (best is None or n > best[0]):
                best = (n, day, text)
            if n >= (MIN_GROUP if lt2.uzorak(con, start, start + 86400) else SAMPLE_MIN_ROWS):
                break
            limit = start
        if best is None:
            return None
        n, day, text = best
        return (f"# MemeSonar graduation survival sample: graduations recorded on {day} UTC, {n} pools; "
                "public on-chain identifiers only\n" + text)
    finally:
        con.close()


def sample_tsv(now=None):
    """(status, body bytes) of SAMPLE: 200 and the list, kept in memory for SAMPLE_TTL_S; 503 and one plain sentence
    when the store is missing, empty, unreadable or has no old-enough day (never 500, never cached)."""
    path = db_path()
    t = time.time()
    with _sample_lock:
        if _sample_mem["body"] is not None and _sample_mem["db"] == path and t - _sample_mem["t"] < SAMPLE_TTL_S:
            return 200, _sample_mem["body"]
        try:
            text = sample_text(path, now)
        except Exception as e:  # noqa: BLE001 - a broken store is "not available", not a server error
            print(f"longtailpub sample: {type(e).__name__}: {e}"[:200], flush=True)
            text = None
        if not text:
            return 503, SAMPLE_UNAVAILABLE
        body = text.encode("utf-8")
        _sample_mem.update(t=t, db=path, body=body)
        return 200, body


# ---------- API usage -------------------------------------------------------------------------------------------------

KEY_FIELDS = ("plan", "monthly_call_credit", "current_total_monthly_calls", "current_remaining_monthly_calls",
              "rate_limit_request_per_minute")


def key_reading(con):
    """The last /key reading the collector stored, only the plan numbers (whitelist: nothing else is ever shown)."""
    r = _q(con, "SELECT value FROM kv WHERE key='key_usage'")
    if not r:
        return {}
    raw = r[0][0] or ""
    d = None
    for parse in (json.loads, ast.literal_eval):
        try:
            d = parse(raw)
            break
        except (ValueError, SyntaxError, TypeError):
            continue
    if not isinstance(d, dict):
        return {}
    out = {}
    for k in KEY_FIELDS:
        v = d.get(k)
        if k == "plan":
            if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9 ._-]{1,40}", v):
                out[k] = v
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = int(v)
    return out


def _own_since(con):
    """When the collection moved to MemeSonar's own CoinGecko plan (longtail/vlastiti.py), or None before that."""
    try:
        r = _q(con, "SELECT value FROM kv WHERE key='own:since'")
        return int(float(r[0][0])) if r else None
    except (TypeError, ValueError):
        return None


def _ask(read):
    """read(connection) for one sentence of a page; None when the store cannot be read (the page then opens without the
    sentence)."""
    try:
        con = _ro()
        if con is None:
            return None
        try:
            return read(con)
        finally:
            con.close()
    except Exception:  # noqa: BLE001 - one sentence never closes a page
        return None


def own_since():
    return _ask(_own_since)


def _uz_words(x):
    """The block a page's words follow: x itself, or while its numbers are not there yet only when a random sample was
    followed (as the block's "sample", without the counts)."""
    if x is not None:
        return x
    uz = _ask(lambda con: _lt2().uzorak(con))
    return {"sample": {"periods": uz}} if uz else None


def own_note(lang, x=None):
    """What changed with the own plan, for the survival page; "" before it. With the random sample on (the block's
    "sample") it says that first, and from the older note only what still holds."""
    ts = own_since()
    if not ts:
        return ""
    s, uz = OWN_NOTE[lang], (x or {}).get("sample")
    if uz:
        kraj = "until_ts" in uz["periods"][-1]
        s = _uz(UZ_NOTE[lang][0] + (UZ_NOTE[lang][1] if kraj else "") + UZ_NOTE[lang][2]
                + (UZ_NOTE[lang][3] if kraj or uz["periods"][0]["since_ts"] > ts + 86400 else ""), uz, lang)
    return f"<p class=lt-note id=own-note>{esc(s.format(d=_date(ts + H_ZG, lang)))}</p>"


def _by_plan(rows, own_rows, since):
    """({month: calls} on the first plan, {month: calls} on the own plan). The day of the change belongs to both: its
    own part is what the tracker counted with the own key. Two plans are never added together."""
    d0 = time.strftime("%Y-%m-%d", time.gmtime(since))
    mine = {r["day"]: r["n"] or 0 for r in own_rows}
    old, new = {}, {}
    for r in rows:
        day, n = r["day"], r["n"] or 0
        o = 0 if day < d0 else min(n, mine.get(day, 0)) if day == d0 else n
        if day == d0:
            mine[day] = mine.get(day, 0) - o
        for d, x in ((old, n - o), (new, o)):
            if x:
                d[day[:7]] = d.get(day[:7], 0) + x
    return old, new


def usage():
    """{"days": [(day, {job: n})], "jobs": {job: n}, "total", "month": {YYYY-MM: n}, "key": {...}} or None."""
    con = _ro()
    if con is None:
        return None
    try:
        rows = _q(con, "SELECT day, job, n FROM calls ORDER BY day")
        key, since = key_reading(con), _own_since(con)
        uz = getattr(_lt2(), "uzorak", lambda c: [])(con)
        plans = _by_plan(rows, _q(con, "SELECT day, SUM(n) AS n FROM own_calls GROUP BY day"), since) if since else None
        targets = {}
        for r in _q(con, "SELECT key, value FROM kv WHERE key LIKE 'pace:target:%'"):
            try:
                targets[r[0][len("pace:target:"):]] = int(float(r[1]))
            except (TypeError, ValueError):
                continue
    finally:
        con.close()
    days, jobs, month = {}, {}, {}
    for r in rows:
        job = r["job"] if r["job"] in JOB_COLOR else "other"
        days.setdefault(r["day"], {})
        days[r["day"]][job] = days[r["day"]].get(job, 0) + (r["n"] or 0)
        jobs[job] = jobs.get(job, 0) + (r["n"] or 0)
        month[r["day"][:7]] = month.get(r["day"][:7], 0) + (r["n"] or 0)
    return {"days": sorted(days.items()), "jobs": jobs, "total": sum(jobs.values()), "month": month, "key": key,
            "targets": targets, "own": since, "plans": plans, **({"sample": {"periods": uz}} if uz else {})}


def grouped(u):
    """usage() with the jobs of GROUP summed into their group (8.12., H6), for the judges' card only: the totals stay
    the same, and usage() itself keeps every job (the Hackathon page reads it)."""
    def fold(d):
        out = {}
        for j, n in d.items():
            out[GROUP.get(j, j)] = out.get(GROUP.get(j, j), 0) + n
        return out
    return dict(u, jobs=fold(u["jobs"]), days=[(day, fold(d)) for day, d in u["days"]])


def stacked(d):
    """{job: n} with the jobs of STACK summed into their stack (9.12., LT2): what the chart, its legend and the daily
    table of the judges' card draw. The sum of the values is unchanged."""
    out = {}
    for j, n in d.items():
        out[STACK.get(j, j)] = out.get(STACK.get(j, j), 0) + n
    return out


# ---------- formatting ------------------------------------------------------------------------------------------------

def _pct(x, lang, dec=None):
    if x is None:
        return "–"
    v = x * 100
    d = dec if dec is not None else (1 if 0 < v < 10 else 0)
    s = f"{v:.{d}f}"
    return s + "%" if lang == "en" else s.replace(".", ",") + " %"


def _num(x, lang):
    s = f"{int(x):,}"
    return s if lang == "en" else s.replace(",", ".")


def _hours(h, lang):
    if h is None:
        return "–"
    if h < 1:
        return f"{h * 60:.0f} min"
    if h < 48:
        s = f"{h:.1f} h"
        return s if lang == "en" else s.replace(".", ",")
    return f"{h / 24:.1f} d" if lang == "en" else f"{h / 24:.1f} d".replace(".", ",")


def _usd(x):
    if not x:
        return "–"
    for d, u in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if x >= d:
            return f"${x / d:.1f}{u}"
    return f"${x:.0f}"


def _date(ts, lang):
    t = time.gmtime(ts)
    if lang == "en":
        return time.strftime("%d %b %Y", t).lstrip("0")
    return f"{t.tm_mday}. {t.tm_mon}. {t.tm_year}."


def _ago(sec, lang):
    h = sec / 3600
    if h < 1:
        return f"{max(1, int(sec / 60))} min"
    if h < 48:
        return f"{h:.0f} h"
    return f"{h / 24:.0f} d"


def credit(lang):
    """The source credit under a data block (track rule, CoinGecko attribution guide): visible, next to the data, a
    plain link, no logo and no claim of partnership. Styled inline so it reads the same on the token page."""
    t = T["en" if lang == "en" else "hr"]
    return (f'<p class=lt-src style="font-size:13.5px;margin:6px 4px 12px"><a href="{CG_API_URL}" target=_blank '
            f'rel="noopener">{esc(t["credit"])}</a></p>')


# ---------- what lane F's switches stop (longtail/paused.py, longtail/config.json) ----------------------------------

# 8.12. (HK-KARTICA), checked against longtail/deep.py, jobs.py and wallets.py: "call" means the request itself is no
# longer made (deep.seconds, deep.holders, deep.trending_snap, wallets.pnl, deep.liq); "storage" means the request still
# runs and feeds the page, only its raw rows are not kept (deep.snipers reads /trades either way, early_trades only
# guards the INSERT). liq was never collected: no text below names it.
PAUSE_KIND = {"seconds": "call", "holders": "call", "trending": "call", "top_traders": "call", "liq": "call",
              "early_trades": "storage"}
PAUSED_SINCE = "2026-12-08"   # the owner's decision; also what the texts say when the switches cannot be read


def _paused():
    """(switches that are off, the day they were paused as YYYY-MM-DD), read at render time so the texts follow
    longtail/config.json. A missing module or an unreadable config reads as the state since 8 Dec 2026: every switch
    off (what the texts said before they followed the switches)."""
    try:
        cfg = importlib.import_module("longtail.paused").config()
        off = {name for name in PAUSE_KIND if cfg["collect"].get(name) is not True}
        since = cfg.get("paused_since")
        datetime.strptime(since, "%Y-%m-%d")
    except Exception:  # noqa: BLE001  the page never fails on the collector's config
        return set(PAUSE_KIND), PAUSED_SINCE
    return off, since


def _since(iso, lang):
    d = datetime.strptime(iso, "%Y-%m-%d")
    mon = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")[d.month - 1]  # no locale
    return f"{d.day} {mon} {d.year}" if lang == "en" else f"{d.day}.{d.month}.{d.year}."


def paused_reads():
    """(switches that are off, "8 Dec 2026")."""
    off, iso = _paused()
    return off, _since(iso, "en")


def _and(xs, lang="en"):
    if len(xs) < 2:
        return "".join(xs)
    return ", ".join(xs[:-1]) + (" and " if lang == "en" else " i ") + xs[-1]


def _reads(items, off, day, lang="en"):
    """'a, b and c' of the reads still made, then '; d and e until <day>' of the reads a switch has stopped."""
    stopped = lambda sw: bool(sw) and sw in off and PAUSE_KIND.get(sw) == "call"  # noqa: E731
    s = _and([x for x, sw in items if not stopped(sw)], lang)
    old = [x for x, sw in items if stopped(sw)]
    if old:
        s += f"; {_and(old, lang)} " + (f"until {day}" if lang == "en" else f"do {day}")
    return s


# ---------- texts -----------------------------------------------------------------------------------------------------

H_ZG = 3600     # the change is set for midnight in Zagreb: its date is shown in that day
OWN_NOTE = {
    "en": "Since {d} the tracker runs on a smaller data plan. Every new pump.fun graduation is still counted, the dead "
          "ones too. New letsbonk and bags graduations are no longer added. The price after 1, 3 and 7 days is read "
          "for a random part of the new graduations, and the comparison by the first 30 minutes of trading stays with "
          "the graduations before that date. A token that fell before our first look now counts from the price it "
          "opened at (before, it was left out), so the first hours can look a little worse than in older months. On "
          "busy days the first 6 hours are not read minute by minute for every graduation. The ones without an opening "
          "price are read first, so the share of early rugs can come out a little too high.",
    "hr": "Od {d} praćenje radi na manjem paketu podataka. Svako novo pump.fun bondanje i dalje se broji, i ona mrtva. "
          "Nova letsbonk i bags bondanja više se ne dodaju. Cijena nakon 1, 3 i 7 dana čita se za slučajni dio novih "
          "bondanja, a usporedba po prvih 30 minuta trgovanja ostaje na bondanjima prije tog datuma. Token koji je pao "
          "prije našeg prvog pogleda sada se broji od cijene na kojoj je otvoren (prije je bio izostavljen), pa prvi "
          "sati mogu izgledati malo lošije nego u starijim mjesecima. Kad je bondanja puno, prvih 6 sati ne čita se "
          "u minutama za svako. Prvo se čitaju ona bez početne cijene, pa udio ranih rugova može ispasti malo previsok.",
}

T = {
    "en": dict(
        title="Graduation survival: pump.fun, letsbonk and bags tokens after bonding",
        desc="How many Solana launchpad tokens are still alive 1 hour, 6 hours, 1 day, 3 days and 7 days after they "
             "graduate from the bonding curve, measured on every graduation.",
        crumb="Tools", crumb_here="Graduation survival", h1="What happens to tokens after they graduate?",
        lead="Every pump.fun, letsbonk and bags graduation we can see, followed from the minute it leaves the bonding "
             "curve. Is it still alive after 1 hour, 6 hours, a day, 3 days and a week?",
        hl_alive24="alive after 24 h", hl_alive7="alive after 7 days", hl_half="half are dead after",
        hl_2x="ever reached 2x", hl_of="{lp}, {n} graduations, {a} to {b}",
        curve_h="Survival curve by launchpad", curve_p="Share of graduated tokens still alive at each age "
        "(Kaplan-Meier: tokens we have not followed for long enough count only as long as we saw them). Time axis is "
        "stretched for the first hours.",
        tab_h="Survival at each checkpoint", lp="Launchpad", n="Graduations", dates="Graduated",
        half="Half dead after", mdeath="Median age at death", x2="Ever 2x",
        at_risk="small number = tokens still followed at that age; a dash = too few tokens are old enough for that "
                "age yet", small="small sample",
        fdv_h="Does a bigger start help?", fdv_p="Survival by fully diluted value (FDV) at graduation, all launchpads.",
        fdv_n="{n} tokens", too_few="too few tokens yet ({n})",
        sn_h="Snipers in the first 30 minutes",
        sn_p="For graduations we saw being born, every trade of the first 30 minutes is read: how concentrated the "
             "first buyers were and how many of the earliest buyers sold within 30 minutes.",
        sn_top5="Share of the first-30-min buy volume bought by the top 5 buyers",
        sn_sold="Share of the first-5-min buyers who sold within 30 min", sn_lt="under 50%", sn_ge="50% or more", sn_none="Sniper reads are still being collected "
        "({n} graduations analysed so far).",
        live_h="Latest graduations", live_p="Newest graduations and their status now. Updated {t}.",
        token="Token", age="Age", status="Status", fdv0="FDV at graduation", fdvn="FDV now", peak="Peak",
        alive="alive", dead="dead at {h}", stale="last read {a} ago",
        m_h="Method", m=[
            ("Alive / dead", "A token is dead from the first moment its price is at or below 10% of the graduation "
             "price, or (after the first day) less than $500 traded in 24 hours, or its pool is gone. Dead is final."),
            ("Graduation", "A new pool on the launchpad's DEX (PumpSwap for pump.fun, Raydium for letsbonk, Meteora "
             "DAMM v2 for bags) for a token with the launchpad's address ending, paired with SOL and seeded with real "
             "liquidity. Pools under $20k FDV are not counted."),
            ("Survival", "Kaplan-Meier estimate at 1 h, 6 h, 24 h, 3 days and 7 days, so young tokens that are still "
             "alive do not bias the numbers. Past windows are loaded including dead pools; a graduation we found "
             "later counts from the day we found it."),
            ("Data window", "{w}"),
            # 8.12. (HK-KARTICA): {src} follows lane F's switches (SRC_READS, _reads), like the judges' card
            ("Source", "CoinGecko on-chain API (GeckoTerminal): {src} Solana RPC for mint and freeze authority."),
        ],
        window="Graduations from {a} to {b} (UTC), {n} tokens. Numbers recomputed {t}.",
        api_link="Where the CoinGecko API credits went", disc="Data, not financial advice.",
        empty="Data is being collected. The first graduations appear here as soon as the tracker has followed them.",
        computing="The numbers are being computed. Reload the page in a minute.",
        credit="Data by CoinGecko API",
        # 8.12. (HK-UZORAK, H18): the fourth tile was "CoinGecko API calls used", a number for the judges, not for a
        # trader; the call count stays on the judges' card, linked under the tiles
        tot=("graduations tracked", "launchpads", "months covered", "data window"),
        tot_of="{a} to {b} · {m} with minute candles of the first 6 h · {s} with the first 30 min of trades read",
        mo_h="Survival by graduation month", mo_p="Share still alive after 24 hours and after 7 days, per launchpad and "
        "the month it graduated (Kaplan-Meier, same death rule). A point is drawn once a month has enough "
        "graduations of that launchpad that are old enough for it (24 hours, 7 days); until then the table shows a "
        "dash. Hover for the sample size.",
        mo_24="Alive after 24 h", mo_7="Alive after 7 days", mo_m="Month", mo_cell="24 h / 7 d (n)",
        mo_part="Older months are a partial sample, still being filled at night; compare months with care.",
        f30_h="First 30 minutes", f30_p="For graduations whose first 30 minutes of trades we could read (from the "
        "moment the pool opened), survival split by how concentrated the first buyers were and by how many of the "
        "earliest buyers sold within 30 minutes. A group is shown once it has enough tokens.",
        f30_g={"lt30": "under 30%", "30to60": "30-60%", "ge60": "60% or more"},
        # 8.12. (HK-UZORAK, H16a): what the section covers, and the same days without the split to compare with
        f30_win="This section covers only graduations from {a} to {b} ({n}): CoinGecko returns a pool's trades for "
        "about the last 30 days, so older graduations have no read of their first 30 minutes.",
        f30_all="All graduations of the same days",
        # 10.12. (Helius plan): a sample spread over every month read from Solana's transaction history (review: the
        # newest weeks too, where CoinGecko's read stopped short, so never "older ones"). Review 10.12.: only the
        # formula is shared (longtail/store.py, the early30 note): the wallet differs on relayed or bundled buys
        f30_mix="This section covers {n}, from {a} to {b}: {c} of them read from Solana's transaction history from the "
        "moment the pool opened (a sample spread over the months), the rest from CoinGecko's trades, read within "
        "about 30 days of the graduation. The same formula for both; the Solana read counts the wallet that received "
        "the tokens, CoinGecko's the wallet that signed, so on bundled buys the two can differ.",
        f30_all_sec="All graduations in this section",
        f30_cnt=("{g} in {m}", "graduation", "graduations", "month", "months"),
        # 8.12. (HK-PLUS-ULAZI): the way into the token check from the first screen and from every live row
        ck_label="Just graduated? Check a token", ck_ph="Token address (mint)", ck_btn="Check", ck_row="check",
        ck_row_t="Check {name}",
    ),
    "hr": dict(
        title="Preživljavanje nakon bondanja: pump.fun, letsbonk i bags tokeni",
        desc="Koliko Solana launchpad tokena je još živo 1 sat, 6 sati, 1 dan, 3 dana i 7 dana nakon što izađu s "
             "bonding krivulje, izmjereno na svakom bondanju.",
        crumb="Alati", crumb_here="Preživljavanje nakon bondanja", h1="Što se dogodi s tokenima nakon bondanja?",
        lead="Svako pump.fun, letsbonk i bags bondanje koje vidimo, praćeno od minute kad token napusti bonding "
             "krivulju. Je li još živ nakon 1 sata, 6 sati, dana, 3 dana i tjedna?",
        hl_alive24="živo nakon 24 h", hl_alive7="živo nakon 7 dana", hl_half="pola je mrtvo nakon",
        hl_2x="ikad doseglo 2x", hl_of="{lp}, {n} bondanja, {a} – {b}",
        curve_h="Krivulja preživljavanja po launchpadu", curve_p="Udio bondanih tokena koji su još živi u svakoj dobi "
        "(Kaplan-Meier: tokeni koje još nismo dovoljno dugo pratili broje se samo dok smo ih vidjeli). Os vremena je "
        "razvučena za prve sate.",
        tab_h="Preživljavanje po točkama", lp="Launchpad", n="Bondanja", dates="Bondano",
        half="Pola mrtvo nakon", mdeath="Medijan dobi smrti", x2="Ikad 2x",
        at_risk="mali broj = tokeni još praćeni u toj dobi; crtica = još premalo tokena dovoljno starih za tu dob",
        small="mali uzorak",
        fdv_h="Pomaže li veći početak?", fdv_p="Preživljavanje po FDV-u (potpuno razrijeđenoj vrijednosti) pri "
        "bondanju, svi launchpadovi.",
        fdv_n="{n} tokena", too_few="još premalo tokena ({n})",
        sn_h="Snajperi u prvih 30 minuta",
        sn_p="Za bondanja koja smo vidjeli od rođenja čitamo svaki trade prvih 30 minuta: koliko su prvi kupci bili "
             "koncentrirani i koliko je najranijih kupaca prodalo unutar 30 minuta.",
        sn_top5="Udio volumena kupnji prvih 30 min koji su kupila top 5 kupca",
        sn_sold="Udio kupaca iz prvih 5 min koji su prodali unutar 30 min", sn_lt="ispod 50 %", sn_ge="50 % ili više", sn_none="Čitanje snajpera se još skuplja "
        "(dosad analizirano {n} bondanja).",
        live_h="Najnovija bondanja", live_p="Najnovija bondanja i njihovo stanje sada. Osvježeno {t}.",
        token="Token", age="Dob", status="Stanje", fdv0="FDV pri bondanju", fdvn="FDV sada", peak="Vrh",
        alive="živ", dead="mrtav u {h}", stale="zadnje čitanje prije {a}",
        m_h="Metoda", m=[
            ("Živ / mrtav", "Token je mrtav od prvog trenutka kad mu je cijena na ili ispod 10 % cijene pri bondanju, "
             "ili (nakon prvog dana) kad se u 24 sata trguje manje od 500 $, ili kad pool nestane. Smrt je konačna."),
            ("Bondanje", "Novi pool na DEX-u launchpada (PumpSwap za pump.fun, Raydium za letsbonk, Meteora DAMM v2 za "
             "bags) za token s nastavkom adrese tog launchpada, u paru sa SOL-om i sa stvarnom likvidnošću. Poolovi "
             "ispod 20k $ FDV-a se ne broje."),
            ("Preživljavanje", "Kaplan-Meier procjena na 1 h, 6 h, 24 h, 3 dana i 7 dana, tako da mladi tokeni koji "
             "su još živi ne iskrivljuju brojke. Prošli periodi učitani su zajedno s mrtvim poolovima; bondanje koje "
             "smo našli kasnije broji se od dana kad smo ga našli."),
            ("Razdoblje podataka", "{w}"),
            ("Izvor", "CoinGecko on-chain API (GeckoTerminal): {src} Solana RPC za mint i freeze ovlasti."),
        ],
        window="Bondanja od {a} do {b} (UTC), {n} tokena. Brojke izračunate {t}.",
        api_link="Na što su potrošeni CoinGecko API krediti", disc="Podaci, ne financijski savjet.",
        empty="Podaci se skupljaju. Prva bondanja pojavit će se ovdje čim ih tracker isprati.",
        computing="Brojke se računaju. Osvježi stranicu za minutu.",
        credit="Data by CoinGecko API",   # the brand phrase stays in English (attribution guide)
        tot=("praćenih bondanja", "launchpada", "obuhvaćenih mjeseci", "razdoblje podataka"),
        tot_of="{a} – {b} · {m} s minutnim svijećama prvih 6 h · {s} s pročitanim tradeovima prvih 30 min",
        mo_h="Preživljavanje po mjesecu bondanja", mo_p="Udio još živih nakon 24 sata i nakon 7 dana, po launchpadu i "
        "mjesecu bondanja (Kaplan-Meier, isto pravilo smrti). Točka se crta kad mjesec ima dovoljno bondanja tog "
        "launchpada koja su dovoljno stara za nju (24 sata, 7 dana); dotad u tablici stoji crtica. Zadrži pokazivač "
        "za veličinu uzorka.",
        mo_24="Živo nakon 24 h", mo_7="Živo nakon 7 dana", mo_m="Mjesec", mo_cell="24 h / 7 d (n)",
        mo_part="Stariji mjeseci su djelomičan uzorak koji se još dopunjuje noću; mjesece uspoređuj oprezno.",
        f30_h="Prvih 30 minuta", f30_p="Za bondanja čije smo tradeove prvih 30 minuta mogli pročitati (od otvaranja "
        "poola), preživljavanje po tome koliko su prvi kupci bili koncentrirani i koliko je najranijih kupaca prodalo "
        "unutar 30 minuta. Skupina se prikazuje kad ima dovoljno tokena.",
        f30_g={"lt30": "ispod 30 %", "30to60": "30–60 %", "ge60": "60 % ili više"},
        f30_win="Ovaj odjeljak obuhvaća samo bondanja od {a} do {b} ({n}): CoinGecko vraća tradeove poola za "
        "otprilike zadnjih 30 dana, pa starija bondanja nemaju čitanje prvih 30 minuta.",
        f30_all="Sva bondanja istih dana",
        f30_mix="Ovaj odjeljak obuhvaća {n}, od {a} do {b}: od toga {c} iz povijesti transakcija na Solani, od "
        "otvaranja poola (uzorak raspoređen po mjesecima), a ostala iz CoinGeckovih tradeova, pročitanih unutar "
        "otprilike 30 dana od bondanja. Formula je ista za oba izvora; čitanje sa Solane broji novčanik koji je primio "
        "tokene, CoinGeckovo novčanik koji je potpisao, pa se na paketnim (bundle) kupnjama to dvoje može razlikovati.",
        f30_all_sec="Sva bondanja u ovom odjeljku",
        f30_cnt=("{g} u {m}", ("bondanje", "bondanja", "bondanja"), ("mjesecu", "mjeseca", "mjeseci")),
        ck_label="Upravo bondao? Provjeri token", ck_ph="Adresa tokena (mint)", ck_btn="Provjeri", ck_row="provjeri",
        ck_row_t="Provjeri {name}",
    ),
}

# The "Source" item of the Method box: what the tracker reads from CoinGecko; a read a switch has stopped is said "until
# 8 Dec 2026" (_reads), so the box follows longtail/config.json like the judges' card.
SRC_READS = {
    "en": [("new pools", None), ("pool re-reads", None), ("hourly and minute candles", None), ("trades", None),
           ("second candles", "seconds"), ("holders", "holders"), ("trending pools", "trending")],
    "hr": [("novi poolovi", None), ("ponovna čitanja poolova", None), ("satne i minutne svijeće", None),
           ("tradeovi", None), ("sekundne svijeće", "seconds"), ("holderi", "holders"), ("trending poolovi", "trending")],
}

# ---------- Graduation Survival 2 (LT2, 9.12.2026): texts -------------------------------------------------------------
# Owner, 8.12.: "Gdje je nakon 30 dana, nakon 60 dana, gdje su vizualne reprezentacije, ... na kojem market capu
# najčešće umru, koliko je ragano, ponavljaju se isti voleti". Every sentence below is filled from the numbers of the
# data contract (summary()["lt2"], longtail/lt2.compute); nothing here names an internal rule, threshold or weight.
# Every text that prints a rug number says "in the first 6 hours" (critique M11).
CPS2 = (1, 6, 24, 72, 168, 720, 1440, 2160)
LONG_CPS = (720, 1440, 2160)
CP_LAB = {1: "1 h", 6: "6 h", 24: "24 h", 72: "3 d", 168: "7 d", 720: "30 d", 1440: "60 d", 2160: "90 d"}
CP_COL = {1: "1h", 6: "6h", 24: "24h", 72: "3d", 168: "7d", 720: "30d", 1440: "60d", 2160: "90d"}
BAND_LAB = {"lt30k": "<$30k", "30to50k": "$30-50k", "50to100k": "$50-100k", "100to250k": "$100-250k",
            "250kto1m": "$250k-1M", "ge1m": "≥$1M"}
DEATH_LAB = {"lt1h": "<1h", "1to6h": "1-6h", "6to24h": "6-24h", "1to3d": "1-3d", "3to7d": "3-7d", "7to30d": "7-30d",
             "30to90d": "30-90d"}
RUGMIN_LAB = {"lt5": "<5", "5to15": "5-15", "15to30": "15-30", "30to60": "30-60", "60to120": "60-120",
              "120to360": "120-360"}

T2 = {
    "en": dict(
        lead="Every pump.fun graduation we saw since {a} ({n}; letsbonk and bags: only a few found so far): how long "
             "they live, how they die and who launches them again.",
        about="about", filling="being filled", first_val="first value about {d}", table="Show table",
        cp_word={1: "1 hour", 6: "6 hours", 24: "1 day", 72: "3 days", 168: "7 days", 720: "30 days", 1440: "60 days",
                 2160: "90 days"},
        t_1d="alive after 1 day", t_7d="alive after 7 days", t_30d="alive after 30 days",
        t_rug="rug in the first 6 hours", t_rep="from a creator who came back",
        t_live="{n} · seen live since {d}", t_long="range {band} · {n} · found later, counted from that day",
        t_rugsub="{n} · seen live since {d}", t_wait="collecting since {d}", wait_s="Collecting since {d}.",
        wait="Rugs in the first 6 hours, creators who come back and survival to 90 days: collecting since {d}. These "
             "sections appear here as soon as the first numbers are in.",
        all="all graduations", all_short="All", few_far="too few so far ({n})", few="too few ({n})",
        as_found="as found",
        alive_h="How many are still alive",
        alive_desc="Share of graduations still trading at each age from 1 hour to 90 days. Each graduation counts "
                   "from the moment we first saw it.",
        alive_none="Being filled: too few graduations are old enough yet.",
        alive_r1="After a day about {a} of 100 still trade ({n1}); after 7 days about {b} ({n7}).",
        alive_r1a="After a day about {a} of 100 still trade ({n1}). 7 days: being filled.",
        alive_dead="So about {x} of 100 are dead within a day and about {y} of 100 within 7 days.",
        alive_long="After {cp} about {p} {band}, from graduations we found later, counted from the day we found them.",
        alive_long2="After {cp} about {p} {band}.",
        alive_c7="Of those still trading after 7 days ({n}), {parts}.",
        alive_c7p="about {a} of 100 still trade after {cp}",
        alive_grey="The grey line counts every graduation as we found it; it is too high because many dead ones were "
                   "gone before we found them.",
        alive_fill="{cps}: being filled.", alive_cov="Day candles read for {x} of {y} tokens (collecting since {d}).",
        alive_eta="{cp}: first value about {d}.",
        k_live="counted from the moment we first saw each graduation ({n})",
        k_dash="after 7 days: graduations we found later, counted from the day we found them",
        k_band="likely range", k_found="as found (too high)",
        risk="at risk", tip_cp="{cp}: {p} alive {band} · {n} at risk", tip_found="As found, {cp}: {p}",
        th_curve=("Group", "Age", "Alive", "Range", "At risk", "Old enough"),
        when_h="When they die",
        when_desc="Of 100 graduations, how many die in each window after graduation.",
        when_r="Half are dead after {h}; about {a} of 100 die in the first hour ({n}).",
        when_r0="About {a} of 100 die in the first hour ({n}).",
        when_tip="{w}: {p} of all graduations die in this window · {n} at risk at its start",
        when_tip0="{w}: being filled", when_sub="at risk",
        th_when=("Window", "Die in it", "Deaths we saw", "At risk at its start"),
        rm_title="Minutes from graduation to the rug",
        rm_desc="Rugs in the first 6 hours, by the minute after graduation in which the crash came.",
        rm_r="Half of the rugs in the first 6 hours came within {m} minutes of graduation ({n}).",
        rm_tip="{w} min: {k} rugs in the first 6 hours", th_rm=("Minutes after graduation", "Rugs in the first 6 hours"),
        where_h="At which market cap they die",
        where_desc="Rugs in the first 6 hours by market cap just before the crash, and slow deaths by the highest "
                   "market cap reached, as shares of each.",
        where_k_rug="rugs in the first 6 hours: market cap just before the crash ({n})",
        where_k_slow="slow deaths: highest market cap reached ({n})",
        where_k_few="{s}: too few so far",
        where_r_rug="Rugs in the first 6 hours most often start from {band}: {a} of 100 ({n}).",
        where_r_slow="For tokens that died slowly the highest market cap was most often {band}: {a} of 100 ({n}).",
        where_tip_rug="{band} · rugs in the first 6 hours: {p} ({k} of {n})",
        where_tip_slow="{band} · slow deaths: {p} ({k} of {n})",
        th_where=("Market cap", "Rugs in the first 6 hours", "Slow deaths"),
        where_live="Graduations we saw live",
        where_old="Older months, as found (we found them later; they keep mostly survivors)",
        cov_rug="Rugs in the first 6 hours: measured for {x} of {y} graduations we saw live (collecting since {d}).",
        rugs_h="Rug or slow death",
        rugs_desc="Graduations at least 7 days old: rug in the first 6 hours, died slowly by 7 days, or alive at 7 "
                  "days, as shares of each group.",
        k_rug="rug in the first 6 hours", k_slow="died slowly by 7 days", k_alive="alive at 7 days",
        rugs_r="Of graduations we saw live, {about}{a} of 100 were rugs in their first 6 hours ({n}).",
        rugs_r2="Of those at least 7 days old ({n}): {a} of 100 a rug in the first 6 hours, {b} died slowly by 7 days, "
                "{c} alive at 7 days.",
        # 14.12. (second round): the same note as under /hackathon's 7-day line (ui/hackathon bl_why), once, here.
        # longtail/lt2: _rugs/_rug_row take the graduations with a minute reading (rug not None); _below skips an alive
        # token without a price at that age; the curve is Kaplan-Meier with delayed entry (entry_h)
        rugs_why="The counts of alive at 7 days differ a little between the blocks of this page, because each rests on "
                 "its own group: this split into rug and slow death takes the graduations whose first 6 hours were "
                 "read in minutes, “Alive, but below the graduation price?” leaves out a token that is alive but has "
                 "no price at exactly that age, and the survival curve counts each graduation from when we first saw "
                 "it.",
        rugs_live="Seen live, at least 7 days old", rugs_month="By month of graduation",
        rugs_old="Older months, as found",
        rugs_tip="{g} · {k}: {p} ({c} of {n})",
        th_rugs=("Group", "n", "Rug in the first 6 hours", "Died slowly by 7 days", "Alive at 7 days"),
        # 9.12. (HK5): alive above or below the graduation price, or dead, at 1, 3 and 7 days
        bl_h="Alive, but below the graduation price?",
        bl_desc="Graduations we saw from the start, at 1, 3 and 7 days: trading at or above the graduation price, "
                "alive below it, or dead.",
        bl_ages=("1 day", "3 days", "7 days"), bl_at=("1 day", "3 days", "7 days"),
        k_above="alive, at or above the graduation price", k_below="alive, below the graduation price", k_dead="dead",
        bl_r="At {age} ({n}): {a} of 100 trade at or above the graduation price, {b} are alive below it, {c} are "
             "dead.",
        bl_note="The graduation price here is the opening price of the token's first hourly candle on CoinGecko, the "
                "same for every token, and only graduations we saw from the start count. A token whose candles stop "
                "before an age is not counted at that age.",
        th_below=("Age", "n", "At or above the graduation price", "Alive below it", "Dead"),
        cr_h="Creators who come back",
        cr_desc="Share still trading to 7 days, by how many earlier graduations we tracked from the same creator "
                "wallet.",
        cr_g={"first": "first graduation from its wallet", "1to2": "1-2 earlier graduations",
              "3plus": "3 or more earlier graduations"},
        cr_base="all graduations we saw live",
        cr_r="Still trading after a day: {parts}; all graduations we saw live: {b} of 100 ({nb}).",
        cr_rp="{g}: about {a} of 100 ({n})",
        cr_tile="{k} of {n} seen live with a known creator",
        # 14.12. (judge check): 10 %, 16 % and 12 % in the groups next to 15 % for all read as a mistake
        cr_gap="The three groups hold only graduations with a creator wallet in our data; “all graduations we saw "
               "live” also counts the {k} without one, so the groups do not add up to it.",
        cr_multi="{w} wallets launched 3 or more graduations we tracked; together they launched {p} of the graduations "
                 "whose creator we know ({n}).",
        cr_dev="In {k} of {m} rugs in the first 6 hours whose early trades we stored, the token's own creator wallet "
               "sold in the first 30 minutes.",
        cr_tip="{g} · {cp}: {p} alive ({n})",
        th_cr=("Group", "n", "Alive after 1 day", "Alive after 7 days"),
        th_top=("Wallet", "Graduations we tracked", "Died within a day", "Rugs in the first 6 hours", "Alive at 7 days",
                "First to last", "Newest"),
        cr_src={"gt": "launched by", "curve": "creator wallet on pump.fun"},
        cr_exp="all graduations of the same months: about {y}", of="{a} of {b}", wallet_n="wallet {i}",
        cr_top_h="Wallets with the most graduations we tracked",
        note_w="Addresses are shown with facts only (counts and dates). A wallet in this table is not an accusation; "
               "check the block explorer.",
        note_ws="Addresses are shown with facts only (counts and dates). A wallet in these tables is not an "
                "accusation; check the block explorer.",
        how="How we count",
        cov_cr="Creators read for {x} of {y} graduations (collecting since {d}).",
        se_h="Wallets that sold right before a rug",
        se_win="From every trade of the first 30 minutes, stored for {n} tokens that graduated {a} to {b}.",
        se_cnt="{r} of them were rugs in the first 6 hours with the crash inside those 30 minutes.",
        se_wait="Collecting: the wallets are counted in a night pass over these trades. The table appears here after "
                "the first pass.",
        f30_h="The first 30 minutes", f30_note="Graduations of the same days, as found.",
        f30_note_sec="Graduations as found.",
        mo_h="How complete each month is",
        mo_desc="Per graduation month, as found: share still alive at each age, graduations found per day and our "
                "coverage of pump.fun migrations on Solana.",
        mo_r="Older months look healthier because we found their graduations weeks later, when many dead ones were "
             "already gone from the list.",
        mo_cap="Cells: share still alive at that age, in percent, as found.",
        mo_tip="{m} · {cp}: {p} alive, as found ({n})", mo_unripe="not enough tokens old enough yet",
        mo_day="per day", mo_cov="coverage", mo_inc="we found under half of pump.fun's migrations that month",
        # 14.12. (judge check): the coverage column was a dash in every row, with no word on why
        mo_cov_wait="Coverage is a dash where that month's pump.fun migrations have not been counted on Solana yet.",
        th_mo=("Month", "n", "Found per day", "Coverage"),
        lv_rug="Rug in the first 6 hours", lv_prior="Creator's earlier graduations",
        lv_yes="yes, at minute {m}", lv_yes0="yes", lv_no="no", lv_early="too early", lv_first="first",
        m_h="Method and data",
        m_grad=("Graduation", "A token that finished its launchpad's bonding curve and got its own trading pool "
                "(pump.fun to PumpSwap, letsbonk to Raydium, bags to Meteora), worth $20k to $500k at that moment; "
                "one per token."),
        m_dead=("Dead", "From the first moment the price is below a tenth of the graduation price, or, after the "
                "first day, less than $500 was traded in a day, or the pool is gone. An hour or a day without trades "
                "counts as no volume. After the first week we check once a day, up to 90 days."),
        m_count=("How we count", "Each graduation counts from the moment we first saw it. Since {d} we see "
                 "graduations within minutes; older ones we found days or weeks later, and they count only from that "
                 "day. A token that was already dead when we found it is left out, so it cannot make the numbers look "
                 "better.{chk}"),
        m_count0=("How we count", "Each graduation counts from the moment we first saw it. New graduations we see "
                  "within minutes; older ones we found days or weeks later, and they count only from that day. A token "
                  "that was already dead when we found it is left out, so it cannot make the numbers look better.{chk}"),
        m_check=" This assumes that a graduation that is still trading stays in CoinGecko's list; we check it by reading "
                "the list again a week later.",
        m_check_end=" For graduations before {e} this assumes that one that is still trading stays in CoinGecko's list; "
                    "until {e} we checked it by reading the list again a week later. Since then new graduations come "
                    "from Solana's own record.",
        m_capture=" Of our graduations still trading at 7 days, {x} ({k} of {n}) were still in the list when we read "
                  "it again a week after graduation; of those already dead, {y} ({k2} of {n2}).",
        m_capture_wait=" Whether they stay in the list is being measured: the first value comes when enough of our "
                       "graduations are a week old.",
        m_found=("As found", "The grey line counts every graduation from its start, also the ones we found weeks "
                 "later. It is too high, because in older months many dead graduations were gone from the list before "
                 "we found them; read it as 'at most'."),
        m_chain=" For {n} days of August to November we read every pump.fun migration from Solana and followed each "
                "one, so those days have no gap.",
        m_rug=("Rug", "In its first 6 hours the price fell 80% or more within 5 minutes and never came back to half "
               "of the level before the fall."),
        # 9.12. (HK5): the one group the "below the graduation price" chart counts, in the method
        m_below=("Graduation price", "Alive above or below the graduation price counts only graduations we saw from the "
                 "start; their graduation price is the opening price of the first hourly candle on CoinGecko, the same "
                 "for every token. Graduations found later are not in it."),
        m_creator=("Creator", "'Launched by' is the wallet that deployed the token (CoinGecko's on-chain data); "
                   "'creator wallet on pump.fun' is the wallet that receives the creator fees, which can change. We "
                   "only see launches that graduated while we tracked them, so earlier graduations are a lower bound. "
                   "Next to each wallet we show how all graduations of the same months did."),
        m_sellers=("Sellers", "From every trade of the first 30 minutes, stored for {n} tokens that graduated {a} to "
                   "{b}. A wallet is listed only when it sold in the 5 minutes before the crash in many of the tokens "
                   "it sold in, much more often than sellers in general."),
        m_cov=("Coverage", "On the days counted in {m} we found {x} pump.fun graduations a day; pump.fun had {y} "
                           "migrations a day on Solana."),
        m_n=("Every number shows its n", "n is the number of graduations a number was counted on. A dash or \"being "
             "filled\" means too few of them are old enough or measured yet."),
        m_window="Data window", m_source="Source",
        d_json="Data as JSON", d_csv="Survival table as CSV", d_tsv="Sample list (TSV)",
        d_src="The prices and market caps behind the JSON and CSV: CoinGecko on-chain API (GeckoTerminal).",
    ),
    "hr": dict(
        lead="Svako pump.fun bondanje koje smo vidjeli od {a} ({n}; letsbonk i bags: dosad ih je nađeno samo "
             "nekoliko): koliko žive, kako umiru i tko ih ponovno lansira.",
        about="oko", filling="puni se", first_val="prva vrijednost oko {d}", table="Prikaži tablicu",
        cp_word={1: "1 sat", 6: "6 sati", 24: "1 dan", 72: "3 dana", 168: "7 dana", 720: "30 dana", 1440: "60 dana",
                 2160: "90 dana"},
        t_1d="živo nakon 1 dana", t_7d="živo nakon 7 dana", t_30d="živo nakon 30 dana",
        t_rug="rug u prvih 6 sati", t_rep="od kreatora koji se vratio",
        t_live="{n} · viđeno uživo od {d}", t_long="raspon {band} · {n} · nađeno kasnije, brojano od tog dana",
        t_rugsub="{n} · viđeno uživo od {d}", t_wait="skupljamo od {d}", wait_s="Skupljamo od {d}.",
        wait="Rugovi u prvih 6 sati, kreatori koji se vraćaju i preživljavanje do 90 dana: skupljamo od {d}. Ti se "
             "odjeljci pojavljuju ovdje čim stignu prvi brojevi.",
        all="sva bondanja", all_short="Sva", few_far="dosad premalo ({n})", few="premalo ({n})",
        as_found="kako je nađeno",
        alive_h="Koliko ih je još živo",
        alive_desc="Udio bondanja kojima se još trguje u svakoj dobi od 1 sata do 90 dana. Svako bondanje broji se od "
                   "trenutka kad smo ga prvi put vidjeli.",
        alive_none="Puni se: još je premalo bondanja dovoljno staro.",
        alive_r1="Nakon dana još se trguje oko {a} od 100 ({n1}); nakon 7 dana oko {b} ({n7}).",
        alive_r1a="Nakon dana još se trguje oko {a} od 100 ({n1}). 7 dana: puni se.",
        alive_dead="Dakle, oko {x} od 100 mrtvo je unutar dana, a oko {y} od 100 unutar 7 dana.",
        alive_long="Nakon {cp} oko {p} {band}, iz bondanja koja smo našli kasnije i brojimo ih od dana kad smo ih "
                   "našli.",
        alive_long2="Nakon {cp} oko {p} {band}.",
        alive_c7="Od onih kojima se nakon 7 dana još trguje ({n}), {parts}.",
        alive_c7p="nakon {cp} trguje se još s oko {a} od 100",
        alive_grey="Siva linija broji svako bondanje onako kako smo ga našli; previsoka je jer su mnoga mrtva nestala "
                   "prije nego što smo ih našli.",
        alive_fill="{cps}: puni se.", alive_cov="Dnevne svijeće pročitane za {x} od {y} tokena (skupljamo od {d}).",
        alive_eta="{cp}: prva vrijednost oko {d}.",
        k_live="brojano od trenutka kad smo svako bondanje prvi put vidjeli ({n})",
        k_dash="nakon 7 dana: bondanja koja smo našli kasnije, brojimo ih od dana kad smo ih našli",
        k_band="vjerojatni raspon", k_found="kako je nađeno (previsoko)",
        risk="praćeno", tip_cp="{cp}: {p} živo {band} · {n} još praćeno", tip_found="Kako je nađeno, {cp}: {p}",
        th_curve=("Skupina", "Dob", "Živo", "Raspon", "Još praćeno", "Dovoljno staro"),
        when_h="Kada umiru",
        when_desc="Od 100 bondanja, koliko ih umre u svakom razdoblju nakon bondanja.",
        when_r="Pola ih je mrtvo nakon {h}; oko {a} od 100 umre u prvom satu ({n}).",
        when_r0="Oko {a} od 100 umre u prvom satu ({n}).",
        when_tip="{w}: {p} svih bondanja umre u ovom razdoblju · {n} još praćeno na njegovu početku",
        when_tip0="{w}: puni se", when_sub="praćeno",
        th_when=("Razdoblje", "Umre u njemu", "Smrti koje smo vidjeli", "Još praćeno na početku"),
        rm_title="Minute od bondanja do ruga",
        rm_desc="Rugovi u prvih 6 sati, po minuti nakon bondanja u kojoj je došao pad.",
        rm_r="Pola rugova u prvih 6 sati dogodilo se unutar {m} minuta od bondanja ({n}).",
        rm_tip="{w} min: {k} rugova u prvih 6 sati", th_rm=("Minute nakon bondanja", "Rugovi u prvih 6 sati"),
        where_h="Na kojem market capu umiru",
        where_desc="Rugovi u prvih 6 sati po market capu neposredno prije pada i spore smrti po najvišem dosegnutom "
                   "market capu, kao udjeli svake skupine.",
        where_k_rug="rugovi u prvih 6 sati: market cap neposredno prije pada ({n})",
        where_k_slow="spore smrti: najviši dosegnuti market cap ({n})",
        where_k_few="{s}: dosad premalo",
        where_r_rug="Rugovi u prvih 6 sati najčešće kreću s {band}: {a} od 100 ({n}).",
        where_r_slow="Kod tokena koji su umrli polako najviši market cap najčešće je bio {band}: {a} od 100 ({n}).",
        where_tip_rug="{band} · rugovi u prvih 6 sati: {p} ({k} od {n})",
        where_tip_slow="{band} · spore smrti: {p} ({k} od {n})",
        th_where=("Market cap", "Rugovi u prvih 6 sati", "Spore smrti"),
        where_live="Bondanja koja smo vidjeli uživo",
        where_old="Stariji mjeseci, kako je nađeno (našli smo ih kasnije; u njima su većinom preživjeli)",
        cov_rug="Rugovi u prvih 6 sati: izmjereno za {x} od {y} bondanja koja smo vidjeli uživo (skupljamo od {d}).",
        rugs_h="Rug ili spora smrt",
        rugs_desc="Bondanja stara barem 7 dana: rug u prvih 6 sati, spora smrt do 7 dana ili živo nakon 7 dana, kao "
                  "udjeli svake skupine.",
        k_rug="rug u prvih 6 sati", k_slow="umro polako do 7 dana", k_alive="živ nakon 7 dana",
        rugs_r="Od bondanja koja smo vidjeli uživo, {about}{a} od 100 doživjelo je rug u prvih 6 sati ({n}).",
        rugs_r2="Od onih starih barem 7 dana ({n}): {a} od 100 rug u prvih 6 sati, {b} umrlo polako do 7 dana, {c} "
                "živo nakon 7 dana.",
        rugs_why="Broj živih nakon 7 dana malo se razlikuje među dijelovima ove stranice jer svaki počiva na svojoj "
                 "skupini: ova podjela na rug i sporu smrt uzima bondanja kojima je prvih 6 sati pročitano u minutama, "
                 "„Živ, ali ispod cijene pri bondanju?” izostavlja token koji je živ, ali nema cijenu točno u toj dobi, "
                 "a krivulja preživljavanja svako bondanje broji od trenutka kad smo ga prvi put vidjeli.",
        rugs_live="Viđeno uživo, staro barem 7 dana", rugs_month="Po mjesecu bondanja",
        rugs_old="Stariji mjeseci, kako je nađeno",
        rugs_tip="{g} · {k}: {p} ({c} od {n})",
        th_rugs=("Skupina", "n", "Rug u prvih 6 sati", "Umro polako do 7 dana", "Živ nakon 7 dana"),
        bl_h="Živ, ali ispod cijene pri bondanju?",
        bl_desc="Bondanja koja smo vidjeli od početka, nakon 1, 3 i 7 dana: trguje se na cijeni pri bondanju ili iznad "
                "nje, živ ispod nje, ili mrtav.",
        bl_ages=("1 dan", "3 dana", "7 dana"), bl_at=("1 dana", "3 dana", "7 dana"),   # "Nakon 1 dana"
        k_above="živ, na cijeni pri bondanju ili iznad", k_below="živ, ispod cijene pri bondanju", k_dead="mrtav",
        bl_r="Nakon {age} ({n}): {a} od 100 trguje se na cijeni pri bondanju ili iznad nje, {b} živi ispod nje, {c} "
             "mrtvo.",
        bl_note="Cijena pri bondanju ovdje je početna cijena prve satne svijeće tokena na CoinGecku, ista za svaki "
                "token, i broje se samo bondanja koja smo vidjeli od početka. Token čije svijeće prestanu prije neke "
                "dobi ne broji se u toj dobi.",
        th_below=("Dob", "n", "Na cijeni pri bondanju ili iznad", "Živ ispod nje", "Mrtav"),
        cr_h="Kreatori koji se vraćaju",
        cr_desc="Udio tokena kojima se još trguje do 7 dana, po broju ranijih bondanja koja smo pratili s istog "
                "novčanika kreatora.",
        cr_g={"first": "prvo bondanje s tog novčanika", "1to2": "1-2 ranija bondanja",
              "3plus": "3 ili više ranijih bondanja"},
        cr_base="sva bondanja koja smo vidjeli uživo",
        cr_r="Još se trguje nakon dana: {parts}; sva bondanja koja smo vidjeli uživo: {b} od 100 ({nb}).",
        cr_rp="{g}: oko {a} od 100 ({n})",
        cr_tile="{k} od {n} viđenih uživo s poznatim kreatorom",
        cr_gap="Tri skupine sadrže samo bondanja kojima u našim podacima znamo novčanik kreatora; „sva bondanja "
               "koja smo vidjeli uživo” broje i {k} bondanja bez njega, pa zbroj skupina nije jednak tom retku.",
        cr_multi="{w} novčanika lansiralo je 3 ili više bondanja koja smo pratili; zajedno su lansirali {p} bondanja "
                 "kojima znamo kreatora ({n}).",
        cr_dev="U {k} od {m} rugova u prvih 6 sati za koje smo spremili rane tradeove, novčanik kreatora tog tokena "
               "prodavao je u prvih 30 minuta.",
        cr_tip="{g} · {cp}: {p} živo ({n})",
        th_cr=("Skupina", "n", "Živo nakon 1 dana", "Živo nakon 7 dana"),
        th_top=("Novčanik", "Bondanja koja smo pratili", "Umrlo unutar dana", "Rugovi u prvih 6 sati",
                "Živo nakon 7 dana", "Prvo do zadnje", "Najnovije"),
        cr_src={"gt": "lansirao", "curve": "novčanik kreatora na pump.fun"},
        cr_exp="sva bondanja istih mjeseci: oko {y}", of="{a} od {b}", wallet_n="novčanik {i}",
        cr_top_h="Novčanici s najviše bondanja koja smo pratili",
        note_w="Adrese se prikazuju samo s činjenicama (brojevi i datumi). Novčanik u ovoj tablici nije optužba; "
               "provjeri u block exploreru.",
        note_ws="Adrese se prikazuju samo s činjenicama (brojevi i datumi). Novčanik u ovim tablicama nije optužba; "
                "provjeri u block exploreru.",
        how="Kako brojimo",
        cov_cr="Kreatori pročitani za {x} od {y} bondanja (skupljamo od {d}).",
        se_h="Novčanici koji su prodavali neposredno prije ruga",
        se_win="Iz svakog tradea prvih 30 minuta, spremljenih za {n} tokena bondanih od {a} do {b}.",
        se_cnt="{r} od njih doživjelo je rug u prvih 6 sati, s padom unutar tih 30 minuta.",
        se_wait="Skupljamo: novčanici se broje u noćnom prolazu kroz te tradeove. Tablica se pojavljuje ovdje nakon "
                "prvog prolaza.",
        f30_h="Prvih 30 minuta", f30_note="Bondanja istih dana, kako je nađeno.",
        f30_note_sec="Bondanja kako je nađeno.",
        mo_h="Koliko je svaki mjesec potpun",
        mo_desc="Po mjesecu bondanja, kako je nađeno: udio još živih u svakoj dobi, nađena bondanja dnevno i naša "
                "pokrivenost pump.fun migracija na Solani.",
        mo_r="Stariji mjeseci izgledaju zdravije jer smo njihova bondanja našli tjednima kasnije, kad su mnoga mrtva "
             "već nestala s popisa.",
        mo_cap="Polja: udio još živih u toj dobi, u postocima, kako je nađeno.",
        mo_tip="{m} · {cp}: {p} živo, kako je nađeno ({n})", mo_unripe="još nema dovoljno tokena te starosti",
        mo_day="dnevno", mo_cov="pokrivenost", mo_inc="taj smo mjesec našli manje od polovice pump.fun migracija",
        mo_cov_wait="Pokrivenost je crtica gdje pump.fun migracije tog mjeseca još nisu prebrojane na Solani.",
        th_mo=("Mjesec", "n", "Nađeno dnevno", "Pokrivenost"),
        lv_rug="Rug u prvih 6 sati", lv_prior="Ranija bondanja kreatora",
        lv_yes="da, u {m}. minuti", lv_yes0="da", lv_no="ne", lv_early="prerano", lv_first="prvo",
        m_h="Metoda i podaci",
        m_grad=("Bondanje", "Token koji je završio bonding krivulju svog launchpada i dobio vlastiti pool za "
                "trgovanje (pump.fun na PumpSwap, letsbonk na Raydium, bags na Meteoru), vrijedan u tom trenutku od "
                "20k $ do 500k $; jedan po tokenu."),
        m_dead=("Mrtav", "Od prvog trenutka kad je cijena ispod desetine cijene pri bondanju, ili, nakon prvog dana, "
                "kad se u danu trguje manje od 500 $, ili kad pool nestane. Sat ili dan bez tradeova broji se kao da "
                "nema volumena. Nakon prvog tjedna provjeravamo jednom dnevno, do 90 dana."),
        m_count=("Kako brojimo", "Svako bondanje broji se od trenutka kad smo ga prvi put vidjeli. Od {d} bondanja "
                 "vidimo unutar nekoliko minuta; starija smo našli danima ili tjednima kasnije i broje se tek od tog "
                 "dana. Token koji je već bio mrtav kad smo ga našli izostavlja se, pa ne može uljepšati brojke.{chk}"),
        m_count0=("Kako brojimo", "Svako bondanje broji se od trenutka kad smo ga prvi put vidjeli. Nova bondanja "
                  "vidimo unutar nekoliko minuta; starija smo našli danima ili tjednima kasnije i broje se tek od tog "
                  "dana. Token koji je već bio mrtav kad smo ga našli izostavlja se, pa ne može uljepšati brojke.{chk}"),
        m_check=" Pretpostavka je da bondanje kojim se još trguje ostaje na CoinGeckovu popisu; to provjeravamo tako "
                "da popis ponovno pročitamo tjedan dana kasnije.",
        m_check_end=" Za bondanja prije {e} pretpostavka je da bondanje kojim se još trguje ostaje na CoinGeckovu "
                    "popisu; do {e} smo to provjeravali tako da smo popis ponovno pročitali tjedan dana kasnije. Otad "
                    "nova bondanja dolaze iz zapisa same Solane.",
        m_capture=" Od naših bondanja kojima se nakon 7 dana još trgovalo, {x} ({k} od {n}) još je bilo na popisu "
                  "kad smo ga ponovno pročitali tjedan dana nakon bondanja; od onih već mrtvih, {y} ({k2} od {n2}).",
        m_capture_wait=" Ostaju li na popisu, još mjerimo: prva vrijednost stiže kad dovoljno naših bondanja bude "
                       "staro tjedan dana.",
        m_found=("Kako je nađeno", "Siva linija broji svako bondanje od njegova početka, i ona koja smo našli "
                 "tjednima kasnije. Previsoka je jer su u starijim mjesecima mnoga mrtva bondanja nestala s popisa "
                 "prije nego što smo ih našli; čitaj je kao „najviše”."),
        m_chain=" Za {n} dana od kolovoza do studenoga pročitali smo svaku pump.fun migraciju sa Solane i pratili "
                "svaku, pa ti dani nemaju rupu.",
        m_rug=("Rug", "U prvih 6 sati cijena je pala 80 % ili više unutar 5 minuta i nikad se nije vratila na "
               "polovicu razine prije pada."),
        m_below=("Cijena pri bondanju", "Živ iznad ili ispod cijene pri bondanju broji samo bondanja koja smo vidjeli "
                 "od početka; njihova cijena pri bondanju je početna cijena prve satne svijeće na CoinGecku, ista za "
                 "svaki token. Bondanja pronađena kasnije nisu u tome."),
        m_creator=("Kreator", "„Lansirao” je novčanik koji je kreirao token (CoinGeckovi on-chain podaci); „novčanik "
                   "kreatora na pump.fun” je novčanik koji prima naknade kreatora i može se promijeniti. Vidimo samo "
                   "lansiranja koja su bondala dok smo ih pratili, pa su ranija bondanja donja granica. Uz svaki "
                   "novčanik pokazujemo kako su prošla sva bondanja istih mjeseci."),
        m_sellers=("Prodavači", "Iz svakog tradea prvih 30 minuta, spremljenih za {n} tokena bondanih od {a} do {b}. "
                   "Novčanik se navodi samo ako je prodavao u 5 minuta prije pada u mnogim tokenima u kojima je "
                   "prodavao, znatno češće nego prodavači općenito."),
        m_cov=("Pokrivenost", "U {m}, u prebrojanim danima, našli smo {x} pump.fun {xn} dnevno; pump.fun je na "
                              "Solani imao {y} {yn} dnevno."),
        m_n=("Svaki broj pokazuje svoj n", "n je broj bondanja na kojem je broj izračunat. Crtica ili „puni se” znači "
             "da ih je još premalo dovoljno starih ili izmjerenih."),
        m_window="Razdoblje podataka", m_source="Izvor",
        d_json="Podaci kao JSON", d_csv="Tablica preživljavanja kao CSV", d_tsv="Popis uzorka (TSV)",
        d_src="Cijene i tržišne kapitalizacije iza JSON-a i CSV-a: CoinGecko on-chain API (GeckoTerminal).",
    ),
}

# ---------- the random sample (28.12.2026, longtail/vlastiti.py) ------------------------------------------------------
# Once the tracker counts every new graduation but follows the price of a random part (the block's "sample": the times,
# which part, how many), the sentences that said "every graduation" or "seen live" say what holds from then on. Without
# it every text is the one above. [kad] = the time ("since 15 Jan 2027", "from ... to ..." once it is over; [Kad] at the
# start of a sentence), [od] its first and [do] its last day, [dio] = the part in words, [N] and [n] = counted and
# followed in it, [a|b] = a while it goes on, b once every graduation is followed again.
UZ_NOTE = {
    "en": ("[Kad] we [count|counted] every new pump.fun graduation and [follow|followed] the price of a random sample, "
           "[dio]. The sample [is|was] chosen by the address, before anyone [knows|knew] how the token [will|would] do, so "
           "the ones that [fall|fell] at once are in it too. [From that date|For that time] the percentages are those of "
           "the sample.",
           " Since [do] we follow every new graduation again.",
           " New letsbonk and bags graduations are not added since {d}, and the comparison by the first 30 minutes of "
           "trading stays with the graduations before that date. A token that fell before our first look now counts from "
           "the price it opened at (before, it was left out), so the first hours can look a little worse than in older "
           "months.",
           " [Between {d} and [od]|Outside that time] the first 6 hours [were|are] not read minute by minute for every "
           "graduation on busy days, so the share of early rugs [of that time |]can come out a little too high."),
    "hr": ("[Kad] [brojimo|brojili smo] svako novo pump.fun bondanje, a cijenu [pratimo|pratili] na slučajnom uzorku, [dio]. "
           "Uzorak se [bira|birao] po adresi, prije nego što itko zna kako će token proći, pa su u njemu i oni koji "
           "[padnu|su pali] odmah. Postoci [od tog datuma|za to vrijeme] vrijede za uzorak.",
           " Od [do] opet pratimo svako novo bondanje.",
           " Nova letsbonk i bags bondanja ne dodaju se od {d}, a usporedba po prvih 30 minuta trgovanja ostaje na "
           "bondanjima prije tog datuma. Token koji je pao prije našeg prvog pogleda sada se broji od cijene na kojoj je "
           "otvoren (prije je bio izostavljen), pa prvi sati mogu izgledati malo lošije nego u starijim mjesecima.",
           " [Od {d} do [od]|Izvan tog vremena], kad je bondanja [bilo |]puno, prvih 6 sati [nije se čitalo|ne čita se] u "
           "minutama za svako, pa udio ranih rugova [iz tog vremena |]može ispasti malo previsok."),
}
# words that stand in many sentences: (as written above, with the sample). "Followed" is true of the time before it too
UZ_WORDS = {
    "en": (("raduations we tracked", "raduations we counted"), ("raduations we saw live", "raduations we followed live"),
           ("raduations we saw from the start", "raduations we followed from the start"), ("seen live", "followed live"),
           ("Seen live", "Followed live"), ("all graduations of the same months", "all followed graduations of the same months"),
           ("of all graduations die", "of all followed graduations die")),
    "hr": (("Bondanja koja smo pratili", "Izbrojena bondanja"), ("najviše bondanja koja smo pratili", "najviše izbrojenih bondanja"),
           ("koja smo pratili", "koja smo izbrojili"), ("koja smo vidjeli uživo", "koja smo pratili uživo"),
           ("koja smo vidjeli od početka", "koja smo pratili od početka"), ("viđeno uživo", "praćeno uživo"),
           ("Viđeno uživo", "Praćeno uživo"), ("viđenih uživo", "praćenih uživo"),
           ("sva bondanja istih mjeseci", "sva praćena bondanja istih mjeseci"), ("svih bondanja umre", "svih praćenih bondanja umre")),
}
# sentences of their own, by the keys of T and of T2; the ones named uz_ (and m_uz) exist only with the sample
UZ_T = {
    "en": dict(
        desc="How many Solana launchpad tokens are still alive 1 hour, 6 hours, 1 day, 3 days and 7 days after they "
             "graduate from the bonding curve, among those we follow.",       # whole: at most ui/public.DESC_MAX
        lead="Graduations from pump.fun, letsbonk and bags, followed from the minute they leave the bonding curve. Are they "
             "still alive after 1 hour, 6 hours, a day, 3 days and a week?",
        live_p="[The newest graduations of our random sample|Newest graduations] and their status now. Updated {t}."),
    "hr": dict(
        desc="Koliko Solana launchpad tokena je još živo 1 sat, 6 sati, 1 dan, 3 dana i 7 dana nakon što izađu s "
             "bonding krivulje, izmjereno na bondanjima koja pratimo.",
        lead="Bondanja s pump.funa, letsbonka i bagsa, praćena od minute kad token napusti bonding krivulju. Jesu li još "
             "živi nakon 1 sata, 6 sati, dana, 3 dana i tjedna?",
        live_p="Najnovija bondanja [iz našeg slučajnog uzorka |]i njihovo stanje sada. Osvježeno {t}."),
}
UZ_T2 = {
    "en": dict(
        lead="{n} pump.fun graduations followed since {a} (letsbonk and bags: only a few found so far): how long they "
             "live, how they die and who launches them again.",
        all="all followed graduations",
        alive_grey="The grey line counts every followed graduation as we found it; it is too high because many dead ones "
                   "were gone before we found them.",
        m_found=("As found", "The grey line counts every followed graduation from its start, also the ones we found weeks "
                 "later. It is too high, because in older months many dead graduations were gone from the list before "
                 "we found them; read it as 'at most'."),
        d_src="The prices and market caps behind the JSON and CSV: CoinGecko on-chain API (GeckoTerminal). The "
              "numbers are those of a random sample [kad], [dio].",
        uz_f="{f} followed", uz_new="Newest we follow",
        uz_ch="These are the shares of a random sample [kad], [dio].",
        uz_mo="These are the shares of a random sample [kad], [dio]; “found per day” and “coverage” still count every "
              "graduation. How many we followed is in the table.",
        m_uz=("Random sample", "Every new pump.fun graduation is counted from Solana's own record. The price [is|was] followed "
              "for a random sample of them [kad], [dio]. A hash of the address decides the moment we find the "
              "graduation, and that never changes, so the result cannot choose who is in. [So far [N] counted since "
              "that day|In that time [N] counted], [n] of them followed. A number over several months therefore leans on "
              "the months we followed in full. For a wallet we count all its graduations; how they ended we know only "
              "for the followed ones.")),
    "hr": dict(
        lead="{n} pump.fun bondanja praćenih od {a} (letsbonk i bags: dosad ih je nađeno samo nekoliko): koliko žive, "
             "kako umiru i tko ih ponovno lansira.",
        all="sva praćena bondanja",
        alive_grey="Siva linija broji svako praćeno bondanje onako kako smo ga našli; previsoka je jer su mnoga mrtva "
                   "nestala prije nego što smo ih našli.",
        m_found=("Kako je nađeno", "Siva linija broji svako praćeno bondanje od njegova početka, i ona koja smo našli "
                 "tjednima kasnije. Previsoka je jer su u starijim mjesecima mnoga mrtva bondanja nestala s popisa "
                 "prije nego što smo ih našli; čitaj je kao „najviše”."),
        d_src="Cijene i tržišne kapitalizacije iza JSON-a i CSV-a: CoinGecko on-chain API (GeckoTerminal). [Kad] brojke "
              "su izmjerene na slučajnom uzorku, [dio].",
        uz_f="praćeno: {f}", uz_new="Najnovije praćeno",
        uz_ch="[Kad] udjeli su izmjereni na slučajnom uzorku, [dio].",
        uz_mo="[Kad] udjeli su izmjereni na slučajnom uzorku, [dio]; „dnevno” i „pokrivenost” i dalje broje svako "
              "bondanje. Koliko smo ih pratili, piše u tablici.",
        m_uz=("Slučajni uzorak", "Svako novo pump.fun bondanje broji se iz zapisa same Solane. [Kad] cijenu [pratimo|smo "
              "pratili] na slučajnom uzorku, [dio]. O tome odlučuje izračun iz adrese u trenutku kad bondanje nađemo i to "
              "se više ne mijenja, pa ishod ne može birati tko je u uzorku. [Otad|U tom vremenu] je izbrojeno [N], a "
              "praćeno [n]. Broj za više mjeseci zato najviše govori o mjesecima u kojima smo pratili sva. Novčaniku "
              "brojimo sva bondanja, a kako su završila znamo samo za praćena.")),
}


def _uz(v, uz, lang):
    """A text (or a tuple, list or dict of texts) with the marks of the sample filled (see UZ_NOTE)."""
    if isinstance(v, dict):
        return {k: _uz(w, uz, lang) for k, w in v.items()}
    if isinstance(v, (tuple, list)):
        return type(v)(_uz(w, uz, lang) for w in v)
    if not isinstance(v, str) or "[" not in v:
        return v
    from longtail import lt2
    p = uz["periods"]
    kad, kraj = lt2.kada(p, lang, _date), p[-1].get("until_ts")
    for a, b in (("[kad]", kad), ("[Kad]", kad[0].upper() + kad[1:]), ("[od]", _date(p[0]["since_ts"], lang)),
                 ("[do]", _date(kraj, lang) if kraj else ""), ("[dio]", lt2.dio(p, lang, _date)),
                 ("[N]", _num(uz.get("counted") or 0, lang)), ("[n]", _num(uz.get("followed") or 0, lang))):
        v = v.replace(a, b)
    return re.sub(r"\[([^\[\]|]*)\|([^\[\]|]*)\]", r"\2" if kraj else r"\1", v)


def _tx(texts, x, lang):
    """T or T2 in one language, as the page of the block x says it."""
    uz = (x or {}).get("sample")
    if not uz:
        return texts[lang]

    def words(v):
        if isinstance(v, dict):
            return {k: words(w) for k, w in v.items()}
        if isinstance(v, (tuple, list)):
            return type(v)(words(w) for w in v)
        for a, b in UZ_WORDS[lang] if isinstance(v, str) else ():
            v = v.replace(a, b)
        return v
    return {**words(texts[lang]), **_uz((UZ_T if texts is T else UZ_T2)[lang], uz, lang)}


# 9.12. (LT2): the colours of every chart as CSS custom properties (no colour literal in any new SVG) and the rules of a
# figure. FIG_CSS is the same block on its own, sent with a compact figure to a page without this module's CSS
# (figure(), the Hackathon page). The site shell is light only and has no --card token, so it is defined here.
_FIG_RULES = """:root{--card:#fff;--lt-c1:#257de0;--lt-c2:#f47230;--lt-c3:#00b894;--lt-rug:#6a4ce2;--lt-slow:#f2a600;
--lt-alive:#008a17;--lt-o1:#84b9f3;--lt-o2:#257de0;--lt-o3:#0f4a96;--lt-q1:#cce3fd;--lt-q2:#9dc8f7;--lt-q3:#6aabf1;
--lt-q4:#338ced;--lt-q5:#2370cd;--lt-q6:#1757ac;--lt-q7:#0e3d7e;--lt-on:#ffffff}
.lt-fig{border:1px solid var(--line);border-radius:18px;background:var(--card);padding:14px 12px 10px;margin:0 0 10px}
.lt-fig svg{display:block;width:100%;height:auto}.lt-fig text{font:12px Inter,system-ui,sans-serif;fill:var(--mut)}
.lt-fig .gl{stroke:var(--line)}.lt-fig .ax{stroke:#c9cfdb}.lt-fig text.lb{fill:var(--fg);font-weight:600}
.lt-fig text tspan.tg{font-size:11px;font-weight:500;fill:var(--mut)}
.lt-fig svg.lt2 .gl{stroke-width:1;vector-effect:non-scaling-stroke}
.lt-fig svg.lt2 .ln{fill:none;stroke-width:2;stroke-linejoin:round;vector-effect:non-scaling-stroke}
.lt-fig svg.lt2 .rf{fill:none;stroke-width:1;stroke-dasharray:1 3;vector-effect:non-scaling-stroke}
.lt-fig svg.lt2 .mk{stroke-width:2;vector-effect:non-scaling-stroke}
.lt-fig svg.lt2 .em{fill:none;stroke-width:1;stroke-dasharray:4 3;vector-effect:non-scaling-stroke}
.lt-fig svg.lt2 text.on{fill:var(--lt-on);font-weight:600}.lt-fig svg.lt2 text.hd{font-weight:650}
.lt-leg{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13.5px;color:var(--fg);margin:6px 4px 2px}
.lt-leg i{display:inline-block;width:12px;height:12px;border-radius:3px;margin:0 6px -1px 0}
.lt-leg i.ln{width:20px;height:0;border-radius:0;border-top:2px solid;margin:0 6px 4px 0}
.lt-leg i.em{box-sizing:border-box;border:1px dashed}.lt-leg i.bd{opacity:.3}
.lt-ramp{align-items:center;gap:6px;color:var(--mut)}.lt-ramp .rp{display:inline-flex}
.lt-ramp .rp i{width:18px;margin:0;border-radius:0}
.lt-note{color:var(--mut);font-size:13.5px;margin:4px 0 0}.lt-fig .lt-note{margin:6px 4px 0}
.lt-read{color:var(--fg);font-size:15.5px;line-height:1.5;margin:8px 4px 2px}
.lt-det{margin:6px 0 0}.lt-det summary{cursor:pointer;color:var(--acc);font-size:14px}.lt-fig .lt-det{margin:8px 4px 2px}
.lt-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch;margin-top:6px}
@media(max-width:520px){.lt-fig{padding:10px 6px 8px}.lt-fig text{font-size:21px}
.lt-fig svg.lt2 text{font-size:24px}.lt-fig svg.lt2 .ph{display:none}
.lt-fig svg.lt2 text.s2{transform:translateY(24px)}.lt-read{font-size:15px}}
"""
FIG_CSS = "<style>\n" + _FIG_RULES + "</style>"

CSS = """<style>
""" + _FIG_RULES + """.lt-hl{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:4px 0 10px}
.lt-hl div{border:1px solid var(--line);border-radius:18px;padding:16px 16px 14px;background:#fff;min-width:0}
.lt-hl b{display:block;font-size:clamp(26px,4vw,36px);letter-spacing:-.03em;font-weight:800;line-height:1.05;
font-variant-numeric:tabular-nums}.lt-hl span{display:block;color:var(--fg);font-size:14.5px;margin-top:6px}
.lt-of{color:var(--mut);font-size:13.5px;margin:0 0 8px}.lt-of a{color:var(--acc)}
.lt-bars{display:grid;gap:14px;margin:6px 0 4px}
.lt-row{display:grid;grid-template-columns:150px 1fr;gap:4px 14px;align-items:center}
.lt-row>b{font-size:15px}.lt-row>b small{display:block;color:var(--mut);font-weight:500;font-size:12.5px}
.lt-br{display:grid;grid-template-columns:58px 1fr 56px;gap:8px;align-items:center;font-size:13px;color:var(--mut)}
.lt-br i{height:12px;background:var(--soft);border-radius:6px;overflow:hidden;display:block}
.lt-br em{display:block;height:100%;border-radius:4px;background:#257de0}.lt-br em.d7{background:#1b5fae}
.lt-br strong{text-align:right;color:var(--fg);font-variant-numeric:tabular-nums}
.lt-sn{display:grid;grid-template-columns:1fr 1fr;gap:12px}.lt-sn>div{border:1px solid var(--line);border-radius:18px;
padding:16px;background:#fff}.lt-sn h3{font-size:15.5px;margin:0 0 10px;line-height:1.35}
.lt-st{white-space:nowrap}.lt-st i{display:inline-block;width:8px;height:8px;border-radius:50%;margin:0 6px 1px 0}
.lt-st.a i{background:#16a34a}.lt-st.d i{background:#dc2626}.lt-dot{display:inline-block;width:8px;height:8px;
border-radius:2px;margin:0 6px 1px 0}
.lt-m{display:grid;grid-template-columns:1fr 1fr;gap:12px}.lt-m div{border:1px solid var(--line);border-radius:16px;
padding:14px 16px;background:var(--soft)}.lt-m b{display:block;margin-bottom:4px}.lt-m span{color:var(--mut);font-size:15px}
.lt-disc{font-weight:650;margin:18px 0 6px}.lt-cta{margin:16px 0 0}.lt-cta a{color:var(--acc);font-weight:620}
.lt-tag{display:inline-block;font-size:12px;color:var(--mut);border:1px solid var(--line);border-radius:999px;
padding:1px 8px;margin-left:6px;vertical-align:middle;font-weight:500}
table.lt td small{color:var(--mut);font-size:12px;margin-left:3px}
table.lt td.lt-nw{white-space:nowrap;overflow-wrap:normal}.lt-tag{white-space:nowrap}
table.lt td.lt-tok{overflow-wrap:break-word}.lt-lpm{display:none}.lt-lpc{white-space:nowrap}
.lt-tot b{font-size:clamp(22px,3.4vw,30px)}.lt-sm{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.lt-sm .lt-leg{grid-column:1/-1}
.lt-ck{margin:14px 0 2px;max-width:640px}.lt-ck label{display:block;font-weight:650;margin:0 0 6px}
.lt-ck span{display:flex;gap:8px}.lt-ck input{flex:1 1 auto;min-width:0;font-size:16px;padding:10px 12px;
border:1px solid var(--line);border-radius:12px;box-sizing:border-box;font-family:ui-monospace,Menlo,monospace}
.lt-ck button{flex:0 0 auto;font-size:16px;padding:10px 18px;border:0;border-radius:12px;background:var(--acc);
color:#fff;font-weight:650;cursor:pointer}
.lt-ckl{font-size:12.5px;margin-left:6px;color:var(--acc);white-space:nowrap}
.lt-t5 .lt-hl{grid-template-columns:repeat(5,1fr)}.lt-hl b i{font-style:normal;font-size:.5em;font-weight:600;
color:var(--mut);letter-spacing:0;margin-right:5px}.lt-hl b em{font-style:normal;font-size:.55em;font-weight:650;
color:var(--mut);letter-spacing:0}.lt-hl small{display:block;color:var(--mut);font-size:12.5px;line-height:1.35;
margin-top:4px}.lt-h3{font-size:16px;margin:16px 0 8px}
.lt-w{font-family:ui-monospace,Menlo,monospace;font-size:13.5px}
table.lt td small.lt-b{display:block;margin:2px 0 0;white-space:normal;min-width:150px}
.lt-ckw{font-size:12.5px;margin-left:6px;color:var(--acc);white-space:nowrap}
@media(max-width:860px){.lt-hl,.lt-t5 .lt-hl{grid-template-columns:1fr 1fr}.lt-sn,.lt-m,.lt-sm{grid-template-columns:1fr}}
@media(max-width:520px){.lt-row{grid-template-columns:1fr}.lt-hl div{padding:14px 12px}
table.lt td,table.lt th{padding:9px 8px;font-size:13.5px}
.lt-fig text tspan.tg{font-size:18px}.lt-sm text{font-size:12px}
table.lt td.lt-nw .lt-tag{display:table;margin:5px 0 0}table.lt .lt-lpc{display:none}
table.lt td small.lt-lpm{display:block;margin:3px 0 0;font-size:12.5px}.lt-lpm span{white-space:nowrap}
table.lt-live td,table.lt-live th{padding:9px 6px}}
</style>"""


# ---------- charts ----------------------------------------------------------------------------------------------------

def _xs(t, x0, x1, xmax=168.0):
    return x0 + (x1 - x0) * math.log1p(min(max(t, 0), xmax)) / math.log1p(xmax)


def _s_at(curve, t):
    s = 1.0
    for ct, cs in curve:
        if ct <= t:
            s = cs
        else:
            break
    return s


TAG_H = 22   # svg units under an end label for its "small sample" line (18 px text on a phone, 11 px on a desktop)


def curve_svg(groups, lang):
    """Kaplan-Meier step lines, one per launchpad, end labels + point tooltips at the checkpoints."""
    w, h, l, r, top, bot = 720, 360, 76, 172, 16, 40
    x = lambda t: _xs(t, l, w - r)  # noqa: E731
    y = lambda s: top + (h - top - bot) * (1 - s)  # noqa: E731
    p = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{esc(T[lang]["curve_h"])}">']
    for s in (0, .25, .5, .75, 1):
        p.append(f'<line class=gl x1={l} x2={w - r} y1="{y(s):.1f}" y2="{y(s):.1f}"/>'
                 f'<text x={l - 8} y="{y(s) + 4:.1f}" text-anchor=end>{_pct(s, lang, 0)}</text>')
    for cp, lab in zip(CPS, ("1 h", "6 h", "24 h", "3 d", "7 d")):
        p.append(f'<line class=gl x1="{x(cp):.1f}" x2="{x(cp):.1f}" y1={top} y2={h - bot} />'
                 f'<text x="{x(cp):.1f}" y={h - bot + 24} text-anchor=middle>{lab}</text>')
    p.append(f'<line class=ax x1={l} x2={w - r} y1={h - bot} y2={h - bot} />')
    ends = []
    for lp, g in groups:
        # 8.12. (audit liste-9): the line stops at the age of the group's oldest graduation (a launchpad followed for
        # three days has no seven-day line), a checkpoint gets its dot and the end label its number only once enough
        # tokens are old enough for it (_ripe); nothing is carried forward to an age nobody has reached
        end = min(168.0, g["span_h"]) if g.get("span_h") is not None else 168.0
        pts, last = [(0.0, 1.0)], 1.0
        for t, s in g["curve"]:
            if t > end:
                break
            pts += [(t, last), (t, s)]
            last = s
        pts.append((end, last))
        d = " ".join(f"{x(t):.1f},{y(s):.1f}" for t, s in pts)
        p.append(f'<polyline fill=none stroke="{COLOR[lp]}" stroke-width=2 stroke-linejoin=round points="{d}"/>')
        for cp in CPS:
            c = g["cp"][str(cp)]
            if not _ripe(c.get("old")):
                continue
            p.append(f'<circle cx="{x(cp):.1f}" cy="{y(c["survival"]):.1f}" r=4 fill="{COLOR[lp]}" stroke="#fff" '
                     f'stroke-width=2><title>{esc(lp)} · {cp} h: {_pct(c["survival"], lang)} '
                     f'(n={c["at_risk"]})</title></circle>')
        # 8.12. (HK-UZORAK, H18): the end label's number is the 7-day value the table shows (cp, _pct), read from the
        # same place, never from the drawn line; a launchpad with fewer than SMALL_N graduations says "small sample"
        # under its name, the same words as its table row
        c7 = g["cp"]["168"]
        val = c7["survival"] if _ripe(c7.get("old")) else None
        ends.append([y(last if val is None else val), lp, val, g["n"] < SMALL_N])
    ends.sort()
    gap = lambda e: 24 + (TAG_H if e[3] else 0)  # noqa: E731  a label with its "small sample" line is taller
    for i in range(1, len(ends)):   # end labels never overlap
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + gap(ends[i - 1]))
    if ends:
        ends[-1][0] = min(ends[-1][0], h - bot - (TAG_H if ends[-1][3] else 0))
        for i in range(len(ends) - 2, -1, -1):   # pushed past the axis: move the stack up again
            ends[i][0] = min(ends[i][0], ends[i + 1][0] - gap(ends[i]))
    for yy, lp, val, small in ends:
        tag = f'<tspan class=tg x={w - r + 8} dy="1.2em">{esc(T[lang]["small"])}</tspan>' if small else ""
        p.append(f'<text class=lb x={w - r + 8} y="{yy + 6:.1f}">{esc(lp)}'
                 f'{" " + _pct(val, lang) if val is not None else ""}{tag}</text>')
    p.append("</svg>")
    leg = "".join(f'<span><i style="background:{COLOR[lp]}"></i>{esc(lp)} (n={_num(g["n"], lang)})</span>'
                  for lp, g in groups)
    return f'<div class=lt-fig>{"".join(p)}<div class=lt-leg>{leg}</div></div>'


def _bar(label, v, ok, lang, cls=""):
    """One survival bar; a dash and an empty track while too few tokens of the group are old enough for that age."""
    if not ok:
        return f'<div class=lt-br>{label}<i></i><strong>–</strong></div>'
    return (f'<div class=lt-br>{label}<i><em{cls} style="width:{v * 100:.1f}%"></em></i>'
            f'<strong>{_pct(v, lang)}</strong></div>')


def _bar_pair(g, lang):
    a, b = g["cp"]["24"], g["cp"]["168"]
    return (_bar("24 h", a["survival"], _ripe(a.get("old")), lang)
            + _bar("7 d", b["survival"], _ripe(b.get("old")), lang, " class=d7"))


def calls_svg(days, lang, targets=None):
    """Stacked daily bars of API calls per job (last 30 days), and the day's spending target as a dashed line."""
    days = days[-30:]
    if not days:
        return ""
    targets = targets or {}
    w, h, l, r, top, bot = 720, 280, 64, 10, 14, 38
    mx = max(max(sum(d.values()) for _day, d in days), max((targets.get(day, 0) for day, _d in days), default=0)) or 1
    step = 10 ** max(0, int(math.log10(mx)))
    nice = next(m * step for m in (1, 2, 2.5, 5, 10) if m * step >= mx)
    bw = (w - l - r) / len(days)
    y = lambda v: top + (h - top - bot) * (1 - v / nice)  # noqa: E731
    p = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="API calls per day">']
    for k in range(5):
        v = nice * k / 4
        p.append(f'<line class=gl x1={l} x2={w - r} y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                 f'<text x={l - 8} y="{y(v) + 4:.1f}" text-anchor=end>{_short(v)}</text>')
    for i, (day, d) in enumerate(days):
        x0, base = l + i * bw + 1, 0
        for job in JOB_COLOR:
            n = d.get(job, 0)
            if not n:
                continue
            y1, y0 = y(base + n), y(base)
            p.append(f'<rect x="{x0:.1f}" y="{y1:.1f}" width="{max(bw - 2, 1):.1f}" height="{max(y0 - y1 - 1, 0.5):.1f}" '
                     f'fill="{JOB_COLOR[job]}"><title>{day} · {esc(job_name(job))}: {_num(n, lang)}</title></rect>')
            base += n
        if i % max(1, (len(days) + 5) // 6) == 0:
            p.append(f'<text x="{x0 + bw / 2:.1f}" y={h - bot + 24} text-anchor=middle>{day[8:]}.{day[5:7]}.</text>')
    tp = [(l + i * bw, l + (i + 1) * bw, targets[day], day) for i, (day, _d) in enumerate(days) if targets.get(day)]
    for x0, x1, v, day in tp:   # the target of each day, as a step over its bar
        p.append(f'<line x1="{x0:.1f}" x2="{x1:.1f}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#0b1220" stroke-width=2 '
                 f'stroke-dasharray="5 3"><title>{day} · target: {_num(v, lang)}</title></line>')
    p.append(f'<line class=ax x1={l} x2={w - r} y1={h - bot} y2={h - bot} /></svg>')
    return "".join(p)


def months_svg(months, key, title, lang):
    """One small multiple: survival (s24 or s168) per graduation month, one line per launchpad, a gap where a month has
    fewer than MIN_GROUP graduations of that launchpad, or too few that are old enough for that age yet (_ripe)."""
    old = "old" + key[1:]
    ms = list(months)
    if not ms:
        return ""
    w, h, l, r, top, bot = 360, 220, 44, 12, 26, 34
    step = (w - l - r) / max(1, len(ms) - 1)
    x = lambda i: l + (step * i if len(ms) > 1 else (w - l - r) / 2)  # noqa: E731
    y = lambda v: top + (h - top - bot) * (1 - v)  # noqa: E731
    p = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{esc(title)}"><text class=lb x={l} y=16>{esc(title)}</text>']
    for v in (0, .25, .5, .75, 1):
        p.append(f'<line class=gl x1={l} x2={w - r} y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                 f'<text x={l - 6} y="{y(v) + 4:.1f}" text-anchor=end>{_pct(v, lang, 0)}</text>')
    every = max(1, (len(ms) + 5) // 6)
    for i, m in enumerate(ms):
        if i % every == 0 or i == len(ms) - 1:
            lab = f"{m[5:7]}/{m[2:4]}"
            p.append(f'<text x="{x(i):.1f}" y={h - bot + 18} text-anchor=middle>{lab}</text>')
    p.append(f'<line class=ax x1={l} x2={w - r} y1={h - bot} y2={h - bot} />')
    for lp in LAUNCHPADS:
        seg, segs = [], []
        for i, m in enumerate(ms):
            g = (months[m] or {}).get(lp)
            if g and g["n"] >= MIN_GROUP and _ripe(g.get(old)):
                seg.append((i, g))
            elif seg:
                segs.append(seg)
                seg = []
        if seg:
            segs.append(seg)
        for sg in segs:
            if len(sg) > 1:
                pts = " ".join(f"{x(i):.1f},{y(g[key]):.1f}" for i, g in sg)
                p.append(f'<polyline fill=none stroke="{COLOR[lp]}" stroke-width=2 points="{pts}"/>')
            for i, g in sg:
                p.append(f'<circle cx="{x(i):.1f}" cy="{y(g[key]):.1f}" r=3.5 fill="{COLOR[lp]}" stroke="#fff" '
                         f'stroke-width=1.5><title>{esc(lp)} · {ms[i]}: {_pct(g[key], lang)} (n={_num(g["n"], lang)})'
                         f'</title></circle>')
    p.append("</svg>")
    return "".join(p)


def _month_year(ts, lang):
    """The month and year in UTC, "Sep 2025" (EN, a no-break space inside, so a tile breaks only between the two
    months) or "9/2025" (HR)."""
    t = time.gmtime(ts)
    if lang == "en":   # no locale: the month names are fixed, like _since
        mon = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")[t.tm_mon - 1]
        return f"{mon}\u00a0{t.tm_year}"
    return f"{t.tm_mon}/{t.tm_year}"


def totals_html(d, lang):
    t, tot = T[lang], d.get("totals") or {}
    if not tot.get("n"):
        return ""
    # 8.12. (HK-UZORAK, H18): four tiles for a trader (the data window instead of the API call count), so the row
    # keeps the headline row's grid (2 x 2 on a phone, 4 across on a desktop); the call count is one link away
    a, b = (_month_year(tot[k], lang) if tot.get(k) else None for k in ("first_ts", "last_ts"))
    win = "–" if not (a and b) else (a if a == b else f"{a} – {b}")   # one month is named once
    vals = (_num(tot["n"], lang), _num(tot.get("launchpads") or 0, lang), _num(tot.get("months") or 0, lang), win)
    tiles = "".join(f"<div><b>{esc(v)}</b><span>{esc(k)}</span></div>" for v, k in zip(vals, t["tot"]))
    sub = t["tot_of"].format(a=_date(tot["first_ts"], lang), b=_date(tot["last_ts"], lang),
                             m=_num(tot.get("minute") or 0, lang), s=_num(tot.get("snipers") or 0, lang))
    return (f"<div class='lt-hl lt-tot'>{tiles}</div><p class=lt-of>{esc(sub)} · "
            f"<a href={API['en']}>{esc(t['api_link'])} →</a></p>")


def months_html(d, lang):
    t, months = T[lang], d.get("months") or {}
    shown = {m: by for m, by in months.items() if any((g or {}).get("n", 0) >= MIN_GROUP for g in by.values())}
    if not shown:
        return ""
    figs = (months_svg(shown, "s24", t["mo_24"], lang) + months_svg(shown, "s168", t["mo_7"], lang))
    lps = [lp for lp in LAUNCHPADS if any(lp in by for by in shown.values())]
    leg = "".join(f'<span><i style="background:{COLOR[lp]}"></i>{esc(lp)}</span>' for lp in lps)
    trs = []
    for m in reversed(list(shown)):
        cells = []
        for lp in lps:
            g = shown[m].get(lp)
            if not g:
                cells.append("<td class=n>–</td>")
            elif g["n"] < MIN_GROUP:
                cells.append(f"<td class=n><small>n={_num(g['n'], lang)}</small></td>")
            else:
                a = _pct(g["s24"], lang) if _ripe(g.get("old24")) else "–"
                b = _pct(g["s168"], lang) if _ripe(g.get("old168")) else "–"
                cells.append(f"<td class=n>{a} / {b}<small>{_num(g['n'], lang)}</small></td>")
        trs.append(f"<tr><td>{m}</td>{''.join(cells)}</tr>")
    ths = "".join(f"<th class=n><span class=lt-dot style='background:{COLOR[lp]}'></span>{esc(lp)}</th>" for lp in lps)
    # 8.12. (H16b): above the charts and the table, so no month is compared with another as if both were complete
    part = f"<p class=lt-note style='margin-bottom:10px'><b>{esc(t['mo_part'])}</b></p>" if PARTIAL_MONTHS else ""
    return (f"<h2 id=months class=s>{t['mo_h']}</h2><p class=lt-note style='margin-bottom:10px'>"
            f"{esc(t['mo_p'])}</p>{part}"
            f"<div class='lt-fig lt-sm'>{figs}<div class=lt-leg>{leg}</div></div>"
            f"<details class=lt-det><summary>{t['mo_m']} × {t['lp']}: {t['mo_cell']}</summary><div class=tw>"
            f"<table class=lt><tr><th>{t['mo_m']}</th>{ths}</tr>{''.join(trs)}</table></div></details>")


def _f30_row(label, g, lang):
    """One group of the first 30 minutes: 24 h and 7 d bars (a dash while too few are old enough), or "too few"."""
    t = T[lang]
    if g["n"] >= MIN_GROUP:
        inner = (_bar("24 h", g["s24"], _ripe(g.get("old24")), lang)
                 + _bar("7 d", g["s168"], _ripe(g.get("old168")), lang, " class=d7"))
    else:
        inner = f"<span class=lt-note>{t['too_few'].format(n=g['n'])}</span>"
    return (f"<div class=lt-row><b>{esc(label)}<small>{t['fdv_n'].format(n=_num(g['n'], lang))}"
            f"{' · ' + t['half'].lower() + ' ' + _hours(g['half_dead_h'], lang) if g['half_dead_h'] and g['n'] >= MIN_GROUP else ''}"
            f"</small></b><div>{inner}</div></div>")


def _first30_body(d, lang):
    """The first 30 minutes without the section heading: the days it covers with the row of all graduations of those
    days, then the two boxes of groups. "" while no group has enough tokens."""
    t, f = T[lang], d.get("first30") or {}
    boxes = []
    for key in SPLITS:
        rows = []
        for lab, _lo, _hi in SPLITS[key][1]:
            g = f.get(f"{key}_{lab}")
            if g:
                rows.append(_f30_row(t["f30_g"][lab], g, lang))
        if any((f.get(f"{key}_{lab}") or {}).get("n", 0) >= MIN_GROUP for lab, _a, _b in SPLITS[key][1]):
            title = t["sn_top5" if key == "top5" else "sn_sold"]
            boxes.append(f"<div><h3>{esc(title)}</h3><div class=lt-bars>{''.join(rows)}</div></div>")
    if not boxes:
        return ""
    pre = ""
    # 8.12. (H16a): the days the section covers, and every graduation of those days as the row to compare with;
    # a copy computed before this version has neither and shows the section as before
    win, cmp_ = d.get("first30_win"), d.get("first30_all")
    if win and cmp_:
        cov = d.get("first30_cover") or {}
        a, b = _date(win[0], lang), _date(win[1], lang)
        if cov.get("n_chain"):   # 10.12. (Helius plan): older months read from Solana, compared with the section
            say = t["f30_mix"].format(n=_f30_count(cov, lang), a=a, b=b, c=_num(cov["n_chain"], lang))
        elif cov.get("n"):
            say = t["f30_win"].format(a=a, b=b, n=_f30_count(cov, lang))
        else:   # a copy computed before 10.12. has no count
            say = t["f30_win"].replace(" ({n})", "").format(a=a, b=b)
        label = t["f30_all_sec"] if d.get("first30_all_kind") == "section" else t["f30_all"]
        pre = (f"<p class=lt-note style='margin-bottom:10px'>{esc(say)}</p>"
               f"<div class='lt-fig lt-bars'>{_f30_row(label, cmp_, lang)}</div>")
    return pre + f"<div class=lt-sn>{''.join(boxes)}</div>"


def _f30_count(cov, lang):
    """"1,234 graduations in 3 months" / "1.234 bondanja u 3 mjeseca" (10.12.)."""
    n, m = int(cov.get("n") or 0), int(cov.get("months") or 0)
    f = T[lang]["f30_cnt"]
    if lang == "hr":
        return f[0].format(g=f"{_num(n, lang)} {_hr_form(n, *f[1])}", m=f"{_num(m, lang)} {_hr_form(m, *f[2])}")
    return f[0].format(g=f"{_num(n, lang)} {f[1] if n == 1 else f[2]}", m=f"{_num(m, lang)} {f[3] if m == 1 else f[4]}")


def first30_html(d, lang, sid="snipers", note="", title=None):
    """The "First 30 minutes" section. `sid` is the anchor of its heading, `title` its heading when it is not the
    old page's, and `note` a line under the boxes (9.12., LT2: the new page calls it with "first30", its own title
    and "graduations of the same days, as found")."""
    t = T[lang]
    head = (f"<h2 id={sid} class=s>{esc(title or t['f30_h'])}</h2><p class=lt-note style='margin-bottom:10px'>"
            f"{esc(t['f30_p'])}</p>")
    body = _first30_body(d, lang)
    if body:
        return head + body + (f"<p class=lt-note>{esc(note)}</p>" if note else "")
    return head + f"<p class=lt-note>{esc(t['sn_none'].format(n=_num(d.get('n_snipers', 0), lang)))}</p>"


def _short(v):
    return f"{v / 1000:g}k" if v >= 1000 else f"{v:g}"


# ---------- Graduation Survival 2 (LT2, 9.12.2026): figures -----------------------------------------------------------
# Each _fig_* builds one <figure> (chart, legend, a reading made from the numbers, the table twin) from the contract
# block x = summary()["lt2"], and returns "" when the block has nothing to draw yet: the page then shows the section's
# "being filled" line instead, never an empty frame. `compact` (the Hackathon page, through figure()): no table, no
# at-risk row, no month block, no "as found" rows and never an address.

def _x(d):
    blk = d.get("lt2") if isinstance(d, dict) else None
    return blk if isinstance(blk, dict) else None


def _nn(n, lang):
    """"n = 1,234" (EN) / "n = 1.234" (HR): the number of graduations a figure was counted on."""
    return "" if n is None else f"n = {_num(n, lang)}"


def _of100(v, lang):
    """A share as "N of 100" (the owner's terms)."""
    k = int(round(v * 100))
    if k == 0 and v > 0:
        return "less than 1" if lang == "en" else "manje od 1"
    return str(k)


def _of100_parts(vals, lang):
    """Counts as "N of 100" each that add up to 100 (largest remainder: the rounding never says 101 of 100); a part
    above 0 that would read 0 says "less than 1"."""
    tot = sum(vals)
    if not tot:
        return ["0" for _ in vals]
    raw = [v * 100 / tot for v in vals]
    k = [int(math.floor(x)) for x in raw]
    for i in sorted(range(len(vals)), key=lambda i: -(raw[i] - k[i]))[:100 - sum(k)]:
        k[i] += 1
    return [_of100(0.001, lang) if k[i] == 0 and vals[i] > 0 else str(k[i]) for i in range(len(vals))]


def _band(lo, hi, lang):
    """"(1.7-3.3%)" / "(1,7-3,3 %)": the range next to a number after 7 days; "" when there is none."""
    if lo is None or hi is None:
        return ""
    f = lambda v: f"{v * 100:.1f}" if 0 < v * 100 < 10 else f"{v * 100:.0f}"  # noqa: E731
    s = f"{f(lo)}-{f(hi)}"
    return f"({s}%)" if lang == "en" else f"({s.replace('.', ',')} %)"


def _dec(v, lang, d=1):
    s = f"{v:.{d}f}"
    return s if lang == "en" else s.replace(".", ",")


def _tidy(s):
    """One line of prose: single spaces, no space before a punctuation mark, and one full stop where a Croatian date
    (which ends with its own) closes a sentence."""
    return re.sub(r"\.\.(?!\.)", ".", re.sub(r"\s+([,.;:])", r"\1", " ".join(s.split())))


def _cpd(g, cp):
    c = ((g or {}).get("cp") or {}).get(str(cp))
    return c if isinstance(c, dict) else {}


def _ok(c):
    return bool(c.get("ripe")) and c.get("s") is not None


def _pts(raw):
    return [(float(p[0]), float(p[1])) for p in (raw or []) if isinstance(p, (list, tuple)) and len(p) == 2
            and p[0] is not None and p[1] is not None]


def _lt2_since(x, key, lang):
    """The day the collection behind a finding started: the table's first read, else the day LT2 went live."""
    try:
        ts = (((x or {}).get("coverage") or {}).get(key) or {}).get("since_ts") if key else None
    except AttributeError:
        ts = None
    if not isinstance(ts, (int, float)) or not ts:
        ts = calendar.timegm(time.strptime(LT2_SINCE, "%Y-%m-%d"))
    return _date(ts, lang)


def _mlabel(key):
    return f"{key[5:7]}/{key[:4]}"


def _curve_fill(x, g, lang):
    """The "being filled" line of the long checkpoints: which are not there yet, how far the day candles are, and
    the computed day of the first value (never hand-written)."""
    t, cur = T2[lang], x.get("curve") or {}
    wait = [cp for cp in LONG_CPS if not _ok(_cpd(g, cp))]
    if not wait:
        return ""
    s = t["alive_fill"].format(cps=_and([t["cp_word"][cp] for cp in wait], lang))
    lg = (x.get("coverage") or {}).get("long") or {}
    if lg.get("due"):
        s += " " + t["alive_cov"].format(x=_num(lg.get("done") or 0, lang), y=_num(lg["due"], lang),
                                         d=_lt2_since(x, "long", lang))
    else:
        s += " " + t["wait_s"].format(d=_lt2_since(x, "long", lang))
    eta = cur.get("eta_ts") or {}
    for cp in wait:
        if eta.get(str(cp)):
            s += " " + t["alive_eta"].format(cp=t["cp_word"][cp], d=_date(eta[str(cp)], lang))
    return _tidy(s)


def _fig_curve(x, lang, compact=False):
    from ui import ltsvg as S
    t, cur = _tx(T2, x, lang), x.get("curve") or {}
    groups = cur.get("groups") or {}
    g = groups.get("all") or {}
    pts = _pts(g.get("pts"))
    ripe = [cp for cp in CPS2 if _ok(_cpd(g, cp))]
    if len(pts) < 2 or not ripe:
        return ""
    word, end, older = t["cp_word"], float(max(ripe)), float(cur.get("older_from_h") or 168)
    marks = []
    for cp in ripe:
        c = _cpd(g, cp)
        marks.append((cp, c["s"], _tidy(t["tip_cp"].format(cp=word[cp], p=_pct(c["s"], lang), n=_nn(c.get("n_risk"), lang),
                                                          band=_band(c.get("lo"), c.get("hi"), lang) if cp > older else ""))))
    bp = [(cp, c["lo"], c["hi"]) for cp in ripe if cp >= older for c in (_cpd(g, cp),)
          if c.get("lo") is not None and c.get("hi") is not None]
    band = {"color": S.C1, "pts": bp} if end > older and len(bp) >= 2 else None
    af = cur.get("as_found") or {}
    afp = [p for p in _pts(af.get("pts")) if p[0] <= end]
    refs = []
    if len(afp) >= 2:
        if afp[-1][0] < end:
            afp.append((end, afp[-1][1]))
        refs.append({"pts": afp, "tip": t["k_found"], "step": True})
    # an unripe checkpoint shows a dash, not "0 at risk" (review UX-F11: it read as "none survive to 60 days")
    risk = None if compact else (t["risk"], [(cp, _num(_cpd(g, cp)["n_risk"], lang) if _ok(_cpd(g, cp)) else "–")
                                             for cp in CPS2 if _cpd(g, cp).get("n_risk") is not None])
    keys = [(S.C1, "line", t["all"])] + ([(S.MUT, "dot", t["k_found"])] if refs else [])
    # the last three ticks sit close together on the stretched axis: their labels end at the tick (30 d, 60 d) or
    # are centred in the right margin (90 d), and 60 d is one of the labels a phone leaves out
    xt = [(1, "1 h", False), (6, "6 h", True), (24, "24 h", False), (72, "3 d", True), (168, "7 d", False),
          (720, "30 d", False, "end"), (1440, "60 d", True, "end"), (2160, "90 d", False, "middle")]
    svg = S.line_chart([{"color": S.C1, "pts": pts, "end": end, "marks": marks}], xt, 2160.0, h=300,
                       yfmt=lambda v: _pct(v, lang, 0), dash_after=older, band=band, refs=refs, risk=risk, keys=keys,
                       left=86, right=46)
    leg = [(S.C1, "line", t["k_live"].format(n=_nn(g.get("n_entered") or g.get("n"), lang)))]
    if end > older:
        leg.append((S.C1, "dash", t["k_dash"]))
    if band:
        leg.append((S.C1, "band", t["k_band"]))
    if refs:
        leg.append((S.MUT, "dot", t["k_found"]))
    c24, c7, rd = _cpd(g, 24), _cpd(g, 168), []
    if _ok(c24) and _ok(c7):
        rd.append(t["alive_r1"].format(a=_of100(c24["s"], lang), n1=_nn(c24.get("old"), lang),
                                       b=_of100(c7["s"], lang), n7=_nn(c7.get("old"), lang)))
        rd.append(t["alive_dead"].format(x=_of100(1 - c24["s"], lang), y=_of100(1 - c7["s"], lang)))
    elif _ok(c24):
        rd.append(t["alive_r1a"].format(a=_of100(c24["s"], lang), n1=_nn(c24.get("old"), lang)))
    first = True
    for cp in LONG_CPS:
        c = _cpd(g, cp)
        if _ok(c):
            rd.append(t["alive_long" if first else "alive_long2"].format(
                cp=word[cp], p=_pct(c["s"], lang), band=_band(c.get("lo"), c.get("hi"), lang)))
            first = False
    c7b = cur.get("cond7") or {}
    if not compact and c7b.get("n"):
        parts = [t["alive_c7p"].format(a=_of100(v, lang), cp=word[cp]) for cp in LONG_CPS
                 for v in ((c7b.get("cp") or {}).get(str(cp)),) if v is not None and (c7b.get("ripe") or {}).get(str(cp))]
        if parts:
            rd.append(t["alive_c7"].format(n=_nn(c7b["n"], lang), parts=_and(parts, lang)))
    notes = [esc(t["alive_grey"])] if refs else []
    fill = "" if compact else _curve_fill(x, g, lang)
    if fill:
        notes.append(esc(fill))
    table = ""
    if not compact:
        rows = []
        for key in ("all",) + LAUNCHPADS:
            gg = groups.get(key)
            if not isinstance(gg, dict):
                continue
            name = esc(t["all"] if key == "all" else key)
            if not any(_ok(_cpd(gg, cp)) for cp in CPS2):   # letsbonk and bags: a gap in our discovery (M7)
                rows.append([name, "–", esc(t["few_far"].format(n=_nn(gg.get("n") or 0, lang))), "–", "–", "–"])
                continue
            for cp in CPS2:
                c = _cpd(gg, cp)
                if not c:
                    continue
                ok = _ok(c)
                rng = _band(c.get("lo"), c.get("hi"), lang).strip("()") if ok else ""
                rows.append([name, CP_LAB[cp], _pct(c["s"], lang) if ok else "–", rng or "–",
                             _num(c["n_risk"], lang) if ok and c.get("n_risk") is not None else "–",
                             _num(c["old"], lang) if c.get("old") is not None else "–"])
        table = S.table_html(t["th_curve"], rows, num=(2, 3, 4, 5))
    return S.figure_html("alive", t["alive_h"], t["alive_desc"], svg, _tidy(" ".join(rd)), table, S.legend(leg),
                         "<br>".join(notes), summary=t["table"])


def _fig_deaths(x, lang, compact=False):
    from ui import ltsvg as S
    t, de = _tx(T2, x, lang), x.get("deaths") or {}
    bins, share = list(de.get("bins") or []), list(de.get("share") or [])
    if not bins or len(share) != len(bins) or all(s is None for s in share):
        return ""
    at = lambda a, i: a[i] if i < len(a) else None  # noqa: E731
    nr, dd = list(de.get("n_risk") or []), list(de.get("deaths") or [])
    vb, rows = [], []
    for i, b in enumerate(bins):
        lab, s, n = DEATH_LAB.get(b, str(b)), share[i], at(nr, i)
        tip = (t["when_tip"].format(w=lab, p=_pct(s, lang), n=_nn(n, lang)) if s is not None
               else t["when_tip0"].format(w=lab))
        vb.append({"label": lab, "value": s, "text": _pct(s, lang) if s is not None else "–", "tip": tip,
                   "sub": _num(n, lang) if n is not None else ""})
        rows.append([esc(lab), _pct(s, lang) if s is not None else esc(t["filling"]),
                     _num(at(dd, i), lang) if at(dd, i) is not None else "–", _num(n, lang) if n is not None else "–"])
    ymax = min(1.0, S.nice(max(v for v in share if v is not None)))
    svg = S.vbars(vb, S.C1, h=250, ymax=ymax, yfmt=lambda v: _pct(v, lang, 0),
                  sub_label=None if compact else t["when_sub"], left=86, stagger=True)
    leg = S.legend([(S.MUT, "empty", t["filling"])]) if any(s is None for s in share) else ""
    rd, half = "", (x.get("curve") or {}).get("half_dead_h")
    if share[0] is not None:
        rd = (t["when_r"].format(h=_hours(half, lang), a=_of100(share[0], lang), n=_nn(at(nr, 0), lang)) if half
              else t["when_r0"].format(a=_of100(share[0], lang), n=_nn(at(nr, 0), lang)))
    out = S.figure_html("when", t["when_h"], t["when_desc"], svg, _tidy(rd),
                        "" if compact else S.table_html(t["th_when"], rows, num=(1, 2, 3)), leg, "", summary=t["table"])
    rm = de.get("rug_minutes") or {}
    rb, rn = list(rm.get("bins") or []), list(rm.get("n") or [])
    if not compact and rb and len(rn) == len(rb) and (rm.get("total") or 0) >= MIN_GROUP:
        vb2 = [{"label": RUGMIN_LAB.get(b, str(b)), "value": rn[i] or 0, "text": _num(rn[i] or 0, lang),
                "tip": t["rm_tip"].format(w=RUGMIN_LAB.get(b, str(b)), k=_num(rn[i] or 0, lang))} for i, b in enumerate(rb)]
        svg2 = S.vbars(vb2, S.RUG, h=236, ymax=max(4.0, S.nice(max(n or 0 for n in rn))), yfmt=lambda v: _num(v, lang),
                       left=86, stagger=True)
        rd2 = (t["rm_r"].format(m=_num(rm["median_min"], lang), n=_nn(rm["total"], lang))
               if rm.get("median_min") is not None else "")
        tb2 = S.table_html(t["th_rm"], [[esc(RUGMIN_LAB.get(b, str(b))), _num(rn[i] or 0, lang)] for i, b in enumerate(rb)],
                           num=(1,))
        out += (f"<h3 class=lt-h3>{esc(t['rm_title'])}</h3>"
                + S.figure_html("rugmin", t["rm_title"], t["rm_desc"], svg2, rd2, tb2, "", "", summary=t["table"]))
    return out


def _fig_where(x, lang, compact=False):
    from ui import ltsvg as S
    t, wh = _tx(T2, x, lang), x.get("where") or {}
    bands = list(wh.get("bands") or [])
    rug, slow = list(wh.get("rug") or []), list(wh.get("slow") or [])
    n_rug, n_slow = wh.get("n_rug") or 0, wh.get("n_slow") or 0
    ok_r = n_rug >= MIN_GROUP and len(rug) == len(bands)
    ok_s = n_slow >= MIN_GROUP and len(slow) == len(bands)
    if not bands or not (ok_r or ok_s):
        return ""
    lab = [BAND_LAB.get(b, str(b)) for b in bands]
    use = [(k, a, n, c) for k, a, n, c, ok in (("rug", rug, n_rug, S.RUG, ok_r), ("slow", slow, n_slow, S.SLOW, ok_s)) if ok]
    rows = []
    for i in range(len(bands)):
        vals = [(a[i] or 0) / n for _k, a, n, _c in use]
        rows.append({"label": lab[i], "values": vals, "texts": [_pct(v, lang) for v in vals],
                     "tips": [t[f"where_tip_{k}"].format(band=lab[i], p=_pct((a[i] or 0) / n, lang),
                                                         k=_num(a[i] or 0, lang), n=_num(n, lang)) for k, a, n, _c in use]})
    svg = S.hbars(rows, [{"color": c} for _k, _a, _n, c in use], label_w=150, right=30)
    leg, rd = [], []
    for k, a, n, c, ok in (("rug", rug, n_rug, S.RUG, ok_r), ("slow", slow, n_slow, S.SLOW, ok_s)):
        if not ok:
            leg.append((S.MUT, "empty", t["where_k_few"].format(s=t[f"where_k_{k}"].format(n=_nn(n, lang)))))
            continue
        leg.append((c, "box", t[f"where_k_{k}"].format(n=_nn(n, lang))))
        top = wh.get(f"top_{k}_band")
        i = bands.index(top) if top in bands else max(range(len(a)), key=lambda j: a[j] or 0)
        rd.append(t[f"where_r_{k}"].format(band=lab[i], a=_of100((a[i] or 0) / n, lang), n=_nn(n, lang)))
    table = ""
    if not compact:
        def block(title, r, s, nr, ns):
            cell = lambda a, i, n: (f"{_num(a[i] or 0, lang)} ({_pct((a[i] or 0) / n, lang)})"  # noqa: E731
                                    if n >= MIN_GROUP and i < len(a) else (_num(a[i] or 0, lang) if i < len(a) else "–"))
            out = [[f"<b>{esc(title)}</b>", esc(_nn(nr, lang)), esc(_nn(ns, lang))]]
            return out + [[esc(lab[i]), cell(r, i, nr or 0), cell(s, i, ns or 0)] for i in range(len(bands))]
        trs = block(t["where_live"], rug, slow, n_rug, n_slow)
        af = wh.get("as_found") or {}
        if af.get("n_rug") or af.get("n_slow"):
            trs += block(t["where_old"], list(af.get("rug") or []), list(af.get("slow") or []), af.get("n_rug") or 0,
                         af.get("n_slow") or 0)
        table = S.table_html(t["th_where"], trs, num=(1, 2))
    return S.figure_html("where", t["where_h"], t["where_desc"], svg, _tidy(" ".join(rd)), table, S.legend(leg), "",
                         summary=t["table"])


def _fig_rugs(x, lang, compact=False):
    from ui import ltsvg as S
    t, rg = _tx(T2, x, lang), x.get("rugs") or {}
    kk = (t["k_rug"], t["k_slow"], t["k_alive"])

    def bar(label, r, head=None, mark=""):
        n = r.get("n") or 0
        if n < MIN_GROUP:   # letsbonk and bags: a row of words, never a bar built on one token (M7)
            return {"label": label, "note": t["few"].format(n=_nn(n, lang)), "head": head}
        vals = [r.get(k) or 0 for k in ("rug", "slow", "alive")]
        tot = sum(vals) or 1
        return {"label": label, "values": vals, "texts": [_pct(v / tot, lang, 0) for v in vals], "head": head,
                "tips": [t["rugs_tip"].format(g=label + mark, k=kk[i], p=_pct(v / tot, lang), c=_num(v, lang),
                                              n=_num(n, lang)) for i, v in enumerate(vals)]}

    def tr(label, r):
        n = r.get("n") or 0
        vals = [r.get(k) or 0 for k in ("rug", "slow", "alive")]
        tot = sum(vals) or 1
        return [esc(label), _num(n, lang)] + [f"{_num(v, lang)} ({_pct(v / tot, lang)})" if n >= MIN_GROUP
                                              else _num(v, lang) for v in vals]
    rows, trs, allrow = [], [], None
    for i, r in enumerate(r for r in (rg.get("rows") or []) if isinstance(r, dict)):
        label = t["all_short"] if r.get("key") == "all" else str(r.get("key"))
        allrow = r if r.get("key") == "all" else allrow
        rows.append(bar(label, r, head=t["rugs_live"] if i == 0 else None))
        trs.append(tr(label, r))
    if not compact:
        seen = set()
        for m in sorted((m for m in (rg.get("months") or []) if isinstance(m, dict) and m.get("key")),
                        key=lambda m: m["key"], reverse=True):
            comp = bool(m.get("complete"))
            mark = "" if comp else f" ({t['as_found']})"
            trs.append(tr(_mlabel(m["key"]) + mark, m))
            if (m.get("n") or 0) < MIN_GROUP:
                continue
            head = None if comp in seen else t["rugs_month" if comp else "rugs_old"]
            seen.add(comp)
            rows.append(bar(_mlabel(m["key"]), m, head=head, mark=mark))
    if not any(r.get("values") for r in rows):
        return ""
    svg = S.hbars(rows, [{"color": S.RUG, "on": True}, {"color": S.SLOW}, {"color": S.ALIVE, "on": True}], stacked=True,
                  label_w=132)   # "pump.fun" and "letsbonk" in the larger text of a phone
    rd, sh = [], rg.get("share6h") or {}
    if (sh.get("n") or 0) >= MIN_GROUP:
        rd.append(t["rugs_r"].format(about=t["about"] + " " if sh.get("about") else "", n=_nn(sh["n"], lang),
                                     a=_of100((sh.get("rug") or 0) / sh["n"], lang)))
    if allrow and (allrow.get("n") or 0) >= MIN_GROUP:
        a, b, c = _of100_parts([allrow.get(k) or 0 for k in ("rug", "slow", "alive")], lang)   # adds up to 100
        rd.append(t["rugs_r2"].format(n=_nn(allrow["n"], lang), a=a, b=b, c=c))
    leg = S.legend([(S.RUG, "box", kk[0]), (S.SLOW, "box", kk[1]), (S.ALIVE, "box", kk[2])])
    return S.figure_html("rugs", t["rugs_h"], t["rugs_desc"], svg, _tidy(" ".join(rd)),
                         "" if compact else S.table_html(t["th_rugs"], trs, num=(1, 2, 3, 4)), leg,
                         "" if compact else esc(t.get("uz_ch", "")), summary=t["table"])


def _fig_creators(x, lang, compact=False):
    from ui import ltsvg as S
    t, cr = _tx(T2, x, lang), x.get("creators") or {}
    groups, word = cr.get("groups") or {}, T2[lang]["cp_word"]
    series, leg, keys, rd, trs = [], [], [], [], []
    for key, color in (("first", S.O1), ("1to2", S.O2), ("3plus", S.O3)):
        g = groups.get(key)
        if not isinstance(g, dict):
            continue
        name, n = t["cr_g"][key], g.get("n") or 0
        ok24 = bool(g.get("ripe24")) and g.get("s24") is not None and n >= MIN_GROUP
        ok7 = ok24 and bool(g.get("ripe168")) and g.get("s168") is not None
        trs.append([esc(name), _num(n, lang), _pct(g["s24"], lang) if ok24 else "–", _pct(g["s168"], lang) if ok7 else "–"])
        pts = _pts(g.get("pts"))
        if not ok24 or len(pts) < 2:
            continue
        tip = lambda cp, s: t["cr_tip"].format(g=name, cp=word[cp], p=_pct(s, lang), n=_nn(n, lang))  # noqa: E731
        series.append({"color": color, "pts": pts, "end": 168.0 if ok7 else 24.0,
                       "marks": [(24, g["s24"], tip(24, g["s24"]))] + ([(168, g["s168"], tip(168, g["s168"]))] if ok7 else [])})
        leg.append((color, "line", f"{name} ({_nn(n, lang)})"))
        keys.append((color, "line", name))
        rd.append(t["cr_rp"].format(g=name, a=_of100(g["s24"], lang), n=_nn(n, lang)))
    if not series:
        return ""
    base, refs = cr.get("base") or {}, []
    bp = [(h, base[k]) for h, k in ((24.0, "s24"), (168.0, "s168")) if base.get(k) is not None]
    if bp:
        refs.append({"pts": bp, "step": False, "tip": t["cr_base"],
                     "marks": [(h, s, t["cr_tip"].format(g=t["cr_base"], cp=word[int(h)], p=_pct(s, lang),
                                                         n=_nn(base.get("n"), lang))) for h, s in bp]})
        leg.append((S.MUT, "dot", f"{t['cr_base']} ({_nn(base.get('n'), lang)})"))
        keys.append((S.MUT, "dot", t["cr_base"]))
        trs.append([esc(t["cr_base"]), _num(base.get("n") or 0, lang), _pct(base.get("s24"), lang),
                    _pct(base.get("s168"), lang)])
    xt = [(1, "1 h", False), (6, "6 h", True), (24, "24 h", False), (72, "3 d", True), (168, "7 d", False)]
    svg = S.line_chart(series, xt, 168.0, h=280, yfmt=lambda v: _pct(v, lang, 0), refs=refs, keys=keys, left=86)
    if base.get("s24") is not None:
        reading = t["cr_r"].format(parts="; ".join(rd), b=_of100(base["s24"], lang), nb=_nn(base.get("n"), lang))
    else:
        reading = t["cr_r"].split("{parts}")[0] + "; ".join(rd) + "."
    ns = [groups[k].get("n") if isinstance(groups.get(k), dict) else None for k in ("first", "1to2", "3plus")]
    whole = lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0  # noqa: E731
    if base.get("s24") is not None and whole(base.get("n")) and all(whole(n) for n in ns) and base["n"] > sum(ns):
        reading += " " + t["cr_gap"].format(k=_num(base["n"] - sum(ns), lang))
    if cr.get("multi_wallets") and cr.get("multi_share") is not None:
        reading += " " + t["cr_multi"].format(w=_num(cr["multi_wallets"], lang), p=_pct(cr["multi_share"], lang),
                                              n=_nn(cr.get("n_known"), lang))
    return S.figure_html("creators", t["cr_h"], t["cr_desc"], svg, _tidy(reading),
                         "" if compact else S.table_html(t["th_cr"], trs, num=(1, 2, 3)), S.legend(leg), "",
                         summary=t["table"])


def _dev_sold(x, lang):
    """The sentence on creators selling into their own token's rug; "" unless the block has the counts."""
    ds = (x.get("creators") or {}).get("rug_dev_sold")
    if not isinstance(ds, dict) or not ds.get("rugs_with_trades"):
        return ""
    return T2[lang]["cr_dev"].format(k=_num(ds.get("dev_sold") or 0, lang), m=_num(ds["rugs_with_trades"], lang))


_ADDR = re.compile(r"[A-Za-z0-9]{32,44}\Z")   # what is put into a link: letters and digits only, never invented


def _creators_top(x, lang, ck):
    """The table of the wallets with the most graduations we tracked: facts with their counts, the base rate of the
    same months next to "died within a day", a Solscan link per address (owner decision 8.12.: "Prikaži sve javno").
    With the owner switch off, or without an address in the block, the same rows without any address. Returns
    (table html, True when at least one address is shown)."""
    from ui import ltsvg as S
    t, cr = _tx(T2, x, lang), x.get("creators") or {}
    top = [w for w in (cr.get("top") or []) if isinstance(w, dict)][:20]
    if not top:
        return "", False
    # 9.12. (review F2): the owner's switch and the not-shown list as they are now, not only as they were when the
    # block was computed (a switch turned off or an address added since is honoured at once); in doubt, no address
    m = _lt2()
    try:
        live_show = bool(m.show_wallets()) if m is not None else False
        hidden = m.not_shown() if m is not None else set()
    except Exception:  # noqa: BLE001
        live_show, hidden = False, set()
    show, rows, shown = x.get("show_wallets") is True and live_show, [], False
    for i, w in enumerate(top, 1):
        addr, src = w.get("wallet"), t["cr_src"].get(w.get("src"))
        sub = f"<small class=lt-b>{esc(src)}</small>" if src else ""
        if show and isinstance(addr, str) and _ADDR.match(addr) and addr not in hidden:
            who = (f'<a class=lt-w href="https://solscan.io/account/{addr}" title="{addr}" rel="nofollow noopener" '
                   f'target=_blank>{addr[:4]}…{addr[-4:]}</a>{sub}')
            shown = True
        else:
            who = esc(t["wallet_n"].format(i=i)) + sub
        n = w.get("n") or 0
        # 9.12. (review N4): died within a day is counted over the graduations at least a day old (old_24h), as its
        # expected count and the token check are; a block from before the key falls back to n
        old24 = w.get("old_24h") if isinstance(w.get("old_24h"), int) else n
        died = esc(t["of"].format(a=_num(w.get("died_24h") or 0, lang), b=_num(old24, lang)))
        if w.get("expected_died_24h") is not None:
            died += f"<small class=lt-b>{esc(t['cr_exp'].format(y=_num(round(w['expected_died_24h']), lang)))}</small>"
        of = lambda a, b: esc(t["of"].format(a=_num(w.get(a) or 0, lang), b=_num(w[b], lang))) if w.get(b) else "–"  # noqa: E731
        dates = (f"{_date(w['first_ts'], lang)} – {_date(w['last_ts'], lang)}"
                 if w.get("first_ts") and w.get("last_ts") else "–")
        rec = next((r for r in (w.get("recent") or []) if isinstance(r, dict)), None)
        if not show or addr in hidden:   # a hidden wallet's tokens would lead straight to it
            rec = None
        new = "–"
        if rec:
            new = esc((rec.get("name") or "?")[:40])
            if ck and isinstance(rec.get("pool"), str) and _ADDR.match(rec["pool"]):
                new += (f' <a class=lt-ckw href="{ck}?pool={rec["pool"]}" rel=nofollow>{esc(T[lang]["ck_row"])}</a>')
        num = _num(n, lang)
        if w.get("outside"):      # 28.12.: launches outside the random sample are in the count, not in how they ended
            num += f"<small class=lt-b>{esc(t['uz_f'].format(f=_num(n - w['outside'], lang)))}</small>"
            died = died if old24 else "–"
        rows.append([who, num, died, of("rugs", "rugs_known"), of("alive_7d", "old_7d"), esc(dates), new])
    # 28.12.: a later launch can be outside the random sample, so the newest one here is the newest we follow
    return S.table_html(t["th_top"][:-1] + (t.get("uz_new", t["th_top"][-1]),), rows, num=(1,)), shown


def _fig_months(x, lang, compact=False):
    from ui import ltsvg as S
    t = _tx(T2, x, lang)
    ms = sorted((m for m in (x.get("months") or []) if isinstance(m, dict) and m.get("key")),
                key=lambda m: m["key"], reverse=True)
    rows, trs, any_cell, star, no_cov = [], [], False, False, False
    for m in ms:
        lab, cells, tds = f"{m['key'][5:7]}/{m['key'][2:4]}", [], []
        for cp in CPS2:
            v = (m.get("cp") or {}).get(str(cp))
            if v is None or not (m.get("ripe") or {}).get(str(cp)):
                cells.append((None, "", f"{lab} · {CP_LAB[cp]}: {t['mo_unripe']}"))
                tds.append(f'<span title="{esc(t["mo_unripe"])}">·</span>')
                continue
            any_cell = True
            cells.append((v, f"{v * 100:.0f}", t["mo_tip"].format(m=lab, cp=t["cp_word"][cp], p=_pct(v, lang),
                                                                   n=_nn(m.get("n"), lang))))
            tds.append(_pct(v, lang))
        cov, per = m.get("coverage"), m.get("per_day")
        low = cov is not None and cov < 0.5
        star = star or low
        no_cov = no_cov or cov is None
        cov_s = "–" if cov is None else _pct(cov, lang, 0) + ("*" if low else "")
        per_s = "–" if per is None else _dec(per, lang)
        rows.append({"label": lab, "cells": cells, "extra": [(per_s, None), (cov_s, t["mo_inc"] if low else None)]})
        trs.append([esc(_mlabel(m["key"])), _num(m.get("n") or 0, lang)] + tds
                   + [per_s, f'<span title="{esc(t["mo_inc"])}">{cov_s}</span>' if low else cov_s])
    if not any_cell:
        return ""
    svg = S.heatmap([CP_COL[cp] for cp in CPS2], rows, extra=(t["mo_day"], t["mo_cov"]), label_w=84)
    note = esc(t["mo_cap"]) + (f" * {esc(t['mo_inc'])}." if star else "") \
        + (f" {esc(t['mo_cov_wait'])}" if no_cov else "") + (f" {esc(t['uz_mo'])}" if "uz_mo" in t else "")
    head = (t["th_mo"][0], t["th_mo"][1]) + tuple(CP_LAB[cp] for cp in CPS2) + (t["th_mo"][2], t["th_mo"][3])
    return S.figure_html("months", t["mo_h"], t["mo_desc"], svg, t["mo_r"],
                         "" if compact else S.table_html(head, trs, num=tuple(range(1, len(head)))),
                         S.ramp_legend(_pct(0, lang, 0), _pct(1, lang, 0)), note, summary=t["table"])


def _fig_sellers(x, lang, compact=False):
    """Counts only (the table of addresses is a later step): what the stored trades cover and, until the first night
    pass has counted the wallets, that it is being collected."""
    t, se = T2[lang], x.get("sellers") or {}
    cov = (x.get("coverage") or {}).get("sellers") or {}
    # 9.12.: the window of stored trades (coverage) first, the tokens the night pass has already counted second
    pools = cov.get("pools") or se.get("pools")
    a, b = cov.get("first_ts") or se.get("first_ts"), cov.get("last_ts") or se.get("last_ts")
    if not pools or not a or not b:
        return ""
    s = [_tidy(t["se_win"].format(n=_num(pools, lang), a=_date(a, lang), b=_date(b, lang)))]
    if cov.get("ready") and se.get("rugs") is not None:
        s.append(t["se_cnt"].format(r=_num(se["rugs"], lang)))
    dev = _dev_sold(x, lang)
    if dev:
        s.append(dev)
    note = "" if cov.get("ready") else f'<div class="lt-note">{esc(t["se_wait"])}</div>'
    return (f'<figure class="lt-fig" id="fig-sellers"><figcaption class="lt-read">{esc(" ".join(s))}</figcaption>'
            f'{note}</figure>')


def below_cps(x):
    """[(index of the age, {h, n, above, below, dead})] of the "below" part that can be read (counts that add up to n);
    the ripe flag is the block's own. Shared with the judges' page."""
    out = []
    for i, c in enumerate(((x.get("below") or {}).get("cps") or [])[:3] if isinstance(x, dict) else []):
        if not isinstance(c, dict):
            continue
        v = [c.get(k) for k in ("above", "below", "dead", "n")]
        if all(isinstance(z, int) and not isinstance(z, bool) and z >= 0 for z in v) and sum(v[:3]) == v[3]:
            out.append((i, c))
    return out


def _fig_below(x, lang, compact=False):
    """9.12. (HK5): alive above / alive below the graduation price, or dead, at 1, 3 and 7 days (the block's "below":
    one group, named in the note). A bar only for a ripe age; the table has every age with its n."""
    from ui import ltsvg as S
    t = _tx(T2, x, lang)
    cps = below_cps(x)
    if not cps:
        return ""
    kk = (t["k_above"], t["k_below"], t["k_dead"])
    rows, trs, last = [], [], None
    for i, c in cps:
        age = t["bl_ages"][i]
        vals, n = [c["above"], c["below"], c["dead"]], c["n"]
        ripe = bool(c.get("ripe")) and n >= MIN_GROUP
        # a share only for a ripe age; below the smallest group the counts stand alone, as in the rugs table
        trs.append([esc(age), _num(n, lang)] + [f"{_num(v, lang)} ({_pct(v / n, lang)})" if ripe else _num(v, lang)
                                                for v in vals])
        if not ripe:
            rows.append({"label": age, "note": t["few"].format(n=_nn(n, lang))})
            continue
        last = (t["bl_at"][i], c)
        rows.append({"label": age, "values": vals, "texts": [_pct(v / n, lang, 0) for v in vals],
                     "tips": [t["rugs_tip"].format(g=age, k=kk[j], p=_pct(v / n, lang), c=_num(v, lang),
                                                   n=_num(n, lang)) for j, v in enumerate(vals)]})
    if last is None:
        return ""
    svg = S.hbars(rows, [{"color": S.ALIVE, "on": True}, {"color": S.SLOW}, {"color": S.O3, "on": True}],
                  stacked=True, label_w=96)
    age, c = last
    a, b, d = _of100_parts([c["above"], c["below"], c["dead"]], lang)
    reading = t["bl_r"].format(age=age, n=_nn(c["n"], lang), a=a, b=b, c=d)
    leg = S.legend([(S.ALIVE, "box", kk[0]), (S.SLOW, "box", kk[1]), (S.O3, "box", kk[2])])
    return S.figure_html("below", t["bl_h"], t["bl_desc"], svg, reading,
                         "" if compact else S.table_html(t["th_below"], trs, num=(1, 2, 3, 4)), leg,
                         esc(t["bl_note"]), summary=t["table"])


FIGS = {"curve": _fig_curve, "deaths": _fig_deaths, "where": _fig_where, "rugs": _fig_rugs, "creators": _fig_creators,
        "sellers": _fig_sellers, "months": _fig_months, "below": _fig_below}


def figure(key, d, lang, compact=False, css=None):
    """One figure of the tracker for another page (the Hackathon page): the <figure> with its chart, legend and
    reading and, unless `compact`, the table in a <details> box. Keys: curve, deaths, where, rugs, creators, sellers,
    first30, months, latest. "" when the data has nothing for it yet (the caller shows nothing). Compact: no table,
    no at-risk row, no month block in `rugs`, no "as found" rows in `where`, and never an address. With `css` (the
    default for compact) the figure brings its own style block, so it renders on a page without this module's CSS."""
    lang = "en" if lang == "en" else "hr"
    try:
        if key == "first30":
            out = _first30_body(d, lang) if isinstance(d, dict) else ""
        elif key == "latest":
            out = _latest_html(d, lang, time.time(), None, _x(d), limit=5 if compact else 25,
                               links=not compact, head=False) if isinstance(d, dict) else ""
        else:
            x = _x(d)
            out = FIGS[key](x, lang, compact) if x is not None and key in FIGS else ""
    except Exception as e:  # noqa: BLE001 - a figure never takes the calling page down
        print(f"longtailpub: figure {key}: {type(e).__name__}: {e}"[:200], flush=True)
        out = ""
    if out and (compact if css is None else css):
        out = (CSS if key in ("first30", "latest") else FIG_CSS) + out   # those two use the page's own classes
    return out


# ---------- pages -----------------------------------------------------------------------------------------------------

def _window(d, lang):
    a = d.get("all") or {}
    if not a:
        return ""
    t = T[lang]
    return t["window"].format(a=_date(a["first_ts"], lang), b=_date(a["last_ts"], lang), n=_num(a["n"], lang),
                              t=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(d["computed"])))


def _method(lang, d):
    t = T[lang]
    w = _window(d, lang) if d else t["empty"]
    off, iso = _paused()
    src = _reads(SRC_READS[lang], off, _since(iso, lang), lang)
    src += "" if src.endswith(".") else "."   # the Croatian date ends with its own full stop
    items = "".join(f"<div><b>{esc(h)}</b><span>{esc(x.format(w=w, src=src))}</span></div>" for h, x in t["m"])
    return f"<h2 id=method class=s>{t['m_h']}</h2><div class=lt-m>{items}</div>"


# ---------- Graduation Survival 2 (LT2, 9.12.2026): the page ----------------------------------------------------------
# Order: head, tiles, #alive, #when, #where, #rugs, #creators, #sellers, #first30, #months, #latest, #method. A section
# without data yet is left out or shows its "being filled" line; a failing section is left out and logged (_safe).

DATA = {"json": "/graduation-survival/data.json", "csv": "/graduation-survival/survival.csv"}   # served by run_ui (lane A)
_MONTH_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December")
_MONTH_HR = ("siječnju", "veljači", "ožujku", "travnju", "svibnju", "lipnju", "srpnju", "kolovozu", "rujnu",
             "listopadu", "studenome", "prosincu")   # "u prosincu 2026."


def _hr_form(n, one, few, many):
    """Croatian noun form after a whole number: 1 / 21 bondanje, 2-4 / 443 migracije, 5-20 / 470 migracija."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    return few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


def _safe(fn, *a, **k):
    try:
        return fn(*a, **k) or ""
    except Exception as e:  # noqa: BLE001 - one section never takes the page down
        print(f"longtailpub: {getattr(fn, '__name__', '?')}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def _section(sid, title, body):
    return f"<h2 id={sid} class=s>{esc(title)}</h2>{body}" if body else ""


def _note(s):
    return f"<p class=lt-note>{esc(s)}</p>" if s else ""


def _tiles2(x, lang):
    """The five headline tiles: alive after 1, 7 and 30 days, rug in the first 6 hours, from a returning creator. Each
    with its n and window; a value that is not there yet says "being filled" (with the computed day of the first value
    where the block has one). Never a pooled "as found" value. A tile whose part of the block cannot be read says
    "being filled" as well: the row always has its five tiles."""
    t = _tx(T2, x, lang)
    fill, about = f"<em>{esc(t['filling'])}</em>", f"<i>{esc(t['about'])}</i>"

    def live():
        co = x.get("cohort") or {}
        return _date(co["since_ts"], lang) if co.get("since_ts") else None

    def alive(cp, key):
        cur = x.get("curve") or {}
        c = _cpd((cur.get("groups") or {}).get("all") or {}, cp)
        if _ok(c) and cp > 168:   # found later, counted from that day: "about", with its range
            n = c.get("old")   # 9.12. (review N2): old enough at that age, as the table and the CSV say
            return (about + esc(_pct(c["s"], lang)), t[key],
                    t["t_long"].format(band=_band(c.get("lo"), c.get("hi"), lang).strip("()") or "–", n=_nn(n, lang)))
        if _ok(c):
            n = _nn(c.get("old"), lang)
            return esc(_pct(c["s"], lang)), t[key], t["t_live"].format(n=n, d=live()) if live() else n
        if cp > 168:
            eta = (cur.get("eta_ts") or {}).get(str(cp))
            return (fill, t[key], t["first_val"].format(d=_date(eta, lang)) if eta
                    else t["t_wait"].format(d=_lt2_since(x, "long", lang)))
        n = _nn(c.get("old"), lang)   # too few are old enough: the count so far, never a value
        return (fill, t[key], (t["t_live"].format(n=n, d=live()) if live() and n else n)
                or t["t_wait"].format(d=_lt2_since(x, None, lang)))

    def rug():
        sh = (x.get("rugs") or {}).get("share6h") or {}
        if (sh.get("n") or 0) < MIN_GROUP:
            return fill, t["t_rug"], t["t_wait"].format(d=_lt2_since(x, "rug", lang))
        n = _nn(sh["n"], lang)
        return ((about if sh.get("about") else "") + esc(_pct((sh.get("rug") or 0) / sh["n"], lang)), t["t_rug"],
                t["t_rugsub"].format(n=n, d=live()) if live() else n)

    def returning():
        cr = x.get("creators") or {}
        k, share = cr.get("repeat_n"), cr.get("repeat_share")
        gs = [g.get("n") for g in (cr.get("groups") or {}).values() if isinstance(g, dict)]
        den = None
        if k is not None and share is not None:   # of the graduations seen live whose creator is known
            den = (sum(gs) if len(gs) == 3 and all(n is not None for n in gs)
                   else (int(round(k / share)) if share > 0 else None))
        if den is None or den < MIN_GROUP:
            return fill, t["t_rep"], t["t_wait"].format(d=_lt2_since(x, "creator", lang))
        return esc(_pct(share, lang)), t["t_rep"], t["cr_tile"].format(k=_num(k, lang), n=_num(den, lang))

    tiles = []
    for fn, args, key in ((alive, (24, "t_1d"), "t_1d"), (alive, (168, "t_7d"), "t_7d"), (alive, (720, "t_30d"), "t_30d"),
                          (rug, (), "t_rug"), (returning, (), "t_rep")):
        try:
            tiles.append(fn(*args))
        except Exception as e:  # noqa: BLE001 - one unreadable part never removes the row
            print(f"longtailpub: tile {key}: {type(e).__name__}: {e}"[:200], flush=True)
            tiles.append((fill, t[key], ""))
    cells = "".join(f"<div><b>{v}</b><span>{esc(lab)}</span>{'<small>' + esc(s) + '</small>' if s else ''}</div>"
                    for v, lab, s in tiles)
    return f"<div class=lt-t5><div class='lt-hl lt-tot'>{cells}</div></div>"


def _cov_rug(x, lang):
    t, c = _tx(T2, x, lang), (x.get("coverage") or {}).get("rug") or {}
    if c.get("due"):
        return t["cov_rug"].format(x=_num(c.get("done") or 0, lang), y=_num(c["due"], lang), d=_lt2_since(x, "rug", lang))
    return _tidy(t["wait_s"].format(d=_lt2_since(x, "rug", lang)))


def _sec_alive(d, x, lang):
    t = T2[lang]
    fig = _fig_curve(x, lang) or f"<div class=lt-fig><p style='margin:6px'>{esc(t['alive_none'])}</p></div>"
    # 9.12. (HK5): "alive, but below the graduation price?" under the curve, in this section (no new section)
    below = _safe(_fig_below, x, lang)
    below = f"<h3 id=below>{esc(t['bl_h'])}</h3>{below}" if below else ""
    return _section("alive", t["alive_h"], fig + credit(lang) + below)


def _sec_when(d, x, lang):
    return _section("when", T2[lang]["when_h"], _fig_deaths(x, lang))


def _sec_where(d, x, lang):
    return _section("where", T2[lang]["where_h"], _fig_where(x, lang) + _note(_cov_rug(x, lang)))


def _rugs_why(x, lang):
    """14.12. (second round): why the alive counts at 7 days differ between this split, the "below" part and the curve,
    shown only when this split has its 7-day sentence (the "all" row of at least MIN_GROUP); id=why7, as on /hackathon."""
    rows = (x.get("rugs") or {}).get("rows") if isinstance(x.get("rugs"), dict) else None
    row = next((r for r in rows if isinstance(r, dict) and r.get("key") == "all"), None) if isinstance(rows, list) \
        else None
    n = (row or {}).get("n")
    if not (isinstance(n, int) and n >= MIN_GROUP):
        return ""
    return f"<p class=lt-note id=why7>{esc(T2[lang]['rugs_why'])}</p>"


def _sec_rugs(d, x, lang):
    fig = _fig_rugs(x, lang)
    return _section("rugs", T2[lang]["rugs_h"], fig + (_rugs_why(x, lang) if fig else "") + _note(_cov_rug(x, lang)))


def _sec_creators(d, x, lang, ck):
    t = _tx(T2, x, lang)
    body = _fig_creators(x, lang) + _note(_dev_sold(x, lang))
    top, shown = _creators_top(x, lang, ck)
    if top:
        body += f"<h3 class=lt-h3>{esc(t['cr_top_h'])}</h3><div class='tw lt-scroll'>{top}</div>"
        body += (f"<p class=lt-note>{esc(t['note_w']) + ' ' if shown else ''}"
                 f"<a href=#method>{esc(t['how'])}</a></p>")
    c = (x.get("coverage") or {}).get("creator") or {}
    cov = (t["cov_cr"].format(x=_num(c.get("done") or 0, lang), y=_num(c["due"], lang), d=_lt2_since(x, "creator", lang))
           if c.get("due") else _tidy(t["wait_s"].format(d=_lt2_since(x, "creator", lang))))
    return _section("creators", t["cr_h"], body + _note(cov))


def _sec_sellers(d, x, lang):
    return _section("sellers", T2[lang]["se_h"], _fig_sellers(x, lang))


def _sec_first30(d, x, lang):
    if d.get("first30") is None:
        return ""
    # 10.12. (Helius plan): with older months read from Solana the comparison row is the section itself, not "the same
    # days"
    note = T2[lang]["f30_note_sec" if d.get("first30_all_kind") == "section" else "f30_note"]
    return first30_html(d, lang, sid="first30", note=note, title=T2[lang]["f30_h"])


def _sec_months(d, x, lang):
    return _section("months", T2[lang]["mo_h"], _fig_months(x, lang))


def _method2(lang, d, x, ck):
    """Method and data: the published research method in plain words (graduation, dead, how we count, as found, rug,
    creator, sellers, coverage), the measured sentences where the block has the numbers, and the data links."""
    t, co = _tx(T2, x, lang), x.get("cohort") or {}
    items = [t["m_grad"], t["m_dead"]]
    h, s = t["m_count"] if co.get("since_ts") else t["m_count0"]
    own = own_since()       # 22.12.: the list is not read again on the own plan: said with its end date
    chk = t["m_check_end"].format(e=_date(own + H_ZG, lang)) if own else t["m_check"]
    s = s.format(d=_date(co["since_ts"], lang) if co.get("since_ts") else "", chk=chk)
    cap = x.get("capture")
    if isinstance(cap, dict) and cap.get("alive7_still_listed") is not None and cap.get("dead7_still_listed") is not None:
        # 9.12. (review N8, BR-1): each share with its n, and only from a group of at least MIN_GROUP graduations
        n, n2 = cap.get("alive7"), cap.get("dead7")
        if isinstance(n, int) and isinstance(n2, int) and n >= MIN_GROUP and n2 >= MIN_GROUP:
            s += t["m_capture"].format(x=_pct(cap["alive7_still_listed"], lang), y=_pct(cap["dead7_still_listed"], lang),
                                       k=_num(cap.get("alive7_found") or 0, lang), n=_num(n, lang),
                                       k2=_num(cap.get("dead7_found") or 0, lang), n2=_num(n2, lang))
        elif not own:
            s += t["m_capture_wait"]
    items += [(h, s)] + ([t["m_uz"]] if "m_uz" in t else [])
    h, s = t["m_found"]
    if (co.get("chain_days") or 0) > 0:
        s += t["m_chain"].format(n=_num(co["chain_days"], lang))
    items += [(h, s), t["m_rug"]] + ([t["m_below"]] if below_cps(x) else []) + [t["m_creator"]]
    se, cv = x.get("sellers") or {}, (x.get("coverage") or {}).get("sellers") or {}
    pools = cv.get("pools") or se.get("pools")
    a, b = cv.get("first_ts") or se.get("first_ts"), cv.get("last_ts") or se.get("last_ts")
    if pools and a and b:
        items.append((t["m_sellers"][0],
                      _tidy(t["m_sellers"][1].format(n=_num(pools, lang), a=_date(a, lang), b=_date(b, lang)))))
    for m in sorted((m for m in (x.get("months") or []) if isinstance(m, dict) and m.get("key")),
                    key=lambda m: m["key"], reverse=True):
        if m.get("coverage") and m.get("migr_per_day") and m.get("ours_per_day") is not None:
            # the newest month whose migrations were counted on Solana: both numbers counted over the same days
            yy, mm = int(m["key"][:4]), int(m["key"][5:7])
            name = f"{_MONTH_EN[mm - 1]} {yy}" if lang == "en" else f"{_MONTH_HR[mm - 1]} {yy}."
            ours, migr = round(m["ours_per_day"]), round(m["migr_per_day"])
            items.append((t["m_cov"][0], t["m_cov"][1].format(m=name, x=_num(ours, lang), y=_num(migr, lang),
                                                              xn=_hr_form(ours, "bondanje", "bondanja", "bondanja"),
                                                              yn=_hr_form(migr, "migraciju", "migracije", "migracija"))))
            break
    items.append(t["m_n"])
    w = _window(d, lang)
    off, iso = _paused()
    src = _reads(SRC_READS[lang], off, _since(iso, lang), lang)
    src += "" if src.endswith(".") else "."
    items += [(hh, xx.format(w=w, src=src)) for hh, xx in T[lang]["m"][3:5]]   # data window, source (as before)
    cells = "".join(f"<div><b>{esc(hh)}</b><span>{esc(ss)}</span></div>" for hh, ss in items)
    m = _lt2()
    links = ([(DATA["json"], t["d_json"])] if getattr(m, "public_json", None) else []) \
        + ([(DATA["csv"], t["d_csv"])] if getattr(m, "survival_csv", None) else []) + [(SAMPLE["en"], t["d_tsv"])]
    ln = " · ".join(f'<a href="{u}" rel=nofollow>{esc(s)}</a>' for u, s in links)
    try:
        shown = _creators_top(x, lang, ck)[1]   # the note on addresses only when the page shows one
    except Exception:  # noqa: BLE001 - that table is left out by its own section
        shown = False
    note = _note(t["note_ws"]) if shown else ""
    # 9.12. (review F7): the CSV starts with its header row (no comment line), so the source of both files is named
    # here, next to their links (only when they are linked)
    src = f" · {esc(t['d_src'])}" if len(links) > 1 else ""
    return (f"<h2 id=method class=s>{esc(t['m_h'])}</h2><div class=lt-m>{cells}</div>{note}"
            f"<p class=lt-of>{ln}{src}</p>")


def _page2(d, x, lang, now, ck):
    """The body of the tracker page under its head when the Graduation Survival 2 block is there."""
    t, tot = T[lang], d.get("totals") or {}
    parts = [_safe(_tiles2, x, lang)]
    if tot.get("n") and tot.get("first_ts") and tot.get("last_ts"):
        sub = t["tot_of"].format(a=_date(tot["first_ts"], lang), b=_date(tot["last_ts"], lang),
                                 m=_num(tot.get("minute") or 0, lang), s=_num(tot.get("snipers") or 0, lang))
        parts.append(f"<p class=lt-of>{esc(sub)} · <a href={API['en']}>{esc(t['api_link'])} →</a></p>")
    parts.append(credit(lang))   # the source credit under the tiles, under the curve and under the latest rows (H4)
    def cr(html, data=None):
        # 14.12. (judge check): the credit under every section that shows numbers (a figure or a table; the first 30
        # minutes, built of cards, whenever it is there), not only under the first and the last; a section that only
        # says "collecting since" gets none
        data = ("<figure" in html or "<table" in html) if data is None else data
        return html + credit(lang) if html and data else html
    parts += [_safe(_sec_alive, d, x, lang), cr(_safe(_sec_when, d, x, lang)), cr(_safe(_sec_where, d, x, lang)),
              cr(_safe(_sec_rugs, d, x, lang)), cr(_safe(_sec_creators, d, x, lang, ck)),
              cr(_safe(_sec_sellers, d, x, lang)), cr(_safe(_sec_first30, d, x, lang), True),
              cr(_safe(_sec_months, d, x, lang)),
              _safe(_latest_html, d, lang, now, ck, x), _safe(_method2, lang, d, x, ck) or _method(lang, d)]
    return "".join(parts)


def _lead2(d, x, lang):
    """The lead of the new page (critique M7): pump.fun only, with its count and the first day of the data."""
    first = (x.get("window") or {}).get("first_ts") or (d.get("totals") or {}).get("first_ts")
    n = ((d.get("launchpads") or {}).get("pump.fun") or {}).get("n") or d.get("n")
    if not first or not n:
        return _tx(T, x, lang)["lead"]
    return _tx(T2, x, lang)["lead"].format(a=_date(first, lang), n=_num(n, lang))


def _latest_html(d, lang, now, ck, x=None, limit=25, links=True, head=True):
    """"Latest graduations": the newest rows with their status now. With the Graduation Survival 2 block `x` two more
    columns: rug in the first 6 hours (yes at minute N / no / too early / a dash when not measured) and the creator's
    earlier graduations we tracked (a number, "first", or a dash when the creator is not known). Without `links`
    (another page's compact strip) no address appears in any row."""
    t, t2 = _tx(T, x, lang), T2[lang]
    live, shown = [], (d.get("latest") or [])[:limit]
    lat = x.get("latest") if isinstance(x, dict) and isinstance(x.get("latest"), dict) else {}
    # 8.12. (HK-UZORAK, H17): a name used by two or more of the rows (several launches of the same meme) gets the first
    # four characters of its pool address in small text, so the rows can be told apart
    seen = {}
    for p in shown:
        k = (p["name"] or "?")[:40]
        seen[k] = seen.get(k, 0) + 1
    for p in shown:
        age = now - p["created_ts"]
        if p["event"] is not None:
            st = f"<span class='lt-st d'><i></i>{t['dead'].format(h=_hours(p['event'], lang))}</span>"
        else:
            st = f"<span class='lt-st a'><i></i>{t['alive']}</span>"
            if p.get("last_ts") and now - p["last_ts"] > 3 * 3600 and age < 7 * 86400:
                st += f" <small>{t['stale'].format(a=_ago(now - p['last_ts'], lang))}</small>"
        name = esc((p["name"] or "?")[:40])
        b58 = links and bool(re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", p["pool"] or ""))
        url = f"https://www.geckoterminal.com/solana/pools/{p['pool']}" if b58 else ""
        cell = f'<a href="{url}" rel="nofollow noopener" target=_blank>{name}</a>' if url else name
        if links and seen[(p["name"] or "?")[:40]] > 1 and p.get("pool"):
            cell += f" <small class=lt-pid>{esc(p['pool'][:4])}</small>"
        if ck and b58:   # 8.12. (HK-PLUS-ULAZI): one click from a fresh graduation to its own answer (?pool=, no token)
            cell += (f'<a class=lt-ckl href="{ck}?pool={p["pool"]}" rel=nofollow '
                     f'aria-label="{esc(t["ck_row_t"].format(name=(p["name"] or "?")[:40]))}">{t["ck_row"]}</a>')
        lp = (f'<span class=lt-dot style="background:{COLOR.get(p["launchpad"], "#999")}"></span>'
              f'{esc(p["launchpad"] or "–")}')
        # 8.12. (HK-UZORAK, H12): on a phone the launchpad and age columns are hidden and both sit under the token name
        # (lt-lpm), and FDV now and the peak come right after the status, so they show without scrolling sideways
        ago = _ago(age, lang)
        fold = f"<small class=lt-lpm><span>{lp}</span> · <span>{ago}</span></small>"
        more = ""
        if x is not None:   # 9.12. (LT2): the rug flag and the creator's earlier graduations of this row
            info = lat.get(p.get("pool") or "")
            info = info if isinstance(info, dict) else {}
            if info.get("rug") is True:
                rug = (t2["lv_yes"].format(m=_num(info["crash_min"], lang))
                       if isinstance(info.get("crash_min"), (int, float)) else t2["lv_yes0"])
            elif age < 6 * 3600:
                rug = t2["lv_early"]
            else:
                rug = t2["lv_no"] if info.get("rug") is False else "–"
            pr = info.get("prior")
            prior = "–" if not isinstance(pr, (int, float)) else (t2["lv_first"] if pr == 0 else _num(pr, lang))
            more = f"<td>{esc(rug)}</td><td class=n>{esc(prior)}</td>"
        live.append(f'<tr><td class=lt-tok>{cell}{fold}</td><td class=lt-lpc>{lp}</td><td class="n lt-lpc">{ago}</td>'
                    f'<td>{st}</td><td class=n>{_usd(p["fdv_now"])}</td>'
                    f'<td class=n>{p["peak_x"]:.1f}x</td><td class=n>{_usd(p["fdv0"])}</td>{more}</tr>')
    if not live:
        return ""
    more = f"<th>{esc(t2['lv_rug'])}</th><th class=n>{esc(t2['lv_prior'])}</th>" if x is not None else ""
    table = (f"<div class=tw><table class='lt lt-live'><tr><th>{t['token']}</th>"
             f"<th class=lt-lpc>{t['lp']}</th><th class='n lt-lpc'>{t['age']}</th><th>{t['status']}</th>"
             f"<th class=n>{t['fdvn']}</th><th class=n>{t['peak']}</th><th class=n>{t['fdv0']}</th>{more}</tr>"
             f"{''.join(live)}</table></div>")
    if not head:
        return table
    upd = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(d["computed"]))
    return (f"<h2 id=latest class=s>{t['live_h']}</h2><p class=lt-note style='margin-bottom:10px'>"
            f"{t['live_p'].format(t=upd)}</p>{table}{credit(lang)}")


def survival_page(lang, now=None):
    from ui import public as P
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    now = now or time.time()
    d, state = summary()
    tools = "/best-crypto-tools" if lang == "en" else "/hr/najbolji-kripto-alati"
    # 8.12. (HK-PLUS-ULAZI): the token check page is reached from here: a form under the title,
    # a "check" link in every "Latest graduations" row and the footer link. ui/ltcheck is imported only here; when it
    # is missing or broken the tracker renders as before, without the form and the links.
    try:
        from ui import ltcheck
        ck, ck_max = ltcheck.PATHS[lang], int(getattr(ltcheck, "MAX_INPUT", 200))
    except Exception:  # noqa: BLE001 - the tracker never breaks because of the check module
        ck, ck_max = None, 200
    form = (f"<form class=lt-ck method=post action=\"{ck}\"><label for=lt-ck-t>{esc(t['ck_label'])}</label><span>"
            f"<input type=text id=lt-ck-t name=token maxlength={ck_max} autocomplete=off inputmode=text "
            f"autocapitalize=off spellcheck=false placeholder=\"{esc(t['ck_ph'])}\" required>"
            f"<button type=submit>{esc(t['ck_btn'])}</button></span></form>") if ck else ""
    # 9.12. (LT2): with the Graduation Survival 2 block in the data the page is the new one (tiles, eleven sections);
    # without it (the module is missing, its compute failed, or the copy on disk is from before it) today's sections
    # stay, with one line saying what is being collected. Never "computing" because of the new block.
    x = _x(d) if d else None
    said = _uz_words(x)
    t = _tx(T, said, lang)
    lead = (_safe(_lead2, d, x, lang) if x is not None else "") or t["lead"]
    head = (f"{CSS}<section class=ph1><div class=crumb><a href={tools}>{t['crumb']}</a> / {t['crumb_here']}</div>"
            f"<h1>{t['h1']}</h1><p class=lead>{esc(lead)}</p>{form}</section>" + own_note(lang, said))
    check = "Check a bonded token" if lang == "en" else "Provjeri bondani token"
    foot = ((f"<p class=lt-cta><a href={ck}>{check} →</a></p>" if ck else "")
            + f"<p class=lt-cta><a href={API['en']}>{t['api_link']} →</a></p>"
            f"<p class=lt-disc>{t['disc']}</p>")
    if not d:
        msg = t["computing"] if state == "computing" else t["empty"]
        body = head + f"<div class=lt-fig><p style='margin:6px'>{esc(msg)}</p></div>" + _method(lang, None) + foot
        return P._shell(lang, t["title"], t["desc"], PUB["en"], PUB["hr"], body, noindex=True)
    if x is not None:
        return P._shell(lang, t["title"], t["desc"], PUB["en"], PUB["hr"], head + _page2(d, x, lang, now, ck) + foot,
                        noindex=True)
    lps = [(lp, d["launchpads"][lp]) for lp in LAUNCHPADS if lp in d["launchpads"]]
    wait = _tidy(T2[lang]["wait"].format(d=_lt2_since(None, None, lang)))
    parts = [head, totals_html(d, lang), f"<p class=lt-note id=lt2-wait style='margin-bottom:10px'>{esc(wait)}</p>"]
    if lps:
        lp, g = max(lps, key=lambda x: x[1]["n"])
        c24, c7 = g["cp"]["24"], g["cp"]["168"]
        ripe7 = _ripe(c7.get("old"))
        tiles = ((_pct(c24["survival"], lang) if _ripe(c24.get("old")) else "–", t["hl_alive24"]),
                 (_pct(c7["survival"], lang) if ripe7 else "–", t["hl_alive7"]),
                 (_hours(g["half_dead_h"], lang) if g["half_dead_h"] else ("> 7 d" if ripe7 else "–"), t["hl_half"]),
                 (_pct(g["share_2x"], lang), t["hl_2x"]))
        parts.append("<div class=lt-hl>" + "".join(f"<div><b>{esc(v)}</b><span>{esc(k)}</span></div>" for v, k in tiles)
                     + "</div><p class=lt-of>" + esc(t["hl_of"].format(lp=lp, n=_num(g["n"], lang),
                                                                       a=_date(g["first_ts"], lang),
                                                                       b=_date(g["last_ts"], lang))) + "</p>")
        parts.append(credit(lang))   # 8.12. (H4): the source credit under the headline tiles, under the curve, ...
        parts.append(f"<h2 id=curve class=s>{t['curve_h']}</h2><p class=lt-note style='margin-bottom:10px'>"
                     f"{t['curve_p']}</p>{curve_svg(lps, lang)}{credit(lang)}")
        rows = []
        for lp, g in lps:
            cells = "".join(f'<td class=n>{_pct(g["cp"][str(cp)]["survival"], lang)}<small>{_num(g["cp"][str(cp)]["at_risk"], lang)}'
                            f'</small></td>' if _ripe(g["cp"][str(cp)].get("old")) else "<td class=n>–</td>" for cp in CPS)
            tag = f"<span class=lt-tag>{t['small']}</span>" if g["n"] < SMALL_N else ""
            rows.append(f'<tr><td class=lt-nw><span class=lt-dot style="background:{COLOR[lp]}"></span><b>{esc(lp)}</b>'
                        f'{tag}</td>'
                        f'<td class=n>{_num(g["n"], lang)}</td>{cells}<td class=n>{_hours(g["half_dead_h"], lang)}</td>'
                        f'<td class=n>{_hours(g["median_death_h"], lang)}</td><td class=n>{_pct(g["share_2x"], lang)}</td>'
                        f'<td>{_date(g["first_ts"], lang)} – {_date(g["last_ts"], lang)}</td></tr>')
        ths = "".join(f"<th class=n>{x}</th>" for x in ("1 h", "6 h", "24 h", "3 d", "7 d"))
        parts.append(f"<h2 id=table class=s>{t['tab_h']}</h2><div class=tw><table class=lt><tr><th>{t['lp']}</th>"
                     f"<th class=n>{t['n']}</th>{ths}<th class=n>{t['half']}</th><th class=n>{t['mdeath']}</th>"
                     f"<th class=n>{t['x2']}</th><th>{t['dates']}</th></tr>{''.join(rows)}</table></div>"
                     f"<p class=lt-note>{t['at_risk']}.</p>")
    elif parts[1]:
        parts.append(credit(lang))   # totals without a launchpad group: the credit under the totals
    fd = []
    for b in ("<$50k", "$50-100k", ">=$100k"):
        g = d["fdv"].get(b)
        lab = b.replace(">=", "≥ ")
        if not g:
            continue
        inner = _bar_pair(g, lang) if g["n"] >= MIN_GROUP else f"<span class=lt-note>{t['too_few'].format(n=g['n'])}</span>"
        fd.append(f"<div class=lt-row><b>{esc(lab)}<small>{t['fdv_n'].format(n=_num(g['n'], lang))} · "
                  f"{t['x2'].lower()} {_pct(g['share_2x'], lang)}</small></b><div>{inner}</div></div>")
    if fd:
        parts.append(f"<h2 id=fdv class=s>{t['fdv_h']}</h2><p class=lt-note>{t['fdv_p']}</p>"
                     f"<div class='lt-fig lt-bars'>{''.join(fd)}</div>")
    if d.get("first30") is not None:
        parts.append(first30_html(d, lang))
    else:   # a cached copy from before 7.12.: the old two-group split
        sn = d.get("snipers") or {}
        parts.append(f"<h2 id=snipers class=s>{t['sn_h']}</h2><p class=lt-note>"
                     f"{esc(t['sn_none'].format(n=_num(d.get('n_snipers', 0), lang)))}</p>" if not sn else "")
    parts.append(months_html(d, lang))
    parts.append(_latest_html(d, lang, now, ck))
    parts.append(_method(lang, d))
    parts.append(foot)
    return P._shell(lang, t["title"], t["desc"], PUB["en"], PUB["hr"], "".join(parts), noindex=True)


# What every job asks CoinGecko for and what the answer is used for (from longtail/jobs.py, deep.py, wallets.py):
# (name, [(endpoint, switch or None)], text, [(read, switch or None)]). "{reads}" in the text becomes the reads still
# made and then, for the ones a switch of kind "call" has stopped, "...until 8 Dec 2026" (job_text, _reads); such an
# endpoint is listed last with the same date. An endpoint whose switch is of kind "storage" stays current and says
# that its raw rows are no longer stored. So the card follows longtail/config.json and cannot drift from it.
JOBS = {
    "live": ("Live collector (all day)",
             [("/onchain/pools/megafilter (new pools per DEX, every 1-5 min)", None),
              ("/onchain/networks/solana/pools/multi (30 pools per call, re-reads)", None),
              ("/onchain/networks/solana/pools/{pool}/ohlcv/hour, /minute", None),
              ("/onchain/networks/solana/pools/{pool}/trades (first 30 min)", "early_trades"),
              ("/onchain/networks/solana/tokens/{token}/top_holders", None),
              ("/onchain/networks/solana/pools/{pool}/ohlcv/second", "seconds"),
              ("/onchain/networks/solana/tokens/{token}/holders_chart", "holders"),
              ("/onchain/networks/solana/trending_pools", "trending")],
             "Finding every pump.fun, letsbonk and bags graduation, its price and volume path to day 7 (the survival "
             "curve), {reads}.{first}",
             [("sniper reads of the first 30 minutes", None), ("minute candles", None), ("second candles", "seconds"),
              ("holder counts", "holders"), ("trending", "trending")]),
    "hist": ("History (night window)",
             [("/onchain/pools/megafilter (one creation hour at a time, dead pools included)", None),
              ("/onchain/networks/solana/pools/{pool}/ohlcv/hour (the 7-day path)", None)],
             "Past graduations of all three launchpads with full 7-day paths, loaded hour by hour backwards in time, "
             "dead pools included; months found this way keep mostly survivors, so each graduation counts from the "
             "day we found it, and every month has its own row. A launchpad that had no "
             "graduations yet is marked finished after a week of empty hours.", []),
    "deep_hist": ("Deep history (all day)",
                  [("/onchain/networks/solana/pools/{pool}/ohlcv/minute (first 6 h, before_timestamp)", None),
                   ("/onchain/networks/solana/pools/{pool}/trades (first 30 min; pools under 30 days only)",
                    "early_trades"),
                   ("/onchain/networks/solana/pools/{pool}/ohlcv/second (first 15 min)", "seconds"),
                   ("/onchain/networks/solana/tokens/{token}/holders_chart (days=max)", "holders")],
                  "For past graduations, newest first, what live pools get: {reads}. The trades endpoint reaches back "
                  "at most 30 days, so older graduations get no sniper read.",
                  [("the first 6 hours in minutes", None), ("every trade of the first 30 minutes (snipers)", None),
                   ("the first 15 minutes in seconds", "seconds"), ("holder counts", "holders")]),
    "wallet": ("Wallet research",
               [("/onchain/networks/solana/tokens/{token}/pools", None),
                ("/onchain/networks/solana/pools/{pool}/trades", None),
                ("/onchain/networks/solana/tokens/{token}/top_traders", "top_traders")],
               "{reads}. It looks for wallets that buy before a pump and sell into it.",
               [("the trades around a midcap pump", None),
                ("the profit and loss of the top traders of graduations that reached 1.5x, of MemeSonar's tracked "
                 "tokens, of 24 h movers and of bigger pumps (combined per wallet across tokens)", "top_traders")]),
    "meta": ("Plan check",
             [("/key (once an hour)", None)],
             "Reading the plan's monthly usage, so collection paces itself and stops before the credit runs out.", []),
    "makro": ("Market page",
              [("/api/v3 market endpoints (a few an hour)", None)],
              "a few market-wide reads for MemeSonar's market situation page.", []),
    "check": ("Token check (on request)",
              [("/onchain/networks/solana/tokens/{token}/pools (the token's graduation pool)", None),
               ("/onchain/networks/solana/pools/{pool}/ohlcv/hour (its path since graduation)", None)],
              "Only when a visitor checks a token that is not in the tracker's sample (the check page or "
              "python3 -m longtail.check): at most two calls per check, none for a token already in the sample, and "
              "the answer is kept for 5 minutes. Judged with the same death rule as the survival numbers.", []),
    # 9.12. (LT2): the reads of Graduation Survival 2 (the collection jobs added with it); one stack in the chart
    # (STACK), a row each in the list. A row shows only once its job has counted a call.
    "life": ("Day candles after the first week",
             [("/onchain/networks/solana/pools/{pool}/ohlcv/day", None)],
             "For graduations still alive after their first week, the pool's day candles, read again when the token "
             "passes 30, 60 and 90 days: survival to 90 days.", []),
    "crash": ("Minute candles of the first 6 hours (rugs)",
              [("/onchain/networks/solana/pools/{pool}/ohlcv/minute (first 6 h)", None)],
              "The first 6 hours in minutes, read again for graduations whose minutes were read before rugs were "
              "measured: was there a rug in the first 6 hours, at which minute and from which market cap.", []),
    "creator": ("Token creator",
                [("/onchain/networks/solana/tokens/{token}/info", None)],
                "The wallet that launched the token, one read per token: how many earlier graduations we tracked "
                "from the same wallet.", []),
    "capture": ("Coverage check",
                [("/onchain/pools/megafilter (one creation hour, read again later)", None)],
                "The graduations of one hour listed again a day, a week and a month later, to measure how many of "
                "ours are still listed and how many we did not see.", []),
    "cohort": ("Complete sample of older days",
               [("/onchain/networks/solana/pools/multi (30 pools per call)", None),
                ("/onchain/networks/solana/pools/{pool}/ohlcv/hour", None)],
               "For a sample of older days every pump.fun migration is taken from Solana and the hourly path of each "
               "of its pools is read here, so those days have no gap.", []),
    "dumpers": ("Trades around a rug",
                [("/onchain/networks/solana/pools/{pool}/trades", None)],
                "The trades around a rug in the first 6 hours where the stored first 30 minutes do not reach it: "
                "which wallets sold right before the crash.", []),
    "other": ("Other", [], "Calls recorded under another name.", []),
}
# said only when the job has its own entry (GROUP empty); inside the group, GROUPS says it once for both
OWN = {"wallet": "Used in MemeSonar's wallet research, never shown here; off this key since 14 December 2026, "
                 "and read from Solana since 23 December 2026.",
       "makro": "It used the same key until 14 December 2026."}
NOTE_STORED = {"early_trades": "the raw trades are no longer stored"}
KNOWN_PLANS = ("demo", "basic", "analyst", "lite", "pro", "enterprise")   # CoinGecko's plan names; others not shown


def job_name(j):
    if j in STACKS:
        return STACKS[j]
    return GROUPS[j][0] if j in GROUPS else JOBS.get(j, JOBS["other"])[0]


def _job(j, off, day):
    """(endpoints as [(endpoint, note)], text) of one job for the switches that are off."""
    _name, eps, why, reads = JOBS.get(j, JOBS["other"])
    cur, old = [], []
    for ep, sw in eps:
        if sw and sw in off and PAUSE_KIND.get(sw) == "call":
            old.append((ep, f"until {day}"))
        elif sw and sw in off:
            cur.append((ep, NOTE_STORED.get(sw, "")))
        else:
            cur.append((ep, ""))
    first = "" if own_since() else " Always served first."      # only on the first plan
    return cur + old, why.replace("{reads}", _reads(reads, off, day)).replace("{first}", first)


def job_text(j, off=None, day=None):
    """(name, [(endpoint, note)], text) of a job or a group as the judges' card shows it now. Without `off` / `day`
    the switches are read at this moment (longtail/paused.py)."""
    if off is None or day is None:
        o, d = paused_reads()
        off, day = (o if off is None else off), (d if day is None else day)
    if j in GROUPS:
        name, tail = GROUPS[j]
        eps, parts = [], []
        for m in [m for m, g in GROUP.items() if g == j]:
            e, why = _job(m, off, day)
            eps += e
            parts.append(f"{JOBS[m][0]}: {why}")
        return name, eps, " ".join(parts + [tail])
    eps, why = _job(j, off, day)
    why = why[:1].upper() + why[1:]
    if j in OWN and j not in GROUP:
        why += " " + OWN[j]
    return job_name(j), eps, why


def _stopped(off):
    """The switches of kind "call" that are off and that a job text names (liq is named nowhere)."""
    named = {sw for spec in JOBS.values() for part in (spec[1], spec[3]) for _x, sw in part if sw}
    return {sw for sw in off if PAUSE_KIND.get(sw) == "call"} & named


def api_page(lang="en"):
    from ui import public as P
    lang = "en" if lang == "en" else "hr"
    u = usage()
    u = grouped(u) if u else u
    head = (f"{CSS}<section class=ph1><div class=crumb><a href={PUB[lang]}>Graduation survival</a> / API usage</div>"
            "<h1>Where the CoinGecko API credits went</h1><p class=lead>Every call the Graduation Survival Tracker "
            "made to the CoinGecko on-chain API, counted by job and by day, next to the plan's monthly credit.</p></section>")
    if not u or not u["total"]:
        body = head + ("<div class=lt-fig><p style='margin:6px'>No API calls recorded yet. The counter starts with the "
                       "first collection run.</p></div>")
    else:
        k = u["key"]
        cards = [(_num(u["total"], "en"), "calls counted by the tracker")]
        own, date = u.get("own"), _date((u.get("own") or 0) + H_ZG, "en")
        if own:     # 22.12.: two plans, two counts, never one sum against one credit
            old, new = (sum(m.values()) for m in u["plans"])
            cards += [(_num(old, "en"), f"on the first plan (500,000 a month), until {date}"),
                      (_num(new, "en"), f"on MemeSonar's own smaller plan, since {date}")]
        elif k.get("monthly_call_credit"):
            used = k.get("current_total_monthly_calls")
            if used is not None:
                cards.append((_num(used, "en"), f"used this month (plan: {_num(k['monthly_call_credit'], 'en')})"))
                cards.append((_pct(used / k["monthly_call_credit"], "en"), "of the monthly credit"))
            if k.get("current_remaining_monthly_calls") is not None:
                cards.append((_num(k["current_remaining_monthly_calls"], "en"), "remaining this month"))
        tiles = "".join(f"<div><b>{esc(v)}</b><span>{esc(s)}</span></div>" for v, s in cards[:4])
        meta = []
        # 8.12. (H6): the plan's name only when it is one of CoinGecko's plan names ("Plan: Other" said nothing)
        if isinstance(k.get("plan"), str) and k["plan"].strip().lower() in KNOWN_PLANS:
            meta.append(f"Plan: {esc(k['plan'])}")
        if k.get("rate_limit_request_per_minute"):
            meta.append(f"rate limit {_num(k['rate_limit_request_per_minute'], 'en')} calls/min")
        if own:
            k, meta = {}, []
        src = f"Counted by the tracker; the plan changed on {date}" if own else "Plan numbers from the last hourly /key reading" if k else "No /key reading stored yet"
        off, day = paused_reads()   # 8.12. (A3): the texts follow lane F's switches at render time
        # 9.12. (LT2): the chart, its legend and the table draw the Graduation Survival 2 reads as one stack
        sj, sdays = stacked(u["jobs"]), [(d_, stacked(x_)) for d_, x_ in u["days"]]
        leg = "".join(f'<span><i style="background:{c}"></i>{esc(job_name(j))}</span>' for j, c in JOB_COLOR.items()
                      if sj.get(j))
        # 8.12. (audit ostalo-7): this card said the history goes "back to March 2025" while the survival page's
        # data window began on 1 Sep 2026: March 2025 is where the job is heading, the window is where it has got to
        data, _state = summary()
        first = ((data or {}).get("totals") or {}).get("first_ts")
        reach = f" So far the data reach back to {_date(first, 'en')}." if first else ""
        jobs = []
        for j, n in sorted(u["jobs"].items(), key=lambda x: -x[1]):
            name, eps, why = job_text(j, off, day)
            why += reach if j == "hist" else ""
            eps_html = "".join(f"<li><code>{esc(e)}</code>{' · ' + esc(note) if note else ''}</li>" for e, note in eps)
            jobs.append(f"<div><b><span class=lt-dot style='background:{JOB_COLOR.get(j, '#999')}'></span>{esc(name)}: "
                        f"{_num(n, 'en')} calls ({_pct(n / u['total'], 'en')})</b><span>{esc(why)}</span>"
                        f"<ul class=lt-eps>{eps_html}</ul></div>")
        below = (f'<p class=lt-note>Since {day} the collector no longer makes the reads marked "until {day}" '
                 "below, so days fall below the old daily target on purpose.</p>") if _stopped(off) else ""
        cols = [j for j in JOB_COLOR if sj.get(j)] + (["other"] if sj.get("other") else [])
        tg = u.get("targets") or {}
        trs = "".join(f"<tr><td>{esc(day)}</td>" + "".join(f"<td class=n>{_num(d.get(j, 0), 'en')}</td>" for j in cols)
                      + f"<td class=n><b>{_num(sum(d.values()), 'en')}</b></td>"
                      + f"<td class=n>{_num(tg[day], 'en') if tg.get(day) else '–'}</td></tr>"
                      for day, d in reversed(sdays))
        by = lambda ms: " · ".join(f"{m}: {_num(n, 'en')}" for m, n in sorted(ms.items()))  # noqa: E731
        months = by(u["month"]) if not own else (f"first plan {by(u['plans'][0]) or '–'}; own plan "
                                                 f"{by(u['plans'][1]) or '–'}")
        from event_calendar import http as HT
        uz = u.get("sample")      # 28.12.: a random part of the new graduations is followed (longtail/vlastiti.py)
        change = "" if not own else (
            f"<h2 id=own class=s>Since {date}: MemeSonar's own plan</h2><p class=lt-note>The first plan ended, and the "
            "collection moved to the CoinGecko plan MemeSonar pays for and shares with its other pages. It now makes at "
            f"most about {_num(HT.cg_tracker_cap(10 ** 9), 'en')} calls a day. New pump.fun graduations are listed from Solana itself, every one of them, "
            "and CoinGecko gives their prices: 30 pools in one call, minute candles of the first 6 hours for as many as fit in the day, the hourly "
            "week for a random part, day candles for the ones that live on. "
            + (_uz("CoinGecko [is|was] asked only for a random sample of them [kad], [dio]; the others [are|were] counted, at no call. ", uz, "en")
               if uz else "") + "First buyers and creators come from Solana; "
            "CoinGecko is asked for a creator only where the launchpad's own record names no person. "
            "Stopped on that day: older history, the coverage check, holder counts, the full trades of the first 30 "
            "minutes, and new letsbonk and bags graduations. The wallet research no longer asks CoinGecko: it reads the "
            "trades around pumps from Solana.</p>")
        pace = ("The live collector, which finds the new graduations, is served first and never waits. The other jobs "
                "share the rest, spread over the days, with the history of past graduations loaded at night.")
        before = ""
        if own:     # the first plan's rule in the past tense, then the rule of the own plan (event_calendar/http)
            pace = (f"Until {date} the live collector, which finds the new graduations, was served first and never "
                    "waited, and the other jobs shared the rest, with the history of past graduations loaded at night. "
                    "Since then the tracker stands behind MemeSonar's live jobs: it takes only what they leave, and "
                    "the first price of a new graduation comes before its other reads.")
            before = (f"<p class=lt-note>The jobs as they ran on the first plan, until {date}. The counts take in the "
                      "tracker's calls since then too.</p>")
        # 8.12. (H4): the source credit in the card's head; (H6, A3): no "paced to use the credit up to ...", the
        # pacing in two plain sentences without its rule, a sentence on why days now end under the target line
        body = (head + credit("en") + f"<div class=lt-hl>{tiles}</div><p class=lt-of>"
                f"{'. '.join([src] + ([' · '.join(meta)] if meta else []))}.</p>"
                f"<h2 id=daily class=s>Calls per day</h2><div class=lt-fig>{calls_svg(sdays, 'en', tg)}"
                f"<div class=lt-leg>{leg}" + ("<span><i style='background:none;border-top:2px dashed #0b1220;"
                                              "border-radius:0;height:0;width:14px;margin-bottom:3px'></i>daily target"
                                              "</span>" if tg else "") + f"</div></div>{below}"
                f"<p class=lt-note>By month: {months}.</p>{change}"
                f"<h2 id=pace class=s>How the credit is paced</h2><p class=lt-note>{pace}</p>"
                f"<h2 id=jobs class=s>What each job asked for and why</h2>{before}<div class=lt-m>{''.join(jobs)}</div>"
                f"<h2 id=table class=s>Daily table</h2><div class=tw><table class=lt><tr><th>Day (UTC)</th>"
                + "".join(f"<th class=n>{esc(job_name(j).split(' (')[0])}</th>" for j in cols)
                + f"<th class=n>Total</th><th class=n>Target</th></tr>{trs}</table></div>")
    body += ("<style>.lt-eps{margin:8px 0 0;padding-left:18px;font-size:13px;color:var(--mut)}.lt-eps code{font-size:12.5px;"
             "overflow-wrap:anywhere}</style>"
             "<p class=lt-note style='margin-top:14px'>Counts come from the tracker's own call counter (one count per "
             "request sent, retries included). The API key and request headers are never stored with the counts or "
             "shown.</p>"
             f"<p class=lt-cta><a href={PUB['en']}>← Graduation survival</a></p><p class=lt-disc>Data, not financial "
             "advice.</p>")
    return P._shell("en", "CoinGecko API usage of the Graduation Survival Tracker",
                    "Where the CoinGecko on-chain API calls of the Graduation Survival Tracker went: per job, per day and "
                    "against the plan's monthly credit.", API["en"], None, body, noindex=True)


# ---------- routing ---------------------------------------------------------------------------------------------------

def is_public(path):
    return path in (PUB["en"], PUB["hr"], API["en"])


def public_route(path):
    """fn() for a public Long Tail HTML path (ui/public.route), else None. SAMPLE is plain text with its own headers:
    run_ui answers it from sample_tsv() before ui/public.route."""
    if path in (PUB["en"], PUB["hr"]):
        lang = "en" if path == PUB["en"] else "hr"
        return lambda: survival_page(lang)
    if path == API["en"]:
        return lambda: api_page("en")
    return None

