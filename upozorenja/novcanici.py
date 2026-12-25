"""Upozorenja: first buys by the wallets of our list, and what happened after such buys.

Both read league.db signal_mjera (league/mjera.py), source "kopija": every first buy of the copied wallet list that
the loop SAW, written before any flag, cap or guard of the demo. No other table, no other database, no network.

    nedavne(now)       for the page: the pairs (wallet, token) first seen in the last 48 hours, grouped by token.
                       Read-only connection, a fixed window of the newest ids (never the whole table), one indexed
                       lookup per pair for an earlier row of the same pair ("first time" = first row in our
                       measurement). Caps: 300 pairs looked up, 5 tokens per wallet, 30 tokens; a first buy the
                       wallet or token cap leaves out is counted, and the page says it shows only a part. Pairs
                       beyond the 300 are NOT counted (nobody checked whether they are first buys): the page then
                       says "a part" without a number. Cached 60 s.
    ucinak(con, now)   for the tick, once an hour: the record of such buys since the day the list took today's
                       form, as counts (seen, measured, in profit after cost, never entered, price gone after the
                       entry, open, token-days and token-days in profit; the last two also with the vanished
                       prices counted as a full loss), stored in upoz_kv "kupnje_ucinak".
                       The page shows numbers only from MIN_TOKEN_DANA.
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
    return {"tokeni": [], "nije_prikazano": 0, "djelomicno": False, "neprovjereno": False}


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
    # 21.12. (review): pairs beyond the lookup cap were never checked for an earlier row, so they are not counted as
    # hidden first buys (most can be repeats); the page says "a part" without a number instead
    neprovjereno = len(red) > MAX_PAROVA
    skriveno = 0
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
    out.update(tokeni=lista[:MAX_TOKENA], nije_prikazano=skriveno, neprovjereno=neprovjereno,
               djelomicno=out["djelomicno"] or neprovjereno or skriveno > 0)
    return out


def nedavne(now=None, path=None, strogo=False):
    """{"tokeni": [{"token", "simbol", "mcap", "kupnje": [(wallet, ts)]}], "nije_prikazano": n, "djelomicno": bool,
    "neprovjereno": bool}: newest token first, at most MAX_TOKENA; nije_prikazano counts only verified first buys;
    never raises (an unreadable database reads as nothing seen), unless strogo: then the reader's error comes out,
    also when it was met by an earlier view within the KES_S seconds."""
    now = int(time.time() if now is None else now)
    path = path or store.db_path()
    hit = _KES.get(path)
    if hit and time.monotonic() - hit[0] < KES_S and abs(hit[1] - now) < KES_S:
        if strogo and hit[3]:
            raise sqlite3.OperationalError(hit[3])
        return hit[2]
    con = store.ro(path)
    if con is None:
        return _prazno()
    greska = None
    try:
        out = _citaj(con, now)
    except sqlite3.Error as e:
        out, greska = _prazno(), str(e) or type(e).__name__
    finally:
        con.close()
    _KES.clear()
    _KES[path] = (time.monotonic(), now, out, greska)
    if strogo and greska:
        raise sqlite3.OperationalError(greska)
    return out


def ucinak(con, now=None):
    """Compute and store the record line's counts: ONE pass over the rows of the source since OD_TS, grouped by
    token-day (league/mjera scores by token-day too), summed here row by row (never a list in memory).

    bez      never entered (a guard, or no first quote): status miss without an entry
    nestalo  entered and then the price was gone: league/mjera closes those as miss as well, but they are not
             "could not be measured" buys of a survivor, so they are counted and printed apart
    td_plus  token-days whose mean result after cost is above zero (many wallets on one token on one day = one)
    td_svi, td_svi_plus  the same two with every vanished price in the mean as a full loss (25.12.: the post drafts)"""
    now = int(time.time() if now is None else now)
    if not store.has(con, "signal_mjera"):
        return None
    cur = con.execute(
        "SELECT COUNT(*), SUM(status='closed' AND ret_net_01 IS NOT NULL), "
        "SUM(status='closed' AND ret_net_01 > 0), SUM(status='miss' AND entry_ts IS NULL), "
        "SUM(status='miss' AND entry_ts IS NOT NULL), MIN(seen_ts), MAX(seen_ts), "
        "AVG(CASE WHEN status='closed' THEN ret_net_01 END), token_day IS NOT NULL "
        "FROM signal_mjera WHERE source='kopija' AND seen_ts >= ? GROUP BY token, token_day", (OD_TS,))
    s = m = k = x = y = td = tdp = tds = tdsp = 0
    od = do = None
    for r in cur:
        s, m, k, x, y = s + (r[0] or 0), m + (r[1] or 0), k + (r[2] or 0), x + (r[3] or 0), y + (r[4] or 0)
        od = r[5] if od is None or (r[5] is not None and r[5] < od) else od
        do = r[6] if do is None or (r[6] is not None and r[6] > do) else do
        if r[7] is not None and r[8]:
            td += 1
            tdp += r[7] > 0
        izm, nest = (r[1] or 0) if r[7] is not None else 0, r[4] or 0
        if r[8] and izm + nest:
            tds += 1
            tdsp += (r[7] or 0) * izm - nest > 0
    u = {"ts": now, "vidjeno": s, "izmjereno": m, "plus": k, "bez": x, "nestalo": y,
         "otvoreno": max(0, s - m - x - y), "token_dana": td, "td_plus": tdp, "td_svi": tds, "td_svi_plus": tdsp, "od_ts": od, "do_ts": do}
    store.ensure(con)
    store.kv_put(con, UCINAK_K, u)
    return u


def ucinak_citaj(con):
    """What the tick last stored, or None."""
    if con is None or not store.has(con, "upoz_kv"):
        return None
    return store.kv_get(con, UCINAK_K)
