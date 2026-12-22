"""Per-pool deep reads (Analyst endpoints): what happens in the first seconds, minutes and hours of a graduation.

  early     minute candles of the first 6 h -> death minute, peak, low, volume            (1 call, any age)
            and, from the same candles, the rug flag (table crash, longtail/crash.py; no extra call)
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

from longtail import crash as crash_rule
from longtail import gecko as G
from longtail import paused

WSOL = "So11111111111111111111111111111111111111112"


def _p0(con, pool):
    r = con.execute("SELECT price0, created_ts FROM pools WHERE pool=?", (pool,)).fetchone()
    return (r["price0"], r["created_ts"]) if r else (None, None)


def early(con, gk, pool, dead_x=0.10, src="live", write_early=True, rows=None):
    """Minute candles of the first 6 h (1 call): the `early` row and, from the same candles, the rug flag in `crash`
    (longtail/crash.py; no call of its own). src: 'live' for the read that also fills `early`, 'reread' for
    crash_step. write_early=False (crash_step): only `crash` is written, the stored `early` row is not touched.
    rows: the candles when the caller has read them already (longtail/vlastiti.py; no call then).
    Returns the number of minute candles."""
    p0, created = _p0(con, pool)
    if rows is None:
        rows = G.ohlcv(gk, pool, "minute", 1, limit=361, before=created + 6 * 3600 + 60)
    rows = [r for r in rows if r[0] >= created - 60]
    _crash_row(con, pool, rows, created, p0, src)
    if not rows:
        if write_early:
            con.execute("INSERT OR REPLACE INTO early (pool, src, n_min) VALUES (?, 'minute', 0)", (pool,))
        return 0
    if not write_early:
        return len(rows)
    p0 = p0 or rows[0][1]
    death = next(((r[0] - created) / 60 for r in rows if r[4] <= dead_x * p0), None)
    hi = max(rows, key=lambda r: r[2])
    con.execute("INSERT OR REPLACE INTO early VALUES (?,?,?,?,?,?,?,?,?)",
                (pool, "minute", len(rows), death, hi[2] / p0, (hi[0] - created) / 60,
                 min(r[3] for r in rows) / p0, sum(r[5] for r in rows), rows[-1][4] / p0))
    return len(rows)


_CRASH_WARNED = set()


def _crash_row(con, pool, rows, created, p0, src):
    """The rug flag of one pool from its minute candles (n_min 0 when there are none). Never raises: the `early` read
    that pays for the candles must be stored whatever happens here (an older database, a broken candle)."""
    try:
        con.execute("INSERT OR REPLACE INTO crash (pool, read_ts, src, n_min, crash, crash_min, pre_x, bottom_x, "
                    "after_x, peak_x, sens) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (pool, int(time.time()), src, *crash_rule.row(rows, created, p0)))
        return True
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ not in _CRASH_WARNED:   # once per kind of error: the loop comes here for every pool
            _CRASH_WARNED.add(type(e).__name__)
            print(f"longtail crash row: {type(e).__name__}: {e}"[:200], flush=True)
        return False


GRAD = "p.fdv0 >= 20000 AND p.fdv0 <= 500000 AND p.launchpad IS NOT NULL AND p.launchpad != ''"
CRASH_TRIES = 3       # a pool whose re-read failed this many times gets a row without candles and is left alone
CRASH_WAIT_S = 3600   # a pool whose re-read failed waits this long; the pools after it are read meanwhile
_CRASH_ERR = {}       # pool -> [failed re-reads in this process, not before this time]


def crash_due(con, limit=40, now=None):
    """Graduations whose minute candles were read (an `early` row with candles) and that have no rug flag yet, newest
    first. A pool whose last re-read failed less than CRASH_WAIT_S ago is left out."""
    now = time.time() if now is None else now
    wait = {p for p, (_n, until) in _CRASH_ERR.items() if until > now}
    rows = con.execute(
        f"SELECT p.pool FROM pools p JOIN early e ON e.pool = p.pool WHERE e.n_min > 0 AND {GRAD} AND NOT EXISTS "
        "(SELECT 1 FROM crash c WHERE c.pool = p.pool) ORDER BY p.created_ts DESC LIMIT ?",
        (int(limit) + len(wait),)).fetchall()
    return [r[0] for r in rows if r[0] not in wait][:int(limit)]


def crash_pending(con):
    """How many graduations still wait for the re-read (for the backfill flag)."""
    return con.execute(
        f"SELECT COUNT(*) FROM pools p JOIN early e ON e.pool = p.pool WHERE e.n_min > 0 AND {GRAD} AND NOT EXISTS "
        "(SELECT 1 FROM crash c WHERE c.pool = p.pool)").fetchone()[0]


def crash_step(con, gk, max_calls=40, now=None):
    """The rug flag for graduations that only have the old `early` summary: the same minute call again (1 per pool),
    newest first. Writes only `crash`; the `early` row stays as it is. A pool CoinGecko no longer keeps minutes for
    gets a row with n_min 0 and is not asked again. Returns the calls used.
    A failed read raises (the loop logs it and comes back later); that pool then waits CRASH_WAIT_S while the others
    go on, and after CRASH_TRIES failures it gets the n_min 0 row, so no pool is retried forever."""
    now = time.time() if now is None else now
    start = gk.calls
    for pool in crash_due(con, limit=max(1, max_calls), now=now):
        if gk.calls - start >= max_calls:
            break
        try:
            early(con, gk, pool, src="reread", write_early=False)
        except Exception:  # noqa: BLE001
            n = _CRASH_ERR.get(pool, [0, 0])[0] + 1
            _CRASH_ERR[pool] = [n, now + CRASH_WAIT_S]
            if n >= CRASH_TRIES and _crash_row(con, pool, [], None, None, "reread"):
                _CRASH_ERR.pop(pool, None)
            con.commit()
            raise
        _CRASH_ERR.pop(pool, None)
        if not con.execute("SELECT 1 FROM crash WHERE pool=?", (pool,)).fetchone():
            # the candles were read but the flag could not be stored: note the pool as read without candles, and if
            # even that fails stop, so the same pool is never paid for again and again
            if not _crash_row(con, pool, [], None, None, "reread"):
                con.commit()
                raise RuntimeError("crash row cannot be written")
    con.commit()
    return gk.calls - start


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


EARLY_S = 300        # "early buyers" of sold_30m_share: the wallets that bought in the first 5 minutes
FIRST_N = 10         # 10.12. (Helius plan): first buyers kept per pool (the hackathon analysis reads 10)


def sniper_summary(first, created):
    """(n_trades, n_buyers, buy_usd_5m, top5_buy_share, sold_30m_share) of the trades of a pool's first 30 minutes.
    first: (tx, wallet, ts, side, usd, sol, tokens) inside [created, created + window]. 10.12. (Helius plan): the one
    definition of the sniper summary, used by snipers() below for CoinGecko's trades and by longtail/firstbuyers.py
    (early30) for Helius' trades, so both apply the same formula (each to its source's wallets: CoinGecko's signer,
    Helius' token-account owner; see the early30 note in longtail/store.py):
      top5_buy_share = the 5 wallets with the largest buy volume, their share of all buy volume in the window;
      sold_30m_share = of the wallets with a buy in the first EARLY_S seconds, the share that has a sell in the window.
    The volume is column 4 (CoinGecko: USD; Helius: the SOL that went into the pool); a share, so the unit cancels."""
    buys = [t for t in first if t[3] == "buy"]
    by_w = {}
    for t in buys:
        by_w[t[1]] = by_w.get(t[1], 0) + t[4]
    total = sum(by_w.values()) or 0
    top5 = sum(sorted(by_w.values(), reverse=True)[:5])
    early_buyers = {t[1] for t in buys if t[2] <= created + EARLY_S}
    sold = {t[1] for t in first if t[3] == "sell" and t[1] in early_buyers}
    return (len(first), len(by_w), sum(t[4] for t in buys if t[2] <= created + EARLY_S),
            top5 / total if total else None, len(sold) / len(early_buyers) if early_buyers else None)


def first_buys(trades, n=FIRST_N):
    """The first buy of each of the first n distinct buyers, in the order given (oldest first). trades: tuples
    (tx, wallet, ts, side, ...); rows without a wallet are skipped."""
    out, seen = [], set()
    for t in trades:
        if t[3] != "buy" or not t[1] or t[1] in seen:
            continue
        seen.add(t[1])
        out.append(t)
        if len(out) >= n:
            break
    return out


_FB_WARNED = set()


def _gecko_first_buyers(con, pool, first, pages, keep_trades):
    """10.12. (Helius plan, Faza 0): the first FIRST_N buyers of a read that reached back to the graduation go to
    early_trades (the first buy of each; all trades are there already when the early_trades switch is on) and the pool
    gets an fb_read row (src 'gecko'), so the hackathon analysis, the wallets page and the token check keep getting
    first buyers while the raw trades stay paused (8.12., disk). A pool whose first buyers Helius already read (status
    ok / empty) is left as it is. Never raises: the sniper summary of the same read is already stored."""
    try:
        r = con.execute("SELECT status FROM fb_read WHERE pool=?", (pool,)).fetchone()
        if r is not None and r[0] in ("ok", "empty"):
            return 0
        # CoinGecko's timestamps are whole seconds: same-second buys in the order the hackathon analysis sorts them
        # (ts, wallet)
        fb = first_buys(sorted((t for t in first if t[3] == "buy"), key=lambda t: (t[2], t[1] or "", t[0] or "")))
        if not keep_trades:
            con.executemany("INSERT OR IGNORE INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                            [(pool, t[0], t[1], t[2], t[3], t[4], t[5], t[6]) for t in fb])
        con.execute("INSERT OR REPLACE INTO fb_read VALUES (?,?,?,?,?,?,?)",
                    (pool, "gecko", "ok" if fb else "empty", len(fb), pages, 0, int(time.time())))
        return len(fb)
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ not in _FB_WARNED:   # once per kind of error: the loop comes here for every pool
            _FB_WARNED.add(type(e).__name__)
            print(f"longtail first buyers (gecko): {type(e).__name__}: {e}"[:200], flush=True)
        return 0


def snipers(con, gk, pool, window_s=1800, max_pages=15, period="1d", keep_trades=None):
    """The sniper summary of a pool (one row in snipers), from every trade of its first 30 minutes. 8.12.: the trades
    themselves are kept in early_trades only when that switch is on (keep_trades; default longtail/config.json):
    nothing reads them and they were almost all of the database's growth. The summary is the same either way.
    10.12. (Helius plan, Faza 0): with the switch off the first FIRST_N buyers of a complete read are still kept
    (_gecko_first_buyers), about 10 rows a pool."""
    if keep_trades is None:
        keep_trades = paused.on("early_trades")
    p0, created = _p0(con, pool)
    token = con.execute("SELECT token FROM pools WHERE pool=?", (pool,)).fetchone()["token"]
    calls0 = getattr(gk, "calls", 0) or 0
    rows, complete = G.trades(gk, f"/networks/solana/pools/{pool}/trades", until_ts=created, max_pages=max_pages,
                              period=period)
    pages = max(0, (getattr(gk, "calls", 0) or 0) - calls0)
    tr = [trade_row(a, token) for a in rows if a.get("block_timestamp")]
    first = [t for t in tr if created <= t[2] <= created + window_s]
    if keep_trades:
        con.executemany("INSERT OR IGNORE INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                        [(pool, t[0], t[1], t[2], t[3], t[4], t[5], t[6]) for t in first])
    con.execute("INSERT OR REPLACE INTO snipers VALUES (?,?,?,?,?,?,?)",
                (pool, *sniper_summary(first, created), int(complete)))
    if complete:   # an incomplete read did not see the first minutes: its buyers are not the first buyers
        _gecko_first_buyers(con, pool, first, pages, keep_trades)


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
