"""Upozorenja: first buys by the wallets of our list, and what happened after such buys.

Both read league.db signal_mjera (league/mjera.py), source "kopija": every first buy of the copied wallet list that
the loop SAW, written before any flag, cap or guard of the demo. No other table, no other database, no network.

    nedavne(now)       for the page: the pairs (wallet, token) first seen in the last 48 hours, grouped by token.
                       Read-only connection, a fixed window of the newest ids (never the whole table), one indexed
                       lookup per pair for an earlier row of the same pair ("first time" = first row in our
                       measurement). Caps: 300 pairs looked up, 5 tokens per wallet, 30 tokens; what the caps or
                       the window leave out is counted, and the page says it shows only a part. Cached 60 s.
    ucinak(con, now)   for the tick, once an hour: the record of such buys since the day the list took today's
                       form, as counts (seen, measured, in profit after cost, not measurable, open, token-days),
                       stored in upoz_kv "kupnje_ucinak". The page shows numbers only from MIN_TOKEN_DANA.
"""
import calendar
import sqlite3
import time

from upozorenja import store

PROZOR_S = 48 * 3600
ID_PROZOR = 5000        # how many of the newest rows of the table one read may look at
MAX_PAROVA = 300
MAX_PO_NOVCANIKU = 5
MAX_TOKENA = 30
MIN_TOKEN_DANA = 20
# 16 Dec 2026 00:00 UTC: the day the copied list took today's form (wallets/kopija_demo.py, "16.12.")
OD_TS = calendar.timegm((2026, 12, 16, 0, 0, 0))
UCINAK_K = "kupnje_ucinak"
KES_S = 60
SQL_NEDAVNE = ("SELECT id, gid, token, symbol, their_buy_ts, seen_ts, entry_mcap FROM signal_mjera "
               "WHERE id > (SELECT MAX(id) FROM signal_mjera) - ? AND +source='kopija' AND seen_ts >= ? ORDER BY id")
SQL_RANIJE = ("SELECT 1 FROM signal_mjera WHERE source='kopija' AND gid=? AND token=? AND seen_ts<=? AND id<? LIMIT 1")
_KES = {}


def _prazno():
    return {"tokeni": [], "nije_prikazano": 0, "djelomicno": False}


def _citaj(con, now):
    od = now - PROZOR_S
    out = _prazno()
    if not store.has(con, "signal_mjera"):
        return out
    rows = con.execute(SQL_NEDAVNE, (ID_PROZOR, od)).fetchall()
    # does the id window reach back 48 hours? Its oldest row tells (one primary-key read)
    zadnji = con.execute("SELECT MAX(id) FROM signal_mjera").fetchone()[0] or 0
    if zadnji > ID_PROZOR:
        prvi = con.execute("SELECT seen_ts FROM signal_mjera WHERE id > ? ORDER BY id LIMIT 1",
                           (zadnji - ID_PROZOR,)).fetchone()
        out["djelomicno"] = bool(prvi and (prvi[0] or 0) > od)
    parovi = {}                                     # (wallet, token) -> its first row in the window
    for rid, gid, token, symbol, buy_ts, seen_ts, mcap in rows:
        if gid and token and (gid, token) not in parovi:
            parovi[(gid, token)] = (rid, symbol, buy_ts or seen_ts, seen_ts, mcap)
    red = sorted(parovi.items(), key=lambda kv: -kv[1][0])            # the newest first
    skriveno = max(0, len(red) - MAX_PAROVA)
    prvi_put = []
    for (gid, token), (rid, symbol, kad, seen_ts, mcap) in red[:MAX_PAROVA]:
        if con.execute(SQL_RANIJE, (gid, token, seen_ts, rid)).fetchone() is None:
            prvi_put.append((gid, token, symbol, kad, mcap))
    po_novcaniku, tokeni = {}, {}
    for gid, token, symbol, kad, mcap in prvi_put:                    # newest first: a wallet's 5 newest tokens
        po_novcaniku[gid] = po_novcaniku.get(gid, 0) + 1
        if po_novcaniku[gid] > MAX_PO_NOVCANIKU:
            skriveno += 1
            continue
        t = tokeni.setdefault(token, {"token": token, "simbol": None, "mcap": None, "kupnje": []})
        t["simbol"] = t["simbol"] or symbol
        t["kupnje"].append((gid, int(kad)))
        if mcap:                                                      # the earliest measured one wins (rows come newest first)
            t["mcap"] = mcap
    lista = sorted(tokeni.values(), key=lambda t: -max(k[1] for k in t["kupnje"]))
    for t in lista[MAX_TOKENA:]:
        skriveno += len(t["kupnje"])
    for t in lista:
        t["kupnje"].sort(key=lambda k: (k[1], k[0]))
    out.update(tokeni=lista[:MAX_TOKENA], nije_prikazano=skriveno, djelomicno=out["djelomicno"] or skriveno > 0)
    return out


def nedavne(now=None, path=None):
    """{"tokeni": [{"token", "simbol", "mcap", "kupnje": [(wallet, ts)]}], "nije_prikazano": n, "djelomicno": bool}:
    newest token first, at most MAX_TOKENA; never raises (an unreadable database reads as nothing seen)."""
    now = int(time.time() if now is None else now)
    path = path or store.db_path()
    hit = _KES.get(path)
    if hit and time.monotonic() - hit[0] < KES_S and abs(hit[1] - now) < KES_S:
        return hit[2]
    con = store.ro(path)
    if con is None:
        return _prazno()
    try:
        out = _citaj(con, now)
    except sqlite3.Error:
        out = _prazno()
    finally:
        con.close()
    _KES.clear()
    _KES[path] = (time.monotonic(), now, out)
    return out


def ucinak(con, now=None):
    """Compute and store the record line's counts (one aggregate over the rows of the source since OD_TS)."""
    now = int(time.time() if now is None else now)
    if not store.has(con, "signal_mjera"):
        return None
    r = con.execute(
        "SELECT COUNT(*), SUM(status='closed' AND ret_net_01 IS NOT NULL), "
        "SUM(status='closed' AND ret_net_01 > 0), SUM(status='miss'), MIN(seen_ts), MAX(seen_ts), "
        "COUNT(DISTINCT CASE WHEN status='closed' AND ret_net_01 IS NOT NULL THEN token || '|' || token_day END) "
        "FROM signal_mjera WHERE source='kopija' AND seen_ts >= ?", (OD_TS,)).fetchone()
    s, m, k, x = (int(v or 0) for v in r[:4])
    u = {"ts": now, "vidjeno": s, "izmjereno": m, "plus": k, "bez": x, "otvoreno": max(0, s - m - x),
         "token_dana": int(r[6] or 0), "od_ts": r[4], "do_ts": r[5]}
    store.ensure(con)
    store.kv_put(con, UCINAK_K, u)
    return u


def ucinak_citaj(con):
    """What the tick last stored, or None."""
    if con is None or not store.has(con, "upoz_kv"):
        return None
    return store.kv_get(con, UCINAK_K)
