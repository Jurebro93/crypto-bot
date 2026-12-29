"""What the pages read about liquidations: the accounts' claims out of likvidacije.db (posao.py), put together by slozi.py and tvrdnje.py. No network.

likvidacije.db
    objave       every post that was paid for, with or without a fact (id, account, time, is it an answer to somebody, its text): never bought or read twice.
                 The text is for reading it again with better rules; no page shows it
    cinjenice    what citaj.py took out of them; one row a fact
    prolazi      every pass of the job: when, did it bring an answer, how many posts, what it cost, from when on its posts were read (od)
    racuni       when an account was last asked
pocetak.json     the facts of 1 to 28 December 2026, without any text: the start of the history. Read beside the database, so a page is right from the first
                 minute; a post that is in both counts once.
The prices are the hourly closes the app reads through its CoinGecko plan (makroinf.db, table px) and, for an hour that has none there, the price it bought in that
hour (market.db, kupljene()); where one of them stands on a page, the licence credit stands with it. Never an exchange's own price.
"""
import datetime as dt
import json
import os
import sqlite3
import time

from likvidacije import slozi, tvrdnje

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVDJE = os.path.dirname(os.path.abspath(__file__))
D = 86400
STUPCI = ("id", "racun", "ts", "vrsta", "usd", "strana", "prozor", "coin", "od", "do", "burza", "odgovor")
COINI = {"BTC": "bitcoin", "ETH": "ethereum"}
CIJENA_DANA = 400            # hourly prices older than this are not read. Long on purpose: a claim is checked against the prices after its post, and the rule
                             # of ui/zakljucci wants 20 separate weeks, so with 120 days (17 weeks) our check could never have come to an answer
CACHE_S = 300
STARO_D = 2                  # the newest post is older than this many days: the page says from when it is

SCHEMA = """
CREATE TABLE IF NOT EXISTS objave (id TEXT PRIMARY KEY, racun TEXT, ts INTEGER, odgovor INTEGER, tekst TEXT, procitano INTEGER);
CREATE TABLE IF NOT EXISTS cinjenice (id TEXT, racun TEXT, ts INTEGER, vrsta TEXT, usd REAL, strana TEXT, prozor REAL, coin TEXT, od REAL, "do" REAL, burza TEXT, odgovor INTEGER,
  PRIMARY KEY (id, vrsta, coin, strana, prozor, od));
CREATE INDEX IF NOT EXISTS cinjenice_ts ON cinjenice (ts);
CREATE TABLE IF NOT EXISTS prolazi (ts INTEGER PRIMARY KEY, dan TEXT, ok INTEGER, objava INTEGER, novih INTEGER, usd REAL, greska TEXT, od INTEGER);
CREATE TABLE IF NOT EXISTS racuni (racun TEXT PRIMARY KEY, prvi INTEGER, pitan INTEGER);
"""
_K = {"kljuc": None, "t": 0.0, "v": None}
_P = {"v": None}


def db_path():
    if os.environ.get("LIKVIDACIJE_DB"):
        return os.environ["LIKVIDACIJE_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "likvidacije.db")


def postavke():
    """racuni.json: the accounts, the words, the limits."""
    with open(os.path.join(OVDJE, "racuni.json"), encoding="utf-8") as f:
        return json.load(f)


def spoji(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    return con


def pocetak():
    """The facts of December 2026 (pocetak.json). Read once per process; do not change what comes back."""
    if _P["v"] is None:
        try:
            with open(os.path.join(OVDJE, "pocetak.json"), encoding="utf-8") as f:
                d = json.load(f)
            _P["v"] = [dict(zip(d["stupci"], r)) for r in d["redci"]]
        except (OSError, ValueError, KeyError) as e:
            print(f"likvidacije: početak nije pročitan ({type(e).__name__})", flush=True)
            _P["v"] = []
    return _P["v"]


def _redci(path, sql, args=()):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return []
    con = None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []
    finally:
        if con:
            con.close()


def _kljuc(r):
    return r["id"], r["vrsta"], r["coin"], r["strana"] or "", round(r["prozor"] or 0, 3), r["od"] or 0


def cinjenice(od_ts=0, path=None, s_pocetkom=True):
    """The facts since od_ts, oldest first: the database and the start of the history, each fact once."""
    stupci = ", ".join(f'"{x}"' for x in STUPCI)
    baza = [dict(zip(STUPCI, r)) for r in _redci(path or db_path(), f"SELECT {stupci} FROM cinjenice WHERE ts >= ?", (int(od_ts),))]
    for r in baza:
        r["strana"] = r["strana"] or None
    ima = {_kljuc(r) for r in baza}
    if s_pocetkom:
        baza += [dict(r) for r in pocetak() if r["ts"] >= od_ts and _kljuc(r) not in ima]
    cfg = postavke()
    isti, van = {h.lower(): g[0].lower() for g in cfg["isti_glas"] for h in g}, {h.lower() for h in cfg.get("ne_broji") or ()}
    baza = [r for r in baza if r["racun"].lower() not in van]
    for r in baza:
        r["glas"] = isti.get(r["racun"].lower(), r["racun"].lower())
    return sorted(baza, key=lambda r: (r["ts"], r["id"]))


def citano(prolazi):
    """[(from, to)] the times whose posts were read: the start of the history, then every good pass. prolazi: [(from, when)] of the good passes."""
    od = int(dt.datetime.fromisoformat(postavke()["popis_od"]).replace(tzinfo=slozi.ZG).timestamp())
    return [(od, max((r["ts"] for r in pocetak()), default=od))] + sorted(prolazi)


def cijene_path():
    try:
        from makroinf import store
        return store.db_path()
    except Exception:  # noqa: BLE001 - without that database there is no price, the first chart does not need one
        return None


def kupljene(od):
    """{asset: [(ts, usd)]}: the hours the app has bought since `od` (market/cijene.py, one call an hour for four coins); {} when that job has not run. The time is the start of
    the hour, the price was read up to 59 minutes later. So they are only read here and never written into px: there the measuring of the influencers' calls (makroinf/prices.py)
    would take the price of 18:40 for a post of 18:00. For our check a level that the price passed between a post and that reading is left out, not counted as reached: it gets
    stricter by it, never kinder. Whoever takes the first price from a moment on, in cijene() too, gets one up to an hour later than CoinGecko's own point, never one from
    before that moment."""
    from market import cijene as MC, store as MS
    con = MS.ro()
    if con is None:
        return {}
    try:
        return {a: MC.niz(con, c.lower(), "cg", int(od)) for c, a in COINI.items()}
    except sqlite3.Error:                      # no such table yet
        return {}
    finally:
        con.close()


def _po_satu(tocne, kup=()):
    """One price an hour, and the newest one as it is. px can hold two of an hour: CoinGecko's own point, some seconds after the full hour, and the moment of a call: the first is
    taken. An hour that has none of them gets the bought one. tvrdnje.py counts rows as hours: with two of them our check of the claims would lean by up to 4 of 100 to one side, by
    the minute at which the app reads (measured 28.12.; 5 is its smallest finding)."""
    po = {}
    for ts, p in list(tocne) + list(kup):
        po.setdefault(ts // 3600, (ts, p))
    out = [po[h] for h in sorted(po)]
    zadnja = max([*tocne[-1:], *kup[-1:]], default=None)
    return out + ([zadnja] if zadnja and out[-1][0] < zadnja[0] else [])


def cijene(now=None, path=None):
    """{"BTC": [(ts, close)], "ETH": [...]}: the hourly closes, oldest first, one an hour."""
    now = now or time.time()
    od, po = int(now - CIJENA_DANA * D), {a: [] for a in COINI.values()}
    for a, ts, p in _redci(path or cijene_path(), "SELECT asset, ts, close FROM px WHERE res='h' AND asset IN (?,?) AND ts BETWEEN ? AND ? ORDER BY ts", (*COINI.values(), od, int(now))):
        if p and p > 0:
            po[a].append((ts, p))
    kup = kupljene(od)
    return {c: _po_satu(po[a], [(t, p) for t, p in kup.get(a, ()) if t <= now]) for c, a in COINI.items()}


def slozi_sve(cinj, cij, now, procitano=None):
    """Everything the two charts say, from the facts, the prices and the times that were read (citano()). staro: the newest fact is older than STARO_D days,
    or a whole day has passed since the posts were last read."""
    objave = [r["ts"] for r in cinj if r["ts"] <= now]
    kraj = max((b for _a, b in procitano or []), default=now)
    dd = slozi.dani(cinj, now, citano=procitano)
    return {"now": int(now), "dani": dd, "pregled": slozi.pregled(dd), "ljestvice": {c: slozi.ljestvica(cinj, cij.get(c) or [], now, c) for c in COINI},
            "provjera": tvrdnje.provjera(tvrdnje.slucajevi([r for r in cinj if r["ts"] <= now], cij)), "razina": sum(1 for r in cinj if r["vrsta"] == "razina" and r["ts"] <= now),
            "zadnja": max(objave, default=None), "staro": bool(objave) and (now - max(objave) > STARO_D * D or slozi.dan(kraj) < slozi.dan(now - D))}


def _verzija(p):
    try:
        st = os.stat(p)
        return st.st_mtime_ns, st.st_size
    except (OSError, TypeError):
        return None


def ucitaj(now=None, s_cijenom=True):
    """slozi_sve() of what is stored; kept CACHE_S in memory, or until one of the two databases changes (a price bought meanwhile waits those few minutes). None only when it cannot
    be put together.
    s_cijenom=False: without the prices, for a place where CoinGecko's may not stand (makrosit/izvori.json): the page then says that there is no price."""
    now = now or time.time()
    p, c = db_path(), cijene_path()
    kljuc = (p, _verzija(p), c, _verzija(c), s_cijenom)
    if _K["v"] is not None and _K["kljuc"] == kljuc and time.monotonic() - _K["t"] < CACHE_S and slozi.dan(_K["v"]["now"]) == slozi.dan(now):
        return _K["v"]
    try:
        v = slozi_sve(cinjenice(path=p), cijene(now, c) if s_cijenom else {}, now, citano(_redci(p, "SELECT od, ts FROM prolazi WHERE ok = 1")))
    except Exception as e:  # noqa: BLE001 - the charts never take a page down
        print(f"likvidacije: {type(e).__name__}: {e}"[:200], flush=True)
        return None
    _K.update(kljuc=kljuc, t=time.monotonic(), v=v)
    return v
