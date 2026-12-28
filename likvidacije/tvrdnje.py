"""Do the named prices come? Our check of the accounts' levels (likvidacije/slozi.py). Pure: no network, no database, no clock.

A case = one account, one coin, one day, one side (several levels of it share one vote). It counts from the minute of the post: the price is compared with
hourly closes AFTER it, for ROK days; a case younger than that is not counted yet, reached or not (else only the quick hits would be in).
    hit      the share of the case's levels that an hourly close reached within ROK days
    usual    how often, starting at any other hour of the stored prices, a point at the same distance on the same side was reached within ROK days. The
             distance is measured in the restlessness of the price (KOLEB_SATI) known at each of the two hours: accounts write about levels when the price
             jumps, and in a restless week it reaches everything more often. Measured on 28 Dec 2026 on 200 days of prices: levels thrown at random into
             the hours in which the accounts wrote were reached 19 of 100 times more often than "usual" counted in per cent, 2 of 100 in this measure
Cases of one week move together, so the uncertainty is that of the weeks: the mean difference of each week is one number. Whether anything may be said is
decided by the one rule of the app (ui/zakljucci.level); one question is asked, so m = 1. By account only from RACUN_MIN cases each.
"""
import bisect
import datetime as dt
import math
from collections import deque

from likvidacije import slozi as S

D = 86400
ROK = 7
RACUN_MIN = 20
NAJMANJE = 0.05              # a smaller difference is not worth a word (as ui/zakljucci.MIN_RAZLIKA)
SATI_MIN = 24 * 30           # fewer starting hours are no "usual"
KOLEB_SATI = 7 * 24          # the restlessness of an hour: the typical hourly change of the 7 days before it
KOLEB_MIN = 1e-4             # a price that stands still has none; nothing is divided by zero


def kolebljivost(cijene):
    """The typical hourly change (as a share) of the KOLEB_SATI closes up to each hour; None where they are not all known. Nothing from later."""
    zbroj, out = [0.0], []
    for i, (_t, p) in enumerate(cijene):
        zbroj.append(zbroj[-1] + (math.log(p / cijene[i - 1][1]) ** 2 if i else 0.0))
        out.append(max(KOLEB_MIN, math.sqrt(max(0.0, zbroj[i + 1] - zbroj[i + 1 - KOLEB_SATI]) / KOLEB_SATI)) if i >= KOLEB_SATI else None)
    return out


def _naprijed(cijene, koleb):
    """(the highest, the lowest) close of the next ROK days, as the distance from the starting one in its restlessness, sorted, over every hour with the
    whole ROK days known."""
    n, gore, dolje = len(cijene), [], []
    mx, mn, j = deque(), deque(), 0
    for i in range(n):
        t0, p0 = cijene[i]
        if t0 + ROK * D > cijene[-1][0]:
            break
        while j < n and cijene[j][0] <= t0 + ROK * D:
            while mx and cijene[mx[-1]][1] <= cijene[j][1]:
                mx.pop()
            mx.append(j)
            while mn and cijene[mn[-1]][1] >= cijene[j][1]:
                mn.pop()
            mn.append(j)
            j += 1
        while mx[0] <= i and len(mx) > 1:
            mx.popleft()
        while mn[0] <= i and len(mn) > 1:
            mn.popleft()
        if koleb[i]:
            gore.append(math.log(cijene[mx[0]][1] / p0) / koleb[i])
            dolje.append(math.log(cijene[mn[0]][1] / p0) / koleb[i])
    return sorted(gore), sorted(dolje)


def slucajevi(cinjenice, cijene):
    """[{"racun", "coin", "dan", "tjedan", "strana", "ts", "n", "pogodak", "obicno"}] in the order of time. cijene: {coin: [(ts, close)]}."""
    koleb = {c: kolebljivost(p) for c, p in cijene.items()}
    baza = {c: _naprijed(p, koleb[c]) for c, p in cijene.items() if len(p) > KOLEB_SATI}
    po = {}
    for r in cinjenice:
        p = cijene.get(r["coin"]) or []
        if r["vrsta"] != "razina" or not p or r["ts"] + ROK * D > p[-1][0]:
            continue
        gore, dolje = baza.get(r["coin"], ([], []))
        m, k = S.smjesti(r, p), koleb[r["coin"]][bisect.bisect_right(p, (r["ts"], float("inf"))) - 1]
        if not m or not k or len(gore) < SATI_MIN:
            continue
        g = S.prag(r, m[0])
        put = math.log(g / m[1]) / k
        obicno = 1 - bisect.bisect_left(gore, put) / len(gore) if m[0] == "pad" else bisect.bisect_right(dolje, put) / len(dolje)
        po.setdefault((S.glas(r), r["coin"], S.dan(r["ts"]), m[0]), []).append((r, S.dosegnuta(p, r["ts"], g, m[0], r["ts"] + ROK * D) is not None, obicno))
    out = []
    for (_rac, coin, dan, strana), x in po.items():
        god, tj, _d = dt.date.fromisoformat(dan).isocalendar()
        out.append({"racun": x[0][0]["racun"], "coin": coin, "dan": dan, "tjedan": f"{god}-{tj:02d}", "strana": strana, "ts": min(r["ts"] for r, _h, _b in x), "n": len(x),
                    "pogodak": sum(h for _r, h, _b in x) / len(x), "obicno": sum(b for _r, _h, b in x) / len(x)})
    return sorted(out, key=lambda c: c["ts"])


def _dio(cc):
    """{"r", "z", "n", "tjedana"} of some cases: the mean difference and its size against the spread of the weeks."""
    if not cc:
        return {"r": None, "z": None, "n": 0, "tjedana": 0}
    r = sum(c["pogodak"] - c["obicno"] for c in cc) / len(cc)
    tj = {}
    for c in cc:
        tj.setdefault(c["tjedan"], []).append(c["pogodak"] - c["obicno"])
    n, z = len(tj), None
    if n >= 2:      # the cases of a week are added up first: a week is one throw, however many posts it had
        se = math.sqrt(sum((sum(v) - len(v) * r) ** 2 for v in tj.values()) * n / (n - 1)) / len(cc)
        z = r / se if se > 0 else None
    return {"r": r, "z": z, "n": len(cc), "tjedana": n}


def provjera(cc):
    """What the page says: {"n", "tjedana", "pogodak", "obicno", "p" (for ui/zakljucci.level), "racuni": [...]}; shares None without a case."""
    n = len(cc)
    a, h = _dio(cc), n // 2
    out = {"n": n, "tjedana": a["tjedana"], "pogodak": None, "obicno": None, "racuni": [],
           "p": {"r": a["r"], "z": a["z"], "n": n, "n_odv": a["tjedana"], "min": NAJMANJE, "stariji": _dio(cc[:h]), "noviji": _dio(cc[h:])}}
    if n:
        out.update(pogodak=sum(c["pogodak"] for c in cc) / n, obicno=sum(c["obicno"] for c in cc) / n)
    po = {}
    for c in cc:
        po.setdefault(c["racun"].lower(), []).append(c)
    for x in po.values():
        if len(x) >= RACUN_MIN:
            out["racuni"].append({"racun": x[0]["racun"], "n": len(x), "pogodak": sum(c["pogodak"] for c in x) / len(x), "obicno": sum(c["obicno"] for c in x) / len(x)})
    out["racuni"].sort(key=lambda x: x["obicno"] - x["pogodak"])
    return out
