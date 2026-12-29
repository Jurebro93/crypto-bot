"""What the signs on the chart meant for memecoins before (25.12.2026., vlasnik; measured again on other prices 28.12.2026.): a
MEASUREMENT of the past for the card "What this means for memecoins" (makrosit/signali.py), not a forecast; nothing that trades
reads it.

    python3 -m makrosit.signalpovijest --cache DIR [--out FILE]      # by hand, at least twice a year; ~110 free requests, 20 min

  sign      makrosit/znacajke.py: crosses of the 50 and 200 candle averages and RSI divergences on 1 h, 4 h and 1 day, each
            dated at the close at which it became known; the same code as on the server
  outcome   from that moment on, how much an equal-weighted basket of the memecoins that existed THEN changed (listed at least
            7 days and still trading; a coin that stopped keeps its last price): 24 h after a 1 h sign, 3 days after a 4 h
            one, 7 days after a daily one. At least 3 coins
  usual     the mean of the same outcome over the whole period in which such a sign could appear
  verdict   a difference holds when the older 60 % of the cases show it (99 % interval) AND the newer part, which had no say
            in it, shows the same sign (90 %). Asked twice: of the average change and of the share of rises, which is what
            the page prints. "yes" when both hold, the same way; "part" when only one does; "few" under 30 cases, 15 older,
            10 newer or 20 separate ones (cases closer than the outcome's length count as one); else "no": we found no
            reliable difference. A moving-block bootstrap of the time line (14 days, 28 for daily signs) keeps overlapping
            outcomes and crowded signs honest. A "yes" or "part" counts only as far as it comes out again with every one of
            AGAIN other random draws (`steady`)
  flow      one more question, one sample a day against the basket's next 24 h (rank correlation, the same two parts): how far
            the price is from the most traded price of 7 days, from 1 h candles ("BTC|busiest") and, for a longer past, from
            4 h ones ("BTC|busiest4")
Periods: the exchange keeps the newest 5,000 candles of a frame, so each frame has its own past ("frames"): 1 h about 208 days,
4 h 833 days, 1 day since the exchange's own trading began in 2023. Every outcome is read on the candles of its frame. The cache keeps
what the exchange forgets, so the 1 h past grows with every run.
Who started the trades is not in these candles, so that question is gone (28.12.2026.).
What it can see (measured 28.12.2026., 50 tries a row: the memecoins' days moved in time, a made-up rise added after every sign;
found = "yes" or "part"): after 1 h signs 2 points in a day in 19 to 47 tries and 3 points in 34 to 50; after 4 h signs 3 points in
3 days in 3 to 22, 5 points in 15 to 45, 8 points in 35 to 50. So "no" often misses even a clear difference and never means "no
effect". Without a made-up rise a "yes" or "part" came out in 4 of 100 runs of the whole table.
Survivors: the basket is the memecoins that got a perpetual contract there, also those it stopped trading (they count until their
last candle). Most memecoins never get one.
Source: makrosit/hlsvijece.py (one free public API, its own trades only).
"""
import argparse
import json
import random
import time

from makrosit import hlsvijece as L
from makrosit import korelacije as K
from makrosit import signali as S
from makrosit import znacajke as Z

H, D = 3600, 86400
MEMES = ("DOGE", "SHIB", "PEOPLE", "PEPE", "FLOKI", "MEME", "BONK", "WIF", "BOME", "TURBO", "NEIRO", "DOGS", "PNUT", "PENGU", "TRUMP",
         "TST", "POPCAT", "FARTCOIN", "MOODENG", "GOAT", "SPX", "MELANIA", "BRETT", "MEW", "MYRO", "CHILLGUY", "VINE", "JELLY",
         "HPOS", "SHIA", "NEIROETH", "YZY", "USELESS", "PURR")
MIN_COINS, WAIT, STALE = 3, 7 * D, 3 * H
MIN_N, MIN_OLD, MIN_NEW, MIN_SEP = 30, 15, 10, 20
NB, SEED, AGAIN = 2000, 20261225, 19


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
    """Cases at least h candles apart."""
    n, last = 0, None
    for i in ev:
        if last is None or i - last >= h:
            n, last = n + 1, i
    return n


def judge(ev, y, h, start, rng, nb=NB, block=None):
    """One sign: ev the candles it became known at, y the outcome at every candle, h its length in candles, start the first
    possible candle; block: candles drawn together (without it the candles are hours)."""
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
    end, block = len(y) - h, block or max(14 * 24, 4 * h)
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


def steady(o, ev, y, h, start, nb=NB, block=None):
    """The verdict that survives other random draws: the weakest of them."""
    for i in range(1, AGAIN + 1):
        if o["v"] not in ("yes", "part"):
            break
        v = judge(ev, y, h, start, random.Random(SEED + i), nb, block)["v"]
        o["v"] = min(o["v"], v, key=("no", "part", "yes").index)
    return o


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


# ---------- the basket on candles of any length ------------------------------------------------------------------------

class Basket:
    """The candles of one frame on one time line: index i is the moment t0 + i * step, a price is known at its close.
    raw: {coin: candles}; born: {coin: its first own daily candle}, so a coin that is older than the frame's window counts
    as listed from the first candle here, and a new one only after WAIT."""

    def __init__(self, raw, memes, step, born=None):
        self.step, self.raw = step, raw
        self.t0 = min(r[0][0] for r in raw.values()) // D * D
        self.n = (max(r[-1][0] for r in raw.values()) - self.t0) // step + 2
        self.wait, self.stale, self.grids = WAIT // step, STALE // step, {}
        for s in memes:
            p, a, b = self.on(raw[s])
            older = born is not None and born[s] + D <= raw[s][0][0]
            self.grids[s] = (p, a - self.wait if older else a, b)

    def on(self, rows):
        """znacajke.on_grid for candles of this length."""
        at = {(r[0] + self.step - self.t0) // self.step: r[4] for r in rows}
        out, last = [], None
        for i in range(self.n):
            last = at.get(i, last)
            out.append(last)
        return out, min(at), max(at)

    def outcome(self, ahead, without=None):
        """The basket's change over the next `ahead` seconds, for every candle (None: fewer than MIN_COINS coins, or not over)."""
        h, g = ahead // self.step, [x for s, x in self.grids.items() if s != without]
        return [Z.basket_change(g, i, i + h, self.wait, self.stale, MIN_COINS) if i + h < self.n else None for i in range(self.n)]

    def held(self, i):
        """The coins in the basket at candle i."""
        return [s for s, (_p, a, b) in self.grids.items() if a + self.wait <= i <= b + self.stale]

    def index(self, t):
        return (t - self.t0) // self.step

    def day(self, i):
        return time.strftime("%Y-%m-%d", time.gmtime(self.t0 + i * self.step))


def block_of(ahead, step):
    return max(14 * D, 4 * ahead) // step


# ---------- the measurement --------------------------------------------------------------------------------------------

def signs(rows, step, b):
    """{kind: [candles of the basket's time line at which the sign became known]}."""
    out = {k: [] for k in Z.KINDS}
    for k, t, _p in Z.signals(rows, step):
        out[k].append(b.index(t))
    return out


def far(rows, b, i0):
    """{index of a midnight: how far the price is from the most traded price of the 7 days before it}."""
    size, per = 7 * D // b.step, D // b.step
    by, out = {b.index(r[0]): r for r in rows}, {}
    for i in range(-(-i0 // per) * per, b.n - per, per):
        w = [by[t] for t in range(i - size, i) if t in by]
        p = Z.profile([(*r, 0.0) for r in w]) if len(w) >= 0.9 * size else None       # no side of the trades: 0, never read
        if p:
            out[i] = w[-1][4] / Z.busiest(p) - 1
    return out


def measure(raw, names, memes, nb=NB, log=print):
    """raw: {frame: {coin: candles}}, all three frames; names: the coins whose signs are judged; memes: the basket."""
    rng = random.Random(SEED)
    born = {s: r[0][0] for s, r in raw["1d"].items() if r}
    own = [s for s in names if s in memes]
    groups = [(s, [s]) for s in names] + ([(f"{len(own)} memes", own)] if len(own) > 1 else [])
    baskets, cells, flow, frames = {}, {}, {}, {}
    for f, step in S.FRAMES.items():
        r = {s: x for s, x in raw[f].items() if x}
        b = baskets[f] = Basket(r, [s for s in memes if s in r], step, born)
        y = b.outcome(S.AHEAD[f])
        start = next(i for i, v in enumerate(y) if v is not None)
        frames[f] = {"from": b.day(start), "to": b.day(b.n - 1)}
        ev = {s: signs(r.get(s) or [], step, b) for s in names}
        block = block_of(S.AHEAD[f], step)
        for name, src in groups:
            src = [s for s in src if r.get(s)]
            for k in Z.KINDS:
                at = [i for s in src for i in ev[s][k]]
                first = max(start, min((b.index(r[s][0][0]) for s in src), default=0) + Z.SLOW)
                h = S.AHEAD[f] // step
                o = steady(judge(at, y, h, first, rng, nb, block), at, y, h, first, nb, block)
                if "first" in o:
                    o["from"] = b.day(o.pop("first"))
                cells[f"{name}|{f}|{k}"] = o
                log(name, f, k, o)
    for f, tag in (("1h", "busiest"), ("4h", "busiest4")):
        b = baskets[f]
        y = b.outcome(D)
        start = next(i for i, v in enumerate(y) if v is not None)
        for s in names:
            r = raw[f].get(s) or []
            x = far(r, b, max(start, b.index(r[0][0]) + b.wait)) if r else {}
            flow[f"{s}|{tag}"] = judge_flow([(v, y[i]) for i, v in x.items()], rng, nb)
            log(s, tag, flow[f"{s}|{tag}"])
    b = baskets["1d"]
    early, now = b.held(b.index(_ts(frames["1d"]["from"]))), b.held(b.n - 1)
    v = [o["v"] for o in cells.values()]
    return {"from": min(x["from"] for x in frames.values()), "to": max(x["to"] for x in frames.values()),
            "source": L.SOURCE, "_iz": L.IZ, "memes": len(b.grids),
            "held": [len(early), len(now)], "early": early, "tested": sum(x != "few" for x in v), "few": v.count("few"),
            "yes": v.count("yes"), "part": v.count("part"), "frames": frames,
            "group": {"name": groups[-1][0], "coins": own} if len(own) > 1 else None, "cells": cells, "flow": flow}


def _ts(day):
    import calendar
    return calendar.timegm(time.strptime(day, "%Y-%m-%d"))


def fetch(cache, now, coins, frames=tuple(S.FRAMES), fresh=True, log=None):
    """{frame: {coin: candles}} and the coins the exchange does not have. One request at a time (the reader's own pace)."""
    r = L.Reader(cache, log=log)
    names = r.coins()
    pair = {c: L.name_of(c, names) for c in coins}
    raw = {f: {c: r.load(p, f, now, fresh) for c, p in pair.items() if p} for f in frames}
    return raw, [c for c, p in pair.items() if not p]


def write(res, path):
    """One cell a line, so a change of the file can be read."""
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(res, ensure_ascii=False, separators=(",", ":")).replace('"cells":', '\n"cells":')
                .replace('"flow":', '\n"flow":').replace("},", "},\n") + "\n")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True, help="the folder of the candles, kept between runs (about 20 MB)")
    p.add_argument("--out", default=S.OUT)
    a = p.parse_args(argv)
    names = [c for c, _p in S.coins()]
    raw, none = fetch(a.cache, int(time.time()), list(dict.fromkeys([*names, *MEMES])), log=lambda *x: print(*x, flush=True))
    lost = [c for c in names if c in none or not raw["1h"][c]]
    if lost:
        raise SystemExit(f"no candles for {', '.join(lost)}: nothing written")
    print("not on the exchange:", ", ".join(none) or "-", flush=True)
    write(measure(raw, names, [m for m in MEMES if raw["1d"].get(m)], log=lambda *x: print(*x, flush=True)), a.out)


if __name__ == "__main__":
    main()
