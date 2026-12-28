#!/usr/bin/env python3
"""Fixture for the ranges of the projects (28.12., prognoza/): NOT production data, never run on the server. The prices are made up: random walks with
fat tails, calm and wild times and a common part, each ending near the price of scripts/seed_projekti.py.

    python3 scripts/seed_prognoza.py DIR [DAYS]     # DIR = the DATA_DIR of a local app; DAYS of mornings already in the ledger (0: only the first)"""
import datetime as dt
import math
import os
import random
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
D = 86400
NEMIR = {"btc": .02, "bnb": .02, "eth": .029, "sol": .034, "link": .034, "aave": .037, "uni": .041, "cake": .03, "hype": .042, "ena": .06, "pump": .065, "lit": .07}


def hod(ids, dana, seme=7, nemir=None):
    """{id: [price a day]} of made-up walks that end at 1."""
    rnd, razina, out = random.Random(seme), 0.0, {i: [0.0] for i in ids}
    v = {i: (nemir or NEMIR).get(i, .036 + .002 * (n % 14)) for n, i in enumerate(ids)}
    for _ in range(dana - 1):
        razina = .97 * razina + rnd.gauss(0, .07)
        t = [rnd.gauss(0, 1) * math.sqrt(.6 / rnd.gammavariate(2.5, .4)) for _ in range(len(ids) + 1)]
        for (i, x), e in zip(out.items(), t[1:]):
            x.append(x[-1] + v[i] * math.exp(razina) * (.6 * t[0] + .8 * e))
    return {i: [math.exp(a - x[-1]) for a in x] for i, x in out.items()}


def cijene(path, now=None, dana=730, ids=None, seme=7, kratki=None):
    """Fills `serija` of projekti.db up to yesterday. kratki: {id: so many days only}."""
    from projekti import podaci as P, serija as S
    from scripts import seed_projekti as SJ
    now, ids = now or time.time(), ids or [S.BTC["id"], *(k["id"] for k in P.kartoni())]
    zadnji = dt.datetime.fromtimestamp(now, dt.timezone.utc).date().toordinal() - 1
    con = sqlite3.connect(path)
    con.executescript(S.SCHEMA)
    for i, x in hod(ids, dana, seme).items():
        px, n = {"btc": (49300, 2e7)}.get(i) or SJ.CIJENE.get(i, (1.0, 1e9))[:2]
        red = [(i, dt.date.fromordinal(zadnji - dana + 1 + j).isoformat(), px * a, px * a * n, px * a * n * .04) for j, a in enumerate(x)]
        con.executemany("INSERT OR REPLACE INTO serija VALUES (?,?,?,?,?)", red[-(kratki or {}).get(i, dana):])
    con.commit()
    con.close()


def knjiga(path, now=None, jutara=0):
    """Lets the job write its mornings one after another, the last one today."""
    from prognoza import posao
    now = now or time.time()
    for d in range(-jutara, 1):
        posao.prolaz(now + d * D, path, log=lambda *a: None)


if __name__ == "__main__":
    d = sys.argv[1]
    os.environ.setdefault("PROJEKTI_DB", os.path.join(d, "projekti.db"))
    cijene(os.environ["PROJEKTI_DB"])
    knjiga(os.path.join(d, "prognoza.db"), jutara=int(sys.argv[2]) if len(sys.argv) > 2 else 0)
