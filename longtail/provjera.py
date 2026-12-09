"""Read-only counts on the tracker database for the owner (8.12.2026, H5 and H16): how many graduations have holder
shares and mint/freeze authority read straight from Solana, how complete each month of the history is, and the disk.
Since 9.12.2026 also the Graduation Survival 2 collection (item 9): the rows of each new table, life status, crash
rows and rugs, creators by source and PDA, wallet owners, the sellers tables, the capture hours, the kv markers of
those jobs and today's calls per job.

    python3 -m longtail.provjera [--db PATH] [--json]
    python3 /tmp/provjera.py [--db PATH] [--json]      (a pasted copy, run from the app directory)

Opens the database with mode=ro (never store.connect, which creates tables), writes nothing, makes no network call,
reads the wallet tables only to count them and prints counts only: no pool, token, name or address.
"""
import argparse
import calendar
import json
import os
import shutil
import sqlite3
import statistics
import sys
import threading
import time
from urllib.parse import quote

if __name__ == "__main__":   # the owner's run writes nothing, not even bytecode caches of the app's modules
    sys.dont_write_bytecode = True
if not __package__:   # a pasted copy run as a script: the app directory (cwd) holds ui/ and longtail/
    sys.path.insert(0, os.getcwd())

from longtail.analyze import first_per_token, is_grad  # noqa: E402
from ui.longtailpub import LAUNCHPADS, MIN_GROUP, _launchpad, db_path  # noqa: E402

TABLES = ("pools", "obs", "candles", "early_trades", "snipers")
LT2_TABLES = ("daily", "life", "crash", "creators", "wallet_kind", "capture", "crash_sellers", "seller_stats",
              "chain_cohort", "capture_days")      # the last two belong to the cohort module: counted when there
LT2_CALLS = ("life", "crash", "creator", "capture", "cohort", "dumpers", "sellers")
SYSTEM_PROGRAM = "11111111111111111111111111111111"
RPC, CG = "rpc@graduation", "coingecko@graduation"
CHUNK = 2000       # pools per statement: the read lock is held briefly, so the collector can commit in between
COUNT_CAP_S = 20   # a row count that runs longer stops and reports max(rowid) (the collector's writes wait up to 60 s)
SQL = ("SELECT p.rowid AS rid, p.*, EXISTS(SELECT 1 FROM candles c WHERE c.pool=p.pool AND c.ts>0) AS has_c, "
       "(SELECT c.o FROM candles c WHERE c.pool=p.pool AND c.ts>0 ORDER BY c.ts LIMIT 1) AS c_o, "
       "EXISTS(SELECT 1 FROM obs o WHERE o.pool=p.pool AND o.age_h IS NOT NULL) AS has_o "
       "FROM pools p WHERE p.rowid > ? ORDER BY p.rowid LIMIT ?")


def graduations(con):
    """The pools the page and analyze count as graduations (ui.longtailpub.pool_fates' rule), read in short chunks."""
    out, last = [], -(2 ** 63)
    while True:
        batch = con.execute(SQL, (last, CHUNK)).fetchall()
        if not batch:
            return first_per_token(out)
        last = batch[-1]["rid"]
        for r in batch:
            if r["has_c"] and r["created_ts"]:
                p0, pts = r["price0"] or r["c_o"], True
            else:
                p0, pts = r["price0"], bool(r["has_o"])
            if p0 and pts and is_grad(r["fdv0"] or p0 * 1e9):
                out.append({"token": r["token"], "created_ts": r["created_ts"], "first_seen_ts": r["first_seen_ts"],
                            "launchpad": _launchpad(r) or "other", "src": r["holders_src"], "mint": r["mint_auth"],
                            "freeze": r["freeze_auth"]})


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def _med(vals):
    return round(float(statistics.median(vals)), 1) if vals else None


def _span(rows):
    ts = [r["created_ts"] for r in rows]
    return (_day(min(ts)), _day(max(ts))) if ts else (None, None)


def _lp_counts(rows):
    rpc = [r for r in rows if r["src"] == RPC]
    auth = [r for r in rows if r["mint"] is not None]
    c = {"graduations": len(rows), "src_rpc": len(rpc), "src_coingecko": sum(r["src"] == CG for r in rows),
         "src_other": sum(r["src"] not in (None, RPC, CG) for r in rows), "src_null": sum(r["src"] is None for r in rows),
         "n_auth": len(auth), "n_rpc_holders": len(rpc),
         "overlap": sum(r["mint"] is not None and r["src"] == RPC for r in rows),
         "auth_set_in_n_auth": sum(bool(r["mint"] or r["freeze"]) for r in auth),
         "auth_set_in_rpc": sum(bool(r["mint"] or r["freeze"]) for r in rpc)}
    c["rpc_first"], c["rpc_last"] = _span(rpc)
    c["auth_first"], c["auth_last"] = _span(auth)
    return c


def counts(con, now=None):
    now = int(now or time.time())
    today = _day(now)
    allg = graduations(con)
    rows = [r for r in allg if r["created_ts"]]
    lps = [lp for lp in LAUNCHPADS if any(r["launchpad"] == lp for r in rows)]
    lps += sorted({r["launchpad"] for r in rows} - set(lps))
    out = {"min_group": MIN_GROUP, "today_utc": today, "no_created_ts": len(allg) - len(rows), "launchpads": {},
           "months": [], "days": [], "total": _lp_counts(rows)}
    per_day = {}   # (lp, day) -> graduations
    for r in rows:
        k = (r["launchpad"], _day(r["created_ts"]))
        per_day[k] = per_day.get(k, 0) + 1
    for lp in lps:
        mine = [r for r in rows if r["launchpad"] == lp]
        c = _lp_counts(mine)
        # pools the live collector saw being born: first seen within an hour of creation (jobs.live_deep's rule)
        live = [r["first_seen_ts"] for r in mine if r["first_seen_ts"] and r["first_seen_ts"] - r["created_ts"] < 3600]
        c["live_start"] = _day(min(live)) if live else None
        # whole days only: the start day of the live collector and today are partial
        c["live_median_per_day"] = _med([n for (l, d), n in per_day.items()
                                         if l == lp and c["live_start"] and c["live_start"] < d < today])
        out["launchpads"][lp] = c
        for m in sorted({d[:7] for (l, d) in per_day if l == lp}):
            days = [n for (l, d), n in per_day.items() if l == lp and d[:7] == m and d < today]
            med, live_med = _med(days), c["live_median_per_day"]
            whole = sum(f"{m}-{k:02d}" < today for k in range(1, calendar.monthrange(int(m[:4]), int(m[5:]))[1] + 1))
            out["months"].append({"month": m, "launchpad": lp, "graduations": sum(n for (l, d), n in per_day.items()
                                                                                  if l == lp and d[:7] == m),
                                  "days_with_any": len(days), "days_total": whole, "median_per_day": med,
                                  "share_of_live": round(med / live_med, 2) if med is not None and live_med else None})
    for k in range(59, -1, -1):   # every day, also the empty ones: a gap in the history shows as zeros
        d = _day(now - k * 86400)
        out["days"].append({"day": d, **{lp: per_day.get((lp, d), 0) for lp in lps}})
    return out


def _count(con, t):
    """(rows, False), or (max rowid, True: an upper bound) when the count runs longer than COUNT_CAP_S."""
    # COUNT(*) is one VM step that a progress handler cannot stop; sqlite3_interrupt from a timer thread does
    tm = threading.Timer(COUNT_CAP_S, con.interrupt)
    tm.start()
    try:
        return con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0], False
    except sqlite3.OperationalError as e:
        if "interrupted" not in str(e):
            raise
    finally:
        tm.cancel()
        tm.join()   # a late interrupt lands while no statement runs, and SQLite clears it at the next statement
    return con.execute(f"SELECT MAX(rowid) FROM {t}").fetchone()[0] or 0, True


def _capped(con, sql, args=()):
    """All rows of one statement, or None when it runs longer than COUNT_CAP_S (stopped like a slow count)."""
    tm = threading.Timer(COUNT_CAP_S, con.interrupt)
    tm.start()
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.OperationalError as e:
        if "interrupted" not in str(e):
            raise
        return None
    finally:
        tm.cancel()
        tm.join()


def _kv(con, key):
    try:
        r = con.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    except sqlite3.OperationalError:
        return None
    return r[0] if r else None


def _n(x):
    return int(x or 0)


def lt2(con, now=None):
    """Counts of the Graduation Survival 2 tables (None: the table is not there, or a count ran past COUNT_CAP_S)."""
    out = {"rows": {}, "rows_upper_bound": []}
    for t in LT2_TABLES:
        try:
            out["rows"][t], approx = _count(con, t)
        except sqlite3.OperationalError as e:
            if "no such table" not in str(e):
                raise
            out["rows"][t], approx = None, False
        if approx:
            out["rows_upper_bound"].append(t)
    have = {t for t, n in out["rows"].items() if n is not None}
    if "life" in have:
        r = _capped(con, "SELECT COALESCE(status, ''), COUNT(*) FROM life GROUP BY 1 ORDER BY 1")
        out["life_status"] = None if r is None else {k or "none": n for k, n in r}
    if "crash" in have:
        r = _capped(con, "SELECT COUNT(*), SUM(n_min > 0), SUM(n_min = 0 OR n_min IS NULL), "
                         "SUM(n_min > 0 AND crash = 0), SUM(n_min > 0 AND crash = 1), "
                         "SUM(n_min > 0 AND crash = 1 AND crash_min <= 29) FROM crash")
        out["crash"] = None if r is None else dict(zip(
            ("rows", "read", "no_minutes", "no_rug", "rugs", "rugs_by_minute_29"), (_n(x) for x in r[0])))
    if "creators" in have:
        r = _capped(con, "SELECT src, COUNT(*), SUM(creator != ''), SUM(creator != '' AND pda = 1) FROM creators "
                         "GROUP BY src ORDER BY src")
        out["creators"] = None if r is None else {
            src: {"tokens": _n(a), "with_creator": _n(b), "pda": _n(c)} for src, a, b, c in r}
        # the page's creator of a token: 'gt' when it has one, else 'curve' when it is not a PDA (creators.preferred)
        r = _capped(con, "SELECT creator, COUNT(*) FROM (SELECT token, creator FROM creators WHERE src = 'gt' AND "
                         "creator != '' UNION ALL SELECT c.token, c.creator FROM creators c WHERE c.src = 'curve' "
                         "AND c.creator != '' AND c.pda = 0 AND NOT EXISTS (SELECT 1 FROM creators g WHERE "
                         "g.token = c.token AND g.src = 'gt' AND g.creator != '')) GROUP BY creator")
        out["creators_with_2_or_more"] = None if r is None else sum(n >= 2 for _c, n in r)
        out["creators_tokens_named"] = None if r is None else sum(n for _c, n in r)
    out["gt_pass_stopped"] = (_kv(con, "creator:gt_stopped") or "0") != "0"
    if "wallet_kind" in have:
        r = _capped(con, "SELECT SUM(owner = ?), SUM(owner = ''), SUM(owner = 'invalid'), "
                         "SUM(owner NOT IN (?, '', 'invalid')), SUM(executable = 1) FROM wallet_kind",
                    (SYSTEM_PROGRAM, SYSTEM_PROGRAM))
        out["wallet_kind"] = None if r is None else dict(zip(
            ("system_program", "no_account", "invalid", "other_owner", "executable"), (_n(x) for x in r[0])))
    if "crash_sellers" in have:
        r = _capped(con, "SELECT win, src, COUNT(DISTINCT pool), COUNT(*) FROM crash_sellers GROUP BY win, src "
                         "ORDER BY win, src")
        out["crash_sellers"] = None if r is None else {f"{w}/{s}": {"pools": p, "rows": n} for w, s, p, n in r}
    if "seller_stats" in have:
        r = _capped(con, "SELECT COUNT(*), SUM(rugs_window >= 1), SUM(rugs_window >= 2), SUM(pools_sold >= 2) "
                         "FROM seller_stats")
        out["seller_stats"] = None if r is None else dict(zip(
            ("wallets", "rugs_window_1_or_more", "rugs_window_2_or_more", "pools_sold_2_or_more"),
            (_n(x) for x in r[0])))
    if "capture" in have:
        r = _capped(con, "SELECT COUNT(DISTINCT hour_ts), COUNT(DISTINCT dex), MIN(hour_ts), MAX(hour_ts) FROM capture")
        if r is not None:
            h, d, lo, hi = r[0]
            out["capture"] = {"hours": _n(h), "dexes": _n(d), "first_hour": _day(lo) if lo else None,
                              "last_hour": _day(hi) if hi else None}
    last = _kv(con, "sellers:last")
    try:
        last = json.loads(last) if last else None
    except ValueError:
        last = None
    if isinstance(last, dict):
        last = {k: v for k, v in last.items() if isinstance(v, (int, float))}    # numbers only
    out["sellers_last"] = last if isinstance(last, dict) else None
    out["sellers_night"] = _kv(con, "sellers:night")
    out["backfill_done"] = _kv(con, "lt2:backfill_done")
    today = _day(int(now or time.time()))
    try:
        out["calls_today"] = {j: n for j, n in con.execute(
            f"SELECT job, SUM(n) FROM calls WHERE day = ? AND job IN ({','.join('?' * len(LT2_CALLS))}) GROUP BY job "
            "ORDER BY job", (today, *LT2_CALLS))}
    except sqlite3.OperationalError:
        out["calls_today"] = None
    return out


def disk(con, db):
    out = {"db_bytes": os.path.getsize(db), "wal_bytes": os.path.getsize(db + "-wal") if os.path.exists(db + "-wal") else 0,
           "rows": {}, "rows_upper_bound": []}
    for t in TABLES:
        try:
            out["rows"][t], approx = _count(con, t)
        except sqlite3.OperationalError as e:
            if "no such table" not in str(e):
                raise
            out["rows"][t], approx = None, False
        if approx:
            out["rows_upper_bound"].append(t)
    u = shutil.disk_usage(os.path.dirname(os.path.abspath(db)))
    out["free_bytes"], out["total_bytes"] = u.free, u.total
    return out


def _v(x):
    return "-" if x is None else x


def text(res):
    t, k, lines = res["total"], res["disk"], []
    lines.append(f"Graduations in the analysis: {t['graduations']} (page minimum group {res['min_group']}; "
                 f"left out without a creation time: {res['no_created_ts']})")
    lines.append(f"n_auth (mint_auth read from RPC): {t['n_auth']}, created {_v(t['auth_first'])} .. {_v(t['auth_last'])}")
    lines.append(f"n_rpc_holders (holders_src={RPC}): {t['n_rpc_holders']}, created {_v(t['rpc_first'])} .. "
                 f"{_v(t['rpc_last'])}   overlap: {t['overlap']}")
    lines += ["", "launchpad  grads  src_rpc  src_cg  other  null  n_auth  n_rpc  overlap  set|auth  set|rpc  "
                  "rpc_first   rpc_last    live_start  live_med/day"]
    for lp, c in list(res["launchpads"].items()) + [("ALL", t)]:
        lines.append(f"{lp:<10} {c['graduations']:>5}  {c['src_rpc']:>7}  {c['src_coingecko']:>6}  {c['src_other']:>5}  "
                     f"{c['src_null']:>4}  {c['n_auth']:>6}  {c['n_rpc_holders']:>5}  {c['overlap']:>7}  "
                     f"{c['auth_set_in_n_auth']:>8}  {c['auth_set_in_rpc']:>7}  {_v(c['rpc_first']):<10}  "
                     f"{_v(c['rpc_last']):<10}  {_v(c.get('live_start')):<10}  {_v(c.get('live_median_per_day'))}")
    lines += ["", "month    launchpad  grads  days  of  median/day  share_of_live  (whole UTC days; today left out)"]
    for m in res["months"]:
        lines.append(f"{m['month']}  {m['launchpad']:<10} {m['graduations']:>5}  {m['days_with_any']:>4}  "
                     f"{m['days_total']:>2}  {_v(m['median_per_day']):>10}  {_v(m['share_of_live']):>13}")
    lps = list(res["launchpads"])
    lines += ["", "day (UTC, last 60)  " + "  ".join(f"{lp:>9}" for lp in lps)]
    for d in res["days"]:
        lines.append(f"{d['day']:<19}  " + "  ".join(f"{d[lp]:>9}" for lp in lps))
    gb = {x: f"{k[x + '_bytes'] / 1e9:.2f} GB" for x in ("db", "wal", "free", "total")}
    lines += ["", f"disk: db {gb['db']}, wal {gb['wal']}, free {gb['free']} of {gb['total']}",
              "rows: " + ", ".join(f"{t_}={'<=' if t_ in k['rows_upper_bound'] else ''}{_v(n)}"
                                   for t_, n in k["rows"].items())]
    if res.get("lt2"):
        lines += [""] + lt2_text(res["lt2"])
    return "\n".join(lines)


def _kv_line(d):
    return "-" if d is None else ", ".join(f"{k} {v}" for k, v in d.items()) or "none"


def lt2_text(g):
    """The Graduation Survival 2 part of the text output: counts only."""
    rows = ", ".join(f"{t}={'<=' if t in g['rows_upper_bound'] else ''}{_v(n)}" for t, n in g["rows"].items())
    lines = ["Graduation Survival 2 collection", f"rows: {rows}"]
    if "life_status" in g:
        lines.append(f"life status: {_kv_line(g['life_status'])}")
    if "crash" in g:
        lines.append(f"crash: {_kv_line(g['crash'])}")
    if "creators" in g:
        per = "; ".join(f"{src}: {c['tokens']} tokens, {c['with_creator']} with a creator, {c['pda']} PDA"
                        for src, c in (g["creators"] or {}).items()) or "none"
        lines.append(f"creators: {per}; creators with 2 or more graduations: {_v(g.get('creators_with_2_or_more'))}")
    lines.append(f"GT creator pass stopped: {'yes' if g['gt_pass_stopped'] else 'no'}")
    if "wallet_kind" in g:
        lines.append(f"wallet owners: {_kv_line(g['wallet_kind'])}")
    if "crash_sellers" in g:
        per = "; ".join(f"{k}: {v['pools']} pools, {v['rows']} rows" for k, v in (g["crash_sellers"] or {}).items())
        lines.append(f"crash_sellers: {per or 'none'}")
    if "seller_stats" in g:
        lines.append(f"seller_stats: {_kv_line(g['seller_stats'])}")
    if "capture" in g:
        lines.append(f"capture: {_kv_line(g['capture'])}")
    lines.append(f"sellers pass: last {_kv_line(g['sellers_last'])}; night {_v(g['sellers_night'])}")
    lines.append(f"backfill done: {_v(g['backfill_done'])}; calls today (UTC): {_kv_line(g['calls_today'])}")
    return lines


def main(argv=None, now=None):
    ap = argparse.ArgumentParser(description="Read-only counts on the survival tracker database.")
    ap.add_argument("--db", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    db = a.db or db_path()
    if not os.path.isfile(db) or not os.path.getsize(db):
        print(f"no database at {db}")
        return 1
    con = None
    try:
        con = sqlite3.connect(f"file:{quote(os.path.abspath(db))}?mode=ro", uri=True, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only=1")
        res = counts(con, now)
        res["disk"] = disk(con, db)
        res["lt2"] = lt2(con, now)
    except sqlite3.DatabaseError as e:
        if "locked" in str(e) or "busy" in str(e):
            print("busy, try again")
            return 3
        print(f"database error: {e}")
        return 2
    finally:
        if con is not None:
            con.close()
    print(json.dumps(res, indent=1, sort_keys=True) if a.json else text(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
