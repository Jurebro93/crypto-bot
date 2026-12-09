"""Čitanje zapisa (zapis/pisi.py): one row per token with its sources, read-only.

    za_token(mint, chain="solana")   the row as a dict plus "prikaz" ({"hr": {...}, "en": {...}}), or None when the
                                     database or the row is missing (the caller then falls back to its old sources)
    za_tokene(mints, chain)          {mint: row} of the rows found ({} without the database)
    prikaz(row, lang, now)           {"price", "mcap", "fdv", "liq", "vol24", "holders": formatted value,
                                      "izvor": {field: short source line}}

The text says which source and how old ("izvor: Jupiter, svi poolovi, prije 4 min"), never a threshold, a weight or a
formula. A value we do not have is a dash, never 0; a 24 h volume of 0 is "$0".
"""
import os
import sqlite3
import time
from urllib.parse import quote

from zapis import pisi

IZVOR = {"hr": {"jup": "Jupiter", "dex": "DexScreener", "rc": "RugCheck", "day": "naše dnevno mjerenje",
                "census": "naše brojanje na lancu", "gt": "GeckoTerminal"},
         "en": {"jup": "Jupiter", "dex": "DexScreener", "rc": "RugCheck", "day": "our daily reading",
                "census": "our on-chain count", "gt": "GeckoTerminal"}}
VRSTA = {"hr": {"all": "svi poolovi", "pool": "jedan pool", "fdv": "samo potpuno razrijeđena vrijednost (FDV)"},
         "en": {"all": "all pools", "pool": "one pool", "fdv": "fully diluted value (FDV) only"}}
RIJEC = {"hr": {"izvor": "izvor", "prije": "prije {}", "sad": "upravo", "nema": "nema podatka"},
         "en": {"izvor": "source", "prije": "{} ago", "sad": "just now", "nema": "no data"}}


def _ro(path=None):
    path = path or pisi.db_path()
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        con = sqlite3.connect("file:" + quote(os.path.abspath(path)) + "?mode=ro", uri=True, timeout=5)
        con.execute("SELECT 1 FROM zapis LIMIT 1")
        return con
    except sqlite3.Error:
        return None


def _red(cols, r, now=None):
    """The row as a dict; "staro" and "kvaliteta" are checked again at `now`, so a record the writer stopped
    refreshing (the job is down, the token left the list) reads as stale, never as "ok"."""
    d = dict(zip(cols, r))
    staro = [x for x in str(d.get("staro") or "").split(",") if x]
    for p in pisi.stara_polja(d, now or time.time()):
        if p not in staro:
            staro.append(p)
    flags = {x for x in str(d.get("kvaliteta") or "").split(",") if x and x != pisi.OK}
    if staro:
        flags.add(pisi.STARO)
    order = (pisi.STARO, pisi.JEDAN_POOL, pisi.NE_SLAZU, pisi.FDV_UMJESTO_MC, pisi.NEMA)
    d["staro"] = ",".join(staro) or None
    d["kvaliteta"] = ",".join(f for f in order if f in flags) or pisi.OK
    for k in ("kvaliteta", "staro", "nema"):
        d[k + "_lista"] = [x for x in str(d.get(k) or "").split(",") if x]
    return d


def za_tokene(mints, chain=pisi.CHAIN, path=None, now=None):
    """{mint: row with "prikaz"} of the mints the record holds; {} without the database. Never raises."""
    ms = [m for m in dict.fromkeys(mints or ()) if m]
    con = _ro(path) if ms else None
    if con is None:
        return {}
    out = {}
    try:
        for i in range(0, len(ms), 500):
            part = ms[i:i + 500]
            cur = con.execute(f"SELECT * FROM zapis WHERE chain=? AND mint IN ({','.join('?' * len(part))})",
                              [chain] + part)
            cols = [c[0] for c in cur.description]
            for r in cur.fetchall():
                d = _red(cols, r, now)
                d["prikaz"] = {"hr": prikaz(d, "hr", now), "en": prikaz(d, "en", now)}
                out[d["mint"]] = d
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    return out


def za_token(mint, chain=pisi.CHAIN, path=None, now=None):
    """The row of one token with "prikaz", or None (no database, no row). Never raises."""
    return za_tokene([mint], chain, path, now).get(mint) if mint else None


# ---------- formatting -------------------------------------------------------------------------------------------------

def _broj(x, lang, nd):
    s = f"{x:,.{nd}f}"
    if lang == "hr":
        s = s.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return s


def usd(x, lang="hr"):
    """$1.2M / $850k / $0 / $0.000123; None is a dash."""
    if x is None:
        return "–"
    x = float(x)
    if abs(round(x)) < 1000:
        return "$" + _broj(x, lang, 0)
    for div, suf in ((1e3, "k"), (1e6, "M"), (1e9, "B")):
        v = x / div
        nd = 1 if abs(v) < 100 else 0
        if abs(round(v, nd)) < 1000 or suf == "B":   # 999,999 is "$1.0M", not "$1,000k"
            if abs(round(v, nd)) >= 100:
                nd = 0
            return "$" + _broj(v, lang, nd) + suf


def cijena(x, lang="hr"):
    """A price with four significant digits ($0.00001234, $1.234, $1,234)."""
    if x is None:
        return "–"
    x = float(x)
    if x == 0:
        return "$0"
    v = abs(x)
    if round(v, 1) >= 1000:
        return "$" + _broj(x, lang, 0)
    nd = 3
    while v >= 10 and nd > 0:    # 123.4, 12.34, 1.234: four significant digits
        v /= 10
        nd -= 1
    while v < 1 and nd < 14:
        v *= 10
        nd += 1
    return "$" + _broj(x, lang, nd)


def broj(x, lang="hr"):
    return "–" if x is None else _broj(int(x), lang, 0)


def starost(ts, lang="hr", now=None):
    """'prije 4 min' / '2 h ago' / 'prije 3 d'."""
    if ts is None:
        return ""
    s = max(0, int((now or time.time()) - ts))
    if s < 60:
        return RIJEC[lang]["sad"]
    for div, suf in ((86400, "d"), (3600, "h"), (60, "min")):
        if s >= div:
            return RIJEC[lang]["prije"].format(f"{s // div} {suf}")
    return ""


def izvor(src, kind, ts, lang="hr", now=None):
    """'izvor: Jupiter, svi poolovi, prije 4 min'; '' without a source."""
    if not src and not kind:
        return ""
    dijelovi = [IZVOR[lang].get(src, "")] if src else []
    if kind in VRSTA[lang]:
        dijelovi.append(VRSTA[lang][kind])
    a = starost(ts, lang, now)
    if a:
        dijelovi.append(a)
    dijelovi = [d for d in dijelovi if d]
    return f"{RIJEC[lang]['izvor']}: " + ", ".join(dijelovi) if dijelovi else ""


def prikaz(row, lang="hr", now=None):
    """One formatted value per field and its source line (see the module text)."""
    r = row or {}
    lang = lang if lang in RIJEC else "en"
    out = {"price": cijena(r.get("price"), lang), "mcap": usd(r.get("mcap"), lang), "fdv": usd(r.get("fdv"), lang),
           "liq": usd(r.get("liq"), lang), "vol24": usd(r.get("vol24"), lang), "holders": broj(r.get("holders"), lang)}
    iz = {"price": izvor(r.get("price_src"), None, r.get("price_ts"), lang, now),
          "liq": izvor(r.get("liq_src"), r.get("liq_kind"), r.get("liq_ts"), lang, now),
          "vol24": izvor(r.get("vol24_src"), r.get("vol24_kind"), r.get("vol24_ts"), lang, now),
          "holders": izvor(r.get("holders_src"), None, r.get("holders_ts"), lang, now),
          "fdv": izvor(r.get("fdv_src"), None, r.get("fdv_ts"), lang, now)}
    if r.get("mcap_kind") == "fdv":
        iz["mcap"] = izvor(r.get("fdv_src"), "fdv", r.get("fdv_ts"), lang, now)
    else:
        iz["mcap"] = izvor(r.get("mcap_src"), None, r.get("mcap_ts"), lang, now)
    for k, v in iz.items():
        if not v:
            iz[k] = RIJEC[lang]["nema"]
    out["izvor"] = iz
    return out
