"""Point-in-time building blocks for the macro signs and for offline training (25.12.2026.). Pure functions, standard
library only: no network, no database, no clock. The server (makrosit/signali.py), the measurement of the past
(makrosit/signalpovijest.py) and offline training import the SAME code, so a value means the same everywhere.

A candle is (open time s, open, high, low, close, volume in USDT, takers' buying in USDT), oldest first. Everything a
function returns is known at the CLOSE of the last candle it was given, never later:
  cross       the first close with the 50-candle average on the other side of the 200-candle one; needs 201 candles
  divergence  the RSI makes a higher low while the price makes a lower low ("bull"), or the reverse at the highs
              ("bear"), between two neighbouring RSI turning points; a turning point needs SIDE candles after it, so the
              sign is dated at the close of the last of them
Usual public settings; none was tuned.

ANALYSIS ONLY: nothing that trades reads this.
"""
import math

H = 3600
FAST, SLOW = 50, 200
RSI_N = 14
RUN = 250              # candles before an RSI turning point counts: until then the smoothing remembers its start
SIDE = 5               # candles on each side of a turning point
GAP = (5, 60)          # candles between the two turning points
TIE = 1e-9             # RSI values closer than this are equal: an unchanged close leaves the RSI as it was, up to rounding
KINDS = ("up", "down", "bull", "bear")
STEPS = 24             # price steps of the volume profile


# ---------- candles ----------------------------------------------------------------------------------------------------

def parse_klines(rows, step, now):
    """Binance klines -> candles that had CLOSED by `now`. A broken row is left out."""
    out = {}
    for r in rows or []:
        try:
            v = (int(r[0]) // 1000, *(float(r[i]) for i in (1, 2, 3, 4, 7, 10)))
        except (TypeError, ValueError, IndexError):
            continue
        if min(v[1:5]) > 0 and all(math.isfinite(x) for x in v[1:]) and v[0] + step <= now:
            out[v[0]] = v
    return [out[k] for k in sorted(out)]


def aggregate(rows, k):
    """1 h candles -> k-hour candles on UTC boundaries (equal to Binance's own); the unfinished last one is dropped."""
    out, cur, size = [], None, k * H
    for r in rows:
        b = r[0] // size * size
        if cur and cur[0] == b:
            cur[2], cur[3], cur[4] = max(cur[2], r[2]), min(cur[3], r[3]), r[4]
            cur[5] += r[5]
            cur[6] += r[6]
        else:
            cur = [b, *r[1:]]
            out.append(cur)
    if out and out[-1][0] + size > rows[-1][0] + H:
        out.pop()
    return [tuple(r) for r in out]


# ---------- trend and RSI ----------------------------------------------------------------------------------------------

def mean_side(closes, i):
    """1 / -1: the short average of closes[..i] above / below the long one; 0 equal, None with too few candles."""
    if i + 1 < SLOW:
        return None
    a, b = sum(closes[i + 1 - FAST:i + 1]) / FAST, sum(closes[i + 1 - SLOW:i + 1]) / SLOW
    return 0 if abs(a - b) <= 1e-12 * b else 1 if a > b else -1


def rsi(closes, n=RSI_N):
    """Wilder's RSI for every close, None before there are n changes."""
    out = [None] * len(closes)
    up = dn = 0.0
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        u, v = max(d, 0.0), max(-d, 0.0)
        if i <= n:
            up += u / n
            dn += v / n
        else:
            up, dn = (up * (n - 1) + u) / n, (dn * (n - 1) + v) / n
        if i >= n:
            out[i] = 100 - 100 / (1 + up / dn) if dn > 0 else 100.0 if up > 0 else 50.0
    return out


def crosses(rows):
    """[(kind, index)]: "up" / "down"."""
    c, out, last = [r[4] for r in rows], [], None
    for i in range(SLOW - 1, len(c)):
        s = mean_side(c, i)
        if s and last and s != last:
            out.append(("up" if s > 0 else "down", i))
        last = s or last
    return out


def divergences(rows, run=RUN):
    """[(kind, index of the candle at whose close it is known)]: "bull" / "bear"."""
    r, out = rsi([x[4] for x in rows]), []
    for kind, sg, col in (("bull", 1, 3), ("bear", -1, 2)):
        prev = None
        for i in range(max(run, RSI_N + SIDE), len(rows) - SIDE):
            x = sg * r[i]
            if any(sg * r[j] <= x + TIE for j in range(i - SIDE, i + SIDE + 1) if j != i):
                continue
            if (prev is not None and GAP[0] <= i - prev <= GAP[1] and x > sg * r[prev] + TIE
                    and sg * rows[i][col] < sg * rows[prev][col]):
                out.append((kind, i + SIDE))
            prev = i
    return out


def signals(rows, step, run=RUN):
    """[(kind, the moment it became known, the close then)] oldest first; step: the candle's length in seconds."""
    ev = crosses(rows) + divergences(rows, run)
    return sorted(((k, rows[i][0] + step, rows[i][4]) for k, i in ev), key=lambda x: (x[1], x[0]))


# ---------- volume -----------------------------------------------------------------------------------------------------

def taker_net(rows):
    """Who hit the market more: (takers' buying - takers' selling) / volume, None without volume."""
    q = sum(r[5] for r in rows)
    return 2 * sum(r[6] for r in rows) / q - 1 if q > 0 else None


def profile(rows, steps=STEPS):
    """Volume by price: {"lo", "hi", "v": [USD per step], "n": [takers' buying - selling per step]} from the lowest step
    up. A candle's volume is spread evenly over the steps between its low and high (an approximation: the candle does
    not say at which price each trade was)."""
    if not rows:
        return None
    lo, hi = min(r[3] for r in rows), max(r[2] for r in rows)
    if hi <= lo:
        return None
    w = (hi - lo) / steps
    v, n = [0.0] * steps, [0.0] * steps
    for r in rows:
        a, b = r[3], r[2]
        i, j = min(steps - 1, int((a - lo) / w)), min(steps - 1, int((b - lo) / w))
        for k in range(i, j + 1):
            s = 1.0 if i == j else max(0.0, min(b, lo + (k + 1) * w) - max(a, lo + k * w)) / (b - a)
            v[k] += r[5] * s
            n[k] += (2 * r[6] - r[5]) * s
    return {"lo": lo, "hi": hi, "v": v, "n": n}


def busiest(p):
    """The middle price of the step with the most volume."""
    i = max(range(len(p["v"])), key=lambda k: p["v"][k])
    return p["lo"] + (i + 0.5) * (p["hi"] - p["lo"]) / len(p["v"])


# ---------- the memecoin basket ----------------------------------------------------------------------------------------

def on_grid(rows, t0, n):
    """The price known at each hour t0 + i*H (the close of the candle that ended then, else the last one before):
    (prices with None before the first, index of the first, index of the last)."""
    at = {(r[0] + H - t0) // H: r[4] for r in rows}
    out, last = [], None
    for i in range(n):
        last = at.get(i, last)
        out.append(last)
    return out, min(at), max(at)


def basket_change(grids, i, j, wait=7 * 24, stale=3, least=3):
    """The mean simple change from hour i to hour j of the coins one could have held at hour i: listed at least `wait`
    hours and still trading. Bought once in equal parts and kept; a coin that stops trading keeps its last price. None
    with fewer than `least` coins."""
    x = [p[j] / p[i] - 1 for p, a, b in grids if a + wait <= i <= b + stale]
    return sum(x) / len(x) if len(x) >= least else None
