"""Where the price of a project stands (28.12.): plain numbers from the daily prices (serija.py). No words, no network, nothing of it foretells a price.

    kretanje(red, btc, now)   red, btc = serija.niz() of the project and of Bitcoin; None without a day of the last week
    godina(ids)               {id: change in a year} of a few projects, one small query; the same number as kretanje gives
    mjesec(ids)               {id: between which two closes the price was in the last MJESEC days}, for the chart that stands in for a hidden forecast

A change is a part of 1 (0.12 = 12 % more), None when the past is too short for it. All days are the UTC days of serija.py."""
import bisect
import datetime as dt
import statistics
import time

from projekti import podaci as P, serija as S

GOD, GRAF_OD = 365, 60          # the days of the chart, and the fewest it is drawn from
BLIZU, BLIZU_GOD = 3, 7         # so many days beside the wanted one will do when it is missing (a year: the plan may give 365 days in all)
JACE = .05                      # better or worse than Bitcoin only by more than this
TJEDAN, SLOZNO = 7, 5           # so many days of a week must show the same number of tokens
MJESEC, DANA_MJ = 30, 25        # days, and how many of them must be there


def _prije(dan, n):
    return (dt.date.fromisoformat(dan) - dt.timedelta(days=n)).isoformat()


def promjena(red, n):
    """The change of the price over n days up to the last one."""
    if not red:
        return None
    dani, cilj, tol = [r[0] for r in red], _prije(red[-1][0], n), BLIZU_GOD if n >= GOD else BLIZU
    i = bisect.bisect_left(dani, cilj)
    blizu = [(abs((dt.date.fromisoformat(dani[j]) - dt.date.fromisoformat(cilj)).days), j) for j in (i - 1, i) if 0 <= j < len(dani) - 1]
    if not blizu or min(blizu)[0] > tol:
        return None
    return red[-1][1] / red[min(blizu)[1]][1] - 1


def _tokena(red):
    """The usual number of tokens on the market (value / price) in a week; None when its days disagree, because the source is counting anew."""
    x = [mc / px for _d, px, mc, _v in red if mc]
    m = statistics.median(x) if x else 0
    return m if sum(abs(v / m - 1) < .02 for v in x) >= SLOZNO else None


def rast_tokena(red):
    """How much the number of tokens on the market grew in a year: the last week against the same week a year before."""
    prvi = [r for r in red if r[0] >= _prije(red[-1][0], GOD + TJEDAN - 1)][:TJEDAN]
    if (dt.date.fromisoformat(red[-1][0]) - dt.date.fromisoformat(prvi[0][0])).days < GOD - BLIZU_GOD:
        return None
    a, b = _tokena(prvi), _tokena(red[-TJEDAN:])
    return b / a - 1 if a and b else None


def kretanje(red, btc=(), now=None):
    """{"dan", "px": the last day and its price, "staro": older than the day before yesterday, "od": first day we have, "godina": the days of the chart,
    "cijela": they are a whole year, "p": {30, 90, 365: change}, "btc": {the same of Bitcoin over the same days}, "jace": 1 better than Bitcoin over 90 days,
    -1 worse, 0 alike, None unknown, "vrh": (day, price) of the highest day of the chart, "ispod": how far under it (0 = there), "tokeni": rast_tokena}"""
    now = now or time.time()
    if not red or red[-1][0] < S._dan(now - (P.KRAJ_D + 1) * P.D):
        return None
    dan, px = red[-1][:2]
    btc = [r for r in btc if r[0] <= dan]
    btc = btc if btc and btc[-1][0] == dan else []
    god = [r for r in red if r[0] >= _prije(dan, GOD)]
    p, b = ({n: promjena(x, n) for n in (30, 90, GOD)} for x in (red, btc))
    omjer = None if p[90] is None or b[90] is None else (1 + p[90]) / (1 + b[90]) - 1
    vrh = max(god, key=lambda r: r[1])
    return {"dan": dan, "px": px, "staro": dan < S._dan(now - 2 * P.D), "od": red[0][0], "godina": god, "cijela": p[GOD] is not None, "p": p, "btc": b,
            "jace": None if omjer is None else 0 if abs(omjer) <= JACE else 1 if omjer > 0 else -1,
            "vrh": vrh[:2], "ispod": 1 - px / vrh[1], "tokeni": rast_tokena(red)}


def godina(ids, now=None, path=None):
    now = now or time.time()
    d = lambda n: S._dan(now - n * P.D)     # noqa: E731
    q = P._redci(f"SELECT id, dan, px FROM serija WHERE id IN ({','.join('?' * len(ids))}) AND (dan BETWEEN ? AND ? OR dan BETWEEN ? AND ?) ORDER BY id, dan",
                 (*ids, d(P.KRAJ_D + 1), d(1), d(GOD + P.KRAJ_D + 1 + BLIZU_GOD), d(GOD + 1 - BLIZU_GOD)), path)
    po = {}
    for r in q:
        po.setdefault(r["id"], []).append((r["dan"], r["px"]))
    out = {i: promjena(red, GOD) for i, red in po.items()}
    return {i: x for i, x in out.items() if x is not None}


def mjesec(ids, now=None, path=None):
    """{id: {"dan": number of the last finished day we have, "px": its price, "lo", "hi": the lowest and the highest close of the last MJESEC days}}; without the coins
    whose prices are old or too few."""
    now = now or time.time()
    d = lambda n: S._dan(now - n * P.D)     # noqa: E731
    po, out = {}, {}
    for r in P._redci(f"SELECT id, dan, px FROM serija WHERE id IN ({','.join('?' * len(ids))}) AND dan BETWEEN ? AND ? ORDER BY id, dan", (*ids, d(MJESEC + 3), d(1)), path):
        po.setdefault(r["id"], []).append((r["dan"], r["px"]))
    for i, red in po.items():
        zadnji = red[-1][0]
        px = [x for dan, x in red if dan >= _prije(zadnji, MJESEC)]
        if zadnji >= d(P.STARO_D + 1) and len(px) >= DANA_MJ:
            out[i] = {"dan": dt.date.fromisoformat(zadnji).toordinal() - dt.date(1970, 1, 1).toordinal(), "px": px[-1], "lo": min(px), "hi": max(px)}
    return out
