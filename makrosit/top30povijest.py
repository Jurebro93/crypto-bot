"""What memecoins did after a strong move of a large coin (25.12.2026., vlasnik; measured again on other prices 28.12.2026.): a
MEASUREMENT of the past for the table of the 30 largest coins (makrosit/top30.py), not a forecast; nothing that trades reads it.

    python3 -m makrosit.top30povijest --cache DIR --list FILE [--out FILE]     # by hand, at least twice a year; ~80 free requests, 15 min

  strong move  a finished day whose change is further from zero than CUT standard deviations of the 90 daily changes before
               it; rises and falls apart; known at that day's close
  outcome      the memecoin basket of makrosit/signalpovijest.py over the next 3 days; a memecoin's own row leaves it out
  verdict      signalpovijest.judge: "yes", "part", "few" or "no"; it also explains what "no" cannot see. A "yes" or "part"
               counts only as far as it comes out again with every one of AGAIN other random draws (`steady`)
  chance       how often chance alone gives as many hints (ui/makro_top30.hint) as were found: the memecoins' days are moved in time
               by one random number of days against the days of ALL coins, SHIFTS times, and everything is measured again. Large
               coins fall on the same days, so their rows are not separate looks, and the guard of ui/zakljucci, which counts them
               as such, lets too many hints through. The page shows one only when "chance" is at most 1 in 20
Rule, horizon and cut are the ones of 25.12.2026., written down before the first run; nothing else was tried. Large coins move
together, so even a difference would not say that this coin caused it. In 8 of 100 random runs at least one "yes" or "part" came up by
chance, in one of them in 61 rows at once (28.12.2026.): the rows are not separate looks. The page says next to a "part" that one
can come up by chance.
--list: a file with coins, or a saved CoinGecko answer to makrosit/top30.CG (then the first POOL of the list rule that the exchange
has). Source: makrosit/hlsvijece.py, daily candles since the exchange's own trading in that coin began (2023 at the earliest). The
exchange lists a renamed coin anew, so the days under its old name are put before the new ones (RENAMED). Only changes between
neighbouring days are used, so neither the days between nor the new unit do harm.
"""
import argparse
import json
import random
import time

from makrosit import hlsvijece as L
from makrosit import signalpovijest as P
from makrosit import top30 as T

H, D = 3600, 86400
CUT, BACK, LEAST = 1.5, 90, 60
AHEAD = 3              # days
POOL = 45
AGAIN = P.AGAIN
SHIFTS, NEAR = 100, 20         # random runs; a shift of fewer days than this would be the real days again
RENAMED = {"GRAM": "TON", "POL": "MATIC", "RENDER": "RNDR", "SKY": "MKR"}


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


def cases(days, b):
    """{(coin, "up" / "down"): (outcome of every day, first possible day, [days known])}. A memecoin's own row leaves it out."""
    whole, out = b.outcome(AHEAD * D), {}
    for s, rows in days.items():
        y = b.outcome(AHEAD * D, without=s) if s in b.grids else whole
        first = next(i for i, v in enumerate(y) if v is not None)
        start = max(first, b.index(rows[0][0]) + LEAST) if rows else b.n
        ev = strong(rows)
        for k in ("up", "down"):
            out[s, k] = (y, start, [b.index(t) for kk, t in ev if kk == k])
    return out


def moved(y, shift):
    """The outcomes moved `shift` days on, round and round inside the time they are known for."""
    i = [k for k, v in enumerate(y) if v is not None]
    a, n = i[0], i[-1] - i[0] + 1
    return y[:a] + [y[a + (k - shift) % n] for k in range(n)] + y[a + n:]


def judged(cs, b, rng, nb=P.NB, shift=0):
    """{"coin|up": cell}. shift: the outcomes moved so many days, for every coin the same; the coins' own days stay, so they
    still fall together."""
    block, cells, seen = P.block_of(AHEAD * D, D), {}, {}
    for (s, k), (y, start, at) in cs.items():
        if shift:
            y = seen.setdefault(id(y), moved(y, shift))
        cells[f"{s}|{k}"] = (P.steady(P.judge(at, y, AHEAD, start, rng, nb, block), at, y, AHEAD, start, nb, block) if start < b.n
                             else {"n": 0, "v": "few"})
    return cells


def hints(cells):
    """How many rows ui/makro_top30.hint would call a hint."""
    from ui import makro_top30 as U
    from ui import zakljucci as Z
    m = sum(1 for c in cells.values() if c.get("up_old") and c.get("up_new"))
    return sum(Z.level(U._part(c), m) == "naznaka" for c in cells.values())


def measure(days, memes, nb=P.NB, shifts=SHIFTS, log=print):
    """days: {coin: daily candles} of the large coins; memes: {coin: daily candles} of the basket."""
    b = P.Basket(memes, list(memes), D)
    cs = cases(days, b)
    cells = judged(cs, b, random.Random(P.SEED), nb)
    for k, o in cells.items():
        if "first" in o:
            o["from"] = b.day(o.pop("first"))
        log(k, o)
    k, rnd, as_many = hints(cells), random.Random(P.SEED), 0
    for i in range(shifts):
        n = hints(judged(cs, b, random.Random(P.SEED + i), nb, rnd.randrange(NEAR, b.n - 2 * NEAR)))
        as_many += n >= k
        log("random run", i + 1, "hints", n, "runs with as many as found:", as_many)
    count = {v: sum(o["v"] == v for o in cells.values()) for v in ("yes", "part", "no", "few")}
    y = b.outcome(AHEAD * D)
    return {"from": b.day(next(i for i, v in enumerate(y) if v is not None)), "to": b.day(b.n - 1),
            "source": L.SOURCE, "_iz": L.IZ, **count,
            "hints": k, "chance": round((as_many + 1) / (shifts + 1), 3), "cells": cells}


def with_old_name(rows, before):
    """The days under the old name, then those under the new one."""
    return [r for r in before if not rows or r[0] < rows[0][0]] + rows


def pool(path, names):
    """(the coins to measure, those the exchange does not have) from --list, by the exchange's names."""
    with open(path, encoding="utf-8") as f:
        txt = f.read()
    if txt.lstrip()[:1] in "[{":
        rows, seen = json.loads(txt), []
        for x in rows:
            s = str(x.get("symbol") or "").upper()
            if s and s not in seen and not T.COPY.search(f"{x.get('name')} {s}") and not T._still(x):
                seen.append(s)
        good = [s for s in seen if L.name_of(s, names)][:POOL]
        return good, [s for s in seen[:seen.index(good[-1])] if s not in good] if good else seen
    coins = list(dict.fromkeys(txt.split()))
    return [s for s in coins if L.name_of(s, names)], [s for s in coins if not L.name_of(s, names)]


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--list", required=True)
    p.add_argument("--out", default=T.OUT)
    a = p.parse_args(argv)
    now, r = int(time.time()), L.Reader(a.cache, log=lambda *x: print(*x, flush=True))
    names = r.coins()
    coins, none = pool(a.list, names)
    if "BTC" not in coins:
        raise SystemExit("no Bitcoin in the list: nothing written")
    print("not on the exchange:", ", ".join(none) or "-", flush=True)
    days = {s: r.load(L.name_of(s, names), "1d", now) for s in coins}
    days = {s: with_old_name(x, r.load(RENAMED[s], "1d", now)) if s in RENAMED else x for s, x in days.items()}
    memes = {s: r.load(L.name_of(s, names), "1d", now) for s in P.MEMES if L.name_of(s, names)}
    P.write(measure(days, {k: v for k, v in memes.items() if v}, log=lambda *x: print(*x, flush=True)), a.out)


if __name__ == "__main__":
    main()
