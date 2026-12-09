"""Pisač zapisa (prijedlog 10, korak 1; vlasnik 8.12.: "skupljaj samo ono što žive stranice čitaju, ništa se ne briše,
bez novog troška"). One row per (chain, mint) in zapis.db, assembled ONLY from data we already collect. No network call,
no paid source, no history table (no page reads a history of the record).

Sources (all read-only; any may be missing, empty or stale, then the next one is used):
  midcap.db  snap (the newest row: DexScreener's batch reading, ONE pool), tokens (symbol, main pool, dex), safety
             (RugCheck holders)
  kvaliteta.db klasa  (paket 1: Jupiter's verified list, liquidity over EVERY pool, mcap, fdv, 24 h volume)
  public.db  coins    (Jupiter's top list: price, mcap, fdv, liquidity over every pool, holders, 24 h volume)
  dugo.db    holders  (our own daily holder count, the newest day)
  zapis.db   census   (hook: HELIUS-POSLOVI's weekly holder census writes here later; empty until then)

Which tokens: the ones that have a token page today (tokenstranice.podaci.universe's three sources, without its
filters): midcap.db members, the veliki list (veliki.db kv "list"), public.db coins with a rank.

Rules (internal; never shown to users):
  price    the newest reading of DexScreener (snap px) and Jupiter (coins price).
  liq      Jupiter's all-pool figure (klasa or coins, the newer) beats the one pool while it is fresh (FRESH_S["liq"],
           the same 12 h as paket 1's JUP_FRESH_S): liq_kind "all". Otherwise the one pool: liq_kind "pool" and the
           flag jedan_pool. With neither fresh, the newer reading (flag staro). liq_kind uses paket 1's vocabulary
           (tokenstranice.podaci.liq_view): "all" | "pool", nothing else. liq_pool keeps the one-pool reading next to an
           "all" figure. A Jupiter liquidity of 0 means "not known" (Jupiter writes 0 for missing), a snap 0 is a reading.
  vol24    the same choice as liq (vol24_kind "all" | "pool"); a 0 is a real 0, never replaced and never "missing".
  mcap     never silently replaced by FDV. FDV is its own field (fdv). The snap's value comes from veliki/universe.group
           (marketCap, else fdv): when Jupiter knows both and the circulating value is clearly under the diluted one, the
           snap value is compared with both (scaled by the two prices when both are known) and, when it is the FDV, it
           goes to fdv, not to mcap. A market-cap reading: the freshest fresh one (kind "mc"); with only FDV readings
           mcap stays empty, mcap_kind "fdv", flag fdv_umjesto_mc; with nothing mcap_kind "nema".
  holders  ONE count from one source, in paket 1's holder_count order with the census hook in front: "census" (fresh),
           "jup" (fresh), "day" (our newest day), "rc" (RugCheck: two to four times larger, never mixed), a stale census,
           a stale Jupiter count last. Counts of different sources are never compared (they count different things).
  time     every field keeps its own source and timestamp; a value older than FRESH_S of its field gets the flag staro
           (the field names in column staro).
  flags    kvaliteta: comma list of ok | staro | jedan_pool | izvori_se_ne_slazu | fdv_umjesto_mc | nema.
           izvori_se_ne_slazu: the one pool is more than AGREE_X above the all-pool figure (both fresh; paket 1's
           liq_agree factor), or two fresh market-cap readings imply supplies more than MC_AGREE_X apart.
           nema: a field without any source (column nema lists them); its value is NULL, never 0.

Item 3 of the brief (free DexScreener token_pairs for tokens Jupiter does not list) is NOT done: the fast bucket
(300/min) is shared with the demo live reads (dexscreener.client.tokens_live) and their production use cannot be measured
from here, so it cannot be shown to stay far under it. Those tokens keep the one-pool reading with the flag jedan_pool.

BNB Chain (8.12., prijedlog 10 korak 3): the same pass also writes one row per BNB token (chain "bnb") from what the
BNB collectors already store (bnb.db: the per-pass DexScreener refresh, the discovery, the candle closes; the values
bnb/pogled.za_zapis prints, computed without reading the record). No call of its own: the BNB collectors' GeckoTerminal /
CoinGecko and DexScreener counts are unchanged. One pool per token there, so liq_kind and vol24_kind are "pool"; no
holder count (the field is "nema").

Fail safe: a missing source is skipped, one token's error never stops the pass, prolaz() never raises. Nothing that
decides trading reads zapis.db. Scheduling: run_sched.py starts `zapis/pisi.py prolaz` every 10 minutes (light, no
lock, no night window); the first run creates the empty tables, so a reader sees "no row" until the first pass writes.
"""
import json
import math
import os
import sqlite3
import sys
import time
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if __package__ in (None, ""):   # started by its path (run_sched.py: ["zapis/pisi.py", "prolaz"]): the source modules
    sys.path.insert(0, ROOT)    # (veliki.midcap, ui.coins ...) must resolve as they do inside the app
H, D = 3600, 86400
CHAIN = "solana"
BNB = "bnb"

FRESH_S = {"price": 6 * H, "mcap": 6 * H, "fdv": 12 * H, "liq": 12 * H, "vol24": 12 * H, "holders": 3 * D,
           "census": 8 * D}
AGREE_X = 2.5        # paket 1 (tokenstranice.podaci.AGREE_X): one pool up to ~2x Jupiter's all-pool figure is normal
MC_AGREE_X = 1.5     # two market-cap readings whose implied supplies differ more than this describe different tokens
FDV_GAP = 0.9        # Jupiter's mcap under this share of its fdv: the two values are distinguishable

OK, STARO, JEDAN_POOL, NE_SLAZU, FDV_UMJESTO_MC, NEMA = ("ok", "staro", "jedan_pool", "izvori_se_ne_slazu",
                                                         "fdv_umjesto_mc", "nema")
POLJA = ("price", "mcap", "liq", "vol24", "holders")

SCHEMA = """
CREATE TABLE IF NOT EXISTS zapis (chain TEXT NOT NULL, mint TEXT NOT NULL, symbol TEXT,
    price REAL, price_src TEXT, price_ts INTEGER,
    mcap REAL, mcap_kind TEXT, mcap_src TEXT, mcap_ts INTEGER,
    fdv REAL, fdv_src TEXT, fdv_ts INTEGER,
    liq REAL, liq_kind TEXT, liq_src TEXT, liq_ts INTEGER, liq_pool REAL,
    vol24 REAL, vol24_kind TEXT, vol24_src TEXT, vol24_ts INTEGER,
    holders INTEGER, holders_src TEXT, holders_ts INTEGER,
    pool TEXT, dex TEXT,
    kvaliteta TEXT, staro TEXT, nema TEXT, updated_ts INTEGER,
    PRIMARY KEY (chain, mint));
CREATE TABLE IF NOT EXISTS census (chain TEXT NOT NULL, mint TEXT NOT NULL, n INTEGER, ts INTEGER,
    PRIMARY KEY (chain, mint));
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""
KOLONE = ("chain", "mint", "symbol", "price", "price_src", "price_ts", "mcap", "mcap_kind", "mcap_src", "mcap_ts",
          "fdv", "fdv_src", "fdv_ts", "liq", "liq_kind", "liq_src", "liq_ts", "liq_pool", "vol24", "vol24_kind",
          "vol24_src", "vol24_ts", "holders", "holders_src", "holders_ts", "pool", "dex", "kvaliteta", "staro", "nema",
          "updated_ts")


# ---------- paths ----------------------------------------------------------------------------------------------------

def _data(name, env):
    if os.environ.get(env):
        return os.environ[env]
    data = os.environ.get("DATA_DIR")
    if data and os.path.isdir(data):
        return os.path.join(data, name)
    return os.path.join(ROOT, name)


def db_path():
    return _data("zapis.db", "ZAPIS_DB")


def izvori_putovi():
    """{name: path} of the source databases (the same rules as their own modules)."""
    out = {"midcap": _data("midcap.db", "MIDCAP_DB"), "veliki": _data("veliki.db", "VELIKI_DB"),
           "kvaliteta": _data("kvaliteta.db", "KVALITETA_DB"),
           "public": os.environ.get("PUBLIC_DB") or os.path.join(ROOT, "public.db"),
           "dugo": os.environ.get("DUGO_DB") or os.path.join(ROOT, "dugo.db")}
    for k, mod in (("midcap", "veliki.midcap"), ("veliki", "veliki.store"), ("kvaliteta", "kvaliteta.vrata")):
        try:
            out[k] = __import__(mod, fromlist=["db_path"]).db_path()
        except Exception:  # noqa: BLE001 - the module is not there (kvaliteta before paket 1): the rule above
            pass
    try:
        from ui import coins as K
        out["public"] = K.DB
    except Exception:  # noqa: BLE001
        pass
    try:
        from bnb import store as bstore
        out["bnb"] = bstore.db_path()
    except Exception:  # noqa: BLE001
        out["bnb"] = _data("bnb.db", "BNB_DB")
    return out


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    return con


def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect("file:" + quote(os.path.abspath(path)) + "?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def _q(con, sql, args=()):
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _poz(x):
    v = _f(x)
    return v if v is not None and v > 0 else None


# ---------- assembling one record (pure: facts in, row out) ------------------------------------------------------------

def _svjez(ts, polje, now):
    return ts is not None and now - ts <= FRESH_S[polje]


def _jup(c):
    """The newer of the two Jupiter rows (klasa / coins) for one field reader: [(value, ts, extra)]."""
    rows = []
    for r in (c.get("klasa"), c.get("coin")):
        if r and r.get("ts") is not None:
            rows.append(r)
    rows.sort(key=lambda r: -(r.get("ts") or 0))
    return rows


def _izaberi(all_r, pool_r, polje, now):
    """(reading, kind) for liq / vol24: the all-pool reading while fresh, else the one pool while fresh, else the
    newer of the two; reading = (value, ts)."""
    if all_r and _svjez(all_r[1], polje, now):
        return all_r, "all"
    if pool_r and _svjez(pool_r[1], polje, now):
        return pool_r, "pool"
    cands = [(r, k) for r, k in ((all_r, "all"), (pool_r, "pool")) if r]
    if not cands:
        return None, None
    return max(cands, key=lambda x: x[0][1] or 0)


def _snap_je_fdv(snap, j):
    """True when the snap's value is Jupiter's FDV rather than its market cap (see the module text)."""
    mc_s = _poz(snap.get("mc"))
    if not mc_s or not j:
        return False
    mc_j, fdv_j = _poz(j.get("mcap")), _poz(j.get("fdv"))
    if not mc_j or not fdv_j or mc_j >= FDV_GAP * fdv_j:
        return False
    px_s, px_j = _poz(snap.get("px")), _poz(j.get("price"))
    x = mc_s * (px_j / px_s) if px_s and px_j else mc_s
    return abs(math.log(x / fdv_j)) < abs(math.log(x / mc_j))


def sastavi(mint, c, now, chain=CHAIN):
    """The record of one token from its facts. c = {
        "snap": {"ts", "px", "mc", "liq", "v24"}            the newest midcap.db snap row (or None)
        "token": {"symbol", "pool", "dex"}                   midcap.db tokens row (or None)
        "klasa": {"ts", "symbol", "liq", "mcap", "fdv", "vol24"}                       kvaliteta.db (or None)
        "coin": {"ts", "symbol", "price", "liq", "mcap", "fdv", "vol24", "holders"}    public.db coins (or None)
        "dan": (day ts, n)   "rc": (ts, n)   "census": (ts, n)                           holder readings (or None)
        "symbol": a name from the page list (or None)}
    Returns {column: value}. Never raises on missing parts."""
    c = c or {}
    snap, tok = c.get("snap") or {}, c.get("token") or {}
    klasa, coin = c.get("klasa") or {}, c.get("coin") or {}
    jups = _jup(c)
    r = {k: None for k in KOLONE}
    r.update(chain=chain, mint=mint, updated_ts=int(now))
    r["symbol"] = ((tok.get("symbol") or snap.get("symbol") or coin.get("symbol") or klasa.get("symbol")
                    or c.get("symbol") or "") or None)
    r["pool"], r["dex"] = tok.get("pool"), tok.get("dex")
    flags, staro = set(), []
    snap_ts = snap.get("ts")

    # price: the newest reading
    pr = [(v, t, s) for v, t, s in ((_poz(snap.get("px")), snap_ts, "dex"), (_poz(coin.get("price")), coin.get("ts"),
                                                                                "jup")) if v]
    if pr:
        v, t, s = max(pr, key=lambda x: x[1] or 0)
        r.update(price=v, price_ts=t, price_src=s)

    # liquidity and volume: all pools beat one pool while fresh
    all_liq = next(((_poz(j.get("liq")), j["ts"]) for j in jups if _poz(j.get("liq"))), None)
    pool_liq = (_f(snap.get("liq")), snap_ts) if _f(snap.get("liq")) is not None else None
    got, kind = _izaberi(all_liq, pool_liq, "liq", now)
    if got:
        r.update(liq=got[0], liq_ts=got[1], liq_kind=kind, liq_src="jup" if kind == "all" else "dex")
        if kind == "all" and pool_liq:
            r["liq_pool"] = pool_liq[0]
            if (_svjez(pool_liq[1], "liq", now) and _svjez(got[1], "liq", now) and pool_liq[0]
                    and pool_liq[0] > AGREE_X * got[0]):
                flags.add(NE_SLAZU)
        if kind == "pool":
            flags.add(JEDAN_POOL)
    all_vol = next(((_f(j.get("vol24")), j["ts"]) for j in jups if _f(j.get("vol24")) is not None), None)
    pool_vol = (_f(snap.get("v24")), snap_ts) if _f(snap.get("v24")) is not None else None
    got, kind = _izaberi(all_vol, pool_vol, "vol24", now)
    if got:
        r.update(vol24=got[0], vol24_ts=got[1], vol24_kind=kind, vol24_src="jup" if kind == "all" else "dex")

    # market cap and FDV: never one for the other
    jf = next((j for j in jups if _poz(j.get("mcap")) and _poz(j.get("fdv"))), None)
    s_fdv = _snap_je_fdv(snap, jf) if jf else False
    mcs, fdvs = [], []   # (value, ts, src, price of the same reading)
    if _poz(snap.get("mc")):
        (fdvs if s_fdv else mcs).append((_poz(snap.get("mc")), snap_ts, "dex", _poz(snap.get("px"))))
    for j in jups:
        if _poz(j.get("mcap")):
            mcs.append((_poz(j.get("mcap")), j["ts"], "jup", _poz(j.get("price"))))
        if _poz(j.get("fdv")):
            fdvs.append((_poz(j.get("fdv")), j["ts"], "jup", None))
    if mcs:
        fresh = [x for x in mcs if _svjez(x[1], "mcap", now)]
        v, t, s, _p = max(fresh or mcs, key=lambda x: x[1] or 0)
        r.update(mcap=v, mcap_ts=t, mcap_src=s, mcap_kind="mc")
        sm = next((x for x in fresh if x[2] == "dex"), None)
        jm = next((x for x in fresh if x[2] == "jup"), None)
        if sm and jm:
            if sm[3] and jm[3]:   # both prices known: compare the implied supplies
                ratio, lim = (sm[0] / sm[3]) / (jm[0] / jm[3]), MC_AGREE_X
            else:
                ratio, lim = sm[0] / jm[0], AGREE_X
            if max(ratio, 1 / ratio) > lim:
                flags.add(NE_SLAZU)
    elif fdvs:
        r["mcap_kind"] = "fdv"
        flags.add(FDV_UMJESTO_MC)
    else:
        r["mcap_kind"] = "nema"
    if fdvs:
        v, t, s, _p = max(fdvs, key=lambda x: x[1] or 0)
        r.update(fdv=v, fdv_ts=t, fdv_src=s)

    # holders: one source, paket 1's order with the census in front
    h = holder_izbor(c, now)
    if h:
        r.update(holders=h[0], holders_src=h[1], holders_ts=h[2])

    # flags: stale and missing fields
    nema = [p for p in POLJA if r[p] is None]
    staro = stara_polja(r, now)
    if staro:
        flags.add(STARO)
    if nema:
        flags.add(NEMA)
    order = (STARO, JEDAN_POOL, NE_SLAZU, FDV_UMJESTO_MC, NEMA)
    r["kvaliteta"] = ",".join(f for f in order if f in flags) or OK
    r["staro"], r["nema"] = ",".join(staro) or None, ",".join(nema) or None
    return r


def stara_polja(r, now):
    """[field] of a record whose value is older than its field's freshness limit (FRESH_S) at `now`. The reader
    (citaj.py) calls it again at read time, so a record the writer stopped refreshing does not stay "ok"."""
    out = []
    for p in POLJA:
        if r.get(p) is None:
            continue
        lim = "census" if p == "holders" and r.get("holders_src") == "census" else p
        if not _svjez(r.get(f"{p}_ts"), lim, now):
            out.append(p)
    if r.get("mcap") is None and r.get("fdv") is not None and not _svjez(r.get("fdv_ts"), "fdv", now):
        out.append("fdv")
    return out


def holder_izbor(c, now):
    """(n, src, ts) or None: the same order as tokenstranice.podaci.holder_count (paket 1), with the census hook first:
    census (fresh) > jup (fresh) > day > rc > census (stale) > jup (stale)."""
    coin = c.get("coin") or {}
    cen, dan, rc = c.get("census"), c.get("dan"), c.get("rc")
    jn = _poz(coin.get("holders"))
    jts = coin.get("ts")
    red = []
    if cen and _poz(cen[1]) and _svjez(cen[0], "census", now):
        red.append((int(cen[1]), "census", cen[0]))
    if jn and jts is not None and now - jts <= FRESH_S["liq"]:   # paket 1: Jupiter's row is "now" for 12 h
        red.append((int(jn), "jup", jts))
    if dan and _poz(dan[1]):
        red.append((int(dan[1]), "day", dan[0]))
    if rc and _poz(rc[1]):
        red.append((int(rc[1]), "rc", rc[0]))
    if cen and _poz(cen[1]):
        red.append((int(cen[1]), "census", cen[0]))
    if jn:
        red.append((int(jn), "jup", jts))
    return red[0] if red else None


# ---------- reading the sources ----------------------------------------------------------------------------------------

def popis(cons):
    """{mint: symbol or None}: the tokens that have a page today (see the module text)."""
    out = {}
    for m, sym in _q(cons.get("midcap"), "SELECT mint, symbol FROM tokens WHERE member=1"):
        if m:
            out[m] = sym
    lst = _q(cons.get("veliki"), "SELECT v FROM kv WHERE k='list'")
    try:
        lst = json.loads(lst[0][0]) if lst else {}
    except (TypeError, ValueError):
        lst = {}
    for x in (lst or {}).get("tokens") or []:
        if isinstance(x, dict) and x.get("mint"):
            out.setdefault(x["mint"], x.get("symbol"))
    for m, sym in _q(cons.get("public"), "SELECT mint, symbol FROM coins WHERE rank IS NOT NULL"):
        if m:
            out.setdefault(m, sym)
    return out


def _u_dijelovima(con, sql_head, mints, n=500):
    for i in range(0, len(mints), n):
        part = mints[i:i + n]
        yield from _q(con, sql_head.format(",".join("?" * len(part))), part)


def cinjenice(cons, mints, census=None):
    """{mint: facts for sastavi()} read in batches from the open read-only connections."""
    ms = list(dict.fromkeys(mints))
    out = {m: {} for m in ms}
    mc = cons.get("midcap")
    for m, tid, sym, pool, dex in _u_dijelovima(mc, "SELECT mint, id, symbol, pool, dex FROM tokens WHERE mint IN ({})",
                                                ms):
        out[m]["token"] = {"id": tid, "symbol": sym, "pool": pool, "dex": dex}
        if tid is not None:
            s = _q(mc, "SELECT ts, px, mc, liq, v24 FROM snap WHERE id=? ORDER BY ts DESC LIMIT 1", (tid,))
            if s:
                out[m]["snap"] = dict(zip(("ts", "px", "mc", "liq", "v24"), s[0]))
    for m, ts, n in _u_dijelovima(mc, "SELECT mint, MAX(ts), holders FROM safety WHERE mint IN ({}) GROUP BY mint", ms):
        if n:
            out[m]["rc"] = (ts, n)
    for row in _u_dijelovima(cons.get("kvaliteta"), "SELECT mint, symbol, liq, mcap, fdv, vol24, ts FROM klasa WHERE "
                                                    "mint IN ({})", ms):
        out[row[0]]["klasa"] = dict(zip(("symbol", "liq", "mcap", "fdv", "vol24", "ts"), row[1:]))
    for row in _u_dijelovima(cons.get("public"), "SELECT mint, symbol, price, liq, mcap, fdv, vol24, holders, updated "
                                                 "FROM coins WHERE mint IN ({})", ms):
        out[row[0]]["coin"] = dict(zip(("symbol", "price", "liq", "mcap", "fdv", "vol24", "holders", "ts"), row[1:]))
    for m, day, n in _u_dijelovima(cons.get("dugo"), "SELECT mint, MAX(day), n FROM holders WHERE mint IN ({}) AND n > 0 "
                                                     "GROUP BY mint", ms):
        out[m]["dan"] = (day, n)
    for m, (ts, n) in (census or {}).items():
        if m in out:
            out[m]["census"] = (ts, n)
    return out


def census_za(con, chain=CHAIN):
    """{mint: (ts, n)} of the census hook table (empty until HELIUS-POSLOVI fills it). Never raises."""
    return {m: (ts, n) for m, n, ts in _q(con, "SELECT mint, n, ts FROM census WHERE chain=? AND n > 0", (chain,))}


def sastavi_bnb(d, now):
    """One BNB Chain row of zapis from a bnb/pogled.za_zapis value set (one pool, one time per reading)."""
    r = {k: None for k in KOLONE}
    r.update(chain=BNB, mint=d["token"], symbol=d.get("symbol"), pool=d.get("pool"), dex=d.get("dex"), updated_ts=int(now))
    flags = set()
    ts, src = d.get("ts"), d.get("src") or "dex"
    if _poz(d.get("price")):
        r.update(price=_poz(d["price"]), price_src=d.get("price_src") or src, price_ts=d.get("price_ts") or ts)
    if _poz(d.get("mcap")):
        r.update(mcap=_poz(d["mcap"]), mcap_kind="mc", mcap_src=src, mcap_ts=ts)
    elif _poz(d.get("fdv")):
        r["mcap_kind"] = "fdv"
        flags.add(FDV_UMJESTO_MC)
    else:
        r["mcap_kind"] = "nema"
    if _poz(d.get("fdv")):
        r.update(fdv=_poz(d["fdv"]), fdv_src=src, fdv_ts=ts)
    if _f(d.get("liq")) is not None:
        r.update(liq=_f(d["liq"]), liq_kind="pool", liq_src=src, liq_ts=ts)
        flags.add(JEDAN_POOL)
    if _f(d.get("vol24")) is not None:
        r.update(vol24=_f(d["vol24"]), vol24_kind="pool", vol24_src=src, vol24_ts=ts)
    nema = [p for p in POLJA if r[p] is None]
    staro = stara_polja(r, now)
    if staro:
        flags.add(STARO)
    if nema:
        flags.add(NEMA)
    order = (STARO, JEDAN_POOL, NE_SLAZU, FDV_UMJESTO_MC, NEMA)
    r["kvaliteta"] = ",".join(f for f in order if f in flags) or OK
    r["staro"], r["nema"] = ",".join(staro) or None, ",".join(nema) or None
    return r


def bnb_redovi(now, bnb_path):
    """[zapis row] of the BNB tokens bnb/pogled prints values for ([] without bnb.db). Never raises."""
    if not bnb_path or not os.path.exists(bnb_path) or not os.path.getsize(bnb_path):
        return []
    try:
        from bnb import pogled
        vals = pogled.za_zapis(path=bnb_path, now=now)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for d in vals:
        try:
            out.append(sastavi_bnb(d, now))
        except Exception:  # noqa: BLE001 - one token's bad data never stops the pass
            continue
    return out


def _bnb_prolaz(con, now, bnb_path, path, log):
    """The BNB step of prolaz: -> rows written (0 on any failure; the Solana rows are never affected)."""
    try:
        rows = bnb_redovi(now, bnb_path)
        if not rows:
            return 0
        own = con is None
        con = con or connect(path)
        try:
            return spremi(con, rows)
        finally:
            if own:
                con.close()
    except Exception as e:  # noqa: BLE001
        log(f"zapis: BNB nije zapisan ({type(e).__name__}: {e})")
        return 0


def spremi(con, rows):
    if not rows:
        return 0
    cols = ",".join(KOLONE)
    upd = ",".join(f"{k}=excluded.{k}" for k in KOLONE if k not in ("chain", "mint"))
    con.executemany(f"INSERT INTO zapis ({cols}) VALUES ({','.join('?' * len(KOLONE))}) ON CONFLICT(chain, mint) DO "
                    f"UPDATE SET {upd}", [tuple(r[k] for k in KOLONE) for r in rows])
    con.commit()
    return len(rows)


def prolaz(now=None, log=print, path=None, paths=None):
    """One pass: read the sources, write one row per page token. No network. Never raises.
    Scheduled every 10 min (run_sched.py, job "zapis": `python3 zapis/pisi.py prolaz`, see main()).
    Returns {"tokeni", "zapisano", "kvaliteta": {flag: count}} ({"greska": text} on a failure)."""
    now = int(now or time.time())
    p = dict(paths or izvori_putovi())
    bnb_path = p.pop("bnb", None)   # read by bnb/pogled itself (_bnb_prolaz); tests without it skip the BNB step
    cons = {k: _ro(v) for k, v in p.items()}
    try:
        mints = popis(cons)
        if not mints:
            nb = _bnb_prolaz(None, now, bnb_path, path, log)
            return dict({"tokeni": 0, "zapisano": 0, "kvaliteta": {}}, **({"bnb": nb} if nb else {}))
        out = connect(path)
        try:
            facts = cinjenice(cons, list(mints), census_za(out))
            rows, err = [], 0
            for m, sym in mints.items():
                try:
                    f = facts.get(m) or {}
                    f["symbol"] = sym
                    rows.append(sastavi(m, f, now))
                except Exception:  # noqa: BLE001 - one token's bad data never stops the pass
                    err += 1
            n = spremi(out, rows)
            kv = {}
            for r in rows:
                for fl in r["kvaliteta"].split(","):
                    kv[fl] = kv.get(fl, 0) + 1
            res = {"tokeni": len(mints), "zapisano": n, "kvaliteta": kv, "greske": err}
            nb = _bnb_prolaz(out, now, bnb_path, path, log)
            if nb:
                res["bnb"] = nb
            out.execute("INSERT OR REPLACE INTO kv (k, v) VALUES ('zadnji_prolaz', ?)",
                        (json.dumps(dict(res, ts=now)),))
            out.commit()
        finally:
            out.close()
        log(f"zapis: {n} tokena, " + ", ".join(f"{k} {v}" for k, v in sorted(kv.items()))
            + (f"; BNB {res['bnb']}" if res.get("bnb") else ""))
        return res
    except Exception as e:  # noqa: BLE001 - the record is a help; the collectors never depend on it
        log(f"zapis: prolaz nije uspio ({type(e).__name__}: {e})")
        return {"greska": f"{type(e).__name__}: {e}"}
    finally:
        for c in cons.values():
            if c is not None:
                c.close()


def main(argv=None):
    """The scheduler's command (run_sched.py: ["zapis/pisi.py", "prolaz"]): one pass, one line in the shared log.
    The first run on an empty data directory creates the tables, so the readers see "no row" (and behave as before the
    record existed) until a pass has something to write. Exit 0 also when there is nothing to write; 1 only when the
    pass itself failed (the scheduler prints the exit code and starts it again at the next turn)."""
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("prolaz",))
    ap.parse_args(argv)
    try:
        os.nice(10)
    except (OSError, AttributeError):
        pass
    try:
        from ops import sentry
        sentry.init("zapis")
    except Exception:  # noqa: BLE001
        pass
    try:
        connect().close()
        res = prolaz(log=lambda s: print(s, flush=True))
    except Exception as e:  # noqa: BLE001 - one line, never a traceback with paths in the shared log
        print(f"zapis: prolaz nije uspio: {type(e).__name__}", flush=True)
        return 1
    if (res or {}).get("greska"):
        return 1
    if not res.get("tokeni") and res.get("bnb"):
        print(f"zapis: 0 tokena; BNB {res['bnb']}", flush=True)
    elif not res.get("tokeni"):
        print("zapis: nema tokena sa stranicom, ništa nije zapisano", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
