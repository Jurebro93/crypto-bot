"""Per-pool deep reads (Analyst endpoints): what happens in the first seconds, minutes and hours of a graduation.

  early     minute candles of the first 6 h -> death minute, peak, low, volume            (1 call, any age)
  seconds   1-second candles of the first 15 min -> the snipe and the first dump          (1 call, young pools)
  snipers   pool trades of the first 30 min -> buyers, concentration, who sold fast       (pages, see below)
  holders   holder count at graduation, +1 h, +24 h, max in 7 days                        (1 call)

Old pools (deep history, jobs.deep_hist_step, 7.12.). What the API gives for a pool that graduated long ago:
  * OHLCV (/ohlcv/minute, /ohlcv/second) takes before_timestamp, so the first 6 h in minutes (and the first 15 min in
    seconds) of an old pool are one call each, as long as CoinGecko still keeps that resolution for the pool. When it
    does not, the answer is empty; the job then stops asking for pools that old (an age limit learned from a run of
    empty answers, see jobs.Guard).
  * /trades has NO time window: it returns trades newest first, paged with a cursor, within a trading_period of at
    most 30 days (1d / 7d / 30d; wallets.py uses the same). So the first 30 minutes of a pool are reachable only by
    paging back from now, and only while the pool is under ~30 days old. For a dead pool that is a page or two; for a
    busy one the page cap (max_pages) may stop before the window (complete=0, no buyers counted). Older pools get no
    sniper read at all: that data cannot be bought from this API.
  * /holders_chart takes days=7 | 30 | max; deep history asks for "max" and keeps whatever points cover graduation
    (the chart may start later than an old graduation: then at_grad stays empty).
  liq       liquidity add/remove events -> did someone pull the pool                       (1 call, at 7 days)
Each read is stored once; the job loop (longtail/jobs.py) decides what is due and pays from the budget.
"""
import time

from longtail import gecko as G
from longtail import paused

WSOL = "So11111111111111111111111111111111111111112"


def _p0(con, pool):
    r = con.execute("SELECT price0, created_ts FROM pools WHERE pool=?", (pool,)).fetchone()
    return (r["price0"], r["created_ts"]) if r else (None, None)


def early(con, gk, pool, dead_x=0.10):
    p0, created = _p0(con, pool)
    rows = G.ohlcv(gk, pool, "minute", 1, limit=361, before=created + 6 * 3600 + 60)
    rows = [r for r in rows if r[0] >= created - 60]
    if not rows:
        con.execute("INSERT OR REPLACE INTO early (pool, src, n_min) VALUES (?, 'minute', 0)", (pool,))
        return
    p0 = p0 or rows[0][1]
    death = next(((r[0] - created) / 60 for r in rows if r[4] <= dead_x * p0), None)
    hi = max(rows, key=lambda r: r[2])
    con.execute("INSERT OR REPLACE INTO early VALUES (?,?,?,?,?,?,?,?,?)",
                (pool, "minute", len(rows), death, hi[2] / p0, (hi[0] - created) / 60,
                 min(r[3] for r in rows) / p0, sum(r[5] for r in rows), rows[-1][4] / p0))


def seconds(con, gk, pool):
    p0, created = _p0(con, pool)
    rows = G.ohlcv(gk, pool, "second", 1, limit=900, before=created + 900)
    rows = [r for r in rows if r[0] >= created - 5]
    if not rows:
        con.execute("INSERT OR REPLACE INTO seconds (pool, n) VALUES (?, 0)", (pool,))
        return
    p0 = p0 or rows[0][1]
    hi = max(rows, key=lambda r: r[2])
    con.execute("INSERT OR REPLACE INTO seconds VALUES (?,?,?,?,?,?,?)",
                (pool, len(rows), hi[2] / p0, hi[0] - created, min(r[3] for r in rows) / p0, rows[-1][4] / p0,
                 sum(r[5] for r in rows)))


def trade_row(a, token):
    """CoinGecko trade attributes -> (tx, wallet, ts, side, usd, sol, tokens) for a SOL pair, else None."""
    ts = G._iso(a["block_timestamp"])
    usd = float(a.get("volume_in_usd") or 0)
    if a.get("kind") == "buy":
        side, sol_addr, sol_amt, tok_amt = "buy", a.get("from_token_address"), a.get("from_token_amount"), a.get("to_token_amount")
    else:
        side, sol_addr, sol_amt, tok_amt = "sell", a.get("to_token_address"), a.get("to_token_amount"), a.get("from_token_amount")
    sol = float(sol_amt or 0) if sol_addr == WSOL else None
    return a.get("tx_hash"), a.get("tx_from_address"), ts, side, usd, sol, float(tok_amt or 0)


def trades_period(created, now=None):
    """The shortest trading_period that reaches back to `created` (None: older than the API's 30 days)."""
    age_d = ((now or time.time()) - created) / 86400
    if age_d < 0.95:
        return "1d"
    if age_d < 6.9:
        return "7d"
    return "30d" if age_d < 29.5 else None


def snipers(con, gk, pool, window_s=1800, max_pages=15, period="1d", keep_trades=None):
    """The sniper summary of a pool (one row in snipers), from every trade of its first 30 minutes. 8.12.: the trades
    themselves are kept in early_trades only when that switch is on (keep_trades; default longtail/config.json):
    nothing reads them and they were almost all of the database's growth. The summary is the same either way."""
    if keep_trades is None:
        keep_trades = paused.on("early_trades")
    p0, created = _p0(con, pool)
    token = con.execute("SELECT token FROM pools WHERE pool=?", (pool,)).fetchone()["token"]
    rows, complete = G.trades(gk, f"/networks/solana/pools/{pool}/trades", until_ts=created, max_pages=max_pages,
                              period=period)
    tr = [trade_row(a, token) for a in rows if a.get("block_timestamp")]
    first = [t for t in tr if created <= t[2] <= created + window_s]
    if keep_trades:
        con.executemany("INSERT OR IGNORE INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                        [(pool, t[0], t[1], t[2], t[3], t[4], t[5], t[6]) for t in first])
    buys = [t for t in first if t[3] == "buy"]
    by_w = {}
    for t in buys:
        by_w[t[1]] = by_w.get(t[1], 0) + t[4]
    total = sum(by_w.values()) or 0
    top5 = sum(sorted(by_w.values(), reverse=True)[:5])
    early_buyers = {t[1] for t in buys if t[2] <= created + 300}
    sold = {t[1] for t in first if t[3] == "sell" and t[1] in early_buyers}
    con.execute("INSERT OR REPLACE INTO snipers VALUES (?,?,?,?,?,?,?)",
                (pool, len(first), len(by_w), sum(t[4] for t in buys if t[2] <= created + 300),
                 top5 / total if total else None, len(sold) / len(early_buyers) if early_buyers else None,
                 int(complete)))


def holders(con, gk, pool, any_age=False):
    """any_age (deep history): ask for the whole chart (days=max) instead of giving up on pools over 30 days."""
    r = con.execute("SELECT token, created_ts FROM pools WHERE pool=?", (pool,)).fetchone()
    age_d = (time.time() - r["created_ts"]) / 86400
    if age_d > 30 and not any_age:
        con.execute("INSERT OR REPLACE INTO holders (pool) VALUES (?)", (pool,))
        return
    days = "7" if age_d < 7 else ("30" if age_d < 30 else "max")
    pts = [(G._iso(t), n) for t, n in G.holders_chart(gk, r["token"], days=days) if t]
    c = r["created_ts"]

    def at(t):
        after = [n for ts, n in pts if ts >= t]
        return after[0] if after else None
    in7 = [n for ts, n in pts if c <= ts <= c + 7 * 86400]
    con.execute("INSERT OR REPLACE INTO holders VALUES (?,?,?,?,?)",
                (pool, at(c), at(c + 3600), at(c + 86400), max(in7) if in7 else None))


def liq(con, gk, pool):
    if not paused.on("liq"):   # 8.12.: nothing reads the table and nothing calls this; off unless switched on
        return
    created = _p0(con, pool)[1]
    ev = G.liquidity_events(gk, pool)
    rem = [e for e in ev if (e.get("kind") or e.get("event_type") or "").lower().startswith("remove")]
    add = [e for e in ev if (e.get("kind") or e.get("event_type") or "").lower().startswith("add")]
    first = min((G._iso(e["block_timestamp"]) for e in rem if e.get("block_timestamp")), default=None)
    usd = sum(float(e.get("volume_in_usd") or e.get("total_usd") or 0) for e in rem)
    con.execute("INSERT OR REPLACE INTO liq VALUES (?,?,?,?,?)",
                (pool, len(add), len(rem), (first - created) / 3600 if first else None, usd))


def trending_snap(con, gk, now=None):
    now = int(now or time.time())
    a, b = G.trending(gk)
    for kind, rows in (("trending_5m", a), ("trending_1h", b)):
        for i, p in enumerate(rows):
            s = G.snapshot(p)
            con.execute("INSERT OR IGNORE INTO trending VALUES (?,?,?,?,?,?,?)",
                        (now, kind, i + 1, s["pool"], s["token"], s["name"], s["fdv"]))
    con.commit()
