"""Vrata kvalitete (8.12., vlasnik: "Toliko puno je tokena koji imaju likvidnost 30.000, market cap 118 milijuna i 0
voljoma. Ne želimo takve tokene"; revizija 7.12., prijedlog 1): ONE rule for every place that makes or shows a token row.

A token passes when
  (a) it trades:            24 h volume at least PRAG["vol24"],
  (b) its value is real:    liquidity at least PRAG["udio_likv"] of its market value,
  (c) it is a meme coin:    POSITIVE evidence (Jupiter's tag, a meme launchpad, a launchpad mint suffix, or the caller's
                            own chain-specific proof), and no evidence against (stable, stock, gold / RWA, LST, DeFi,
                            bridged or wrapped copy, exchange token).
A token that fails is never deleted: the caller marks it "izvan praćenja" with the code, and it passes again by itself
when the numbers do. The thresholds live HERE and nowhere else (ui/coins.py, ui/seoindex.py, veliki/midcap.py, dugo/*
import them); they never appear in text a user reads: the reasons below are words, not numbers.

    p = ocijeni({"mint": m, "symbol": s, "name": n, "mcap": mc, "liq": lq, "vol24": v})
    p.ok, p.kod, p.hr, p.en, p.meme          # False, "tanka_likvidnost", "Likvidnost je ...", "Liquidity is ...", True
    stanje(mint)                             # is this Solana token in tracking, and why not (reads midcap.db)

Facts (any may be missing): mint, symbol, name, mcap, fdv, liq, vol24, tags, launchpad, meme (the caller's own proof:
True / False, e.g. a BNB launchpad flag), chain ("solana" by default: the mint-suffix rule is Solana's). The function
works from what we already store; the only extra source is the class store below, filled from the SAME free Jupiter
response the public top list already downloads (no new call).

Liquidity and volume are the best figure we know (the caller's and the class store's): DexScreener's token endpoint
answers with one pool that is not always the deepest, so a single pool alone would call a token like BONK thin.

Hysteresis: a token already in tracking (u_pracenju=True) fails (a) and (b) only under PRAG["izlaz"] of the floor, so a
token on the edge does not flap; a token outside needs the full floor to come back.

Who trades a young token and who holds it is the next question: kvaliteta/zdravlje.py, asked after this gate by the
lists and stanje() only (never by presudi / ocijeni, so the sitemap, dugo and the deep set are not touched by it).

Fail safe: "no meme evidence" fails only while the class store is fresh (we looked and found nothing). With the store
missing or stale only evidence AGAINST fails, as the old rules did, so an outage never empties a list or the sitemap.

Class store: kvaliteta.db (KVALITETA_DB, else DATA_DIR/kvaliteta.db, else the repo folder), table klasa, one row per
token of Jupiter's verified list (tags, launchpad, liquidity over every pool, market cap, 24 h volume). The single
writer is ui/coins.refresh(); everything else reads it read-only. Rows are never deleted.

The "duboki skup" (14.12., val 2: about 30 tokens with stricter volume, liquidity, value and trader floors) shipped as
kvaliteta/dubina.py: it asks presudi() here first and then applies its own floors, which live in that file. The gate's
floors stay here, the codes below are unchanged, and nothing in this file reads or knows the deep set.
"""
import collections
import json
import os
import re
import sqlite3
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------- the thresholds: the ONLY place ---------------------------------------------------------------------------
PRAG = {
    "vol24": 10_000.0,      # USD traded in 24 h: under it nobody trades the token
    "udio_likv": 0.002,     # liquidity under 0.2 % of the market value: the value is not real (thin pool, fake price)
    "izlaz": 0.75,          # hysteresis: a token already in tracking leaves only under 75 % of the two floors
    "klasa_max_d": 3.0,     # the class store older than this: "no meme evidence" no longer fails
    "broj_max_h": 26.0,     # a class row's liquidity / volume older than this is not used as a number
}
VOL24 = PRAG["vol24"]
UDIO_LIKV = PRAG["udio_likv"]

BEZ_TRGOVANJA, TANKA_LIKVIDNOST, NIJE_MEME, NEMA_PODATAKA = "bez_trgovanja", "tanka_likvidnost", "nije_meme", "nema_podataka"
KODOVI = (BEZ_TRGOVANJA, TANKA_LIKVIDNOST, NIJE_MEME, NEMA_PODATAKA)
# words, never numbers (users see a result and a reason, never a threshold)
RAZLOG = {
    BEZ_TRGOVANJA: ("Tokenom se gotovo ne trguje.", "The token barely trades."),
    TANKA_LIKVIDNOST: ("Likvidnost je premala prema vrijednosti tokena.", "Liquidity is too thin for the token's value."),
    NIJE_MEME: ("Nije meme coin.", "It is not a meme coin."),
    NEMA_PODATAKA: ("Nemamo svježe podatke o trgovanju i likvidnosti.", "We have no fresh trading and liquidity data."),
}
BEZ_POTVRDE = ("Nemamo potvrdu da je meme coin.", "We have no confirmation that it is a meme coin.")
PREFIKS = "izvan praćenja"   # the collector's `why` of a token the gate moved out: "izvan praćenja: <kod>"

# ---------- the meme test --------------------------------------------------------------------------------------------
MEME_TAG = "meme"
# Jupiter tags that say what the token IS instead (7.12., 250 hand-classified tokens: no meme carries one of these)
NE_MEME_TAGOVI = frozenset(("stable", "stablecoin", "stocks", "xstocks", "equities", "prestocks", "pre-ipo", "rwa",
                            "commodities", "ondo", "major", "defi", "lst", "original-lst", "yb", "jup-lend-earn"))
# launchpads whose tokens are memes (7.12., Jupiter's verified list: 3 wrong among 132 hand-classified non-memes);
# mixed ones (stonkfun, bags.fun, met-dbc, Believe, launchlab) are no evidence either way; metadao sells project tokens
MEME_LAUNCHPAD = frozenset(("pump.fun", "letsbonk.fun", "bonk.fun", "moonshot", "moonit", "boop"))
NE_MEME_LAUNCHPAD = frozenset(("metadao",))
MEME_SUFIKS = ("pump", "bonk")          # Solana mints minted by pump.fun / letsbonk.fun end like this
_KOPIJA_RX = re.compile(r"\(wormhole\)|\bbridged\b|\bwormhole\b|\bwrapped\b", re.I)
_NE_MEME_IME_RX = re.compile(r"backpack|exchange token|stablecoin|tether gold|pax gold|paxos gold|tokeni[sz]ed|"
                             r"\bxstock|liquid staking|\bstaked\b", re.I)
_NE_MEME_SIMBOL_RX = re.compile(r"^(XAUT|PAXG)\w{0,2}$", re.I)   # gold: XAUT, XAUt0, PAXG

Presuda = collections.namedtuple("Presuda", "ok kod hr en meme svi")
_PROLAZ = Presuda(True, None, "", "", True, ())
_AUTO = object()


def _f(x):
    try:
        return float(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def _tagovi(x):
    if not x:
        return frozenset()
    if isinstance(x, str):
        try:
            x = json.loads(x)
        except ValueError:
            x = x.split(",")
    return frozenset(str(t).strip().lower() for t in x if t)


def _popis_ne_meme(sym, name):
    """The older symbol / name list (veliki/universe.non_meme: stables, majors, LSTs, xStocks); False if unreadable."""
    try:
        from veliki import universe
        return bool(universe.non_meme(sym, name))
    except Exception:  # noqa: BLE001
        return False


def meme_dokaz(c):
    """True = we hold evidence it is a meme coin, False = evidence it is something else, None = no evidence."""
    sym, name = str(c.get("symbol") or ""), str(c.get("name") or "")
    tags = _tagovi(c.get("tags"))
    pad = str(c.get("launchpad") or "").strip().lower()
    if c.get("meme") is False or tags & NE_MEME_TAGOVI or pad in NE_MEME_LAUNCHPAD:
        return False
    if _KOPIJA_RX.search(f"{sym} {name}") or _NE_MEME_IME_RX.search(f"{sym} {name}") or _NE_MEME_SIMBOL_RX.match(sym.strip()):
        return False
    if _popis_ne_meme(sym, name):
        return False
    if c.get("meme") is True or MEME_TAG in tags or pad in MEME_LAUNCHPAD:
        return True
    if (c.get("chain") or "solana") == "solana" and str(c.get("mint") or "").endswith(MEME_SUFIKS):
        return True
    return None


def _najbolje(*xs):
    xs = [x for x in (_f(v) for v in xs) if x is not None]
    return max(xs) if xs else None


def cinjenice(c, klasa=None, now=None):
    """The caller's facts joined with the class row: tags and launchpad of both, the best liquidity and volume we
    know, the caller's market value (the class row's when the caller has none)."""
    c = dict(c or {})
    k = klasa or {}
    out = dict(c)
    out["tags"] = _tagovi(c.get("tags")) | _tagovi(k.get("tags"))
    out["launchpad"] = c.get("launchpad") or k.get("launchpad")
    out["symbol"] = c.get("symbol") or k.get("symbol")
    out["name"] = c.get("name") or k.get("name")
    svjez = bool(k) and (now or time.time()) - (k.get("ts") or 0) <= PRAG["broj_max_h"] * 3600
    out["liq"] = _najbolje(c.get("liq"), k.get("liq") if svjez else None)
    out["vol24"] = _najbolje(c.get("vol24"), k.get("vol24") if svjez else None)
    out["mcap"] = _f(c.get("mcap")) or (_f(k.get("mcap")) if svjez else None)
    out["fdv"] = _f(c.get("fdv")) or (_f(k.get("fdv")) if svjez else None)
    return out


def presudi(c, u_pracenju=False, strogo=True, trazi_meme=True):
    """The verdict from the facts alone (no reading): Presuda(ok, kod, hr, en, meme, svi). kod = the first failing code
    (trading, liquidity, meme), svi = every failing code. strogo=False: missing meme evidence does not fail.
    trazi_meme=False: only the two market rules (a list that is not about memes)."""
    k = PRAG["izlaz"] if u_pracenju else 1.0
    vol, liq = _f(c.get("vol24")), _f(c.get("liq"))
    vrijednost = _f(c.get("mcap")) or _f(c.get("fdv"))
    svi = []
    if vol is None or liq is None or not vrijednost:
        svi.append(NEMA_PODATAKA)
    if vol is not None and vol < PRAG["vol24"] * k:
        svi.append(BEZ_TRGOVANJA)
    if liq is not None and vrijednost and liq < PRAG["udio_likv"] * k * vrijednost:
        svi.append(TANKA_LIKVIDNOST)
    meme = meme_dokaz(c) if trazi_meme else True
    bez_potvrde = False
    if meme is False or (meme is None and strogo):
        svi.append(NIJE_MEME)
        bez_potvrde = meme is None
    if not svi:
        return Presuda(True, None, "", "", meme, ())
    # the order a person cares about: it does not trade, the value is not real, it is not a meme, we do not know
    red = [x for x in (BEZ_TRGOVANJA, TANKA_LIKVIDNOST, NIJE_MEME, NEMA_PODATAKA) if x in svi]
    kod = red[0]
    hr, en = BEZ_POTVRDE if (kod == NIJE_MEME and bez_potvrde) else RAZLOG[kod]
    return Presuda(False, kod, hr, en, meme, tuple(red))


def ocijeni(c, u_pracenju=False, klasa=_AUTO, strogo=None, trazi_meme=True, now=None):
    """The verdict for one token with what the class store knows about it. Batch callers read the rows once with
    klase_za() and pass klasa= and strogo=klasa_svjeza(); a single call looks both up itself. Never raises."""
    c = c or {}
    if klasa is _AUTO:
        m = c.get("mint")
        klasa = klase_za([m]).get(m) if m else None
    if strogo is None:
        strogo = klasa_svjeza(now=now)
    return presudi(cinjenice(c, klasa, now), u_pracenju=u_pracenju, strogo=strogo, trazi_meme=trazi_meme)


def je_meme(c, klasa=_AUTO):
    """True only with positive evidence (the sentence "X is a meme coin" may be written). Never raises."""
    c = c or {}
    if klasa is _AUTO:
        m = c.get("mint")
        klasa = klase_za([m]).get(m) if m else None
    return meme_dokaz(cinjenice(c, klasa)) is True


def razlog(kod, lang="hr"):
    """The plain-language reason of a stored code ('' for an unknown one)."""
    r = RAZLOG.get(kod)
    return (r[0] if lang == "hr" else r[1]) if r else ""


def why_text(kod):
    """The collector's `why` for a token the gate moved out."""
    return f"{PREFIKS}: {kod}"


def kod_iz_why(why):
    """The code inside a collector `why` written by why_text(), else None."""
    w = str(why or "")
    if not w.startswith(PREFIKS):
        return None
    k = w.split(":", 1)[-1].strip()
    return k if k in KODOVI else None


def iz_jupitera(t):
    """Facts of one token of Jupiter's token API (lite-api.jup.ag tokens/v2)."""
    s = t.get("stats24h") or {}
    vol = None
    if t.get("stats24h") is not None:
        vol = (s.get("buyVolume") or 0) + (s.get("sellVolume") or 0)
    return {"mint": t.get("id"), "symbol": t.get("symbol"), "name": t.get("name"), "tags": t.get("tags") or [],
            "launchpad": t.get("launchpad"), "liq": t.get("liquidity"), "mcap": t.get("mcap"), "fdv": t.get("fdv"),
            "vol24": vol}


# ---------- class store ----------------------------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS klasa (mint TEXT PRIMARY KEY, symbol TEXT, name TEXT, tags TEXT, launchpad TEXT,
    liq REAL, mcap REAL, fdv REAL, vol24 REAL, traders24 INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS klasa_dan (mint TEXT, dan INTEGER, holderi INTEGER, promjena REAL, trgovaca INTEGER,
    organski INTEGER, neto INTEGER, decimala INTEGER, PRIMARY KEY (mint, dan)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""
DAN_MIN_MC = 1.2e6      # 25.12.: a daily row of holders and buyers is kept for tokens worth at least this
_SVJEZA = {"path": None, "at": 0.0, "ts": None}


def db_path():
    if os.environ.get("KVALITETA_DB"):
        return os.environ["KVALITETA_DB"]
    data = os.environ.get("DATA_DIR")
    if data and os.path.isdir(data):
        return os.path.join(data, "kvaliteta.db")
    return os.path.join(ROOT, "kvaliteta.db")


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    return con


def _ro(path=None):
    path = path or db_path()
    try:
        if not os.path.exists(path) or not os.path.getsize(path):
            return None
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        con.execute("SELECT 1 FROM klasa LIMIT 1")
        return con
    except (sqlite3.Error, OSError):
        return None


def spremi_klase(tokens, now=None, path=None):
    """Write the class row of every token of Jupiter's verified list (the response ui/coins.refresh() already has).
    Rows are upserted, never deleted. Returns the number written."""
    now = int(now or time.time())
    rows, dani = [], []
    for t in tokens or []:
        f = iz_jupitera(t)
        if not f["mint"]:
            continue
        if (_f(f["mcap"]) or 0) >= DAN_MIN_MC and t.get("holderCount"):     # the last read of a day stays
            s = t.get("stats24h") or {}
            dani.append((f["mint"], now // 86400, t["holderCount"], _f(s.get("holderChange")), s.get("numTraders"),
                         s.get("numOrganicBuyers"), s.get("numNetBuyers"), t.get("decimals")))
        rows.append((f["mint"], (f["symbol"] or "").strip(), (f["name"] or "").strip(),
                     json.dumps(sorted(_tagovi(f["tags"]))), (f["launchpad"] or None), _f(f["liq"]), _f(f["mcap"]),
                     _f(f["fdv"]), _f(f["vol24"]), (t.get("stats24h") or {}).get("numTraders"), now))
    if not rows:
        return 0
    con = connect(path)
    try:
        con.executemany("""INSERT INTO klasa (mint, symbol, name, tags, launchpad, liq, mcap, fdv, vol24, traders24, ts)
            VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(mint) DO UPDATE SET symbol=excluded.symbol, name=excluded.name,
            tags=excluded.tags, launchpad=excluded.launchpad, liq=excluded.liq, mcap=excluded.mcap, fdv=excluded.fdv,
            vol24=excluded.vol24, traders24=excluded.traders24, ts=excluded.ts""", rows)
        con.executemany("INSERT OR REPLACE INTO klasa_dan VALUES (?,?,?,?,?,?,?,?)", dani)
        con.execute("INSERT OR REPLACE INTO kv (k, v) VALUES ('klasa_ts', ?)", (str(now),))
        con.commit()
    finally:
        con.close()
    _SVJEZA.update(path=None, at=0.0, ts=None)
    return len(rows)


def decimale(mint, path=None):
    """The token's decimals from the newest daily row, None when we do not know them. Never raises."""
    con = _ro(path)
    if con is None:
        return None
    try:
        r = con.execute("SELECT decimala FROM klasa_dan WHERE mint=? AND decimala IS NOT NULL ORDER BY dan DESC LIMIT 1", (mint,)).fetchone()
        return int(r[0]) if r else None
    except (sqlite3.Error, TypeError, ValueError):
        return None
    finally:
        con.close()


def klase_za(mints, path=None):
    """{mint: {"symbol", "name", "tags", "launchpad", "liq", "mcap", "fdv", "vol24", "traders24", "ts"}} of the mints
    the class store knows; {} without the store. Never raises."""
    ms = [m for m in dict.fromkeys(mints or ()) if m]
    if not ms:
        return {}
    con = _ro(path)
    if con is None:
        return {}
    out = {}
    try:
        for i in range(0, len(ms), 500):
            part = ms[i:i + 500]
            for r in con.execute("SELECT mint, symbol, name, tags, launchpad, liq, mcap, fdv, vol24, traders24, ts FROM "
                                 f"klasa WHERE mint IN ({','.join('?' * len(part))})", part):
                out[r[0]] = {"symbol": r[1], "name": r[2], "tags": _tagovi(r[3]), "launchpad": r[4], "liq": r[5],
                             "mcap": r[6], "fdv": r[7], "vol24": r[8], "traders24": r[9], "ts": r[10]}
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    return out


def klasa_svjeza(path=None, now=None):
    """True while the class store was written in the last PRAG["klasa_max_d"] days (cached a minute)."""
    p = path or db_path()
    if _SVJEZA["path"] == p and time.monotonic() - _SVJEZA["at"] < 60:
        ts = _SVJEZA["ts"]
    else:
        ts = None
        con = _ro(p)
        if con is not None:
            try:
                r = con.execute("SELECT v FROM kv WHERE k='klasa_ts'").fetchone()
                ts = int(r[0]) if r else None
            except (sqlite3.Error, ValueError, TypeError):
                ts = None
            finally:
                con.close()
        _SVJEZA.update(path=p, at=time.monotonic(), ts=ts)
    return bool(ts) and (now or time.time()) - ts <= PRAG["klasa_max_d"] * 86400


# ---------- "is this token in tracking, and why not" -------------------------------------------------------------------

def stanje(mint, path=None):
    """The collector's answer for one Solana token (midcap.db, read-only):
    {"poznat": True, "pracen": bool (polled now), "prikaz": bool (lists and pages may show it), "kod": code or None (one of
     KODOVI, or of kvaliteta/zdravlje.KODOVI for a token that passes here but looks staged or was not checked yet),
     "hr", "en": the reason in words, "od": since when (unix), "provjera": the last slow re-check}.
    {"poznat": False, ...} for a token the collector never held. Never raises."""
    out = {"poznat": False, "pracen": False, "prikaz": False, "kod": None, "hr": "", "en": "", "od": None,
           "provjera": None}
    try:
        from veliki import midcap
        con = midcap.ro(path)
    except Exception:  # noqa: BLE001
        con = None
    if con is None:
        return out
    try:
        try:
            r = con.execute("SELECT t.member, t.why, t.out_since, v.kod, v.ts, v.chk FROM tokens t LEFT JOIN vrata v "
                            "ON v.mint = t.mint WHERE t.mint=?", (mint,)).fetchone()
        except sqlite3.Error:   # a database from before the gate
            r = con.execute("SELECT member, why, out_since, NULL, NULL, NULL FROM tokens WHERE mint=?", (mint,)).fetchone()
        zdr = None
        if r and r[0] and r[3] not in KODOVI:   # 23.12.: passes this gate; does it look healthy (kvaliteta/zdravlje.py)
            from kvaliteta import zdravlje
            rod = con.execute("SELECT created_ts FROM tokens WHERE mint=?", (mint,)).fetchone()[0]
            zdr = zdravlje.kod_za(zdravlje.redovi(con, [mint]).get(mint), rod, puno=zdravlje.radi(con))
    except sqlite3.Error:
        r = None
    finally:
        con.close()
    if not r:
        return out
    member, why, out_since, kod, vts, chk = r
    kod = kod if kod in KODOVI else None
    out.update(poznat=True, pracen=bool(member), prikaz=bool(member) and not kod and not out_since, kod=kod,
               hr=razlog(kod, "hr"), en=razlog(kod, "en"), od=vts or out_since, provjera=chk)
    if zdr:   # hidden from every list, collected as before
        out.update(prikaz=False, kod=zdr, hr=zdravlje.razlog(zdr, "hr"), en=zdravlje.razlog(zdr, "en"))
    if not kod and not member:   # out for one of the collector's older reasons (range, rug archive, no pool)
        out["hr"], out["en"] = "Token više nije u rasponu koji pratimo.", "The token is no longer in the range we track."
    return out
