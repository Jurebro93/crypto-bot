"""raspon.db (RASPON_DB, else DATA_DIR/raspon.db, else next to the code): one writer (raspon/posao.py), readers
read-only (raspon/citaj.py). Every table is new and additive; nothing here is ever deleted.

    tokeni   mint -> small integer id (tid), the symbol, when this job first saw the token
    svijece  the 4-hour candles the calculation has read (tid, ts, o, h, l, c, izvor), written once and never
             changed, so the history of declared ranges can be checked against exactly the candles it came from
             and outlives the source tables' retention (midcap.db keeps 1h candles 55 days, snapshots 14 days);
             izvor: 1 = hourly candles, 2 = price snapshots, 3 = both; ~40 B a row, 6 rows a token a day
    epizode  one row per declared range: od_ts (declared), lo, hi, pol0 (position at the declaration), do_ts and
             kako (how it ended: dolje / gore / izblijedio / rupa; NULL while it is live), hodova (full
             bottom-to-top moves since the declaration), upisano_ts / zatvoreno_ts (when the rows were written)
    stanje   one row per token, replaced by every pass: izracun_ts, status, u_rasponu, the live range and where
             the price sits in it, the token's own track record, its candle coverage, the state the next pass
             continues from (seg_ts, obradeno_ts, faza, dodir_ts) and strana (did the hourly candles pass the
             pool-side check)
    kv       ucinak (the track record over all tokens), pokrivenost, zadnji (the last pass's line)

status: raspon (a declared range is live and the data are fresh), nema (no live range), malo (not enough candles
yet), ceka (waiting for the first hourly candles), zastarjelo (no fresh price or candle), izvan (the token left
tracking; its rows stay and it continues when it is back).
"""
import json
import os
import sqlite3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA = """
CREATE TABLE IF NOT EXISTS tokeni (tid INTEGER PRIMARY KEY, mint TEXT UNIQUE, simbol TEXT, prvi_ts INTEGER);
CREATE TABLE IF NOT EXISTS svijece (tid INTEGER, ts INTEGER, o REAL, h REAL, l REAL, c REAL, izvor INTEGER,
    PRIMARY KEY (tid, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS epizode (tid INTEGER, od_ts INTEGER, lo REAL, hi REAL, pol0 REAL, do_ts INTEGER,
    kako TEXT, hodova INTEGER DEFAULT 0, upisano_ts INTEGER, zatvoreno_ts INTEGER, PRIMARY KEY (tid, od_ts));
CREATE TABLE IF NOT EXISTS stanje (tid INTEGER PRIMARY KEY, mint TEXT UNIQUE, simbol TEXT, izracun_ts INTEGER,
    status TEXT, u_rasponu INTEGER DEFAULT 0, clan INTEGER DEFAULT 1, seg_ts INTEGER, obradeno_ts INTEGER,
    od_ts INTEGER, lo REAL, hi REAL, pol0 REAL, hodova INTEGER, faza TEXT, dodir_ts INTEGER, cijena REAL,
    cijena_ts INTEGER, polozaj REAL, zavrseno INTEGER, dolje INTEGER, gore INTEGER, izblijedio INTEGER,
    rupa INTEGER, med_zivot_s REAL, prva_ts INTEGER, svijeca_n INTEGER, strana TEXT);
CREATE INDEX IF NOT EXISTS stanje_sada ON stanje (u_rasponu, polozaj);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""
STANJE = ("tid", "mint", "simbol", "izracun_ts", "status", "u_rasponu", "clan", "seg_ts", "obradeno_ts", "od_ts",
          "lo", "hi", "pol0", "hodova", "faza", "dodir_ts", "cijena", "cijena_ts", "polozaj", "zavrseno", "dolje",
          "gore", "izblijedio", "rupa", "med_zivot_s", "prva_ts", "svijeca_n", "strana")


def db_path():
    if os.environ.get("RASPON_DB"):
        return os.environ["RASPON_DB"]
    data = os.environ.get("DATA_DIR")
    if data and os.path.isdir(data):
        return os.path.join(data, "raspon.db")
    return os.path.join(ROOT, "raspon.db")


def dodatni_path():
    """28.12.: the file of the few tokens only the app follows (posao.dodatni). The public pages never read it."""
    return os.environ.get("RASPON_DODATNI_DB") or os.path.join(os.path.dirname(db_path()), "raspon_dodatni.db")


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    try:   # readers (the pages) never wait for the job's pass; a commit per token without a disk sync for each
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.Error:
        pass
    con.executescript(SCHEMA)
    return con


def ro(path=None):
    path = path or db_path()
    if not os.path.exists(path) or not os.path.getsize(path):
        return None
    con = None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        con.execute("SELECT 1 FROM stanje LIMIT 1")
        return con
    except sqlite3.Error:
        if con is not None:
            con.close()
        return None


def kv_get(con, k, default=None):
    try:
        r = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default
    except (sqlite3.Error, TypeError, ValueError):
        return default


def kv_put(con, k, v):
    con.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", (k, json.dumps(v, ensure_ascii=False)))


def tid_of(con, mint, simbol, now):
    """(tid, prvi_ts) of the mint; a new mint gets the next id."""
    r = con.execute("SELECT tid, prvi_ts FROM tokeni WHERE mint=?", (mint,)).fetchone()
    if r:
        return r[0], r[1]
    cur = con.execute("INSERT INTO tokeni (mint, simbol, prvi_ts) VALUES (?,?,?)", (mint, simbol, int(now)))
    return cur.lastrowid, int(now)


def stanja(con):
    """{mint: the stanje row as a dict}."""
    cur = con.execute(f"SELECT {', '.join(STANJE)} FROM stanje")
    return {r[1]: dict(zip(STANJE, r)) for r in cur.fetchall()}


def put_stanje(con, row):
    con.execute(f"INSERT OR REPLACE INTO stanje ({', '.join(STANJE)}) VALUES ({', '.join('?' * len(STANJE))})",
                tuple(row.get(k) for k in STANJE))


def rep(con, tid, od_ts, do_ts):
    """The stored candles of the token with od_ts <= ts <= do_ts, oldest first: [(ts, o, h, l, c)]."""
    return [tuple(r) for r in con.execute("SELECT ts, o, h, l, c FROM svijece WHERE tid=? AND ts>=? AND ts<=? "
                                          "ORDER BY ts", (tid, int(od_ts), int(do_ts)))]


def put_svijece(con, tid, rows):
    """Written once: a candle that is already stored keeps its values."""
    con.executemany("INSERT OR IGNORE INTO svijece (tid, ts, o, h, l, c, izvor) VALUES (?,?,?,?,?,?,?)",
                    [(tid, int(r[0]), r[1], r[2], r[3], r[4], int(r[5]) if len(r) > 5 else None) for r in rows])


def pokriveno(con, tid):
    """(first candle ts, last candle ts, number of candles) of the token."""
    r = con.execute("SELECT MIN(ts), MAX(ts), COUNT(*) FROM svijece WHERE tid=?", (tid,)).fetchone()
    return (r[0], r[1], r[2] or 0) if r else (None, None, 0)


def zatvori(con, tid, e, now):
    """An ended range: its row gets the end (the row is created when the range was declared and ended in one pass)."""
    con.execute("INSERT OR IGNORE INTO epizode (tid, od_ts, lo, hi, pol0, upisano_ts) VALUES (?,?,?,?,?,?)",
                (tid, e["od_ts"], e["lo"], e["hi"], e["pol0"], int(now)))
    con.execute("UPDATE epizode SET do_ts=?, kako=?, hodova=?, zatvoreno_ts=? WHERE tid=? AND od_ts=?",
                (e["do_ts"], e["kako"], e["hodova"], int(now), tid, e["od_ts"]))


def otvori(con, tid, ep, now):
    """The live range: declared once (the bounds are never rewritten), its move count kept current."""
    con.execute("INSERT OR IGNORE INTO epizode (tid, od_ts, lo, hi, pol0, upisano_ts) VALUES (?,?,?,?,?,?)",
                (tid, ep["od_ts"], ep["lo"], ep["hi"], ep["pol0"], int(now)))
    con.execute("UPDATE epizode SET hodova=? WHERE tid=? AND od_ts=? AND do_ts IS NULL",
                (ep["hodova"], tid, ep["od_ts"]))


def epizode(con, tid=None, samo_gotove=False):
    """[{"tid", "od_ts", "do_ts", "lo", "hi", "pol0", "kako", "hodova"}], oldest first; every token when tid is None."""
    q = "SELECT tid, od_ts, do_ts, lo, hi, pol0, kako, hodova FROM epizode"
    w, a = [], []
    if tid is not None:
        w.append("tid=?")
        a.append(tid)
    if samo_gotove:
        w.append("do_ts IS NOT NULL")
    if w:
        q += " WHERE " + " AND ".join(w)
    cur = con.execute(q + " ORDER BY od_ts, tid", a)
    k = ("tid", "od_ts", "do_ts", "lo", "hi", "pol0", "kako", "hodova")
    return [dict(zip(k, r)) for r in cur.fetchall()]
