"""Closed public pages of tokens that look staged (25.12.2026., vlasnik: "Njih treba kompletno izbaciti sa stranice").

A token the health rule finds unhealthy (kvaliteta/zdravlje.javno_svi) has no public page: every address of its own
(TEMPLATES below, both languages) answers 410 Gone like an unlisted Telegram channel (ui/public.route), and is in no
sitemap and no list. Nothing is deleted: the pages come back by themselves when the token passes the check again. The
app's /token/<address> page stays, with its warning (a person checking a scam needs it).

    closed()            {slug} closed now, old slugs included; read at most once per TTL_S. Never raises
    slug_of(path)       the coin slug of a per-coin public address, or None
    is_closed(path)     True for an address that answers 410
"""
import re
import sqlite3
import time

TTL_S = 60
PONOVI_S = 5
_C = {}
TEMPLATES = ("/coin/{s}", "/hr/coin/{s}", "/coin/{s}/price-prediction", "/hr/coin/{s}/prognoza",
             "/how-to-buy/{s}", "/hr/kako-kupiti/{s}", "/rug-check/{s}", "/hr/provjera/{s}")
_RX = [re.compile(re.escape(t).replace(re.escape("{s}"), "([^/]+)")) for t in TEMPLATES]


def slug_of(path):
    p = (path or "").rstrip("/")
    for rx in _RX:
        m = rx.fullmatch(p)
        if m:
            return m.group(1)
    return None


def _load(lose):
    """(slugs, was everything read)."""
    from tokenstranice import store as TS
    from ui import coins as K
    out, tudji, ok = set(), set(), True
    con = K._ro(K.DB)
    if con is not None:
        try:
            for m, s in con.execute("SELECT mint, slug FROM coins WHERE slug IS NOT NULL"):
                (out if m in lose else tudji).add(s)
        except sqlite3.Error as e:
            ok = ok and "no such table" in str(e)
        finally:
            con.close()
    con = TS.ro()
    if con is not None:
        ms = sorted(lose)
        try:
            for i in range(0, len(ms), 400):
                part = ms[i:i + 400]
                q = ",".join("?" * len(part))
                for table in ("pages", "slugs"):   # slugs: every slug the token ever had
                    out |= {s for (s,) in con.execute(f"SELECT slug FROM {table} WHERE mint IN ({q})", part) if s}
        except sqlite3.Error as e:
            ok = ok and "no such table" in str(e)
        finally:
            con.close()
    return frozenset(out - tudji), ok   # a slug a healthy listed coin uses now is that coin's page


def closed(now=None):
    now = now or time.time()
    try:
        from kvaliteta import zdravlje
        from tokenstranice import store as TS
        from ui import coins as K
        key = (K.DB, TS.db_path() if hasattr(TS, "db_path") else None)
        do, got = _C.get(key, (0, frozenset()))
        if now < do:
            return got
        lose, ok = zdravlje.javno_svi(timeout=zdravlje.ULAZ_S)
        novo, ok2 = _load(lose) if lose else (frozenset(), True)
        if ok and ok2:
            got, do = novo, now + TTL_S
        else:                          # a store is being written: the last known pages stay closed, asked again soon
            got, do = got | novo, now + PONOVI_S
        _C.clear()
        _C[key] = (do, got)
        return got
    except Exception as e:  # noqa: BLE001 - the pages stay open when the rule cannot be read
        print(f"zatvoreno: {type(e).__name__}: {e}"[:200], flush=True)
        return frozenset()


def is_closed(path):
    s = slug_of(path)
    return bool(s) and s in closed()
