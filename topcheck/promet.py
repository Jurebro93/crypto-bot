"""Does the trading of a token look real (22.12.2026; vlasnik odobrio: značajke po uzoru na pobjednike, F4).

    ocijeni(pair, top, wash)   the verdict of one DexScreener pair, by the rules of topcheck/safety (never a second formula)
    zapisi(mint, pair, o)      the first verdict of a token per UTC day, with its price, into topcheck.db
    popuni(now)                the price about 24 h later for the verdicts that are due (one free DexScreener call)
    usporedi(path)             flagged against unflagged after 24 h: python3 -m topcheck.promet

Verdicts: "vrti" (the volume goes round), "stvaran" (enough trades and no sign of bots), "nejasno" (everything else;
the page then says nothing, the row is still kept as a group of its own).

The pair is ONE pool and has no wallets. Two cases are "nejasno" although a rule spoke or did not:
  * volume far over the liquidity AFTER a crash: the volume was traded while the pool was still full (22.12. sample of
    popular and freshly promoted tokens: all three turnover flags were on tokens down 71 to 99 %);
  * few trades, or no liquidity figure (a token still on its curve): "no sign of bots" there only means no data.
"""
import os
import sqlite3
import statistics
import threading
import time

from topcheck import safety, store

PAD_PCT = -50.0          # a fall this big in 1, 6 or 24 h: the liquidity of now does not explain the volume of before
DAY = 86400
KEEP_D, KEEP_N = 60, 20_000
ISHOD_OD, ISHOD_DO = 24 * 3600, 30 * 3600     # the later price is read this long after the verdict, or never
POPUNI_S = 600           # at most one outcome read in this many seconds
SCHEMA = """
CREATE TABLE IF NOT EXISTS promet_ocjena (
    token TEXT, dan TEXT, ts INTEGER, ocjena TEXT, vrsta TEXT, cijena REAL, mcap REAL, liq REAL, vol24 REAL,
    ts24 INTEGER, cijena24 REAL, liq24 REAL, PRIMARY KEY (token, dan));
CREATE INDEX IF NOT EXISTS promet_ocjena_ts ON promet_ocjena (ts);
"""


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _liq(pair):
    return _f(((pair or {}).get("liquidity") or {}).get("usd"))


def _pao(pair):
    ch = (pair or {}).get("priceChange") or {}
    return any((_f(ch.get(k)) or 0) <= PAD_PCT for k in ("h1", "h6", "h24"))


def ocijeni(pair, top=None, wash=None):
    """{"ocjena", "vrsta", "puta", "prosjek", "n24"} or None without a pair. top: the token's topcheck row, wash: the
    rug filter's wash score; both have seen trades we do not see here, so when one of them warns, the answer is never
    "stvaran"."""
    if not pair:
        return None
    st, vrsta, _text = safety.pair_volume(pair)
    liq = _liq(pair) or 0.0
    b1, s1, v1 = safety._window(pair, "h1")
    b24, s24, v24 = safety._window(pair, "h24")
    n1, n24 = b1 + s1, b24 + s24
    out = {"ocjena": "nejasno", "vrsta": vrsta, "n24": n24, "puta": None, "prosjek": v1 / n1 if n1 else None}
    if vrsta in ("sat", "dan"):
        out["puta"] = (v1 if vrsta == "sat" else v24) / liq
        if _pao(pair):
            out["vrsta"] = vrsta + "_pad"
            return out
    if st == "warn":
        out["ocjena"] = "vrti"
        return out
    drugi = (((top or {}).get("safety") or {}).get("checks") or {}).get("volumen") or [None]
    if drugi[0] in ("warn", "fail") or (_f(wash) or 0) >= safety.WASH_WARN:
        out["vrsta"] = "druga_provjera"
    elif st == "ok" and liq > 0 and n1 >= safety.WASH_MIN_TRADES and n24 >= safety.MIN_TRADERS_TX:
        out["ocjena"] = "stvaran"
    return out


# ---------- the record: what we said and what the price did a day later --------------------------------------------

def _con(path=None):
    """A short-waiting writer, or None while topcheck.db does not exist (start.sh makes it): run_top.py owns that file
    and a page view must neither create it nor hold it up."""
    p = path or store.DB
    if not os.path.exists(p):
        return None
    con = sqlite3.connect(p, timeout=0.5)
    try:
        con.executescript(SCHEMA)
    except sqlite3.Error:
        con.close()
        raise
    return con


def zapisi(mint, pair, o, now=None, path=None):
    """True when a new row was written: the first verdict of the token this UTC day, as it was shown."""
    now = int(now or time.time())
    cijena = _f((pair or {}).get("priceUsd"))
    if not o or not cijena:
        return False
    con = _con(path)
    if con is None:
        return False
    try:
        with con:
            n = con.execute(
                "INSERT OR IGNORE INTO promet_ocjena (token, dan, ts, ocjena, vrsta, cijena, mcap, liq, vol24) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (mint, time.strftime("%Y-%m-%d", time.gmtime(now)), now, o["ocjena"], o["vrsta"], cijena,
                 _f(pair.get("marketCap") or pair.get("fdv")), _liq(pair), safety._window(pair, "h24")[2])).rowcount
            if n:
                con.execute("DELETE FROM promet_ocjena WHERE ts < ?", (now - KEEP_D * DAY,))
                con.execute("DELETE FROM promet_ocjena WHERE rowid IN (SELECT rowid FROM promet_ocjena "
                            "ORDER BY ts DESC LIMIT -1 OFFSET ?)", (KEEP_N,))
        return bool(n)
    finally:
        con.close()


def popuni(now=None, path=None, dohvat=None):
    """Read the price of at most 30 verdicts that are 24 to 30 h old. A token without a pair any more is written with
    an empty price (it is an outcome too). Returns rows written."""
    now = int(now or time.time())
    con = _con(path)
    if con is None:
        return 0
    try:
        red = con.execute("SELECT token, dan FROM promet_ocjena WHERE ts24 IS NULL AND ts BETWEEN ? AND ? ORDER BY ts "
                          "LIMIT 30", (now - ISHOD_DO, now - ISHOD_OD)).fetchall()
        if not red:
            return 0
        if dohvat is None:
            from dexscreener import client
            dohvat = client.tokens
        naj = {}
        for p in dohvat("solana", list(dict.fromkeys(t for t, _ in red))) or []:
            a = (p.get("baseToken") or {}).get("address")
            if a not in naj or (_liq(p) or 0) > (_liq(naj[a]) or 0):
                naj[a] = p
        if not naj:              # an empty answer for all of them is a failed read, not thirty dead tokens
            return 0
        with con:
            for t, dan in red:
                p = naj.get(t)
                con.execute("UPDATE promet_ocjena SET ts24=?, cijena24=?, liq24=? WHERE token=? AND dan=?",
                            (now, _f((p or {}).get("priceUsd")), _liq(p), t, dan))
        return len(red)
    finally:
        con.close()


_LOCK = threading.Lock()
_VIDEN = {}              # token -> UTC day already handed to the writer
_ZADNJE = [0.0]


def _posao(mint, pair, o, now, ishodi):
    try:
        if o:
            zapisi(mint, pair, o, now)
        if ishodi:
            popuni(now)
    except Exception as e:  # noqa: BLE001 - bookkeeping only
        print(f"promet: {type(e).__name__}: {e}"[:200], flush=True)


def zabiljezi(mint, pair, o, now=None):
    """From a page view: hand the verdict to a background thread, once per token and day. The page never waits."""
    now = now or time.time()
    dan = int(now // DAY)
    if not os.path.exists(store.DB):
        return None
    with _LOCK:
        novo = _VIDEN.get(mint) != dan
        ishodi = now - _ZADNJE[0] >= POPUNI_S
        if not novo and not ishodi:
            return None
        if len(_VIDEN) > 5000:
            _VIDEN.clear()
        _VIDEN[mint] = dan
        if ishodi:
            _ZADNJE[0] = now
    t = threading.Thread(target=_posao, args=(mint, pair, o if novo else None, now, ishodi), daemon=True)
    t.start()
    return t


def usporedi(path=None):
    """{verdict: {"n", "nestalo", "medijan", "pola"}} of rows with a later reading: median price change, share of
    tokens that lost half of the price or have no pair any more."""
    p = path or store.DB
    if not os.path.exists(p):
        return {}
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
    try:
        red = con.execute("SELECT ocjena, cijena, cijena24 FROM promet_ocjena WHERE ts24 IS NOT NULL").fetchall()
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    out = {}
    for oc in sorted({r[0] for r in red}):
        x = [(b / a - 1) if b else None for o, a, b in red if o == oc and a]
        if not x:
            continue
        ima = [v for v in x if v is not None]
        out[oc] = {"n": len(x), "nestalo": len(x) - len(ima), "medijan": statistics.median(ima) if ima else None,
                   "pola": sum(v is None or v <= -0.5 for v in x) / len(x)}
    return out


if __name__ == "__main__":
    for k, v in usporedi().items():
        print(k, v)
