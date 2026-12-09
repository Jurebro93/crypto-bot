"""The rug rule on the minute candles of a graduation's first 6 hours. Pure: no network, no database.

In plain words: in its first 6 hours the price fell 80 % or more within 5 minutes and never came back to half of the
level before the fall. Measured on time, not on the number of candles: a minute without a trade has no candle.

    rule(rows, created, p0)  -> {"crash": 0 | 1, "crash_min", "pre_x", "bottom_x", "after_x", "peak_x", "n_min"}
    sens(rows, created, p0)  -> "70/5:1,90/5:0,80/3:1,80/10:1"   (the same rule with a looser / stricter fall and window)

rows: minute candles (ts, o, h, l, c, v), oldest first. Only those inside [created - 60, created + horizon_s] count.
p0: the graduation price. It also stands as a close at `created`, so a fall in the very first minute is measured
against it. Without p0 the open of the first candle is used.
"""

DROP, WIN_S, RECOVER, HORIZON_S = 0.80, 300, 0.5, 21600
VARIANTS = ((0.70, 300), (0.90, 300), (0.80, 180), (0.80, 600))   # (fall, window in seconds) for sens()
_EPS = 1e-9   # 1 - 0.80 is not exactly 0.2 in binary: a low at exactly 20 % of the level before must count


def _window(rows, created, horizon_s):
    out = []
    for r in rows or ():
        try:
            ts = r[0]
            if created - 60 <= ts <= created + horizon_s:
                out.append((ts, float(r[1] or 0), float(r[2] or 0), float(r[3] or 0), float(r[4] or 0)))
        except (TypeError, ValueError, IndexError):
            continue
    out.sort(key=lambda r: r[0])
    return out


def rule(rows, created, p0, drop=DROP, win_s=WIN_S, recover=RECOVER, horizon_s=HORIZON_S):
    """The crash minute is the first candle whose low is at or under (1 - drop) of the highest close of the win_s
    seconds before it, and from which no close until the end of the window gets above `recover` of that level.

    crash_min: minutes from `created` to that candle. pre_x: the level before the fall / p0. bottom_x: the lowest low
    from the crash on / p0. after_x: the highest close from the crash on / the level before. peak_x: the highest high
    up to the crash (without a crash: of the whole window) / p0. n_min: candles in the window."""
    out = {"crash": 0, "crash_min": None, "pre_x": None, "bottom_x": None, "after_x": None, "peak_x": None, "n_min": 0}
    if created is None:
        return out
    w = _window(rows, created, horizon_s)
    out["n_min"] = len(w)
    if not w:
        return out
    p0 = p0 if p0 and p0 > 0 else w[0][1]
    if not p0 or p0 <= 0:
        return out
    n = len(w)
    best_after = [0.0] * (n + 1)      # the highest close from candle i to the end of the window
    low_after = [float("inf")] * (n + 1)
    for i in range(n - 1, -1, -1):
        best_after[i] = max(best_after[i + 1], w[i][4])
        low_after[i] = min(low_after[i + 1], w[i][3]) if w[i][3] > 0 else low_after[i + 1]
    start = 0                          # first candle inside [ts - win_s, ts)
    hit = None
    for i, (ts, _o, _h, low, _c) in enumerate(w):
        while start < i and w[start][0] < ts - win_s:
            start += 1
        pre = max((w[j][4] for j in range(start, i) if w[j][0] >= ts - win_s), default=0.0)
        if created >= ts - win_s:      # the graduation price stands as a close at `created`
            pre = max(pre, p0)
        if pre <= 0 or low <= 0:
            continue
        if low <= (1 - drop) * pre * (1 + _EPS) and best_after[i] <= recover * pre * (1 + _EPS):
            hit = (i, pre)
            break
    if hit is None:
        out["peak_x"] = max(r[2] for r in w) / p0
        return out
    i, pre = hit
    bottom = low_after[i]
    out.update(crash=1, crash_min=max(0.0, (w[i][0] - created) / 60), pre_x=pre / p0,
               bottom_x=(bottom / p0) if bottom != float("inf") else None, after_x=best_after[i] / pre,
               peak_x=max(r[2] for r in w[:i + 1]) / p0)
    return out


def sens(rows, created, p0):
    """"70/5:1,90/5:0,80/3:1,80/10:1": the rule's answer with each of VARIANTS (fall in %, window in minutes)."""
    return ",".join(f"{round(d * 100)}/{round(s / 60)}:{rule(rows, created, p0, drop=d, win_s=s)['crash']}"
                    for d, s in VARIANTS)


def row(rows, created, p0):
    """The values of one `crash` table row after (pool, read_ts, src): n_min, crash, crash_min, pre_x, bottom_x,
    after_x, peak_x, sens. Without candles: n_min 0 and the rest empty."""
    r = rule(rows, created, p0)
    if not r["n_min"]:
        return (0, None, None, None, None, None, None, None)
    rnd = lambda v, k=4: None if v is None else round(v, k)  # noqa: E731
    return (r["n_min"], r["crash"], rnd(r["crash_min"], 2), rnd(r["pre_x"]), rnd(r["bottom_x"]), rnd(r["after_x"]),
            rnd(r["peak_x"]), sens(rows, created, p0))
