"""Upozorenja: the range evaluator (called by upozorenja.tick at most once in 5 minutes, inside league/auto.loop).

Reads the tokens that are in a declared range now (raspon.db stanje, u_rasponu = 1; read-only, no network) and
writes one row of league.db upoz_raspon per event, for every such token, with what was known at that moment:

    novi       the token shows a range we have not seen for it (a first range, or a new od_ts)
    povratak   the price had left the range on one side and is inside its bounds again; strana = ispod / iznad

The very first pass after the switch goes on only remembers what it sees (no event: those ranges are not new).
A row the range job has not refreshed, or whose price is old, makes no event and changes nothing (the first pass
remembers its range as "inside": an old price says nothing about where the price is). At most one event per token
and kind in 6 hours; a new range that falls inside those 6 hours is not lost: its state is left as it was, so the
event is written at the first pass after them if that range still stands. Rows of upoz_raspon are never updated
or deleted.

upoz_stanje.unutra: 1 = inside (or near an edge), 0 = left below the low, -1 = left above the high.
"""
import os
import sqlite3
import time

from upozorenja import store

RAZMAK_S = 6 * 3600
# how far past an edge the price must be before we call it "left the range": this module's own number (the range
# job ends a range on its own rule; a price sitting on an edge must not make an alert at every look). Never shown.
_IZVAN = 0.01
SJEME = "raspon_sjeme"
_SQL = ("SELECT mint, simbol, izracun_ts, od_ts, lo, hi, cijena, cijena_ts, zavrseno, dolje, gore, izblijedio "
        "FROM stanje WHERE u_rasponu=1")


def _citaj(rok=None):
    """(rows, the all-token record, the readers' stale limit in seconds) from raspon.db, or None without it. 28.12.: with the few tokens only the
    app follows (raspon/posao.dodatni), a file of their own."""
    from raspon import jezgra, store as rstore
    path = rstore.db_path()
    if not os.path.exists(path) or not os.path.getsize(path):
        return None
    rcon = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    try:
        if rok is not None:
            rcon.set_progress_handler(lambda: 1 if time.monotonic() > rok else 0, 2000)
        rows = rcon.execute(_SQL).fetchall()
        svi = rstore.kv_get(rcon, "ucinak") or {}
    finally:
        rcon.close()
    dcon = rstore.ro(rstore.dodatni_path())
    if dcon is not None:
        try:
            rows += dcon.execute(_SQL).fetchall()
        finally:
            dcon.close()
    return rows, svi, float(jezgra.parametri()["citanje_max_h"]) * 3600


def _gdje(cijena, lo, hi):
    """1 inside or within the margin of an edge, 0 clearly below the low, -1 clearly above the high."""
    if cijena < lo * (1 - _IZVAN):
        return 0
    if cijena > hi * (1 + _IZVAN):
        return -1
    return 1


def _nedavno(con, mint, vrsta, now):
    return con.execute("SELECT 1 FROM upoz_raspon WHERE mint=? AND ts>? AND vrsta=? LIMIT 1",
                       (mint, now - RAZMAK_S, vrsta)).fetchone() is not None


def tick_raspon(con, now=None, rok=None, log=print):
    """One evaluation. Returns the number of events written (0 for the silent first pass or without raspon.db).
    Raises TimeoutError past `rok` (a time.monotonic() deadline): the caller rolls the pass back and tries later."""
    now = int(time.time() if now is None else now)
    procitano = _citaj(rok)
    if procitano is None:
        return 0
    rows, svi, staro_s = procitano
    store.ensure(con)
    sjeme = store.kv_get(con, SJEME) is None
    stanje = {r[0]: (r[1], r[2]) for r in con.execute("SELECT mint, unutra, od_ts FROM upoz_stanje")}
    n = 0
    for mint, simbol, izracun_ts, od_ts, lo, hi, cijena, cijena_ts, zav, dolje, gore, izbl in rows:
        if rok is not None and time.monotonic() > rok:
            raise TimeoutError("raspon: budžet prolaza")
        if od_ts is None or not lo or not hi or not cijena or cijena <= 0:
            continue
        svjeze = (now - (izracun_ts or 0) <= staro_s) and (cijena_ts is not None and now - cijena_ts <= staro_s)
        if not svjeze and not sjeme:
            continue
        gdje = _gdje(cijena, lo, hi) if svjeze else 1   # the silent first pass on a stale row: the range, not the old price
        prije = stanje.get(mint)
        vrsta = strana = None
        if sjeme:
            pass                                       # the first pass: remember, say nothing
        elif prije is None or prije[1] != od_ts:
            vrsta = "novi"
        elif prije[0] != 1 and lo <= cijena <= hi:
            vrsta, strana, gdje = "povratak", "ispod" if prije[0] == 0 else "iznad", 1
        elif prije[0] != 1:
            gdje = prije[0]                            # still outside, or only back within the margin: no change
        if vrsta == "novi" and _nedavno(con, mint, vrsta, now):
            continue                                   # 21.12. (review): held back, not dropped; the state stays as it was
        if vrsta and not _nedavno(con, mint, vrsta, now):
            con.execute("INSERT OR IGNORE INTO upoz_raspon (mint, simbol, vrsta, strana, ts, cijena, cijena_ts, lo, hi, "
                        "od_ts, tok_n, tok_dolje, tok_gore, tok_izblijedio, svi_n, svi_dolje) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (mint, simbol, vrsta, strana, now, cijena, cijena_ts, lo, hi, od_ts, zav or 0, dolje or 0,
                         gore or 0, izbl or 0, svi.get("zavrseno") or 0, svi.get("dolje") or 0))
            n += 1
        con.execute("INSERT OR REPLACE INTO upoz_stanje (mint, unutra, od_ts, zadnji_ts) VALUES (?,?,?,?)",
                    (mint, gdje, od_ts, now))
    if sjeme:
        store.kv_put(con, SJEME, {"ts": now, "tokena": len(rows)})
        log(f"upozorenja: raspon: prvi prolaz, zapamćeno {len(rows)} tokena u rasponu, bez upozorenja", flush=True)
    elif n:
        log(f"upozorenja: raspon: {n} novih upozorenja ({len(rows)} tokena u rasponu)", flush=True)
    return n
