"""silom.db as the pages read it, and what they say of it. No network, never raises, opens the file read-only; posao.py is the only writer. Sums only: no account and
no address, anywhere. While the switch is off (config.json) the reader answers as if nothing were stored, but to who asks for the preview of the new look.

    sila_h   one row a coin and hour (sat = its start, UTC): $ of the bets on a rise (rast) and on a fall (pad) the exchange closed by force, closings, accounts;
             promet = all trading of that hour in $ and px = its last price, both from the exchange's own hourly candles. Those go back 5,000 hours, so before 3 June
             2026 both are None, and so are they for SVE, all coins together; the past has the price of Bitcoin only, read by the first look (posao.cijene)
    puca_d   one row a day, coin and step: the open bets just after midnight UTC, by the price at which the exchange would close them. px = the price then, korak = one per
             cent of it (citaj.py), $ and accounts of the bets on a rise and on a fall that break there, naj = $ of the largest single one
    prolaz   when a day was last asked for, how many bytes that took, what went wrong (None: nothing); 'pocetak' = the past is in
A day is one UTC day. pocetak.json.gz holds the past, 28 July 2025 to 20 December 2026 (povijest.py), without a price: the repository is public.
"""
import gzip
import json
import os
import sqlite3
import time
from statistics import median

from makrosit.kitovi import PROJEKTI_COINS
from silom import prikaz

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POCETAK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pocetak.json.gz")
H, D = 3600, 86400
COIN = "BTC"                      # what the page speaks of; the others are kept for later questions
COINI, SVE = (COIN, *PROJEKTI_COINS), "sve"         # the projects of the app as this exchange names them
KORAKA = 15                       # steps kept on each side of the price
DANA, PROZOR = 30, 3              # what a page looks at: the last 30 days of what we have, and the three of them in a row with the most closed
VELIK_SAT = 5                     # an hour with so many of 100 dollars closed by force is a large one: 75 of 201 days had one (3 June to 20 December 2026; 10 of 100: 18)
PAD, JEDNAKO, RAZLICITO = .02, .1, 3      # "two equal falls": 2 % or more in an hour, at most a tenth apart, a large one with three times the forced part of the other
STARO_D = 3                       # a picture of the open bets older than this is told in the past tense; after DANA days it is not shown
ODMAK = .02                       # and so is one taken so far from today's price: counted from there, one of its amounts was off by two times or more in 138 of 160 hours, nearer by in 0 of 235
STUPCI = ("rast", "pad", "zatv", "racuna", "promet")        # of the past; the price is not in it
SCHEMA = """
CREATE TABLE IF NOT EXISTS sila_h (sat INTEGER, coin TEXT, rast REAL, pad REAL, zatv INTEGER, racuna INTEGER, promet REAL, px REAL, PRIMARY KEY (coin, sat)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS puca_d (dan TEXT, coin TEXT, px REAL, korak INTEGER, rast REAL, pad REAL, n_rast INTEGER, n_pad INTEGER, naj REAL, PRIMARY KEY (dan, coin, korak)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS prolaz (dan TEXT PRIMARY KEY, ts INTEGER, bajtova INTEGER, greska TEXT);
"""
_K = {"v": (None, {})}            # (the state of the file, what was read from it)


def db_path():
    if os.environ.get("SILOM_DB"):
        return os.environ["SILOM_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "silom.db")


def dan_od(ts):
    """The UTC day of a moment: "2026-12-20"."""
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def pocetak(path=POCETAK):
    """(rows of sila_h, rows of puca_d) of the past, one after another; only the writer reads them."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        d = json.load(f)
    sati = ((x["od"] + i * H, c, *red, None) for c, x in d["sati"].items() for i, red in enumerate(zip(*(x[s] for s in STUPCI))) if any(red))
    return sati, (tuple(r) for r in d["puca"])


# ---------- what stands out ---------------------------------------------------------------------------------------------

def udio(r):
    """Of 100 dollars traded in an hour, so many were forced closings; None where the trading is not known."""
    return 100 * (r["rast"] + r["pad"]) / r["promet"] if r["promet"] else None


def vrh(sati):
    """The hour with the most $ closed by force, of those whose trading we know, None without one: every sentence about a single hour speaks of this one. A night hour with
    little trading can have a higher share with far fewer bets, so no sentence calls it the worst (ui/silomstr.py)."""
    return max((r for r in sati if r["udio"] is not None), key=lambda r: r["rast"] + r["pad"], default=None)


def slozi(sati, prije=None):
    """What the hours of a coin say, the oldest first (prije: the last price before them). {} without an hour whose trading we know, else
        sati         the same hours, each with its move (pomak; None after an hour we do not have) and its forced part (udio)
        dani         one row a day: the sums, the last price, the day's move and forced part (of the hours whose trading we know)
        obican, obican_dan      the forced part of the middle hour; $ closed by force on the middle day
        prvi         the first of the PROZOR days in a row with the most closed by force"""
    dani, zadnji = {}, {"sat": sati[0]["sat"] - H, "px": prije} if sati else None
    for r in sati:
        r["pomak"] = r["px"] / zadnji["px"] - 1 if r["px"] and zadnji["px"] and r["sat"] - zadnji["sat"] == H else None
        r["udio"], zadnji = udio(r), r
        x = dani.setdefault(r["sat"] // D, {"dan": dan_od(r["sat"]), "rast": 0, "pad": 0, "promet": 0, "px": None, "udio": 0})
        for k in ("rast", "pad", "promet"):
            x[k] += r[k] or 0
        x["px"], x["udio"] = r["px"] or x["px"], x["udio"] + (r["udio"] or 0) * (r["promet"] or 0)
    znani = [r["udio"] for r in sati if r["udio"] is not None]
    if not znani:
        return {}
    px = {min(dani) - 1: prije, **{d: x["px"] for d, x in dani.items()}}
    for d, x in dani.items():
        x["udio"] = x["udio"] / x["promet"] if x["promet"] else None
        x["pomak"] = x["px"] / px[d - 1] - 1 if x["px"] and px.get(d - 1) else None
    red = [dani[d] for d in sorted(dani)]
    cijeli = [d for d in sorted(dani) if all(d + k in dani for k in range(PROZOR))] or [min(dani)]
    prvi = max(cijeli, key=lambda d: sum(dani[k]["rast"] + dani[k]["pad"] for k in range(d, d + PROZOR) if k in dani))
    return {"sati": sati, "dani": red, "obican": median(znani), "obican_dan": median(x["rast"] + x["pad"] for x in red), "prvi": prvi}


def prozor(v, ispred=0):
    """The days the page draws, from midnight to midnight of a clock that is `ispred` seconds ahead of UTC: {"sati": their hours, "vrh": vrh() of them,
    "par": two of them, in time order, whose price fell the same while one had a far larger forced part, or None}."""
    od = v["prvi"] * D - ispred
    sati = [r for r in v["sati"] if od <= r["sat"] < od + PROZOR * D]
    padovi = sorted((r for r in sati if r["udio"] is not None and (r["pomak"] or 0) <= -PAD), key=lambda r: r["pomak"])
    par = next(([a, b] for j, b in enumerate(padovi) for a in padovi[:j] if b["pomak"] / a["pomak"] >= 1 - JEDNAKO
                and max(a["udio"], b["udio"]) >= max(VELIK_SAT, RAZLICITO * min(a["udio"], b["udio"]))), None)          # of all such pairs the one with the largest falls
    return {"sati": sati, "vrh": vrh(sati), "par": sorted(par, key=lambda r: r["sat"]) if par else None}


# ---------- reading -----------------------------------------------------------------------------------------------------

def _procitaj(path):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        con.row_factory = sqlite3.Row
        zadnji = con.execute("SELECT MAX(sat) FROM sila_h WHERE coin=?", (COIN,)).fetchone()[0]
        if zadnji is None:
            return {}
        od = (zadnji // D - DANA + 1) * D
        prije = con.execute("SELECT px FROM sila_h WHERE coin=? AND sat=?", (COIN, od - H)).fetchone()
        v = slozi([dict(r) for r in con.execute("SELECT * FROM sila_h WHERE coin=? AND sat>=? ORDER BY sat", (COIN, od))], prije and prije["px"])
        dan = con.execute("SELECT MAX(dan) FROM puca_d WHERE coin=?", (COIN,)).fetchone()[0]
        red = [dict(r) for r in con.execute("SELECT * FROM puca_d WHERE coin=? AND dan=? ORDER BY korak", (COIN, dan))]
        return v and {**v, "slika": {"dan": dan, "px": red[0]["px"], "koraci": red} if red else None}
    finally:
        con.close()


def citaj(path=None, pregled=False):
    """slozi() of Bitcoin's last DANA days that are stored and "slika", the newest picture of the open bets ({"dan", "px", "koraci"}) or None. {} while the switch is off (pregled:
    for the preview's one reader it is on) or nothing is stored. Do not change what comes back: one copy serves every page until the file changes."""
    if not (pregled or prikaz()):
        return {}
    path, stanje = path or db_path(), []
    for f in (path, path + "-wal"):
        try:
            x = os.stat(f)
            stanje.append((f, x.st_mtime_ns, x.st_size))
        except OSError:
            pass
    if not stanje or stanje[0][0] != path:
        return {}
    k, v = _K["v"]
    if k != stanje:
        try:
            v = _procitaj(path)
        except (sqlite3.Error, ValueError, KeyError, TypeError, IndexError):
            return {}                                  # not kept: the file may only be locked for a moment
        _K["v"] = stanje, v
    return v


def do(slika, posto):
    """($, accounts) of the bets that break when the price moves by so many per cent (+ or -), out of a picture's steps."""
    strana, uz = ("pad", range(posto)) if posto > 0 else ("rast", range(posto, 0))
    red = [k for k in slika["koraci"] if k["korak"] in uz]
    return sum(k[strana] for k in red), sum(k["n_" + strana] for k in red)
