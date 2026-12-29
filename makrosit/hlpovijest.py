"""What came after Bitcoin's sudden moves, counted on the exchange the card reads (28.12.2026.). A MEASUREMENT of the past for the card
"Bitcoin in a minute" (makrosit/btcminuta.py), not a forecast; nothing that trades reads it.

    python3 -m makrosit.hlpovijest [--cache DIR]          # by hand, 13 free requests, a minute; writes btc_hl.json

  event    the first finished 4 h candle whose close is STEP or more from the open two candles earlier (12 h in all); the next one in the
           same direction at least GAP_H later. It counts from the END of that candle
  up24/up7 the close 24 h / 7 days after it is higher than the close at its end; only events whose 7 days are over
  usual    the same share for every 4 hours of the same time
  with     in how many of these moves the big coins together (mean of COINS, at least MIN_COINS of them) went the same way in the same 12 h
Hyperliquid gives the last 5,000 candles of a length, so 4 h candles reach back 833 days. The kind of a move (did new bets come with it) has no
past: open bets are stored by us since 4.12.2026. (makrosit/oklade.py)."""
import argparse
import datetime as dt
import json
import os
import statistics as st
import time

from makrosit import btcminuta as B

H, D = 3600, 86400
CAN, N, STEP, GAP_H = 4 * H, 3, 0.03, 72
COINS = ("ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BCH", "TRX", "SUI")
MIN_COINS = 6
PAUSE_S = 3


def events(rows, sign):
    """Indexes of the candles in which a move became known."""
    out, last = [], None
    for i in range(N - 1, len(rows)):
        if rows[i][0] - rows[i - N + 1][0] == (N - 1) * CAN and (last is None or rows[i][0] - last >= GAP_H * H) \
                and sign * (rows[i][4] / rows[i - N + 1][1] - 1) >= STEP:
            out.append(i)
            last = rows[i][0]
    return out


def measure(btc, alts):
    d1, d7 = D // CAN, 7 * D // CAN
    n = len(btc) - d7
    out = {"usual": {"up24": round(sum(btc[i + d1][4] > btc[i][4] for i in range(n)) / n, 4),
                     "up7": round(sum(btc[i + d7][4] > btc[i][4] for i in range(n)) / n, 4), "n": n}}
    px = {c: {r[0]: r for r in rows} for c, rows in alts.items()}
    for name, sign in (("up", 1), ("down", -1)):
        ev = [i for i in events(btc, sign) if i < n]
        k = m = 0
        for i in ev:
            a, b = btc[i - N + 1][0], btc[i][0]
            x = [q[b][4] / q[a][1] - 1 for q in px.values() if a in q and b in q]
            if len(x) >= MIN_COINS:
                m += 1
                k += st.fmean(x) * sign > 0
        out[name] = {"n": len(ev), "up24": sum(btc[i + d1][4] > btc[i][4] for i in ev), "up7": sum(btc[i + d7][4] > btc[i][4] for i in ev), "with": [k, m]}
    return out


def fetch(coin, now):
    from makrosit import collect as C
    rows = B.parse_candles(C._json(C.HL, body={"type": "candleSnapshot", "req": {"coin": coin, "interval": "4h", "startTime": 0, "endTime": now * 1000}}))
    return [r for r in rows if r[0] + CAN <= now]


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--cache", help="read / write the candles here instead of downloading them again")
    a = p.parse_args(argv)
    now, got = int(time.time()), {}
    for c in ("BTC", *COINS):
        f = os.path.join(a.cache, f"{c}_4h.json") if a.cache else None
        if f and os.path.exists(f):
            with open(f) as fh:
                got[c] = [tuple(r[:6]) for r in json.load(fh) if r[0] + CAN <= now]
            continue
        got[c] = fetch(c, now)
        if f:
            with open(f, "w") as fh:
                json.dump(got[c], fh)
        time.sleep(PAUSE_S)
    btc = got.pop("BTC")

    def day(t):
        return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")
    res = {"made": day(btc[-1][0]), "from": day(btc[0][0]), "source": "Hyperliquid, 4 h candles of the perpetuals", "coins": len(got),
           "definition": "close 3 % or more from the open two 4 h candles earlier (12 h), first in 72 h; counted from the end of that candle; see makrosit/hlpovijest.py",
           **measure(btc, got)}
    with open(B.OUT, "w") as f:
        json.dump(res, f, indent=1)
        f.write("\n")
    print(json.dumps(res))


if __name__ == "__main__":
    main()
