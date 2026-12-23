"""Shadow record of the health rule (23.12.): does hiding help? Every young token the rule looked at is written down
once per outcome with its reason and price, and read again after 1 and 7 days, the shown and the hidden ones alike.

  dokaz_ulaz    (mint, verzija, ishod) the FIRST time a token got that outcome: when, the code, the facts seen, whether
                the quality gate let it through, price, value, volume, traders, holders, age. Never rewritten: a token
                shown first and hidden after its fall stays in the shown group, or the rule would grade its own repairs.
  dokaz_ishod   (mint, verzija, ishod, dan) what it was worth 1 and 7 days later. stanje: "ok", "mrtav" (missing from two
                answers at least an hour apart that did carry other tokens), "propusteno" (we did not read in time).

Prices are Jupiter's at both ends, from the batch veliki/provjera.py reads anyway (a due token that is no longer
followed rides in the same request). A changed rule gets a new VERZIJA; old rows stay. The tables live in midcap.db,
same single writer. Nothing here is shown to users: sazetak() answers None until both groups are large enough, and it
scores on 7 days (after one day staged tokens still look BETTER than the rest: 48 % against 19 % higher, 23.12.).

    python3 -m kvaliteta.dokaz      # the counts, and the comparison once there is one (for us)
"""
import json
import sqlite3
import statistics

from kvaliteta import zdravlje

VERZIJA = 1
DANI = {1: 1.0, 7: 2.0}          # day -> how many days late it may still be read
MIN_N = 50                       # independent tokens per group before anything is said
D, H = 86400, 3600
SCHEMA = """
CREATE TABLE IF NOT EXISTS dokaz_ulaz (mint TEXT, verzija INTEGER, ishod TEXT, ts INTEGER, kod TEXT, znakovi TEXT,
    vrata_ok INTEGER, simbol TEXT, cijena REAL, mcap REAL, liq REAL, vol24 REAL, trg24 INTEGER, vlasnici INTEGER,
    rodjen INTEGER, clan INTEGER, PRIMARY KEY (mint, verzija, ishod));
CREATE TABLE IF NOT EXISTS dokaz_ishod (mint TEXT, verzija INTEGER, ishod TEXT, dan INTEGER, ts INTEGER, stanje TEXT,
    cijena REAL, mcap REAL, vol24 REAL, nema_ts INTEGER, PRIMARY KEY (mint, verzija, ishod, dan));
"""


def upisi(con, mint, st, c, vrata_ok, simbol=None, clan=1, now=0):
    """The first row of this outcome; nothing without a price or for a token the rule does not judge."""
    if not c.get("cijena") or not (zdravlje.mlad(c.get("rodjen"), now) or st["ishod"] == zdravlje.NEZDRAV):
        return 0
    return con.execute("INSERT OR IGNORE INTO dokaz_ulaz VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (mint, VERZIJA, st["ishod"], int(now), st["kod"], json.dumps(st["znakovi"]), int(bool(vrata_ok)),
                        simbol, c["cijena"], c.get("mcap"), c.get("liq"), c.get("vol24"), c.get("trg24"),
                        c.get("vlasnici"), c.get("rodjen"), int(bool(clan)))).rowcount


def _dospjeli(con, now):
    out = []
    for dan, kasni in DANI.items():
        out += [(m, v, i, dan, nema, now - ts > (dan + kasni) * D) for m, v, i, ts, nema in con.execute(
            "SELECT u.mint, u.verzija, u.ishod, u.ts, o.nema_ts FROM dokaz_ulaz u LEFT JOIN dokaz_ishod o ON o.mint=u.mint "
            "AND o.verzija=u.verzija AND o.ishod=u.ishod AND o.dan=? WHERE u.ts <= ? AND o.stanje IS NULL ORDER BY u.ts "
            "LIMIT 200", (dan, int(now - dan * D)))]
    return out


def dospjeli(con, now):
    """The mints whose 1 or 7 day reading is due (to ride in the next batch); one asked in vain rests an hour."""
    return list(dict.fromkeys(m for m, _v, _i, _d, nema, kasno in _dospjeli(con, now)
                              if not kasno and (not nema or now - nema >= H)))


def ishodi(con, procitano, trazeno, now):
    """Write the due outcomes from one round. procitano: {mint: facts}, trazeno: the mints whose batch was answered."""
    n = 0
    for m, v, i, dan, nema, kasno in _dospjeli(con, now):
        c, st = procitano.get(m), None
        if kasno:
            st, c = "propusteno", {}
        elif c and c.get("cijena"):
            st = "ok"
        elif m in trazeno:
            st, c = ("mrtav" if nema and now - nema >= H else None), {}
            nema = nema or int(now)
        else:
            continue
        con.execute("INSERT OR REPLACE INTO dokaz_ishod VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (m, v, i, dan, int(now), st, c.get("cijena"), c.get("mcap"), c.get("vol24"), nema))
        n += st is not None
    return n


def brojevi(con):
    """{"ulaza": {outcome: n}, "izmjereno7": n} for the collector's hourly line."""
    try:
        u = dict(con.execute("SELECT ishod, COUNT(*) FROM dokaz_ulaz WHERE verzija=? GROUP BY ishod", (VERZIJA,)))
        n = con.execute("SELECT COUNT(*) FROM dokaz_ishod WHERE verzija=? AND dan=7 AND stanje IN ('ok','mrtav')",
                        (VERZIJA,)).fetchone()[0]
        return {"ulaza": u, "izmjereno7": n}
    except sqlite3.Error:
        return {"ulaza": {}, "izmjereno7": 0}


def sazetak(con, dan=7, min_n=MIN_N):
    """{"prikazan": {...}, "skriven": {...}} with n, share that lost over 90 %, share that kept at least half, median
    multiple; None until each group has min_n independent tokens. The group is the token's first real verdict; copies
    with one symbol on one day count once (one operator)."""
    try:
        rows = con.execute(
            "SELECT u.ishod, u.vrata_ok, u.simbol, u.ts, u.cijena, o.stanje, o.cijena, u.mint FROM dokaz_ulaz u JOIN "
            "dokaz_ishod o ON o.mint=u.mint AND o.verzija=u.verzija AND o.ishod=u.ishod WHERE u.verzija=? AND o.dan=? AND "
            "o.stanje IN ('ok','mrtav') AND u.ishod<>? ORDER BY u.ts, u.mint",
            (VERZIJA, dan, zdravlje.NEPROVJEREN)).fetchall()
    except sqlite3.Error:
        return None
    grupe, mint_vidjen, par = {"prikazan": [], "skriven": []}, set(), set()
    for ishod, vrata_ok, sim, ts, c0, st, c1, mint in rows:
        k = ((sim or mint).lower(), ts // D)
        if mint in mint_vidjen or k in par:
            continue
        mint_vidjen.add(mint)
        par.add(k)
        if ishod == zdravlje.ZDRAV and not vrata_ok:
            continue                       # hidden by the older gate: neither group of this rule
        grupe["prikazan" if ishod == zdravlje.ZDRAV else "skriven"].append((c1 or 0) / c0 if st == "ok" else 0.0)
    if min(map(len, grupe.values())) < min_n:
        return None
    return {g: {"n": len(x), "pao90": sum(v < 0.1 for v in x) / len(x), "pola": sum(v >= 0.5 for v in x) / len(x),
                "medijan": statistics.median(x)} for g, x in grupe.items()}


if __name__ == "__main__":
    from veliki import midcap
    _con = midcap.ro()
    print("nema midcap.db" if _con is None else json.dumps(
        {**brojevi(_con), "usporedba": sazetak(_con) or "još se mjeri"}, ensure_ascii=False, indent=1))
