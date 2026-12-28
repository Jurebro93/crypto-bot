"""The only writer of prognoza.db (run_sched.py: a look every hour, light). No network and no clock of its own for the numbers; a look with nothing to do
ends in a moment, a day costs about a second, the weekly measurement a few.

What a look does when it is due, in this order:
    1  the results: a range whose day has come gets the price of that day, once
    2  the measurement (mjera.py): when there is none yet, every TJEDAN days, or when the recipe changed
    3  the morning: whether each horizon may be shown (odluci) and one row a coin and horizon, from the close of the last finished UTC day
A morning is written once and never changed, and a missed one stays empty: a range written later would already know something. Coins whose price of
yesterday is not here yet get their row at a later look of the same day.

Shown: at least podaci.RAZDOBLJA separate periods were measured and, of the ranges that ended in the last half-year, between 72 and 90 of 100 held (far more
would mean the range is too wide to say anything). It disappears at once when fewer than half held lately (KRATKO), and comes back a little inside the
borders, so that it does not blink. The rows of the backward measurement fill the windows until our own mornings have replaced them.

    python3 prognoza/posao.py prolaz [--mjeri]     --mjeri: also measure again now
"""
import argparse
import datetime as dt
import json
import os
import sqlite3
import sys
import time

if __package__ in (None, ""):   # started by its path (run_sched.py)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from prognoza import mjera as M, podaci as P, raspon as R   # noqa: E402
from projekti import podaci as PP, serija   # noqa: E402

D = 86400
NULTI = dt.date(1970, 1, 1).toordinal()
TJEDAN, NAJMANJE_COINA = 7, 20      # of the 31 coins so many must have yesterday's price before anything is measured
STAO_D = 8                          # a coin without a price for so long, while the others go on, has stopped: its last price counts, it is not left out
RUB, NATRAG = (72, 90), (75, 87)
KRATKO, POLA = {7: 28, 30: 91}, 50


def _cijene(ids, now):
    """({id: [(day number, price)]}, {id: $ of all its tokens}) of the finished days we store."""
    nizovi, vrijednost = {}, {}
    for i in ids:
        red = serija.niz(i, now)
        if red:
            nizovi[i] = [(dt.date.fromisoformat(d).toordinal() - NULTI, px) for d, px, _mc, _vol in red]
            vrijednost[i] = next((mc for _d, _px, mc, _vol in reversed(red) if mc), 0)
    return nizovi, vrijednost


def rezultati(con, nizovi):
    """Fills what has come due; the number of rows. A coin whose price is only late waits."""
    zadnji, novi = max(x[-1][0] for x in nizovi.values()), []
    for d, i, h, px, lo, hi in con.execute("SELECT dan, id, h, px, lo, hi FROM zapis WHERE unutar IS NULL AND dan+h<=?", (zadnji,)):
        niz = nizovi.get(i)
        if niz is None or (niz[-1][0] < d + h and zadnji - niz[-1][0] < STAO_D):
            continue
        put = [p for x, p in niz if d < x <= d + h] or [px]
        novi.append((put[-1], int(lo <= put[-1] <= hi), int(min(put) < lo or max(put) > hi), d, i, h))
    con.executemany("UPDATE zapis SET ishod=?, unutar=?, putem=? WHERE dan=? AND id=? AND h=? AND unutar IS NULL", novi)
    return len(novi)


def _udio(con, h, dan, prozor):
    """Of 100 ranges that ended in the last `prozor` days, so many held; None without any."""
    n, k = con.execute("SELECT COUNT(*), SUM(unutar) FROM zapis WHERE h=? AND unutar IS NOT NULL AND dan+h<=? AND dan+h>?", (h, dan, dan - prozor)).fetchone()
    return 100 * k / n if n else None


def odluci(con, h, dan, razdoblja):
    """(may the horizon be shown on this day, the share that says so)."""
    prije = [p for p, in con.execute("SELECT prikazano FROM stanja WHERE h=? AND dan<? ORDER BY dan", (h, dan))]
    od, do = NATRAG if 1 in prije and not prije[-1] else RUB
    dugo, kratko = _udio(con, h, dan, M.PROZOR), _udio(con, h, dan, KRATKO[h])
    if kratko is not None and kratko < POLA:
        return 0, kratko
    return int(razdoblja >= P.RAZDOBLJA and dugo is not None and od <= dugo <= do), dugo


def _mjeri(con, nizovi, vrijednost, dan, now, log):
    """Stores a new measurement; without one the numbers of the last week go on: a mistake here must not cost a morning, which nobody can write later."""
    try:
        m, redovi = M.mjeri(nizovi, vrijednost)
    except Exception as e:  # noqa: BLE001
        log(f"prognoza: mjerenje nije uspjelo: {type(e).__name__}: {e}"[:200])
        return False
    if m:
        ima = {h for h, in con.execute("SELECT DISTINCT h FROM zapis")}        # only a horizon that has no row at all gets the past
        con.executemany(f"INSERT INTO zapis VALUES (?,?,?,?,?,?,'{P.UNATRAG}',0,{int(now)},?,?,?)", [r for r in redovi if r[2] not in ima])
        con.execute("INSERT OR REPLACE INTO mjerenja VALUES (?,?,?)", (dan, int(now), json.dumps({**m, "recept": R.RECEPT})))
    return bool(m)


def prolaz(now=None, path=None, mjeri=False, log=print):
    now = now or time.time()
    dan, con = int(now // D) - 1, sqlite3.connect(path or P.db_path(), timeout=30)
    try:
        con.executescript(P.SCHEMA)
        # also the coins of the ledger that are no longer among the projects: those that fell out count too
        ids = dict.fromkeys([serija.BTC["id"], *(k["id"] for k in PP.kartoni()), *(i for i, in con.execute("SELECT DISTINCT id FROM zapis"))])
        nizovi, vrijednost = _cijene(ids, now)
        svjezi = [i for i, x in nizovi.items() if x[-1][0] == dan]
        if not svjezi:
            return True
        with con:
            gotovo, novo, mjereno = rezultati(con, nizovi), [], False
            kad, m = P.zadnja_mjera(con)
            if mjeri or (len(svjezi) >= NAJMANJE_COINA and (m is None or dan - kad >= TJEDAN or m["recept"] != R.RECEPT)):
                mjereno = _mjeri(con, nizovi, vrijednost, dan, now, log)
                kad, m = P.zadnja_mjera(con)
            if m:
                for h in m["brojevi"]:
                    if not con.execute("SELECT 1 FROM stanja WHERE dan=? AND h=?", (dan, h)).fetchone():
                        con.execute("INSERT INTO stanja VALUES (?,?,?,?)", (dan, h, *odluci(con, h, dan, m["raspon"][h]["razdoblja"])))
                smije = dict(con.execute("SELECT h, prikazano FROM stanja WHERE dan=?", (dan,)))
                ima = {i for i, in con.execute("SELECT DISTINCT id FROM zapis WHERE dan=?", (dan,))}
                verzija = f"{m['recept']}/{dt.date.fromordinal(kad + NULTI)}"
                for i in svjezi:
                    S, L = R.velicine(nizovi[i]) if i not in ima else ([None], None)
                    if S[-1] is not None:
                        px = nizovi[i][-1][1]
                        novo += [(dan, i, h, px, *R.granice(px, S[-1], L[-1], h, *kq), verzija, smije[h], int(now)) for h, kq in m["brojevi"].items()]
                con.executemany("INSERT INTO zapis (dan, id, h, px, lo, hi, verzija, prikazano, ts) VALUES (?,?,?,?,?,?,?,?,?)", novo)
        if gotovo or novo or mjereno:
            stanje = "; ".join(f"{h} dana: {'-' if u is None else round(u)} od 100, {'prikazuje se' if p else 'ne prikazuje se'}"
                               for h, p, u in con.execute("SELECT h, prikazano, udio FROM stanja WHERE dan=? ORDER BY h", (dan,)))
            mj = "; ".join(f"{h} dana {x['unutar']} od 100 (zadnje pola godine {x['zadnjih']}), {x['n']} raspona, {x['razdoblja']} razdoblja" for h, x in m["raspon"].items()) if mjereno else ""
            log(f"prognoza {dt.date.fromordinal(dan + NULTI)}: zapisano {len(novo)}, gotovih {gotovo}; {stanje}" + (f" | mjerenje: {mj}" if mj else ""))
        return True
    finally:
        con.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Raspon cijena projekata i Bitcoina, i koliko je često vrijedio. Analiza, ništa ne kupuje.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prolaz", help="što je na redu").add_argument("--mjeri", action="store_true", help="i ponovno mjerenje")
    a = ap.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass
    return 0 if prolaz(mjeri=a.mjeri) else 1


if __name__ == "__main__":
    sys.exit(main())
