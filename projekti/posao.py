"""The daily reading of projekti.db (run_sched.py, 09:25 Zagreb and once after the first start). Light: it waits on the network.

At most NAJVISE = 21 calls a pass, all through the app's own CoinGecko client and budget (event_calendar/http, job "projekti"):
one /coins/markets for the value and the amount of all tokens, and one /companies/public_treasury per coin for the listed
companies that hold it. At most PROLAZA passes a day, whatever fails. No key of its own, no new subscription, no AI.

Each call fails alone. What came decides the state of the day's row:
    ok         a whole answer. Companies with an amount of 0 are left out; none left = "no company we know of" (n 0)
    ne prati   the source does not follow the coin (its 404): we know nothing. Asked again after NEPRACEN_D days
    odbijeno   an error, a strange form, or a jump by a factor against the last good day; a jump that comes back the same on
               POTVRDA days in a row is real and is taken
The pages keep the last good row. TRI_429 times "too many requests" in a row end the pass, the rest is read tomorrow. When
nothing at all came, nothing is written and the job fails (the scheduler tries again).

    python3 projekti/posao.py prolaz [--ponovo]    the daily pass; without --ponovo a second run on the same day ends at once
    python3 projekti/posao.py stanje               what the pages would read, and what ran out or is due for a check
"""
import argparse
import json
import math
import os
import sqlite3
import sys
import time
import urllib.error

if __package__ in (None, ""):   # started by its path (run_sched.py)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from event_calendar import http   # noqa: E402
from projekti import podaci as P   # noqa: E402

D = 86400
CG = "https://api.coingecko.com/api/v3"
NAJVISE, PROLAZA, TRI_429 = 21, 3, 3
RAZMAK_S, TTL = 2.0, 3600
SKOK, SKOK_MC, USPOREDI_D = 2.0, 3.0, 10     # a change overnight by this factor is not believed at once; older rows do not compare
POTVRDA, BLIZU = 3, 1.3
NEPRACEN_D = 7
PRVIH = 20             # companies kept per coin


def _broj(v):
    """A finite number >= 0, else None."""
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0
    return float(v) if ok else None


def _cg(put, params=None):
    # a 404 of our own access is the answer "I do not follow it"; asked again in public it could come back as a 429
    return http.cg_get_json(CG + put, params, ttl=TTL, retries=1, konacno=(404,))


def procitaj_tvrtke(d):
    """(amount in all, [{"ime", "kolicina", "usd", "nabavno"}]) of one answer; raises on a strange form."""
    if not isinstance(d, dict) or not isinstance(d.get("companies"), list):
        raise ValueError("čudan oblik")
    popis = []
    for x in d["companies"]:
        n = _broj(x.get("total_holdings")) if isinstance(x, dict) else None
        if n is None or not x.get("name"):
            raise ValueError("čudan redak")
        if n > 0:
            popis.append({"ime": str(x["name"])[:80], "kolicina": n, "usd": _broj(x.get("total_current_value_usd")) or None,
                          "nabavno": _broj(x.get("total_entry_value_usd")) or None})      # 0 = the source does not know it
    popis.sort(key=lambda x: -x["kolicina"])
    ukupno, svi = _broj(d.get("total_holdings")), sum(x["kolicina"] for x in popis)
    if popis and ukupno and not (1 / 1.1 < svi / ukupno < 1.1):
        raise ValueError("zbroj se ne slaže")
    if not popis and ukupno:
        raise ValueError("zbroj bez tvrtki")
    return svi, popis


def _skok(con, tablica, polje, id, dan, v, faktor, now):
    """Is v a jump against the last good row that has not yet come POTVRDA days in a row."""
    z = con.execute(f"SELECT {polje} FROM {tablica} WHERE id=? AND stanje='ok' AND dan<? AND ts>? ORDER BY dan DESC LIMIT 1",
                    (id, dan, now - USPOREDI_D * D)).fetchone()
    if z is None or not z[0] or (v and 1 / faktor <= v / z[0] <= faktor):       # from nothing to something is news, not a jump
        return False
    isti = 0
    for st, raz, x in con.execute(f"SELECT stanje, razlog, {polje} FROM {tablica} WHERE id=? AND dan<? ORDER BY dan DESC LIMIT ?", (id, dan, POTVRDA - 1)):
        if st != "odbijeno" or raz != "skok" or not (x == v or (x and v and 1 / BLIZU <= x / v <= BLIZU)):
            break
        isti += 1
    return isti < POTVRDA - 1


def _greska(e):
    """(state, reason, is it a 429) of a failed call."""
    if isinstance(e, urllib.error.HTTPError):
        return ("ne prati", "404", False) if e.code == 404 else ("odbijeno", f"HTTP {e.code}", e.code == 429)
    return "odbijeno", (str(e) if isinstance(e, ValueError) else type(e).__name__)[:80] or "greška", False


def _cijene(con, popis, dan, now, log):
    """The one call for prices and amounts; the number of good rows."""
    r = _cg("/coins/markets", {"vs_currency": "usd", "ids": ",".join(sorted(k["cg"] for k in popis)), "per_page": 250})
    ima = {x["id"]: x for x in r if isinstance(x, dict) and x.get("id")} if isinstance(r, list) else {}
    if not ima:
        raise ValueError("čudan oblik")
    dobro = 0
    for k in popis:
        x = ima.get(k["cg"]) or {}
        v = [_broj(x.get(p)) or None for p in ("current_price", "market_cap", "circulating_supply", "total_supply", "max_supply")]
        zasto = ("nema ga" if not x else "token nije isti" if str(x.get("symbol") or "").upper() != k["simbol"] else
                 "nema vrijednosti" if None in v[:3] else "skok" if _skok(con, "cijene", "mc", k["id"], dan, v[1], SKOK_MC, now) else None)
        con.execute("INSERT OR REPLACE INTO cijene VALUES (?,?,?,?,?,?,?,?,?,?)", (k["id"], dan, int(now), "odbijeno" if zasto else "ok", zasto, *v))
        dobro += not zasto
        if zasto:
            log(f"projekti: {k['simbol']} vrijednost: {zasto}")
    return dobro


def _na_redu(con, popis, now):
    """The coins to ask about companies: not one the source said it does not follow in the last NEPRACEN_D days. Those asked the
    longest ago first, and of the same pass those that were refused last: a pass cut short goes on where it stopped, and coins
    that keep failing cannot stand in front of the others."""
    zadnje = {i: (st, ts) for i, st, ts in con.execute("SELECT t.id, t.stanje, t.ts FROM tvrtke t JOIN (SELECT id, MAX(dan) m FROM tvrtke GROUP BY id) z "
                                                       "ON t.id=z.id AND t.dan=z.m")}
    red = [(*zadnje.get(k["id"], ("", 0)), k) for k in popis]
    red = [x for x in red if not (x[0] == "ne prati" and now - x[1] < NEPRACEN_D * D - 6 * 3600)]
    return [k for _st, _ts, k in sorted(red, key=lambda x: (x[1], x[0] == "odbijeno"))]


def prolaz(now=None, path=None, ponovo=False, log=print, spavaj=time.sleep):
    """One reading; False only when nothing came at all."""
    now = now or time.time()
    dan, popis = P.dan_zg(now), P.kartoni()
    http.set_cg_job("projekti")
    con = sqlite3.connect(path or P.db_path(), timeout=30)
    try:
        con.executescript(P.SCHEMA)
        if not ponovo and con.execute("SELECT 1 FROM cijene WHERE dan=? AND stanje<>'odbijeno' UNION ALL SELECT 1 FROM tvrtke WHERE dan=? AND stanje<>'odbijeno' LIMIT 1", (dan, dan)).fetchone():
            log("projekti: danas već očitano")
            return True
        r = con.execute("SELECT v FROM kv WHERE k='prolazi'").fetchone()
        p = json.loads(r[0]) if r else {}
        n_prolaza = p.get("n", 0) + 1 if p.get("dan") == dan else 1
        if n_prolaza > PROLAZA:
            log(f"projekti: danas već {PROLAZA} prolaza, sljedeći sutra")
            return True
        with con:
            con.execute("INSERT OR REPLACE INTO kv VALUES ('prolazi', ?)", (json.dumps({"dan": dan, "n": n_prolaza}),))
        poziva, dobro, prazno, ne_prati, lose, niz429, cijena = 1, 0, 0, 0, [], 0, 0
        try:
            with con:
                cijena = _cijene(con, popis, dan, now, log)
        except Exception as e:  # noqa: BLE001 - the companies are read all the same
            _s, zasto, je429 = _greska(e)
            niz429 += je429
            lose.append(f"vrijednost ({zasto})")
        ostalo, uredno = _na_redu(con, popis, now)[:NAJVISE - 1], cijena
        redovi = []
        while ostalo and niz429 < TRI_429:
            k = ostalo.pop(0)
            spavaj(RAZMAK_S)
            poziva += 1
            uk, lista = None, None
            try:
                uk, lista = procitaj_tvrtke(_cg(f"/companies/public_treasury/{k['cg']}"))
                stanje, zasto, je429 = "ok", None, False
                if _skok(con, "tvrtke", "ukupno", k["id"], dan, uk, SKOK, now):
                    stanje, zasto = "odbijeno", "skok"
                uredno += 1
            except Exception as e:  # noqa: BLE001 - only this coin's day
                stanje, zasto, je429 = _greska(e)
                uredno += stanje == "ne prati"
            niz429 = niz429 + 1 if je429 else 0
            dobro, prazno, ne_prati = dobro + (stanje == "ok"), prazno + (stanje == "ok" and not lista), ne_prati + (stanje == "ne prati")
            if stanje == "odbijeno":
                lose.append(f"{k['simbol']} ({zasto})")
            redovi.append((k["id"], dan, int(now), stanje, zasto, uk, None if lista is None else len(lista),
                           None if lista is None else json.dumps(lista[:PRVIH], ensure_ascii=False)))
        if not uredno:
            log(f"projekti: izvor ne odgovara, ništa nije zapisano: {'; '.join(lose)[:400]}")
            return False
        with con:
            con.executemany("INSERT OR REPLACE INTO tvrtke VALUES (?,?,?,?,?,?,?,?)", redovi)
        log(f"projekti {dan}: vrijednost {cijena} od {len(popis)}, tvrtke {dobro} (bez ijedne {prazno}), ne prati {ne_prati}, poziva {poziva}"
            + (f", ostalo za sutra {len(ostalo)}" if ostalo else "") + (f"; odbijeno: {', '.join(lose)}" if lose else ""))
        return True
    finally:
        con.close()


def stanje(now=None, path=None, log=print):
    now = now or time.time()
    dan, t, kit = P.dan_zg(now), P.trziste(now, path), P.kitovi(now)
    zadnji = {r["id"]: r for r in P._redci("SELECT id, dan, stanje, razlog FROM tvrtke ORDER BY dan", path=path)}
    for k in P.kartoni():
        c, v, z = t.get(k["id"]), P.tvrtke(k["id"], now, path), zadnji.get(k["id"])
        w = (kit or {"coini": {}})["coini"].get(k["id"])
        log(f"{k['simbol']:7}" + (f"{c['mc'] / 1e6:10.0f} M$ na tržištu {'-' if c['ponuda'] is None else format(100 * c['ponuda'], '.0f')} % {c['dan']}" if c else "  bez vrijednosti")
            + (f" | tvrtke {v['n']}, {v['ukupno']:.0f}, {'-' if v['udio'] is None else format(100 * v['udio'], '.1f')} % ({v['dan']})" if v else " | tvrtke -")
            + (f" zadnje: {z['stanje']} {z['razlog'] or ''} {z['dan']}" if z and z["stanje"] != "ok" else "")
            + (f" | veliki računi {w['n_long']}/{w['n_short']}" if w else "")
            + (f" | PROVJERITI KARTON ({k['sljedeca']})" if dan >= k["sljedeca"] else "") + (f" | isteklo: {', '.join(P.isteklo(k, dan))}" if P.isteklo(k, dan) else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Tvrtke i vrijednost prvih 20 projekata. Analiza, ništa ne kupuje.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("prolaz", help="dnevno očitanje")
    a.add_argument("--ponovo", action="store_true", help="i kad je današnje već tu")
    sub.add_parser("stanje", help="što bi stranice pročitale")
    a = ap.parse_args(argv)
    if a.cmd == "stanje":
        stanje()
        return 0
    try:
        os.nice(10)
    except OSError:
        pass
    return 0 if prolaz(ponovo=a.ponovo) else 1


if __name__ == "__main__":
    sys.exit(main())
