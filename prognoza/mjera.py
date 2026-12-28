"""How often the range of raspon.py held on our own past prices, and whether any known sign told up from down. No clock, no database: the job passes
the prices in and stores what comes out.

    mjeri(nizovi, vrijednost)    ({"brojevi": {h: (k, q)}, "raspon": {h: ...}, "smjer": [...], "od", "do", "coina"}, [rows for the ledger])

nizovi: {id: [(day number, price)]}, the oldest first; vrijednost: {id: $ of all its tokens today}, only for "the ten largest". Bitcoin is "btc".

RANGE, walking forward: every UCI days k and q are fitted on the results known by then, of all coins together, and used for the next UCI days, just as
the job does it live. A judged range knows nothing of what came after its day. Neighbouring days look at almost the same weeks and coins fall together,
so beside the number of ranges stands the number of SEPARATE periods, one after another.

DIRECTION: the closed list ZNAKOVI at 7 and 30 days, written down before the first price was read (28.12.2026.); it is not added to because of a result.
One separate period with all its coins is one case for the uncertainty, and the rule of the app (ui/zakljucci.level) counts all PROVJERA checks.

The coins are the ones that are large TODAY, so they were chosen afterwards: those that fell out in the meantime are missing. That flatters every
number here a little; only the ledger of posao.py, written before the result, is free of it.
"""
import math
from bisect import bisect_right
from collections import Counter
from statistics import median

from prognoza import raspon as R

UCI, PRVO_UCENJE = 7, 60            # days between two fits; the first one needs the results of so many different days
PROZOR = 182                        # "lately": ranges that ended in the last half-year
NAJVECIH = 10
ZA_COIN = 10                        # a coin alone gets a share only after so many separate periods
ZNAKOVI = ("prosjek50", "prosjek200", "btc30", "btc90", "tjedan", "vrh", "pola", "mirni")
TRECINE = ("tjedan", "vrh", "mirni")     # the best third of the coins of a day against the worst; the others split all coins by yes and no
NAJMANJE_COINA = 9                       # under so many coins there are no thirds
PROVJERA = len(ZNAKOVI) * len(R.H)
NAJMANJA_RAZLIKA = .05


# ---------- the range ---------------------------------------------------------------------------------------------------

def _parovi(nizovi, vel, h):
    """[(day, id, how far the price was after h days, how far the farthest close on the way, S, L, price, price then)] of every range whose end is
    known, by day. "How far": the absolute logarithm divided by the root of h."""
    out, kor = [], math.sqrt(h)
    for i, niz in nizovi.items():
        dani, px, (S, L) = [d for d, _p in niz], [p for _d, p in niz], vel[i]
        for j in range(R.NAJMANJE, len(niz)):
            put = px[j + 1:bisect_right(dani, dani[j] + h)] if dani[-1] >= dani[j] + h else ()
            if put:
                out.append((dani[j], i, abs(math.log(put[-1] / px[j])) / kor, max(math.log(max(put) / px[j]), -math.log(min(put) / px[j])) / kor,
                            S[j], L[j], px[j], put[-1]))
    return sorted(out, key=lambda x: x[0])


def _uklopi(liste):
    """(k, q): for each k its q is the CILJ point of result / size; the k with the smallest loss of an 80 % interval wins: its width, and ten times
    what a result was outside it."""
    najbolje = None
    for k, (red, zbroj) in liste.items():
        i = math.ceil(R.CILJ * len(red)) - 1
        q = red[i][0]
        gubitak = 2 * q * zbroj + 10 * sum(y - q * v for _u, y, v in red[i + 1:])
        if najbolje is None or gubitak < najbolje[0]:
            najbolje = gubitak, k, q
    return najbolje[1:]


def _hodaj(parovi, h, zadnji):
    """([(pair, half the width / root of h)] of every judged range, (k, q) for the days that come or None)."""
    liste, znam, sudim, dani, brojevi, out = {k: [[], 0.0] for k in R.MJESAVINE}, 0, 0, set(), None, []
    prvi = parovi[0][0] if parovi else zadnji
    for t in range(zadnji - (zadnji - prvi) // UCI * UCI, zadnji + 1, UCI):
        novi = []
        while znam < len(parovi) and parovi[znam][0] + h <= t:
            novi.append(parovi[znam])
            znam += 1
        dani.update(p[0] for p in novi)
        for k, x in liste.items():
            v = [R.velicina(p[4], p[5], k) for p in novi]
            x[0] = sorted(x[0] + [(p[2] / w, p[2], w) for p, w in zip(novi, v)])
            x[1] += sum(v)
        if len(dani) >= PRVO_UCENJE:
            brojevi = _uklopi(liste)
        while sudim < len(parovi) and parovi[sudim][0] < t + UCI:      # the days before t were passed over at the step before
            p = parovi[sudim]
            if brojevi:
                out.append((p, brojevi[1] * R.velicina(p[4], p[5], brojevi[0])))
            sudim += 1
    return out, brojevi


def _od100(xs):
    xs = list(xs)
    return round(100 * sum(xs) / len(xs), 1) if xs else None


def _sazetak(sud, h, zadnji, najveci):
    """What the page needs of the judged ranges. Shares are of 100."""
    prvi, kraj = sud[0][0][0], sud[-1][0][0]
    red = [(p[0], p[1], p[2] <= w, p[3] > w, w * math.sqrt(h)) for p, w in sud]           # day, coin, held at the end, was outside on the way, width
    pola = (prvi + kraj + 1) // 2
    skupine = {"btc": lambda i: i == "btc", "eth": lambda i: i == "eth", "najveci": lambda i: i in najveci, "ostali": lambda i: i not in najveci}
    return {"n": len(red), "od": prvi, "do": kraj, "razdoblja": (kraj - prvi) // h + 1, "unutar": _od100(r[2] for r in red),
            "zadnjih": _od100(r[2] for r in red if r[0] + h > zadnji - PROZOR), "putem": _od100(r[3] for r in red),
            "polovice": [_od100(r[2] for r in red if (r[0] < pola) == x) for x in (True, False)],
            "skupine": {s: {"unutar": _od100(r[2] for r in red if f(r[1])), "sirina": round(median([r[4] for r in red if f(r[1])] or [0]), 4)}
                        for s, f in skupine.items()},
            "coini": {i: _od100(r[2] for r in red if r[1] == i) for i, n in sorted(Counter(r[1] for r in red).items()) if n >= ZA_COIN * h}}


# ---------- the direction --------------------------------------------------------------------------------------------------

def _strane(nizovi, vel):
    """{sign: {day: {id: on which side}}}: True is only a name for one of the two sides."""
    btc, out = dict(nizovi.get("btc", ())), {z: {} for z in ZNAKOVI}
    for i, niz in nizovi.items():
        px, zbroj = [p for _d, p in niz], [0.0]
        for p in px:
            zbroj.append(zbroj[-1] + p)
        for j, (d, p) in enumerate(niz):
            x = {}
            if j >= 199:
                prosjek, vrh = (zbroj[j + 1] - zbroj[j - 199]) / 200, p / max(px[max(0, j - 364):j + 1])
                x = {"prosjek50": (zbroj[j + 1] - zbroj[j - 49]) / 50 > prosjek, "prosjek200": p > prosjek, "vrh": vrh, "pola": vrh >= .5}
            for n in (30, 90):
                if i != "btc" and j >= n and d in btc and niz[j - n][0] in btc:
                    x[f"btc{n}"] = p / px[j - n] > btc[d] / btc[niz[j - n][0]]
            if j >= 7:
                x["tjedan"] = p / px[j - 7]
            if vel[i][0][j] is not None:
                x["mirni"] = -vel[i][0][j]
            for z, a in x.items():
                out[z].setdefault(d, {})[i] = a
    for z in TRECINE:
        for d, x in out[z].items():
            red = sorted(x, key=x.get)
            n = len(red) // 3 if len(red) >= NAJMANJE_COINA else 0
            out[z][d] = {**dict.fromkeys(red[:n], False), **dict.fromkeys(red[len(red) - n:], True)}
    return out


def _raste(nizovi, h):
    """{(id, day): is the price higher after h days}."""
    out = {}
    for i, niz in nizovi.items():
        dani, px = [d for d, _p in niz], [p for _d, p in niz]
        for j, d in enumerate(dani):
            if dani[-1] >= d + h:
                out[i, d] = px[bisect_right(dani, d + h) - 1] > px[j]
    return out


def _razlika(dani):
    """(difference of the two shares of rises, its uncertainty, coin-days) of separate days [(n, rises, n, rises)]; None when a side is empty. Every
    day is ONE case with all its coins: what they share is not counted again."""
    a, ra, b, rb = map(sum, zip(*dani)) if dani else (0, 0, 0, 0)
    if not a or not b or len(dani) < 2:
        return None
    e = sum(((r1 - ra / a * n1) / a - (r2 - rb / b * n2) / b) ** 2 for n1, r1, n2, r2 in dani)
    return ra / a - rb / b, math.sqrt(e * len(dani) / (len(dani) - 1)), a + b


def _dio(po_danu, h):
    """{"r", "z", "n", "n_odv"} of some days. The h ways to choose separate days are averaged, their uncertainty too: more ways are not more proof."""
    if not po_danu:
        return {"r": None, "z": None, "n": 0, "n_odv": 0}
    prvi = min(po_danu)
    x = [_razlika([v for d, v in sorted(po_danu.items()) if (d - prvi) % h == s]) for s in range(h)]
    x = [v for v in x if v]
    r, se, n = (sum(v[j] for v in x) / len(x) if x else None for j in range(3))
    odv = min(len({(d - prvi) // h for d, v in po_danu.items() if v[s]}) for s in (0, 2))
    return {"r": r, "z": r / se if se else None, "n": round(n or 0), "n_odv": odv}


def smjer(nizovi, vel):
    """One dictionary per check: sign, h, level, the shares of rises after each side, cases, separate periods, z."""
    from ui import zakljucci as Z          # the one rule of the app for what may be said; imported only when it is measured
    out, strane = [], _strane(nizovi, vel)
    for h in R.H:
        raste = _raste(nizovi, h)
        for znak in ZNAKOVI:
            po = {}
            for d, x in strane[znak].items():
                v = [0, 0, 0, 0]
                for i, da in x.items():
                    if (i, d) in raste:
                        v[0 if da else 2] += 1
                        v[1 if da else 3] += raste[i, d]
                if v[0] or v[2]:
                    po[d] = v
            dani = sorted(po)
            pola = dani[len(dani) // 2] if dani else 0
            stari, novi = _dio({d: v for d, v in po.items() if d < pola}, h), _dio({d: v for d, v in po.items() if d >= pola}, h)
            p = {**_dio(po, h), "min": NAJMANJA_RAZLIKA, "strane": [sum(1 for v in po.values() if v[s]) for s in (0, 2)],
                 "stariji": {**stari, "n": stari["n_odv"]}, "noviji": {**novi, "n": novi["n_odv"]}}
            a, ra, b, rb = map(sum, zip(*po.values())) if po else (0, 0, 0, 0)
            out.append({"znak": znak, "h": h, "razina": Z.level(p, PROVJERA), "poslije": [_od100([ra / a]) if a else None, _od100([rb / b]) if b else None],
                        "n": p["n"], "razdoblja": p["n_odv"], "z": None if p["z"] is None else round(p["z"], 2)})
    return out


# ---------- all of it -------------------------------------------------------------------------------------------------------

def mjeri(nizovi, vrijednost=None):
    """The whole measurement and its ranges of the last half-year as rows (day, id, h, price, low, high, price then, held, outside on the way) for the
    ledger, whose windows are not empty on the first day then. (None, []) while no range can be judged."""
    vel, zadnji = {i: R.velicine(x) for i, x in nizovi.items()}, max(x[-1][0] for x in nizovi.values())
    v = vrijednost or {}
    najveci = set(sorted(v, key=lambda i: -v[i])[:NAJVECIH])
    brojevi, raspon, redovi = {}, {}, []
    for h in R.H:
        sud, broj = _hodaj(_parovi(nizovi, vel, h), h, zadnji)
        if not sud or not broj:
            continue
        brojevi[h], raspon[h] = broj, _sazetak(sud, h, zadnji, najveci)
        for (d, i, y, m, _S, _L, px, kraj), w in sud:
            if d + h > zadnji - PROZOR:
                s = w * math.sqrt(h)
                redovi.append((d, i, h, px, px * math.exp(-s), px * math.exp(s), kraj, int(y <= w), int(m > w)))
    if not raspon:
        return None, []
    return {"brojevi": brojevi, "raspon": raspon, "smjer": smjer(nizovi, vel), "od": min(x[0][0] for x in nizovi.values()), "do": zadnji,
            "coina": len(nizovi)}, redovi
