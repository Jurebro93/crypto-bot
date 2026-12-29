"""Who starts more of the trading, buyers or sellers: Hyperliquid's public trade stream kept as ONE ROW AN HOUR AND COIN (28.12.2026.).

Every trade of the stream names the side that did not want to wait ("B" bought, "A" sold; the docs call it the aggressing side). A past
of this does not exist anywhere for free, so it begins with the first hour we listen. Kept per hour and coin: USD the buyers started,
USD the sellers started, how many fills each, how many accounts started them and the share of the largest one; per hour the seconds we
were connected. Single trades are never stored, and an account is only a number in memory until its hour is written.

Measured on 28.12. (ten minutes, 17 streams): 3.8 messages a second (35 in the busiest one), 3 kB/s, 0.06 % of one core, 23 MB. 548 accounts
started Bitcoin's trades, but only 4 to 16 those of most memecoins, often one of them 60 to 86 %: there "the buyers" would be one
account, so who() says nothing about such a coin.

  perpetuals   BTC, ETH, SOL and the memecoins that trade there: who pushes the price of the bets
  spot pairs   ordinary Bitcoin, Ether and Solana on the same exchange (@n): kept apart, never added up, not shown (1.5 % of Bitcoin's trading there)

One connection and one thread, the websocket client of makrosit/wsliq.py; `python3 run_makro.py tok` (run_sched, job
"makrosit_tok"; MAKRO_TOK=0 keeps it off).
ANALYSIS ONLY: nothing that trades reads this."""
import json
import socket
import sqlite3
import threading
import time

from makrosit import wsliq as W

H, D = 3600, 86400
URL = "wss://api.hyperliquid.xyz/ws"
PERPS = ("BTC", "ETH", "SOL", "PUMP", "DOGE", "kPEPE", "USELESS", "kBONK", "kSHIB", "TRUMP", "FARTCOIN", "WIF", "PENGU", "SPX")
SPOT = {"@142": "BTC/spot", "@151": "ETH/spot", "@156": "SOL/spot"}       # UBTC, UETH, USOL against USDC (spotMeta, 28.12.2026.)
PING_S = 25            # the server closes a connection it has sent nothing on for 60 s; its answer to a ping is a message
FLUSH_S = 60
MAX_USD = 5e8          # a single fill above this is a broken number
COV = 0.8              # share of the asked time that must have been heard before anything is said
MIN_USD = 3e6          # a day of trading below this is not "the buyers"
MAX_TOP = 0.5          # nor is an hour in which one account started more than this (weighted by the hours' trading)
LEAN = 0.03            # from 53 : 47 on one side clearly started more (of the rounded share, the one the page prints: the word and the number never disagree)
FIRST = 25 * H         # until then the first answer cannot be there yet; after that a missing one is a hole

SCHEMA = """
CREATE TABLE IF NOT EXISTS tok_h (hour INTEGER, coin TEXT, buy_usd REAL, sell_usd REAL, n_buy INTEGER, n_sell INTEGER, acc INTEGER, top REAL,
    PRIMARY KEY (hour, coin)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tok_cov (hour INTEGER PRIMARY KEY, secs REAL);
"""


# ---------- pure --------------------------------------------------------------------------------------------------------

def parse(msg, since_ms=0):
    """[(hour, coin, side "B" / "A", USD, account as a number)] of one message, [] for anything that is not trades. since_ms: older
    trades are the snapshot that comes with a new subscription and are left out, so a reconnect counts nothing twice."""
    d = json.loads(msg)
    if not isinstance(d, dict) or d.get("channel") != "trades":
        return []
    out = []
    for t in d.get("data") or []:
        try:
            ms, usd, side = int(t["time"]), float(t["px"]) * float(t["sz"]), t["side"]
            who = hash(t["users"][0 if side == "B" else 1])          # [buyer, seller]
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if ms >= since_ms and side in ("A", "B") and 0 < usd < MAX_USD:
            out.append((ms // 1000 // H * H, SPOT.get(t["coin"], t["coin"]), side, usd, who))
    return out


class Sums:
    """{(hour, coin): [buy USD, sell USD, buys, sells]} since the last write, the accounts of the hours still open and the connected
    seconds per hour. Thread-safe; take() empties the sums, back() returns what could not be written."""

    def __init__(self):
        self.lock, self.s, self.c, self.a = threading.Lock(), {}, {}, {}

    def add(self, rows):
        with self.lock:
            for hour, coin, side, usd, who in rows:
                x = self.s.setdefault((hour, coin), [0.0, 0.0, 0, 0])
                i = 0 if side == "B" else 1
                x[i] += usd
                x[i + 2] += 1
                y = self.a.setdefault((hour, coin), {})
                y[who] = y.get(who, 0.0) + usd

    def connected(self, t0, t1):
        with self.lock:
            while t0 < t1:
                h = int(t0) // H * H
                e = min(t1, h + H)
                self.c[h] = self.c.get(h, 0.0) + e - t0
                t0 = e

    def take(self):
        """({(hour, coin): (buy, sell, n buy, n sell, accounts so far, share of the largest)}, {hour: seconds}); accounts of hours closed for more than one go."""
        with self.lock:
            s, c, self.s, self.c = self.s, self.c, {}, {}
            out = {}
            for k, v in s.items():
                y = self.a.get(k) or {0: 1.0}
                out[k] = (*v, len(y), max(y.values()) / sum(y.values()))
            last = max((h for h, _c in self.a), default=0)
            self.a = {k: v for k, v in self.a.items() if k[0] >= last - H}       # the hour before too: a write that failed or a late trade still needs its accounts
            return out, c

    def back(self, s, c):
        with self.lock:
            for k, v in s.items():
                self.s[k] = [a + b for a, b in zip(v[:4], self.s.get(k, (0, 0, 0, 0)))]
            for k, v in c.items():
                self.c[k] = self.c.get(k, 0.0) + v


def flush(con, s, c):
    con.executemany("INSERT INTO tok_h VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(hour, coin) DO UPDATE SET buy_usd = buy_usd + excluded.buy_usd, "
                    "sell_usd = sell_usd + excluded.sell_usd, n_buy = n_buy + excluded.n_buy, n_sell = n_sell + excluded.n_sell, "
                    "acc = MAX(acc, excluded.acc), top = excluded.top", [(h, k, *v) for (h, k), v in s.items()])
    con.executemany("INSERT INTO tok_cov VALUES (?,?) ON CONFLICT(hour) DO UPDATE SET secs = MIN(3600, secs + excluded.secs)", list(c.items()))
    con.commit()


# ---------- the reader (the pages) ------------------------------------------------------------------------------------------

def who_between(con, coin, t0, t1):
    """Who started more of the trading in the hours t0..t1: {"buyers": their share of the USD, "usd", "side": 1 buyers / -1 sellers /
    0 about even}, None when too little was heard, too little was traded or one account made too much of it (the page then says so)."""
    if t1 <= t0:
        return None
    try:
        b, a, top = con.execute("SELECT SUM(buy_usd), SUM(sell_usd), SUM(top * (buy_usd + sell_usd)) FROM tok_h WHERE coin=? AND hour>=? AND hour<?",
                                (coin, t0, t1)).fetchone()
        secs = con.execute("SELECT SUM(secs) FROM tok_cov WHERE hour>=? AND hour<?", (t0, t1)).fetchone()[0] or 0
    except sqlite3.Error:          # no table before the first start of the listener
        return None
    usd = (b or 0) + (a or 0)
    if secs < COV * (t1 - t0) or usd < MIN_USD * (t1 - t0) / D or top > MAX_TOP * usd:
        return None
    x, p = b / usd, round(100 * b / usd)
    return {"buyers": x, "usd": usd, "side": 1 if p >= 50 + 100 * LEAN else -1 if p <= 50 - 100 * LEAN else 0}


def who(con, coin, now, hours=24):
    """who_between() of the last `hours` finished hours."""
    t1 = int(now) // H * H
    return who_between(con, coin, t1 - hours * H, t1)


def since(con):
    """The first hour we listened, None before it."""
    try:
        return con.execute("SELECT MIN(hour) FROM tok_cov").fetchone()[0]
    except sqlite3.Error:
        return None


def view(con, now):
    """What the page shows of the last 24 hours: {"since": the first hour, "now", "early": before the first answer, "coins": {coin: who()} by trading,
    "few": is a coin left out}, None before the first hour. The spot pairs are never in it."""
    t0 = since(con)
    if t0 is None:
        return None
    got = {c: who(con, c, now) for c in PERPS}
    coins = {c: x for c, x in sorted(got.items(), key=lambda q: -(q[1] or {"usd": 0})["usd"]) if x}
    return {"since": t0, "now": int(now), "early": now - t0 < FIRST, "coins": coins, "few": bool(coins) and len(coins) < len(PERPS)}


# ---------- the loop ------------------------------------------------------------------------------------------------------------

def listen(sums, stop, coins=None, connect=W.WS, log=print, clock=time.time, max_conns=None):
    """Connect, subscribe, add up; on any error a growing pause and again, until stop is set."""
    coins, bo, n = coins or (*PERPS, *SPOT), W.Backoff(), 0
    while not stop.is_set() and (max_conns is None or n < max_conns):
        n += 1
        ws, mark, t_open = None, None, clock()
        try:
            ws = connect(URL)
            t_open = mark = ping = clock()
            for c in coins:
                ws.send(json.dumps({"method": "subscribe", "subscription": {"type": "trades", "coin": c}}))
            while not stop.is_set():
                if clock() - ping >= PING_S:
                    ws.send('{"method":"ping"}')
                    ping = clock()
                try:
                    msg = ws.recv()
                except socket.timeout:          # 30 s of silence with Bitcoin in the list and a ping sent: the connection is dead
                    raise ConnectionError("nema podataka") from None
                now = clock()
                if now - mark >= 10:
                    sums.connected(mark, now)
                    mark = now
                sums.add(parse(msg, int(t_open * 1000)))
        except Exception as e:  # noqa: BLE001 - any failure: again after the pause
            if clock() - t_open >= W.STABLE_S:
                bo.reset()
            wait = bo.next()
            if log:
                log(f"hl tok: {type(e).__name__}: {str(e)[:80]}; ponovno za {wait:.0f} s")
            stop.wait(wait)
        finally:
            if mark is not None:
                sums.connected(mark, max(mark, min(clock(), mark + 10)))       # the last seconds before the end
            if ws is not None:
                ws.close()


def run(db=None, log=print, stop=None, flush_s=FLUSH_S):
    """The long-running job: one listening thread, the writes here once a minute."""
    from makrosit import collect as C
    stop, sums = stop or threading.Event(), Sums()
    con = sqlite3.connect(db or C.DB, timeout=30)
    con.executescript(SCHEMA)
    threading.Thread(target=listen, args=(sums, stop), kwargs={"log": log}, name="hl-tok", daemon=True).start()
    try:
        while True:
            ended = stop.wait(flush_s)
            s, c = sums.take()
            try:
                flush(con, s, c)
            except sqlite3.Error as e:
                con.rollback()
                sums.back(s, c)
                if log:
                    log(f"hl tok: baza {type(e).__name__}: {e}")
            if ended:
                return
    finally:
        con.close()


def main():
    print("makro tok: slušam trgovanje (tko pokreće: kupci ili prodavači), jedan red na sat i coin u makro_sit.db", flush=True)
    run(log=lambda s: print(s, flush=True))

