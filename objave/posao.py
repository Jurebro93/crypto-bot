"""The daily job: find the facts, write down at most MAX_DAN new drafts. Reads our own databases, writes only objave.db; no network.

What is chosen: one draft of a kind a day, the kind that has waited longest first; at most MAX_IMENA of them name a token. The same
fact comes again only after PONOVI days, a kind after its RAZMAK, a token (whatever the fact) after TOKEN_D, dismissed or not. A
source that fails costs only its own kind. The log says what each kind had, so the first run on the server shows the coverage.

    python3 objave/posao.py prolaz | stanje
"""
import datetime as dt
import os
import sys
import time

if __name__ == "__main__":   # run as a file: the repo root on the path, not objave/
    _HERE = os.path.dirname(os.path.abspath(__file__))
    sys.path = [os.path.dirname(_HERE)] + [p for p in sys.path if os.path.abspath(p or ".") != _HERE]

from objave import cinjenice, store, tekst   # noqa: E402

D = 86400
PREFIX = "objave: "
MAX_DAN, MAX_IMENA = 3, 2
MAX_OTVORENIH = 8          # the owner has not looked for days: no pile
TOKEN_D = 30
PONOVI = {"bitcoin": 2, "novcanici": 30, "volumen": 60, "holderi": 60, "raspolozenje": 14}      # days; not named here: never again
RAZMAK = {"bitcoin": 1, "novcanici": 2, "volumen": 3, "holderi": 3, "raspolozenje": 7, "namjesteni": 7, "bondanje": 5}


def _danas(now):
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.fromtimestamp(now, ZoneInfo("Europe/Zagreb")).date().isoformat()
    except Exception:  # noqa: BLE001 - no time zone data
        return dt.datetime.fromtimestamp(now, dt.timezone.utc).date().isoformat()


def smije_opet(con, k, now):
    """Not a repeat: neither this fact, nor this kind too soon, nor this token."""
    r = con.execute("SELECT MAX(ts) FROM nacrt WHERE kljuc=?", (k["kljuc"],)).fetchone()[0]
    if r and (k["vrsta"] not in PONOVI or now - r < PONOVI[k["vrsta"]] * D - D // 4):
        return False
    r = con.execute("SELECT MAX(ts) FROM nacrt WHERE vrsta=?", (k["vrsta"],)).fetchone()[0]
    if r and now - r < RAZMAK[k["vrsta"]] * D - D // 4:
        return False
    if k.get("mint"):
        r = con.execute("SELECT MAX(ts) FROM nacrt WHERE mint=?", (k["mint"],)).fetchone()[0]
        return not r or now - r >= TOKEN_D * D
    return True


def prolaz(now=None, path=None, log=print):
    """One day's drafts. True when the day is done, also with nothing to say; False only when every source failed."""
    now = int(now or time.time())
    danas, con = _danas(now), store.connect(path)
    try:
        danas_n, danas_imena = con.execute("SELECT COUNT(*), COUNT(mint) FROM nacrt WHERE dan=?", (danas,)).fetchone()
        otvoreno = con.execute("SELECT COUNT(*) FROM nacrt WHERE istek > ? AND stanje=?", (now, store.NOVO)).fetchone()[0]
        mjesta = min(MAX_DAN - danas_n, MAX_OTVORENIH - otvoreno)
        if mjesta <= 0:
            log(f"{PREFIX}danas već {danas_n}, neviđenih {otvoreno}: ništa novo")
            return True
        svi, stanje, palo = {}, [], 0
        for v, f in cinjenice.IZVORI.items():
            t0 = time.monotonic()
            try:
                nadeno = f(now)
            except Exception as e:  # noqa: BLE001 - one source never costs the others
                palo += 1
                stanje.append(f"{v} greška ({type(e).__name__}: {str(e)[:80]})")
                continue
            svi[v] = sorted(nadeno, key=lambda k: -k["jak"])
            stanje.append(f"{v} {len(nadeno)} ({time.monotonic() - t0:.1f} s)")
        cekaju = dict(con.execute("SELECT vrsta, MAX(ts) FROM nacrt GROUP BY vrsta"))
        novo = []
        for v in sorted(svi, key=lambda v: cekaju.get(v) or 0):        # stable: IZVORI's order among those never used
            if len(novo) >= mjesta:
                break
            for k in svi[v]:
                if k["mint"] and danas_imena + sum(1 for x in novo if x["mint"]) >= MAX_IMENA:
                    break
                if not smije_opet(con, k, now) or k["istek"] <= now:
                    continue
                if k["mint"]:
                    if k["mint"] in {x["mint"] for x in novo}:
                        continue
                    k = dict(k, slug=cinjenice._slugovi([k["mint"]]).get(k["mint"]))
                if tekst.napisi(k) is None:
                    stanje.append(f"{v}: tekst ne prolazi pravila")
                    continue
                novo.append(k)
                break
        for k in novo:
            store.dodaj(con, k, now, danas)
        con.commit()
        log(f"{PREFIX}nađeno: {'; '.join(stanje)}")
        log(f"{PREFIX}novih nacrta {len(novo)} ({', '.join(k['vrsta'] for k in novo) or 'nema'}), neviđenih {otvoreno + len(novo)}")
        return palo < len(cinjenice.IZVORI)
    finally:
        con.rollback()
        con.close()


def stanje(path=None, log=print):
    con = store.ro(path)
    if con is None:
        log(f"{PREFIX}još nema baze")
        return
    try:
        for v, s, n in con.execute("SELECT vrsta, stanje, COUNT(*) FROM nacrt GROUP BY 1, 2 ORDER BY 1, 2"):
            log(f"{PREFIX}{v} {s} {n}")
    finally:
        con.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["prolaz"]:
        sys.exit(0 if prolaz() else 1)
    stanje()
