"""Up or down, only written down (28.12.2026.): every morning, for the next day and the next seven, Bitcoin and Ether, what each way of guessing says before anybody can know. Nobody sees it.

    udio          the champion: the price rises as often as it did in the year before
    prosjek200    up while the last close is above the mean of the last 200, else down; no chance
    cijene7       seven facts about the price (cinjenice) through a small model. Its numbers were fitted ONCE, on what was known on 28.12.2026., and are frozen in smjer1.json: Bitcoin and
                  Ether on the exchange's own trades since 2023, a year of which goes into the first fact
    sredina       the middle of udio and cijene7
    trziste       the market's own odds, read just before the day began; only where somebody really offers (burza.izgledi)

A day is a UTC day, close to close. Every way and horizon is a kind of its own in the ledger ("ucenje1_cijene7"), beside it stands how often the claim comes true anyway, and each frozen version
gets ONE trial, whose rule (PRAVILO) and size (SLUCAJEVA) were written down before its first morning. A loser may come back only as a new version with a new trial.

    zapisi(con, now)          the claims of this morning, into the ledger: zapisnik/posao.py calls it and hands its connection over, so the ledger keeps one writer
    presudi(redovi, n)        the trial
    nauci(nizovi)             the numbers of a new version, by hand: python3 ucenje/posao.py nauci

What the pilot found on 2024 to 2026: none of these beat the usual share. They run so that the app can say it with its own record, or find out that it changed."""
import hashlib
import json
import math
import os
import random

from ucenje import podaci as P
from ucenje.uzrok import rijesi
from zapisnik import podaci as Z

H, D = 3600, 86400
COINI = ("BTC", "ETH")
ROKOVI = (1, 7)
SLUCAJEVA = {1: 150, 7: 70}                 # separate mornings; every seventh for seven days
GOD, PROSJEK = 365, 200
JUTRO_H = 12                                # later the morning is missed and stays empty
JAZ = .05                                   # odds whose bid and ask lie farther apart are no odds
NACINI = ("udio", "prosjek200", "cijene7", "sredina", "trziste")
MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "smjer1.json")
PRAVILO = ("Counted are the mornings whose days do not overlap: the first one, then always the first after the days of the last counted one are over (for seven days every seventh). Bitcoin and Ether "
           "of one morning are one case. The first {n} that have their result are judged, once. The gain of a claim is "
           "(usual share - result) squared minus (chance - result) squared, and without a chance: true or not, minus how often it is true anyway. It passes when 95 of 100 draws of the mornings "
           "(four in a row together) have a gain above zero, when it gains more than each of 20 made-up rivals (its own claims moved by a random number of mornings) and when in each of five "
           "groups of chances the share that rose is within 7 points of the chance, or within what chance alone allows (two standard errors).")
SUPARNIKA, BLOK, IZVLACENJA, SKUPINA, ODMAK = 20, 4, 1000, 5, .07


# ---------- the ways ----------------------------------------------------------------------------------------------------------

def cinjenice(px):
    """The seven facts of the last day of px, closes of days in a row (GOD + 1 of them at least): the change of 1, 7, 30 and 90 days in usual sizes of such a change, how far the price
    stands from its mean of 200 days and from the highest of a year, and how wild the last month was beside the year."""
    px = px[-GOD - 1:]
    if len(px) <= GOD:
        return None
    lc = [math.log(p) for p in px]
    r = [b - a for a, b in zip(lc, lc[1:])]
    s30, s365 = (math.sqrt(sum(x * x for x in r[-n:]) / n) for n in (30, GOD))
    if not s30:
        return None
    return [*((lc[-1] - lc[-1 - n]) / (s30 * math.sqrt(n)) for n in (1, 7, 30, 90)), lc[-1] - math.log(sum(px[-PROSJEK:]) / PROSJEK), lc[-1] - max(lc[-GOD:]), math.log(s30 / s365)]


def _svedi(x, m):
    return [1.0, *(max(-3.0, min(3.0, (v - a) / s)) for v, a, s in zip(x, m["sredina"], m["raspon"]))]


def sansa(x, m):
    """The chance of a rise by the frozen numbers m of one horizon."""
    return 1 / (1 + math.exp(-sum(b * z for b, z in zip(m["b"], _svedi(x, m)))))


def model():
    """({days: the frozen numbers}, the fingerprint of the file)."""
    with open(MODEL, "rb") as f:
        tekst = f.read()
    return {int(h): m for h, m in json.loads(tekst)["h"].items()}, hashlib.sha256(tekst).hexdigest()


def verzije():
    """{kind of the ledger: (v, days, way)}; what is frozen carries its fingerprint."""
    sha = model()[1][:8]
    return {f"ucenje{h}_{n}": (f"{n}/{sha if n in ('cijene7', 'sredina') else 1}", h, n) for h in ROKOVI for n in NACINI}


def izjave(dani, dan, trziste=None):
    """[(kind, v, days, {"p", "lo", "hi", "osnova"})] about the days after `dan`, from the closes {day: price} up to it. trziste: {days: chance}."""
    px, brojevi = [], model()[0]
    while dan - len(px) in dani and len(px) <= GOD:
        px.append(dani[dan - len(px)])
    if len(px) < PROSJEK:
        return []
    px.reverse()
    x, out = cinjenice(px), []
    for vrsta, (v, h, nacin) in verzije().items():
        u = Z.udio_rasta(dani, dan, h)
        if u is None:
            continue
        m = sansa(x, brojevi[h]) if x else None
        if nacin == "prosjek200":
            gore = px[-1] > sum(px[-PROSJEK:]) / PROSJEK
            out.append((vrsta, v, h, {"lo": px[-1], "osnova": u} if gore else {"hi": px[-1], "osnova": round(1 - u, 4)}))
            continue
        p = {"udio": u, "cijene7": m, "sredina": m and (u + m) / 2, "trziste": (trziste or {}).get(h)}[nacin]
        if p is not None:
            out.append((vrsta, v, h, {"p": round(p, 4), "lo": px[-1], "osnova": u}))
    return out


# ---------- the morning -------------------------------------------------------------------------------------------------------

def zapisi(con, now):
    """The claims of the morning of `now`, once; how many were written. con: the ledger's connection."""
    dan, n = int(now) // D - 1, 0
    if now % D > JUTRO_H * H:
        return 0
    for coin in COINI:
        dani, trziste = P.zatvaranja(coin, dan), P.trziste_kaze(coin, dan, JAZ)
        for vrsta, v, h, k in izjave(dani, dan, trziste):
            rok = (dan + h + 1) * D
            if not con.execute("SELECT 1 FROM tvrdnja WHERE vrsta=? AND coin=? AND rok=?", (vrsta, coin.lower(), rok)).fetchone():
                n += Z.upisi(con, vrsta, coin.lower(), int(now), v, 0, rok=rok, izvor_id=f"{coin}/{rok // D - 1}", **k)
    return n


# ---------- the trial -----------------------------------------------------------------------------------------------------------

def _dobitak(r, p=None):
    """The gain of one claim r (PRAVILO); p: the chance, or 1 and 0 for up and down, of somebody else."""
    raslo = r["tocno"] if r["lo"] is not None else 1 - r["tocno"]
    gore = r["osnova"] if r["lo"] is not None else 1 - r["osnova"]
    p = _kaze(r) if p is None else p
    return (gore - raslo) ** 2 - (p - raslo) ** 2 if r["p"] is not None else (p == raslo) - (gore if p else 1 - gore)


def _kaze(r):
    return r["p"] if r["p"] is not None else int(r["lo"] is not None)


def presudi(redovi, n):
    """The one trial of a version: {"jutara", "dobitak", "donja": the low end, "suparnik": the best rival, "skupine": [(said, happened)], "prolazi"}; None before n mornings have their result.
    redovi: its rows in the ledger with a result, by the time they were said."""
    po = {}
    for r in Z.odvojene(redovi):
        if r["tocno"] is not None:
            po.setdefault(r["rok"], {})[r["coin"]] = r
    jutra = [po[k] for k in sorted(po)][:n]
    if len(jutra) < n:
        return None

    def prosjek(pomak=0):
        out = []
        for i, j in enumerate(jutra):
            drugi = jutra[i - pomak]
            v = [_dobitak(r, _kaze(drugi[c]) if pomak else None) for c, r in j.items() if c in drugi]
            out.append(sum(v) / len(v) if v else 0.0)
        return out
    rnd, svoj = random.Random(n), prosjek()
    blokovi = [sum(svoj[i:i + BLOK]) for i in range(n - BLOK + 1)]
    izvuceno = sorted(sum(rnd.choice(blokovi) for _ in range(math.ceil(n / BLOK))) for _ in range(IZVLACENJA))
    donja, suparnik = izvuceno[IZVLACENJA // 20], max(sum(prosjek(k)) / n for k in rnd.sample(range(BLOK, n - BLOK), SUPARNIKA))
    svi, skupine, drze = sorted(((r["p"], r["tocno"]) for j in jutra for r in j.values() if r["p"] is not None), key=lambda x: x[0]), [], True
    for i in range(SKUPINA if svi else 0):
        g = svi[i * len(svi) // SKUPINA:(i + 1) * len(svi) // SKUPINA]
        rekli, bilo = (sum(x) / len(g) for x in zip(*g))
        skupine.append((round(rekli, 3), round(bilo, 3)))
        drze &= abs(rekli - bilo) <= max(ODMAK, 1 / math.sqrt(n / SKUPINA))              # two standard errors of a share near one half, a morning a case
    dobitak = sum(svoj) / n
    return {"jutara": n, "dobitak": round(dobitak, 5), "donja": round(donja / math.ceil(n / BLOK) / BLOK, 5), "suparnik": round(suparnik, 5), "skupine": skupine,
            "prolazi": bool(donja > 0 and dobitak > suparnik and drze)}


# ---------- a new version, by hand ----------------------------------------------------------------------------------------------

def _uklopi(X, y, kazna):
    """The numbers of a logistic regression with a ridge on all but the constant, by Newton's steps."""
    k, b = len(X[0]), [0.0] * len(X[0])
    for _ in range(25):
        g, M = [0.0] * k, [[0.0] * k for _ in range(k)]
        for x, v in zip(X, y):
            q = 1 / (1 + math.exp(-sum(a * c for a, c in zip(b, x))))
            w = q * (1 - q)
            for i in range(k):
                g[i] += (q - v) * x[i]
                for j in range(i, k):
                    M[i][j] += w * x[i] * x[j]
        for i in range(k):
            for j in range(i):
                M[i][j] = M[j][i]
            if i:
                g[i] += kazna * b[i]
                M[i][i] += kazna
        korak = rijesi(M, g)
        b = [u - v for u, v in zip(b, korak)]
        if max(map(abs, korak)) < 1e-9:
            break
    return b


def nauci(nizovi):
    """What smjer1.json holds. nizovi: [{day: close}], a coin each. The penalty is that of the pilot: 20 times the days of the horizon, because neighbouring days share their weeks."""
    out = {}
    for h in ROKOVI:
        X, y = [], []
        for dani in nizovi:
            red = sorted(dani)
            for i in range(GOD, len(red) - h):
                if red[i] - red[i - GOD] == GOD and red[i + h] - red[i] == h:
                    X.append(cinjenice([dani[d] for d in red[i - GOD:i + 1]]))
                    y.append(int(dani[red[i + h]] > dani[red[i]]))
        sredina = [sum(v) / len(v) for v in zip(*X)]
        raspon = [math.sqrt(sum((x - m) ** 2 for x in v) / len(v)) for v, m in zip(zip(*X), sredina)]
        m = {"sredina": [round(v, 6) for v in sredina], "raspon": [round(v, 6) for v in raspon]}
        out[h] = {**m, "b": [round(v, 6) for v in _uklopi([_svedi(x, m) for x in X], y, 20.0 * h)], "redaka": len(X), "raslo": round(sum(y) / len(y), 4)}
    return out
