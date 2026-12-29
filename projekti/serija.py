"""The price of every project day by day (28.12.): what the chart, "where it stands" and the forecast read. One row a finished UTC day.

    serija (id, dan, px, mc, vol)   in projekti.db. id = the card's id, or "btc" for Bitcoin (BTC below). dan = the UTC day that CLOSED at
                                    px: the source's point at 00:00 UTC of the next day. mc = $ of all tokens on the market, vol = $ traded in
                                    those 24 hours; either may be None, px never is.

projekti/posao.py asks for the whole past of a coin at once, every day (up to DANA), and replaces what is stored day by day: the source corrects older days,
so nothing is repaired by hand. A day or a value the answer does not have stays as it was stored; nothing is deleted. Numbers of this table are drawn on pages with
the credit the licence asks for; they never go out through our own API or an export.

    niz(id)      [(dan, px, mc, vol)] from the oldest day on, [] when there is none
    cijene()     {id: [(dan, px)]} of Bitcoin and of every project in one read
    na_dan(dan)  {id: px} at the end of one day
    svjez(id)    is the last stored day yesterday or the day before
    upisi(con, id, redovi)   stores one answer (procitaj); raises ValueError instead of storing something strange
"""
import datetime as dt
import math
import time

from projekti import podaci as P

BTC = {"id": "btc", "cg": "bitcoin", "simbol": "BTC"}
DANA, DANA_MALO = 730, 365      # as far back as the plan allows; the second when the first is refused
NAJMANJE = 7                    # an answer with fewer finished days is not an answer
DODATNIH = 20                   # coins of the macro page without a card, at most: each is one call a day
SKOK = 2.0                      # the stored and the new price of the same days may not differ by this factor: it is another coin

SCHEMA = """
CREATE TABLE IF NOT EXISTS serija (id TEXT, dan TEXT, px REAL NOT NULL, mc REAL, vol REAL, PRIMARY KEY (id, dan)) WITHOUT ROWID;
"""


def dodatni(path=None):
    """The coins of the macro page's table without a card of their own (makrosit/top30cg.py), as {"id", "cg", "simbol"}: one more call a day each."""
    from makrosit import top30cg
    return [{"id": "cg:" + cg, "cg": cg, "simbol": s} for cg, s in top30cg.popis(path) if top30cg.serija_id(cg) == "cg:" + cg][:DODATNIH]


def _dan(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat()


def _broj(v):
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0
    return float(v) if ok else None


def procitaj(d):
    """[(dan, px, mc, vol)] of one /coins/{id}/market_chart answer with interval=daily, finished days only. The point of this moment, which
    the source adds at the end, is not at midnight and is left out. Raises on a strange form."""
    if not isinstance(d, dict) or not isinstance(d.get("prices"), list):
        raise ValueError("čudan oblik")
    out = {}
    for polje, mjesto in (("prices", 0), ("market_caps", 1), ("total_volumes", 2)):
        for t in d.get(polje) or []:
            if not (isinstance(t, (list, tuple)) and len(t) == 2 and isinstance(t[0], (int, float))):
                raise ValueError("čudan redak")
            ts = t[0] / 1000
            if round(ts / P.D) * P.D - 300 <= ts <= round(ts / P.D) * P.D + 300:
                out.setdefault(_dan(round(ts / P.D) * P.D - P.D), [None, None, None])[mjesto] = _broj(t[1])
    red = [(dan, *v) for dan, v in sorted(out.items()) if v[0]]
    if len(red) < NAJMANJE:
        raise ValueError("premalo dana")
    return red


def upisi(con, id, redovi):
    """Writes the days of the answer over the stored ones, the others stay; the number of rows written. An answer that ends before what is stored, or whose
    prices are not those of the same coin, is refused."""
    prvi, zadnji = redovi[0][0], redovi[-1][0]
    staro = dict(con.execute("SELECT dan, px FROM serija WHERE id=? AND dan>=?", (id, prvi)).fetchall())
    if staro and max(staro) > zadnji:
        raise ValueError("starije od spremljenog")
    omjeri = sorted(r[1] / staro[r[0]] for r in redovi if staro.get(r[0]))
    if omjeri and not 1 / SKOK < omjeri[len(omjeri) // 2] < SKOK:
        raise ValueError("nije isti token")
    con.executemany("INSERT INTO serija VALUES (?,?,?,?,?) ON CONFLICT(id, dan) DO UPDATE SET px=excluded.px, mc=COALESCE(excluded.mc, mc), vol=COALESCE(excluded.vol, vol)",
                    [(id, *r) for r in redovi])
    return len(redovi)


def niz(id, now=None, path=None):
    """The stored days of one coin that are over, the oldest first."""
    danas = _dan(now or time.time())
    return [(r["dan"], r["px"], r["mc"], r["vol"]) for r in P._redci("SELECT dan, px, mc, vol FROM serija WHERE id=? AND dan<? ORDER BY dan", (id, danas), path)]


def cijene(now=None, path=None):
    """Of Bitcoin and of every project the prices of the stored days that are over, the oldest first; {} when they cannot be read. The coins of the macro page
    without a card (dodatni) stand in the same table and are none of them: they have neither a name of ours nor a page."""
    out, nasi = {}, {BTC["id"], *(k["id"] for k in P.kartoni())}
    for r in P._redci("SELECT id, dan, px FROM serija WHERE dan<? ORDER BY id, dan", (_dan(now or time.time()),), path):
        if r["id"] in nasi:
            out.setdefault(r["id"], []).append((r["dan"], r["px"]))
    return out


def na_dan(dan, path=None):
    return {r["id"]: r["px"] for r in P._redci("SELECT id, px FROM serija WHERE dan=?", (dan,), path)}


def svjez(id, now=None, path=None):
    now = now or time.time()
    r = P._redci("SELECT MAX(dan) m FROM serija WHERE id=?", (id,), path)
    return bool(r and r[0]["m"]) and r[0]["m"] >= _dan(now - 2 * P.D)
