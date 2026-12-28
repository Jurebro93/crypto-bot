"""The only writer of zapisnik.db (run_sched.py: a look every hour, light). No network: it copies what other jobs of the app have already written down, every
claim with the time it was said, and judges it when its day has come. A look with nothing to do ends in a moment.

    1  the first look after a Sunday (UTC): the fingerprint of the claims that came in since the last one (at the very first look: of none). It also goes to the
       log, so that it stands outside this database too, and the older ones are worked out again
    2  the new claims
         raspon7, raspon30   the ranges a reader could see, every 7th and 30th morning: the same mornings the page of the forecast counts (prognoza/podaci,
                             pogodci), so that two pages give one number. A morning the forecast missed stays empty; one that only this job missed is taken over
                             later, because the forecast wrote it down in time
         smjer24, smjer7     every conclusion of the home page (zk in makro_sit.db) since 23 December 2026, about Bitcoin. The macro pass stored each one at
                             its own moment, before anybody knew the outcome, so these may be taken over later too
         smjer_novcic        from 1 January 2027, once a day
    3  the results

Prices: only the closes the app reads from CoinGecko, by the day (projekti/serija) and by the hour (makroinf.db, through likvidacije/podaci). The price and the
score that zk stores itself are Binance's, and nothing new may be measured on those: they are not read.
A claim whose prices are not here yet waits for the next look. A step that breaks says so in the log and the others go on.

    python3 zapisnik/posao.py prolaz
"""
import argparse
import bisect
import datetime as dt
import itertools
import json
import os
import sqlite3
import sys
import time

if __package__ in (None, ""):   # started by its path (run_sched.py)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from likvidacije import podaci as LP   # noqa: E402
from makrosit import collect as C   # noqa: E402
from prognoza import podaci as FP, raspon as R   # noqa: E402
from projekti import serija   # noqa: E402
from zapisnik import podaci as P   # noqa: E402

D = 86400
NULTI = dt.date(1970, 1, 1).toordinal()
BTC = serija.BTC["id"]
SMJER = {"smjer24": 1, "smjer7": 7}      # days until it is judged
SMJER_OD = 1797984000                    # 23.12.2026., the day the conclusion was first stored; an older row could only be a replay
SMJER_VIDLJIV_DO = None                  # the moment (UTC, in seconds) from which the home page shows no direction any more; None: it still shows one
NOVCIC_OD = 1798761600                   # 1.1.2027.
RUPA = 2 * 3600                          # an hourly close later than this is not the price of the moment
GODINA, NAJMANJE = 365, 180              # the usual share: that of the last year, from at least half of it


def _redci(path, sql, args=()):
    """Rows of another job's database, read-only; [] while that job has written nothing yet."""
    if not (os.path.exists(path) and os.path.getsize(path)):
        return []
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def udio_rasta(dani, dan, h):
    """How often (0 to 1) the price was higher than h days before, over the year that ended with the day `dan`. dani: {day number: close}."""
    x = [dani[d] > dani[d - h] for d in range(dan - GODINA + 1, dan + 1) if d in dani and d - h in dani]
    return round(sum(x) / len(x), 4) if len(x) >= NAJMANJE else None


def _cijena(sati, t):
    """Bitcoin at the moment t: the first hourly close from it on, never one before: a claim made after a sudden move must not start from the price before that
    move. None while the closes have not come that far, or when they have a hole there."""
    i = bisect.bisect_left(sati, (t,))
    return sati[i][1] if i < len(sati) and sati[i][0] - t <= RUPA else None


def _tocno(x, lo, hi):
    """Was it so, 1 or 0. None when there was nothing to judge, and for a direction whose price ended exactly where it began: that is neither up nor down."""
    if lo is not None and hi is not None:
        return int(lo <= x <= hi)
    od = hi if lo is None else lo
    return None if od is None or x == od else int((x > od) == (hi is None))


# ---------- the steps of a look: (con, now, hourly closes, daily closes) -> a few words for the log ---------------------------

def otisak(con, now, _sati, _dani):
    """Seals what was said up to now. A claim that somebody changed past the triggers shows in the older fingerprints."""
    tjedan = "{0}-W{1:02d}".format(*dt.datetime.fromtimestamp(now - 7 * D, dt.timezone.utc).isocalendar())      # the last week that is over
    if (con.execute("SELECT MAX(tjedan) FROM otisak").fetchone()[0] or "") >= tjedan:       # also when the clock of the server went back
        return ""
    redovi = con.execute(f"SELECT {P.STALNO} FROM tvrdnja ORDER BY id")
    lose = [t for t, n, sha in con.execute("SELECT tjedan, n, sha FROM otisak ORDER BY tjedan") if P.sha(itertools.islice(redovi, n)) != sha]
    novi = redovi.fetchall()
    sha = P.sha(novi)
    con.execute("INSERT INTO otisak VALUES (?,?,?,?)", (tjedan, len(novi), sha, now))
    return f"otisak {tjedan}: redaka {len(novi)}, sha256 {sha}" + (f"; NE SLAŽE SE OTISAK {', '.join(lose)}" if lose else "")


def rasponi(con, _now, _sati, _dani):
    """The ranges of the counted mornings from the newest one here on (a coin may still join it), with the share of the check of the past that stood beside them."""
    out = []
    for h in R.H:
        vrsta = f"raspon{h}"
        jutro = (con.execute("SELECT MAX(rok) FROM tvrdnja WHERE vrsta=?", (vrsta,)).fetchone()[0] or 0) // D - h - 1
        redovi = _redci(FP.db_path(), """SELECT dan, id, ts, verzija, lo, hi, (SELECT json_extract(v, ?) FROM mjerenja m WHERE m.dan<=z.dan ORDER BY m.dan DESC LIMIT 1)
            FROM zapis z WHERE h=? AND dan>=? AND prikazano=1 AND (dan - (SELECT MIN(dan) FROM stanja)) % h = 0""", (f'$.raspon."{h}".unutar', h, jutro))
        n = con.executemany(P.UPIS, [P.redak(vrsta, i, ts, v, 1, rok=(dan + h + 1) * D, p=R.CILJ, lo=lo, hi=hi, osnova=round(od100 / 100, 4), izvor_id=f"{dan}/{i}/{h}")
                                     for dan, i, ts, v, lo, hi, od100 in redovi]).rowcount
        out += [f"{vrsta} {n}"] if n > 0 else []
    return ", ".join(out)


def smjerovi(con, now, sati, dani):
    """The conclusions stored since the last copied one, each as two claims: a day and a week later."""
    zadnji = con.execute("SELECT MAX(kad) FROM tvrdnja WHERE vrsta='smjer24'").fetchone()[0] or SMJER_OD - 1
    redovi, novo = _redci(C.DB, "SELECT ts, src, model, lean, data FROM zk WHERE ts>? ORDER BY ts", (zadnji,)), []
    for ts, src, model, lean, data in redovi:
        udjeli = {vrsta: udio_rasta(dani, ts // D - 1, h) for vrsta, h in SMJER.items()}
        if not sati or sati[-1][0] < ts or None in udjeli.values():
            break                                          # its prices are not here yet; the later ones wait with it
        px, tekst = _cijena(sati, ts), json.loads(data)
        for vrsta, h in SMJER.items():
            u = udjeli[vrsta]        # "even", or an hour without a price: it says nothing that could be judged and is only kept
            lo, hi, osnova = {"up": (px, None, u), "down": (None, px, round(1 - u, 4))}.get(px and lean, (None, None, None))
            novo.append(P.redak(vrsta, BTC, ts, f"{src}/{model}" if model else src, int(SMJER_VIDLJIV_DO is None or ts < SMJER_VIDLJIV_DO),
                                hr=tekst.get("conclusion_hr"), en=tekst.get("conclusion_en"), rok=ts + h * D, lo=lo, hi=hi, osnova=osnova, izvor_id=str(ts)))
    con.executemany(P.UPIS, novo)
    n = len(novo) // len(SMJER)
    ceka = redovi[n:]
    return ", ".join([f"{vrsta} {n}" for vrsta in SMJER if n] + ([f"zaključaka bez cijene: {len(ceka)}"] if ceka and now - ceka[0][0] > D else []))


def novcic(con, now, _sati, dani):
    """From the close of yesterday to that of today (UTC): the price rises as often as it did in the last year. Says nothing about today, and that is the point."""
    dan = now // D - 1
    p, rok = udio_rasta(dani, dan, 1), (dan + 2) * D
    if now < NOVCIC_OD or dan not in dani or p is None or con.execute("SELECT 1 FROM tvrdnja WHERE vrsta='smjer_novcic' AND rok=?", (rok,)).fetchone():
        return ""
    con.execute(P.UPIS, P.redak("smjer_novcic", BTC, now, "1", 0, rok=rok, p=p, lo=dani[dan], osnova=p))
    return "smjer_novcic 1"


def _ishod(vrsta, rok, izvor_id, sati, dani):
    """The price on the day of a claim, None while it is not known. For a range the one its own job wrote: one verdict in the app, not two."""
    if vrsta.startswith("raspon"):
        r = _redci(FP.db_path(), "SELECT ishod FROM zapis WHERE dan=? AND id=? AND h=?", izvor_id.split("/"))
        return r[0][0] if r else None
    return _cijena(sati, rok) if vrsta in SMJER else dani.get(rok // D - 1) if vrsta == "smjer_novcic" else None


def ocijeni(con, now, sati, dani):
    """The price of the day for every claim that has come due. One whose price is not here yet waits."""
    novo = []
    for i, vrsta, rok, lo, hi, izvor_id in con.execute("SELECT id, vrsta, rok, lo, hi, izvor_id FROM tvrdnja WHERE ocijenjeno IS NULL AND rok<=?", (now,)).fetchall():
        x = _ishod(vrsta, rok, izvor_id, sati, dani)
        if x is not None:
            novo.append((x, _tocno(x, lo, hi), now, i))
    con.executemany("UPDATE tvrdnja SET ishod=?, tocno=?, ocijenjeno=? WHERE id=?", novo)
    return f"ishoda {len(novo)}" if novo else ""


def prolaz(now=None, path=None, log=print):
    """One look; False when a step broke."""
    now, uredno, red = int(now or time.time()), True, []
    sati = LP.cijene(now)["BTC"]
    dani = {dt.date.fromisoformat(d).toordinal() - NULTI: px for d, px, _mc, _vol in serija.niz(BTC, now)}
    con = sqlite3.connect(path or P.db_path(), timeout=30)
    try:
        con.executescript(P.SCHEMA)
        for korak in (otisak, rasponi, smjerovi, novcic, ocijeni):
            try:
                with con:
                    red.append(korak(con, now, sati, dani))
            except Exception as e:  # noqa: BLE001 - one source never stops the others
                log(f"zapisnik, {korak.__name__}: {type(e).__name__}: {e}"[:200])
                uredno = False
        if any(red):
            log("zapisnik: " + "; ".join(x for x in red if x))
        return uredno
    finally:
        con.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Zapisnik: što smo rekli o tržištu i što je bilo. Analiza, ništa ne kupuje.")
    ap.add_argument("cmd", choices=("prolaz",))
    ap.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass
    return 0 if prolaz() else 1


if __name__ == "__main__":
    sys.exit(main())
