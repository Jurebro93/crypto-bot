"""CoinGecko hackathon data into MemeSonar's wallet tables (insajderi.db), always labelled.

Owner, 1.12.2026: "Svi podaci smiju ići u MemeSonar novčanike, ali moraju biti označeni da im je izvor hackathon
dataset." So:
  * i2_trades rows written here are the same shape as the Helius rows (one table for the analysis), and every row
    this module adds gets a label row in i2_src (sig, wallet, mint, src='cg_hackathon'). A trade Helius already had
    is not duplicated and not relabelled (same primary key, INSERT OR IGNORE).
  * i2_cg_pnl holds CoinGecko's per-wallet realized/unrealized PnL for a token (top_traders), src column included.
  * i2_fetch key 'cg:<eid>' / 'cgpnl:<token>' records what was read, so nothing is paid for twice.
"""
import time

from longtail import gecko as G
from longtail.deep import trade_row

SRC = "cg_hackathon"

SCHEMA = """
CREATE TABLE IF NOT EXISTS i2_src (sig TEXT, wallet TEXT, mint TEXT, src TEXT, PRIMARY KEY (sig, wallet, mint));
CREATE TABLE IF NOT EXISTS i2_cg_pnl (token TEXT, wallet TEXT, realized_usd REAL, unrealized_usd REAL, buy_usd REAL,
    sell_usd REAL, n_buy INTEGER, n_sell INTEGER, avg_buy REAL, avg_sell REAL, balance REAL, ts INTEGER, src TEXT,
    PRIMARY KEY (token, wallet));
CREATE INDEX IF NOT EXISTS i2_cg_pnl_wallet ON i2_cg_pnl (wallet);
"""


def ensure(icon):
    icon.executescript(SCHEMA)


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def pnl(icon, gk, token, now=None):
    """Top traders of one token with PnL -> i2_cg_pnl. Returns the number of wallets."""
    now = int(now or time.time())
    rows = G.top_traders(gk, token)
    icon.executemany("INSERT OR REPLACE INTO i2_cg_pnl VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        (token, t.get("address"), _f(t.get("realized_pnl_usd")), _f(t.get("unrealized_pnl_usd")),
         _f(t.get("total_buy_usd")), _f(t.get("total_sell_usd")), t.get("total_buy_count"), t.get("total_sell_count"),
         _f(t.get("average_buy_price_usd")), _f(t.get("average_sell_price_usd")), _f(t.get("token_balance")), now, SRC)
        for t in rows if t.get("address")])
    icon.execute("INSERT OR REPLACE INTO i2_fetch VALUES (?,?,?,?,?)", (f"cgpnl:{token}", now, 0, len(rows), 1))
    icon.commit()
    return len(rows)


def event_trades(icon, gk, eid, token, t0, pre_s=6 * 3600, max_pages=30, min_usd=20):
    """The trades of the token's main pool from now back to t0 - pre_s (>= min_usd) -> i2_trades + i2_src labels.
    Pages run newest first, so a recent jump is cheap and an old one may stop at max_pages (complete=0).
    (The token-wide trades endpoint with a USD filter times out on busy tokens (HTTP 408, 1.12.); the pool one answers
    in ~1.5 s.)"""
    pool = G.main_pool(gk, token)
    if not pool:
        icon.execute("INSERT OR REPLACE INTO i2_fetch VALUES (?,?,?,?,?)", (f"cg:{eid}", int(time.time()), 0, 0, 0))
        icon.commit()
        return 0, False
    age_d = (time.time() - (t0 - pre_s)) / 86400   # the shortest lookback that covers the window (30d times out more)
    period = "1d" if age_d < 1 else ("7d" if age_d < 7 else "30d")
    rows, complete = G.trades(gk, f"/networks/solana/pools/{pool}/trades", until_ts=t0 - pre_s,
                              max_pages=max_pages, period=period, min_usd=min_usd)
    added = 0
    for a in rows:
        if not a.get("block_timestamp"):
            continue
        tx, wallet, ts, side, usd, sol, tokens = trade_row(a, token)
        if not tx or not wallet or sol is None:
            continue
        cur = icon.execute("INSERT OR IGNORE INTO i2_trades VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (token, wallet, tx, ts, a.get("block_number"), side, sol, tokens, None, None))
        if cur.rowcount:
            added += 1
            icon.execute("INSERT OR IGNORE INTO i2_src VALUES (?,?,?,?)", (tx, wallet, token, SRC))
    icon.execute("INSERT OR REPLACE INTO i2_fetch VALUES (?,?,?,?,?)",
                 (f"cg:{eid}", int(time.time()), 0, len(rows), int(complete)))
    icon.commit()
    return added, complete


def due_events(icon, days=29, limit=20):
    """Market jumps (kind jump: midcap pumps, tier pumpa15 / pumpa2 first) of the last `days` without a CoinGecko read yet, the big tiers first, newest first."""
    since = int(time.time() - days * 86400)
    return icon.execute(
        "SELECT eid, token, t0, tier FROM i2_events WHERE t0 >= ? AND token IS NOT NULL AND kind = 'jump' AND "
        "('cg:' || eid) NOT IN (SELECT key FROM i2_fetch WHERE key LIKE 'cg:%') "
        "ORDER BY CASE tier WHEN 'pumpa15' THEN 0 WHEN 'pumpa2' THEN 1 ELSE 2 END, t0 DESC LIMIT ?",
        (since, limit)).fetchall()


def due_pnl_tokens(icon, extra=(), limit=30):
    """Tokens of the pump events (and extra, e.g. graduations that reached 2x) without a PnL read yet."""
    done = {k[len("cgpnl:"):] for (k,) in icon.execute("SELECT key FROM i2_fetch WHERE key LIKE 'cgpnl:%'")}
    toks = [t for (t,) in icon.execute("SELECT DISTINCT token FROM i2_events WHERE kind = 'jump' AND token IS NOT NULL "
                                       "AND t0 >= ? ORDER BY t0 DESC", (int(time.time() - 30 * 86400),))]
    out = []
    for t in list(extra) + toks:
        if t and t not in done and t not in out:
            out.append(t)
        if len(out) >= limit:
            break
    return out
