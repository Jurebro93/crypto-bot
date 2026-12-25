"""SMA crossovers and RSI divergence of a series of closes, oldest first, one step apart without holes (candles.py).

Every number is known at the close of its candle, so the row of an earlier candle never changes when later ones arrive:
  fast, slow       SMA 9 / SMA 21 - 1 and SMA 20 / SMA 50 - 1: above zero the short average is on top
  *_cross, *_age   the direction of the last crossover, 1 up, -1 down, and how many candles ago it was
  rsi              Wilder's RSI(14), once it has seen RSI_WARMUP closes (before that it still remembers its start)
  div, div_age     the last divergence between two neighbouring RSI turning points: 1 bullish (lower price, higher RSI),
                   -1 bearish. A turning point is known only SIDE candles later; the age counts from that moment
None = not enough candles, or no such event in the last EVENT_AGE candles (so the answer does not depend on how much
older history was loaded). Usual public settings, none was tuned.
"""
from collections import namedtuple

FAST, SLOW, RSI_N = (9, 21), (20, 50), 14
RSI_WARMUP = 50
SIDE = 5             # candles on each side of an RSI turning point
GAP = (5, 60)        # candles between the two turning points of a divergence
EVENT_AGE = 48       # candles; with candles.LOAD = 200 every event this young is found, turning points included
FLAT = 1e-9          # averages closer than this are equal, not crossed

Signals = namedtuple("Signals", "ts bars close fast fast_cross fast_age slow slow_cross slow_age rsi div div_age")


def available():
    try:
        import talipp  # noqa: F401
    except ImportError:
        return False
    return True


def _spread(closes, pair):
    from talipp.indicators import SMA
    short, long_ = (SMA(n, closes) for n in pair)
    return [None if a is None or b is None else a / b - 1 for a, b in zip(short, long_)]


def _rsi(closes):
    from talipp.indicators import RSI
    if min(closes) == max(closes):       # nothing moved: neither strong nor weak (talipp answers 100)
        return [None] * len(closes)
    return [None if i + 1 < RSI_WARMUP else x for i, x in enumerate(RSI(RSI_N, closes))]


def crosses(spread):
    """{candle: 1 / -1} where the short average changed sides."""
    out, side = {}, 0
    for i, x in enumerate(spread):
        now = 0 if x is None or abs(x) < FLAT else 1 if x > 0 else -1
        if now and side and now != side:
            out[i] = now
        side = now or side
    return out


def divergences(closes, rsi):
    """{candle at whose close it is known: 1 / -1}."""
    out = {}
    for sign in (1, -1):                 # 1: lows of the RSI, -1: highs
        last = None
        for i in range(SIDE, len(rsi) - SIDE):
            around = rsi[i - SIDE:i + SIDE + 1]
            if None in around or any(sign * x <= sign * rsi[i] for k, x in enumerate(around) if k != SIDE):
                continue
            if (last is not None and GAP[0] <= i - last <= GAP[1] and sign * rsi[i] > sign * rsi[last]
                    and sign * closes[i] < sign * closes[last]):
                out[i + SIDE] = sign
            last = i
    return out


def series(bars, step):
    """[Signals] for every candle of [(open time, close)]; ts is the moment the candle closed. [] without talipp."""
    if not bars or not available():
        return []
    closes = [c for _t, c in bars]
    fast, slow, rsi = _spread(closes, FAST), _spread(closes, SLOW), _rsi(closes)
    events = [crosses(fast), crosses(slow), divergences(closes, rsi)]
    last, out = [None, None, None], []
    for i, (t, close) in enumerate(bars):
        last = [i if i in e else j if j is not None and i - j <= EVENT_AGE else None for e, j in zip(events, last)]
        (fc, fa), (sc, sa), (dv, da) = ((None, None) if j is None else (e[j], i - j) for e, j in zip(events, last))
        out.append(Signals(t + step, i + 1, close, fast[i], fc, fa, slow[i], sc, sa, rsi[i], dv, da))
    return out


def features(signals=None, flow=None):
    """One flat dict for a score: ta_* of a Signals and of_* of an orderflow Metrics (either may be None). The names are
    always the same; what is not known is None, never 0."""
    from orderflow.metrics import Metrics
    out = {}
    for prefix, kind, row, skip in (("ta_", Signals, signals, ("ts", "close")), ("of_", Metrics, flow, ("ts",))):
        out.update({prefix + k: getattr(row, k, None) for k in kind._fields if k not in skip})
    return out
