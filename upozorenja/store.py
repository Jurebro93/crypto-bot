"""Upozorenja: the small tables in league.db (created only while the switch is not off; nothing is ever deleted).

    upoz_prati    who asked an alert for which token; turning it off keeps the row (active=0, stopped=<ts>)
    upoz_raspon   one row per range event, for every token in a range (not only followed ones), with what was known
                  at that moment: bounds, price and its time, the token's own counts and the all-token counts.
                  Rows are never updated.
    upoz_stanje   the evaluator's memory per token: inside or outside, which range (od_ts), when last seen
    upoz_likv     one row per confirmed sudden fall of a followed token's liquidity (upozorenja/likvidnost.py), with
                  the readings before and after, the price before and after and the one reason. prije_ts is the last
                  normal reading (the fall lies between it and pad_ts), svi_omjer how many times the pool's level
                  all pools together were (NULL = not known). Never updated.
    upoz_vijest   25.12.: one notification of the centre (upozorenja/centar.py): the finished sentence in both languages,
                  user '' = everyone; istek 0 = recorded but never shown (the silent first run, merged into another row,
                  over the day's limit), so one event is one row for good
    upoz_vidio    per user the newest id his bell counted (vidio_do) and the id up to which all is read (procitano_do)
    upoz_procitano, upoz_postavke   the single rows a user opened; the categories he turned off (no row = on)
    upoz_kv       raspon_sjeme (the silent first pass is done), kupnje_ucinak (the record line of the wallet list)

Writers: league/auto.loop through upozorenja.tick, and the two forms (run_ui.py). The page reads through ro().
"""
import json
import os
import sqlite3

MAX_PRATI = 20      # a product limit: alerts for at most 20 tokens per user
SCHEMA = """
CREATE TABLE IF NOT EXISTS upoz_prati (user TEXT COLLATE NOCASE, mint TEXT, simbol TEXT, ts INTEGER,
    active INTEGER DEFAULT 1, stopped INTEGER, PRIMARY KEY (user, mint));
CREATE TABLE IF NOT EXISTS upoz_raspon (id INTEGER PRIMARY KEY, mint TEXT, simbol TEXT, vrsta TEXT, strana TEXT,
    ts INTEGER, cijena REAL, cijena_ts INTEGER, lo REAL, hi REAL, od_ts INTEGER, tok_n INTEGER, tok_dolje INTEGER,
    tok_gore INTEGER, tok_izblijedio INTEGER, svi_n INTEGER, svi_dolje INTEGER, UNIQUE (mint, vrsta, ts));
CREATE INDEX IF NOT EXISTS upoz_raspon_mint ON upoz_raspon (mint, ts);
CREATE TABLE IF NOT EXISTS upoz_stanje (mint TEXT PRIMARY KEY, unutra INTEGER, od_ts INTEGER, zadnji_ts INTEGER);
CREATE TABLE IF NOT EXISTS upoz_kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS upoz_likv (id INTEGER PRIMARY KEY, mint TEXT, simbol TEXT, ts INTEGER, pad_ts INTEGER,
    prije_ts INTEGER, pool TEXT, liq_prije REAL, liq_sada REAL, cijena_prije REAL, cijena_sada REAL, ostalo REAL, razlog TEXT,
    razlog_n INTEGER, svi_omjer REAL, UNIQUE (mint, ts));
CREATE TABLE IF NOT EXISTS upoz_vijest (id INTEGER PRIMARY KEY, ts INTEGER, dan TEXT, kat TEXT, vrsta TEXT,
    user TEXT COLLATE NOCASE NOT NULL DEFAULT '', kljuc TEXT NOT NULL, skupina TEXT, n INTEGER DEFAULT 1, hr TEXT, en TEXT,
    href TEXT, data TEXT, istek INTEGER, UNIQUE (user, kljuc));
CREATE INDEX IF NOT EXISTS upoz_vijest_vidljivo ON upoz_vijest (user, istek);
CREATE INDEX IF NOT EXISTS upoz_vijest_dan ON upoz_vijest (dan);
CREATE INDEX IF NOT EXISTS upoz_vijest_vrsta ON upoz_vijest (vrsta, id);
CREATE TABLE IF NOT EXISTS upoz_vidio (user TEXT COLLATE NOCASE PRIMARY KEY, vidio_do INTEGER DEFAULT 0,
    procitano_do INTEGER DEFAULT 0, ts INTEGER);
CREATE TABLE IF NOT EXISTS upoz_procitano (user TEXT COLLATE NOCASE, vijest INTEGER, PRIMARY KEY (user, vijest)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS upoz_postavke (user TEXT COLLATE NOCASE, kat TEXT, ukljuceno INTEGER, ts INTEGER,
    PRIMARY KEY (user, kat)) WITHOUT ROWID;
"""
RASPON_COLS = ("id", "mint", "simbol", "vrsta", "strana", "ts", "cijena", "cijena_ts", "lo", "hi", "od_ts", "tok_n",
               "tok_dolje", "tok_gore", "tok_izblijedio", "svi_n", "svi_dolje")
LIKV_COLS = ("id", "mint", "simbol", "ts", "pad_ts", "prije_ts", "pool", "liq_prije", "liq_sada", "cijena_prije",
             "cijena_sada", "ostalo", "razlog", "razlog_n", "svi_omjer")
RAZMAK_S = 86400    # a user sees at most one liquidity alert of a token in 24 hours


def has(con, table):
    try:
        return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None
    except sqlite3.Error:
        return False


def ensure(con):
    """Create what is missing. No statement at all once the tables are there (executescript would commit the
    caller's open savepoint). The tables asked about are the newest of 22.12. and of 25.12.: an older database has
    the others."""
    if not (has(con, "upoz_postavke") and has(con, "upoz_likv")):
        con.executescript(SCHEMA)


def db_path():
    from league import store as lstore
    return lstore.DB


def ro(path=None):
    """league.db read-only, or None while the file or our tables are not there yet (the page then shows empty)."""
    path = path or db_path()
    if not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    except sqlite3.Error:
        return None


def kv_get(con, k, default=None):
    try:
        r = con.execute("SELECT v FROM upoz_kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default
    except (sqlite3.Error, TypeError, ValueError):
        return default


def kv_put(con, k, v):
    con.execute("INSERT OR REPLACE INTO upoz_kv (k, v) VALUES (?, ?)", (k, json.dumps(v, ensure_ascii=False)))


def prati(con, user):
    """The user's active tokens, the newest first: [(mint, simbol, ts)]. Only this user's rows."""
    if not user or not has(con, "upoz_prati"):
        return []
    return [tuple(r) for r in con.execute("SELECT mint, simbol, ts FROM upoz_prati WHERE user=? AND active=1 "
                                          "ORDER BY ts DESC, mint", (user,))]


def prati_li(con, user, mint):
    if not user or not has(con, "upoz_prati"):
        return False
    return con.execute("SELECT 1 FROM upoz_prati WHERE user=? AND mint=? AND active=1", (user, mint)).fetchone() is not None


def ukljuci(con, user, mint, simbol, now):
    """Turn the alert on: "ok" (also when it was on already), or "max" at MAX_PRATI active tokens."""
    ensure(con)
    if prati_li(con, user, mint):
        return "ok"
    if con.execute("SELECT COUNT(*) FROM upoz_prati WHERE user=? AND active=1", (user,)).fetchone()[0] >= MAX_PRATI:
        return "max"
    con.execute("INSERT INTO upoz_prati (user, mint, simbol, ts, active, stopped) VALUES (?,?,?,?,1,NULL) "
                "ON CONFLICT (user, mint) DO UPDATE SET active=1, stopped=NULL, ts=excluded.ts, "
                "simbol=COALESCE(excluded.simbol, simbol)", (user, mint, simbol, int(now)))
    return "ok"


def iskljuci(con, user, mint, now):
    """Turn it off; the row stays."""
    ensure(con)
    con.execute("UPDATE upoz_prati SET active=0, stopped=? WHERE user=? AND mint=? AND active=1", (int(now), user, mint))
    return "ok"


def dogadaji(con, mint, limit=5):
    """The newest range events of one token, newest first, as dicts."""
    if not has(con, "upoz_raspon"):
        return []
    cur = con.execute(f"SELECT {', '.join(RASPON_COLS)} FROM upoz_raspon WHERE mint=? ORDER BY ts DESC, id DESC LIMIT ?",
                      (mint, int(limit)))
    return [dict(zip(RASPON_COLS, r)) for r in cur.fetchall()]


def vidljivi(redovi, od_ts):
    """Of one token's alerts (dicts with ts and prije_ts, oldest first) those a user who follows it since od_ts sees:
    falls that began after that, at most one in 24 hours. The page and the evaluator both ask here, so nobody's alert
    can use up somebody else's day."""
    out = []
    for r in redovi:
        if r["prije_ts"] > (od_ts or 0) and (not out or r["ts"] - out[-1]["ts"] >= RAZMAK_S):
            out.append(r)
    return out


def padovi(con, mint, od_ts=None, limit=3):
    """One token's liquidity alerts as dicts: with od_ts the newest `limit` this follower sees, newest first; without
    it every one, oldest first. [] while the table is not there yet."""
    if not has(con, "upoz_likv"):
        return []
    cur = con.execute(f"SELECT {', '.join(LIKV_COLS)} FROM upoz_likv WHERE mint=? ORDER BY ts", (mint,))
    rows = [dict(zip(LIKV_COLS, r)) for r in cur.fetchall()]
    return rows if od_ts is None else vidljivi(rows, od_ts)[::-1][:int(limit)]
