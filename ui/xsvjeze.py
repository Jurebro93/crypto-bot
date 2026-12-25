"""How fresh the posts from X are, in one place, and the dated sentence the pages show while new ones do not arrive
(25.12.2026.: reading stopped on 19.12. and the pages still said "live" and "every day").

  stanje(vrsta)            {"citano", "objava", "staro", "neobradeno"} for "influenceri" (kol.db) or "makro"
                           (makroinf.db): the last SUCCESSFUL read, the newest post it brought, is it too old
  napomena(vrsta, jezik)   the sentence for the page, "" while everything is fresh or nothing is known
  hint(vrsta)              the same as a grey line of the app (Croatian; ui/i18n translates it)
  dojava(con)              did a push of an influencer's post really arrive in the last 24 h (True / False / None)

The last read comes from the data, never from a switch, so the sentence disappears by itself after the first good read.
Not looked at on purpose: searches 'timeline_tw' (written also when every request failed) and the newest call of any
source (another reader adds a few calls a day, which would look fresh). Only the standard library: ops/health imports it.
"""
import os
import sqlite3
import threading
import time

STARO_S = {"influenceri": 6 * 3600, "makro": 30 * 3600}
TTL_S = 60
DOJAVA_S = 24 * 3600
_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_CACHE, _LOCK = {}, threading.Lock()
NISTA = {"citano": None, "objava": None, "staro": False, "neobradeno": False}

TXT = {
    "hr": {"staro": "Zadnje objave s X-a: {d} Nove trenutačno ne stižu, pa su podaci stari.",
           "neobradeno": "Nove objave s X-a stižu, ali još nisu obrađene. Zadnje obrađene: {d}"},
    "en": {"staro": "Latest posts from X: {d}. New ones are not arriving right now, so this data is old.",
           "neobradeno": "New posts from X are arriving but are not processed yet. Latest processed: {d}."},
}


def _path(vrsta):
    if vrsta == "makro":
        from makroinf import store
        return store.db_path()
    from kol import store
    return store.DB


def _one(con, sql, args=()):
    try:
        r = con.execute(sql, args).fetchone()
        return int(float(r[0])) if r and r[0] else None
    except (sqlite3.Error, TypeError, ValueError):
        return None


# posts the model really judged; the word filter and the giving up after failed tries stamp cls_ts without it
_OCIJENJENE = "FROM tweets WHERE cls_ts IS NOT NULL AND kw = 1 AND COALESCE(cls_v, '') NOT IN ('predfiltar', 'propusteno')"


def _procitaj(vrsta, p):
    """(last good read, newest post, (when a post was last judged, the newest judged post) or None)."""
    if not p or not os.path.exists(p) or not os.path.getsize(p):
        return None, None, None
    try:
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None, None, None
    try:
        if vrsta == "makro":
            return (_one(con, "SELECT MAX(ts) FROM daily_fetch"), _one(con, "SELECT MAX(ts) FROM tweets"),
                    (_one(con, f"SELECT cls_ts {_OCIJENJENE} ORDER BY cls_ts DESC LIMIT 1"),
                     _one(con, f"SELECT ts {_OCIJENJENE} ORDER BY ts DESC LIMIT 1")))
        return (_one(con, "SELECT MAX(last_ts) FROM searches WHERE target >= 'tl:' AND target < 'tl;'"),
                _one(con, "SELECT ts FROM calls WHERE source = 'kol_timeline' ORDER BY ts DESC LIMIT 1"), None)
    finally:
        con.close()


def stanje(vrsta, now=None, path=None):
    """Never raises. No database or no read yet = nothing is known = not stale (no sentence). neobradeno: macro posts
    arrive again, but the model judged none for too long (the mood is made of judged posts); obradeno: the newest post
    it judged."""
    try:
        p = path or _path(vrsta)
        t = now or time.time()
        with _LOCK:
            hit = _CACHE.get((vrsta, p))
        if hit and 0 <= time.time() - hit[0] < TTL_S:
            c, o, cls = hit[1]
        else:
            c, o, cls = _procitaj(vrsta, p)
            with _LOCK:
                _CACHE[(vrsta, p)] = (time.time(), (c, o, cls))
        if not c:
            return dict(NISTA)
        lim = STARO_S[vrsta]
        cls, zadnja = cls or (None, None)
        staro = t - c > lim
        return {"citano": c, "objava": o or c, "staro": staro,
                "neobradeno": bool(not staro and cls and t - cls > lim), "obradeno": min(cls, zadnja) if cls else None}
    except Exception as e:  # noqa: BLE001 - a note never costs the page
        print(f"xsvjeze: {vrsta}: {type(e).__name__}: {e}"[:200], flush=True)
        return dict(NISTA)


def dan(ts, jezik="hr"):
    """"19.12." / "19 Dec", the day in Zagreb."""
    try:
        import datetime
        from zoneinfo import ZoneInfo
        d = datetime.datetime.fromtimestamp(int(ts), ZoneInfo("Europe/Zagreb"))
        day, mon = d.day, d.month
    except Exception:  # noqa: BLE001 - no time zone data: UTC
        tm = time.gmtime(int(ts))
        day, mon = tm.tm_mday, tm.tm_mon
    return f"{day} {_MON[mon - 1]}" if jezik == "en" else f"{day}.{mon}."


def za_sada(vrsta, now=None):
    """False while nothing may be said about today from these posts (none arrive, or none are processed)."""
    s = stanje(vrsta, now)
    return not (s["staro"] or s["neobradeno"])


def od_kad(vrsta, jezik="hr", now=None):
    """The day of the newest post we have while the source is stale, else None: for a sentence of the page's own."""
    s = stanje(vrsta, now)
    return dan(s["objava"], jezik) if s["staro"] else None


def napomena(vrsta, jezik="hr", now=None, wrap=None):
    s = stanje(vrsta, now)
    key = "staro" if s["staro"] else "neobradeno" if s["neobradeno"] else None
    if not key:
        return ""
    d = dan(s["objava"] if key == "staro" else s["obradeno"], jezik)
    return TXT["en" if jezik == "en" else "hr"][key].format(d=wrap(d) if wrap else d)


def datum(ts):
    """A date inside an app sentence: translate=no, so ui/i18n looks the sentence up as one entry on any day."""
    return f"<span translate=no>{dan(ts)}</span>"


def hint(vrsta, now=None):
    n = napomena(vrsta, "hr", now, wrap=lambda d: f"<span translate=no>{d}</span>")
    return f'<p class="ms-hint x-staro">{n}</p>' if n else ""


def dojava(con, now=None):
    """True when a pushed post (webhook or the older channel) was stored in the last 24 h, False when none was, None when
    this database cannot say. Only then may an account be shown as followed the moment it posts."""
    try:
        return con.execute("SELECT 1 FROM calls WHERE ts >= ? AND source IN ('x_hook', 'webhook') LIMIT 1",
                           (int((now or time.time()) - DOJAVA_S),)).fetchone() is not None
    except sqlite3.Error:
        return None


def objave_moci(now=None, path=None):
    """The newest post behind the call power on larger tokens (veliki/moc: its own search + the macro posts), or None
    while it is under 30 h old or unknown."""
    try:
        from veliki import moc
        mp, xp = moc.db_path(path), _path("makro")
        with _LOCK:
            hit = _CACHE.get(("moc", mp, xp))
        if hit and 0 <= time.time() - hit[0] < TTL_S:
            best = hit[1]
        else:
            ts = []
            for p, tab in ((mp, "posts"), (xp, "tweets")):
                if p and os.path.exists(p) and os.path.getsize(p):
                    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
                    try:
                        ts.append(_one(con, f"SELECT MAX(ts) FROM {tab}"))
                    finally:
                        con.close()
            best = max((t for t in ts if t), default=None)
            with _LOCK:
                _CACHE[("moc", mp, xp)] = (time.time(), best)
        return best if best and (now or time.time()) - best > STARO_S["makro"] else None
    except Exception:  # noqa: BLE001
        return None
