"""The daily job (run_sched.py looks every three hours, the job decides itself), the only writer of silom.db.

1  The start: the past (pocetak.json.gz) is poured in once, and Bitcoin's price for its hours is asked of the exchange, one request: the repository is public and holds none.
2  The finished days that are still missing, the newest first, at most NAJVISE_DANA a look, from 12:00 UTC on (the archive adds a day around 10 to 12 UTC of the next one):
     the day's forced closings     one file, about 2 MB, read by citaj.py in a short child process under the lock of the heavy jobs
     the hour's trading and price  the exchange's own hourly candles: one request a coin for the whole look, PACE_S apart (210 of the 1,200 weight a minute it allows)
     the picture of the open bets  one file, about 28 MB, taken just after midnight UTC of that day. Some days have none: it is asked for again only SLIKA_D days long
   Only with the two keys in the environment (s3.KLJUCEVI); without them no day is asked for and the page goes on with the past. A day that the candles no longer reach
   (some 207 days back) is not asked for either: such a hole is for povijest.py.
A day's hours are written whole or not at all, in one step, and a day that is stored is not asked for again. A file that is not there yet, an error or a cut answer changes
nothing: the reason goes into `prolaz` and the log and the next look tries again; GRESAKA errors end the look. A day costs about 30 MB (900 MB a month, 100 GB
are free), 30 requests to the exchange and a few seconds of processor. The archive's files hold addresses: they live in a temporary folder and are deleted right after reading.

    python3 silom/posao.py prolaz      what is due
    python3 silom/posao.py stanje      what is stored and what the page says
"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile
import time
import urllib.error

if __package__ in (None, ""):   # started by its path (run_sched.py)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from silom import podaci as P, radi, s3  # noqa: E402

H, D = 3600, 86400
OVDJE = os.path.dirname(os.path.abspath(__file__))
MAPA = "by_dex/hyperliquid/"
OD_SATA, NAJVISE_DANA, GRESAKA, SLIKA_D = 12, 5, 2, 3
PACE_S, ODMOR_S, SVIJECA = 6, 60, 5000
DIO = 6 * H                       # a whole day has a forced closing somewhere in each of its quarters, as all 511 days since July 2025 had; a file that ends at noon has not
SATI_PROMETA = 20                 # and so many hours of Bitcoin's trading, the last one among them: else the answer was cut. A hole inside the day is the exchange's own
BRAVA_S = 1800                    # so long a look waits for a heavy job to end


# ---------- the archive ---------------------------------------------------------------------------------------------------

def zbroji(vrsta, put):
    """The rows of citaj.py for one file, from a child process that gives its memory back and never sees the keys."""
    from ops import heavy
    r = heavy.run([sys.executable, os.path.join(OVDJE, "citaj.py"), vrsta, put], wait=BRAVA_S, capture_output=True, text=True, timeout=300,
                  env={k: v for k, v in os.environ.items() if k not in s3.KLJUCEVI})
    if r is None:
        raise ValueError("težak posao predugo drži bravu")
    if r.returncode:
        raise ValueError(f"čitanje nije uspjelo: {(r.stderr.strip().splitlines() or ['?'])[-1]}"[:160])
    return json.loads(r.stdout)


def _datoteka(arhiva, ime, vrsta, zbroji):
    """(rows, bytes) of one file of the archive."""
    with tempfile.TemporaryDirectory(prefix="silom-") as d:
        put = os.path.join(d, "dan.parquet")
        n = arhiva.skini(ime, put)
        red = zbroji(vrsta, put)
    if not red:
        raise ValueError(f"{vrsta}: prazna datoteka")
    return red, n


# ---------- the exchange --------------------------------------------------------------------------------------------------

def _pitaj(body):
    from makrosit import collect as C
    return C._json(C.HL, body=body)


def _svijeca(body, pitaj, spavaj):
    """One answer, patient with a busy exchange; [] for a coin it does not know, which it says with a 500 too."""
    for zadnji in (False, False, False, True):
        try:
            return pitaj(body) or []
        except urllib.error.HTTPError as e:
            if zadnji and e.code == 500:
                return []
            if zadnji or e.code not in (429, 500):
                raise
        spavaj(ODMOR_S)


def svijece(od, now, pitaj=_pitaj, spavaj=time.sleep, coini=P.COINI):
    """{(coin, hour): (all trading of the hour in $, its last price)} since od. The volume is in coins; times the middle of open, high, low and close it is the
    hour's dollars to within 1 % (checked on 3 and 5 December 2026 against the minutes). Raises when the exchange does not answer: a day without its trading waits."""
    out, od = {}, max(od, int(now) // H * H - SVIJECA * H)
    for i, c in enumerate(coini):
        if i:
            spavaj(PACE_S)
        for r in _svijeca({"type": "candleSnapshot", "req": {"coin": c, "interval": "1h", "startTime": od * 1000, "endTime": int(now) * 1000}}, pitaj, spavaj):
            o, h, lo, z, v = (float(r[k]) for k in ("o", "h", "l", "c", "v"))
            out[c, r["t"] // 1000] = v * (o + h + lo + z) / 4, z
        if not out:                          # not even Bitcoin
            raise ValueError("burza nema svijeća")
    return out


# ---------- one day ---------------------------------------------------------------------------------------------------------

def cijeli(dan, zatv):
    """Raises unless the closings (the rows of citaj.py) are of that day, and of the whole of it."""
    if any(r[0] // D != dan for r in zatv) or len({r[0] // DIO for r in zatv}) < D // DIO:
        raise ValueError("datoteka nije od tog dana ili nije cijela")


def sati_dana(dan, zatv, sv):
    """The rows of sila_h of one day: every hour of every coin that trades, an hour without a forced closing as 0. Raises when Bitcoin's trading is not that day, whole."""
    promet = [sat for sat in range(dan * D, dan * D + D, H) if (P.COIN, sat) in sv]
    if len(promet) < SATI_PROMETA or promet[-1] != dan * D + D - H:
        raise ValueError("burza nije dala cijeli dan")
    ima = {(c, sat): x for sat, c, *x in zatv}
    return [(sat, c, *ima.get((c, sat), (0, 0, 0, 0)), *sv.get((c, sat), (None, None))) for c in (*P.COINI, P.SVE) for sat in range(dan * D, dan * D + D, H)
            if c == P.SVE or (c, sat) in sv or (c, sat) in ima]


def na_redu(con, now):
    """The finished days with something missing, the newest first: one without its hours, or one of the last SLIKA_D without its picture of the open bets."""
    jucer, prvi = int(now // D) - 1, int((now - SVIJECA * H) // D) + 1                 # prvi: the first day the candles reach whole
    sati = {d for d, in con.execute("SELECT DISTINCT sat / 86400 FROM sila_h WHERE coin=?", (P.SVE,))}
    slike = {d for d, in con.execute("SELECT DISTINCT dan FROM puca_d")}
    return [d for d in range(jucer, max(prvi, min(sati, default=jucer)) - 1, -1) if d not in sati or (d > jucer - SLIKA_D and P.dan_od(d * D) not in slike)][:NAJVISE_DANA]


def _greska(e):
    """What went wrong, for the log: no address of a request in it."""
    return f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else (str(e) if isinstance(e, ValueError) else type(e).__name__)[:160]


def dani(con, red, now, arhiva, pitaj=_pitaj, zbroji=zbroji, spavaj=time.sleep, log=print):
    """Reads the days of na_redu(); False when there were errors and not one file came."""
    sv, ima, gresaka = None, False, 0
    for dan in red:
        ime, bajtova, greska = P.dan_od(dan * D), 0, None
        try:
            if not con.execute("SELECT 1 FROM sila_h WHERE coin=? AND sat>=? AND sat<?", (P.SVE, dan * D, dan * D + D)).fetchone():
                zatv, bajtova = _datoteka(arhiva, f"{MAPA}fills/perp/liquidations/date={ime}/fills.parquet", "zatvoreno", zbroji)
                cijeli(dan, zatv)
                sv = sv or svijece(min(red) * D, now, pitaj, spavaj)
                with con:
                    con.executemany("INSERT OR REPLACE INTO sila_h VALUES (?,?,?,?,?,?,?,?)", sati_dana(dan, zatv, sv))
            slike = [x for x in arhiva.popis(f"{MAPA}snapshots/perp/date={ime}/") if x.endswith(".parquet")]
            if slike:
                puca, n = _datoteka(arhiva, max(slike), "polozaji", zbroji)
                bajtova += n
                with con:
                    con.executemany("INSERT OR REPLACE INTO puca_d VALUES (?,?,?,?,?,?,?,?,?)", [(ime, *r) for r in puca])
            greska, ima = None if slike else "nema slike otvorenih oklada", ima or bajtova > 0
        except Exception as e:  # noqa: BLE001 - a day that failed is tried again at the next look, what is stored stays as it is
            greska = _greska(e)
            gresaka += getattr(e, "code", None) != 404                  # a file that is not there yet is no error
        with con:
            con.execute("INSERT INTO prolaz VALUES (?,?,?,?) ON CONFLICT (dan) DO UPDATE SET ts=excluded.ts, bajtova=bajtova+excluded.bajtova, greska=excluded.greska",
                        (ime, int(now), bajtova, greska))
        log(f"oklade na silu {ime}: {greska or 'upisano'}, {bajtova / 1e6:.1f} MB")
        if gresaka >= GRESAKA:
            break
    return ima or not gresaka


# ---------- the look ----------------------------------------------------------------------------------------------------------

def pocni(con, log=print, izvor=P.POCETAK):
    """Pours the past in, once; what is stored already stays."""
    if con.execute("SELECT 1 FROM prolaz WHERE dan='pocetak'").fetchone():
        return
    sati, puca = P.pocetak(izvor)
    with con:
        n = con.executemany("INSERT OR IGNORE INTO sila_h VALUES (?,?,?,?,?,?,?,?)", sati).rowcount
        m = con.executemany("INSERT OR IGNORE INTO puca_d VALUES (?,?,?,?,?,?,?,?,?)", puca).rowcount
        con.execute("INSERT INTO prolaz VALUES ('pocetak', ?, 0, NULL)", (int(time.time()),))
    log(f"oklade na silu: početak upisan, sati {n}, koraka {m}")


def cijene(con, now, log=print, pitaj=_pitaj, spavaj=time.sleep, **_):
    """Bitcoin's price for the hours that came without one, once. While it is missing the page has only what needs no price."""
    od, = con.execute("SELECT MIN(sat) FROM sila_h WHERE coin=? AND promet IS NOT NULL AND px IS NULL AND sat>?", (P.COIN, int(now) // H * H - SVIJECA * H)).fetchone()
    if od is None:
        return
    try:
        sv = svijece(od, now, pitaj, spavaj, (P.COIN,))
    except Exception as e:  # noqa: BLE001 - the next look asks again
        log(f"oklade na silu: cijena Bitcoina još ne: {_greska(e)}")
        return
    with con:
        n = con.executemany("UPDATE sila_h SET px=? WHERE coin=? AND sat=? AND px IS NULL", [(px, c, sat) for (c, sat), (_promet, px) in sv.items()]).rowcount
    log(f"oklade na silu: cijena Bitcoina upisana, sati {n}")


def prolaz(now=None, path=None, log=print, arhiva=None, **mreza):
    """One look. False only when days were due, it ended with an error and not one came. arhiva and mreza: the network of the tests."""
    if not radi():
        log("oklade na silu: isključeno (silom/config.json)")
        return True
    now, kljuc, con = now or time.time(), s3.kljucevi(), sqlite3.connect(path or P.db_path(), timeout=30)
    try:
        con.executescript(P.SCHEMA)
        pocni(con, log)
        cijene(con, now, log, **mreza)
        if not (arhiva or kljuc):
            log("oklade na silu: bez ključeva arhive, ostaje povijest")
            return True
        red = na_redu(con, now) if now % D >= OD_SATA * H else []
        return not red or dani(con, red, now, arhiva or s3.Citac(kljuc), log=log, **mreza)
    finally:
        con.close()


def stanje(log=print):
    from ui import silomstr
    v = P.citaj(pregled=radi())
    log(f"do {v['dani'][-1]['dan']}, slika oklada {(v['slika'] or {}).get('dan')}: {silomstr.recenica_pucanja('hr', v, time.time())}" if v else "oklade na silu: isključeno ili nema podataka")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Oklade zatvorene na silu. Analiza, ništa ne kupuje.")
    ap.add_argument("cmd", choices=("prolaz", "stanje"))
    a = ap.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass
    if a.cmd == "stanje":
        stanje()
        return 0
    from ops import heavy
    if heavy.night_hours() is not None and heavy.night_now():
        return 0
    return 0 if prolaz(log=lambda s: print(s, flush=True)) else 1


if __name__ == "__main__":
    sys.exit(main())
