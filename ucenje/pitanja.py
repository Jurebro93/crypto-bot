"""The register of signs (28.12.2026.): a sign is a claim that something seen today says something about later. Hundreds of them can be tried on the same past and some always look good, so:

  - a sign goes into the register with its exact condition, its horizon, the direction in which it should work, the smallest difference worth a word and a fingerprint of all that, BEFORE it is
    judged; only days after that count (one exception, said in its own text: posudeno_proslost). A row can neither be changed nor deleted
  - what works against its written direction is no proof of the sign, however strong it is: its level is then SUPROTNO. smjer: 1 higher more often, -1 lower, 0 nothing is expected and the text
    names no direction, so a link either way counts
  - at most NAJVISE_MJESECNO new ones a month: a guard, not a habit
  - every sign has a twin: the same series, moved by a number of weeks that comes from the fingerprint, so nobody chooses it. A sign that does no better than the best twin says nothing
  - the number of all signs ever tried, those of the pilot included (PRIJE), goes into the one rule of the app (ui/zakljucci.level) and is never set back
  - nobody proposes a sign by machine, and no machine judges one: this file and that rule do

    PITANJA                       the signs, in the order they enter; a new one is added at the end, an old one is never changed (its fingerprint would no longer fit)
    upisi(con, now)               writes the next ones into the register
    odgovori(con, dan, ...)       what each has shown up to that day, with its twin: rows of `odgovor`
"""
import hashlib
import json
import math
import random
import time
from itertools import accumulate
from statistics import median, stdev

H, D = 3600, 86400
NAJVISE_MJESECNO = 4
# what the pilot of 28.12.2026. had already tried on the same days, counted in its results: 54 states before a week, 32 links of the same and the next day, 36 forecasts, 20 signs at turning points,
# 58 of what came after large days, releases and extreme premiums, 26 days of the week and hours of the day, 18 leads of the shares, gold, euro and oil by the hour
PRIJE = 54 + 32 + 36 + 20 + 58 + 26 + 18
# those of them that asked whether the price would be higher or lower later, the only ones a page may name when it says that no sign tells up from down: 18 of the states (the others asked about large
# falls and size), the links with the next day, the forecasts, 54 of what came after (the others asked about size), the days and the hours, the leads. None of them passed
PRIJE_SMJER = 18 + 16 + 36 + 54 + 26 + 18
TJEDANA = (5, 26)                       # how far a twin may be moved
OBICNI = ("BTC", "ETH")                 # where the pilot had looked
VELIK, OBICNO_D, OBICNO_MIN = 2.5, 90, 80
PREMIJA_MIN, PREMIJA_VRH, PREMIJA_SATI = 60, .9, 18
BLOK_D, IZVLACENJA = 28, 1000           # days drawn together: outcomes of seven days share their days, and wild weeks come together
SUPROTNO = "suprotno"                   # the level of a sign that shows something, but the other way round


def _sutra(niz, hr, en):
    return {"kljuc": f"sutra_{niz}", "hr": f"Pomak {hr} govori nešto i o Bitcoinu idućeg radnog dana.", "en": f"A move of {en} says something about Bitcoin on the next working day, too.", "h": 1, "smjer": 0,
            "najmanje": .15, "uvjet": f"rank correlation of the daily log change of '{niz}' on a working day with Bitcoin's on the next working day both have; expected: nothing"}


_POSUDENO = ("a coin rose on a UTC day by more than 2.5 times its middle daily move of the 90 days before (at least 80 of them), and the highest hourly premium of that day (at least 18 hours) "
             "was above those of 90 of 100 days of the 90 before (at least 60); the outcome: is the close 7 days later higher; compared with the same coins on all other days")
PITANJA = (
    {"kljuc": "posudeno_dalje", "hr": "Veliki rast na dan kad je cijena oklada s posuđenim novcem bila neobično visoka prema običnoj cijeni nastavlja se i idućih sedam dana.",
     "en": "A large rise on a day when the price of the bets with borrowed money was unusually high against the plain price goes on over the next seven days.", "h": 7, "smjer": 1, "najmanje": .05,
     "uvjet": _POSUDENO + "; all coins, days after the entry"},
    # the one exception to "only days after": days of other coins whose premium nobody had looked at when this was written. Once, and it is no confirmation of the sign above, only a warning if it fails
    {"kljuc": "posudeno_proslost", "hr": "Isto, u prošlosti ostalih coina, koju dotad nitko nije gledao.", "en": "The same, in the past of the other coins, which nobody had looked at before.", "h": 7,
     "smjer": 1, "najmanje": .05, "uvjet": _POSUDENO + "; without Bitcoin and Ether and without the days up to 7 days from one on which either of them had the sign (there it was first seen); days "
     "before the entry, judged once, when their whole past is here"},
    _sutra("tehno", "tehnoloških dionica", "technology shares"),
    _sutra("zlato", "cijene zlata", "gold"),
    _sutra("dolar", "tečaja dolara", "the dollar"),
    _sutra("dionice", "velikih američkih dionica", "large US shares"),
    _sutra("euro", "tečaja eura", "the euro"),
)


def otisak(q):
    return hashlib.sha256(json.dumps([q[k] for k in ("kljuc", "hr", "en", "uvjet", "h", "smjer", "najmanje")], ensure_ascii=False).encode()).hexdigest()


def pomak(sha):
    """How many days the twin of a sign with this fingerprint is moved: whole weeks, so that a Monday stays a Monday."""
    return 7 * random.Random(int(sha[:16], 16)).randint(*TJEDANA)


def svih(con):
    """The number of all signs ever tried."""
    return con.execute("SELECT MAX(redni) FROM pitanje").fetchone()[0] or PRIJE


def upisi(con, now):
    """The keys that were written now. Days count from tomorrow on: today is not over, but a part of it has been seen."""
    ima = {k for k, in con.execute("SELECT kljuc FROM pitanje")}
    mjesec = time.strftime("%Y-%m", time.gmtime(now))
    smije = NAJVISE_MJESECNO - con.execute("SELECT COUNT(*) FROM pitanje WHERE strftime('%Y-%m', kad, 'unixepoch')=?", (mjesec,)).fetchone()[0]
    novi = [q for q in PITANJA if q["kljuc"] not in ima][:max(0, smije)]
    for i, q in enumerate(novi, svih(con) + 1):
        sha = otisak(q)
        con.execute("INSERT INTO pitanje (kljuc, kad, od, hr, en, uvjet, h, smjer, najmanje, otisak, pomak, redni) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (q["kljuc"], int(now), int(now) // D + 1, q["hr"], q["en"], q["uvjet"], q["h"], q["smjer"], q["najmanje"], sha, pomak(sha), i))
    return [q["kljuc"] for q in novi]


# ---------- a large rise on a day with an unusually high premium ------------------------------------------------------------------

def _posudeno(px, vrhovi):
    """{day: had it the sign} of one coin. px: {day: close}, vrhovi: {day: its highest hourly premium}."""
    r, out = {d: math.log(p / px[d - 1]) for d, p in px.items() if d - 1 in px}, {}
    for d, x in r.items():
        obicno = [abs(r[k]) for k in range(d - OBICNO_D, d) if k in r]
        prije = [vrhovi[k] for k in range(d - OBICNO_D, d) if k in vrhovi]
        if len(obicno) >= OBICNO_MIN and len(prije) >= PREMIJA_MIN and d in vrhovi:
            v = vrhovi[d]
            out[d] = x > VELIK * median(obicno) and sum((p < v) + .5 * (p == v) for p in prije) >= PREMIJA_VRH * len(prije)
    return out


def _redovi(znak, zatv, h, od, do, pomak=0, bez=()):
    """[(coins with the sign, how many of them were higher h days later, coins without it, how many of those)], a day a row, of the days od to do whose h days are over."""
    out = []
    for d in range(od, do - h + 1):
        red = [0, 0, 0, 0]
        for c, z in znak.items() if d not in bez else ():
            s, px = z.get(d - pomak), zatv[c]
            if s is not None and d in px and d + h in px:
                k = 0 if s else 2
                red[k] += 1
                red[k + 1] += px[d + h] > px[d]
        out.append(tuple(red))
    return out


def _odvojeno(redovi, h):
    """How many of the days with the sign are cases of their own: one, and the next that is at least h days later."""
    n, zadnji = 0, -h
    for i, x in enumerate(redovi):
        if x[0] and i - zadnji >= h:
            n, zadnji = n + 1, i
    return n


def _dio(redovi):
    """{"r": how much more often higher with the sign than without, "z"} of some days; the uncertainty is the larger of the one of blocks of BLOK_D days and of plain counting."""
    a, ya, b, yb = map(sum, zip(*redovi)) if redovi else (0, 0, 0, 0)
    if not (a and b):
        return {"r": None, "z": None, "n": 0}
    r, n, rnd, izvuceno = ya / a - yb / b, len(redovi), random.Random(len(redovi)), []
    blok, zbroj = min(BLOK_D, n), [list(accumulate(v, initial=0)) for v in zip(*redovi)]
    for _ in range(IZVLACENJA):
        p = [rnd.randrange(n - blok + 1) for _ in range(math.ceil(n / blok))]
        k, yk, j, yj = (sum(s[i + blok] - s[i] for i in p) for s in zbroj)
        if k and j:
            izvuceno.append(yk / k - yj / j)
    se = max(stdev(izvuceno) if len(izvuceno) > 1 else 0, math.sqrt(ya / a * (1 - ya / a) / a + yb / b * (1 - yb / b) / b))
    return {"r": round(r, 4), "z": round(r / se, 3) if se else None, "n": a}


def razlika(redovi, h, najmanje):
    """What ui/zakljucci.level reads: a half counts by its separate cases, so that one wild week is not ten of them."""
    pola = len(redovi) // 2
    a, _ya, b, _yb = map(sum, zip(*redovi)) if redovi else (0, 0, 0, 0)
    return {**_dio(redovi), "n_odv": _odvojeno(redovi, h), "strane": [a, b], "min": najmanje,
            **{k: {**_dio(x), "n": _odvojeno(x, h)} for k, x in (("stariji", redovi[:pola]), ("noviji", redovi[pola:]))}}


# ---------- the links with the next day -------------------------------------------------------------------------------------------

def radni(d):
    return (d + 3) % 7 < 5                      # 1.1.1970. was a Thursday


def promjena(px, sluzbeno=False):
    """{working day: the log change} of {day: close}, against the day before; sluzbeno: a series that is published on working days only, against the last one before, at most 5 days back."""
    dani, out = sorted(px), {}
    for a, b in zip(dani, dani[1:]):
        if radni(b) and b - a <= (5 if sluzbeno else 1):
            out[b] = math.log(px[b] / px[a])
    return out


def parovi(x, y, sutra=False, od=None, pomak=0):
    """([x], [y]) of the working days both have, in the order of time; sutra: y of the next such day. od: from this day of x on; pomak: x as it was so many days before."""
    dani = [d for d in sorted(y) if d - pomak in x]
    red = [(x[a - pomak], y[b]) for a, b in (zip(dani, dani[1:]) if sutra else zip(dani, dani)) if od is None or a >= od]
    return [a for a, _b in red], [b for _a, b in red]


def veza(xs, ys):
    """The rank link of two series with both halves, as ui/zakljucci.level reads it."""
    from makrosit.korelacije import ranks
    from ui import zakljucci as Z
    return Z.veza(ranks(xs), ranks(ys))


# ---------- the answers -----------------------------------------------------------------------------------------------------------

def odgovori(con, dan, zatv, vrhovi, cijela_proslost):
    """[(key, day, n, r, z, level, the twin's r, z, level, how many signs were ever tried)] for the register rows of con that can be looked at. zatv: {coin or series: {day: close}}; vrhovi():
    {coin: {day: highest premium}}, asked for only when needed; cijela_proslost: is the past of all coins here. Of the days after `dan` nothing is used, however late the week is written."""
    from ui import zakljucci as Z
    m, out, znak, zatv = svih(con), [], None, {c: {d: p for d, p in x.items() if d <= dan} for c, x in zatv.items()}
    for kljuc, od, h, smjer, najmanje, k in con.execute("SELECT kljuc, od, h, smjer, najmanje, pomak FROM pitanje ORDER BY redni").fetchall():
        if kljuc.startswith("sutra_"):
            niz = kljuc.partition("_")[2]
            x, y = promjena(zatv.get(niz) or {}, niz == "dolar"), promjena(zatv.get("BTC") or {})
            p, b = ({**veza(*parovi(x, y, True, od, s)), "min": najmanje} for s in (0, k))
        else:
            proslost = kljuc == "posudeno_proslost"
            if proslost and (not cijela_proslost or con.execute("SELECT 1 FROM odgovor WHERE kljuc=?", (kljuc,)).fetchone()):
                continue
            if znak is None:
                v = vrhovi()
                znak = {c: _posudeno(zatv[c], v[c]) for c in v if c in zatv}
            drugi = {c: z for c, z in znak.items() if not proslost or c not in OBICNI}
            prvi = min((min(z) for z in drugi.values() if z), default=od)
            bez = {d + i for c in OBICNI if proslost for d, s in znak.get(c, {}).items() if s for i in range(-h, h + 1)}
            p, b = (razlika(_redovi(drugi, zatv, h, *((prvi, od - 1) if proslost else (od, dan)), s, bez), h, najmanje) for s in (0, k))
        razina = Z.level(p, m)
        out.append((kljuc, dan, p["n"], p["r"], p["z"], SUPROTNO if razina in ("naznaka", "potvrdeno") and smjer * p["r"] < 0 else razina, b["r"], b["z"], Z.level(b, m), m))
    return out
