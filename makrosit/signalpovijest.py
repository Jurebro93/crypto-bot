"""What the signs on the chart meant for memecoins before (25.12.2026., vlasnik): a MEASUREMENT of the past for the card
"What this means for memecoins" (makrosit/signali.py), not a forecast; nothing that trades reads it.

    python3 -m makrosit.signalpovijest --cache DIR [--out FILE]      # by hand, every few months; ~1,400 free requests

  sign      makrosit/znacajke.py: crosses of the 50 and 200 candle averages and RSI divergences on 1 h, 4 h and 1 day, each
            dated at the close at which it became known; the same code as on the server
  outcome   from that moment on, how much an equal-weighted basket of the memecoins that existed THEN changed (listed at least
            7 days and still trading; a coin that stopped keeps its last price): 24 h after a 1 h sign, 3 days after a 4 h
            one, 7 days after a daily one. At least 3 coins, so it starts at the end of 2021
  usual     the mean of the same outcome over every hour of the same period
  verdict   a difference holds when the older 60 % of the cases show it (99 % interval) AND the newer part, which had no say
            in it, shows the same sign (90 %). Asked twice: of the average change and of the share of rises, which is what
            the page prints. "yes" when both hold, the same way; "part" when only one does; "few" under 30 cases, 15 older,
            10 newer or 20 separate ones (cases closer than the outcome's length count as one); else "no": we found no
            reliable difference. A moving-block bootstrap of the time line (14 days, 28 for daily signs) keeps overlapping
            outcomes and crowded signs honest.
  flow      two more questions, one sample a day against the basket's next 24 h (rank correlation, the same two parts): the
            takers' net share of the last 24 h, and how far the price is from the most traded price of 7 days
What it can see (measured 25.12.2026. by adding a made-up effect, 100 tries a sign; found = "yes" or
"part"): 2 points in a day after 1 h signs of BTC and SOL in nine tries of ten or more (the memecoins have fewer cases, much less often); 3 points in 3 days after 4 h signs only in one try of
twelve to two of five, 5 points there in two of five to nineteen of twenty.
So "no" often misses even a clear difference and never means "no effect".
With this many comparisons one can still pass by chance.
Survivors: MEMES are the few memecoins that got a Binance listing, and part of the list was picked from today's category.
PNUT, which stopped trading on 16 Dec 2026, stays in until then.
Source: Binance spot 1 h candles, 4 h and daily ones built from them.
"""
import argparse
import calendar
import json
import os
import random
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from makrosit import korelacije as K
from makrosit import signali as S
from makrosit import znacajke as Z

H, D = 3600, 86400
START = calendar.timegm((2020, 9, 1, 0, 0, 0))
MEMES = ("DOGE", "SHIB", "PEOPLE", "PEPE", "FLOKI", "MEME", "BONK", "WIF", "BOME", "TURBO", "NEIRO", "1MBABYDOGE", "DOGS",
         "PNUT", "ACT", "PENGU", "TRUMP", "1000CAT", "1000CHEEMS", "TST", "BROCCOLI714", "BANANAS31", "TUT", "MUBARAK",
         "GIGGLE", "币安人生", "牛来", "MARSCOIN")
MIN_COINS, WAIT, STALE = 3, 7 * 24, 3
MIN_N, MIN_OLD, MIN_NEW, MIN_SEP = 30, 15, 10, 20
NB, SEED = 2000, 20261225


# ---------- candles ----------------------------------------------------------------------------------------------------

def load(pair, cache, now, tf="1h"):
    """Finished candles of one pair, from the cache or downloaded into it."""
    from makrosit import collect as C
    q, step = urllib.parse.quote(pair), S.FRAMES[tf]
    p = os.path.join(cache, q + ("" if tf == "1h" else "." + tf) + ".json")
    if os.path.exists(p):
        with open(p) as f:
            return [tuple(r) for r in json.load(f)]
    out, st = [], START
    while True:
        for k in range(4):
            try:
                got = Z.parse_klines(C._json(f"{C.BNS}/klines?symbol={q}&interval={tf}&limit=1000&startTime={st * 1000}"),
                                     step, now)
                break
            except OSError:
                if k == 3:
                    raise
                time.sleep(2 + 3 * k)
        out += got
        if len(got) < 1000:
            break
        st = got[-1][0] + step
    with open(p, "w") as f:
        json.dump(out, f)
    return out


# ---------- statistics -------------------------------------------------------------------------------------------------

def _prefix(xs):
    out, s = [0.0], 0.0
    for x in xs:
        s += x
        out.append(s)
    return out


def quantiles(xs, alpha):
    xs = sorted(xs)
    return tuple(xs[min(len(xs) - 1, max(0, round(q * (len(xs) - 1))))] for q in (alpha / 2, 1 - alpha / 2))


def diff_ci(ev, y, a, b, block, alpha, rng, nb=NB):
    """(estimate, low, high) of mean(y at ev) - mean(y over [a, b)), by a moving-block bootstrap of the time line."""
    cnt = [0] * (b - a)
    for i in ev:
        cnt[i - a] += 1
    yy = y[a:b]
    cols = [_prefix(c) for c in ((n if v is not None else 0 for n, v in zip(cnt, yy)),
                                 (n * v if v is not None else 0 for n, v in zip(cnt, yy)),
                                 (v is not None for v in yy), (v or 0.0 for v in yy))]
    size = min(block, (b - a) // 3)
    m, k = b - a - size + 1, -(-(b - a) // size)
    sums = [[c[i + size] - c[i] for i in range(m)] for c in cols]
    est = cols[1][-1] / cols[0][-1] - cols[3][-1] / cols[2][-1]
    d = []
    for _ in range(nb):
        st = rng.choices(range(m), k=k)
        n, s, nu, su = (sum(x[i] for i in st) for x in sums)
        if n > 0.5 and nu > 0.5:
            d.append(s / n - su / nu)
    return (est, *quantiles(d, alpha))


def separate(ev, h):
    """Cases at least h hours apart."""
    n, last = 0, None
    for i in ev:
        if last is None or i - last >= h:
            n, last = n + 1, i
    return n


def judge(ev, y, h, start, rng, nb=NB):
    """One sign: ev the hours it became known at, y the outcome at every hour, start its first possible hour."""
    ev = sorted(i for i in ev if start <= i < len(y) and y[i] is not None)
    base = [v for v in y[start:] if v is not None]
    o = {"n": len(ev), "v": "few"}
    if not ev or not base:
        return o
    got = [y[i] for i in ev]
    o.update(mean=round(sum(got) / len(got), 5), usual=round(sum(base) / len(base), 5),
             up=round(sum(v > 0 for v in got) / len(got), 4), upu=round(sum(v > 0 for v in base) / len(base), 4), first=ev[0])
    cut = ev[int(len(ev) * 0.6)]
    old, new = [i for i in ev if i + h <= cut], [i for i in ev if i >= cut]
    if len(ev) < MIN_N or len(old) < MIN_OLD or len(new) < MIN_NEW or separate(ev, h) < MIN_SEP:
        return o
    end, block = len(y) - h, max(14 * 24, 4 * h)
    a, b = diff_ci(old, y, start, cut - h + 1, block, 0.01, rng, nb), diff_ci(new, y, cut, end, block, 0.10, rng, nb)
    rose = [None if v is None else float(v > 0) for v in y]
    c, d = diff_ci(old, rose, start, cut - h + 1, block, 0.01, rng, nb), diff_ci(new, rose, cut, end, block, 0.10, rng, nb)
    chg, shr = _agree(a, b), _agree(c, d)
    o.update(v="yes" if chg and chg == shr else "part" if chg or shr else "no",
             **{k: [round(v, 4) for v in x] for k, x in (("old", a), ("new", b), ("up_old", c), ("up_new", d))})
    return o


def _agree(a, b):
    """1 / -1: both intervals lie above / below zero; 0 otherwise."""
    return 1 if a[1] > 0 and b[1] > 0 else -1 if a[2] < 0 and b[2] < 0 else 0


def rank_ci(xs, ys, alpha, rng, nb=NB, size=14):
    """(rank correlation, low, high), a moving-block bootstrap over the days."""
    x, y = K.ranks(xs), K.ranks(ys)
    n = len(x)
    cols = [_prefix(c) for c in (x, y, (a * a for a in x), (b * b for b in y), (a * b for a, b in zip(x, y)))]
    sums = [[c[i + size] - c[i] for i in range(n - size + 1)] for c in cols]
    k, out = -(-n // size), []
    for _ in range(nb):
        st = rng.choices(range(n - size + 1), k=k)
        sx, sy, xx, yy, xy = (sum(c[i] for i in st) for c in sums)
        m = k * size
        vx, vy = xx - sx * sx / m, yy - sy * sy / m
        if vx > 0 and vy > 0:
            out.append((xy - sx * sy / m) / (vx * vy) ** 0.5)
    return (K.pearson(x, y), *quantiles(out, alpha))


def judge_flow(pairs, rng, nb=NB):
    pairs = [p for p in pairs if None not in p]
    if len(pairs) < 100:
        return {"n": len(pairs), "v": "few"}
    cut = int(len(pairs) * 0.6)
    a, b = rank_ci(*zip(*pairs[:cut]), 0.01, rng, nb), rank_ci(*zip(*pairs[cut:]), 0.10, rng, nb)
    return {"n": len(pairs), "v": "yes" if _agree(a, b) else "no", "rho": round(K.spearman(*zip(*pairs)), 3),
            "old": [round(v, 3) for v in a], "new": [round(v, 3) for v in b]}


# ---------- the measurement --------------------------------------------------------------------------------------------

def outcome(grids, n, h):
    """The basket's change over the next h hours, for every hour (None: fewer than MIN_COINS coins, or not finished)."""
    return [Z.basket_change(grids, i, i + h, WAIT, STALE, MIN_COINS) if i + h < n else None for i in range(n)]


def _window(by, i, size):
    """The candles that closed within the last `size` hours before hour i, None when a tenth is missing."""
    out = [by[t] for t in range(i - size, i) if t in by]
    return out if len(out) >= 0.9 * size else None


def measure(raw, names, memes, nb=NB, log=print):
    """raw: {name: 1 h candles}; names: the coins whose signs are judged; memes: the basket."""
    rng = random.Random(SEED)
    t0 = min(r[0][0] for r in raw.values())
    n = (max(r[-1][0] for r in raw.values()) - t0) // H + 2
    grids = {s: Z.on_grid(r, t0, n) for s, r in raw.items()}
    basket = [grids[s] for s in memes]
    y = {h // H: outcome(basket, n, h // H) for h in S.AHEAD.values()}
    start = next(i for i, v in enumerate(y[24]) if v is not None)

    def day(i):
        return time.strftime("%Y-%m-%d", time.gmtime(t0 + i * H))
    ev, cells = {}, {}
    for s in names:
        for f, step in S.FRAMES.items():
            rows = raw[s] if f == "1h" else Z.aggregate(raw[s], step // H)
            for k, t, _p in Z.signals(rows, step):
                ev.setdefault((s, f, k), []).append((t - t0) // H)
    own = [s for s in names if s in memes]
    groups = [(s, [s]) for s in names] + ([(f"{len(own)} memes", own)] if len(own) > 1 else [])
    for name, src in groups:
        for f in S.FRAMES:
            h = S.AHEAD[f] // H
            for k in Z.KINDS:
                o = judge([i for s in src for i in ev.get((s, f, k), [])], y[h], h,
                          max(start, min(grids[s][1] for s in src)), rng, nb)
                if "first" in o:
                    o["from"] = day(o.pop("first"))
                cells[f"{name}|{f}|{k}"] = o
                log(name, f, k, o)
    flow, days = {}, range(-(-start // 24) * 24, n - 24, 24)
    if t0 % D:
        raise ValueError("the candles must start at midnight UTC")
    net = {}
    for s in dict.fromkeys([*names, *memes]):
        by = {(r[0] - t0) // H: r for r in raw[s]}
        first = grids[s][1] + WAIT
        net[s] = {i: Z.taker_net(w) for i in days if i >= first and (w := _window(by, i, 24))}
        if s in names:
            far = {}
            for i in days:
                w = _window(by, i, 168) if i >= first else None
                p = Z.profile(w) if w else None
                if p:
                    far[i] = w[-1][4] / Z.busiest(p) - 1
            flow[f"{s}|takers"] = judge_flow([(v, y[24][i]) for i, v in net[s].items()], rng, nb)
            flow[f"{s}|busiest"] = judge_flow([(v, y[24][i]) for i, v in far.items()], rng, nb)
    allm = []
    for i in days:
        xs = [net[s][i] for s in memes if net[s].get(i) is not None and i <= grids[s][2] + STALE]
        if xs:
            allm.append((sum(xs) / len(xs), y[24][i]))
    flow["memes|takers"] = judge_flow(allm, rng, nb)
    for k, o in flow.items():
        log(k, o)
    early, held = ([m for m in memes if grids[m][1] + WAIT <= i <= grids[m][2] + STALE] for i in (start, n - 1))
    return {"from": day(start), "to": day(n - 1), "source": "Binance spot, 1 h candles", "memes": len(memes),
            "held": [len(early), len(held)], "early": early, "tested": sum(o["v"] != "few" for o in cells.values()),
            "few": sum(o["v"] == "few" for o in cells.values()), "yes": sum(o["v"] == "yes" for o in cells.values()),
            "cells": cells, "flow": flow}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True, help="a folder for the candles (about 60 MB)")
    p.add_argument("--out", default=S.OUT)
    a = p.parse_args(argv)
    now = int(time.time())
    pairs = {**{m: m + "USDT" for m in MEMES}, **dict(S.coins())}
    with ThreadPoolExecutor(3) as ex:
        raw = dict(zip(pairs, ex.map(lambda q: load(q, a.cache, now), pairs.values())))
    res = measure({k: v for k, v in raw.items() if v}, [c for c, _p in S.coins()], [m for m in MEMES if raw[m]],
                  log=lambda *x: print(*x, flush=True))
    with open(a.out, "w") as f:
        f.write(json.dumps(res, ensure_ascii=False, separators=(",", ":")).replace('"cells":', '\n"cells":')
                .replace('"flow":', '\n"flow":').replace("},", "},\n") + "\n")


if __name__ == "__main__":
    main()
