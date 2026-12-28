"""The daily reading of prihodi.db (run_sched.py, 09:10 Zagreb and once after the first start). Light: it waits on the network.

A day costs two overview answers (income, money for holders), one CoinGecko /coins/markets call through the app's own client
and budget (event_calendar/http.cg_get_json, job "prihodi"), and the day-by-day answers of the parts whose stored days are
older than SVJEZE_D, at most NAJVISE a day (all of them, about 280 and 4 minutes, on the first pass). No key, no paid source beside that one CoinGecko call.

The overview gives each part's last 30 days and the 30 before. The third 30 days of the 90 come from the stored days.

A broken day at the source must not reach the pages (`provjeri`): a part that is missing, income that stopped at once in a
project that is paid every day, a sum or a value that changed by a factor overnight. Then the project's row of the day says
"odbijeno" and the pages keep the last good one. A jump that comes back the same on POTVRDA days in a row is real and is
taken; silence never is. Money for holders is watched on its own (`provjeri_drzatelje`): a part that lost its figure or a
sum that changed by a factor keeps the last good sum, the rest of the row is taken. If an overview or the prices do not come at all, nothing is written and the job fails (the
scheduler tries again).

    python3 prihodi/posao.py prolaz [--ponovo]    the daily pass; without --ponovo a second run on the same day ends at once
    python3 prihodi/posao.py stanje               the table as the pages read it
"""
import argparse
import datetime as dt
import json
import os
import sqlite3
import statistics
import sys
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

if __package__ in (None, ""):   # started by its path (run_sched.py)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from event_calendar import http   # noqa: E402
from prihodi import podaci as P, ukljuceno   # noqa: E402

D = 86400
LL = "https://api.llama.fi"
VR = {"p": "dailyRevenue", "d": "dailyHoldersRevenue"}
CG = "https://api.coingecko.com/api/v3/coins/markets"
SVJEZE_D = 7           # a part's stored days are read again after this ...
NAJVISE = 60           # ... at most so many a day; a part that was never read is always read
CUVAJ_D = 130          # days of a first reading that are kept
RAZMAK_S, ROK_S = 0.25, 600
MIN_DIJELOVA = 1500    # an overview with fewer parts is broken (it has over 3,000)
SKOK_X = {"p30": 2.0, "p30_prije": 2.0, "mc": 3.0}   # overnight change by this factor: not believed at once
SKOK_DRZ = 2.0
BEZ_DRZ = 0.20         # parts without a figure for holders bring more of the income than this: the share is unknown
USPOREDI_D = 10        # an older good row no longer says what a jump is
POTVRDA, BLIZU = 3, 1.3
VAZAN = 0.05           # a part with a smaller share of the income may be missing
SVAKI_DAN = 0.9        # share of days with income that makes a project "paid every day"
TISINA_D = 7


def _json(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": http.USER_AGENT, "Accept": "application/json"})
    return http._fetch(req, timeout, 2)


def pregled(vrsta):
    """{part: {"t30", "t60", "t7", "roditelj"}} of one overview; raises on a broken answer."""
    d = _json(f"{LL}/overview/fees?excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true&dataType={VR[vrsta]}")
    red = d.get("protocols") or []
    out = {x["slug"]: {"t30": x.get("total30d"), "t60": x.get("total60dto30d"), "t7": x.get("total7d"),
                       "roditelj": (x.get("parentProtocol") or "")[7:]} for x in red if x.get("slug")}
    if len(out) < (MIN_DIJELOVA if vrsta == "p" else MIN_DIJELOVA // 3):
        raise ValueError(f"pregled {vrsta}: samo {len(out)} dijelova")
    return out


def cijene(popis):
    """{CoinGecko id: row}, one call."""
    http.set_cg_job("prihodi")
    r = http.cg_get_json(CG, {"vs_currency": "usd", "ids": ",".join(sorted(p["cg"] for p in popis)), "per_page": 250},
                         ttl=3600, retries=1)
    out = {x["id"]: x for x in r if isinstance(x, dict) and x.get("id")} if isinstance(r, list) else {}
    if len(out) < 0.8 * len(popis):
        raise ValueError(f"cijene: samo {len(out)} od {len(popis)}")
    return out


def _dani(dio, vrsta):
    """[(UTC day number, $)] of one part."""
    d = _json(f"{LL}/summary/fees/{urllib.parse.quote(dio)}?dataType={VR[vrsta]}", 40)
    return [(int(a) // D, float(b or 0)) for a, b in d.get("totalDataChart") or []]


def osvjezi_dane(con, popis, ima, now, log, rok_s=ROK_S):
    """Read again the days of the parts whose stored days are the oldest. ima: {vrsta: the overview}, so a part without an
    answer there is not asked for. Returns (read, failed, left)."""
    bilo = {(a, b): c for a, b, c in con.execute("SELECT dio, vrsta, ts FROM dohvat")}
    red = [(bilo.get((s, v), 0), s, v) for p in popis for v in "pd" if v == "p" or p["drzatelji"] == "mjereno"
           for s in p["dijelovi"] if s in ima[v] and (ima[v][s]["t30"] is not None or (s in p.get("zavrseno", ()) and (s, v) not in bilo))]
    red = sorted(x for x in red if now - x[0] > SVJEZE_D * D - 6 * 3600)
    red = red[:max(NAJVISE, sum(x[0] == 0 for x in red))]
    kraj, n, lose = time.monotonic() + rok_s, 0, 0
    for i, (_t, s, v) in enumerate(red):
        if time.monotonic() > kraj or lose >= 8:      # the source is down: the stored days serve
            log(f"prihodi: dani, ostalo {len(red) - i}")
            return n, lose, len(red) - i
        try:
            dani = _dani(s, v)
            if not dani:
                raise ValueError("prazno")
        except Exception as e:  # noqa: BLE001 - the stored days of this part serve
            lose += 1
            log(f"prihodi: {s} {v}: {type(e).__name__}")
            continue
        do = int(now) // D           # the running day is not whole
        con.executemany("INSERT OR REPLACE INTO dnevno VALUES (?,?,?,?)",
                        [(s, v, d, u) for d, u in dani if do - CUVAJ_D <= d < do])
        prvi = min((d for d, u in dani if u > 0), default=None)
        con.execute("INSERT OR REPLACE INTO dohvat VALUES (?,?,?,?,?)", (s, v, int(now), prvi, min(do - 1, max(d for d, _u in dani))))
        con.commit()
        n += 1
        time.sleep(RAZMAK_S)
    return n, lose, 0


def _zbroj(con, dijelovi, vrsta, od, do):
    """The parts' $ on UTC days od..do; None when the stored days of a part do not reach over them."""
    s = 0.0
    for x in dijelovi:
        r = con.execute("SELECT zadnji FROM dohvat WHERE dio=? AND vrsta=?", (x, vrsta)).fetchone()
        if r is None or r[0] < do - 2:      # up to two days late is how some parts always are
            return None
        s += _dani_zbroj(con, x, vrsta, od, do)
    return s


def _dani_zbroj(con, dio, vrsta, od, do):
    return con.execute("SELECT COALESCE(SUM(usd),0) FROM dnevno WHERE dio=? AND vrsta=? AND dan BETWEEN ? AND ?", (dio, vrsta, od, do)).fetchone()[0]


def _niz(con, dijelovi, do, n):
    """The project's income on n stored days, newest last: up to `do`, or to the day its parts were last read together."""
    z = [a for (a,) in con.execute(f"SELECT zadnji FROM dohvat WHERE vrsta='p' AND dio IN ({','.join('?' * len(dijelovi))})", dijelovi)]
    do = min([do, *z])
    q = dict(con.execute(f"SELECT dan, SUM(usd) FROM dnevno WHERE vrsta='p' AND dio IN ({','.join('?' * len(dijelovi))}) "
                         "AND dan BETWEEN ? AND ? GROUP BY dan", (*dijelovi, do - n + 1, do)))
    return [q.get(d, 0.0) for d in range(do - n + 1, do + 1)]


def _pet(xs):
    s = sum(xs)
    return sum(sorted(xs)[-5:]) / s if s > 0 else None


def skok(niz):
    """The last 30 days owe most of their income to a few days, the 30 before did not: a change that may not last."""
    if len(niz) < 60:
        return False
    a, b = _pet(niz[-30:]), _pet(niz[-60:-30])
    return bool(a and b and a >= 0.5 and a - b >= 0.2)


def _prije(con, x, s, vrsta, kraj):
    """A part's $ in the 30 days before the last 30: the overview's, else the stored days'; None when neither has it."""
    v = x[s]["t60"]
    return v if v is not None else _zbroj(con, [s], vrsta, kraj - 59, kraj - 30)


def _plus(*xs):
    return None if any(x is None for x in xs) else sum(xs)


def _drzatelji(con, p, ima, kraj):
    """(d30, d90) of what went to holders; unknown as soon as parts without a figure bring more than BEZ_DRZ of the income.
    `drz_drugdje` in the list, {part: other part}: money for holders from the first is booked under the second."""
    d, gotovi = ima["d"], p.get("zavrseno", ())
    dd = [s for s in p["dijelovi"] if s not in gotovi and (d.get(s) or {}).get("t30") is not None]
    if not dd:
        return None, None
    citano = {s for (s,) in con.execute("SELECT dio FROM dohvat WHERE vrsta='d'")}
    prihod = {s: _dani_zbroj(con, s, "p", kraj - 89, kraj) for s in p["dijelovi"]}
    bez = sum(v for s, v in prihod.items() if s not in dd and p.get("drz_drugdje", {}).get(s) not in dd and not (s in gotovi and s in citano))
    if bez > BEZ_DRZ * sum(prihod.values()):
        return None, None
    d30 = sum(d[s]["t30"] for s in dd) + sum(_dani_zbroj(con, s, "d", kraj - 29, kraj) for s in gotovi)
    return d30, _plus(d30, *(_prije(con, d, s, "d", kraj) for s in dd), _zbroj(con, dd, "d", kraj - 89, kraj - 60),
                      *(_dani_zbroj(con, s, "d", kraj - 89, kraj - 30) for s in gotovi))


def ocitaj(con, p, ima, cg, now):
    """(numbers of one project as they came, reason to refuse them or None)."""
    kraj = int(now) // D - 1
    ziv = [s for s in p["dijelovi"] if s not in p.get("zavrseno", ())]
    dio, x = p["dijelovi"], ima["p"]
    r = {"px": cg.get("current_price"), "mc": cg.get("market_cap") or None, "u_optjecaju": cg.get("circulating_supply") or None,
         "ukupno": cg.get("total_supply") or None, "najvise": cg.get("max_supply") or None}
    prvi = [a for (a,) in con.execute(f"SELECT prvi FROM dohvat WHERE vrsta='p' AND prvi IS NOT NULL AND dio IN ({','.join('?' * len(dio))})", dio)]
    staro = {s: _zbroj(con, [s], "p", kraj - 29, kraj - 3) for s in dio}     # what each part brought by the stored days
    svi = sum(v or 0 for v in staro.values())
    fali = [s for s in ziv if (x.get(s) or {}).get("t30") is None]
    r["p30"] = sum((x.get(s) or {}).get("t30") or 0 for s in ziv)
    r["p30_prije"] = _plus(*(_prije(con, x, s, "p", kraj) for s in ziv if s not in fali))
    p3 = _zbroj(con, [s for s in ziv if s not in fali], "p", kraj - 89, kraj - 60)
    for s in p.get("zavrseno", ()):     # a part its project has closed: no longer in the overview, only in the stored days
        d30, d60, d90 = (_dani_zbroj(con, s, "p", kraj - a, kraj - a + 29) for a in (29, 59, 89))
        r["p30"], r["p30_prije"], p3 = r["p30"] + d30, _plus(r["p30_prije"], d60), _plus(p3, d90)
    r["p90"] = _plus(r["p30"], r["p30_prije"], p3)
    r["d30"], r["d90"] = _drzatelji(con, p, ima, kraj) if p["drzatelji"] == "mjereno" else (None, None)
    dana = kraj - min(prvi) + 1 if prvi else 0
    r["mlad"] = int(30 <= dana < 90)
    niz = _niz(con, ziv, kraj, 60)
    r["skok"] = int(skok(niz))
    if (cg.get("symbol") or "").upper() != p["simbol"].upper():
        return r, "token nije isti"
    if not r["mc"] or not r["px"]:
        return r, "nema vrijednosti"
    # a part that was never read counts as an important one: better no row than a smaller sum
    if any(staro[s] is None or staro[s] > VAZAN * svi for s in fali):
        return r, "nedostaje dio: " + ", ".join(fali)
    if dana < 30:
        return r, "premlad"
    if r["p30"] <= 0:
        return r, "nema prihoda"
    if not r["mlad"] and r["p90"] is None:
        return r, "nema starijih dana"
    if dana < 60:
        r["p30_prije"] = None        # the 30 days before are not whole: no growth to speak of
    t7 = sum((x.get(s) or {}).get("t7") or 0 for s in dio)
    prije = niz[:-10]
    svaki_dan = sum(v > 0 for v in prije) >= SVAKI_DAN * len(prije) and (_pet(prije) or 1) < 0.5     # not in monthly sums
    if t7 <= 0.02 * r["p30"] * TISINA_D / 30 and svaki_dan:
        return r, "prihod je stao"
    return r, None


def _blizu(a, b, x=BLIZU):
    return a == b if not a or not b else 1 / x <= a / b <= x


def provjeri_drzatelje(con, p, r, ima, dan, now):
    """Money for holders that is not believable today: a part that had a figure has none, or a sum jumped by a factor. Then
    r keeps the last good sums, until the same came on POTVRDA days in a row. Returns a note for `sirovo` or None."""
    if p["drzatelji"] != "mjereno":
        return None
    z = con.execute("SELECT d30, d90 FROM dan WHERE id=? AND stanje='ok' AND dan<? AND ts>? ORDER BY dan DESC LIMIT 1",
                    (p["id"], dan, now - USPOREDI_D * D)).fetchone()
    if z is None or z[r["mlad"] == 0] is None:
        return None
    k = "d30" if r["mlad"] else "d90"
    citano = {s for (s,) in con.execute("SELECT dio FROM dohvat WHERE vrsta='d'")}
    fali = [s for s in p["dijelovi"] if s in citano and s not in p.get("zavrseno", ()) and (ima["d"].get(s) or {}).get("t30") is None]
    skace = [a for a, bilo in zip(("d30", "d90"), z) if bilo and r[a] is not None and not (1 / SKOK_DRZ <= r[a] / bilo <= SKOK_DRZ)]
    if not fali and not skace and r[k] is not None:
        return None
    note = {"zasto": "fali " + ", ".join(fali) if fali else "skok " + ", ".join(skace) if skace else "nema", "d30": r["d30"], "d90": r["d90"]}
    isti = 0
    for (s,) in con.execute("SELECT sirovo FROM dan WHERE id=? AND dan<? ORDER BY dan DESC LIMIT ?", (p["id"], dan, POTVRDA - 1)):
        s = json.loads(s or "{}").get("drz")
        # the 90 days may differ more: after a jump the older days are read again
        if not s or not _blizu(r["d30"], s["d30"]) or not _blizu(r[k], s[k], SKOK_DRZ):
            break
        isti += 1
    if isti < POTVRDA - 1:
        r["d30"], r["d90"] = z
    return note


def provjeri(con, p, r, dan, now):
    """The reason not to believe numbers that are whole: they jumped by a factor against the last good row. The same
    jump on POTVRDA days in a row is believed."""
    kk = tuple(SKOK_X)
    z = con.execute(f"SELECT {', '.join(kk)} FROM dan WHERE id=? AND stanje='ok' AND dan<? AND ts>? ORDER BY dan DESC LIMIT 1",
                    (p["id"], dan, now - USPOREDI_D * D)).fetchone()
    if z is None:
        return None
    los = [k for k, bilo in zip(kk, z) if bilo and r[k] is not None and not (1 / SKOK_X[k] <= r[k] / bilo <= SKOK_X[k])]
    if not los:
        return None
    q = con.execute("SELECT stanje, sirovo FROM dan WHERE id=? AND dan<? ORDER BY dan DESC LIMIT ?", (p["id"], dan, POTVRDA - 1)).fetchall()
    isti = 0
    for st, s in q:
        s = json.loads(s or "{}")
        if st == "ok" or not str(s.get("zasto", "")).startswith("skok") or not all(_blizu(r[k], s.get(k)) for k in kk):
            break
        isti += 1
    return None if isti >= POTVRDA - 1 else "skok: " + ", ".join(los)


def novi_dijelovi(popis, ima):
    """Parts of a listed project that nobody has looked at yet and that bring over VAZAN of its income: for the log."""
    out = []
    for p in popis:
        if not p.get("roditelj"):
            continue
        znani = set(p["dijelovi"]) | set(p.get("izvan") or ())
        nase = sum((ima["p"].get(s) or {}).get("t30") or 0 for s in p["dijelovi"])
        out += [f"{p['simbol']}: {s}" for s, x in ima["p"].items()
                if x["roditelj"] == p["roditelj"] and s not in znani and (x["t30"] or 0) > VAZAN * nase]
    return out


POLJA = ("px", "mc", "u_optjecaju", "ukupno", "najvise", "p30", "p30_prije", "p90", "d30", "d90", "mlad", "skok")


def prolaz(now=None, path=None, ponovo=False, log=print, rok_s=ROK_S):
    """One reading; True when today's rows are in. Raises nothing for a source that is down: it returns False."""
    if not ukljuceno():
        log("prihodi: isključeno (prihodi/config.json)")
        return True
    now = now or time.time()
    dan = dt.datetime.fromtimestamp(now, ZoneInfo("Europe/Zagreb")).date().isoformat()
    popis = P.popis()
    con = sqlite3.connect(path or P.db_path(), timeout=30)
    try:
        con.executescript(P.SCHEMA)
        if not ponovo and con.execute("SELECT 1 FROM dan WHERE dan=? LIMIT 1", (dan,)).fetchone():
            log("prihodi: danas već očitano")
            return True
        try:
            ima = {v: pregled(v) for v in "pd"}
            cg = cijene(popis)
        except Exception as e:  # noqa: BLE001 - the pages keep yesterday's rows
            log(f"prihodi: izvor ne odgovara ({type(e).__name__}: {str(e)[:120]}), ostaje zadnje dobro")
            return False
        n = osvjezi_dane(con, popis, ima, now, log, rok_s)
        redovi, odb, drzi = [], [], []
        for p in popis:
            r, zasto = ocitaj(con, p, ima, cg.get(p["cg"]) or {}, now)
            zasto = zasto or provjeri(con, p, r, dan, now)
            drz = provjeri_drzatelje(con, p, r, ima, dan, now)
            sirovo = {"drz": drz} if drz else {}
            if drz:
                drzi.append(f"{p['simbol']} ({drz['zasto']})")
            if zasto:
                odb.append(f"{p['simbol']} ({zasto})")
                redovi.append((p["id"], dan, int(now), "odbijeno", zasto, *[None] * len(POLJA), json.dumps({**r, **sirovo, "zasto": zasto})))
            else:
                redovi.append((p["id"], dan, int(now), "ok", None, *[r[k] for k in POLJA], json.dumps(sirovo) if sirovo else None))
        dobro = len(redovi) - len(odb)
        if dobro < len(popis) / 2:       # not one project's bad day but the source's
            log(f"prihodi: samo {dobro} od {len(popis)} dobro, ništa nije zapisano: {'; '.join(odb)[:600]}")
            return False
        with con:
            con.executemany(f"INSERT OR REPLACE INTO dan VALUES ({','.join('?' * (len(POLJA) + 6))})", redovi)
            # the source may have corrected older days too: those of a project that jumped are read again tomorrow
            con.executemany("UPDATE dohvat SET ts=0 WHERE dio=?", [(s,) for p, r in zip(popis, redovi) if str(r[4]).startswith("skok") for s in p["dijelovi"]])
        novi = novi_dijelovi(popis, ima)
        with con:
            con.execute("INSERT OR REPLACE INTO kv VALUES ('zadnji', ?)", (json.dumps({"ts": int(now), "dobro": dobro, "odbijeno": odb, "drzatelji": drzi, "novi": novi}, ensure_ascii=False),))
        log(f"prihodi {dan}: {dobro} od {len(popis)} projekata, dani pročitani {n[0]}, neuspjelo {n[1]}, ostalo {n[2]}"
            + (f"; odbijeno: {', '.join(odb)}" if odb else "") + (f"; držatelji pod provjerom: {', '.join(drzi)}" if drzi else "") + (f"; novi dijelovi za pregled: {', '.join(novi)}" if novi else ""))
        return True
    finally:
        con.close()


def stanje(path=None, log=print):
    if not ukljuceno():
        log("prihodi: isključeno (prihodi/config.json)")
    d = P.citaj(path=path)

    def f(v, s="{:.1f}"):
        return "-" if v is None else s.format(v)
    for g in ("projekti", "lanci"):
        for r in d[g]:
            log(f"{r['mjesto'] or '-':>3} {r['simbol']:7}{r['vrsta']:10} x {f(r['x']):>7} ({r['razdoblje']}) x30 {f(r['x30']):>7}{' naglo' if r['naglo'] else ''}"
                f" | {r['vrijednost'] / 1e6:9.1f} M$ | 30 d {r['prihod30'] / 1e3:8.0f} k$ {f(r['promjena'] and 100 * r['promjena'], '{:+.0f}')} %"
                f"{' skok' if r['skok'] else ''} | vlasnicima {r['drzatelji_stanje']} {f(r['drzatelji'] and 100 * r['drzatelji'], '{:.0f}')} %"
                f" | na tržištu {f(r['ponuda'] and 100 * r['ponuda'], '{:.0f}')} %{' raste' if r['ponuda_raste'] else ''} x_svi {f(r['x_svi'])}"
                f"{' STARO ' + r['dan'] if r['staro'] else ''}")
    s = P.sazetak(d)
    if s:
        x = [r["x"] for r in d["projekti"] if r["mjesto"]]
        log(f"n {s['n']}, medijan {s['medijan']:.1f}, kvartili {[round(q, 1) for q in statistics.quantiles(x, n=4)]}, smjer {s['smjer']}, "
            f"niski {s['niski']}, ostali {s['ostali']}, vlasnici {s['drzatelji']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Prihodi projekata s tokenom. Analiza, ništa ne kupuje.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("prolaz", help="dnevno očitanje")
    a.add_argument("--ponovo", action="store_true", help="i kad je današnje već tu")
    sub.add_parser("stanje", help="tablica kako je čitaju stranice")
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
