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


def connect(db=None):
    con = sqlite3.connect(db or path())
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    con.executescript(CANDLES)
    return con


CANDLES = """
CREATE TABLE IF NOT EXISTS candles (
  pool TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY (pool, ts)
);
"""
