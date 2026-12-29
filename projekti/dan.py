"""The whole market or only this coin (28.12.2026., vlasnik: "da je makro naš fokus i veliki coinovi"): one finished UTC day of a coin, split into what
went together with Bitcoin and what was its own, beside what the other coins did. Pure functions: closing prices in, numbers out; no clock, no database,
no words. They describe a day that is over; nothing of it says where a price goes.

    racun(nizovi)      {id: [(dan, px, ...)]} as serija.py stores them, "btc" is Bitcoin -> the table T the other two read
    coin(T, id)        its last day beside Bitcoin and the others, None without one
    trziste(T)         the last day of Bitcoin beside the middle one of the other coins, None without one

A change is always one day against the day before; next to a hole there is none. All of a day i is counted from days up to i, what is "usual" only from
the days before it:

    with Bitcoin   exp(link x ln(1 + Bitcoin's change)) - 1, the link by least squares from the daily logarithms of the VEZA days before
    its own        the rest of the change
    usual          the middle size (without the sign) over the GOD days before
    share          1 - squares of the own parts / squares of the changes around their mean, over the last GOD days

The kind of a day only names it, it predicts nothing. The limits were set on 28.12.2026. by reading real past days beside their numbers (two years, 29
coins), then all 19,132 of them were counted for names the picture or the numbers under it contradict. A coin is held against the others too: by its own
part alone 27 of 29 coins would have gone "their own way" on 3 December 2026, the day mostly Bitcoin fell, and one that rose 4 % while all the others fell
would have had "nothing unusual".

    market     "mirno"    neither Bitcoin nor the middle coin moved more than usual
               "cijelo"   they went the same way, the middle coin at least half as far (and Bitcoin more than usual, or half as far as it)
               "bitcoin"  Bitcoin moved, the middle coin less than half as far or the other way
               "ostali"   the others moved, Bitcoin did not
    coin       "drugi"    near the others and far from Bitcoin, and the way most of them went; or they were split and only Bitcoin moved
               "trziste"  with the whole market or with Bitcoin, its own part under twice the usual one
               "oboje"    with them too, but clearly more or less than usual
               "obican"   none of these; its move and what Bitcoin gives are both under twice its usual move, and so large an own part is not rare for it
               "sam"      its own way: none of these
               "premalo"  under NAJMANJE days to say what is usual

"With" somebody is the same way, between half and twice as far; "near" the others is no farther from the middle coin than most of them were that day."""
import datetime as dt
import math
from statistics import median

BTC = "btc"
PRAVILO = 1                      # goes up when something of the rule changes: the ledger keeps it beside every sentence
VEZA, NAJMANJE = 90, 60          # days the link is measured on, and the fewest; also the fewest that say what is usual and what the share is
GOD = 365
DVAPUT, POLA, BLIZU = 2, .5, 1.5
NISTA = .0005                    # a smaller change reads 0,0 %: such a price neither rose nor fell
VECINA, RIJETKO = .6, .1         # so large a part of the other coins is "most" of them; on under so large a part of the days before: "rare"
NAJMANJE_COINA = 20              # under so many other coins a day has no middle one: in the morning the prices may come in parts
VELIK = .05                      # a day of Bitcoin large enough to be counted: how often did the others not go with it


def _promjene(niz, prvi, n):
    """[the change of day prvi + i against the day before it, None when one of the two is missing]."""
    px = [None] * n
    for dan, p, *_ in niz:
        px[dt.date.fromisoformat(dan).toordinal() - prvi] = p
    return [None] + [b / a - 1 if a and b else None for a, b in zip(px, px[1:])]


def _s_bitcoinom(r, btc):
    """[what the coin would have done on day i had it followed Bitcoin as in the VEZA days before]; None under NAJMANJE of them."""
    par, out = [None if a is None or b is None else (math.log1p(b), math.log1p(a)) for a, b in zip(r, btc)], []
    n, x, y, xx, xy = 0, 0.0, 0.0, 0.0, 0.0
    for i, b in enumerate(btc):
        for j, z in ((i - 1, 1), (i - VEZA - 1, -1)):           # yesterday comes into the window, the day that is too old leaves it
            if j >= 0 and par[j]:
                u, v = par[j]
                n, x, y, xx, xy = n + z, x + z * u, y + z * v, xx + z * u * u, xy + z * u * v
        s = xx - x * x / n if n >= NAJMANJE else 0
        out.append(math.expm1((xy - x * y / n) / s * math.log1p(b)) if s > 1e-9 and b is not None else None)
    return out


def racun(nizovi):
    """T = {"dani": [ISO], "r": {id: [change]}, "s": {id: [with Bitcoin]}, "m": [middle change of the coins besides Bitcoin], "sirina": [the middle
    distance of those coins from it], "n": [how many they are]}; {} without Bitcoin."""
    if not nizovi.get(BTC):
        return {}
    d = [dt.date.fromisoformat(x[k][0]).toordinal() for x in nizovi.values() if x for k in (0, -1)]
    prvi, n = min(d), max(d) - min(d) + 1
    r = {i: _promjene(x, prvi, n) for i, x in nizovi.items() if x}
    m, sirina, koliko = [], [], []
    for red in zip(*(x for i, x in r.items() if i != BTC)):
        red = [v for v in red if v is not None]
        s = median(red) if len(red) >= NAJMANJE_COINA else None
        m.append(s)
        sirina.append(None if s is None else median(abs(v - s) for v in red))
        koliko.append(len(red))
    return {"dani": [dt.date.fromordinal(prvi + i).isoformat() for i in range(n)], "r": r, "m": m or [None] * n, "sirina": sirina, "n": koliko,
            "s": {i: _s_bitcoinom(x, r[BTC]) for i, x in r.items() if i != BTC}}


def _velicine(red, i):
    """The sizes of what is known of the GOD days before day i."""
    return [abs(v) for v in red[max(0, i - GOD):i] if v is not None]


def _uobicajeno(red, i):
    v = _velicine(red, i)
    return median(v) if len(v) >= NAJMANJE else None


def _manje(a, b):
    return [None if x is None or y is None else x - y for x, y in zip(a, b)]


def _zadnji(*redovi):
    return next((i for i in reversed(range(len(redovi[0]))) if all(x[i] is not None for x in redovi)), None)


def _vrsta_trzista(b, m, ub, um):
    """b, m = the change of Bitcoin and of the middle coin, ub, um = what is usual for each."""
    if abs(b) <= ub and abs(m) <= um:
        return "mirno"
    if b * m > 0 and abs(m) >= POLA * abs(b) and (abs(b) > ub or abs(b) >= POLA * abs(m)):
        return "cijelo"
    return "bitcoin" if abs(b) > ub else "ostali"


def trziste(T, i=None):
    """{"dan", "vrsta": None under NAJMANJE days, "btc", "srednji": the middle change of the other coins, "n": how many they are, "svi": {id: change}, "od": the
    first day we can say it of, "velikih": on so many days since then Bitcoin moved VELIK or more in this direction, this one counted, "samo_btc": on so many
    of those the middle coin went less than half as far; both None when this day is not one of them}."""
    if not T:
        return None
    btc, m = T["r"][BTC], T["m"]
    i = _zadnji(btc, m) if i is None else i
    if i is None or btc[i] is None or m[i] is None:
        return None
    b, ub, um, veliki = btc[i], _uobicajeno(btc, i), _uobicajeno(m, i), None
    if abs(b) >= VELIK:
        veliki = [y / x for x, y in zip(btc[:i + 1], m) if x is not None and y is not None and x * b > 0 and abs(x) >= VELIK]
    return {"dan": T["dani"][i], "vrsta": None if None in (ub, um) else _vrsta_trzista(b, m[i], ub, um), "btc": b, "srednji": m[i], "n": T["n"][i],
            "svi": {k: x[i] for k, x in T["r"].items() if x[i] is not None}, "od": next(d for d, v in zip(T["dani"], m) if v is not None),
            "velikih": veliki and len(veliki), "samo_btc": veliki and sum(x < POLA for x in veliki)}


def _vecina(svi, id):
    """The way most of the other coins went that day: 1 up, -1 down, 0 when they were split."""
    v = [x for i, x in svi.items() if i not in (BTC, id)]
    return next((z for z in (1, -1) if sum(z * x >= NISTA for x in v) >= VECINA * len(v)), 0)


def _vrsta(r, s, b, m, sirina, u, us, market, vecina, cesto):
    """r = the change, s = with Bitcoin, b, m = Bitcoin and the middle coin, sirina = the middle distance of the coins from it that day; u, us = what is usual
    for the change and for the own part; vecina = _vecina() of that day, cesto = the share of the days before with at least so large an own part."""
    miran, kao_inace = max(abs(r), abs(s)) < DVAPUT * u and cesto >= RIJETKO, abs(r - s) < DVAPUT * us
    s_drugima = vecina * r >= NISTA if vecina else market == "bitcoin"                   # split: then Bitcoin went alone, and near them is not after it
    if market != "cijelo" and s_drugima and abs(r - m) <= min(BLIZU * sirina, POLA * abs(r - b)):
        return "drugi"
    vodi = {"cijelo": (b, m), "bitcoin": (b,), "ostali": (m,)}.get(market, (m,) if vecina else ())     # those who moved that day
    iste = [abs(x) for x in (b, m, s) if x * r > 0]
    isto = vodi and all(x * r > 0 for x in vodi) and abs(r) <= max(iste) / POLA
    s_bitcoinom = r * b > 0 and s and POLA <= r / s <= 1 / POLA and abs(r) > u
    sa_svima = isto and market == "cijelo" and abs(r) >= POLA * min(abs(b), abs(m))
    if kao_inace and (s_bitcoinom or sa_svima):
        return "trziste"
    if isto and abs(r) >= POLA * min(abs(x) for x in (*vodi, s) if x * r > 0) and not (miran and (kao_inace or market != "cijelo")):
        return "oboje"
    return "obican" if miran else "sam"


def coin(T, id, i=None):
    """{"dan", "btc", "srednji", "n", "svi", "vecina": the way most of the other coins went, 0 when split, "market": the "vrsta" of trziste(), "vrsta", "px": its
    change} and, None for "premalo", {"s", "svoje": with Bitcoin and its own, "inace": its usual own part, "obicno": its usual change, "jos": on so many of the
    "dana" days before the own part was at least as large, "udio": the share of its movement that goes with Bitcoin}."""
    if not T or id not in T["s"]:
        return None
    r, s, btc, m = T["r"][id], T["s"][id], T["r"][BTC], T["m"]
    i = _zadnji(r, btc, m) if i is None else i
    t = None if i is None or r[i] is None else trziste(T, i)
    if not t:
        return None
    out = {**{k: t[k] for k in ("dan", "btc", "srednji", "n", "svi")}, "vecina": _vecina(t["svi"], id), "market": t["vrsta"], "vrsta": "premalo", "px": r[i],
           **dict.fromkeys(("s", "svoje", "inace", "obicno", "jos", "dana", "udio"))}
    svoje = _manje(r, s)
    u, us = _uobicajeno(r, i), _uobicajeno(svoje, i)
    if None in (t["vrsta"], s[i], u, us):
        return out
    prije = _velicine(svoje, i)
    jos = sum(v >= abs(svoje[i]) for v in prije)
    godina = [(x, y) for x, y in zip(r[max(0, i - GOD + 1):i + 1], svoje[max(0, i - GOD + 1):]) if y is not None]
    sredina = sum(x for x, _y in godina) / len(godina)
    ukupno = sum((x - sredina) ** 2 for x, _y in godina)
    return {**out, "vrsta": _vrsta(r[i], s[i], btc[i], m[i], T["sirina"][i], u, us, t["vrsta"], out["vecina"], jos / len(prije)), "s": s[i], "svoje": svoje[i],
            "inace": us, "obicno": u, "jos": jos, "dana": len(prije),
            "udio": max(0.0, 1 - sum(y * y for _x, y in godina) / ukupno) if ukupno else None}
