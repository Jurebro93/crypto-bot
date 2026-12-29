"""What the exchange's open interface says, as plain rows; the only place of the package with network. No database.

Every request goes through the app's one reader of that exchange (makrosit/hlsvijece.py): never more than one a second, at most half of the weight the exchange allows, a minute
of rest when it is busy. A missing, cut or strange answer raises; a market whose row cannot be read is left out, so a failed or half answer never becomes a number.

    ocitaj(r, dex)            {market: (price, premium, funding, open bets)} at this moment; one request for the coins, one for the markets of SVIJET
    svijece(r, ime, od, do)   [(start, last price, trading in $)] of the hours (or days) that closed in [od, do)
    premije(r, ime, od, do)   [(start of the hour, its mean premium, the funding paid at its end)]
    izgledi(r, now, cijene, lose)  what the market gives for the next decision of the Federal Reserve and for the price of Bitcoin and Ether
    dolar()                   {day: value} of the Federal Reserve's broad dollar index, official, on Mondays for the week before

r: hlsvijece.Reader (only its ask() is used). A premium is how far the price of the bets with borrowed money stands from the plain price, open bets are counted by the exchange on
both sides (collect.HL_OBJE), in coins.
"""
import calendar
import csv
import datetime as dt
import io
import math
import time

from makrosit import hlsvijece as S
from makrosit.kitovi import PROJEKTI_COINS

H, D = 3600, 86400
NULTI = dt.date(1970, 1, 1).toordinal()
COINI = ("BTC", *PROJEKTI_COINS)                    # Bitcoin and the projects of the app, as far as they trade there
# the round-the-clock markets of shares, gold, the euro and oil under our own names: an index is never called by its protected name
SVIJET = {"tehno": "xyz:XYZ100", "dionice": "xyz:SP500", "zlato": "xyz:GOLD", "euro": "xyz:EUR", "nafta": "xyz:CL"}
IMENA = {None: {c: c for c in COINI}, "xyz": SVIJET}
NJIHOVO = {**IMENA[None], **SVIJET}
VECINA = .8                                         # an answer with fewer of our markets is not whole
PREMIJA_H = 499                                     # hours of premium one request may ask for: the exchange gives at most 500
FED = {"template:policyRateIncrease": "rast", "template:policyRateNoChange": "isto", "template:policyRateDecrease": "pad"}
ROKOVI = {1: (D // 2, 3 * D // 2), 7: (5 * D, 9 * D)}      # "in a day", "in a week": every question ends at an hour of its own
SIROKO = .2                                         # a bid and an ask farther apart than this offer nothing
KNJIGA, NAJDULJE_S = 4, 300                         # so many offers around a price are asked for before it is left alone; so long all offers may take
H10 = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H10&series=122e3bcb627e8e53f1bf72a1a09cfb81&lastobs=1200&from=&to=&filetype=csv&label=include"
       "&layout=seriescolumn&type=package")
STUPAC = "JRXWTFB_N.B"


def _broj(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def ocitaj(r, dex=None):
    meta, ctx = r.ask({"type": "metaAndAssetCtxs", **({"dex": dex} if dex else {})}, 20)
    svi = meta["universe"]
    if len(svi) != len(ctx):
        raise ValueError("pola odgovora")
    red, out = {u["name"]: c or {} for u, c in zip(svi, ctx) if not u.get("isDelisted")}, {}
    for ime, njihovo in IMENA[dex].items():
        px, premija, funding, oi = (_broj(red.get(njihovo, {}).get(k)) for k in ("markPx", "premium", "funding", "openInterest"))
        if px and px > 0 and oi is not None and oi >= 0:
            out[ime] = px, premija, funding, oi
    if len(out) < VECINA * len(IMENA[dex]):
        raise ValueError(f"samo {len(out)} tržišta od {len(IMENA[dex])}")
    return out


def svijece(r, ime, od, do, tf="1h", svoje=False):
    """svoje: without the prices from elsewhere that the exchange puts before a coin's first trade on it (hlsvijece.own); for the long past."""
    korak = S.FRAMES[tf]
    got = r.ask({"type": "candleSnapshot", "req": {"coin": NJIHOVO[ime], "interval": tf, "startTime": int(od) * 1000, "endTime": int(do) * 1000 - 1}},
                S.weight(min(S.BACK, (do - od) // korak)))
    if not isinstance(got, list):
        raise ValueError("nije popis svijeća")
    r.gate.settle(S.weight(len(got)))
    red = S.parse(got, korak, do)
    return [(x[0], x[4], x[5]) for x in (S.own(red) if svoje else red) if x[0] >= od]


def premije(r, ime, od, do):
    """At most PREMIJA_H hours. The exchange stamps an hour a moment after its end."""
    got = r.ask({"type": "fundingHistory", "coin": NJIHOVO[ime], "startTime": int(od + H // 2) * 1000, "endTime": int(do + H // 2) * 1000}, 20 + (do - od) // H // 20 + 1)
    if not isinstance(got, list):
        raise ValueError("nije popis premija")
    out = {}
    for x in got:
        t, premija, funding = (int(x["time"]) // 1000 - H // 2) // H * H, _broj(x.get("premium")), _broj(x.get("fundingRate"))
        if od <= t < do and premija is not None and funding is not None:
            out[t] = premija, funding
    return [(t, *out[t]) for t in sorted(out)]


# ---------- the market's own odds ---------------------------------------------------------------------------------------

def _polja(x):
    return dict(q.split(":", 1) for q in x.get("description", "").split("|") if ":" in q)


def _kad(s):
    try:
        return calendar.timegm(time.strptime(s or "", "%Y%m%d-%H%M"))
    except ValueError:
        return 0


def _pitanja(now, cijene, pitanja, ishodi, promet, sredina):
    """([(name, number)] of the next decision and of the exchange's own questions of the day, {(coin, days): [(share of the way, lower question, upper one)]}, the best pair first)."""
    ime, odluke, ljestve, parovi = {x["outcome"]: x["name"] for x in ishodi}, [], {}, {}
    for q in pitanja:
        f = _polja(q)
        if q["name"] == "template:policyRateDecision" and "federal funds rate" in f.get("policyMeasure", "") and _kad(f.get("scheduledDecision")) > now:
            odluke.append((_kad(f["scheduledDecision"]), -sum(map(promet, q["namedOutcomes"])), q["namedOutcomes"]))
    kad, _promet, brojevi = min(odluke, default=(0, 0, ()))
    trazi = [(f"fed|{time.strftime('%Y-%m-%d', time.gmtime(kad))}|{FED[ime[i]]}", i) for i in brojevi if ime.get(i) in FED]
    for x in ishodi:
        f, i = _polja(x), x["outcome"]
        coin, kad, k = f.get("perp") or f.get("underlying"), _kad(f.get("time") or f.get("expiry")), _broj(f.get("threshold") or f.get("targetPrice"))
        if coin not in cijene or not k or kad <= now or sredina(i) is None:
            continue
        if f.get("class") == "priceBinary" and kad - now <= ROKOVI[1][1]:
            trazi.append((_ime(coin, kad, k, "burza"), i))
        elif x["name"] == "template:binaryPrice":
            ljestve.setdefault((coin, kad, x.get("venue") or ""), []).append((k, i))
    for (coin, kad, tko), red in ljestve.items():
        px, moze = cijene[coin], [d for d, (od, do) in ROKOVI.items() if od <= kad - now <= do]
        ispod, iznad = sorted((x for x in red if x[0] <= px), reverse=True), sorted(x for x in red if x[0] > px)
        for m, n in ((0, 0), (1, 0), (0, 1)) if moze else ():              # the two nearest prices, then one step farther below or above
            if len(ispod) > m and len(iznad) > n:
                (a, i), (b, j) = ispod[m], iznad[n]
                if sredina(i) > sredina(j):               # a higher price is always less likely: where that is not so, nobody has really offered
                    parovi.setdefault((coin, moze[0]), []).append((abs(kad - now - moze[0] * D), m + n, -promet(i) - promet(j), (px - a) / (b - a), (_ime(coin, kad, a, tko), i),
                                                                   (_ime(coin, kad, b, tko), j)))
    return trazi, {k: [x[3:] for x in sorted(v)] for k, v in parovi.items()}


def _ime(coin, kad, k, tko):
    return f"{coin}|{time.strftime('%Y-%m-%dT%H:%M', time.gmtime(kad))}|{k:.10g}|{tko}"


def _knjiga(r, broj):
    """(bid, ask) of the "yes" of a question; None when nobody offers one of them, or when they are too far apart."""
    strane = r.ask({"type": "l2Book", "coin": f"#{broj}0"}, 2)["levels"]
    if not all(strane) or len(strane) != 2:
        return None
    a, b = (_broj(x[0]["px"]) for x in strane)
    return (a, b) if None not in (a, b) and 0 <= a < b <= 1 and b - a <= SIROKO else None


def izgledi(r, now, cijene, lose=None):
    """[(question, chance, bid, ask, $ traded in the last 24 hours)]; the chance is the middle of bid and ask. cijene: {"BTC": price now, "ETH": ...}.
        fed|2027-01-27|rast (isto, pad)      the next decision on the interest rate: up (unchanged, down)
        BTC|2026-12-29T21:00|48500|fox       the price will be above 48,500 $ at that time (UTC); the last word is whose question it is, "burza" = the exchange's own
        BTC|1, BTC|7                         worked out from the two such questions around today's price: in about a day, a week it will be higher than NOW
    A question without a real offer on both sides is left out: the exchange answers 0.5 for one nobody trades. When one of the small requests fails, no more are sent, what had come in stays and
    the error goes into the list `lose`; but the three answers of the decision, the first ones asked for, belong together: without one of them nothing is given and the error is raised."""
    meta, (_spot, ctx) = r.ask({"type": "outcomeMeta"}, 20), r.ask({"type": "spotMetaAndAssetCtxs"}, 20)
    ctx = {c.get("coin"): c for c in ctx}

    def promet(i):
        return sum(_broj((ctx.get(f"#{i}{s}") or {}).get("dayNtlVlm")) or 0 for s in (0, 1))

    def sredina(i):
        return _broj((ctx.get(f"#{i}0") or {}).get("midPx"))
    trazi, parovi = _pitanja(now, cijene, meta["questions"], meta["outcomes"], promet, sredina)
    out, pitano, pocetak, lose = {}, {}, time.monotonic(), [] if lose is None else lose

    def pitaj(ime, i):
        if i not in pitano and not lose and time.monotonic() - pocetak < NAJDULJE_S:          # of a busy exchange an hour gets what came in by then, the decision of the bank first
            try:
                pitano[i] = ab = _knjiga(r, i)
            except Exception as e:  # noqa: BLE001
                if ime.startswith("fed|"):
                    raise
                return lose.append(e)
            if ab:
                out[ime] = sum(ab) / 2, *ab, promet(i)
        return pitano.get(i)
    for x in trazi:
        pitaj(*x)
    for (coin, dana), red in parovi.items():
        n = len(pitano)
        for w, a, b in red:
            if len(pitano) - n < KNJIGA and None not in (pitano.get(a[1], 1), pitano.get(b[1], 1)) and pitaj(*a) and pitaj(*b):
                out[f"{coin}|{dana}"] = *(x + w * (y - x) for x, y in zip(out[a[0]][:3], out[b[0]][:3])), out[a[0]][3] + out[b[0]][3]
                break
    return [(ime, *x) for ime, x in out.items()]


# ---------- the dollar ----------------------------------------------------------------------------------------------------

def dolar(citaj=None):
    from makrosit import collect as C
    red = list(csv.reader(io.StringIO((citaj or C._get)(H10).decode("utf-8-sig"))))
    i = next((i for i, x in enumerate(red) if x and x[0] == "Time Period"), None)
    if i is None or STUPAC not in red[i]:
        raise ValueError("indeks dolara: nije ta datoteka")
    k = red[i].index(STUPAC)
    return {dt.date.fromisoformat(x[0]).toordinal() - NULTI: _broj(x[k]) for x in red[i + 1:] if len(x) > k and _broj(x[k])}      # "ND" on a holiday
