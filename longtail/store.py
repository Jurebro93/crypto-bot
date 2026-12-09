"""SQLite for the survival tracker: one row per pool, one row per observation."""
import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS pools (
  pool TEXT PRIMARY KEY, token TEXT, name TEXT, dex TEXT, created_ts INTEGER, first_seen_ts INTEGER,
  price0 REAL, fdv0 REAL, liq0 REAL, peak REAL,
  mint_auth INTEGER, freeze_auth INTEGER, pool_pct REAL, top10_pct REAL, holders_src TEXT,
  last_ts INTEGER, dead_ts INTEGER
);
CREATE TABLE IF NOT EXISTS obs (
  pool TEXT, ts INTEGER, age_h REAL, price REAL, fdv REAL, liq REAL, vol_h1 REAL, vol_h24 REAL,
  tx_h1 INTEGER, tx_h24 INTEGER, PRIMARY KEY (pool, ts)
);
CREATE INDEX IF NOT EXISTS obs_pool ON obs(pool, age_h);
"""


def path():
    base = os.environ.get("LONGTAIL_DIR") or os.path.join(os.environ.get("DATA_DIR", "."), "longtail_data")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "survival.db")


EXTRA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS calls (day TEXT, job TEXT, n INTEGER, PRIMARY KEY (day, job));
CREATE TABLE IF NOT EXISTS early (pool TEXT PRIMARY KEY, src TEXT, n_min INTEGER, death_min REAL, peak_x_6h REAL,
  peak_min REAL, min_x_6h REAL, vol_6h REAL, close_x_6h REAL);
CREATE TABLE IF NOT EXISTS seconds (pool TEXT PRIMARY KEY, n INTEGER, peak_x_15m REAL, peak_s INTEGER, min_x_15m REAL,
  close_x_15m REAL, vol_15m REAL);
CREATE TABLE IF NOT EXISTS snipers (pool TEXT PRIMARY KEY, n_trades INTEGER, n_buyers INTEGER, buy_usd_5m REAL,
  top5_buy_share REAL, sold_30m_share REAL, complete INTEGER);
CREATE TABLE IF NOT EXISTS early_trades (pool TEXT, tx TEXT, wallet TEXT, ts INTEGER, side TEXT, usd REAL, sol REAL,
  tokens REAL, PRIMARY KEY (tx, wallet, pool));
CREATE INDEX IF NOT EXISTS early_trades_wallet ON early_trades(wallet);
CREATE TABLE IF NOT EXISTS liq (pool TEXT PRIMARY KEY, n_add INTEGER, n_remove INTEGER, first_remove_h REAL,
  removed_usd REAL);
CREATE TABLE IF NOT EXISTS holders (pool TEXT PRIMARY KEY, at_grad INTEGER, at_1h INTEGER, at_24h INTEGER, max_7d INTEGER);
CREATE TABLE IF NOT EXISTS trending (ts INTEGER, kind TEXT, rank INTEGER, pool TEXT, token TEXT, name TEXT, fdv REAL,
  PRIMARY KEY (ts, kind, rank));
CREATE INDEX IF NOT EXISTS pools_created ON pools(created_ts);
CREATE INDEX IF NOT EXISTS pools_token ON pools(token);
CREATE TABLE IF NOT EXISTS paused_calls (day TEXT, job TEXT, kind TEXT, n INTEGER, PRIMARY KEY (day, job, kind));
CREATE TABLE IF NOT EXISTS paused_seen (kind TEXT, id TEXT, ts INTEGER, PRIMARY KEY (kind, id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS daily (pool TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY (pool, ts));
CREATE TABLE IF NOT EXISTS life (pool TEXT PRIMARY KEY, read_ts INTEGER, first_ts INTEGER, last_ts INTEGER, n INTEGER,
  pages INTEGER, status TEXT, next_ts INTEGER);
CREATE TABLE IF NOT EXISTS crash (pool TEXT PRIMARY KEY, read_ts INTEGER, src TEXT, n_min INTEGER, crash INTEGER,
  crash_min REAL, pre_x REAL, bottom_x REAL, after_x REAL, peak_x REAL, sens TEXT);
CREATE TABLE IF NOT EXISTS creators (token TEXT, src TEXT, creator TEXT, pda INTEGER, read_ts INTEGER,
  PRIMARY KEY (token, src));
CREATE INDEX IF NOT EXISTS creators_creator ON creators(creator);
CREATE TABLE IF NOT EXISTS wallet_kind (wallet TEXT PRIMARY KEY, owner TEXT, executable INTEGER, read_ts INTEGER);
CREATE TABLE IF NOT EXISTS capture (hour_ts INTEGER, dex TEXT, read_ts INTEGER, ours INTEGER, found INTEGER,
  ours_found INTEGER, extra INTEGER, ours_alive7 INTEGER, alive7_found INTEGER, PRIMARY KEY (hour_ts, dex, read_ts));
CREATE TABLE IF NOT EXISTS crash_sellers (pool TEXT, wallet TEXT, win TEXT, usd REAL, n INTEGER, src TEXT,
  PRIMARY KEY (pool, wallet, win));
CREATE TABLE IF NOT EXISTS seller_stats (wallet TEXT PRIMARY KEY, pools_sold INTEGER, rugs_window INTEGER,
  usd_window REAL, first_ts INTEGER, last_ts INTEGER, read_ts INTEGER);
"""
# 8.12. (longtail/paused.py): seconds, early_trades, liq, holders and trending are no longer filled unless their switch
# in longtail/config.json is on; the tables and their rows stay. paused_calls counts the calls not made (per UTC day,
# job and switch) and paused_seen notes the pool or token a paused read passed over.
# 8.12. (Graduation Survival 2): what the new tracker sections read, all additive (an older database only gets the
# empty tables). daily: day candles after the 7-day hourly path (ts = start of the UTC day); life: one row per pool
# whose day candles were read (status ok / empty / partial / error, next_ts = when it is read again); crash: the rug
# flag from the minute candles of the first 6 hours (longtail/crash.py; the minute candles themselves are not kept);
# creators: the token's creator per source (curve = the pump.fun curve account, gt = CoinGecko; '' = none);
# wallet_kind: who owns a wallet's account on Solana ('' = no account); capture: what CoinGecko's list still returns
# for a creation hour we watched; crash_sellers / seller_stats: who sold right before a rug (filled by the night pass).


def connect(db=None):
    con = sqlite3.connect(db or path(), timeout=60)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    con.executescript(CANDLES)
    con.executescript(EXTRA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(pools)")}
    if "launchpad" not in cols:
        con.execute("ALTER TABLE pools ADD COLUMN launchpad TEXT")
        con.execute("UPDATE pools SET launchpad='pump.fun' WHERE dex='pumpswap'")
        con.commit()
    return con


def kv_get(con, key, default=None):
    r = con.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def kv_set(con, key, value):
    con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, str(value)))
    con.commit()


CANDLES = """
CREATE TABLE IF NOT EXISTS candles (
  pool TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY (pool, ts)
);
"""
