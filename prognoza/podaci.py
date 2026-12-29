"""prognoza.db as the pages read it. No network, never raises, opens the file read-only; posao.py is the only writer.

    zapis      the ledger: one row a coin, horizon and morning, written BEFORE the result is known and never changed; only ishod, unutar and putem are
               filled, once, when the day has come. dan = the number (days since 1.1.1970.) of the finished UTC day at whose close (px) the range starts.
               verzija = the recipe and the day its numbers were fitted; "unatrag" = rows of the backward measurement (mjera.py) from before the first
               morning: the automatic stop needs a full window from the first day on. They were never shown and are never counted on a page.
    stanja     what was decided that day for a horizon, and the share of 100 it rests on
    mjerenja   every weekly measurement, whole
"""
import json
import os
import sqlite3
import time

from prognoza.raspon import H

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = 86400
STARO_D = 2                        # a range that started longer ago is not shown
RAZDOBLJA = 20                     # a horizon measured on fewer separate periods is not shown
BROJI = {7: 20, 30: 12}            # the ledger speaks for itself after so many separate weeks / months of shown ranges; until then the measurement does
UNATRAG = "unatrag"
_K = {"v": (None, {})}             # (the state of the file, what was read from it)
NECITLJIVO = {}                    # what citaj() gives while the file is there but cannot be read: as empty as without one, and "is" tells them apart
TJEDAN = ("dan", "px", "lo", "hi", "ishod", "unutar", "putem", "uzivo", "prikazano")
SCHEMA = """
CREATE TABLE IF NOT EXISTS zapis (dan INTEGER, id TEXT, h INTEGER, px REAL NOT NULL, lo REAL NOT NULL, hi REAL NOT NULL, verzija TEXT NOT NULL,
  prikazano INTEGER NOT NULL, ts INTEGER NOT NULL, ishod REAL, unutar INTEGER, putem INTEGER, PRIMARY KEY (dan, id, h)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS stanja (dan INTEGER, h INTEGER, prikazano INTEGER NOT NULL, udio REAL, PRIMARY KEY (dan, h)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS mjerenja (dan INTEGER PRIMARY KEY, ts INTEGER NOT NULL, v TEXT NOT NULL);
"""


def db_path():
    if os.environ.get("PROGNOZA_DB"):
        return os.environ["PROGNOZA_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "prognoza.db")


def zadnja_mjera(con):
    """(its day, the measurement) or (None, None)."""
    r = con.execute("SELECT dan, v FROM mjerenja ORDER BY dan DESC LIMIT 1").fetchone()
    if not r:
        return None, None
    m = json.loads(r[1])
    return r[0], {**m, **{k: {int(h): x for h, x in m[k].items()} for k in ("brojevi", "raspon")}}      # JSON writes 7 as "7"


def pogodci(con, h):
    """(held, all, separate periods) of the ranges a reader could see: shown ones, only those of every h-th morning since the first, so that one month
    is not counted thirty times. Every version counts: new numbers do not wipe out a bad past. None before BROJI[h] periods."""
    n, k, p = con.execute("SELECT COUNT(*), SUM(unutar), COUNT(DISTINCT dan) FROM zapis WHERE h=? AND prikazano=1 AND unutar IS NOT NULL "
                          "AND (dan - (SELECT MIN(dan) FROM stanja)) % h = 0", (h,)).fetchone()
    return (k, n, p) if p >= BROJI[h] else None


def tjedni(con, id="btc"):
    """The seven-day ranges of one coin, every week of the calendar, the oldest first: [{a key of TJEDAN: its value}]. ishod, unutar and putem (was the price outside
    at the end of some day on the way) are None while no result is here. uzivo: written on a morning that pogodci() counts, before anybody knew the result, and
    prikazano: a reader could see it too. The others are the check of the past (UNATRAG), whole weeks back from the first of those mornings, so that no day stands
    in two of them. A week that was hidden, or whose range is missing (its numbers are None), keeps its place: a range is hidden after it has failed often, so what
    left without a word would be the bad times."""
    prvi, zadnji = con.execute("SELECT MIN(dan), MAX(dan) FROM stanja").fetchone()
    red = {r[0]: r for r in con.execute("SELECT dan, px, lo, hi, ishod, unutar, putem, verzija<>?, prikazano FROM zapis WHERE id=? AND h=7 AND (dan-?) % 7 = 0",
                                        (UNATRAG, id, prvi))}
    return [dict(zip(TJEDAN, red.get(d) or (d, *[None] * 6, int(d >= prvi), 0))) for d in range(min(red), zadnji + 1, 7)] if red else []


def _procitaj(path):
    """What citaj() gives, with the ranges of the last mornings whatever their age; {} when nothing was measured. Raises when the file cannot be read."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        _dan, mjera = zadnja_mjera(con)
        if not mjera:
            return {}
        rasponi = {}
        for i, h, dan, px, lo, hi in con.execute("SELECT id, h, dan, px, lo, hi FROM zapis WHERE dan>=(SELECT MAX(dan) FROM zapis)-? AND verzija<>? ORDER BY dan",
                                                 (STARO_D + 1, UNATRAG)):
            rasponi.setdefault(i, {})[h] = {"px": px, "lo": lo, "hi": hi, "dan": dan}
        stanje = {h: {"prikazano": bool(p), "udio": u} for h, p, u in con.execute("SELECT h, prikazano, udio FROM stanja WHERE dan=(SELECT MAX(dan) FROM stanja)")}
        return {"mjera": mjera, "stanje": stanje, "rasponi": rasponi, "pogodci": {h: pogodci(con, h) for h in H}, "tjedni": tjedni(con),
                "kad": next((ts for ts, in con.execute("SELECT ts FROM zapis WHERE id='btc' ORDER BY dan DESC LIMIT 1")), None)}
    finally:
        con.close()


def citaj(now=None, path=None):
    """{"mjera": the last measurement, "stanje": {h: {"prikazano", "udio"}}, "rasponi": {id: {h: {"px", "lo", "hi", "dan"}}} of the newest morning of
    each coin, also while they are not shown, "pogodci": {h: pogodci()}, "tjedni": tjedni() of Bitcoin, "kad": when its last range was written}; {} while
    nothing was measured, NECITLJIVO while the file cannot be read. Do not change what comes back: one copy serves every page until the file changes."""
    path, stanje = path or db_path(), []
    for f in (path, path + "-wal"):
        try:
            x = os.stat(f)
            stanje.append((f, x.st_mtime_ns, x.st_size))
        except OSError:
            pass
    if not stanje or stanje[0][0] != path:
        return {}
    k, d = _K["v"]
    if k != stanje:
        try:
            d = _procitaj(path)
        except (sqlite3.Error, ValueError, KeyError, TypeError, AttributeError):
            return NECITLJIVO                          # not kept: the file may only be locked for a moment
        _K["v"] = stanje, d
    od = (now or time.time()) / D - STARO_D - 1
    return d and {**d, "rasponi": {i: y for i, y in ((i, {h: r for h, r in x.items() if r["dan"] >= od}) for i, x in d["rasponi"].items()) if y}}
