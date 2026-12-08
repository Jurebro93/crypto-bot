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
import importlib
import inspect
import json
import math
import os
import re
import sqlite3
import statistics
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
GROUPS = {"research": ("Other MemeSonar research (not part of this entry)",
                       "Both use the same key; nothing of either is shown on these pages.")}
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
    sn = {r["pool"]: r for r in _q(con, "SELECT pool, top5_buy_share, sold_30m_share, n_buyers FROM snipers "
                                        "WHERE n_trades > 0")}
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
    except Exception as e:  # noqa: BLE001 - no block; every other key of compute() is already there
        print(f"longtailpub: lt2.compute: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def _cache_file(path):
    return os.path.join(os.path.dirname(path) or ".", "ui_survival.json")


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
            _mem.update(t=time.time(), data=data, db=path)
        if data:
            try:
                tmp = _cache_file(path) + ".tmp"
                with open(tmp, "w") as f:
                    json.dump(data, f)
                os.replace(tmp, _cache_file(path))
            except OSError:
                pass
    except Exception as e:  # noqa: BLE001
        print(f"longtailpub: {type(e).__name__}: {e}"[:200], flush=True)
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
        n = (_q(con, "SELECT COUNT(*) FROM pools") or [[0]])[0][0]
    finally:
        con.close()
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
SAMPLE_LOOKBACK = 14      # past days tried when the newest old-enough day has no row of a known launchpad
SAMPLE_UNAVAILABLE = b"The sample list is not available right now, please try again later.\n"
_sample_lock = threading.Lock()
_sample_mem = {"t": 0.0, "db": None, "body": None}


def sample_text(path=None, now=None):
    """The list text (comment line + export_list) for the newest UTC day whose graduations are all at least
    SAMPLE_MIN_AGE_D days old and that has rows; None when the store is missing, empty or has no such day."""
    from longtail import sample as S   # not at import: longtail/sample.py imports this module
    now = int(now if now is not None else time.time())
    con = _ro(path or db_path())
    if con is None:
        return None
    try:
        # the start of the UTC day that holds now - 9 days: a day that ends at or before it is wholly old enough
        limit = (now - SAMPLE_MIN_AGE_D * 86400) // 86400 * 86400
        for _ in range(SAMPLE_LOOKBACK):
            r = _q(con, "SELECT MAX(created_ts) FROM pools WHERE created_ts < ?", limit)
            if not r or r[0][0] is None:
                return None
            start = int(r[0][0]) // 86400 * 86400
            day = time.strftime("%Y-%m-%d", time.gmtime(start))
            text = S.export_list(con, day, cap=SAMPLE_CAP, now=now)
            n = sum(1 for ln in text.splitlines() if ln and not ln.startswith("#"))
            if n:
                return (f"# MemeSonar graduation survival sample: graduations recorded on {day} UTC, {n} pools; "
                        "public on-chain identifiers only\n" + text)
            limit = start
        return None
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


def usage():
    """{"days": [(day, {job: n})], "jobs": {job: n}, "total", "month": {YYYY-MM: n}, "key": {...}} or None."""
    con = _ro()
    if con is None:
        return None
    try:
        rows = _q(con, "SELECT day, job, n FROM calls ORDER BY day")
        key = key_reading(con)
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
            "targets": targets}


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

T = {
    "en": dict(
        title="Graduation survival: pump.fun, letsbonk and bags tokens after bonding",
        desc="How many Solana launchpad tokens are still alive 1 hour, 6 hours, 1 day, 3 days and 7 days after they "
             "graduate from the bonding curve, measured on every graduation.",
        crumb="Tools", h1="What happens to tokens after they graduate?",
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
             "alive do not bias the numbers. Past windows are loaded including dead pools (no survivorship bias)."),
            ("Data window", "{w}"),
            # 8.12. (HK-KARTICA): {src} follows lane F's switches (SRC_READS, _reads), like the judges' card
            ("Source", "CoinGecko on-chain API (GeckoTerminal): {src} Solana RPC for mint and freeze authority."),
        ],
        window="Graduations from {a} to {b} (UTC), {n} tokens. Numbers recomputed {t}.",
        api_link="Where the CoinGecko API credits went", disc="Data, not financial advice.",
        empty="Data is being collected. The first graduations appear here as soon as the tracker has followed them.",
        computing="The numbers are being computed. Reload the page in a minute.",
        hack="Built for the CoinGecko x Superteam Long Tail hackathon.",
        credit="Powered by CoinGecko API",
        # 8.12. (HK-UZORAK, H18): the fourth tile was "CoinGecko API calls used", a number for the judges, not for a
        # trader; the call count stays on the judges' card, linked under the tiles
        tot=("graduations tracked", "launchpads", "months covered", "data window"),
        tot_of="{a} to {b} · {m} with minute candles of the first 6 h · {s} with every trade of the first 30 min",
        mo_h="Survival by graduation month", mo_p="Share still alive after 24 hours and after 7 days, per launchpad and "
        "the month it graduated (Kaplan-Meier, same death rule). A point is drawn once a month has {k} or more "
        "graduations of that launchpad that are old enough for it (24 hours, 7 days); until then the table shows a "
        "dash. Hover for the sample size.",
        mo_24="Alive after 24 h", mo_7="Alive after 7 days", mo_m="Month", mo_cell="24 h / 7 d (n)",
        mo_part="Older months are a partial sample, still being filled at night; compare months with care.",
        f30_h="First 30 minutes", f30_p="For graduations whose first 30 minutes of trades we could read (from the "
        "moment the pool opened), survival split by how concentrated the first buyers were and by how many of the "
        "earliest buyers sold within 30 minutes. A group is shown once it has {k} or more tokens.",
        f30_g={"lt30": "under 30%", "30to60": "30-60%", "ge60": "60% or more"},
        # 8.12. (HK-UZORAK, H16a): what the section covers, and the same days without the split to compare with
        f30_win="This section covers only graduations from {a} to {b}: CoinGecko returns a pool's trades for about "
        "the last 30 days, so older graduations have no read of their first 30 minutes.",
        f30_all="All graduations of the same days",
        # 8.12. (HK-PLUS-ULAZI): the way into the token check from the first screen and from every live row
        ck_label="Just graduated? Check a token", ck_ph="Token address (mint)", ck_btn="Check", ck_row="check",
        ck_row_t="Check {name}",
    ),
    "hr": dict(
        title="Preživljavanje nakon bondanja: pump.fun, letsbonk i bags tokeni",
        desc="Koliko Solana launchpad tokena je još živo 1 sat, 6 sati, 1 dan, 3 dana i 7 dana nakon što izađu s "
             "bonding krivulje, izmjereno na svakom bondanju.",
        crumb="Alati", h1="Što se dogodi s tokenima nakon bondanja?",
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
             "su još živi ne iskrivljuju brojke. Prošli periodi učitani su zajedno s mrtvim poolovima (bez pristranosti "
             "preživjelih)."),
            ("Razdoblje podataka", "{w}"),
            ("Izvor", "CoinGecko on-chain API (GeckoTerminal): {src} Solana RPC za mint i freeze ovlasti."),
        ],
        window="Bondanja od {a} do {b} (UTC), {n} tokena. Brojke izračunate {t}.",
        api_link="Na što su potrošeni CoinGecko API krediti", disc="Podaci, ne financijski savjet.",
        empty="Podaci se skupljaju. Prva bondanja pojavit će se ovdje čim ih tracker isprati.",
        computing="Brojke se računaju. Osvježi stranicu za minutu.",
        hack="Napravljeno za CoinGecko x Superteam Long Tail hackathon.",
        credit="Powered by CoinGecko API",   # the brand phrase stays in English (attribution guide)
        tot=("praćenih bondanja", "launchpada", "obuhvaćenih mjeseci", "razdoblje podataka"),
        tot_of="{a} – {b} · {m} s minutnim svijećama prvih 6 h · {s} sa svim tradeovima prvih 30 min",
        mo_h="Preživljavanje po mjesecu bondanja", mo_p="Udio još živih nakon 24 sata i nakon 7 dana, po launchpadu i "
        "mjesecu bondanja (Kaplan-Meier, isto pravilo smrti). Točka se crta kad mjesec ima {k} ili više bondanja tog "
        "launchpada koja su dovoljno stara za nju (24 sata, 7 dana); dotad u tablici stoji crtica. Zadrži pokazivač "
        "za veličinu uzorka.",
        mo_24="Živo nakon 24 h", mo_7="Živo nakon 7 dana", mo_m="Mjesec", mo_cell="24 h / 7 d (n)",
        mo_part="Stariji mjeseci su djelomičan uzorak koji se još dopunjuje noću; mjesece uspoređuj oprezno.",
        f30_h="Prvih 30 minuta", f30_p="Za bondanja čije smo tradeove prvih 30 minuta mogli pročitati (od otvaranja "
        "poola), preživljavanje po tome koliko su prvi kupci bili koncentrirani i koliko je najranijih kupaca prodalo "
        "unutar 30 minuta. Skupina se prikazuje kad ima {k} ili više tokena.",
        f30_g={"lt30": "ispod 30 %", "30to60": "30–60 %", "ge60": "60 % ili više"},
        f30_win="Ovaj odjeljak obuhvaća samo bondanja od {a} do {b}: CoinGecko vraća tradeove poola za otprilike "
        "zadnjih 30 dana, pa starija bondanja nemaju čitanje prvih 30 minuta.",
        f30_all="Sva bondanja istih dana",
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

CSS = """<style>
.lt-hl{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:4px 0 10px}
.lt-hl div{border:1px solid var(--line);border-radius:18px;padding:16px 16px 14px;background:#fff;min-width:0}
.lt-hl b{display:block;font-size:clamp(26px,4vw,36px);letter-spacing:-.03em;font-weight:800;line-height:1.05;
font-variant-numeric:tabular-nums}.lt-hl span{display:block;color:var(--fg);font-size:14.5px;margin-top:6px}
.lt-of{color:var(--mut);font-size:13.5px;margin:0 0 8px}.lt-of a{color:var(--acc)}
.lt-fig{border:1px solid var(--line);border-radius:18px;background:#fff;padding:14px 12px 10px;margin:0 0 10px}
.lt-fig svg{display:block;width:100%;height:auto}.lt-fig text{font:12px Inter,system-ui,sans-serif;fill:#5b6474}
.lt-fig .gl{stroke:#eef0f5}.lt-fig .ax{stroke:#c9cfdb}.lt-fig text.lb{fill:#0b1220;font-weight:600}
.lt-fig text tspan.tg{font-size:11px;font-weight:500;fill:#5b6474}
.lt-leg{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13.5px;color:var(--fg);margin:6px 4px 2px}
.lt-leg i{display:inline-block;width:12px;height:12px;border-radius:3px;margin:0 6px -1px 0}
.lt-note{color:var(--mut);font-size:13.5px;margin:4px 0 0}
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
table.lt td.lt-tok{overflow-wrap:normal}.lt-lpm{display:none}.lt-lpc{white-space:nowrap}
.lt-tot b{font-size:clamp(22px,3.4vw,30px)}.lt-sm{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.lt-sm .lt-leg{grid-column:1/-1}.lt-det{margin:6px 0 0}.lt-det summary{cursor:pointer;color:var(--acc);font-size:14px}
.lt-ck{margin:14px 0 2px;max-width:640px}.lt-ck label{display:block;font-weight:650;margin:0 0 6px}
.lt-ck span{display:flex;gap:8px}.lt-ck input{flex:1 1 auto;min-width:0;font-size:16px;padding:10px 12px;
border:1px solid var(--line);border-radius:12px;box-sizing:border-box;font-family:ui-monospace,Menlo,monospace}
.lt-ck button{flex:0 0 auto;font-size:16px;padding:10px 18px;border:0;border-radius:12px;background:var(--acc);
color:#fff;font-weight:650;cursor:pointer}
.lt-ckl{font-size:12.5px;margin-left:6px;color:var(--acc);white-space:nowrap}
@media(max-width:860px){.lt-hl{grid-template-columns:1fr 1fr}.lt-sn,.lt-m,.lt-sm{grid-template-columns:1fr}}
@media(max-width:520px){.lt-row{grid-template-columns:1fr}.lt-hl div{padding:14px 12px}
table.lt td,table.lt th{padding:9px 8px;font-size:13.5px}.lt-fig{padding:10px 6px 8px}
.lt-fig text{font-size:21px}.lt-fig text tspan.tg{font-size:18px}.lt-sm text{font-size:12px}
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
            f"{esc(t['mo_p'].format(k=MIN_GROUP))}</p>{part}"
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


def first30_html(d, lang):
    t, f = T[lang], d.get("first30") or {}
    head = (f"<h2 id=snipers class=s>{t['f30_h']}</h2><p class=lt-note style='margin-bottom:10px'>"
            f"{esc(t['f30_p'].format(k=MIN_GROUP))}</p>")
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
    if boxes:
        # 8.12. (H16a): the days the section covers, and every graduation of those days as the row to compare with;
        # a copy computed before this version has neither and shows the section as before
        win, cmp_ = d.get("first30_win"), d.get("first30_all")
        if win and cmp_:
            say = t["f30_win"].format(a=_date(win[0], lang), b=_date(win[1], lang))
            head += (f"<p class=lt-note style='margin-bottom:10px'>{esc(say)}</p>"
                     f"<div class='lt-fig lt-bars'>{_f30_row(t['f30_all'], cmp_, lang)}</div>")
        return head + f"<div class=lt-sn>{''.join(boxes)}</div>"
    return head + f"<p class=lt-note>{esc(t['sn_none'].format(n=_num(d.get('n_snipers', 0), lang)))}</p>"


def _short(v):
    return f"{v / 1000:g}k" if v >= 1000 else f"{v:g}"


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


def survival_page(lang, now=None):
    from ui import public as P
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    now = now or time.time()
    d, state = summary()
    tools = "/best-crypto-tools" if lang == "en" else "/hr/najbolji-kripto-alati"
    # 8.12. (HK-PLUS-ULAZI): the token check page is reached from here (and from /hackathon): a form under the title,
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
    head = (f"{CSS}<section class=ph1><div class=crumb><a href={tools}>{t['crumb']}</a> / Long Tail</div>"
            f"<h1>{t['h1']}</h1><p class=lead>{t['lead']}</p>{form}</section>")
    check = "Check a bonded token" if lang == "en" else "Provjeri bondani token"
    foot = ((f"<p class=lt-cta><a href={ck}>{check} →</a></p>" if ck else "")
            + f"<p class=lt-cta><a href={'/hackathon' if lang == 'en' else '/hr/hackathon'}>Hackathon →</a></p>"   # 8.12.
            f"<p class=lt-cta><a href={API['en']}>{t['api_link']} →</a></p>"
            f"<p class=lt-disc>{t['disc']}</p><p class=lt-note>{t['hack']}</p>")
    if not d:
        msg = t["computing"] if state == "computing" else t["empty"]
        body = head + f"<div class=lt-fig><p style='margin:6px'>{esc(msg)}</p></div>" + _method(lang, None) + foot
        return P._shell(lang, t["title"], t["desc"], PUB["en"], PUB["hr"], body, noindex=True)
    lps = [(lp, d["launchpads"][lp]) for lp in LAUNCHPADS if lp in d["launchpads"]]
    parts = [head, totals_html(d, lang)]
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
    live = []
    shown = d["latest"][:25]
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
        b58 = bool(re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", p["pool"] or ""))
        url = f"https://www.geckoterminal.com/solana/pools/{p['pool']}" if b58 else ""
        cell = f'<a href="{url}" rel="nofollow noopener" target=_blank>{name}</a>' if url else name
        if seen[(p["name"] or "?")[:40]] > 1 and p.get("pool"):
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
        live.append(f'<tr><td class=lt-tok>{cell}{fold}</td><td class=lt-lpc>{lp}</td><td class="n lt-lpc">{ago}</td>'
                    f'<td>{st}</td><td class=n>{_usd(p["fdv_now"])}</td>'
                    f'<td class=n>{p["peak_x"]:.1f}x</td><td class=n>{_usd(p["fdv0"])}</td></tr>')
    if live:
        upd = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(d["computed"]))
        parts.append(f"<h2 id=latest class=s>{t['live_h']}</h2><p class=lt-note style='margin-bottom:10px'>"
                     f"{t['live_p'].format(t=upd)}</p><div class=tw><table class='lt lt-live'><tr><th>{t['token']}</th>"
                     f"<th class=lt-lpc>{t['lp']}</th><th class='n lt-lpc'>{t['age']}</th><th>{t['status']}</th>"
                     f"<th class=n>{t['fdvn']}</th><th class=n>{t['peak']}</th><th class=n>{t['fdv0']}</th></tr>"
                     f"{''.join(live)}</table></div>"
                     f"{credit(lang)}")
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
             "curve), {reads}. Always served first.",
             [("sniper reads of the first 30 minutes", None), ("minute candles", None), ("second candles", "seconds"),
              ("holder counts", "holders"), ("trending", "trending")]),
    "hist": ("History (night window)",
             [("/onchain/pools/megafilter (one creation hour at a time, dead pools included)", None),
              ("/onchain/networks/solana/pools/{pool}/ohlcv/hour (the 7-day path)", None)],
             "Past graduations of all three launchpads with full 7-day paths, loaded hour by hour backwards in time, "
             "so the curve has no survivorship bias and every month has its own cohort. A launchpad that had no "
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
OWN = {"wallet": "Used in MemeSonar's wallet research, never shown here.", "makro": "It uses the same key."}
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
    return cur + old, why.replace("{reads}", _reads(reads, off, day))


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
        if k.get("monthly_call_credit"):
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
        src = "Plan numbers from the last hourly /key reading" if k else "No /key reading stored yet"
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
        months = " · ".join(f"{m}: {_num(n, 'en')}" for m, n in sorted(u["month"].items()))
        # 8.12. (H4): the source credit in the card's head; (H6, A3): no "paced to use the credit up to ...", the
        # pacing in two plain sentences without its rule, a sentence on why days now end under the target line
        body = (head + credit("en") + f"<div class=lt-hl>{tiles}</div><p class=lt-of>"
                f"{'. '.join([src] + ([' · '.join(meta)] if meta else []))}.</p>"
                f"<h2 id=daily class=s>Calls per day</h2><div class=lt-fig>{calls_svg(sdays, 'en', tg)}"
                f"<div class=lt-leg>{leg}" + ("<span><i style='background:none;border-top:2px dashed #0b1220;"
                                              "border-radius:0;height:0;width:14px;margin-bottom:3px'></i>daily target"
                                              "</span>" if tg else "") + f"</div></div>{below}"
                f"<p class=lt-note>By month: {months}.</p>"
                "<h2 id=pace class=s>How the credit is paced</h2><p class=lt-note>The live collector, which finds the "
                "new graduations, is served first and never waits. The other jobs share the rest, spread over the "
                "days, with the history of past graduations loaded at night.</p>"
                f"<h2 id=jobs class=s>What each job asked for and why</h2><div class=lt-m>{''.join(jobs)}</div>"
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

