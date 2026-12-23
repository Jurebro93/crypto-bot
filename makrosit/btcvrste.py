"""Did real buying or borrowed money carry BTC's sudden moves, and did it matter for what came next? (23.12.2026.,
vlasnik: "je li pumpa došla od leverage-a ili od spot buyinga i da se to uključi u korelaciju povijesnu"). A MEASUREMENT
of the past for the card "Bitcoin in a minute", not a forecast; nothing that trades reads it.

    python3 -m makrosit.btcvrste --cache DIR [--out FILE] [--full FILE]     # by hand; ~3,500 free requests

The event is the one of makrosit/btcpovijest.py (P.find_events: 5 % in 3 h, 72 h apart, known at the END of its hour).
The kind is told by the live card's own code (makrosit/btcminuta.py find_move, _flow, _oi, _verdict and their limits),
from finished hours and open interest readings up to that moment only. Two things differ from the live card:
  liquidations  no free history exists, so _verdict gets None: "squeeze" can never come out, and a move that the live
                card would call "mixed" because of forced closings is "spot" here
  closing       a name of this file: _verdict said "unclear" AND open interest fell by OI_UP or more during the move, so
                bets were being closed. The nearest honest stand-in for a squeeze; it does NOT show that they were forced
Kinds: spot, mixed (strong spot flow and new bets), leverage (new bets, no strong spot flow), closing, unclear, nodata.
The card's counts (compact) use the live card's own window at the hour the move became known, but only where the card
would have told this move at all. In 18 of 51 jumps and 10 of 50 falls of 5 % (78 of 190 and 59 of 180 of 3 %) it would
still have told another move, mostly one the other way; there window() falls back to the event's own three hours
("own_hours"). So the card says only that the past was sorted by the same rules, from what was known right after each
move, never that it would have shown the same. The kind depends on the window: from the event's OWN three hours only
(own=False, checked by an independent replica on 23.12.) 39 of 51 jumps and 42 of 50 falls of 5 % (163 of 190 and 154 of 180 of 3 %) get the same kind, and 12 hours later, as the live window grows,
27, 31, 115 and 116. No window shows the kinds to differ in what came next.
Sources (Binance, keyless): spot 1 h candles with the takers' buying, the archive's 5-minute open interest (BTC, from
September 2020; the reading on the hour, as the live store keeps it), funding, perpetual 1 h candles.
"""
import argparse
import calendar
import csv
import datetime as dt
import io
import json
import math
import os
import random
import statistics as st
import time
import urllib.error
import zipfile
from concurrent.futures import ThreadPoolExecutor

from makrosit import btcminuta as B
from makrosit import btcpovijest as P

H, D = 3600, 86400
ARCH = "https://data.binance.vision/data/futures/um"
OI_FROM = calendar.timegm((2020, 9, 1, 0, 0, 0))
KINDS = ("spot", "mixed", "leverage", "closing", "unclear")
# Large coins with a USDT pair for most of the period, INCLUDING ones that faded or left (EOS, MATIC), so the basket is
# not only today's winners. A coin counts from its first candle on and until its last one.
ALTS = ("ETH", "BNB", "XRP", "ADA", "SOL", "DOGE", "LTC", "LINK", "AVAX", "DOT", "TRX", "BCH", "ETC", "XLM", "EOS", "MATIC")
ALTS9 = ("ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC")
MIN_COINS = 5
NB = 2000              # bootstrap / permutation rounds
OI_GLITCH = 0.08       # a 5-minute reading this far from the median of the 30 minutes before AND after is a bad row


# ---------- downloads -------------------------------------------------------------------------------------------------

def _raw(url):
    """The bytes, or None when the archive has no such file."""
    from makrosit import collect as C
    for k in range(4):
        try:
            return C._get(url)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except OSError:
            pass
        time.sleep(1 + 2 * k)
    raise OSError(f"no answer: {url}")


def unzip_rows(raw):
    z = zipfile.ZipFile(io.BytesIO(raw))
    return list(csv.reader(io.StringIO(z.read(z.namelist()[0]).decode())))


def secs(x):
    """Seconds from a time in ms or (files since 2025) in us."""
    x = int(x)
    return x // 1_000_000 if x > 10 ** 14 else x // 1000


def _cached(path, make):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    v = make()
    with open(path + ".part", "w") as f:
        json.dump(v, f)
    os.replace(path + ".part", path)
    return v


def fetch_spot(ex, sym, start, now):
    base = f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1h&limit=1000&startTime="
    d = {}
    for raw in ex.map(lambda s: _raw(base + str(s * 1000)), range(start, now, 1000 * H)):
        for r in B.parse_klines(json.loads(raw)):
            if r[0] + H <= now:
                d[r[0]] = r
    return [d[t] for t in sorted(d)]


def fetch_oi(ex, now):
    """[(ts, BTC)] every reading of the daily files (they hold doubled and unsorted rows)."""
    def one(day):
        s = dt.datetime.fromtimestamp(day, dt.timezone.utc).strftime("%Y-%m-%d")
        raw = _raw(f"{ARCH}/daily/metrics/BTCUSDT/BTCUSDT-metrics-{s}.zip")
        out = []
        for r in unzip_rows(raw) if raw else ():
            if r[0][:2] == "20" and r[2]:
                v = float(r[2])
                if v > 0:
                    out.append((calendar.timegm(dt.datetime.strptime(r[0], "%Y-%m-%d %H:%M:%S").timetuple()), v))
        return out
    d = {}
    for x in ex.map(one, range(OI_FROM, now, D)):
        d.update(x)
    return sorted(d.items())


def _months(y, now):
    e = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    return [f"{a}-{m:02d}" for a in range(y, e.year + 1) for m in range(1, 13) if (a, m) <= (e.year, e.month)]


def fetch_funding(ex, now):
    def one(m):
        raw = _raw(f"{ARCH}/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-{m}.zip")
        return [(round(secs(r[0]) / H) * H, float(r[2])) for r in (unzip_rows(raw) if raw else ()) if r[0].isdigit()]
    return sorted({t: v for x in ex.map(one, _months(2020, now)) for t, v in x}.items())


def fetch_perp(ex, now):
    """[(hour, volume, taker buys)] of the perpetual."""
    def one(m):
        raw = _raw(f"{ARCH}/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-{m}.zip")
        return [(secs(r[0]), float(r[5]), float(r[9])) for r in (unzip_rows(raw) if raw else ()) if r[0].isdigit()]
    return sorted({r[0]: r for x in ex.map(one, _months(2020, now)) for r in x}.values())


def load(cache, now):
    os.makedirs(cache, exist_ok=True)
    start = int(P.START.timestamp())
    with ThreadPoolExecutor(8) as ex:
        def c(name, make):
            return _cached(os.path.join(cache, name + ".json"), make)
        return {"btc": [tuple(r) for r in c("btc", lambda: fetch_spot(ex, "BTCUSDT", start, now))],
                "oi5": c("oi5", lambda: fetch_oi(ex, now)),
                "fund": c("fund", lambda: fetch_funding(ex, now)),
                "perp": c("perp", lambda: fetch_perp(ex, now)),
                "alts": {a: c("alt_" + a, lambda a=a: [[r[0], r[1], r[4]] for r in fetch_spot(ex, a + "USDT", start, now)])
                         for a in ALTS}}


# ---------- pure parts --------------------------------------------------------------------------------------------------

def hourly_oi(pts):
    """({hour: BTC}, how many readings were thrown out as bad rows): the reading on the hour, else the last good one of
    the hour before it (never a later one)."""
    out, bad, before = {}, 0, {}
    for k, (t, v) in enumerate(pts):
        near = [x for _t, x in pts[max(0, k - 6):k + 7]]
        if abs(v / st.median(near) - 1) > OI_GLITCH:
            bad += 1
        elif t % H < 60:
            out[t // H * H] = v
        else:
            before[t // H * H + H] = v
    return {**before, **out}, bad


def find(rows, sign, step=P.STEP, gap=P.GAP_H, within=None):
    """P.find_events with other limits (robustness only). within=12: the close is `step` away from the lowest (highest)
    open of the last 12 hours instead of from the open two hours earlier."""
    out, last = [], None
    w = within or P.W
    for i in range(w - 1, len(rows)):
        if rows[i][0] - rows[i - w + 1][0] != (w - 1) * H or (last is not None and rows[i][0] - last <= gap * H):
            continue
        base = [r[1] for r in rows[i - w + 1:i + 1]] if within else [rows[i - w + 1][1]]
        if sign * (rows[i][4] / (min(base) if sign > 0 else max(base)) - 1) >= step:
            out.append(i)
            last = rows[i][0]
    return out


def window(rows, i, j, sign):
    """(s, w, own): the hours s..w over which the live card measures what carried the event i, seen after hour j closed.
    own=False: the card would tell another move at that moment (a larger one the other way), so the event's own hours
    are measured instead."""
    lo = max(0, j - B.LOOK_H - 48)
    K = rows[lo:j + 1]
    mv = B.find_move(K, rows[j][0] + H)
    if mv and mv["sign"] == sign and lo + mv["s"] <= i and lo + mv["w"] >= i - P.W + 1:
        return lo + mv["s"], lo + mv["w"], True
    s = i - P.W + 1
    return s, B._ext(rows, s, min(s + B.SWING_H, j + 1), sign), False


def kind_of(rows, oi, s, w, j, sign):
    """(kind, share of the net spot buying, change of the open interest or None): the live verdict at the end of hour j."""
    now = rows[j][0] + H
    t0, t1 = rows[s][0], rows[w][0] + H
    near = {t: oi[t] for t in range(t0 - 3 * H, now + 1, H) if t in oi}
    x = B._oi(near, t0, t1, now)
    share = B._flow(rows[s:w + 1])[1] or 0.0
    k = B._verdict(sign, share, x, None)
    mv = x["move"] if x else None
    if k == "unclear" and mv is not None and mv <= -B.OI_UP:
        k = "closing"
    return k, share, mv


def wilson(k, n, z=1.96):
    if not n:
        return None
    p, q = k / n, z * z / n
    m, d = (p + q / 2) / (1 + q), z * math.sqrt(p * (1 - p) / n + q / (4 * n)) / (1 + q)
    return [round(m - d, 3), round(m + d, 3)]


def med_ci(xs, rnd, nb=NB):
    """[median, low, high]: a 95 % bootstrap interval, none under 8 cases."""
    if not xs:
        return None
    m = round(st.median(xs), 4)
    if len(xs) < 8:
        return [m, None, None]
    b = sorted(st.median(rnd.choices(xs, k=len(xs))) for _ in range(nb))
    return [m, round(b[int(nb * .025)], 4), round(b[int(nb * .975)], 4)]


def perm_p(labels, vals, rnd, nb=NB):
    """The chance that groups drawn at random differ this much (sum of n x squared distance of the group mean)."""
    def stat(v):
        g = {}
        for a, x in zip(labels, v):
            c = g.setdefault(a, [0, 0.0])
            c[0] += 1
            c[1] += x
        return sum(c[1] ** 2 / c[0] for c in g.values())
    if len(set(labels)) < 2 or len(set(vals)) < 2:
        return None
    s0, v = stat(vals), list(vals)
    hit = 0
    for _ in range(nb):
        rnd.shuffle(v)
        hit += stat(v) >= s0 - 1e-12
    return round((hit + 1) / (nb + 1), 4)


def ranks(xs):
    o = sorted(range(len(xs)), key=xs.__getitem__)
    r = [0.0] * len(xs)
    k = 0
    while k < len(o):
        e = k
        while e + 1 < len(o) and xs[o[e + 1]] == xs[o[k]]:
            e += 1
        for q in range(k, e + 1):
            r[o[q]] = (k + e) / 2
        k = e + 1
    return r


def _r(s):
    n, x, y, xx, yy, xy = s
    a, b = n * xx - x * x, n * yy - y * y
    return (n * xy - x * y) / math.sqrt(a * b) if n > 2 and a > 0 and b > 0 else None


def corr(pts, block, rnd, nb=1000):
    """pts [(ts, x, y)]: n, Pearson r and Spearman rho, each with a 95 % interval that keeps `block` seconds together
    (neighbouring hours are not independent)."""
    out = {"n": len(pts)}
    if len(pts) < 30:
        return out
    xs, ys = [p[1] for p in pts], [p[2] for p in pts]
    for name, a, b in (("r", xs, ys), ("rho", ranks(xs), ranks(ys))):
        ma, mb = st.fmean(a), st.fmean(b)
        g = {}
        for (t, _x, _y), u, v in zip(pts, a, b):
            u, v = u - ma, v - mb
            c = g.setdefault(t // block, [0, 0, 0, 0, 0, 0])
            for q, z in enumerate((1, u, v, u * u, v * v, u * v)):
                c[q] += z
        G = list(g.values())
        bs = sorted(x for x in (_r([sum(c) for c in zip(*rnd.choices(G, k=len(G)))]) for _ in range(nb)) if x is not None)
        out[name] = [round(_r([sum(c) for c in zip(*G)]), 3), round(bs[int(len(bs) * .025)], 3),
                     round(bs[int(len(bs) * .975)], 3)]
    return out


# ---------- the measurement -------------------------------------------------------------------------------------------

class Data:
    def __init__(self, d, alts=ALTS):
        self.rows = d["btc"]
        self.oi, self.bad = hourly_oi(d["oi5"])
        self.fund = dict(map(tuple, d["fund"]))
        self.perp = {r[0]: r for r in map(tuple, d["perp"])}
        self.px = {}                      # coin -> {moment: price}, the close of the hour that ended then
        for a in alts:
            c = {t + H: q for t, _o, q in d["alts"][a]}
            for t, o, _q in d["alts"][a]:
                c.setdefault(t, o)
            self.px[a] = c

    def alts(self, t0, t1):
        """(mean change of the basket t0..t1, how many coins, how many rose)."""
        x = [c[t1] / c[t0] - 1 for c in self.px.values() if t0 in c and t1 in c]
        return (st.fmean(x), len(x), sum(v > 0 for v in x)) if len(x) >= MIN_COINS else (None, len(x), None)

    def funding(self, t):
        """The last rate settled at or before t."""
        return next((self.fund[x] for x in range(t // H * H, t - 9 * H, -H) if x in self.fund), None)


def cases(dat, events, sign, age=0, own=True, since=OI_FROM, oi=None):
    """One dict per event, seen `age` finished hours later. own=False: always the event's own hours, not the card's."""
    rows, out = dat.rows, []
    for i in events:
        j = i + age
        a = P.after(rows, i, sign, age)
        if a is None or rows[i][0] < since:
            continue
        s, w, same = window(rows, i, j, sign) if own else (
            i - P.W + 1, B._ext(rows, i - P.W + 1, min(i - P.W + 1 + B.SWING_H, j + 1), sign), False)
        k, share, om = kind_of(rows, dat.oi if oi is None else oi, s, w, j, sign)
        t = rows[j][0] + H
        t0 = rows[s][0]
        now = rows[j][4]
        same_a, nc, nup = dat.alts(t0, t)
        out.append({"t": t, "i": i, "kind": k, "share": share, "oi": om, "card": same, "fund": dat.funding(t),
                    "up24": a["up24"], "up7": a["up7"], "r24": rows[j + 24][4] / now - 1, "r7": rows[j + 168][4] / now - 1,
                    "btc": now / rows[s][1] - 1, "alt": same_a, "coins": nc, "with": (nup if sign > 0 else nc - nup)
                    if nup is not None else None,
                    "a24": dat.alts(t, t + D)[0], "a7": dat.alts(t, t + 7 * D)[0]})
    return out


def group(cs, rnd):
    n = len(cs)
    u1, u7 = sum(c["up24"] for c in cs), sum(c["up7"] for c in cs)

    def m(k):
        return med_ci([c[k] for c in cs if c[k] is not None], rnd)
    wi = [c["with"] / c["coins"] for c in cs if c["with"] is not None]
    return {"n": n, "up24": u1, "up24_ci": wilson(u1, n), "up7": u7, "up7_ci": wilson(u7, n), "r24": m("r24"), "r7": m("r7"),
            "btc_move": m("btc"), "alt_move": m("alt"), "alt24": m("a24"), "alt7": m("a7"),
            "alt_with": [sum(c["alt"] * c["btc"] > 0 for c in cs if c["alt"] is not None), len(wi)],
            "alt_up24": [sum(c["a24"] > 0 for c in cs if c["a24"] is not None), sum(c["a24"] is not None for c in cs)],
            "alt_up7": [sum(c["a7"] > 0 for c in cs if c["a7"] is not None), sum(c["a7"] is not None for c in cs)],
            "alt_same_way": round(st.median(wi), 3) if wi else None}


def tests(cs, labels, rnd):
    """p of 'the groups are the same' for every outcome (permutation; groups under 5 cases left out)."""
    keep = {k for k in set(labels) if labels.count(k) >= 5}
    out = {}
    for f in ("up24", "up7", "r24", "r7", "a24", "a7", "alt"):
        z = [(a, float(c[f])) for a, c in zip(labels, cs) if a in keep and c[f] is not None]
        if f in ("r24", "r7", "a24", "a7", "alt"):
            z = list(zip([a for a, _ in z], ranks([v for _, v in z])))      # one wild week must not decide
        out[f] = perm_p([a for a, _ in z], [v for _, v in z], rnd) if z else None
    return out


def split(cs, f, rnd):
    """Two groups by a yes/no rule: counts, and the difference of the shares up with a 95 % bootstrap interval."""
    a, b = [c for c in cs if f(c)], [c for c in cs if not f(c)]
    out = {"yes": group(a, rnd), "no": group(b, rnd), "p": tests(cs, [f(c) for c in cs], rnd)}
    if len(a) >= 5 and len(b) >= 5:
        for k in ("up24", "up7"):
            x, y = [c[k] for c in a], [c[k] for c in b]
            bs = sorted(st.fmean(rnd.choices(x, k=len(x))) - st.fmean(rnd.choices(y, k=len(y))) for _ in range(NB))
            out["diff_" + k] = [round(st.fmean(x) - st.fmean(y), 3), round(bs[int(NB * .025)], 3), round(bs[int(NB * .975)], 3)]
    return out


def kinds_table(cs, rnd):
    by = {k: group([c for c in cs if c["kind"] == k], rnd) for k in KINDS}
    good = [c for c in cs if c["kind"] != "nodata"]
    return {"all": group(good, rnd), "nodata": len(cs) - len(good), "not_card": sum(not c["card"] for c in good),
            "kinds": by, "p": tests(good, [c["kind"] for c in good], rnd)}


def usual(dat, since):
    rows = dat.rows
    z = [i for i in range(len(rows) - 168) if rows[i][0] >= since]
    out = {"n": len(z), "up24": round(sum(rows[i + 24][4] > rows[i][4] for i in z) / len(z), 4),
           "up7": round(sum(rows[i + 168][4] > rows[i][4] for i in z) / len(z), 4),
           "r24": round(st.median(rows[i + 24][4] / rows[i][4] - 1 for i in z), 4),
           "r7": round(st.median(rows[i + 168][4] / rows[i][4] - 1 for i in z), 4)}
    for k, d in (("alt24", D), ("alt7", 7 * D)):
        x = [v for v in (dat.alts(rows[i][0] + H, rows[i][0] + H + d)[0] for i in z[::6]) if v is not None]
        out[k] = round(st.median(x), 4)
    return out


def correlations(dat, rnd):
    """BTC's change against (a) net spot buying, (b) open interest, (c) funding, (d) net perpetual buying and the alts,
    in the same period and against BTC's change in the NEXT one."""
    rows, res = dat.rows, {}
    R = {r[0]: r for r in rows}
    for name, step, block in (("day", D, 14 * D), ("hour", H, 7 * D)):
        t0 = OI_FROM
        ser = {}
        for t in range(t0, rows[-1][0] + H - step + 1, step):
            hs = [R.get(x) for x in range(t, t + step, H)]
            if None in hs:
                continue
            o0, o1 = dat.oi.get(t), dat.oi.get(t + step)
            pp = [dat.perp.get(x) for x in range(t, t + step, H)]
            pv = sum(p[1] for p in pp) if None not in pp else 0
            fu = ([dat.fund[x] for x in range(t + H, t + step + 1, H) if x in dat.fund] if step == D
                  else [f for f in (dat.funding(t + H),) if f is not None])
            fu = fu or None
            if t + step > max(dat.fund):
                fu = None
            al = dat.alts(t, t + step)[0]
            ser[t] = {"btc": hs[-1][4] / hs[0][1] - 1, "spot": B._flow(hs)[1], "oi": o1 / o0 - 1 if o0 and o1 else None,
                      "fund": st.fmean(fu) if fu else None,
                      "perp": sum(2 * p[2] - p[1] for p in pp) / pv if pv else None, "alt": al}
        q = {}
        years = sorted({dt.datetime.fromtimestamp(t, dt.timezone.utc).year for t in ser})

        def pts(x, y, lag):
            return [(t, a[x], ser[t + lag][y]) for t, a in ser.items()
                    if a[x] is not None and t + lag in ser and ser[t + lag][y] is not None]
        for key, x, y in (("spot", "spot", "btc"), ("oi", "oi", "btc"), ("fund", "fund", "btc"), ("perp", "perp", "btc"),
                          ("alts", "btc", "alt")):
            for per, lag in (("same", 0), ("next", step)):
                z = pts(x, y, lag)
                e = corr(z, block, rnd)
                e["years"] = {}
                for yr in years:
                    a, b = calendar.timegm((yr, 1, 1, 0, 0, 0)), calendar.timegm((yr + 1, 1, 1, 0, 0, 0))
                    c = corr([p for p in z if a <= p[0] < b], block, rnd, 300)
                    e["years"][str(yr)] = [c["n"], *(c.get("r") or [None] * 3)]
                q[f"{key}_{per}"] = e
        res[name] = q
    return res


def study(d, now):
    rnd = random.Random(20261223)
    dat = Data(d)
    rows = dat.rows
    ev = {1: P.find_events(rows, 1), -1: P.find_events(rows, -1)}
    names = {1: "up", -1: "down"}
    full = {"oi_bad_rows": dat.bad, "oi_hours": len(dat.oi), "usual": usual(dat, OI_FROM),
            "usual_2018": usual(dat, 0), "events_2018": {names[s]: len(ev[s]) for s in ev}}
    full["primary"] = {names[s]: kinds_table(cases(dat, ev[s], s), rnd) for s in ev}
    full["ages"] = {names[s]: {str(a): kinds_table(cases(dat, ev[s], s, a), rnd) for a in P.AGES} for s in ev}
    base = {s: {c["i"]: c["kind"] for c in cases(dat, ev[s], s)} for s in ev}
    full["stays"] = {names[s]: {str(a): [sum(c["kind"] == base[s].get(c["i"]) for c in cs), len(cs)]
                                for a in P.AGES[1:] for cs in [cases(dat, ev[s], s, a)]} for s in ev}
    full["cases"] = {names[s]: [{k: (round(v, 5) if isinstance(v, float) else v) for k, v in c.items()}
                                for c in cases(dat, ev[s], s)] for s in ev}
    v = full["variants"] = {}

    def add(name, f):
        v[name] = {names[s]: f(s) for s in (1, -1)}
    add("A 3 % in 3 h, 72 h apart", lambda s: kinds_table(cases(dat, find(rows, s, .03), s), rnd))
    add("A2 3 % in 3 h, kind from the event's own 3 hours", lambda s: kinds_table(cases(dat, find(rows, s, .03), s, own=False), rnd))
    add("B 3 % within 12 h, 72 h apart", lambda s: kinds_table(cases(dat, find(rows, s, .03, within=12), s), rnd))
    add("C primary, 7 days apart", lambda s: kinds_table(cases(dat, find(rows, s, gap=168), s), rnd))
    add("D primary, kind from the event's own 3 hours", lambda s: kinds_table(cases(dat, ev[s], s, own=False), rnd))
    keep = B.SPOT_STRONG, B.OI_UP
    try:
        B.SPOT_STRONG = 0.05
        add("E primary, strong spot flow from 5 % instead of 10 %", lambda s: kinds_table(cases(dat, ev[s], s), rnd))
        B.SPOT_STRONG, B.OI_UP = keep[0], 0.01
        add("F primary, new bets from 1 % instead of 2 %", lambda s: kinds_table(cases(dat, ev[s], s), rnd))
    finally:
        B.SPOT_STRONG, B.OI_UP = keep
    n9 = Data(d, ALTS9)
    add("G primary, basket of 9 coins", lambda s: kinds_table(cases(n9, ev[s], s), rnd))
    sp = full["splits"] = {}
    A = {s: find(rows, s, .03) for s in ev}
    for tag, evs, since in (("5 % in 3 h", ev, OI_FROM), ("3 % in 3 h", A, OI_FROM), ("5 % in 3 h since 2018", ev, 0),
                            ("3 % in 3 h since 2018", A, 0)):
        for s in (1, -1):
            cs = cases(dat, evs[s], s, since=since)
            r = sp[f"{tag}, {names[s]}"] = {"strong spot flow": split(cs, lambda c: c["share"] * s >= B.SPOT_STRONG, rnd)}
            if since:
                g = [c for c in cs if c["oi"] is not None]
                r["new bets (OI up 2 %)"] = split(g, lambda c: c["oi"] >= B.OI_UP, rnd)
                r["bets closed (OI down 2 %)"] = split(g, lambda c: c["oi"] <= -B.OI_UP, rnd)
                g = [c for c in cs if c["fund"] is not None]
                r["funding high"] = split(g, lambda c: c["fund"] >= B.FUND_HOT, rnd)
                sg = [c for c in g if c["kind"] in ("spot", "leverage")]
                r["spot against leverage"] = split(sg, lambda c: c["kind"] == "spot", rnd)
    full["corr"] = correlations(dat, rnd)
    return full


WIDE = "A 3 % in 3 h, 72 h apart"


def differs(full, k):
    """Do the kinds differ in what came next (up after 24 h or 7 days)? Only when both samples say so after Bonferroni
    for the four questions asked (two directions x two horizons)."""
    return any(all((t[k]["p"].get(f) or 1) < 0.05 / 4 for t in (full["primary"], full["variants"][WIDE])) for f in ("up24", "up7"))


def compact(full, rows):
    """What the card reads: counts by kind for the sudden moves ("big") and with the smaller ones ("wide"), how often the
    big coins went the same way, and BTC's daily links [r, 95 % low, high]."""
    def day(t):
        return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")

    def g(x):
        return {"n": x["n"], "up24": x["up24"], "up7": x["up7"], "alt24": x["alt_up24"][0], "alt7": x["alt_up7"][0]}
    out = {"made": day(rows[-1][0]), "from": day(OI_FROM), "coins": len(ALTS),
           "source": "Binance: spot 1 h candles and open interest of the BTCUSDT perpetual",
           "definition": "big = the events of btcpovijest.py, wide = the same with 3 %; the kind by the live card's rules on what "
                         "was known in the hour the move became known (btcminuta._verdict without liquidations; closing = unclear and open interest down 2 % or more), "
                         "over the live card's window, or over the event's own 3 hours where the card would still have told another move (own_hours: in how many); "
                         "up24 / up7: BTC higher that long after the event's hour, alt24 / alt7: the basket of big coins"}
    for k in ("up", "down"):
        big, wide = full["primary"][k], full["variants"][WIDE][k]
        out[k] = {"with": big["all"]["alt_with"], "differs": differs(full, k), "own_hours": {"big": big["not_card"], "wide": wide["not_card"]},
                  **{nm: {"all": g(t["all"]), **{x: g(t["kinds"][x]) for x in KINDS}} for nm, t in (("big", big), ("wide", wide))}}
    out["day"] = {k: e["r"] for k, e in full["corr"]["day"].items()}
    return out


def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True, help="folder for the downloads (about 120 MB)")
    p.add_argument("--out", default=os.path.join(here, "btc_vrste.json"))
    p.add_argument("--full", help="also write every table here")
    p.add_argument("--until", default=None, help="YYYY-MM-DD: only hours before this UTC day")
    a = p.parse_args(argv)
    now = int(dt.datetime.now(dt.timezone.utc).timestamp()) if not a.until else calendar.timegm(
        dt.datetime.strptime(a.until, "%Y-%m-%d").timetuple())
    d = load(a.cache, now)
    full = study(d, now)
    if a.full:
        with open(a.full, "w") as f:
            json.dump(full, f)
    with open(a.out, "w") as f:
        json.dump(compact(full, d["btc"]), f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main()
