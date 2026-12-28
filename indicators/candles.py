"""Finished closes of a token out of midcap.db (veliki/midcap.py): GeckoTerminal's candles, refreshed every day or
few (veliki/config.json), and after the newest of them the collector's own price snapshots (every 150 s) folded into candles."""
TF = {"15m": ("c15", 900), "1h": ("c1h", 3600)}
LOAD = 200           # candles back: enough for the RSI to forget its start
SNAP_EVERY = 225     # a candle made of snapshots needs one per this many seconds on average, and one in the last two
                     # of these stretches: otherwise the collector stopped and we do not know the close


def closes(con, mint, now, tf="1h"):
    """[(open time, close)] of the last unbroken row of finished candles, oldest first; it ends at the newest hole. The
    newest stored GeckoTerminal candle was still open when it was read, so its close comes from the snapshots."""
    table, step = TF[tf]
    since, end = int(now) // step * step - LOAD * step, int(now) // step * step
    got = con.execute(f"SELECT ts, c FROM {table} WHERE token=? AND ts>=? AND ts<? ORDER BY ts",
                      (mint, since, end)).fetchall()[:-1]
    tail = got[-1][0] + step if got else since
    # SQLite: next to MAX(ts), px is the price of that newest row
    snaps = con.execute("SELECT ts / ? * ?, px, MAX(ts), COUNT(*) FROM snap WHERE id=(SELECT id FROM tokens WHERE mint=?) "
                        "AND ts>=? AND ts<? AND px>0 GROUP BY 1 ORDER BY 1", (step, step, mint, tail, end)).fetchall()
    rows = [r for r in got if r[1] and r[1] > 0] + [(t, px) for t, px, ts, n in snaps
                                                     if n >= step / SNAP_EVERY and ts >= t + step - 2 * SNAP_EVERY]
    start = len(rows) - 1
    while start > 0 and rows[start][0] - rows[start - 1][0] == step:
        start -= 1
    return rows[max(start, 0):]
