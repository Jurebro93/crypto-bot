"""What came after BTC's sudden moves in the past (23.12.2026., vlasnik: "daj mi vjerojatnost što bi moglo biti
sljedeće"; measured again on other prices 28.12.2026.): a MEASUREMENT of history, not a forecast.

NOT what the card "Bitcoin in a minute" shows: since 28.12.2026. that is makrosit/hlpovijest.py with its btc_hl.json, another definition of a move
(3 % in 12 hours). This one is kept to be run by hand, and for ALTS, the coins whose candles makrosit/hlsvijece.py keeps every night.

    python3 -m makrosit.btcpovijest --cache DIR [--out FILE] [--big FILE]     # by hand; ~20 free requests

Definition:
  event     the first finished candle whose close is 5 % or more above (below) the open `window_h` hours earlier; the next event
            in the same direction can start 72 h later at the earliest. It counts from the END of that candle: nothing is
            measured from a price before the move was known.
  window    WINDOWS, the narrowest one with at least LEAST finished cases in BOTH directions. The choice looks at the number of
            cases only, never at what followed (`choose`). Until 28.12.2026. it was 3 h.
  age       finished hours since the event's candle ("ages" in the file). At each age the only things used are the prices up to it.
  extreme   the highest (lowest) price from the start of the move to that age
  kept      (price - start) / (extreme - start); thirds: 0 low, 1 middle, 2 high
  up24/up7  the close 24 h / 168 h after that age is higher than the close at that age
  first     in the next 168 h, what was reached first: the extreme again, or the start again; "none" = neither,
            "both" = the same candle (the order is unknown, counted apart)
  usual     the same share up over EVERY candle of the history, so a rise is compared with an ordinary day
  big       btc_vrste.json, the same moves for the large coins ALTS: "with" = in how many of them their mean change from the start
            of the move to the end of the event's candle went Bitcoin's way; alt24 / alt7 = in how many it was higher 24 h / 7 days
            later. The file keeps the shape it had when moves were also counted by what carried them; these candles cannot tell that,
            so it holds "all" only and "differs" is null
Source: makrosit/hlsvijece.py. Neither the results nor the candles are in the repository, and no page reads them.
"""
import argparse
import datetime as dt
import json
import os
import statistics as st
import time

from makrosit import hlsvijece as L

HERE = os.path.dirname(os.path.abspath(__file__))
OUT, BIG = os.path.join(HERE, "btc_povijest.json"), os.path.join(HERE, "btc_vrste.json")
HMS = 3600
STEP, GAP_H, LEAST = 0.05, 72, 20
WINDOWS = ((3, 1), (4, 4), (8, 4), (12, 4), (24, 24))        # (hours of the window, hours of a candle)
FRAME = {1: "1h", 4: "4h", 24: "1d"}
AGES = (0, 3, 4, 6, 8, 9, 12, 16, 18, 24, 36)                 # those that are whole candles are measured
DAY, WEEK = 24, 168
ALTS = ("ETH", "BNB", "XRP", "ADA", "SOL", "DOGE", "LTC", "LINK", "AVAX", "DOT", "TRX", "BCH", "ETC", "XLM", "POL", "MATIC")
MIN_ALTS = 5


# ---------- the definition ---------------------------------------------------------------------------------------------

def group(rows, step_h):
    """1 h candles [(t, o, h, l, c, ...)] -> finished candles of step_h hours on UTC boundaries; a candle with a missing hour
    is left out, so the live report never sees a move the history could not have seen."""
    if step_h == 1:
        return [tuple(r[:5]) for r in rows]
    out, size = {}, step_h * HMS
    for r in rows:
        out.setdefault(r[0] // size * size, []).append(r)
    return [(t, x[0][1], max(r[2] for r in x), min(r[3] for r in x), x[-1][4]) for t, x in sorted(out.items()) if len(x) == step_h]


def sudden(rows, i, sign, w, step_h):
    """Did the price go STEP or more in the w candles that end with row i?"""
    if i < w - 1:
        return False
    a, b = rows[i - w + 1], rows[i]
    return b[0] - a[0] == (w - 1) * step_h * HMS and sign * (b[4] / a[1] - 1) >= STEP


def find_events(rows, sign, w, step_h):
    """Indexes of the candles in which a move became known. rows: [(open time s, o, h, l, c, ...)] of FINISHED candles, oldest
    first; sign +1 rises, -1 falls. Row i is judged from rows i-w+1..i only."""
    out, last = [], None
    for i in range(w - 1, len(rows)):
        if sudden(rows, i, sign, w, step_h) and (last is None or rows[i][0] - last > GAP_H * HMS):
            out.append(i)
            last = rows[i][0]
    return out


def third(kept):
    return 0 if kept < 1 / 3 else 1 if kept < 2 / 3 else 2


def ages_of(step_h):
    return tuple(a for a in AGES if a % step_h == 0)


def age_key(hours, ages):
    """The measured age at or below this one (never a later one)."""
    return max((a for a in ages if a <= hours), default=None)


def after(rows, i, sign, age, w, step_h):
    """One event seen `age` hours later, or None when the week after it is not finished."""
    j, day, week = i + age // step_h, DAY // step_h, WEEK // step_h
    if j + week >= len(rows):
        return None
    s = i - w + 1
    start, now = rows[s][1], rows[j][4]
    ext = max(r[2] for r in rows[s:j + 1]) if sign > 0 else min(r[3] for r in rows[s:j + 1])
    kept = (now - start) / (ext - start)
    first = None
    if kept > 0:
        first = "none"
        for r in rows[j + 1:j + week + 1]:
            e = r[2] >= ext if sign > 0 else r[3] <= ext
            b = r[3] <= start if sign > 0 else r[2] >= start
            if e or b:
                first = "both" if e and b else "ext" if e else "start"
                break
    return {"up24": rows[j + day][4] > now, "up7": rows[j + week][4] > now, "kept": kept, "first": first}


# ---------- one move against this past (no report uses it since 28.12.2026.) --------------------------------------------------

def like(K, now, mv, price, h):
    """The measured past of moves like the one the card tells, by the file's own definition: ({"age", "n", "up24", "up7", "third",
    "first", "usual", "from"}, None), or (None, why): "small" no finished candle of the definition closed that far away (a smaller
    move, or one that came back within hours), "forming" the candle that would make it one is not over, "soon" another one was
    less than 72 h before, "none" nothing measured.
    K: 1 h candles [(t, o, h, l, c, ...)], the running hour included; mv: btcminuta.find_move ("s" start, "w" extreme); h: the file."""
    step_h, sign = h.get("step_h"), mv["sign"]
    if not step_h:
        return None, "none"
    w, step, t0, t1 = h["window_h"] // step_h, step_h * HMS, K[mv["s"]][0], K[mv["w"]][0] + HMS
    rows = group([r for r in K if r[0] + HMS <= now], step_h)
    hit = [i for i in range(len(rows)) if rows[i][0] + step > t0 and rows[i][0] < t1 and sudden(rows, i, sign, w, step_h)]
    if not hit:
        run = int(now) // step * step                             # the candle that is not over yet
        first = next((r[1] for r in K if r[0] == run - (w - 1) * step), None)
        return None, "forming" if run < t1 and first and sign * (price / first - 1) >= STEP else "small"
    ev = find_events(rows, sign, w, step_h)
    i = next((i for i in hit if i in ev), None)
    if i is None:
        return None, "soon"
    age = age_key((now - rows[i][0] - step) // HMS, ages_of(step_h))
    x = (h[("up" if sign > 0 else "down")]["ages"]).get(str(age))
    if not x:
        return None, "none"
    seen = [r for r in K if r[0] >= rows[i - w + 1][0]]           # start and extreme exactly as the history counts them
    base, ext = seen[0][1], max(r[2] for r in seen) if sign > 0 else min(r[3] for r in seen)
    kept = (price - base) / (ext - base)
    t = third(kept) if kept > 0 else None
    return {"age": age, "n": x["n"], "up24": x["up24"], "up7": x["up7"], "third": t,
            "first": x["thirds"][t] if t is not None else None, "usual": h["usual"], "from": h["from"][:4]}, None


# ---------- the measurement --------------------------------------------------------------------------------------------

def counts(rows, w, step_h):
    """(rises, falls) with a finished week after them: all `choose` may look at."""
    return tuple(sum(i + WEEK // step_h < len(rows) for i in find_events(rows, sign, w, step_h)) for sign in (1, -1))


def choose(frames):
    """(window_h, step_h, {"3 h": [rises, falls], ...}) by the number of cases alone. frames: {hours of a candle: rows}. The
    widest one when none has enough."""
    seen, got = {}, None
    for win, step_h in WINDOWS:
        n = counts(frames[step_h], win // step_h, step_h)
        seen[str(win)] = list(n)
        if got is None and min(n) >= LEAST:
            got = (win, step_h)
    return (*(got or WINDOWS[-1]), seen)


def big(rows, alts, w, step_h):
    """{"up" / "down": how the large coins went with Bitcoin in these moves, by name of btc_vrste.json}. alts: {coin: {open time:
    (open, close)}}. Only moves with a finished week, so "n" is the one of the card's other counts."""
    day, week, out = DAY * HMS, WEEK * HMS, {}

    def mean(a, b, col):
        x = [c[b][1] / c[a][col] - 1 for c in alts.values() if a in c and b in c]
        return sum(x) / len(x) if len(x) >= MIN_ALTS else None
    for name, sign in (("up", 1), ("down", -1)):
        xs = []
        for i in find_events(rows, sign, w, step_h):
            t0, t = rows[i - w + 1][0], rows[i][0]
            a = after(rows, i, sign, 0, w, step_h)
            m = [mean(t0, t, 0), mean(t, t + day, 1), mean(t, t + week, 1)] if a else [None]
            if None not in m:
                xs.append((a, m))
        out[name] = {"with": [sum(m[0] * sign > 0 for _a, m in xs), len(xs)], "differs": None, "wide": {},
                     "big": {"all": {"n": len(xs), "up24": sum(a["up24"] for a, _m in xs), "up7": sum(a["up7"] for a, _m in xs),
                                     "alt24": sum(m[1] > 0 for _a, m in xs), "alt7": sum(m[2] > 0 for _a, m in xs)}}}
    return out


def measure(rows, w, step_h):
    n, day, week = len(rows), DAY // step_h, WEEK // step_h
    out = {"usual": {"up24": round(sum(rows[i + day][4] > rows[i][4] for i in range(n - day)) / (n - day), 4),
                     "up7": round(sum(rows[i + week][4] > rows[i][4] for i in range(n - week)) / (n - week), 4), "n": n}}
    for name, sign in (("up", 1), ("down", -1)):
        ev, ages = find_events(rows, sign, w, step_h), {}
        for age in ages_of(step_h):
            xs = [x for x in (after(rows, i, sign, age, w, step_h) for i in ev) if x]
            th = []
            for k in range(3):
                g = [x for x in xs if x["first"] and third(x["kept"]) == k]
                th.append({"n": len(g), **{f: sum(x["first"] == f for x in g) for f in ("ext", "start", "none", "both")}})
            ages[str(age)] = {"n": len(xs), "up24": sum(x["up24"] for x in xs), "up7": sum(x["up7"] for x in xs),
                              "thirds": th}
        out[name] = {"events": len(ev), "ages": ages}
    per = DAY // step_h
    rng = [max(r[2] for r in rows[i:i + per]) / min(r[3] for r in rows[i:i + per]) - 1 for i in range(0, n - per, per)]
    out["day_range"] = round(st.median(rng), 4)
    return out


def _day(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")


def results(frames, coins):
    """(btc_povijest.json, btc_vrste.json). frames: {hours of a candle: BTC's candles}; coins: {hours of a candle: {coin: candles}}."""
    win, step_h, seen = choose(frames)
    rows, w = frames[step_h], win // step_h
    alts = {c: {r[0]: (r[1], r[4]) for r in x} for c, x in coins[step_h].items() if x}
    head = {"made": _day(rows[-1][0]), "from": _day(rows[0][0])}
    what = f"close >= 5 % away from the open {win} h before its end, first in 72 h; counted from the end of that {step_h} h candle"
    src = {"source": L.SOURCE, "_iz": L.IZ}
    return ({**head, **src, "definition": f"{what}; seen again after `age` finished hours; see makrosit/btcpovijest.py",
             "window_h": win, "step_h": step_h, "cases": seen, **measure(rows, w, step_h)},
            {**head, **src, "coins": len(alts), "definition": f"big / all = the moves of btc_povijest.json ({what}); up24 / up7: BTC "
             "higher that long after it, alt24 / alt7: the mean of the big coins; what carried a move is not measured", **big(rows, alts, w, step_h)})


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True, help="the folder of the candles, kept between runs")
    p.add_argument("--out", default=OUT)
    p.add_argument("--big", default=BIG)
    a = p.parse_args(argv)
    now, r = int(time.time()), L.Reader(a.cache, log=lambda *x: print(*x, flush=True))
    frames = {h: r.load("BTC", f, now) for h, f in FRAME.items()}
    if not all(frames.values()):
        raise SystemExit("no candles of Bitcoin: nothing written")
    step_h = choose(frames)[1]
    for path, res in zip((a.out, a.big), results(frames, {step_h: {c: r.load(c, FRAME[step_h], now) for c in ALTS}})):
        with open(path, "w") as f:
            json.dump(res, f, indent=1)
            f.write("\n")
        print(json.dumps(res))


if __name__ == "__main__":
    main()
