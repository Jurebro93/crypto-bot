"""Finished candles of Hyperliquid's public API (28.12.2026.), for the measurements of the past and for whoever else needs
candles: ONE reader, so the exchange's limit is kept in one place. Standard library only, no key.

    rows = Reader(folder).load("kPEPE", "1h", now)       # [(open time s, open, high, low, close, volume in USD)], oldest first

What the exchange gives (docs, "Candle snapshot", read 28.12.2026.): only the newest BACK candles of a frame, so 1 h reaches
208 days back, 4 h 833 days, 1 day to the start. A coin it no longer trades keeps its candles up to the last day. The prices are
those of its perpetual contracts; on ordinary days they stay within a fraction of a percent of the coin's own price.
A candle has no side of the trades, so nothing here can say who started them: rows have SIX fields, one less than the candles
of makrosit/znacajke.py, whose seventh is the takers' buying.

NOT ITS OWN: the exchange fills the time before a coin's first trade on it with prices from elsewhere (volume 0, 0 trades, but
not flat): BTC and ETH from Aug 2020 to 25 Feb 2023, DOGE to 2 Apr 2023, MEW to 22 Jul 2024 (seen 28.12.2026.). We do not know whose
they are, so `own` drops them. Later candles without a trade are flat (the last price) and stay.

Limit (docs, "Rate limits"): 1,200 weight a minute for one address; a candle request weighs 20 and 1 more for every 60 candles
it returns, so 104 for a full one. We take at most PER_MIN of it and never more than one request a second. An answer 429 means a
minute of rest, then the same request again, TRIES times in all (a collector that comes back by itself asks once: tries=1).

Cache: folder/<coin>.<frame>.json.gz, columns, written whole and swapped in. What is stored is never dropped: the exchange forgets
1 h candles after 208 days, the file does not. The folder is data, not code: it never goes into the repository.

On the server the source "hl_svijece" (makrosit/collect.py, nightly) keeps the series of the measurements in the folder hl_svijece
next to makro_sit.db, so their past grows instead of rolling away: a series is asked for again when its newest candle is OLD days
old, the oldest first, at most NIGHT requests a night (166 series: the first 14 nights fill the folder, then about 6 a night; about
11 MB, some 7 MB more a year). The measurements themselves are run by hand (makrosit/signalpovijest.py, top30povijest.py,
btcpovijest.py).

ANALYSIS ONLY: nothing that trades reads this.
"""
import gzip
import json
import math
import os
import time
import urllib.error
import urllib.request

URL = "https://api.hyperliquid.xyz/info"
UA = "market-data-reader/1.0"
FRAMES = {"1h": 3600, "4h": 4 * 3600, "1d": 86400}
BACK = 5000
SOURCE, IZ = "Hyperliquid, candles of its perpetual contracts, its own trades only", ["hyperliquid"]     # written into every result
PER_MIN, GAP, TRIES, REST = 600, 1.0, 4, 60
NIGHT, OLD = 12, 25 * 86400


def weight(n):
    """What a request that returns n candles costs of the exchange's 1,200 a minute."""
    return 20 + math.ceil(n / 60)


class Gate:
    """Waits until the next request fits: at least `gap` s after the last one and at most `per_min` of weight in any 60 s."""

    def __init__(self, per_min=None, gap=None, clock=time.monotonic, sleep=time.sleep):
        self.per_min, self.gap, self.clock, self.sleep, self.log = per_min, gap, clock, sleep, []

    def wait(self, w):
        per_min, gap = PER_MIN if self.per_min is None else self.per_min, GAP if self.gap is None else self.gap
        while True:
            t = self.clock()
            self.log = [x for x in self.log if t - x[0] < 60]
            due = self.log[-1][0] + gap - t if self.log else 0
            if self.log and sum(x[1] for x in self.log) + w > per_min:
                due = max(due, self.log[0][0] + 60 - t)
            if due <= 0:
                self.log.append((t, w))
                return
            self.sleep(due)

    def settle(self, w):
        """The answer came: what it really cost."""
        self.log[-1] = (self.log[-1][0], w)


ONE = Gate()             # every reader of a process waits at the same gate: the limit is per address, not per job


def _post(body, timeout=30):
    req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def parse(got, step, now):
    """The answer -> [(open time, open, high, low, close, volume in USD, trades)] that had CLOSED by `now`; a broken or doubled
    row is left out. The exchange gives the volume in coins; it is turned into dollars with the candle's middle price (high,
    low, close), close enough to weigh price steps against each other."""
    out = {}
    for r in got or []:
        try:
            t, n = int(r["t"]) // 1000, int(r["n"])
            o, h, l, c, v = (float(r[k]) for k in "ohlcv")
        except (KeyError, TypeError, ValueError):
            continue
        if t % step or t + step > now or not all(math.isfinite(x) for x in (o, h, l, c, v)):
            continue
        if min(o, l, c) <= 0 or h < max(o, c) or l > min(o, c) or v < 0:
            continue
        out[t] = (t, o, h, l, c, v * (h + l + c) / 3, n)
    return [out[k] for k in sorted(out)]


def own(rows):
    """From the first candle with a trade of this exchange on (see NOT ITS OWN)."""
    i = next((i for i, r in enumerate(rows) if r[6] > 0), len(rows))
    return rows[i:]


def name_of(coin, names):
    """The exchange's name of a coin, None when it has none: small prices are quoted for 1,000 coins (PEPE is kPEPE)."""
    return coin if coin in names else "k" + coin if "k" + coin in names else None


class Reader:
    """gate: ONE without another; net: a stand-in for the network (tests). asked: requests sent."""

    def __init__(self, folder, gate=None, net=_post, sleep=time.sleep, log=None, tries=TRIES):
        os.makedirs(folder, exist_ok=True)
        self.folder, self.gate, self.net, self.sleep, self.log = folder, gate or ONE, net, sleep, log
        self.tries, self.asked = tries, 0

    def ask(self, body, w):
        """One request that weighs at most w, patient with a busy exchange. An HTTP 4xx other than 429 is not repeated, nor the
        500 with the body "null" that means "no such coin"."""
        for k in range(1, self.tries + 1):
            self.gate.wait(w)
            self.asked += 1
            try:
                return self.net(body)
            except urllib.error.HTTPError as e:
                if k == self.tries or (400 <= e.code < 500 and e.code != 429) or (e.code == 500 and e.read(5) == b"null"):
                    raise
                self._rest(REST if e.code == 429 else 5 * k, f"HTTP {e.code}")
            except (OSError, ValueError) as e:
                if k == self.tries:
                    raise
                self._rest(5 * k, type(e).__name__)

    def _rest(self, s, why):
        if self.log:
            self.log(f"{why}: waiting {s} s")
        self.sleep(s)

    def path(self, coin, tf):
        if not coin.isalnum() or tf not in FRAMES:
            raise ValueError("not a coin's name or a frame")
        return os.path.join(self.folder, f"{coin}.{tf}.json.gz")

    def _stored(self, coin, tf):
        p = self.path(coin, tf)
        if not os.path.exists(p):
            return []
        with gzip.open(p, "rt", encoding="ascii") as f:
            return list(zip(*json.load(f)["k"]))

    def _store(self, coin, tf, rows):
        p = self.path(coin, tf)
        with gzip.open(p + ".part", "wt", encoding="ascii", compresslevel=9) as f:
            json.dump({"k": [list(c) for c in zip(*rows)]}, f, separators=(",", ":"))
        os.replace(p + ".part", p)

    def load(self, coin, tf, now, fresh=True):
        """Every finished candle known of one coin and frame: what is stored, with the newest ones added. fresh=False: no
        request. [] for a coin without a trade of its own in the window. Raises when the exchange does not answer; what is
        stored stays."""
        step, old = FRAMES[tf], self._stored(coin, tf)
        if fresh and not (old and old[-1][0] + 2 * step > now):
            since = old[-1][0] + step if old else int(now) - BACK * step      # the exchange itself cuts at BACK
            got = self.ask({"type": "candleSnapshot", "req": {"coin": coin, "interval": tf, "startTime": since * 1000,
                                                              "endTime": int(now) * 1000}},
                           weight(min(BACK, (int(now) - since) // step + 1)))
            if not isinstance(got, list):
                raise ValueError(f"{coin} {tf}: not a list of candles")
            self.gate.settle(weight(len(got)))
            new = parse(got, step, now)
            new = [r for r in new if r[0] > old[-1][0]] if old else own(new)
            if self.log:
                self.log(coin, tf, len(old), "+", len(new))
            if new:
                old = old + new
                self._store(coin, tf, old)
        return [tuple(r[:6]) for r in old]

    def coins(self):
        """{name: still traded} of every coin the exchange knows."""
        return {u["name"]: not u.get("isDelisted") for u in self.ask({"type": "meta"}, 20)["universe"]}

    def newest(self, coin, tf):
        """The end of the newest stored candle, 0 without one."""
        x = self._stored(coin, tf)
        return x[-1][0] + FRAMES[tf] if x else 0


# ---------- the nightly keeper -------------------------------------------------------------------------------------------

def series():
    """[(coin, frame)] the measurements read: the signs' coins, the memecoins and the large coins, every frame each needs."""
    from makrosit import btcpovijest as B
    from makrosit import signali as S
    from makrosit import signalpovijest as P
    from makrosit import top30
    from makrosit import top30povijest as Q
    big = [c for c in {k.partition("|")[0]: 1 for k in top30.history().get("cells") or {}}]
    out = [(c, f) for c in (*[n for n, _p in S.coins()], *P.MEMES) for f in FRAMES]
    out += [("BTC", f) for f in FRAMES] + [(c, "4h") for c in B.ALTS] + [(c, "1d") for c in big] + [(c, "1d") for c in Q.RENAMED.values()]
    return list(dict.fromkeys(out))


def folder_of(con):
    """The folder next to the database (without a file: next to the code, as everywhere here)."""
    p = con.execute("PRAGMA database_list").fetchone()[2]
    return os.path.join(os.path.dirname(p) if p else os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hl_svijece")


def src_hl_svijece(now, con, net=None):
    """One night: the series whose newest candle is the oldest, at most NIGHT requests. A coin the exchange no longer trades is read
    once and then left alone. Raises when nothing answered."""
    from makrosit import collect as C
    folder = folder_of(con)
    r = Reader(folder, net=net or (lambda body: C._json(C.HL, body=body)), tries=1)
    names = r.coins()
    todo = []
    for coin, tf in series():
        n = name_of(coin, names)
        last = r.newest(n, tf) if n else 0
        if n and now - last >= OLD and (names[n] or not last):
            todo.append((last, FRAMES[tf], n, tf))
    todo.sort()                                      # the oldest first, and of those the hours, which the exchange forgets first
    good, errs = 0, []
    for _last, _step, n, tf in todo[:NIGHT]:
        try:
            r.load(n, tf, now)
            good += 1
        except Exception as e:  # noqa: BLE001 - one series never stops the others; it is the oldest again tomorrow
            errs.append(f"{n} {tf} {C._err(e)}")
    if errs and not good:
        raise ValueError("; ".join(errs)[:100])
    size = sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder))
    return {"req": r.asked, "good": good, "left": max(0, len(todo) - NIGHT), "mb": round(size / 1e6, 1), **({"_errs": errs[:8]} if errs else {})}
