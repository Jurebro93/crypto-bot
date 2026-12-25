"""What memecoins did after a strong move of a large coin (25.12.2026., vlasnik): a MEASUREMENT of the past for the table of
the 30 largest coins (makrosit/top30.py), not a forecast; nothing that trades reads it.

    python3 -m makrosit.top30povijest --cache DIR --list FILE [--out FILE]     # by hand, every few months

  strong move  a finished day whose change is further from zero than CUT standard deviations of the 90 daily changes before
               it; rises and falls apart; known at that day's close
  outcome      the memecoin basket of makrosit/signalpovijest.py over the next 3 days; a memecoin's own row leaves it out
  verdict      signalpovijest.judge: "yes", "part", "few" or "no"; it also explains what "no" cannot see. A "yes" or "part"
               counts only as far as it comes out again with every one of AGAIN other random draws (`steady`)
Rule, horizon and coins (the first 45 of the list rule that day) were written down before the first run, and nothing
else was tried. `steady` was added after a review: the one hint of the first run (falls of XRP) came and went with the random
draw. What the first draw alone can see, so at most this much (a made-up rise of the basket added to as many other days, 60 tries, found = "yes" or
"part"): 3 points in 3 days in 46 of 60 tries with 115 cases, 27 with 82, 10 with 37; 5 points in 60, 57 and 32.
Large coins move together, so even a difference would not say that this coin caused it.
--list: a saved CoinGecko answer to makrosit/top30.CG. Source: Binance spot, daily candles (the coins), 1 h (the basket).
"""
import argparse
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor

from makrosit import signalpovijest as P
from makrosit import top30 as T
from makrosit import znacajke as Z

H, D = 3600, 86400
CUT, BACK, LEAST = 1.5, 90, 60
AHEAD = 72             # hours
POOL = 45
AGAIN = 19


def strong(rows):
    """[("up" / "down", the moment it became known)] of daily candles."""
    ch = [(b[0], b[4] / a[4] - 1) for a, b in zip(rows, rows[1:]) if b[0] - a[0] == D]
    out = []
    for i, (t, v) in enumerate(ch):
        w = [x for _t, x in ch[max(0, i - BACK):i]]
        if len(w) < LEAST:
            continue
        m = sum(w) / len(w)
        sd = (sum((x - m) ** 2 for x in w) / (len(w) - 1)) ** 0.5
        if sd > 0 and abs(v) > CUT * sd:
            out.append(("up" if v > 0 else "down", t + D))
    return out


def steady(o, ev, y, h, start, nb=P.NB):
    """The verdict that survives other random draws: the weakest of them."""
    for i in range(1, AGAIN + 1):
        if o["v"] not in ("yes", "part"):
            break
        v = P.judge(ev, y, h, start, random.Random(P.SEED + i), nb)["v"]
        o["v"] = min(o["v"], v, key=("no", "part", "yes").index)
    return o


def measure(days, memes, nb=P.NB, log=print):
    """days: {coin: daily candles}; memes: {coin: 1 h candles}."""
    rng = random.Random(P.SEED)
    t0 = min(r[0][0] for r in memes.values()) // D * D
    n = (max(r[-1][0] for r in memes.values()) - t0) // H + 2
    grids = {s: Z.on_grid(r, t0, n) for s, r in memes.items()}
    whole, cells = P.outcome(list(grids.values()), n, AHEAD), {}
    for s, rows in days.items():
        y = P.outcome([g for m, g in grids.items() if m != s], n, AHEAD) if s in grids else whole
        first = next(i for i, v in enumerate(y) if v is not None)
        ev = strong(rows)
        start = max(first, (rows[0][0] - t0) // H + LEAST * 24) if rows else first
        for k in ("up", "down"):
            at = [(t - t0) // H for kk, t in ev if kk == k]
            o = steady(P.judge(at, y, AHEAD, start, rng, nb), at, y, AHEAD, start, nb) if start < n else {"n": 0, "v": "few"}
            if "first" in o:
                o["from"] = time.strftime("%Y-%m-%d", time.gmtime(t0 + o.pop("first") * H))
            cells[f"{s}|{k}"] = o
            log(s, k, o)
    count = {v: sum(o["v"] == v for o in cells.values()) for v in ("yes", "part", "no", "few")}
    return {"to": time.strftime("%Y-%m-%d", time.gmtime(t0 + (n - 1) * H)), "source": "Binance spot", **count, "cells": cells}


def main(argv=None):
    from makrosit import collect as C
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--list", required=True)
    p.add_argument("--out", default=T.OUT)
    a = p.parse_args(argv)
    now = int(time.time())
    with open(a.list) as f:
        prices = {x["symbol"]: float(x["price"]) for x in C._json(f"{C.BNS}/ticker/price")}
        coins = [c["s"] for c in T.eligible(json.load(f), prices)[0][:POOL]]
    with ThreadPoolExecutor(3) as ex:
        days = dict(zip(coins, ex.map(lambda s: P.load(s + "USDT", a.cache, now, "1d"), coins)))
        memes = dict(zip(P.MEMES, ex.map(lambda s: P.load(s + "USDT", a.cache, now), P.MEMES)))
    res = measure(days, {k: v for k, v in memes.items() if v}, log=lambda *x: print(*x, flush=True))
    with open(a.out, "w") as f:
        f.write(json.dumps(res, ensure_ascii=False, separators=(",", ":")).replace('"cells":', '\n"cells":')
                .replace("},", "},\n") + "\n")


if __name__ == "__main__":
    main()
