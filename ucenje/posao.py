"""The only writer of ucenje.db (run_sched.py: a look every half an hour, light). A look with nothing to do ends in a moment; what it does when it is due, in this order:

    1  ocitaj     once an hour: price, premium, funding and open bets of the coins and of the round-the-clock markets, two requests. A missed hour stays a hole
    2  kazu       once an hour: the market's odds of the next decision of the Federal Reserve and of the price of Bitcoin and Ether, about 16 small requests, 28 at most
    3  zatvori    once a day is over: the exchange's own record of its hours, one or two requests a market (65 in all), and the closing price of the day
    4  proslost   while the past is not whole: so many requests a look (PROSLOST), the most useful first, about a day in all. "natrag" by hand does the same at once
    5  uzroci     every coin's new days shared out (uzrok.py), each with the parts that counted by then; every night for Bitcoin and Ether, on Mondays for the others: does each part still beat
                  its control; and the months of Bitcoin and Ether
    6  tjedan     the first look after a Sunday: the dollar (one request), the links, the signs, the trials that are due, and the diary. A Sunday with a hole is waited for one day

Every request is over before anything is written, and each step is one short write: a failed or half answer writes nothing, says so in the log and is asked for again (only of the odds of an hour
what had come in by then is kept). A look can take minutes, so what is read in it carries the second of its own answer. No heavy lock: measured on real hours, the first look with the whole past
takes 18 s of processor and 80 MB, a usual night under 2 s, an hour a fraction of one. The database grows by about 36 MB a year; its past once by about 45. The direction of the morning is written
by the ledger's own job (zapisnik/posao.py calls smjer.zapisi).

    python3 ucenje/posao.py prolaz                    what is due
    python3 ucenje/posao.py natrag [--najvise N]      the rest of the past, by hand; may be stopped and started again
    python3 ucenje/posao.py stanje                    what is ready, since when, how long until the first verdict
    python3 ucenje/posao.py nauci                     the numbers of a new frozen version of smjer.py, to look at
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

from makrosit import hlsvijece as S, izvori   # noqa: E402
from ucenje import burza as B, dnevnik, pitanja as Q, podaci as P, smjer, uzrok as U   # noqa: E402
from ui import zakljucci as Z   # noqa: E402

H, D = 3600, 86400
GLAVNI = ("BTC", "ETH")
SVA = (*GLAVNI, *B.SVIJET, *(c for c in B.COINI if c not in GLAVNI))      # in the order in which they are asked for: first what the days of Bitcoin and Ether need
KASNO = 2 * D                     # a number that came in so long after its time was filled in later ("natrag")
KASNO_DOLAR, DOLAR_CEKA = 10 * D, 12 * H     # the Federal Reserve publishes a week on the Monday after it; so long into Monday the diary waits for that file
PONOVO = 3 * H                    # so long a market that did not give the whole day is left alone
ZATVARANJE_S, GRESAKA, POKUSAJA = 120, 2, 2      # so long after midnight the exchange has its records ready; markets in a row without an answer; tries of one request
PROSLOST = 60                     # requests a look for what the exchange still gives of the past
NAJDULJE_S, PROSLOST_S = 600, 300   # so long the day is being closed and the past read in one look: every answer of a busy exchange can take a minute, and the next hour must not be missed
RUPA_D = 7                        # so long a day waits for what it misses; then it stays a hole
NAJMANJE_DANA = 90                # days without which no part is said to beat its control
BLOK, BLOK_MJ = 14, 5             # days drawn together for the uncertainty: of half a year, of a month
SILOM_DO = 1797811200             # 21.12.2026.: here the past ends that silom/ keeps in the repository
NIZOVI = ("tehno", "dionice", "zlato", "euro", "dolar")
OBJAVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "objave.json")
SVIJECE = """INSERT INTO sat (sat, coin, px, promet, cijeli, natrag) VALUES (?,?,?,?,1,?) ON CONFLICT (sat, coin)
             DO UPDATE SET px=excluded.px, promet=excluded.promet, cijeli=cijeli|1 WHERE cijeli&1=0"""
PREMIJE = """INSERT INTO sat (sat, coin, premija, funding, cijeli, natrag) VALUES (?,?,?,?,2,?) ON CONFLICT (sat, coin)
             DO UPDATE SET premija=excluded.premija, funding=excluded.funding, cijeli=cijeli|2 WHERE cijeli&2=0"""


def _greska(e):
    """What went wrong, for the log: never an address."""
    kod = getattr(e, "code", None)
    return f"HTTP {kod}" if kod else str(e)[:120] if type(e) is ValueError else type(e).__name__


def _sat(now):
    """A clock that shows `now` at this moment and goes on from there."""
    pocetak = time.monotonic()
    return lambda: int(now + time.monotonic() - pocetak)


def _natrag(kraj, now, kasno=KASNO):
    """1 for a number whose time ended so long before `now` that nobody can say it was known then."""
    return int(now - kraj > kasno)


def objave(put=OBJAVE):
    """{the start of every hour that belongs to a planned US release: the one it comes in and the next}."""
    from zoneinfo import ZoneInfo
    with open(put, encoding="utf-8") as f:
        d = json.load(f)
    out = set()
    for vrsta, dani in d["datumi"].items():
        for dan in dani:
            t = int(dt.datetime.fromisoformat(f"{dan}T{d['sat'][vrsta]}").replace(tzinfo=ZoneInfo(d["zona"])).timestamp()) // H * H
            out |= {t + i * H for i in range(U.OBJAVA_H)}
    return out


# ---------- collecting --------------------------------------------------------------------------------------------------------------

def ocitaj(con, now, r):
    sada, lose = _sat(now), []
    for dex, prvo in ((None, "BTC"), ("xyz", "tehno")):
        if con.execute("SELECT 1 FROM sat WHERE sat=? AND coin=? AND oi IS NOT NULL", (sada() // H * H, prvo)).fetchone():
            continue
        try:
            red = B.ocitaj(r, dex)
        except Exception as e:  # noqa: BLE001 - one answer never stops the other
            lose.append(f"{'tržišta' if dex else 'coini'}: {_greska(e)}")
            continue
        kad = sada()                                # the answer, not the question: it belongs to the hour in which it came
        with con:
            con.executemany("INSERT OR IGNORE INTO sat (sat, coin, px, premija, funding, oi, kad, cijeli, natrag) VALUES (?,?,?,?,?,?,?,0,0)", [(kad // H * H, c, *x, kad) for c, x in red.items()])
    return "sat nije pročitan, " + ", ".join(lose) if lose else ""


def kazu(con, now, r):
    if con.execute("SELECT 1 FROM izgledi WHERE ts>=? LIMIT 1", (int(now) // H * H,)).fetchone():
        return ""
    sada, lose = _sat(now), []
    cijene = {c: x[0] for c, x in B.ocitaj(r).items() if c in GLAVNI}      # of this moment: the odds are held against it
    red = B.izgledi(r, now, cijene, lose)
    kad = sada()                                    # when the last one had come: odds of which some were read after midnight are not from before the day
    with con:
        con.executemany("INSERT INTO izgledi VALUES (?,?,?,?,?,?)", [(x[0], kad, *x[1:]) for x in red])
    return f"izgledi stali poslije {len(red)}: {_greska(lose[0])}" if lose else "" if red else "nema izgleda"


def _svijece(con, coin, red, now):
    con.executemany(SVIJECE, [(t, coin, px, promet, _natrag(t + H, now)) for t, px, promet in red])
    con.executemany("INSERT OR IGNORE INTO dan VALUES (?,?,?,?)", [(coin, t // D, px, _natrag(t + H, now)) for t, px, _promet in red if t % D == D - H])


def _premije(con, coin, red, now):
    con.executemany(PREMIJE, [(t, coin, premija, funding, _natrag(t + H, now)) for t, premija, funding in red])


ZAPISI = {"svijeca": (B.svijece, _svijece, SVA, S.BACK), "premija": (B.premije, _premije, B.COINI, B.PREMIJA_H)}      # what of an hour is asked for afterwards: how, of whom, hours a request


def _spremi(con, coin, sto, red, now):
    """One answer, with how far the market is read now."""
    with con:
        ZAPISI[sto][1](con, coin, red, now)
        if red:
            con.execute(f"UPDATE trziste SET {sto}=MAX(COALESCE({sto}, 0), ?), {sto}_od=MIN(COALESCE({sto}_od, ?), ?) WHERE coin=?", (red[-1][0] + H, red[0][0], red[0][0], coin))


def zatvori(con, now, r):
    """The hours of the finished days since the last one read. A market that does not give the last of them is asked again a while later, from where it stopped. GRESAKA markets in a row
    without an answer, or NAJDULJE_S, end it until the next look: a busy exchange must not cost the hours that nobody gives later."""
    kraj, n, lose, zaredom, pocetak = int(now) // D * D, 0, [], 0, time.monotonic()
    if now - kraj < ZATVARANJE_S:
        return ""
    ceka = {c for c, in con.execute("SELECT coin FROM trziste WHERE pitano>?", (now - PONOVO,))}
    for sto, coin in sorted(((sto, c) for sto, x in ZAPISI.items() for c in x[2]), key=lambda x: x[1] not in (*GLAVNI, *B.SVIJET)):      # what a day of Bitcoin and Ether needs, first
        pitaj, _pisi, _tko, najvise = ZAPISI[sto]
        t, = con.execute(f"SELECT COALESCE({sto}, ?) FROM trziste WHERE coin=?", (kraj - D, coin)).fetchone()
        if t >= kraj or coin in ceka or zaredom >= GRESAKA or n and time.monotonic() - pocetak > NAJDULJE_S:
            continue
        try:
            while t < kraj:
                do = min(kraj, t + najvise * H)
                red = pitaj(r, coin, t, do)
                _spremi(con, coin, sto, red, now)
                n, t = n + 1, do
        except Exception as e:  # noqa: BLE001 - it is asked again at the next look
            lose.append(f"{coin} {_greska(e)}")
            zaredom += 1
            continue
        zaredom = 0
        if not red or red[-1][0] + H < kraj:
            with con:
                con.execute("UPDATE trziste SET pitano=? WHERE coin=?", (int(now), coin))
    return "; ".join([f"sati zatvoreni, upita {n}"] * bool(n) + [f"bez odgovora: {', '.join(lose)}"[:300]] * bool(lose))


def _prosli(con, now, r, sto, coin, do, kraj):
    """One request for the past of a market, written at once. True: there is no more of it; None: an empty answer that cannot be right."""
    if sto == "dani":
        red = B.svijece(r, coin, 0, kraj, "1d", True)
        with con:
            con.executemany("INSERT OR IGNORE INTO dan VALUES (?,?,?,?)", [(coin, t // D, px, _natrag(t + D, now)) for t, px, _promet in red])
    elif sto == "sati":
        red = B.svijece(r, coin, kraj - S.BACK * H, kraj, svoje=True)
        _spremi(con, coin, "svijeca", red, now)
    else:
        dio = B.PREMIJA_H * H
        red = B.premije(r, coin, do - dio, do)
        _spremi(con, coin, "premija", red, now)
        if red or B.premije(r, coin, do - 2 * dio, do - dio):       # empty, but there is something before it: a mistake, not the beginning
            return False if red else None
        return True
    return bool(red) or None                                        # every market here is traded, so one without any past is a mistake too


def proslost(con, now, r, najvise=PROSLOST, log=None):
    """What the exchange still gives of the past, one request after another: the closing prices of the days, the last 5,000 hours, then the premium, back from today to the beginning, Bitcoin and
    Ether first and the others side by side. A market without an answer waits for the next look and does not hold the others; GRESAKA in a row end this one."""
    kraj, n, preskoci, zaredom, pocetak = int(now - ZATVARANJE_S) // D * D, 0, set(), 0, time.monotonic()
    while najvise is None or n < najvise and (not n or time.monotonic() - pocetak < PROSLOST_S):
        svi = {c: x for c, *x in con.execute("SELECT coin, dani, sati, kraj, premija_od FROM trziste")}
        sto, coin = next(((s, c) for i, s in enumerate(("dani", "sati")) for c in SVA if not svi[c][i] and c not in preskoci), ("kraj", None))
        if not coin:
            coin = min((c for c in B.COINI if not svi[c][2] and c not in preskoci), key=lambda c: (c not in GLAVNI, -(svi[c][3] or kraj)), default=None)
            if not coin:
                break
        n += 1
        try:
            gotovo, zaredom = _prosli(con, now, r, sto, coin, svi[coin][3] or kraj, kraj), 0
        except Exception:  # noqa: BLE001
            gotovo, zaredom = None, zaredom + 1
            if zaredom >= GRESAKA:
                raise
        if gotovo:
            with con:
                con.execute(f"UPDATE trziste SET {sto}=1 WHERE coin=?", (coin,))
        elif gotovo is None:
            preskoci.add(coin)
        if log and n % 25 == 0:
            log(f"  {n} upita, {coin} ({sto})")
    return f"prošlost, upita {n}" * bool(n) + f", bez odgovora: {', '.join(sorted(preskoci))}" * bool(preskoci)


# ---------- why did it move -----------------------------------------------------------------------------------------------------------

def _nizovi(con, coini, od):
    """({coin: {hour: last price}}, {coin: [(hour, premium)]}) of the whole hours since `od`."""
    px, premije = {c: {} for c in coini}, {c: [] for c in coini}
    for sat, c, p, x, cijeli in con.execute(f"SELECT sat, coin, px, premija, cijeli FROM sat WHERE sat>=? AND coin IN ({','.join('?' * len(coini))}) ORDER BY sat", (od, *coini)):
        if cijeli & 1:
            px[c][sat] = p
        if cijeli & 2:
            premije[c].append((sat, x))
    return px, premije


def _prisilno(od):
    """{(coin, day): of 100 $ traded so many were bets closed by force} since `od`: from the database of silom/, and while there is none from the past it keeps in the repository."""
    from silom import podaci as F
    if os.path.exists(F.db_path()):
        con = sqlite3.connect(f"file:{F.db_path()}?mode=ro", uri=True, timeout=30)
        try:
            red = con.execute("SELECT sat, coin, rast, pad, promet FROM sila_h WHERE sat>=? AND promet IS NOT NULL", (od,)).fetchall()
        finally:
            con.close()
    else:
        red = ((s, c, rast, pad, promet) for s, c, rast, pad, _z, _r, promet, _px in F.pocetak()[0] if s >= od and promet) if od < SILOM_DO else ()
    zbroj = {}
    for s, c, rast, pad, promet in red:
        x = zbroj.setdefault((c, s // D), [0.0, 0.0])
        x[0] += rast + pad
        x[1] += promet
    return {k: round(100 * a / b, 3) for k, (a, b) in zbroj.items() if b}


def uzroci(con, now, _r=None):
    """The days of every coin that are not shared out yet: a day is written once, when all it needs is here, and with it the parts that count by the controls of the nights before (P.broji). After
    RUPA_D days without that it gets an empty row, so that a hole is counted and not tried for ever. Beside it whether each part still beats its control: every night for Bitcoin and Ether, for the
    others once a week and whenever more than one day came in. While its premium is still being read, back from today, a coin waits until that reaches as far as its prices: its first control, by
    which all those days are told, and the first diary would rest on a part of them."""
    jucer, sati, novih, rupa = int(now) // D - 1, objave(), 0, 0
    silom, silom_od = {}, jucer + 1
    od = {c: x for c, *x in con.execute("SELECT coin, svijeca_od, premija_od, kraj FROM trziste")}
    for coin in B.COINI:
        slojeva, uz = 1 if coin in GLAVNI else 2, (coin, *(() if coin in GLAVNI else ("BTC",)), *U.SVIJET)
        if od[coin][1] is None or any(od[c][0] is None for c in uz):
            continue
        cijene, premija = max(od[c][0] for c in uz) + H + slojeva * U.UCI_MIN * H, od[coin][1] + U.PREMIJA * H                  # before it there is not enough to learn from
        if premija > cijene and not od[coin][2] and PROSLOST:
            continue
        prvi = -(-max(cijene, premija) // D)
        ima = {d for d, in con.execute("SELECT dan FROM uzrok WHERE coin=? AND v=?", (coin, U.RECEPT))}
        fale = [d for d in range(prvi, jucer + 1) if d not in ima]
        sudi = len(fale) > 1 or jucer - (con.execute("SELECT MAX(dan) FROM kontrola WHERE coin=?", (coin,)).fetchone()[0] or 0) >= (1 if coin in GLAVNI else 7)
        if prvi > jucer or not fale and not sudi:
            continue
        izbor = range(max(prvi, jucer - P.PROZOR + 1), jucer + 1) if sudi else ()
        najranije = min([*fale, *izbor[:1]])
        px, premije = _nizovi(con, uz, najranije * D - max(slojeva * U.UCI + 1, U.PREMIJA + 1) * H - (max(U.DANI_KRIVO) * D if sudi else 0))
        R = U.racun(px[coin], [*([] if coin in GLAVNI else [("bitcoin", [px["BTC"]])]), ("svijet", [px[x] for x in U.SVIJET])])
        V = U.visine(premije[coin])
        dani = U.podijeli(R, V, sati)
        if fale and fale[0] < silom_od:
            silom, silom_od = _prisilno(fale[0] * D), fale[0]
        with con:
            if sudi:
                prva = not con.execute("SELECT 1 FROM kontrola WHERE coin=?", (coin,)).fetchone()
                _kontrola(con, coin, jucer, [U.kontrole(R, V, sati, {d for d in izbor if d <= jucer - i}) for i in range(Z.NOCI if prva else 1)], [dani[d] for d in izbor if d in dani])
            redovi = [(coin, d, U.RECEPT, x["pomak"], None if coin in GLAVNI else x["bitcoin"], *(x[k] for k in U.DIJELOVI[1:]), x["razmak_h"], silom.get((coin, d)),
                       " ".join(k for k, da in P.broji(con, coin, d).items() if da)) if x else (coin, d, U.RECEPT, *[None] * 8, "") for d in fale for x in [dani.get(d)] if x or d < jucer - RUPA_D]
            con.executemany(f"INSERT OR IGNORE INTO uzrok VALUES ({','.join('?' * 14)})", [(*x, _natrag((x[1] + 1) * D, now), int(now)) for x in redovi])
            for mj in sorted({P.iso(x[1])[:7] for x in redovi if coin in GLAVNI}):
                _mjesec(con, coin, mj)
        novih, rupa = novih + sum(x[3] is not None for x in redovi), rupa + sum(x[3] is None for x in redovi)
    return f"dana podijeljeno {novih}" * bool(novih) + f", rupa {rupa}" * bool(rupa)


def _dvije(v):
    return None if v is None else round(v, 2)


def _mjesec(con, coin, mj):
    """The month as its days are told, beside it every share as measured. Under three blocks of days there is no share: the first of December 2026 alone would have given shares and gold 460 of 100."""
    prvi = dt.date.fromisoformat(mj + "-01")
    dani = P.dani(con, coin, *(x.toordinal() - P.NULTI for x in (prvi, (prvi + dt.timedelta(31)).replace(day=1) - dt.timedelta(1))))
    dosta = dani if len(dani) >= 3 * BLOK_MJ else []
    izmjereno, receno = U.udjeli(dosta, BLOK_MJ), P.slozi(dosta)
    udio, vrijedi = U.udjeli(receno, BLOK_MJ), [*(dosta[-1]["broji"] if dosta else ()), "neobjasnjeno"]
    con.executemany("INSERT OR REPLACE INTO mjesec VALUES (?,?,?,?,?,?,?,?,?)",
                    [(coin, mj, k, *map(_dvije, udio[k] if udio and k in vrijedi else [None] * 3), _dvije(U.velicina(receno)) if udio and k == "neobjasnjeno" else None,
                      _dvije(izmjereno[k][0]) if izmjereno else None, len(dani)) for k in U.DIJELOVI[1:]])


def _kontrola(con, coin, dan, noci, dani):
    """Tonight's control. Whether a part counts changes only when NOCI of them in a row say so, because one night can be luck (the bets of Bitcoin on 3 December 2026). The first control has none
    before it, and the whole past will be told by it: it is given the nights before as well (noci: tonight's, then theirs), and a part has to pass them all."""
    udio, (veceras, *ranije) = U.udjeli(dani, BLOK), noci
    for k, (x, lazni) in veceras.items():
        stvaran = int(len(dani) >= NAJMANJE_DANA and U.stvaran(x, lazni))
        prije = con.execute("SELECT stvaran, stoji FROM kontrola WHERE coin=? AND dio=? AND dan<? ORDER BY dan DESC LIMIT ?", (coin, k, dan, Z.NOCI - 1)).fetchall()
        stoji = (int(stvaran and all(U.stvaran(*n.get(k, (0, ()))) for n in ranije)) if not prije else
                 stvaran if len(prije) == Z.NOCI - 1 and all(s == stvaran for s, _stoji in prije) else prije[0][1])
        con.execute("INSERT OR REPLACE INTO kontrola VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (coin, k, dan, len(dani), _dvije(x), *map(_dvije, udio[k][1:]), _dvije(sum(lazni) / len(lazni)) if lazni else None, sum(v >= x for v in lazni), len(lazni), stvaran, stoji))


def prisilno(con, now, _r=None):
    """What silom/ has learned since: a day of its own comes after noon of the next one."""
    from silom import podaci as F
    red = con.execute("SELECT coin, dan FROM uzrok WHERE prisilno IS NULL AND pomak IS NOT NULL AND dan>=?", (int(now) // D - 31,)).fetchall() if os.path.exists(F.db_path()) else []
    if not red:
        return ""
    ima = _prisilno(min(d for _c, d in red) * D)
    with con:
        con.executemany("UPDATE uzrok SET prisilno=? WHERE coin=? AND dan=? AND prisilno IS NULL", [(ima[x], *x) for x in red if x in ima])
    return ""


# ---------- once a week -----------------------------------------------------------------------------------------------------------------

def _zatvaranja(con):
    out = {}
    for c, d, px in con.execute("SELECT coin, dan, px FROM dan"):
        out.setdefault(c, {})[d] = px
    return out


def _vrhovi(con):
    """{coin: {day: its highest hourly premium}} of the days with enough hours."""
    out = {c: {} for c in B.COINI}
    for c, d, v in con.execute("SELECT coin, sat / 86400, MAX(premija) FROM sat WHERE cijeli&2 GROUP BY coin, sat / 86400 HAVING COUNT(*)>=?", (Q.PREMIJA_SATI,)):
        out.setdefault(c, {})[d] = v
    return out


def veze(con, now, dan, zatv):
    """The links of the working days, the same day and the next, and the states they stand in."""
    m, btc, p, redovi = Q.svih(con), Q.promjena({d: x for d, x in zatv.get("BTC", {}).items() if d <= dan}), {}, []
    for niz in NIZOVI:
        x = Q.promjena({d: v for d, v in zatv.get(niz, {}).items() if d <= dan}, niz == "dolar")
        for sutra in (0, 1):
            xs, ys = Q.parovi(x, btc, bool(sutra))
            v = p[f"{niz}|{sutra}"] = Q.veza(xs, ys)
            if v["r"] is None:
                continue
            veliki = sorted(range(len(xs)), key=lambda i: -abs(xs[i]))[:len(xs) - -(-4 * (len(xs) - 1) // 5)]       # the fifth of the days on which the series moved most
            redovi.append((niz, sutra, dan, min(d for d in x if d in btc), len(xs), v["r"], v["z"], v["stariji"]["r"], v["noviji"]["r"], Z.level(v, m), sum(xs[i] * ys[i] > 0 for i in veliki),
                           len(veliki), m))
    con.executemany(f"INSERT OR REPLACE INTO veza VALUES ({','.join('?' * 13)})", redovi)
    return Z.knjiga(con, p, now, m)


def presude(con, now):
    """The one trial of every frozen version that has its mornings."""
    out = []
    for x in P.sudovi(con):
        p = smjer.presudi(P.tvrdnje(x["vrsta"], x["v"]), x["treba"]) if x["presuda"] is None and x["jutara"] >= x["treba"] else None
        if p:
            con.execute("UPDATE verzija SET presuda=?, presudeno=? WHERE vrsta=? AND v=?", (json.dumps(p), int(now), x["vrsta"], x["v"]))
            out.append(f"{x['vrsta']} {'prolazi' if p['prolazi'] else 'ne prolazi'}")
    return out


def tjedan(con, now, _r=None, dolar=B.dolar):
    jucer = int(now) // D - 1
    ned = jucer - (jucer + 4) % 7                           # the last Sunday that is over; 1.1.1970. was a Thursday
    ime = "{0}-W{1:02d}".format(*dt.date.fromordinal(ned + P.NULTI).isocalendar())
    podijeljen, = con.execute("SELECT MIN(dan) FROM uzrok WHERE coin='BTC' AND dan>=?", (ned,)).fetchone()      # the Sunday, or the first day after it: a Sunday with a hole does not cost the week
    if con.execute("SELECT 1 FROM dnevnik WHERE tjedan=?", (ime,)).fetchone() or podijeljen is None:
        return ""
    log = ""
    for _ in range(POKUSAJA if izvori.dohvat(("sluzbeno",)) else 0):          # the first answer of 28.12. was empty, the second whole
        try:
            red = dolar()
            with con:
                con.executemany("INSERT OR IGNORE INTO dan VALUES ('dolar',?,?,?)", [(d, v, _natrag((d + 1) * D, now, KASNO_DOLAR)) for d, v in red.items()])
            log = ""
            break
        except Exception as e:  # noqa: BLE001 - on Monday morning the week waits for it, later the links go on with what is stored
            log = f"dolar nije pročitan: {_greska(e)}"
    if log and now < (ned + 1) * D + DOLAR_CEKA:
        return log
    log += "; " * bool(log) + "nedjelja ima rupu; " * (podijeljen > ned)
    if max(objave()) < now + 7 * D * max(U.SATI_TJ):
        log += "ucenje/objave.json: treba dodati datume objava; "
    zatv = _zatvaranja(con)
    with con:
        stanja = veze(con, now, ned, zatv)
        con.executemany(f"INSERT OR IGNORE INTO odgovor VALUES ({','.join('?' * 10)})",
                        Q.odgovori(con, ned, zatv, lambda: _vrhovi(con), not con.execute("SELECT 1 FROM trziste WHERE kraj=0").fetchone()))
        gotovo = presude(con, now)
    with con:
        n, sha = dnevnik.upisi(con, now, ned, ime, stanja)
    return f"{log}dnevnik {ime}: redaka {n}, sha256 {sha}" + "".join(f"; {x}" for x in gotovo)


# ---------- the look --------------------------------------------------------------------------------------------------------------------------

def otvori(path=None):
    con = sqlite3.connect(path or P.db_path(), timeout=30)
    con.executescript(P.SCHEMA)
    con.execute(Z.SCHEMA)
    with con:
        con.executemany("INSERT OR IGNORE INTO trziste (coin, kraj) VALUES (?,?)", [(c, c in B.SVIJET) for c in SVA])      # of those markets no premium is read
    return con


def upisnik(con, now, _r=None):
    """The signs and the frozen versions, before anything can be said of them."""
    with con:
        novi, sha = Q.upisi(con, now), smjer.model()[1]
        n = con.executemany("INSERT OR IGNORE INTO verzija (vrsta, v, kad, slucajeva, pravilo, otisak) VALUES (?,?,?,?,?,?)",
                            [(vrsta, v, int(now), smjer.SLUCAJEVA[h], smjer.PRAVILO.format(n=smjer.SLUCAJEVA[h]), sha) for vrsta, (v, h, nacin) in smjer.verzije().items() if nacin != "udio"]).rowcount
    return "; ".join([f"novi znakovi: {', '.join(novi)}"] * bool(novi) + [f"zamrznuto načina: {n}"] * (n > 0))


KORACI = (upisnik, ocitaj, kazu, zatvori, proslost, uzroci, prisilno, tjedan)


def prolaz(now=None, path=None, r=None, log=print):
    """One look; False when a step broke. r: the reader of the exchange, another one in the tests."""
    sada, uredno, red = _sat(now or time.time()), True, []
    if not izvori.dohvat(("hyperliquid",)):
        return True
    path = path or P.db_path()
    r, con = r or S.Reader(os.path.dirname(path) or ".", tries=POKUSAJA), otvori(path)
    try:
        for korak in KORACI:
            try:
                red.append(korak(con, sada(), r))
            except Exception as e:  # noqa: BLE001 - one step never stops the others
                log(f"učenje, {korak.__name__}: {_greska(e)}")
                uredno = False
        if any(red):
            log("učenje: " + "; ".join(x for x in red if x))
        return uredno
    finally:
        con.close()


def natrag(najvise=None, log=print):
    """The whole past, by hand; a busy exchange is waited for."""
    con, r = otvori(), S.Reader(os.path.dirname(P.db_path()) or ".", log=lambda *x: log(*x))
    try:
        for _ in range(100):
            try:
                log(proslost(con, time.time(), r, najvise, log) or "prošlost je cijela")
                break
            except (OSError, ValueError) as e:
                log(f"stalo: {_greska(e)}; nastavljam za 2 minute")
                time.sleep(120)
        log(uzroci(con, time.time()))
    finally:
        con.close()


def nauci():
    con = otvori()
    try:
        zatv = _zatvaranja(con)
    finally:
        con.close()
    nizovi = [zatv[c] for c in smjer.COINI]
    do = max(map(max, nizovi))
    return {"recept": 1, "iz": f"Hyperliquid, daily closes of Bitcoin and Ether from its own trades, {P.iso(min(map(min, nizovi)))} to {P.iso(do)}", "h": smjer.nauci(nizovi)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Što miče tržište: skuplja, dijeli dane i zapisuje. Analiza, ništa ne kupuje.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for ime, pomoc in (("prolaz", "što je na redu"), ("stanje", "što je spremno"), ("nauci", "brojke nove zamrznute verzije")):
        sub.add_parser(ime, help=pomoc)
    sub.add_parser("natrag", help="ostatak prošlosti").add_argument("--najvise", type=int)
    a = ap.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass

    def log(*x):
        print(*x, flush=True)
    if a.cmd == "prolaz":
        return 0 if prolaz(log=log) else 1
    if a.cmd == "natrag":
        natrag(a.najvise, log)
    else:
        log(json.dumps(P.sazetak() if a.cmd == "stanje" else nauci(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
