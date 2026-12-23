"""What came after BTC's sudden moves in the past (23.12.2026., vlasnik: "daj mi vjerojatnost što bi moglo biti
sljedeće"): a MEASUREMENT of history for the card "Bitcoin in a minute" (makrosit/btcminuta.py), not a forecast.

    python3 -m makrosit.btcpovijest [--cache /dev/shm/btc1h.json]     # about 80 free requests, a minute; by hand

Definition (one place, the live report uses the same find_events):
  event     the first finished hour whose close is 5 % or more above (below) the open two hours earlier (3 h in all);
            the next event in the same direction can start 72 h later at the earliest. It counts from the END of that
            hour: nothing is measured from a price before the move was known.
  age       finished hours since the event's hour (AGES). At each age the only things used are the prices up to it.
  extreme   the highest (lowest) price from the start of the move to that age
  kept      (price - start) / (extreme - start); thirds: 0 low, 1 middle, 2 high
  up24/up7  the close 24 h / 168 h after that age is higher than the close at that age
  first     in the next 168 h, what was reached first: the extreme again, or the start again; "none" = neither,
            "both" = the same hour (the order is unknown, counted apart)
  usual     the same share up over EVERY hour of the history, so a rise is compared with an ordinary day
Source: Binance spot BTCUSDT 1 h candles from 2018 (data-api.binance.vision). The result is committed next to this file.
"""
import argparse
import datetime as dt
import json
import os
import statistics as st

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "btc_povijest.json")
HMS = 3600
W, STEP, GAP_H = 3, 0.05, 72
AGES = (0, 3, 6, 9, 12, 18, 24, 36)
DAY, WEEK = 24, 168
START = dt.datetime(2018, 1, 1, tzinfo=dt.timezone.utc)


def sudden(rows, i, sign):
    """Did the price go STEP or more in the W hours that end with row i?"""
    if i < W - 1:
        return False
    a, b = rows[i - W + 1], rows[i]
    return b[0] - a[0] == (W - 1) * HMS and sign * (b[4] / a[1] - 1) >= STEP


def find_events(rows, sign):
    """Indexes of the hours in which a move became known. rows: [(hour s, o, h, l, c, ...)] of FINISHED hours, oldest
    first; sign +1 rises, -1 falls. Row i is judged from rows i-2..i only."""
    out, last = [], None
    for i in range(W - 1, len(rows)):
        if sudden(rows, i, sign) and (last is None or rows[i][0] - last > GAP_H * HMS):
            out.append(i)
            last = rows[i][0]
    return out


def third(kept):
    return 0 if kept < 1 / 3 else 1 if kept < 2 / 3 else 2


def age_key(hours):
    """The measured age at or below this one (never a later one)."""
    return max((a for a in AGES if a <= hours), default=None)


def after(rows, i, sign, age):
    """One event seen `age` hours later, or None when the week after it is not finished."""
    j = i + age
    if j + WEEK >= len(rows):
        return None
    s = i - W + 1
    start, now = rows[s][1], rows[j][4]
    ext = max(r[2] for r in rows[s:j + 1]) if sign > 0 else min(r[3] for r in rows[s:j + 1])
    kept = (now - start) / (ext - start)
    first = None
    if kept > 0:
        first = "none"
        for r in rows[j + 1:j + WEEK + 1]:
            e = r[2] >= ext if sign > 0 else r[3] <= ext
            b = r[3] <= start if sign > 0 else r[2] >= start
            if e or b:
                first = "both" if e and b else "ext" if e else "start"
                break
    return {"up24": rows[j + DAY][4] > now, "up7": rows[j + WEEK][4] > now, "kept": kept, "first": first}


def measure(rows):
    n = len(rows)
    out = {"usual": {"up24": round(sum(rows[i + DAY][4] > rows[i][4] for i in range(n - DAY)) / (n - DAY), 4),
                     "up7": round(sum(rows[i + WEEK][4] > rows[i][4] for i in range(n - WEEK)) / (n - WEEK), 4),
                     "n": n}}
    for name, sign in (("up", 1), ("down", -1)):
        ev = find_events(rows, sign)
        ages = {}
        for age in AGES:
            xs = [x for x in (after(rows, i, sign, age) for i in ev) if x]
            th = []
            for k in range(3):
                g = [x for x in xs if x["first"] and third(x["kept"]) == k]
                th.append({"n": len(g), **{f: sum(x["first"] == f for x in g) for f in ("ext", "start", "none", "both")}})
            ages[str(age)] = {"n": len(xs), "up24": sum(x["up24"] for x in xs), "up7": sum(x["up7"] for x in xs),
                              "thirds": th}
        out[name] = {"events": len(ev), "ages": ages}
    rng = [max(r[2] for r in rows[i:i + 24]) / min(r[3] for r in rows[i:i + 24]) - 1 for i in range(0, n - 24, 24)]
    out["day_range"] = round(st.median(rng), 4)
    return out


def fetch(now_ms):
    from concurrent.futures import ThreadPoolExecutor

    from makrosit import collect as C

    def one(s):
        return C._json(f"{C.BNS}/klines?symbol=BTCUSDT&interval=1h&limit=1000&startTime={s}")
    d = {}
    with ThreadPoolExecutor(4) as ex:
        for page in ex.map(one, range(int(START.timestamp() * 1000), now_ms, 1000 * HMS * 1000)):
            for r in page:
                if int(r[0]) + HMS * 1000 <= now_ms:
                    d[int(r[0]) // 1000] = [float(x) for x in r[1:5]]
    return [(t, *v) for t, v in sorted(d.items())]


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--cache", help="read / write the candles here instead of downloading them again")
    a = p.parse_args(argv)
    if a.cache and os.path.exists(a.cache):
        with open(a.cache) as f:
            rows = [tuple(r) for r in json.load(f)]
    else:
        rows = fetch(int(dt.datetime.now(dt.timezone.utc).timestamp() * 1000))
        if a.cache:
            with open(a.cache, "w") as f:
                json.dump(rows, f)

    def day(t):
        return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")
    res = {"made": day(rows[-1][0]), "from": day(rows[0][0]), "source": "Binance spot BTCUSDT, 1 h candles",
           "definition": "close >= 5 % away from the open 2 h earlier (3 h), first in 72 h; counted from the end of "
                         "that hour; seen again after `age` finished hours; see makrosit/btcpovijest.py",
           **measure(rows)}
    with open(OUT, "w") as f:
        json.dump(res, f, indent=1)
        f.write("\n")
    print(json.dumps(res))


if __name__ == "__main__":
    main()
