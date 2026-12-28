"""What the pages may know about a followed project: plain dictionaries from lanac.db. Never raises, never writes, no network.
Unknown is None (or a missing part), never 0. A part concludes only after MIN_DANA days of its own data: until then `zakljuceno` is False
and `dana` says how many were seen.

    ima(mint)          is this token followed at all
    stanje(mint, now)  None, or {"simbol", "ts", "ponuda",
        "otkup":    {"dana", "zakljuceno", "do", "kupuje", "tokena", "usd", "spaljeno", "udio", "nacin": "ponuda" | "uzorak", "razina" (of the
                     fact), "razina_kol" (of the amount), "pada": the supply falls, "pad": its fall when it does not agree with the purchases},
        "burze":    {"dana", "zakljuceno", "racuna", "procitano", "na_burzu": {"dokazano", "vjerojatno"}, "prodano", "nepoznato", "posiljatelja",
                     "primatelji", "napunjeni": were the recipients of the payouts, the accounts the treasury filled, looked for to the end},
        "vlasnici": {"dana", "zakljuceno", "n", "vise", "isto", "manje", "novih" (not compared), "drze", "promjena"},
        "praceni":  {"dana", "zakljuceno", "ukupno", "procitano", "drzi", "kolicina", "prije"},
        "grupe":    [{"grupa", "ime", "razina", "n", "kolicina", "promjena", "novcanik" (only when it is one account)}]}
Amounts are in tokens; `promjena` is over MIN_DANA days, None without a reading that old."""
import calendar
import collections
import contextlib
import os
import sqlite3
import time

from lanac import citac as C
from lanac import posao as P

D = 86400
MIN_DANA = 7
KRETANJA_D = 30
STARO_S = 4 * D            # an older last pass is no news: nothing is said
ISTO = 0.005               # a balance within half a percent did not change
SLAGANJE = 0.35            # the two ways of measuring the buyback may differ this much and still confirm each other
PADA = 1e-5                # the supply is clearly falling when more than this share of the starting one goes in MIN_DANA days
_cfg = {}


def _projekt(mint):
    if "c" not in _cfg:
        c = C.config()
        _cfg.update(c={p["mint"]: p for p in c["projekti"]}, uzoraka=c["uzoraka_dan"])
    return _cfg["c"].get(mint)


def ima(mint):
    try:
        return _projekt(mint) is not None
    except (OSError, ValueError, KeyError):
        return False


def _dan_ts(d):
    return calendar.timegm(time.strptime(d, "%Y-%m-%d"))


def _tjedan(con, p, now):
    """(days seen, end, [(quantity bought, with a price, USD, burned)]) of the newest MIN_DANA finished days with every window of every sampled
    wallet. The end follows the readings, not the clock: before the morning pass, or after a missed one, the last read week still stands."""
    m, d0 = p["mint"], int(now) // D * D
    kih = [n["novcanik"] for n in p["novcanici"] if n.get("uzorak")]
    red = {(w, od): r for w, od, *r in con.execute("SELECT novcanik, od, do, kupljeno, s_cijenom, usd, spaljeno FROM uzorak WHERE mint=? AND od>=? AND od<?",
                                                  (m, d0 - (MIN_DANA + STARO_S // D) * D, d0))}
    dani = {}
    for i in range(1, MIN_DANA + STARO_S // D + 1):
        d = d0 - i * D
        svi = [(red.get((w, od)), kraj - od, od) for w in kih for od, kraj in P.prozori(d, _cfg["uzoraka"])]
        if svi and all(r for r, _s, _od in svi):
            # each window speaks for its own part of the day: a busy one was read for minutes, a quiet one to its end
            dani[d] = [tuple(x * dio / max(1, r[0] - od) for x in r[1:]) for r, dio, od in svi]
    najvise, kraj = 0, None
    for i in range(STARO_S // D + 1):
        n = sum(d0 - (i + j) * D in dani for j in range(1, MIN_DANA + 1))
        if n > najvise:
            najvise, kraj = n, d0 - i * D
    return najvise, kraj, [x for j in range(1, MIN_DANA + 1) for x in dani.get(kraj - j * D, ())] if kraj else []


def _otkup(con, p, now):
    dana, kraj, red = _tjedan(con, p, now)
    uz, cij_s, usd_s, spalj = (sum(x[i] for x in red) for i in range(4))
    uz = uz if dana >= MIN_DANA else None
    pon = con.execute("SELECT ts, kolicina FROM ponuda WHERE mint=? ORDER BY ts DESC", (p["mint"],)).fetchall()
    pon_t = [x for x in pon if pon[0][0] - x[0] <= (MIN_DANA + 3) * D]
    tjedno = lambda x: (x[1] - pon[0][1]) / (pon[0][0] - x[0]) * MIN_DANA * D  # noqa: E731
    stari = next((x for x in pon_t if pon[0][0] - x[0] >= (MIN_DANA - 0.5) * D), None)
    pn = tjedno(stari) if stari else None
    pada = None                  # also from fewer days than an amount needs
    if pon_t and pon[0][0] - pon_t[-1][0] >= D / 2:
        pada = tjedno(stari or pon_t[-1]) > PADA * (p.get("ponuda_pocetna") or pon[0][1])
    cijena = usd_s / cij_s if cij_s else None
    # the supply is exact but counts every burn; the sample shows that it is the project's own wallets that buy and burn
    slaze = bool(pn and uz) and abs(pn - uz) <= SLAGANJE * uz
    tokena = pn if slaze else uz
    return {"dana": dana, "zakljuceno": uz is not None, "do": kraj - D if kraj and pon and kraj < pon[0][0] // D * D else None,
            "kupuje": None if uz is None else True if uz > 0 else None if pada else False,
            "tokena": tokena, "usd": tokena * cijena if tokena is not None and cijena else None, "nacin": "ponuda" if slaze else "uzorak",
            "spaljeno": spalj > 0 if dana else None, "udio": tokena / pon[0][1] if tokena and pon and pon[0][1] else None,
            "razina": "dokazano" if uz else None if uz is None or pada else "vjerojatno", "razina_kol": "dokazano" if slaze else "vjerojatno" if uz else None,
            "pada": pada, "pad": pn if uz and pn and pn > 0 and not slaze else None,
            "do_sada": 1 - pon[0][1] / p["ponuda_pocetna"] if pon and p.get("ponuda_pocetna") else None}


def _burze(con, p, sada, now, ts, zna):
    m, isplata = p["mint"], P.zadnja_isplata(p, ts)      # what the last pass (ts) had to read
    svi = [n for n in p["novcanici"] if n["grupa"] in P.SALJU]
    cit = {r: (od, do) for r, od, do in con.execute("SELECT racun, od, do FROM citano WHERE mint=?", (m,))}
    dosta = [n for n in svi if cit.get(n["racun"], (0, 0))[1] >= (isplata if P.drzi_sve(n, sada.get(n["racun"])) else now - 9 * D)]
    b, posilj = collections.Counter(), set()
    for iz, vrsta, raz, k in con.execute("SELECT iz, vrsta, razina, SUM(kolicina) FROM kretanja WHERE mint=? AND ts>=? GROUP BY iz, vrsta, razina",
                                         (m, int(now - KRETANJA_D * D))):
        b[(vrsta, raz) if vrsta == "burza" else vrsta] += k
        if vrsta == "burza":
            posilj.add(iz)
    od = min((x[0] for x in cit.values()), default=None)
    dana = min(KRETANJA_D, int((now - od) // D)) if od else 0
    return {"dana": dana, "zakljuceno": zna["primatelj"] and dana >= MIN_DANA and len(dosta) >= 0.9 * len(svi), "racuna": len(svi), "procitano": len(dosta),
            "na_burzu": {r: b[("burza", r)] for r in ("dokazano", "vjerojatno")}, "prodano": b["prodaja"], "nepoznato": b["nepoznato"],
            "posiljatelja": len(posilj), "primatelji": zna["primatelj"], "napunjeni": zna["napunjen"]}


def _vrh(con, p, d, stanja):
    """The 20 largest accounts of a day; when that list was not read, the known ones of at least a thousandth of the supply."""
    vrh = {r for r, in con.execute("SELECT racun FROM stanje WHERE mint=? AND dan=? AND vrh=1", (p["mint"], d))}
    return vrh or {r for r, k in stanja.items() if (k or 0) >= 1e-3 * (p.get("ponuda_pocetna") or float("inf"))}


def _vlasnici(con, p, dani, sada, stari, prije):
    """The largest accounts without the project's own, exchanges and pools (and what looks like one). The change covers those that are the
    largest now or were then: who sold everything is no longer on today's list. `n`, the three counts and `drze` are the same accounts;
    `novih` are those without a reading on one of the two days."""
    grupa = {n["racun"]: n["grupa"] for n in p["novcanici"]}
    nije = {r for r, in con.execute("SELECT racun FROM racuni WHERE mint=? AND (program=1 OR burza>0)", (p["mint"],))}
    izvan = {"otkup", "riznica", "isplate", "burza", "vjerojatno_burza", "pool"}
    r = _vrh(con, p, dani[0], sada) | (_vrh(con, p, stari, prije) if prije is not None else set())
    r = [x for x in sorted(r) if grupa.get(x) not in izvan and (x in grupa or x not in nije)]
    par = [x for x in r if sada.get(x) is not None and prije.get(x) is not None] if prije is not None else []
    ovi = par or [x for x in r if sada.get(x) is not None]
    out = {"dana": (_dan_ts(dani[0]) - _dan_ts(dani[-1])) // D, "zakljuceno": bool(par), "n": len(ovi), "vise": 0, "isto": 0, "manje": 0,
           "novih": len(r) - len(ovi), "drze": sum(sada[x] for x in ovi) if ovi else None, "promjena": None}
    if par:
        for a, b in ((sada[x], prije[x]) for x in par):
            out["isto" if abs(a - b) <= ISTO * max(a, b, 1) else "vise" if a > b else "manje"] += 1
        out["promjena"] = sum(sada[x] - prije[x] for x in par)
    return out


def _praceni(con, m, now):
    r = con.execute("SELECT ts, ukupno, procitano, drzi, kolicina FROM praceni WHERE mint=? ORDER BY ts DESC", (m,)).fetchall()
    if not r or now - r[0][0] > STARO_S:
        return None
    st = next((x for x in r if r[0][0] - x[0] >= (MIN_DANA - 0.5) * D), None)
    return {"dana": round((r[0][0] - r[-1][0]) / D), "zakljuceno": st is not None, "ukupno": r[0][1], "procitano": r[0][2], "drzi": r[0][3], "kolicina": r[0][4],
            "prije": {"drzi": st[3], "kolicina": st[4]} if st else None}


def _grupe(con, p, sada, prije, trazeno):
    """The roles with their balances; one whose accounts were not looked for to the end yet, or that has none, is left out."""
    ima, out = {x["racun"] for x in p["novcanici"]}, []
    vjer = [{"grupa": "vjerojatno_burza", "racun": r, "novcanik": w} for r, w in
            con.execute("SELECT racun, novcanik FROM racuni WHERE mint=? AND burza=2 AND program=0 ORDER BY racun", (p["mint"],)) if r not in ima]
    for g, o in p["grupe"].items():
        n = [x for x in p["novcanici"] + vjer if x["grupa"] == g] if trazeno.get(g, True) else []
        if not n:
            continue
        for dio in ([[x] for x in n] if "{ime}" in o["hr"] else [n]):
            a = [sada.get(x["racun"]) for x in dio]
            b = [(prije or {}).get(x["racun"]) for x in dio]
            zna = [x for x in a if x is not None]
            par = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
            out.append({"grupa": g, "ime": dio[0].get("ime"), "razina": o["razina"], "n": len(dio), "kolicina": sum(zna) if zna else None,
                        "promjena": sum(x - y for x, y in par) if par else None, "novcanik": dio[0]["novcanik"] if len(dio) == 1 else None})
    return out


def opis(mint):
    """{group: its name and evidence in both languages} from the config."""
    return _projekt(mint)["grupe"]


def stanje(mint, now=None, path=None):
    now, path = now or time.time(), path or P.db_path()
    try:
        p = _projekt(mint)
        if p is None or not os.path.exists(path):
            return None
        with contextlib.closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.3)) as con:
            dani = [d for d, in con.execute("SELECT DISTINCT dan FROM stanje WHERE mint=? ORDER BY dan DESC", (mint,))]
            if not dani:
                return None
            ts = con.execute("SELECT MAX(ts) FROM stanje WHERE mint=? AND dan=?", (mint, dani[0])).fetchone()[0]
            if now - ts > STARO_S:
                return None
            zna, p = P.poznato(con, p), P.s_ulogama(con, p)
            uzmi = lambda d: dict(con.execute("SELECT racun, kolicina FROM stanje WHERE mint=? AND dan=?", (mint, d)))  # noqa: E731
            stari = next((d for d in dani if MIN_DANA * D <= _dan_ts(dani[0]) - _dan_ts(d) <= (MIN_DANA + 3) * D), None)
            sada, prije = uzmi(dani[0]), uzmi(stari) if stari else None
            pon = con.execute("SELECT kolicina FROM ponuda WHERE mint=? ORDER BY ts DESC LIMIT 1", (mint,)).fetchone()
            return {"simbol": p["simbol"], "ts": ts, "ponuda": pon[0] if pon else None, "otkup": _otkup(con, p, now), "burze": _burze(con, p, sada, now, ts, zna),
                    "vlasnici": _vlasnici(con, p, dani, sada, stari, prije), "praceni": _praceni(con, mint, now), "grupe": _grupe(con, p, sada, prije, zna)}
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError) as e:
        print(f"lanac: {type(e).__name__}: {str(e)[:150]}", flush=True)
        return None
