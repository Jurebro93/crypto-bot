"""Did the SOL CVD regimes (makrosit/cvd.py) say anything about what came next? A MEASUREMENT of the past, run by hand:

    python3 -m makrosit.cvdpovijest --cache DIR        # about 900 free requests, 40 MB, no keys; prints JSON

  regime    cvd.states over Binance's history since September 2020: the same code as on the server
  outcome   from ONE HOUR after the regime's last candle closed (the collector reads it that late): the change of SOL and of an
            equal-weighted basket of the memecoins that were listed at least 7 days then
  diff      the mean outcome in the regime minus the usual one of the same period, in percentage points; "like" compares only
            with hours after a similar SOL move of the last 24 h (five groups), so it is what CVD adds to the price
  ci        99 % interval of a bootstrap over whole 14-day blocks: neighbouring hours share their outcome
  holds     the older 60 % of the time shows a difference (99 %) and the newer 40 % the same sign (90 %)
The memecoins are the ones Binance listed, so coins that died early are missing. Small pump.fun tokens have no such history.
"""
import argparse
import json
import random
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from makrosit import btcvrste as V
from makrosit import cvd

H, D = 3600, 86400
START = 1600128000
MEMES = ("DOGE", "SHIB", "PEPE", "FLOKI", "BONK", "WIF", "BOME", "PNUT", "PENGU", "TRUMP", "PEOPLE", "MEME", "TURBO", "NEIRO")
HORIZONS, BLOCK, NB, SEED = (4, 24, 72), 14 * D, 2000, 20261225


def load(cache, now):
    """(spot, perp) as [(hour, volume, net)] and {coin: {hour: close}}."""
    def perp(kind_day):
        raw = V._raw(f"{V.ARCH}/{kind_day[0]}/klines/SOLUSDT/1h/SOLUSDT-1h-{kind_day[1]}.zip")
        return [(V.secs(r[0]), float(r[7]), 2 * float(r[10]) - float(r[7]))
                for r in (V.unzip_rows(raw) if raw else ()) if r[0].isdigit()]

    def spot(start):
        url = f"https://data-api.binance.vision/api/v3/klines?symbol=SOLUSDT&interval=1h&limit=1000&startTime={start}000"
        return [r[:3] for r in cvd.parse_klines(json.loads(V._raw(url)), now)]

    months = V._months(2020, now)
    files = [("monthly", m) for m in months[:-1]] + [("daily", f"{months[-1]}-{d:02d}") for d in range(1, 32)]
    with ThreadPoolExecutor(6) as ex:
        p = V._cached(f"{cache}/perp_usd.json",
                      lambda: sorted({r[0]: r for x in ex.map(perp, files) for r in x}.values()))
        sp = V._cached(f"{cache}/spot_usd.json",
                       lambda: sorted({r[0]: r for x in ex.map(spot, range(START, now, 1000 * H)) for r in x}.values()))
        coins = {c: V._cached(f"{cache}/{c}.json", lambda c=c: V.fetch_spot(ex, c + "USDT", START, now))
                 for c in ("SOL",) + MEMES}
    return sp, p, {c: {r[0]: r[4] for r in rows} for c, rows in coins.items()}


def change(closes, a, b):
    """The change between the closes known at the moments a and b, None when one is missing."""
    x, y = closes.get(a - H), closes.get(b - H)
    return y / x - 1 if x and y else None


def basket(closes, first, a, b):
    r = [change(closes[c], a, b) for c in MEMES if a - first[c] >= 7 * D]
    r = [x for x in r if x is not None]
    return sum(r) / len(r) if r else None


def interval(rows, regime, q, rng):
    """(mean outcome in the regime - mean of all, interval) of [(ts, regime, outcome)], resampling whole blocks."""
    blocks = defaultdict(lambda: [0.0, 0, 0.0, 0])
    for ts, r, y in rows:
        b = blocks[ts // BLOCK]
        b[0] += y
        b[1] += 1
        if r == regime:
            b[2] += y
            b[3] += 1
    blocks = list(blocks.values())

    def diff(bs):
        s, n, sr, nr = (sum(x) for x in zip(*bs))
        return 100 * (sr / nr - s / n) if nr else None
    boot = sorted(x for x in (diff(rng.choices(blocks, k=len(blocks))) for _ in range(NB)) if x is not None)
    cut = int(len(boot) * (1 - q) / 2)
    return diff(blocks), boot[cut], boot[-1 - cut]


def measure(rows, regime, rng):
    split = rows[int(len(rows) * 0.6)][0]
    old, new = [r for r in rows if r[0] < split - 4 * D], [r for r in rows if r[0] >= split]
    m, lo, hi = interval(rows, regime, 0.99, rng)
    o, olo, ohi = interval(old, regime, 0.99, rng)
    n, nlo, nhi = interval(new, regime, 0.90, rng)
    return {"diff": round(m, 2), "ci": [round(lo, 2), round(hi, 2)], "older": round(o, 2), "newer": round(n, 2),
            "holds": (olo > 0 and nlo > 0) or (ohi < 0 and nhi < 0)}


def unlike(rows, past):
    """The outcomes minus the mean outcome after a similar SOL move of the 24 hours before."""
    edges = sorted(past.values())
    edges = [edges[len(edges) * k // 5] for k in range(1, 5)]
    group = {ts: sum(p > e for e in edges) for ts, p in past.items()}
    sums = defaultdict(lambda: [0.0, 0])
    for ts, _r, y in rows:
        sums[group[ts]][0] += y
        sums[group[ts]][1] += 1
    return [(ts, r, y - sums[group[ts]][0] / sums[group[ts]][1]) for ts, r, y in rows]


def report(spot, perp, closes, band=cvd.BAND):
    rng = random.Random(SEED)
    st = [(s.ts, cvd.classify(s.spot_z, s.perp_z, band)) for s in cvd.states(spot, perp) if s.regime]
    first = {c: min(closes[c]) for c in MEMES}
    past = {ts: x for ts, _r in st if (x := change(closes["SOL"], ts - D, ts)) is not None}
    runs = [r for k, (_t, r) in enumerate(st) if not k or st[k - 1][1] != r]
    out = {"hours": len(st), "from": time.strftime("%Y-%m-%d", time.gmtime(st[0][0])),
           "to": time.strftime("%Y-%m-%d", time.gmtime(st[-1][0])), "band": band, "regimes": {}, "usual": {}}
    for g in cvd.REGIMES:
        own = [ts for ts, r in st if r == g]
        same = [past[t] for t in own if t in past]
        out["regimes"][g] = {"share": round(len(own) / len(st), 3), "mean_hours": round(len(own) / max(1, runs.count(g)), 1),
                             "sol_same_24h": round(100 * sum(same) / len(same), 2)}
    for h in HORIZONS:
        for name, f in (("SOL", lambda a, b: change(closes["SOL"], a, b)),
                        ("memes", lambda a, b: basket(closes, first, a, b))):
            rows = [(ts, r, y) for ts, r in st if ts in past and (y := f(ts + H, ts + H + h * H)) is not None]
            out["usual"][f"{name} {h}h"] = round(100 * sum(r[2] for r in rows) / len(rows), 2)
            like = unlike(rows, past)
            for g in cvd.REGIMES:
                out["regimes"][g][f"{name} {h}h"] = {**measure(rows, g, rng), "like": measure(like, g, rng)}
    return out


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--band", type=float, default=cvd.BAND)
    a = p.parse_args(argv)
    print(json.dumps(report(*load(a.cache, int(time.time())), band=a.band), indent=1))


if __name__ == "__main__":
    main()
