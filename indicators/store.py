"""hype.db table ta_signals, next to orderflow_metrics: the signals of a token at the close of every hourly candle.
seen_ts is when WE computed the row: a score of a past moment may use only rows with seen_ts at or before it."""
import sqlite3
import time

from indicators import candles, technical
from indicators.technical import Signals

COLUMNS = ("mint", "tf") + Signals._fields + ("seen_ts",)
SCHEMA = """CREATE TABLE IF NOT EXISTS ta_signals (
    mint TEXT, tf TEXT, ts INTEGER, bars INTEGER, close REAL, fast REAL, fast_cross INTEGER, fast_age INTEGER, slow REAL,
    slow_cross INTEGER, slow_age INTEGER, rsi REAL, div INTEGER, div_age INTEGER, seen_ts INTEGER,
    PRIMARY KEY (mint, tf, ts)) WITHOUT ROWID"""


def ensure(con):
    con.execute(SCHEMA)


def save(con, signals, now, tf="1h"):
    """Writes {mint: Signals}; a stored row is never changed. The caller commits."""
    con.executemany(f"INSERT OR IGNORE INTO ta_signals ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
                    [(mint, tf, *s, int(now)) for mint, s in signals.items()])


def latest(con, mint, now, tf="1h", max_age_s=2 * 3600):
    """The newest Signals of a token that we had at `now`, None when its candle closed more than max_age_s earlier."""
    r = con.execute(f"SELECT {', '.join(Signals._fields)} FROM ta_signals WHERE mint=? AND tf=? AND ts>? AND ts<=? "
                    "AND seen_ts<=? ORDER BY ts DESC LIMIT 1",
                    (mint, tf, int(now - max_age_s), int(now), int(now))).fetchone()
    return Signals(*r) if r else None


def collect(mid, now, path=None, log=print, tf="1h"):
    """Once per finished candle: the signals of every token in tracking. mid: midcap.db (veliki/midcap.connect).
    Returns the number of rows written."""
    from live import store as live_store
    from veliki import midcap
    end = int(now) // candles.TF[tf][1] * candles.TF[tf][1]
    if midcap.kv_get(mid, "ta_" + tf) == end:
        return 0
    if not technical.available():
        midcap.kv_put(mid, "ta_" + tf, end)
        mid.commit()
        log("signali: paket talipp nije instaliran, nema signala")
        return 0
    t0, out = time.monotonic(), {}
    mints = [m for (m,) in mid.execute("SELECT mint FROM tokens WHERE member=1")]
    for mint in mints:
        rows = technical.series(candles.closes(mid, mint, now, tf), candles.TF[tf][1])
        if rows and rows[-1].ts == end and rows[-1].fast is not None:
            out[mint] = rows[-1]
    con = sqlite3.connect(path or live_store.HYPE_DB, timeout=30)
    try:
        ensure(con)
        save(con, out, now, tf)
        con.commit()
    finally:
        con.close()
    midcap.kv_put(mid, "ta_" + tf, end)
    mid.commit()
    full = sum(1 for s in out.values() if s.slow is not None)
    log(f"signali {tf}: od {len(mints)} tokena {len(out)} ima svijeće za prosjek 9/21, {full} i za 20/50 i RSI "
        f"({time.monotonic() - t0:.1f} s)")
    return len(out)
