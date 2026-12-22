"""prijekupnje/spremi.py: prijekupnje.db and the switches of "How this token started" (21.12.2026, `provjera`).

prijekupnje.db (PRIJEKUPNJE_DB, else DATA_DIR/prijekupnje.db, else next to the code): one writer (the job
run_prijekupnje.py), read-only for the pages.

    kartica  one row per token page that is a tracked graduation: the answer of izracun.za_mint as JSON (`javno`).
             No wallet address is stored anywhere by this package.
    baza     cumulative counts of the tokens whose first buyers we measured, by the UTC day their first week ended
             (distinct pools of hkfirstbuyers.db `rec`): how many, how many died in that week, how many at least
             doubled. One row per day without gaps, so the base of any period is two keyed reads.
    meta     the first-buyer file the base was built from (mtime, size)

Switches, prijekupnje/config.json (only a JSON true turns one on; an unreadable file = all off; since 22.12. the
first two ship on):
    "ukljuceno"     the job            "app"  the tile on the app token page
    "plocica_prva"  the tile first instead of last (app and public)
"""
import json
import os
import sqlite3
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CFG = os.path.join(HERE, "config.json")
DAY = 86400
TTL_S = 600

SCHEMA = """
CREATE TABLE IF NOT EXISTS kartica (mint TEXT PRIMARY KEY, ts INTEGER, stanje TEXT, pool TEXT, grad_ts INTEGER,
    javno TEXT, v INTEGER);
CREATE TABLE IF NOT EXISTS baza (day INTEGER PRIMARY KEY, n INTEGER, dead INTEGER, x2 INTEGER);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def config(path=None):
    """{"ukljuceno", "app", "plocica_prva"}: True only for a JSON true. A file that cannot be read: all off."""
    try:
        with open(path or CFG, encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raw = {}
    except (OSError, ValueError):
        raw = {}
    return {k: raw.get(k) is True for k in ("ukljuceno", "app", "plocica_prva")}


def db_path():
    if os.environ.get("PRIJEKUPNJE_DB"):
        return os.environ["PRIJEKUPNJE_DB"]
    data = os.environ.get("DATA_DIR")
    if data and os.path.isdir(data):
        return os.path.join(data, "prijekupnje.db")
    return os.path.join(ROOT, "prijekupnje.db")


def connect(path=None):
    """The writer's connection (the job only). Creates the file and its tables."""
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    return con


def ro(path=None):
    """A read-only connection for the pages, or None (no file yet, or not readable). Never creates a file."""
    path = path or db_path()
    try:
        if not os.path.isfile(path) or not os.path.getsize(path):
            return None
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
        con.execute("SELECT 1 FROM kartica LIMIT 1")
        return con
    except (sqlite3.Error, OSError):
        return None


# ---------- kartica -----------------------------------------------------------------------------------------------------

def upisi(con, mint, res, now=None):
    """Store one answer of izracun.za_mint (the caller commits). Only the public part is kept, and beside it
    under "izv" which sources were there when it was computed (five booleans; the job reads them, no page does)."""
    from prijekupnje import izracun
    javno = dict(res["javno"])
    if res.get("izv") is not None:
        javno["izv"] = res["izv"]
    con.execute("INSERT OR REPLACE INTO kartica (mint, ts, stanje, pool, grad_ts, javno, v) VALUES (?,?,?,?,?,?,?)",
                (mint, int(time.time() if now is None else now), res["stanje"], res["pool"], res["grad_ts"],
                 json.dumps(javno, separators=(",", ":")), izracun.V))


def _red(r):
    if not r:
        return None
    try:
        javno = json.loads(r[4] or "{}")
    except ValueError:
        javno = {}
    return {"ts": r[0], "stanje": r[1], "pool": r[2], "grad_ts": r[3], "javno": javno if isinstance(javno, dict) else {},
            "v": r[5]}


def red(con, mint):
    """The stored row of a token as a dict (any version, any state), or None."""
    return _red(con.execute("SELECT ts, stanje, pool, grad_ts, javno, v FROM kartica WHERE mint = ?", (mint,)).fetchone())


_C = {}   # (path, mint) -> (monotonic time, row or None)


def citaj(mint, now=None):
    """The stored row of a token for a page (one keyed read, kept TTL_S in the process), or None: no file, no row,
    another version. Never raises."""
    from prijekupnje import izracun
    path = db_path()
    t = time.monotonic() if now is None else now
    hit = _C.get((path, mint))
    if hit and t - hit[0] < TTL_S:
        return hit[1]
    row = None
    try:
        con = ro(path)
        if con is not None:
            try:
                row = red(con, mint)
            finally:
                con.close()
    except Exception:  # noqa: BLE001 - the page then has no block
        row = None
    if row is not None and row["v"] != izracun.V:
        row = None
    if len(_C) > 5000:
        _C.clear()
    _C[(path, mint)] = (t, row)
    return row


# ---------- baza --------------------------------------------------------------------------------------------------------

def _potpis(fb_path):
    st = os.stat(fb_path)
    return f"{st.st_mtime_ns}:{st.st_size}"


def baza_osvjezi(con, fb_path, force=False):
    """Rebuild `baza` from the first-buyer file when that file changed since the last build (one scan of `rec`, one
    transaction). Returns the number of day rows written, 0 when nothing was due. The caller's `con` is the writer.
    Days are written without gaps from the first to the last, so a later look-up is a keyed read; rows are replaced
    in place (the file only grows: a token's finished week stays finished)."""
    sig = _potpis(fb_path)
    old = con.execute("SELECT value FROM meta WHERE key = 'fb'").fetchone()
    if not force and old and old[0] == sig:
        return 0
    f = sqlite3.connect(f"file:{fb_path}?mode=ro", uri=True, timeout=5)
    try:
        days = f.execute(
            "SELECT f / 86400, COUNT(*), SUM(dead), SUM(x2) FROM (SELECT MIN(fin_ts) f, MAX(dead) dead, MAX(x2) x2 "
            "FROM rec GROUP BY pool) GROUP BY 1 ORDER BY 1").fetchall()
    finally:
        f.close()
    rows, n = [], [0, 0, 0]
    by = {int(d): (a, b, c) for d, a, b, c in days}
    if by:
        for d in range(min(by), max(by) + 1):
            a, b, c = by.get(d, (0, 0, 0))
            n = [n[0] + int(a or 0), n[1] + int(b or 0), n[2] + int(c or 0)]
            rows.append((d, n[0], n[1], n[2]))
    with con:
        con.executemany("INSERT OR REPLACE INTO baza (day, n, dead, x2) VALUES (?,?,?,?)", rows)
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('fb', ?)", (sig,))
    return len(rows)


def zadnji_dan(pcon):
    """The last UTC day the base covers, or None without the table or without a row."""
    try:
        r = pcon.execute("SELECT MAX(day) FROM baza").fetchone()
    except sqlite3.Error:
        return None
    return None if not r or r[0] is None else int(r[0])


def _kum(pcon, day):
    """Cumulative (n, dead, x2) up to and including this UTC day: the row of the day, or of the last day before it."""
    r = pcon.execute("SELECT n, dead, x2 FROM baza WHERE day <= ? ORDER BY day DESC LIMIT 1", (int(day),)).fetchone()
    return (int(r[0]), int(r[1]), int(r[2])) if r else (0, 0, 0)


def baza_za(pcon, grad_ts, t0):
    """(n, dead, x2) of ALL measured tokens whose first week ended from the UTC day of `t0` (the earliest earlier
    token of this token's first buyers) to the day BEFORE the graduation day: never a day at or after graduation.
    None without the table or without a row."""
    try:
        if pcon.execute("SELECT 1 FROM baza LIMIT 1").fetchone() is None:
            return None
        hi = _kum(pcon, int(grad_ts) // DAY - 1)
        lo = _kum(pcon, int(t0) // DAY - 1)
    except sqlite3.Error:
        return None
    return hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]
