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
CREATE TABLE IF NOT EXISTS fb_read (pool TEXT PRIMARY KEY, src TEXT, status TEXT, n INTEGER, pages INTEGER,
  credits INTEGER, read_ts INTEGER);
CREATE TABLE IF NOT EXISTS early30 (pool TEXT PRIMARY KEY, src TEXT, status TEXT, window_s INTEGER, n_buys INTEGER,
  n_sells INTEGER, n_buyers INTEGER, top5_share REAL, sold30_share REAL, pages INTEGER, credits INTEGER,
  read_ts INTEGER);
CREATE TABLE IF NOT EXISTS early30_sample (pool TEXT PRIMARY KEY, month TEXT, part TEXT, picked_ts INTEGER);
CREATE TABLE IF NOT EXISTS helius_spend (night TEXT, job TEXT, credits INTEGER, calls INTEGER, pools INTEGER,
  PRIMARY KEY (night, job));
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
# 10.12. (Helius plan, owner: "Kreni s preporukom za Helius, do 1,0 M"): where the first buyers of a pool come from and
# the first 30 minutes of older graduations, all additive (longtail/firstbuyers.py writes them, deep.snipers writes the
# 'gecko' rows of fb_read).
#   fb_read   one row per pool whose first buyers were read: src 'gecko' (the CoinGecko trades read of deep.snipers,
#             only when it reached back to the graduation) or 'helius'; status ok | empty | partial | error; n = first
#             buyers stored in early_trades (at most 10, the first buy of each, side 'buy'); pages read; credits =
#             Helius credits (0 for gecko). The wallet depends on the source: 'gecko' rows carry CoinGecko's
#             tx_from_address (the transaction's signer), 'helius' rows the owner of the token account that received
#             the tokens. On an ordinary buy (the buyer signs and receives) that is the same wallet; on a relayed or
#             bundled buy it is not (one payer, several receiving owners).
#   early30   the first 30 minutes of a sampled graduation read from Helius, summary only (raw trades are not kept).
#             top5_share and sold30_share use the formula of snipers.top5_buy_share and snipers.sold_30m_share (one
#             function, deep.sniper_summary, computes both): top5_share = the 5 biggest buyers' share of the buy
#             volume in [created, created + 30 min]; sold30_share = of the wallets that bought in the first 5 minutes,
#             the share that sold in the 30 minutes. The inputs are the source's own: the wallet (here the
#             token-account owner, in snipers CoinGecko's signer, so on relayed or bundled buys top5_share here can
#             come out lower) and the volume (here the SOL that went into the pool, 0 for a trade whose SOL cannot be
#             told; in snipers CoinGecko's USD; a ratio, so the unit cancels). The 'calib' part of early30_sample
#             measures how far the two sources differ on the same pools. window_s = the seconds of the window the read
#             covered (1800 when status ok); status partial = the read stopped before the window's end (the page cap,
#             or firstbuyers.hopeless: it could not have reached the end inside the cap): its shares are not the
#             definition and must not be used as one; status error = the pool's own request kept failing.
#   early30_sample  the frozen deterministic sample of early30 (part 'month' = spread over all months, 'calib' =
#             graduations that also have a complete CoinGecko snipers row, to compare the two sources).
#   helius_spend    Helius credits of these jobs per night (the Zagreb date of the 01-06 window) and job.


# 10.12. (lock): the tracker's own database runs in WAL. In the rollback journal every long read of the web process
# (the tracker's refresh streams all candles) held a SHARED lock, the collector's COMMIT waited its 60 s and failed,
# and the second failed commit ended the process (39 exits on 9.12., each losing the pass's paid reads). In WAL a
# commit never waits for readers and readers never wait for the commit; two writers still take turns.
WAL_WAIT_S = 5                    # connect() waits this long for readers to switch; busy: left for a later connect
WAL_LIMIT = 64 * 1024 * 1024      # the -wal file is cut back to this when it restarts (no big file left behind)


def wal(con, wait_s=None):
    """Switch the file to WAL (persistent: one success is enough). Returns the journal mode after the try ('wal' when
    on). Needs no reader on the file in rollback mode, so it waits at most wait_s (WAL_WAIT_S) for them; never
    raises."""
    wait_s = WAL_WAIT_S if wait_s is None else wait_s
    mode = "?"
    try:
        mode = con.execute("PRAGMA journal_mode").fetchone()[0]
        if mode == "wal":
            return mode
        before = con.execute("PRAGMA busy_timeout").fetchone()[0]
        con.execute(f"PRAGMA busy_timeout={int(wait_s * 1000)}")
        try:
            return con.execute("PRAGMA journal_mode=WAL").fetchone()[0]
        finally:
            con.execute(f"PRAGMA busy_timeout={int(before)}")
    except sqlite3.Error as e:
        return f"{mode} ({e})"


def connect(db=None):
    con = sqlite3.connect(db or path(), timeout=60)
    con.row_factory = sqlite3.Row
    if db is None:   # 10.12. (lock): only the tracker's own file; a sample or test database given by path stays as is
        mode = wal(con)
        if mode != "wal":
            print(f"longtail: survival.db is not in WAL yet ({mode}); the next connect tries again", flush=True)
        con.execute(f"PRAGMA journal_size_limit={WAL_LIMIT}")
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
