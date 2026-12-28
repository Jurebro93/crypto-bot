"""The read API of the range calculation (read-only on raspon.db; the pages and tools of later packages call it).

    za_token(mint)       one token: is it in a declared range now, low, high, width, since when, where the price
                         sits, full moves since the declaration, the token's own track record, two sentences
    u_rasponu_sada()     the tokens in a declared range now, the closest to the low first
    povijest(mint)       the token's declared ranges, newest first (for the band on a chart)
    ucinak()             the track record over all tracked tokens, as the job last computed it
    pokrivenost()        how many tokens are covered and how long their candle history is

A row the job has not refreshed for citanje_max_h (config, internal) is shown as stale: a stopped job cannot leave
a token "in a range now". Every function answers None / [] when the database is not there yet.

One row (za_token, and each element of u_rasponu_sada):
    {"mint", "simbol", "status", "u_rasponu": bool, "izracun_ts",
     "dno", "vrh", "sirina" (vrh / dno - 1), "od_ts", "traje_s", "hodova",          the live range; None without one
     "cijena", "cijena_ts", "polozaj" (0.0 = the low, 1.0 = the high; outside 0..1 when the price is outside),
     "povijest": {"zavrseno", "dolje", "gore", "izblijedio", "prekinuto", "med_zivot_s"},  ended ranges of the token
     "zadnji": {"od_ts", "do_ts", "dno", "vrh", "kako", "hodova"} | None,           its last ended range
     "pokriveno": {"od_ts", "svijeca", "dana"},
     "recenice": {"hr": [first, second], "en": [first, second]}}
Parameters of the calculation are not part of any answer.
"""
import sqlite3
import time

from raspon import jezgra, recenice, store

D = 86400
_COLS = ", ".join(store.STANJE)


def _zadnji(con, tid):
    r = con.execute("SELECT od_ts, do_ts, lo, hi, kako, hodova FROM epizode WHERE tid=? AND do_ts IS NOT NULL "
                    "ORDER BY do_ts DESC LIMIT 1", (tid,)).fetchone()
    return dict(zip(("od_ts", "do_ts", "dno", "vrh", "kako", "hodova"), r)) if r else None


def _red(con, red, svi, now, p):
    h = int(p["svijeca_s"])
    status = red["status"]
    if now - (red["izracun_ts"] or 0) > float(p["citanje_max_h"]) * 3600 and status not in ("izvan", "ceka"):
        status = "zastarjelo"
    u = status == "raspon" and red["od_ts"] is not None
    out = {"mint": red["mint"], "simbol": red["simbol"], "status": status, "u_rasponu": bool(u),
           "izracun_ts": red["izracun_ts"], "dno": None, "vrh": None, "sirina": None, "od_ts": None,
           "traje_s": None, "hodova": None, "cijena": red["cijena"], "cijena_ts": red["cijena_ts"],
           "polozaj": None,
           "povijest": {"zavrseno": red["zavrseno"] or 0, "dolje": red["dolje"] or 0, "gore": red["gore"] or 0,
                        "izblijedio": red["izblijedio"] or 0, "prekinuto": red["rupa"] or 0,
                        "med_zivot_s": red["med_zivot_s"]},
           "zadnji": _zadnji(con, red["tid"]),
           "pokriveno": {"od_ts": red["prva_ts"], "svijeca": red["svijeca_n"] or 0,
                         "dana": (round((red["obradeno_ts"] + h - red["prva_ts"]) / D, 1)
                                  if red["prva_ts"] is not None and red["obradeno_ts"] is not None else 0.0)}}
    if u:
        out.update(dno=red["lo"], vrh=red["hi"], sirina=red["hi"] / red["lo"] - 1, od_ts=red["od_ts"],
                   traje_s=red["obradeno_ts"] + h - red["od_ts"], hodova=red["hodova"] or 0,
                   polozaj=red["polozaj"])
    out["recenice"] = recenice.recenice(out, svi, int(p.get("uzorak_min", 5)))
    return out


def put(mint):
    """The path the screens of the app pass to the readers below: the file of the few tokens only the app follows (raspon/posao.dodatni) for one of
    those, else None = raspon.db. A public page never asks."""
    con = store.ro(store.dodatni_path())
    if con is None:
        return None
    try:
        return store.dodatni_path() if con.execute("SELECT 1 FROM stanje WHERE mint=? AND clan=1", (mint,)).fetchone() else None
    except sqlite3.Error:
        return None
    finally:
        con.close()


def za_token(mint, now=None, path=None):
    """The token's row (see the module text), None when we have never computed it."""
    con = store.ro(path)
    if con is None:
        return None
    try:
        r = con.execute(f"SELECT {_COLS} FROM stanje WHERE mint=?", (mint,)).fetchone()
        if not r:
            return None
        return _red(con, dict(zip(store.STANJE, r)), store.kv_get(con, "ucinak"),
                    int(time.time() if now is None else now), jezgra.parametri())
    finally:
        con.close()


def u_rasponu_sada(limit=None, now=None, path=None):
    """The tokens in a declared range now, the price closest to the low first (a price under the low comes first)."""
    con = store.ro(path)
    if con is None:
        return []
    try:
        now = int(time.time() if now is None else now)
        p = jezgra.parametri()
        svi = store.kv_get(con, "ucinak")
        cur = con.execute(f"SELECT {_COLS} FROM stanje WHERE u_rasponu=1 AND polozaj IS NOT NULL "
                          "ORDER BY polozaj, mint")
        out = [_red(con, dict(zip(store.STANJE, r)), svi, now, p) for r in cur.fetchall()]
        out = [r for r in out if r["u_rasponu"]]
        return out[:int(limit)] if limit else out
    finally:
        con.close()


def povijest(mint, limit=50, path=None):
    """The token's declared ranges, newest first: [{"od_ts", "do_ts" (None = live), "dno", "vrh", "kako", "hodova"}]."""
    con = store.ro(path)
    if con is None:
        return []
    try:
        cur = con.execute("SELECT e.od_ts, e.do_ts, e.lo, e.hi, e.kako, e.hodova FROM epizode e JOIN tokeni t "
                          "ON t.tid = e.tid WHERE t.mint=? ORDER BY e.od_ts DESC LIMIT ?", (mint, int(limit)))
        return [dict(zip(("od_ts", "do_ts", "dno", "vrh", "kako", "hodova"), r)) for r in cur.fetchall()]
    finally:
        con.close()


def ucinak(path=None):
    """The track record over all tracked tokens: {"ts", "tokena", "proglaseno", "otvoreno", "zavrseno", "dolje",
    "gore", "izblijedio", "rupa", "med_zivot_s", "q1_zivot_s", "q3_zivot_s", "bez_hoda", "jedan_hod", "dva_plus",
    "od_ts", "do_ts"}; None before the first pass."""
    con = store.ro(path)
    if con is None:
        return None
    try:
        return store.kv_get(con, "ucinak")
    finally:
        con.close()


def pokrivenost(path=None):
    """{"ts", "tokena", "dana_med", "dana_min", "dana_max", "po_statusu", "kriva_strana"}; None before the first
    pass."""
    con = store.ro(path)
    if con is None:
        return None
    try:
        return store.kv_get(con, "pokrivenost")
    finally:
        con.close()
