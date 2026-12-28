"""The tokens of the app's list of 20 (kvaliteta/top20.py) and of its bench that the midcap collector does not take (28.12.): TRUMP is above its ceiling, ACT is on
its list of symbols. Both limits also decide what the demo and the public pages see, so they stay. These few tokens get the collector's own tables in a
small file of their own, dodatni.db next to midcap.db, filled inside the collector's pass by the collector's own functions: one DexScreener
request a pass (free), hourly candles every 6 hours and daily ones once a day (about 5 requests a day for a token). midcap.db never holds them, so
the demo, the learning, the wallets' analysis, the public pages and the sitemap have exactly the tokens they had (tests/test_dodatni_offline.py).

Read only by what a signed-in user sees: the list and the overview (ui/midcaplist.load20), the token's page (ui/tokenstranica.private_data), its range
(raspon/posao.dodatni, a file of its own too) and the alerts he sets himself (upozorenja/). member = 1: read now; a token the collector takes over, or
one that leaves the list, is 0 and its rows stay."""
import os
import sqlite3

from veliki import midcap, universe

NIKAD_H = 10 ** 9
SVIJECE = {"c15_every_h_top": NIKAD_H, "c15_every_h": NIKAD_H, "gt_day": 40, "gt_pass": 2, "gt_pass_s": 10}      # no 15-minute candles: only the demo reads them


def db_path():
    return os.environ.get("DODATNI_DB") or os.path.join(os.path.dirname(midcap.db_path()), "dodatni.db")


def svi():
    """The mints read here now, and not by the collector. Never raises."""
    con = midcap.ro(db_path())
    if con is None:
        return set()
    try:
        return {m for (m,) in con.execute("SELECT mint FROM tokens WHERE member=1")}
    except sqlite3.Error:
        return set()
    finally:
        con.close()


def ima(mint):
    return mint in svi()


def put(mint):
    """The database that holds the readings of this token: this one or the collector's."""
    return db_path() if ima(mint) else midcap.db_path()


def trebaju(mcon):
    """The mints of the 20 and the bench that midcap.db does not follow."""
    from kvaliteta import top20
    clanovi = {m for (m,) in mcon.execute("SELECT mint FROM tokens WHERE member=1")}
    return sorted(m for m, r in top20.mjesta().items() if r["status"] != top20.VAN and m not in clanovi)


def prolaz(mcon, c, now, log=print):
    """One pass: a reading of each token, then the candles that are due. mcon: the collector's connection (only read). -> candle requests made"""
    ms = trebaju(mcon)
    if not ms and not os.path.exists(db_path()):
        return 0
    con = midcap.connect(db_path())
    try:
        con.execute(f"UPDATE tokens SET member=0 WHERE member=1 AND mint NOT IN ({','.join('?' * len(ms))})", ms)
        con.commit()
        groups, pools = universe.group(midcap._dex(ms)) if ms else {}, {}
        for m in ms:
            g = groups.get(m)
            deep = (g or {}).get("deep") or {}
            if not deep.get("priceUsd"):
                continue                # no answer this time: the last reading stays, with its time
            r = con.execute("SELECT id, created_ts FROM tokens WHERE mint=?", (m,)).fetchone()
            tid = r[0] if r else (con.execute("SELECT MAX(id) FROM tokens").fetchone()[0] or 0) + 1
            if r is None:
                con.execute("INSERT INTO tokens (mint, id, first_ts) VALUES (?,?,?)", (m, tid, int(now)))
            sym, pool, dex, mc, liq, vol, rodjen = midcap._numbers(m, g)
            con.execute("UPDATE tokens SET symbol=?, pool=?, dex=?, mcap=?, liq=?, vol24=?, created_ts=?, last_ts=?, member=1 WHERE mint=?",
                        (sym, pool, dex, mc, liq, vol, min((x for x in (rodjen, r and r[1]) if x), default=None), int(now), m))
            con.execute(f"INSERT OR REPLACE INTO snap VALUES ({','.join('?' * 19)})", midcap.snap_row(tid, now, deep, g))
            pools[tid] = (pool or "", midcap.pool_vrsta(deep))
        midcap.pool_rows(con, now, pools, log)
        con.execute("DELETE FROM snap WHERE ts < ?", (int(now - float(c["snap_keep_days"]) * 86400),))
        con.commit()
        n = midcap.candles(con, {**c, **SVIJECE}, now, log) if ms else 0
        if n:
            skokovi(con, now)
        return n
    finally:
        con.close()


def skokovi(con, now):
    """The jumps of the last month, found by the rule of all the other tokens (insajderi/events) and kept in the table ui/midcaplist.pumps() reads."""
    from insajderi import events, store as istore
    con.commit()        # market_events reads through a connection of its own
    con.execute("CREATE TABLE IF NOT EXISTS i2_events (eid TEXT PRIMARY KEY, token TEXT, symbol TEXT, t0 INTEGER, peak_ts INTEGER, peak_x REAL, peak_mc REAL, tier TEXT)")
    con.executemany("INSERT OR REPLACE INTO i2_events VALUES (:eid, :token, :symbol, :t0, :peak_ts, :peak_x, :peak_mc, :tier)",
                    [{k: e[k] for k in ("eid", "token", "symbol", "t0", "peak_ts", "peak_x", "peak_mc", "tier")}
                     for e in events.market_events({"midcap_db": db_path()}, istore.config(), now, now - 31 * 86400)])
    con.commit()
