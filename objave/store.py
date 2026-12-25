"""objave.db (OBJAVE_DB, else DATA_DIR/objave.db, else the repo folder): the drafts. Rows are never deleted.

    nacrt   one row per draft: kind, key (the same key = the same fact), the token it names (NULL = none), the numbers it was
            written from (JSON), the link, until when it may be shown, and its state: novo | kopirano | odbaceno
Writers: the daily job (posao.py) and the owner's two buttons (ui/objavestr.post)."""
import json
import os
import sqlite3
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOVO, KOPIRANO, ODBACENO = STANJA = ("novo", "kopirano", "odbaceno")
SCHEMA = """
CREATE TABLE IF NOT EXISTS nacrt (id INTEGER PRIMARY KEY, ts INTEGER, dan TEXT, vrsta TEXT, kljuc TEXT, mint TEXT, d TEXT,
    slug TEXT, istek INTEGER, stanje TEXT NOT NULL DEFAULT 'novo', stanje_ts INTEGER);
CREATE INDEX IF NOT EXISTS nacrt_kljuc ON nacrt (kljuc, ts);
CREATE INDEX IF NOT EXISTS nacrt_istek ON nacrt (istek);
"""
STUPCI = ("id", "ts", "dan", "vrsta", "kljuc", "mint", "d", "slug", "istek", "stanje", "stanje_ts")


def db_path():
    if os.environ.get("OBJAVE_DB"):
        return os.environ["OBJAVE_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "objave.db")


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=10)
    con.executescript(SCHEMA)
    return con


def ro(path=None):
    path = path or db_path()
    if not os.path.exists(path) or not os.path.getsize(path):
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)


def _red(r):
    x = dict(zip(STUPCI, r))
    x["d"] = json.loads(x["d"] or "{}")
    return x


def otvoreni(con, now):
    """The drafts the page may show: not dismissed, not past their time; the newest first."""
    return [_red(r) for r in con.execute(f"SELECT {', '.join(STUPCI)} FROM nacrt WHERE istek > ? AND stanje != ? ORDER BY ts DESC, id DESC",
                                         (int(now), ODBACENO))]


def dodaj(con, k, now, dan):
    con.execute("INSERT INTO nacrt (ts, dan, vrsta, kljuc, mint, d, slug, istek) VALUES (?,?,?,?,?,?,?,?)",
                (int(now), dan, k["vrsta"], k["kljuc"], k.get("mint"), json.dumps(k["d"], ensure_ascii=False), k.get("slug"), int(k["istek"])))


def oznaci(id_, stanje, now=None, path=None):
    """The owner's button. A dismissed draft stays dismissed. False when there is no such draft."""
    if stanje not in (KOPIRANO, ODBACENO):
        return False
    con = connect(path)
    try:
        n = con.execute("UPDATE nacrt SET stanje=?, stanje_ts=? WHERE id=? AND stanje != ?",
                        (stanje, int(now or time.time()), int(id_), ODBACENO)).rowcount
        con.commit()
        return n > 0
    finally:
        con.close()
