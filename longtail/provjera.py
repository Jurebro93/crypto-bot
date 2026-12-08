"""Read-only counts on the tracker database for the owner (8.12.2026, H5 and H16): how many graduations have holder
shares and mint/freeze authority read straight from Solana, how complete each month of the history is, and the disk.

    python3 -m longtail.provjera [--db PATH] [--json]
    python3 /tmp/provjera.py [--db PATH] [--json]      (a pasted copy, run from the app directory)

Opens the database with mode=ro (never store.connect, which creates tables), writes nothing, makes no network call,
reads no wallet table and prints counts only: no pool, token, name or address.
"""
import argparse
import json
import os
import shutil
import sqlite3
import statistics
import sys
import time

if not __package__:   # a pasted copy run as a script: the app directory (cwd) holds ui/ and longtail/
    sys.path.insert(0, os.getcwd())

from longtail.analyze import first_per_token, is_grad  # noqa: E402
from ui.longtailpub import LAUNCHPADS, MIN_GROUP, _launchpad, db_path  # noqa: E402

TABLES = ("pools", "obs", "candles", "early_trades", "snipers")
RPC, CG = "rpc@graduation", "coingecko@graduation"
SQL = ("SELECT p.*, EXISTS(SELECT 1 FROM candles c WHERE c.pool=p.pool AND c.ts>0) AS has_c, "
       "(SELECT c.o FROM candles c WHERE c.pool=p.pool AND c.ts>0 ORDER BY c.ts LIMIT 1) AS c_o, "
       "EXISTS(SELECT 1 FROM obs o WHERE o.pool=p.pool AND o.age_h IS NOT NULL) AS has_o FROM pools p")


def graduations(con):
    """The pools the page and analyze count as graduations (ui.longtailpub.pool_fates' rule), read in one pass."""
    out = []
    for r in con.execute(SQL):
        if r["has_c"] and r["created_ts"]:
            p0, pts = r["price0"] or r["c_o"], True
        else:
            p0, pts = r["price0"], bool(r["has_o"])
        if not (p0 and pts and is_grad(r["fdv0"] or p0 * 1e9)):
            continue
        out.append({"token": r["token"], "created_ts": r["created_ts"], "first_seen_ts": r["first_seen_ts"],
                    "launchpad": _launchpad(r) or "other", "src": r["holders_src"], "mint": r["mint_auth"],
                    "freeze": r["freeze_auth"]})
    return first_per_token(out)


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def _med(vals):
    return round(float(statistics.median(vals)), 1) if vals else None


def _lp_counts(rows):
    rpc = [r for r in rows if r["src"] == RPC]
    auth = [r for r in rows if r["mint"] is not None]
    return {"graduations": len(rows), "src_rpc": len(rpc), "src_coingecko": sum(r["src"] == CG for r in rows),
            "src_other": sum(r["src"] not in (None, RPC, CG) for r in rows), "src_null": sum(r["src"] is None for r in rows),
            "n_auth": len(auth), "n_rpc_holders": len(rpc),
            "overlap": sum(r["mint"] is not None and r["src"] == RPC for r in rows),
            "auth_set_in_n_auth": sum(bool(r["mint"] or r["freeze"]) for r in auth),
            "auth_set_in_rpc": sum(bool(r["mint"] or r["freeze"]) for r in rpc),
            "rpc_first": _day(min(r["created_ts"] for r in rpc)) if rpc else None,
            "rpc_last": _day(max(r["created_ts"] for r in rpc)) if rpc else None}


def counts(con, now=None):
    now = int(now or time.time())
    today = _day(now)
    rows = [r for r in graduations(con) if r["created_ts"]]
    lps = [lp for lp in LAUNCHPADS if any(r["launchpad"] == lp for r in rows)]
    lps += sorted({r["launchpad"] for r in rows} - set(lps))
    out = {"min_group": MIN_GROUP, "today_utc": today, "launchpads": {}, "months": [], "days": []}
    out["total"] = _lp_counts(rows)
    per_day = {}   # (lp, day) -> graduations
    for r in rows:
        k = (r["launchpad"], _day(r["created_ts"]))
        per_day[k] = per_day.get(k, 0) + 1
    for lp in lps:
        mine = [r for r in rows if r["launchpad"] == lp]
        c = _lp_counts(mine)
        live = [r["first_seen_ts"] for r in mine if r["first_seen_ts"] and 0 <= r["first_seen_ts"] - r["created_ts"] <= 3600]
        c["live_start"] = _day(min(live)) if live else None
        # whole days only: the start day of the live collector and today are partial
        c["live_median_per_day"] = _med([n for (l, d), n in per_day.items()
                                         if l == lp and c["live_start"] and c["live_start"] < d < today])
        out["launchpads"][lp] = c
        for m in sorted({d[:7] for (l, d) in per_day if l == lp}):
            days = [n for (l, d), n in per_day.items() if l == lp and d[:7] == m and d < today]
            med = _med(days)
            live_med = c["live_median_per_day"]
            out["months"].append({"month": m, "launchpad": lp, "graduations": sum(n for (l, d), n in per_day.items()
                                                                                  if l == lp and d[:7] == m),
                                  "days_with_any": len(days), "median_per_day": med,
                                  "share_of_live": round(med / live_med, 2) if med is not None and live_med else None})
    for k in range(59, -1, -1):
        d = _day(now - k * 86400)
        row = {lp: per_day.get((lp, d), 0) for lp in lps}
        if any(row.values()):
            out["days"].append({"day": d, **row})
    return out


def disk(con, db):
    out = {"db_bytes": os.path.getsize(db), "wal_bytes": os.path.getsize(db + "-wal") if os.path.exists(db + "-wal") else 0,
           "rows": {}}
    for t in TABLES:
        try:
            out["rows"][t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        except sqlite3.OperationalError as e:
            if "no such table" not in str(e):
                raise
            out["rows"][t] = None
    u = shutil.disk_usage(os.path.dirname(os.path.abspath(db)))
    out["free_bytes"], out["total_bytes"] = u.free, u.total
    return out


def _gb(b):
    return f"{b / 1e9:.2f} GB"


def text(res):
    t, lines = res["total"], []
    lines.append(f"Graduations in the analysis: {t['graduations']} (page minimum group {res['min_group']})")
    lines.append(f"n_auth (mint_auth read from RPC): {t['n_auth']}   n_rpc_holders (holders_src={RPC}): "
                 f"{t['n_rpc_holders']}   overlap: {t['overlap']}")
    lines.append("")
    lines.append("launchpad  grads  src_rpc  src_cg  other  null  n_auth  n_rpc  overlap  set|auth  set|rpc  "
                 "rpc_first   rpc_last    live_start  live_med/day")
    for lp, c in list(res["launchpads"].items()) + [("ALL", t)]:
        lines.append(f"{lp:<10} {c['graduations']:>5}  {c['src_rpc']:>7}  {c['src_coingecko']:>6}  {c['src_other']:>5}  "
                     f"{c['src_null']:>4}  {c['n_auth']:>6}  {c['n_rpc_holders']:>5}  {c['overlap']:>7}  "
                     f"{c['auth_set_in_n_auth']:>8}  {c['auth_set_in_rpc']:>7}  {c['rpc_first'] or '-':<10}  "
                     f"{c['rpc_last'] or '-':<10}  {c.get('live_start') or '-':<10}  {c.get('live_median_per_day', '')}")
    lines.append("")
    lines.append("month    launchpad  grads  days  median/day  share_of_live  (whole UTC days; today left out)")
    for m in res["months"]:
        lines.append(f"{m['month']}  {m['launchpad']:<10} {m['graduations']:>5}  {m['days_with_any']:>4}  "
                     f"{m['median_per_day'] if m['median_per_day'] is not None else '-':>10}  "
                     f"{m['share_of_live'] if m['share_of_live'] is not None else '-':>13}")
    lines.append("")
    lps = list(res["launchpads"])
    lines.append("day (UTC, last 60)  " + "  ".join(f"{lp:>9}" for lp in lps))
    for d in res["days"]:
        lines.append(f"{d['day']:<19}  " + "  ".join(f"{d[lp]:>9}" for lp in lps))
    k = res["disk"]
    lines.append("")
    lines.append(f"disk: db {_gb(k['db_bytes'])}, wal {_gb(k['wal_bytes'])}, free {_gb(k['free_bytes'])} "
                 f"of {_gb(k['total_bytes'])}")
    lines.append("rows: " + ", ".join(f"{t_}={n if n is not None else '-'}" for t_, n in k["rows"].items()))
    return "\n".join(lines)


def main(argv=None, now=None):
    ap = argparse.ArgumentParser(description="Read-only counts on the survival tracker database.")
    ap.add_argument("--db", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    db = a.db or db_path()
    if not os.path.isfile(db) or not os.path.getsize(db):
        print(f"no database at {db}")
        return 1
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only=1")
        res = counts(con, now)
        res["disk"] = disk(con, db)
        con.close()
    except sqlite3.OperationalError as e:
        if "locked" in str(e) or "busy" in str(e):
            print("busy, try again")
            return 3
        print(f"database error: {e}")
        return 2
    print(json.dumps(res, indent=1, sort_keys=True) if a.json else text(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
