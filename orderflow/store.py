"""hype.db table orderflow_metrics: one row a token a minute, overwritten while the minute lasts. The newest row is the
latest state, the older ones are the history the scoring model learns from (never deleted)."""
from orderflow.metrics import WINDOW_S, Metrics, Trade

COLUMNS = ("mint", "minute") + Metrics._fields
SCHEMA = """CREATE TABLE IF NOT EXISTS orderflow_metrics (
    mint TEXT, minute INTEGER, ts INTEGER, trades INTEGER, span_s INTEGER, buy_vol REAL, sell_vol REAL, cvd REAL,
    imbalance REAL, unique_buyers INTEGER, price_chg REAL, absorption REAL, PRIMARY KEY (mint, minute)) WITHOUT ROWID"""


def ensure(con):
    con.execute(SCHEMA)


def from_live_row(row):
    """(mint, Trade) of a live_trades row (live/pumpportal.parse)."""
    sig, mint, wallet, side, sol, _tokens, price, mcap, _pool, ts = row[:10]
    return mint, Trade(ts, side, sol or 0.0, wallet, price, mcap, sig)


def save(con, metrics):
    """Writes {mint: Metrics}; the caller commits."""
    con.executemany(f"INSERT OR REPLACE INTO orderflow_metrics ({', '.join(COLUMNS)}) "
                    f"VALUES ({', '.join('?' * len(COLUMNS))})",
                    [(mint, m.ts // 60 * 60, *m) for mint, m in metrics.items()])


def latest(con, mint, now, max_age_s=300):
    """The newest Metrics of a token, None when it is older than max_age_s (no trade came or it is not followed)."""
    r = con.execute(f"SELECT {', '.join(Metrics._fields)} FROM orderflow_metrics WHERE mint=? AND ts<=? AND ts>? "
                    "ORDER BY minute DESC LIMIT 1", (mint, int(now), int(now - max_age_s))).fetchone()
    return Metrics(*r) if r else None


def refill(con, book, mints, now):
    """After a start: the window of newly followed tokens from the trades already in live_trades."""
    for mint in mints:
        rows = con.execute("SELECT sig, mint, wallet, side, sol, tokens, price_sol, mcap_sol, pool, ts FROM live_trades "
                           "WHERE mint=? AND ts>? ORDER BY ts DESC LIMIT ?",
                           (mint, int(now - WINDOW_S), book.max_trades)).fetchall()
        for row in reversed(rows):
            book.add(*from_live_row(row))
