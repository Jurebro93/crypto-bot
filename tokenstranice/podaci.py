"""Brojke stranice tokena, samo iz naših baza (bez mreže, sve read-only).

universe(ctx)      {mint: osnovni redak} tokena koji danas imaju stranicu: midcap.db članovi (MC 2M-200M, bondani, nisu
                   rug, meme: veliki/universe.data_judge) + lista "veliki" + top 100 (public.db, MC >= 2M); ništa ispod
                   MIN_MCAP (vlasnik: nikakvi resursi na mikrokapove), ništa iz arhive rugova, ništa što nije meme
sections(m, ctx, delay_s)   sve brojke jedne stranice (dict, JSON-sigurno):
    now        cijena, MC, likvidnost, volumen 24 h, promjena 24 h (zadnja snimka midcap.db, inače public.db / lista)
    hist       dnevne cijene, MC (cijena x ponuda iz zadnje snimke), dnevni volumen (do 180 d), likvidnost (14 d, 4 h)
    chg        promjena 7 / 30 / 90 dana iz dnevnih zatvaranja
    range      tipičan dnevni raspon (medijan (high - low) / low zadnjih 30 dana, kvartili), raspon 30 d, položaj u njemu
    m          veliki/metrics.compute: dob, stalnost volumena, beta / korelacija s BTC-om, ponašanje nakon BTC +3 %
               dana, pad od ATH-a, odbijanja s dna 30-dnevnog raspona, kategorija A / B / C
    bounces    zadnjih 5 odbijanja (dan, najbolji vrh i najgori pad u 7 dana), isto pravilo kao metrics
    calls      pozivi influencera i Telegram kanala: ČISTI (ui/kolstats: kind 'call', izmjereni, nisu kasni, nisu iz
               pretraga pobjednika, nisu botovi ni novčanici) i stariji od delay_s; MC kod poziva i ishod; zbroj; broj
               svježih (mlađih od delay_s) samo kao broj
    holders    klase holdera (holderi.db: udjeli, insajderi bez burzi / LP, HHI, top 10 bez njih, udio po burzi),
               RugCheck (midcap.db safety), broj holdera kroz vrijeme (dugo.db); nikad adrese novčanika
    listing    status po burzi iz predmemorije (holderi.db kv: javne liste burzi, CoinGecko), s izvorom; bez mreže
    lsig       listing signali stariji od delay_s s ishodom, svježi samo kao broj
    ins        insajderi i pametni novac (insajderi.db): samo zbrojevi
    ours       (samo delay_s == 0, privatna stranica) zona ulaza dnevnog pravila (veliki/intra), naši tradeovi
    enough     dovoljno podataka za indeks i AI mišljenje (ENOUGH_DAYS dnevnih cijena)
"""
import json
import os
import re
import sqlite3
import statistics
import time
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D, H = 86400, 3600
PUBLIC_DELAY_S = 86400
ENOUGH_DAYS = 7
CALLS_KEEP = 40
HANDLE = re.compile(r"[A-Za-z0-9_]{1,30}")
CHANNEL = re.compile(r"[A-Za-z0-9_]{3,40}")
POST_URL = re.compile(r"https://(?:x\.com|twitter\.com)/[A-Za-z0-9_]{1,30}/status/\d{5,25}|https://t\.me/[A-Za-z0-9_]{3,40}/\d{1,12}")


def _limits():
    try:
        from veliki import universe as U
        return U.DATA_MIN_MCAP, U.DATA_MAX_MCAP
    except Exception:  # noqa: BLE001
        return 2e6, 2e8


MIN_MCAP, MAX_MCAP = _limits()


# ---------- databases ---------------------------------------------------------------------------------------------

def default_paths():
    from holderi import store as hstore
    from insajderi import store as istore
    from league import store as lstore
    from trade import settings
    from ui import coins as K
    from veliki import midcap, store as vstore
    return {"midcap": midcap.db_path(), "veliki": vstore.db_path(),
            "dugo": os.environ.get("DUGO_DB") or os.path.join(ROOT, "dugo.db"),
            "kol": os.environ.get("KOL_DB") or os.path.join(ROOT, "kol.db"), "holderi": hstore.db_path(),
            "insajderi": istore.db_path(), "public": K.DB, "league": lstore.DB, "trade": settings.DB,
            "market": os.environ.get("MARKET_DB") or os.path.join(ROOT, "market.db")}


def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect("file:" + quote(os.path.abspath(path)) + "?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def q(con, sql, args=()):
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def one(con, sql, args=()):
    r = q(con, sql, args)
    return r[0] if r else None


class Ctx:
    """What one pass (or one private view) shares: the read-only connections, BTC, the exchange lists, the bots."""

    def __init__(self, now=None, paths=None):
        self.now = int(now or time.time())
        self.p = paths or default_paths()
        self._con, self._cache = {}, {}

    def con(self, name):
        if name not in self._con:
            self._con[name] = _ro(self.p.get(name))
        return self._con[name]

    def close(self):
        for c in self._con.values():
            if c is not None:
                c.close()
        self._con.clear()

    def memo(self, k, fn):
        if k not in self._cache:
            self._cache[k] = fn()
        return self._cache[k]

    def btc(self):
        def load():
            v = self.con("veliki")
            hourly = {int(t): p for t, p in q(v, "SELECT ts, usd FROM btc_h") if p}
            daily = [(int(t), p) for t, p in q(v, "SELECT day, usd FROM btc_d ORDER BY day") if p]
            if self.p.get("market"):   # market/makro collects BTC every hour too (veliki/store.btc_hourly)
                mc = _ro(self.p["market"])
                hourly.update({int(t): p for t, p in q(mc, "SELECT ts, usd FROM btc_h") if p})
                if mc is not None:
                    mc.close()
            return sorted(hourly.items()), daily
        return self.memo("btc", load)

    def crash(self):
        def load():
            try:
                from veliki import rule
                h = self.btc()[0]
                return rule.crash_of(h) if h else None
            except Exception:  # noqa: BLE001
                return None
        return self.memo("crash", load)

    def archived(self):
        def load():
            try:
                from rugfilter import archive
                return archive.blocked()
            except Exception:  # noqa: BLE001
                return frozenset()
        return self.memo("arch", load)

    def bots(self):
        return self.memo("bots", lambda: {h for (h,) in q(self.con("kol"), "SELECT handle FROM kols WHERE "
                                                                          "COALESCE(bot, 0) = 1")})

    def lists(self):
        """{exchange key: {"symbols", "contracts", "alpha", "ok"}} of the exchanges' public market lists (holderi.db
        kv lst:<exchange>, refreshed daily by holderi/burze); read once a pass."""
        def load():
            out = {}
            h = self.con("holderi")
            try:
                from holderi import burze
                keys = list(burze.LISTERS)
            except Exception:  # noqa: BLE001
                keys = []
            for ex in keys:
                r = one(h, "SELECT v FROM kv WHERE k=?", (f"lst:{ex}",))
                try:
                    d = json.loads(r[0]) if r else {}
                except (TypeError, ValueError):
                    d = {}
                out[ex] = {"symbols": set(d.get("symbols") or []), "contracts": set(d.get("contracts") or []),
                           "alpha": set(d.get("alpha") or []), "ts": d.get("ts")}
            return out
        return self.memo("lists", load)


def _kv_json(con, table, k):
    r = one(con, f"SELECT v FROM {table} WHERE k=?", (k,))
    try:
        return json.loads(r[0]) if r else None
    except (TypeError, ValueError):
        return None


# ---------- who has a page ----------------------------------------------------------------------------------------

def _non_meme(sym, name):
    try:
        from veliki import universe as U
        return U.non_meme(sym, name)
    except Exception:  # noqa: BLE001
        return False


def names(ctx, mints):
    """{mint: name} from veliki.db (list + history), public.db and kol.db tokens (what is there)."""
    out = {}
    for con, sql in ((ctx.con("kol"), "SELECT token, name FROM tokens"),
                     (ctx.con("veliki"), "SELECT mint, name FROM hist"), (ctx.con("veliki"), "SELECT mint, name FROM tokens"),
                     (ctx.con("public"), "SELECT mint, name FROM coins")):
        for m, n in q(con, sql):
            if m in mints and n and str(n).strip():
                out[m] = str(n).strip()[:60]
    return out


def universe(ctx):
    """{mint: {"mint", "symbol", "name", "src", "mcap", "liq", "vol24", "created_ts", "top"}} (see the module text)."""
    out = {}
    for m, sym, mcap, liq, vol, created in q(ctx.con("midcap"), "SELECT mint, symbol, mcap, liq, vol24, created_ts FROM "
                                                                "tokens WHERE member=1"):
        out[m] = {"mint": m, "symbol": sym, "mcap": mcap, "liq": liq, "vol24": vol, "created_ts": created, "src": "midcap"}
    lst = _kv_json(ctx.con("veliki"), "kv", "list") or {}
    for x in lst.get("tokens") or []:
        m = x.get("mint")
        if m and m not in out:
            out[m] = {"mint": m, "symbol": x.get("symbol"), "mcap": x.get("mcap"), "liq": x.get("liq"),
                      "vol24": x.get("vol24"), "created_ts": x.get("created_ts"), "src": "veliki"}
    for m, sym, name, mcap, liq, vol, rank in q(ctx.con("public"), "SELECT mint, symbol, name, mcap, liq, vol24, rank "
                                                                   "FROM coins WHERE rank IS NOT NULL"):
        e = out.setdefault(m, {"mint": m, "symbol": sym, "mcap": mcap, "liq": liq, "vol24": vol, "created_ts": None,
                               "src": "top"})
        e["top"], e["name"] = rank, name
    arch = ctx.archived()
    try:   # 25.11. (pumptokeni/own.py): our own pump.fun launches never get a public page
        from pumptokeni import own
        mine = own.mints()
    except Exception:  # noqa: BLE001
        mine = frozenset()
    nm = names(ctx, set(out))
    keep = {}
    for m, e in out.items():
        e.setdefault("name", None)
        e["name"] = e["name"] or nm.get(m)
        mc = e.get("mcap") or 0
        if m in arch or m in mine or _non_meme(e.get("symbol"), e.get("name")):   # 25.11.: never our own launch
            continue
        if mc < MIN_MCAP or (mc > MAX_MCAP and not e.get("top")):   # no microcaps; above 200M only the top 100
            continue
        keep[m] = e
    return keep


def out_why(ctx, mint):
    """Why a page stopped being refreshed, as a code the page words (never the collector's own text)."""
    if mint in ctx.archived():
        return "rug"
    r = one(ctx.con("midcap"), "SELECT member, why FROM tokens WHERE mint=?", (mint,))
    why = (r[1] or "") if r else ""
    if why.startswith("MC") and "ispod" in why:
        return "mc_low"
    if why.startswith("MC") and "iznad" in why:
        return "mc_high"
    if "arhiv" in why:
        return "rug"
    return "out"


# ---------- series --------------------------------------------------------------------------------------------------

OUTLIER_X = 10.0     # a daily close this many times above or below the closes around it is a bad print, not a price
WICK_X = 3.0         # a high (low) further than this from the candle's own open and close is cut back to it
BETA_MAX = 10.0      # a beta to Bitcoin beyond this is the trace of a bad print, never a measurement
RET_MIN, RET_MAX = -90.0, 900.0   # a listing signal's price "after" outside 0.1x .. 10x of its price is no price


def _bar(r):
    ts, o, h, l, c, v = r[:6]
    c = float(c or 0)
    if c <= 0:
        return None
    o, h, l = float(o or c), float(h or c), float(l or c)
    return (int(ts) // D * D, o, max(h, c, o), min(l, c, o), c, float(v or 0))


def _off(c, ref):
    return bool(ref) and ref > 0 and not (ref / OUTLIER_X <= c <= ref * OUTLIER_X)


def bad_closes(closes, vols=None, tail=None):
    """Indexes of the closes (oldest first) that are bad prints (7.12. audit, /coin/wen: one stored candle 50,000 times
    too high turned the range, the drawdown and the beta into nonsense). A close goes when it is more than OUTLIER_X
    away from the median of the (up to 3) closes before it AND of the (up to 3) after it: a real jump or a real rug
    agrees with one side and stays. At an end of the series only one side exists, so there it also has to be a close
    without traded volume. vols: volume per close (0 / None = none known); tail: the live price, which stands in for
    "the closes after" at the newest days."""
    out = set()
    for i, c in enumerate(closes):
        before = [closes[j] for j in range(max(0, i - 3), i) if j not in out]
        after = list(closes[i + 1:i + 4])
        if tail and len(after) < 3:
            after.append(tail)
        mb, ma = (_med(before) if before else None), (_med(after) if after else None)
        if mb is not None and ma is not None:
            bad = _off(c, mb) and _off(c, ma)
        else:
            side = before if ma is None else after
            traded = bool(vols and i < len(vols) and (vols[i] or 0) > 0)
            bad = len(side) >= 2 and _off(c, mb if ma is None else ma) and not traded
        if bad:
            out.add(i)
    return out


def clean_daily(bars, dust=(), px=None):
    """[(day, o, h, l, c, v)] oldest first without bad prints: a day in `dust` (a candle stored with a volume of exactly
    zero: nobody traded, its price is a stale or foreign print) keeps the previous close; a close out of the order of
    magnitude of the days around it goes (bad_closes); an open or a wick far from the candle's own body is cut back."""
    flat, prev = [], None
    for b in bars:
        if b[0] in dust:
            if prev is None:
                continue
            b = (b[0], prev, prev, prev, prev, 0.0)
        flat.append(b)
        prev = b[4]
    bad = bad_closes([b[4] for b in flat], [b[5] for b in flat], px)
    out = []
    for i, (t, o, h, l, c, v) in enumerate(flat):
        if i in bad:
            continue
        if not (c / OUTLIER_X <= o <= c * OUTLIER_X):
            o = c
        hi, lo = max(o, c), min(o, c)
        out.append((t, o, min(max(h, hi), hi * WICK_X), max(min(l, lo), lo / WICK_X), c, v))
    return out


def clean_closes(pts, vol=None, px=None):
    """[(ts, close)] without bad prints (the page layer's guard for a series stored before the cleaner existed, such as
    a frozen snapshot's). vol: {ts: volume} where known."""
    pts = [(p[0], p[1]) for p in pts or [] if p and p[1]]
    vol = vol or {}
    bad = bad_closes([c for _t, c in pts], [vol.get(t) for t, _c in pts], px)
    return [p for i, p in enumerate(pts) if i not in bad]


def daily_raw(ctx, mint):
    """([(day ts, o, h, l, c, v)] oldest first, dust days): dugo.db, veliki.db, midcap.db daily candles (the later wins a
    day), with public.db snapshots grouped by day where no candle exists (top 100 coins). Exactly what is stored."""
    rows, dust = {}, set()
    for (day, pxs) in q(ctx.con("public"), "SELECT ts / 86400 * 86400, GROUP_CONCAT(price) FROM coin_hist WHERE mint=? "
                                           "AND price > 0 GROUP BY ts / 86400 ORDER BY 1", (mint,)):
        ps = [float(x) for x in str(pxs or "").split(",") if x]
        if ps:
            rows[int(day)] = (int(day), ps[0], max(ps), min(ps), ps[-1], 0.0)
    for name, sql in (("dugo", "SELECT day, o, h, l, c, v FROM candles WHERE mint=? ORDER BY day DESC LIMIT 400"),
                      ("veliki", "SELECT ts, o, h, l, c, v FROM c1d WHERE token=? ORDER BY ts DESC LIMIT 400"),
                      ("midcap", "SELECT ts, o, h, l, c, v FROM c1d WHERE token=? ORDER BY ts DESC LIMIT 400")):
        got = q(ctx.con(name), sql, (mint,))
        has_vol = any((r[5] or 0) > 0 for r in got)   # a table that carries no volume for this token says nothing by 0
        for r in got:
            b = _bar(r)
            if b:
                rows[b[0]] = b
                (dust.add if has_vol and r[5] is not None and float(r[5]) <= 0 else dust.discard)(b[0])
    return [rows[k] for k in sorted(rows)], dust


def daily_of(ctx, mint, px=None):
    """The daily candles of daily_raw with bad prints removed (clean_daily). px: the live price (see bad_closes)."""
    raw, dust = daily_raw(ctx, mint)
    return clean_daily(raw, dust, px)[-400:]


def hourly_of(ctx, mint, now):
    rows = {}
    for name in ("veliki", "midcap"):
        for r in q(ctx.con(name), "SELECT ts, o, h, l, c, v FROM c1h WHERE token=? AND ts >= ? ORDER BY ts",
                   (mint, now - 45 * D)):
            c = float(r[4] or 0)
            if c > 0:
                rows[int(r[0])] = (int(r[0]), float(r[1] or c), float(r[2] or c), float(r[3] or c), c, float(r[5] or 0))
    return [rows[k] for k in sorted(rows)]


def _tid(ctx, mint):
    r = one(ctx.con("midcap"), "SELECT id FROM tokens WHERE mint=?", (mint,))
    return r[0] if r else None


JUP_FRESH_S = 12 * H   # the top list is stored every 3 h: a row older than this is no longer "now"
AGREE_X = 2.5          # two liquidity readings further apart than this describe different things: no verdict on depth
#                        (Jupiter's figure runs at about half of DexScreener's for a token with one pool, so 2 is the norm)


def liq_agree(a, b):
    """True when two liquidity readings of one token are both there and within AGREE_X of each other."""
    return bool(a and b and a > 0 and b > 0 and max(a, b) / min(a, b) <= AGREE_X)


# ---------- the stored record of a token (zapis/; 8.12., prijedlog 10 korak 2) ----------------------------------------
# One row per token with ONE value per field (price, market cap or FDV, liquidity, 24 h volume, holders), each with its
# own time, written every 10 minutes from the databases the numbers below come from (zapis/pisi.py). The token pages
# read it FIRST; a field the record does not have, or whose value is too old (the record's own "staro" list, checked
# again at read time), comes from the path this module always had, and the page then says how old that value is.
# No zapis.db, no table, no row: nothing is attached and every page is exactly as before. Only display code reads it.

ZAPIS_NOW = ("price", "price_ts", "mcap", "mcap_kind", "mcap_ts", "fdv", "fdv_ts", "liq", "liq_kind", "liq_ts",
             "liq_pool", "vol24", "vol24_kind", "vol24_ts")
ZAPIS_FIELDS = ("price", "mcap", "liq", "vol24")     # the fields of a "now" record a page prints, in page order


def zapis_of(mint, now=None, path=None):
    """The token's stored record as a small JSON-safe dict, or None (no database, no row, any error):
    {"now": {the ZAPIS_NOW columns that have a value, "staro": [stale fields]},
     "holders": {"n", "src", "ts", "staro": 0 | 1} or None}. Never raises."""
    try:
        from zapis import citaj
        r = citaj.za_token(mint, path=path, now=now)
    except Exception:  # noqa: BLE001 - the record is a help; a page never depends on it
        return None
    return _zapis_shape(r) if r else None


def zapisi_of(mints, now=None, path=None, chain="solana"):
    """{mint: the zapis_of() dict} of every token in `mints` the record holds, in one read (8.12., prijedlog 10 korak 3:
    the lists). {} without the database or on any error, so a list is exactly as before. Never raises."""
    try:
        from zapis import citaj
        rows = citaj.za_tokene(list(mints or ()), chain=chain, path=path, now=now)
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for m, r in (rows or {}).items():
        try:
            out[m] = _zapis_shape(r)
        except Exception:  # noqa: BLE001 - one bad row never costs the list its other rows
            continue
    return out


def list_view(z=None, mcap=None, liq=None, vol24=None, price=None, ts=None, src="dex", fdv_only=False):
    """The numbers one list row prints (8.12., prijedlog 10 korak 3), by the rule of its token page (liq_view): each
    of price, market cap, liquidity and 24 h volume is the record's while it is fresh, else the list's own value.
    z: the token's zapis_of() dict or None. The list's own values: mcap (the value the list stores, which may be the
    fully diluted one: fdv_only says so), liq, vol24, price, their time ts and src ("jup": the list is Jupiter's top
    list, so its liquidity covers every pool; else one pool). Returns
      {"price", "mcap", "fdv_only", "liq", "liq_kind", "vol24", "vol24_kind", "zapis": bool}
    where mcap is the value to print and fdv_only = True when it is the fully diluted value (the list's own flag while
    the record has no fresh market cap of its own). liq_kind / vol24_kind are None without a record (the list never
    named them). Without z every value is the list's own, untouched."""
    base = {"price": price, "mcap": mcap, "fdv_only": bool(fdv_only), "liq": liq, "liq_kind": None, "vol24": vol24,
            "vol24_kind": None, "zapis": False}
    if not isinstance(z, dict) or not isinstance(z.get("now"), dict):
        return base
    v = liq_view({"ts": ts, "price": price, "mcap": mcap, "liq": liq, "vol24": vol24, "src": src, "zapis": z["now"]})
    out = dict(base, price=v.get("price"), liq=v.get("liq"), vol24=v.get("vol24"), zapis=True)
    if v.get("mcap_kind") == "fdv":
        out.update(mcap=v.get("fdv"), fdv_only=True)
    elif v.get("mcap_kind") == "mc":
        out.update(mcap=v.get("mcap"), fdv_only=False)
    rec = z["now"]
    if "liq" not in (v.get("pad") or {}) and rec.get("liq") is not None and "liq" not in (rec.get("staro") or ()):
        out["liq_kind"] = v.get("liq_kind")
    if "vol24" not in (v.get("pad") or {}) and rec.get("vol24") is not None and "vol24" not in (rec.get("staro") or ()):
        out["vol24_kind"] = v.get("vol24_kind")
    return out


def _zapis_shape(r):
    """zapis_of's dict of one record row (zapis.citaj)."""
    staro = [x for x in r.get("staro_lista") or []]
    nw = {k: r[k] for k in ZAPIS_NOW if r.get(k) is not None}
    nw["staro"] = [x for x in staro if x != "holders"]
    ho = None
    if r.get("holders") and r.get("holders_src"):
        ho = {"n": int(r["holders"]), "src": r["holders_src"], "ts": r.get("holders_ts"), "staro": int("holders" in staro)}
    return {"now": nw, "holders": ho}


def _zapis(ctx, mint):
    """One read of the record per token and pass (now_of and holders_of share it)."""
    return ctx.memo(("zapis", mint), lambda: zapis_of(mint, ctx.now, ctx.p.get("zapis")))


def now_of(ctx, mint, base=None):
    """The newest numbers: midcap.db snap, else public.db coins, else the universe row. The stored record keeps liq and
    vol24 exactly as they always were (with a snap row: the one pool DexScreener's batch call returned, which is not
    always the deepest and never the whole token); 7.12. (audit coin-1) the all-pool reading Jupiter reports goes next
    to it as liq_all / vol24_all while the list row is fresh. Pages read the record through liq_view().
    8.12.: the token's stored record (zapis/), when there is one, goes next to these as "zapis"; liq_view() reads it
    first. The fields above stay as they are (the sitemap rule and the stored pages.mcap / vol24 read them)."""
    out = _now_old(ctx, mint, base)
    z = _zapis(ctx, mint)
    if z:
        out["zapis"] = z["now"]
    return out


def _now_old(ctx, mint, base=None):
    out = None
    tid = _tid(ctx, mint)
    if tid is not None:
        r = one(ctx.con("midcap"), "SELECT ts, px, mc, liq, v24, c24, b24, s24, c1h FROM snap WHERE id=? "
                                   "ORDER BY ts DESC LIMIT 1", (tid,))
        if r and r[1]:
            out = {"ts": r[0], "price": r[1], "mcap": r[2], "liq": r[3], "vol24": r[4], "chg24": r[5],
                   "buys24": r[6], "sells24": r[7], "chg1h": r[8], "src": "dex"}
    r = one(ctx.con("public"), "SELECT updated, price, mcap, liq, vol24, chg24h, buys24, sells24, chg1h, holders "
                               "FROM coins WHERE mint=?", (mint,))
    if r and r[1]:
        if out is None:
            return {"ts": r[0], "price": r[1], "mcap": r[2], "liq": r[3], "vol24": r[4], "chg24": r[5], "buys24": r[6],
                    "sells24": r[7], "chg1h": r[8], "holders": r[9], "src": "jup"}
        if r[3] and ctx.now - (r[0] or 0) <= JUP_FRESH_S:
            out.update(liq_all=r[3], vol24_all=r[4], ts_all=r[0])
    if out is not None:
        return out
    b = base or {}
    return {"ts": None, "price": None, "mcap": b.get("mcap"), "liq": b.get("liq"), "vol24": b.get("vol24"),
            "chg24": None, "src": "list"}


def liq_view(nw):
    """A copy of a "now" record with the ONE liquidity and ONE 24 h volume a page prints, and their definition:
      liq_kind "all"   every pool together, as Jupiter reports it (liq_all, or a record read from the top list);
      liq_kind "pool"  the one pool we read: one of possibly many.
    liq_pool / vol24_pool keep the one-pool reading next to an "all" figure; liq_agree says the two readings describe
    the same depth (only then does the page give a verdict on it). A record that already went through here is kept.
    8.12. (zapis/): with a stored record next to the numbers ("zapis", see now_of) each field comes from the record
    first; a field the record holds only as a stale value keeps the value computed here, and "pad" says from when
    that value is ({field: ts}), which the page prints. Without "zapis" the result is what it always was. Also set:
      vol24_kind  what the printed 24 h volume covers ("all" | "pool")
      mcap_kind   "fdv" when only the fully diluted value is known: mcap is then None and "fdv" holds the value,
                  so no page calls it a market cap."""
    nw = dict(nw or {})
    if nw.get("liq_kind"):
        return nw
    t_liq = nw.get("ts")
    if nw.get("liq_all"):
        nw.update(liq_pool=nw.get("liq"), vol24_pool=nw.get("vol24"), liq=nw["liq_all"],
                  vol24=nw.get("vol24_all") or nw.get("vol24"), liq_kind="all")
        t_liq = nw.get("ts_all") or t_liq
    else:
        nw["liq_kind"] = "all" if nw.get("src") == "jup" else "pool"
    nw["vol24_kind"] = nw["liq_kind"]
    z = nw.get("zapis")
    if isinstance(z, dict):
        _zapis_view(nw, z, t_liq)
    nw["liq_agree"] = int(liq_agree(nw.get("liq"), nw.get("liq_pool")))
    return nw


def _zapis_view(nw, z, t_liq):
    """liq_view's record step, in place: nw is today's view, z the record's "now" part, t_liq the time of today's
    liquidity and volume."""
    staro, pad = set(z.get("staro") or ()), {}
    if z.get("price"):
        if "price" in staro:
            pad["price"] = nw.get("ts")
        else:
            nw["price"] = z["price"]
    if z.get("mcap_kind") == "fdv" and z.get("fdv"):
        if "fdv" in staro:
            pad["mcap"] = nw.get("ts")
        else:
            nw.update(mcap=None, mcap_kind="fdv", fdv=z["fdv"])
    elif z.get("mcap"):
        if "mcap" in staro:
            pad["mcap"] = nw.get("ts")
        else:
            nw.update(mcap=z["mcap"], mcap_kind="mc")
    if z.get("liq") is not None and z.get("liq_kind") in ("all", "pool"):
        if "liq" in staro:
            pad["liq"] = t_liq
        else:
            nw.update(liq=z["liq"], liq_kind=z["liq_kind"], liq_ts=z.get("liq_ts"),
                      liq_pool=z.get("liq_pool") if z["liq_kind"] == "all" else None)
    if z.get("vol24") is not None and z.get("vol24_kind") in ("all", "pool"):
        if "vol24" in staro:
            pad["vol24"] = t_liq
        else:
            nw.update(vol24=z["vol24"], vol24_kind=z["vol24_kind"])
    pad = {k: int(v) for k, v in pad.items() if v and nw.get(k) is not None}
    if pad:
        nw["pad"] = pad


def liq_kind(nw):
    """The definition of a record's printed liquidity (see liq_view)."""
    return liq_view(nw)["liq_kind"]


def liq_hist(ctx, mint, now):
    tid = _tid(ctx, mint)
    if tid is None:
        return []
    return [(int(t), int(liq or 0), int(v or 0)) for t, liq, v in
            q(ctx.con("midcap"), "SELECT MAX(ts), liq, v24 FROM snap WHERE id=? AND ts >= ? GROUP BY ts / 14400 "
                                 "ORDER BY 1", (tid, now - 14 * D)) if liq]


def _ago(daily, days):
    if not daily:
        return None
    t = daily[-1][0] - days * D
    old = [c for c in daily if c[0] <= t]
    if not old or old[-1][0] < t - 3 * D:
        return None
    return round((daily[-1][4] / old[-1][4] - 1) * 100, 2) if old[-1][4] else None


def _med(xs):
    xs = sorted(x for x in xs if x is not None)
    return statistics.median(xs) if xs else None


def _q(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    i = int(k)
    return xs[i] if i + 1 >= len(xs) else xs[i] + (xs[i + 1] - xs[i]) * (k - i)


def range_of(daily, now):
    """Typical daily range of the last 30 completed days and where the price stands in the 30-day range. 7.12. (audit
    coin-9): the range includes the day that is still running, so the position is always between 0 and 100."""
    done = [c for c in daily if c[0] + D <= now][-30:]
    rs = [(c[2] - c[3]) / c[3] * 100 for c in done if c[3] > 0]
    if len(rs) < 5:
        return None
    span = done + [c for c in daily if c[0] > done[-1][0]]
    lo, hi = min(c[3] for c in span), max(c[2] for c in span)
    last = daily[-1][4]
    return {"n": len(rs), "med": round(_med(rs), 2), "p25": round(_q(rs, 0.25), 2), "p75": round(_q(rs, 0.75), 2),
            "lo30": lo, "hi30": hi,
            "pos30": round(min(100.0, max(0.0, (last - lo) / (hi - lo) * 100)), 1) if hi > lo else None,
            "width30": round((hi / lo - 1) * 100, 1) if lo > 0 else None}


def bounce_list(daily, crash=None, keep=5):
    """The last `keep` bounces from the bottom 20 % of the trailing 30-day range (veliki/metrics' rule: one per episode
    of consecutive days in the zone, its first day)."""
    out = []
    prev = None
    for i in range(30, len(daily) - 1):
        t = daily[i][0]
        if crash is not None:
            try:
                if crash.overlaps(t, t + D - 1):
                    continue
            except Exception:  # noqa: BLE001
                pass
        w = daily[i - 30:i]
        lo, hi = min(c[3] for c in w), max(c[2] for c in w)
        c = daily[i][4]
        if hi <= lo or not (lo <= c <= lo + 0.2 * (hi - lo)):
            continue
        same, prev = prev is not None and i == prev + 1, i
        if same:
            continue
        nxt = daily[i + 1:i + 8]
        if len(nxt) < 3:
            continue
        out.append({"ts": t, "up7": round((max(x[2] for x in nxt) / c - 1) * 100, 1),
                    "dn7": round((min(x[3] for x in nxt) / c - 1) * 100, 1)})
    return out[-keep:]


# ---------- the ONE range (raspon/, 8.12., prijedlog 5) ---------------------------------------------------------------
# The pages show the range of raspon/ (a declared range that keeps its bounds until the price breaks them) and nothing
# else. range_of / bounce_list above stay as they are (the stored snapshot keeps them, the sitemap rule reads its day
# count, the typical daily range stays on the page); only their 30-day range and the bounces off its bottom are no
# longer passed to the pages: a second "range" with its own low and its own bounces would contradict the first.
OLD_RANGE = ("lo30", "hi30", "pos30", "width30")
OLD_BOUNCES = ("bounce_n", "hit15", "med_up7", "med_dn7")
SMJER_DIO = 0.25   # internal: the middle of a range moved by at least this share of the earlier range's height


def bez_starog_raspona(d):
    """A copy of a page's numbers without the old 30-day range (its low, high, width, the position in it) and without
    the bounces off its bottom (the list and the counts in m). The typical daily range (med, p25, p75, n) stays.
    The stored snapshot itself is not touched."""
    if not d:
        return d
    d = dict(d)
    if d.get("range"):
        d["range"] = {k: v for k, v in d["range"].items() if k not in OLD_RANGE}
    if d.get("m"):
        d["m"] = {k: v for k, v in d["m"].items() if k not in OLD_BOUNCES}
    if "bounces" in d:
        d["bounces"] = []
    return d


def raspon_of(mint, now=None, path=None):
    """raspon.citaj.za_token(mint) (see that module for the row), None without a row or on any failure."""
    try:
        from raspon import citaj
        return citaj.za_token(mint, now, path)
    except Exception as e:  # noqa: BLE001 - a page never breaks over the range
        print(f"raspon {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def povijest_of(mint, path=None):
    """raspon.citaj.povijest(mint): the token's declared ranges, newest first; [] on any failure."""
    try:
        from raspon import citaj
        return citaj.povijest(mint, path=path) or []
    except Exception as e:  # noqa: BLE001
        print(f"raspon {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return []


def smjer(r, pov):
    """Where the range is heading, from the declared ranges alone (raspon.citaj.povijest, newest first): the live
    range (status "raspon") or, for a token not in a range now, its last ended one, against the range declared just
    before it. Higher = both bounds above the earlier ones and the middle moved by at least SMJER_DIO of the earlier
    range's height (in log terms, so it reads the same at any price); lower the same way down; anything else holds
    the level.
    -> {"kamo": "gore" | "dolje" | "isto", "zivi": bool, "sada": range, "prije": range} or None (no earlier range,
    no range at all, a stale or unknown status). A range is {"od_ts", "do_ts", "dno", "vrh", "kako", "hodova"}."""
    import math
    if not r or not pov:
        return None
    st = r.get("status")
    if st == "raspon" and r.get("od_ts") is not None:
        key, zivi = r["od_ts"], True
    elif st == "nema" and r.get("zadnji"):
        key, zivi = r["zadnji"]["od_ts"], False
    else:
        return None
    po = sorted((e for e in pov if e.get("od_ts") is not None), key=lambda e: e["od_ts"], reverse=True)
    i = next((k for k, e in enumerate(po) if e["od_ts"] == key), None)
    if i is None or i + 1 >= len(po):
        return None
    sada, prije = po[i], po[i + 1]
    try:
        lo, hi, plo, phi = (float(x) for x in (sada["dno"], sada["vrh"], prije["dno"], prije["vrh"]))
        if min(lo, hi, plo, phi) <= 0 or phi <= plo:
            return None
        pomak = (math.log(lo * hi) - math.log(plo * phi)) / 2 / math.log(phi / plo)
    except (TypeError, ValueError, KeyError):
        return None
    if lo > plo and hi > phi and pomak >= SMJER_DIO:
        kamo = "gore"
    elif lo < plo and hi < phi and pomak <= -SMJER_DIO:
        kamo = "dolje"
    else:
        kamo = "isto"
    return {"kamo": kamo, "zivi": zivi, "sada": sada, "prije": prije}


def pojas(mint, now=None, path=None):
    """The range band of the token's chart (the chart package draws it; nothing here draws):
        {"status": the raspon status (raspon / nema / malo / ceka / zastarjelo / izvan),
         "sada": {"dno", "vrh", "od_ts"} | None    the declared range live now; only with status "raspon" (a stale
                                                     reading is never "in a range now")
         "ranije": [{"od_ts", "do_ts", "dno", "vrh", "kako"}]   the token's ended ranges, oldest first
                                                     (kako: dolje / gore / izblijedio / rupa)}
    None when the token has no range row (never computed, no raspon.db). Never raises."""
    r = raspon_of(mint, now, path)
    if not r:
        return None
    sada = ({"dno": r["dno"], "vrh": r["vrh"], "od_ts": r["od_ts"]}
            if r.get("status") == "raspon" and r.get("u_rasponu") and r.get("dno") and r.get("vrh") else None)
    ranije = sorted(({k: e.get(k) for k in ("od_ts", "do_ts", "dno", "vrh", "kako")}
                     for e in povijest_of(mint, path) if e.get("do_ts") is not None), key=lambda e: e["od_ts"])
    return {"status": r.get("status"), "sada": sada, "ranije": ranije}


def raspon_svjez(now=None, path=None):
    """Is the range data fresh: the last pass of the range job (kv pokrivenost) is no older than a row may be before
    the readers call it stale (raspon/citaj.py). An empty list then means "no tracked token is in a range now"; a
    stale one means we cannot say. False without raspon.db or on any failure."""
    try:
        from raspon import citaj, jezgra
        ts = (citaj.pokrivenost(path) or {}).get("ts")
        if not ts:
            return False
        now = time.time() if now is None else now
        return now - float(ts) <= float(jezgra.parametri()["citanje_max_h"]) * 3600
    except Exception as e:  # noqa: BLE001
        print(f"raspon: svjezina: {type(e).__name__}: {e}"[:200], flush=True)
        return False


def u_rasponu(now=None, path=None, stanje=None):
    """The tokens in a declared range now that a list may show, the price closest to the low first
    (raspon.citaj.u_rasponu_sada) without the tokens the quality gate keeps off every list (kvaliteta/vrata.stanje:
    "prikaz"; dead tokens are not listed). The ONE count of "tokens in a range now" on the site (the app list, the
    public calls page). [] without raspon.db, with a stale pass or on any failure. stanje: test seam (mint -> dict)."""
    try:
        from raspon import citaj
        rows = citaj.u_rasponu_sada(now=now, path=path)
    except Exception as e:  # noqa: BLE001
        print(f"raspon: lista: {type(e).__name__}: {e}"[:200], flush=True)
        return []
    if not rows:
        return []
    if stanje is None:
        from kvaliteta import vrata
        stanje = vrata.stanje
    from kvaliteta import zdravlje
    out = []
    for r in zdravlje.bez(rows, lambda x: x["mint"]):   # 25.12.: nor one that looks staged
        try:
            ok = bool((stanje(r["mint"]) or {}).get("prikaz"))
        except Exception:  # noqa: BLE001 - a gate that cannot answer never puts a token on a list
            ok = False
        if ok:
            out.append(r)
    return out


M_KEYS = ("age_d", "age_bucket", "pers30", "pers90", "cv30", "vol_day_avg30", "beta_d", "corr_d", "beta_4h", "corr_4h",
          "btc_up_n", "btc_up_hit", "btc_up_24h", "btc_up_72h", "btc_up72_n", "btc_up72_k", "dd_ath", "ath_ts",
          "days_history", "bounce_n", "hit15", "med_up7", "med_dn7", "cat", "score")


def metrics_of(ctx, daily, hourly, created_ts, now):
    if len(daily) < 5:
        return {}
    try:
        from veliki import metrics
        h, d = ctx.btc()
        m = metrics.compute(daily, hourly, d, h, created_ts, now, ctx.crash())
    except Exception as e:  # noqa: BLE001 - one token's bad data never stops the pass
        return {"error": type(e).__name__}
    for k in ("beta_d", "beta_4h"):   # 7.12. (audit coin-4): "beta -19,036" is a bad candle, not a measurement
        if m.get(k) is not None and abs(m[k]) > BETA_MAX:
            m[k] = None
    return {k: m.get(k) for k in M_KEYS}


# ---------- calls -----------------------------------------------------------------------------------------------------

def caller_of(handle):
    """("x", handle) / ("tg", channel) for a public caller, None for anything else (wallets, internal names)."""
    h = str(handle or "")
    if h.startswith("tg:"):
        ch = h[3:]
        return ("tg", ch) if CHANNEL.fullmatch(ch) else None
    return ("x", h) if HANDLE.fullmatch(h) else None


def calls_of(ctx, mint, now, delay_s):
    """Clean, measured calls older than delay_s (+ the fresh ones' count); with delay_s 0 every call, clean marked."""
    from ui import kolstats as KS
    k = ctx.con("kol")
    cut = int(now - delay_s)
    bots = ctx.bots()
    qs = ",".join("?" * len(KS.BIASED_SOURCES))
    cols = {r[1] for r in q(k, "PRAGMA table_info(calls)")}
    if {"pre2h", "source", "bad"} <= cols:
        rows = q(k, f"""SELECT handle, ts, url, mcap0, r1h, r24h, max24, CASE WHEN max24 IS NOT NULL AND bad IS NULL
            AND COALESCE(pre2h, 0) < 1.0 AND COALESCE(source, '') NOT IN ({qs}) THEN 1 ELSE 0 END,
            CASE WHEN bad IS NULL AND ROW_NUMBER() OVER (PARTITION BY handle, bad IS NULL ORDER BY ts, rowid) = 1
            THEN 1 ELSE 0 END FROM calls
            WHERE token = ? AND kind = 'call' AND ts < ? ORDER BY ts DESC LIMIT 400""", (*KS.BIASED_SOURCES, mint, cut))
    else:   # an older kol.db without the cleanliness columns: a measured call counts as clean
        rows = q(k, "SELECT handle, ts, url, mcap0, r1h, r24h, max24, CASE WHEN max24 IS NOT NULL THEN 1 ELSE 0 END, "
                    "ROW_NUMBER() OVER (PARTITION BY handle ORDER BY ts, rowid) = 1 FROM calls "
                    "WHERE token = ? AND kind = 'call' AND ts < ? ORDER BY ts DESC LIMIT 400", (mint, cut))
    out = []
    for h, ts, url, mc0, r1, r24, mx, clean, prvi in rows:
        who = caller_of(h)
        if not who or h in bots:
            continue
        if delay_s and not clean:
            continue
        out.append({"kind": who[0], "who": who[1], "ts": int(ts), "url": url if url and POST_URL.fullmatch(url) else None,
                    "mcap0": mc0, "r1h": r1, "r24h": r24, "max24": mx, "clean": int(bool(clean)),
                    # 21.12. (provjera): the account's first call on the token, as ui/kolstats.source counts it (rn = 1)
                    "prvi": int(bool(prvi))})
    cl = [c for c in out if c["clean"] and c["max24"] is not None]
    r1 = [c["r1h"] for c in cl if c["r1h"] is not None]
    r24 = [c["r24h"] for c in cl if c["r24h"] is not None]
    stats = {"n": len(cl), "callers": len({(c["kind"], c["who"]) for c in cl}),
             "up1h": round(sum(1 for x in r1 if x > 0) / len(r1), 3) if r1 else None,
             "hit15": round(sum(1 for c in cl if (c["max24"] or 0) >= KS.HIT) / len(cl), 3) if cl else None,
             "med24": round(_med(r24), 4) if r24 else None,
             "rug": round(sum(1 for x in r24 if x <= KS.RUG) / len(r24), 3) if r24 else None,
             "first": min((c["ts"] for c in cl), default=None), "tg": sum(1 for c in cl if c["kind"] == "tg")}
    fresh = one(k, "SELECT COUNT(*) FROM calls WHERE token = ? AND kind = 'call' AND ts >= ? AND handle NOT LIKE 'w:%'",
                (mint, cut)) if delay_s else None
    return {"list": out[:CALLS_KEEP], "stats": stats, "fresh": int(fresh[0]) if fresh else 0}


# ---------- holders, listings, insiders ---------------------------------------------------------------------------------

def _ex_name(k):
    try:
        from holderi import burze
        return burze.NAMES.get(k, k)
    except Exception:  # noqa: BLE001
        return k


def holders_of(ctx, mint):
    out = {}
    r = one(ctx.con("holderi"), "SELECT ts, data FROM profile WHERE mint=? ORDER BY ts DESC LIMIT 1", (mint,))
    if r:
        try:
            d = json.loads(r[1] or "{}")
        except ValueError:
            d = {}
        out.update(ts=r[0], shares={k: round(float(v or 0), 2) for k, v in (d.get("shares") or {}).items()},
                   insider_ex=d.get("insider_ex"), hhi=d.get("hhi"), top10_ex=d.get("top10_ex"), n_top=d.get("n"),
                   exchanges={_ex_name(k): round(float(v or 0), 2) for k, v in (d.get("exchanges") or {}).items()
                              if k != "nepoznata" and (v or 0) > 0})
        unk = (d.get("exchanges") or {}).get("nepoznata")
        if unk:
            out["exchange_unknown"] = round(float(unk), 2)
    s = one(ctx.con("midcap"), "SELECT ts, top10, holders, lp_locked, insiders, dev_pct, mint_auth, freeze_auth, danger "
                               "FROM safety WHERE mint=? ORDER BY ts DESC LIMIT 1", (mint,))
    if s:
        try:
            danger = json.loads(s[8] or "[]")[:5]
        except ValueError:
            danger = []
        out["rc"] = {"ts": s[0], "top10": s[1], "holders": s[2], "lp_locked": s[3], "insiders": s[4], "dev_pct": s[5],
                     "mint_auth": s[6], "freeze_auth": s[7], "danger": [str(x)[:80] for x in danger]}
    dugo = ctx.con("dugo")
    hist = [(int(dd), int(n)) for dd, n in q(dugo, "SELECT day, n FROM holders WHERE mint=? ORDER BY day DESC LIMIT 180",
                                            (mint,)) if n][::-1]
    if hist:
        out["hist"] = hist
    li = one(dugo, "SELECT all_cex, names FROM listings WHERE mint=? ORDER BY day DESC LIMIT 1", (mint,))
    if li and li[0]:
        out["cg_cex"] = int(li[0])
        try:
            from ui import coinseo
            out["cg_major"] = [lab for lab, _m in coinseo.cex_major(li[1])[:8]]
        except Exception:  # noqa: BLE001
            out["cg_major"] = []
    pr = one(ctx.con("public"), "SELECT holders, audit, updated FROM coins WHERE mint=?", (mint,))
    if pr:
        out["n_holders_jup"] = pr[0]
        out["jup_fresh"] = int(ctx.now - (pr[2] or 0) <= JUP_FRESH_S)
        out["jup_ts"] = pr[2]
        try:
            a = json.loads(pr[1] or "{}")
            out["jup"] = {"mint_off": a.get("mintAuthorityDisabled"), "freeze_off": a.get("freezeAuthorityDisabled"),
                          "top_pct": a.get("topHoldersPercentage"), "dev_pct": a.get("devBalancePercentage")}
        except ValueError:
            pass
    z = _zapis(ctx, mint)   # 8.12. (zapis/): the record's one holder count, read first by holder_count()
    if z and z.get("holders"):
        out["zapis"] = z["holders"]
    return out


def authority(h, jup=None):
    """{"mint": v, "freeze": v}, v = "off" | "on" | "conflict" | None: ONE answer per authority for the whole page from
    the two sources we hold (7.12. audit coin-7: RugCheck in midcap.db safety and Jupiter's audit flags in public.db
    were printed side by side, "revoked" in one table and "active" in the other). They agree, or only one has it: that
    answer. They disagree: "conflict", which the page words as "sources disagree" and never counts as a pass.
    h: the page's holders dict; jup: {"mint_off", "freeze_off"} read live (the top 100 page), else the snapshot's."""
    h = h or {}
    rc, jp = h.get("rc") or {}, (jup if jup is not None else h.get("jup")) or {}
    out = {}
    for k, rk, jk in (("mint", "mint_auth", "mint_off"), ("freeze", "freeze_auth", "freeze_off")):
        a = ("on" if rc.get(rk) else "off") if rc else None
        b = None if jp.get(jk) is None else ("off" if jp.get(jk) else "on")
        out[k] = b if a is None else a if b is None or a == b else "conflict"
    return out


def holder_count(h, live=None, top=False):
    """(n, kind) or (None, None): ONE holder count for the page, named by whose count it is (7.12. audit coin-10: the
    card said 562,312 and the table 2,010,853 under the same word). Order: "jup" Jupiter's count (`live`: the top list
    row the page was opened with; else the snapshot's while that row was fresh), "day" our own daily count (dugo.db,
    its newest day), "rc" RugCheck's (two to four times larger on the same tokens, so never mixed with the others),
    and a stale Jupiter count last. top: the token was on the top list when the snapshot was taken.
    8.12. (zapis/): the stored record's count comes first while it is fresh (h["zapis"], see holders_of): the same
    order, decided once for every page, with "census" (our own count of the holders on the chain) in front. A stale
    record count is not used: the order above decides, and holder_info() gives the time of that count."""
    i = holder_info(h, live, top)
    return i["n"], i["kind"]


def holder_info(h, live=None, top=False):
    """{"n", "kind", "ts", "pad"}: holder_count's answer with the time of the count (None when not known) and pad = 1
    when the stored record's count was too old and the count comes from the old order instead."""
    h = h or {}
    if live:
        return {"n": int(live), "kind": "jup", "ts": None, "pad": 0}
    z = h.get("zapis") or {}
    if z.get("n") and z.get("src") in HOLDER_KIND and not z.get("staro"):
        return {"n": int(z["n"]), "kind": z["src"], "ts": z.get("ts"), "pad": 0}
    pad = int(bool(z.get("n")))
    jn = h.get("n_holders_jup")
    fresh = h.get("jup_fresh") if h.get("jup_fresh") is not None else top
    hist = h.get("hist") or []
    rc = h.get("rc") or {}
    if jn and fresh:
        return {"n": int(jn), "kind": "jup", "ts": h.get("jup_ts"), "pad": pad}
    if hist and hist[-1][1]:
        return {"n": int(hist[-1][1]), "kind": "day", "ts": hist[-1][0], "pad": pad}
    if rc.get("holders"):
        return {"n": int(rc["holders"]), "kind": "rc", "ts": rc.get("ts"), "pad": pad}
    if jn:
        return {"n": int(jn), "kind": "jup", "ts": h.get("jup_ts"), "pad": pad}
    return {"n": None, "kind": None, "ts": None, "pad": 0}


def listing_of(ctx, mint, symbol):
    """[{"ex", "st": da | nesigurno | ne | nepoznato, "src"}] from the cached lists only (holderi/burze.listed's rules
    without its network steps)."""
    h = ctx.con("holderi")
    cg = (_kv_json(h, "kv", f"cg:{mint}") or {}).get("ex")
    sym = str(symbol or "").strip().upper()   # holderi/burze._sym: the lists keep symbols as the exchanges write them
    out = []
    for ex, lst in ctx.lists().items():
        name = _ex_name(ex)
        if cg and ex in cg:
            out.append({"ex": name, "st": "da", "src": "cg"})
        elif mint in lst["contracts"]:
            out.append({"ex": name, "st": "da", "src": "list", "alpha": int(mint in lst["alpha"])})
        elif not lst["symbols"]:
            out.append({"ex": name, "st": "nepoznato", "src": None})
        elif sym and sym in lst["symbols"]:
            res = (_kv_json(h, "kv", f"res:{ex}:{sym}") or {}).get("c")
            if res and mint in res:
                out.append({"ex": name, "st": "da", "src": "list"})
            elif res:
                out.append({"ex": name, "st": "ne", "src": "list"})
            else:
                out.append({"ex": name, "st": "nesigurno", "src": "list"})
        else:
            out.append({"ex": name, "st": "ne", "src": "list"})
    order = {"da": 0, "nesigurno": 1, "ne": 2, "nepoznato": 3}
    out.sort(key=lambda x: (order[x["st"]], x["ex"]))
    return out


UNKNOWN_EX = "nepoznata"   # holderi/burze: an exchange wallet whose exchange is not identified


def lsig_ret(px, p):
    """Percent move from a signal's price to a later one, None when either is no price. 7.12. (audit coin-5): the
    collector writes -1 for "never readable" (holderi/run.outcomes, so the row is not asked again) and that marker was
    read as a price ("-100.0 %"); a later price outside 0.1x .. 10x of the signal's is a bad print ("+477,247.5 %")."""
    try:
        px, p = float(px or 0), float(p or 0)
    except (TypeError, ValueError):
        return None
    if px <= 0 or p <= 0:
        return None
    r = round((p / px - 1) * 100, 1)
    return r if RET_MIN <= r <= RET_MAX else None


def lsig_of(ctx, mint, now, delay_s):
    cut = int(now - delay_s)
    rows = q(ctx.con("holderi"), "SELECT ts, kind, exchange, score, px, px_1h, px_24h, px_7d, ctl_24h FROM signals "
                                 "WHERE mint=? ORDER BY ts DESC LIMIT 30", (mint,))
    pub, fresh = [], 0
    fcut = int(now - (delay_s or D))   # "fresh" = younger than the public delay (24 h on the private page too)
    for ts, kind, ex, sc, px, p1, p24, p7, c24 in rows:
        fresh += ts >= fcut
        if ts >= cut:
            continue
        pub.append({"ts": int(ts), "kind": kind if kind in ("pre_listing", "deposit_sell") else "other",
                    "ex": _ex_name(ex) if ex and ex != UNKNOWN_EX else None, "score": round(sc or 0),
                    "r1h": lsig_ret(px, p1), "r24h": lsig_ret(px, p24), "r7d": lsig_ret(px, p7), "ctl24": c24})
    return {"list": pub[:10], "fresh": fresh}


def insiders_of(ctx, mint, now, delay_s):
    """Aggregated counts only: events, wallets that bought before / sold into them, confirmed groups, smart-money
    signals (older than delay_s; the fresh ones as a count)."""
    i = ctx.con("insajderi")
    if i is None:
        return {}
    cut = int(now - delay_s)
    fcut = int(now - (delay_s or D))
    ev = {k: (int(n), mx) for k, n, mx in q(i, "SELECT kind, COUNT(*), MAX(peak_x) FROM i2_events WHERE token=? AND "
                                               "t0 < ? GROUP BY kind", (mint, cut))}
    p = one(i, "SELECT COUNT(DISTINCT p.wallet), COUNT(DISTINCT CASE WHEN p.bought_before = 1 THEN p.wallet END), "
               "COUNT(DISTINCT CASE WHEN p.sold_into = 1 THEN p.wallet END) FROM i2_part p JOIN i2_events e ON "
               "e.eid = p.eid WHERE e.token=? AND e.t0 < ?", (mint, cut)) or (0, 0, 0)
    g = one(i, "SELECT COUNT(DISTINCT g.owner) FROM i2_part p JOIN i2_events e ON e.eid = p.eid JOIN i2_groups g ON "
               "g.owner = p.owner WHERE e.token=? AND e.t0 < ? AND g.confirmed_ts IS NOT NULL", (mint, cut)) or (0,)
    s = one(i, "SELECT COUNT(*), MAX(n_clusters) FROM i2_signals WHERE token=? AND ts < ?", (mint, cut)) or (0, None)
    fs = one(i, "SELECT COUNT(*) FROM i2_signals WHERE token=? AND ts >= ?", (mint, fcut)) or (0,)
    fe = one(i, "SELECT COUNT(*) FROM i2_events WHERE token=? AND t0 >= ?", (mint, fcut)) or (0,)
    out = {"events": sum(n for n, _m in ev.values()), "jumps": ev.get("jump", (0, None))[0],
           "call_events": ev.get("call", (0, None))[0],
           "peak_x": max((mx for _n, mx in ev.values() if mx is not None), default=None),
           "wallets": int(p[0] or 0), "before": int(p[1] or 0), "sold_into": int(p[2] or 0), "groups": int(g[0] or 0),
           "smart_sig": int(s[0] or 0), "smart_max_clusters": s[1], "fresh_sig": int(fs[0] or 0),
           "fresh_events": int(fe[0] or 0)}
    if not delay_s:
        w = one(i, "SELECT COUNT(*) FROM i2_smart WHERE last_token=? AND last_buy_ts >= ?", (mint, int(now - D))) or (0,)
        out["smart_buying_24h"] = int(w[0] or 0)
    return out


# ---------- ours (private page only) --------------------------------------------------------------------------------

def ours_of(ctx, mint, now, hourly):
    out = {"zone": None, "trades": []}
    try:
        from veliki import intra
        z = intra.zone([tuple(b[:6]) for b in hourly], now)
        out["zone"] = {k: (round(v, 12) if isinstance(v, float) else v) for k, v in z.items()
                       if k in ("ok", "why", "lo", "hi", "s_hi", "width", "n")}
    except Exception as e:  # noqa: BLE001
        out["zone"] = {"ok": False, "why": type(e).__name__}
    lg = ctx.con("league")
    for r in q(lg, "SELECT opened_ts, COALESCE(kind, 'range'), status, ret, reason, user FROM veliki_trades WHERE token=? "
                   "ORDER BY opened_ts DESC LIMIT 10", (mint,)):
        out["trades"].append({"ts": r[0], "what": f"midcap {r[1]}", "status": r[2], "ret": r[3], "why": r[4],
                              "who": r[5]})
    try:
        from trade import settings
        paper = settings.PAPER_USER
    except Exception:  # noqa: BLE001
        paper = "autopilot-paper"
    for r in q(lg, "SELECT opened_ts, source, status, ret, note FROM trades WHERE token=? AND user=? ORDER BY opened_ts "
                   "DESC LIMIT 10", (mint, paper)):
        out["trades"].append({"ts": r[0], "what": f"demo {r[1] or ''}".strip(), "status": r[2], "ret": r[3],
                              "why": None, "who": paper})
    for r in q(ctx.con("trade"), "SELECT opened_ts, mode, status, sol_in, sol_back, reason FROM positions WHERE token=? "
                                 "ORDER BY opened_ts DESC LIMIT 10", (mint,)):
        ret = (r[4] / r[3] - 1) if r[3] and r[4] is not None and r[2] == "closed" else None
        out["trades"].append({"ts": r[0], "what": f"Autopilot {r[1] or ''}".strip(), "status": r[2], "ret": ret,
                              "why": None, "who": "autopilot"})
    out["trades"].sort(key=lambda x: -(x["ts"] or 0))
    out["trades"] = out["trades"][:15]
    return out


# ---------- one page ------------------------------------------------------------------------------------------------

def sections(mint, ctx, delay_s=PUBLIC_DELAY_S, base=None):
    """Every number of one token page (see the module text)."""
    now = ctx.now
    base = base or {}
    nw = now_of(ctx, mint, base)
    raw, dust = daily_raw(ctx, mint)
    daily = clean_daily(raw, dust, nw.get("price"))[-400:]
    hourly = hourly_of(ctx, mint, now)
    hbad = bad_closes([b[4] for b in hourly], [b[5] for b in hourly], nw.get("price"))
    hclean = [b for i, b in enumerate(hourly) if i not in hbad]   # the metrics read these; our entry zone the raw bars
    sym = base.get("symbol") or one(ctx.con("midcap"), "SELECT symbol FROM tokens WHERE mint=?", (mint,))
    sym = (sym[0] if isinstance(sym, tuple) else sym) or mint[:6]
    created = base.get("created_ts") or (one(ctx.con("midcap"), "SELECT created_ts FROM tokens WHERE mint=?", (mint,))
                                         or (None,))[0]
    d = {"mint": mint, "symbol": str(sym).strip()[:20], "name": base.get("name"), "ts": now, "delay_s": delay_s,
         "src": base.get("src"), "top": base.get("top"), "now": nw}
    # 8.12. (zapis/): the market cap history is the daily closes times the supply of the page's ONE market cap (the
    # view's), so the chart ends at the figure the card shows; a token with only an FDV gets no market cap history
    v = liq_view(nw)
    supply = (v["mcap"] / v["price"]) if v.get("mcap") and v.get("price") else None
    last = daily[-180:]
    d["hist"] = {"px": [(c[0], c[4]) for c in last], "vol": [(c[0], round(c[5])) for c in last if c[5]],
                 "mc": [(c[0], round(c[4] * supply)) for c in last] if supply else [],
                 "liq": [(t, liq) for t, liq, _v in liq_hist(ctx, mint, now)]}
    d["days"] = len(raw[-400:])   # the days we hold, as before the cleaner: "enough" must not move with a bad print
    d["chg"] = {"7d": _ago(daily, 7), "30d": _ago(daily, 30), "90d": _ago(daily, 90)}
    d["range"] = range_of(daily, now)
    d["m"] = metrics_of(ctx, daily, hclean, created, now)
    d["bounces"] = bounce_list(daily, ctx.crash())
    d["calls"] = calls_of(ctx, mint, now, delay_s)
    d["holders"] = holders_of(ctx, mint)
    d["listing"] = listing_of(ctx, mint, d["symbol"])
    d["lsig"] = lsig_of(ctx, mint, now, delay_s)
    d["ins"] = insiders_of(ctx, mint, now, delay_s)
    if not delay_s:
        d["ours"] = ours_of(ctx, mint, now, hourly)
    first = [x[0] for x in (one(ctx.con("midcap"), "SELECT first_ts FROM tokens WHERE mint=?", (mint,)),
                            one(ctx.con("public"), "SELECT MIN(ts) FROM coin_hist WHERE mint=?", (mint,))) if x and x[0]]
    d["since"] = min(first) if first else None   # since when MemeSonar has measured it itself
    d["enough"] = int(d["days"] >= ENOUGH_DAYS and bool(nw.get("mcap")))
    return d


def sane(d):
    """A copy of a stored snapshot that is safe to print (the page layer calls it on every read): snapshots written
    before the cleaner existed, and frozen ones for good, can still hold a bad candle or a "no price" marker.
      - the daily closes lose their bad prints (clean_closes); when one was there, everything computed from the candles
        (range, drawdown, beta, bounces) is blanked until the next snapshot recomputes it;
      - a beta beyond BETA_MAX is blanked; the position in the range is held to 0 .. 100;
      - listing signals: a move outside RET_MIN .. RET_MAX is no price (a dash), the unknown exchange has no name."""
    if not d:
        return d
    d = dict(d)
    hist = dict(d.get("hist") or {})
    px = [tuple(x) for x in hist.get("px") or []]
    vol = {x[0]: x[1] for x in hist.get("vol") or [] if x}
    ok = clean_closes(px, vol, (d.get("now") or {}).get("price"))
    m, rg = dict(d.get("m") or {}), d.get("range")
    if len(ok) != len(px):
        keep = {t for t, _c in ok}
        hist["px"] = ok
        hist["mc"] = [x for x in hist.get("mc") or [] if x and x[0] in keep]
        d["hist"], rg, d["bounces"] = hist, None, []
        for k in ("dd_ath", "ath_ts", "beta_d", "corr_d", "bounce_n", "hit15", "med_up7", "med_dn7"):
            m[k] = None
        d["chg"] = {}
    for k in ("beta_d", "beta_4h"):
        if m.get(k) is not None and abs(m[k]) > BETA_MAX:
            m[k] = None
    if rg and rg.get("pos30") is not None:
        rg = dict(rg, pos30=min(100.0, max(0.0, rg["pos30"])))
    d["m"], d["range"] = m, rg
    d["now"] = liq_view(d.get("now"))
    ls = d.get("lsig") or {}
    if ls.get("list"):
        rows = []
        for x in ls["list"]:
            x = dict(x)
            for k in ("r1h", "r24h", "r7d"):
                if x.get(k) is not None and not (RET_MIN <= x[k] <= RET_MAX):
                    x[k] = None
            if x.get("ex") in (UNKNOWN_EX, _ex_name(UNKNOWN_EX)):
                x["ex"] = None
            rows.append(x)
        d["lsig"] = dict(ls, list=rows)
    return d


BASIS_V = 2
BASIS_MARK = '{"v": %d,' % BASIS_V   # how a stored opinion's input starts when it was written from finished sentences
BASIS_NOTE = ("Every fact is a finished sentence with its unit. Quote numbers exactly as written and never write a field "
              "name. 'The history we hold' is not the token's whole history, so never call its high an all-time high.")


def basis(d):
    """What the AI opinion is given (no address, no internal name, no cost). 7.12. (audit coin-6): finished sentences
    with units, built from the same fields the page prints, instead of raw field names and unit-less shares (the model
    quoted "days_with_volume_over_50k_share_30d is only 1" next to a table that said 100 %).
    -> {"v": BASIS_V, "note", "token", "facts": [sentence]}; json.dumps of it starts with BASIS_MARK."""
    from tokenstranice import tumac as TU
    d = bez_starog_raspona(sane(d))   # 8.12. (prijedlog 5): the opinion never quotes a second range or bare bounces
    nw, m, rg, cs, h = d.get("now") or {}, d.get("m") or {}, d.get("range") or {}, (d.get("calls") or {}).get("stats") \
        or {}, d.get("holders") or {}
    ch, ins = d.get("chg") or {}, d.get("ins") or {}
    f = []

    def usd(x):
        return TU.usd(x, "en")

    def pc(x, nd=1, sign=False):
        return TU.pct(x, "en", nd, sign)

    def sh(x):
        return TU.share(x, "en")

    if nw.get("mcap"):
        f.append(f"Market cap: {usd(nw['mcap'])}.")
    elif nw.get("mcap_kind") == "fdv" and nw.get("fdv"):   # 8.12. (zapis/): never an FDV under the name market cap
        f.append(f"Fully diluted value: {usd(nw['fdv'])}. Its market cap is not known, so do not call this figure a "
                 f"market cap.")
    if nw.get("liq"):
        if liq_kind(nw) == "all":
            f.append(f"Liquidity across all its pools (Jupiter's figure): {usd(nw['liq'])}.")
        else:
            f.append(f"Liquidity of the one pool we read: {usd(nw['liq'])}. The token may trade in other pools too, so "
                     f"do not call its liquidity thin or deep from this.")
    if nw.get("vol24"):
        lk, vk = liq_kind(nw), nw.get("vol24_kind") or liq_kind(nw)
        where = "" if vk == "all" else " in that pool" if lk == "pool" else " in the one pool we read"
        f.append(f"Traded in the last 24 hours{where}: {usd(nw['vol24'])}.")
    moves = [f"{pc(v, 1, True)} in {lab}" for v, lab in ((nw.get("chg24"), "24 hours"), (ch.get("7d"), "7 days"),
                                                          (ch.get("30d"), "30 days"), (ch.get("90d"), "90 days"))
             if v is not None]
    if moves:
        f.append("Price change: " + ", ".join(moves) + ".")
    if d.get("days"):
        f.append(f"Days of daily price history we hold: {d['days']}.")
    if m.get("age_d") is not None:
        f.append(f"Age: {int(m['age_d'])} days.")
    if rg:
        f.append(f"Typical day, from its low to its high: {pc(rg.get('med'))}; half of the days between "
                 f"{pc(rg.get('p25'))} and {pc(rg.get('p75'))}.")
    if m.get("dd_ath") is not None and m.get("days_history"):
        f.append(f"The price is {pc(-m['dd_ath'] * 100, 0)} under the highest point of the {m['days_history']} days of "
                 f"history we hold.")
    for w in (30, 90):
        p = m.get(f"pers{w}")
        if p is not None:
            n = min(w, int(m.get("days_history") or w))
            f.append(f"Days with more than $50k traded, last {w} days: {round(p * n)} of {n}.")
    if m.get("corr_d") is not None:
        f.append(f"Daily correlation with Bitcoin: {m['corr_d']:.2f}"
                 + (f"; daily beta to Bitcoin: {m['beta_d']:.1f}." if m.get("beta_d") is not None else "."))
    if m.get("btc_up72_n"):
        f.append(f"After days when Bitcoin rose 3 % or more: higher 72 hours later on {m.get('btc_up72_k') or 0} of "
                 f"{m['btc_up72_n']} such days.")
    if m.get("cat") in TU.T["en"]["cat"]:
        f.append(TU.T["en"]["cat"][m["cat"]])
    if cs.get("n"):
        f.append(f"Clean influencer and Telegram calls measured: {cs['n']}; the price was higher one hour later after "
                 f"{sh(cs.get('up1h'))} of them, {sh(cs.get('hit15'))} reached +15 % within 24 hours, the median "
                 f"24-hour result was {TU.share(cs.get('med24'), 'en', True)}, {sh(cs.get('rug'))} ended 90 % or more "
                 f"lower within 24 hours.")
    else:
        f.append("No clean influencer call of this token has been measured.")
    if h.get("insider_ex") is not None:
        f.append(f"Team and insider wallets hold {pc(h['insider_ex'])} of the supply (exchanges and pools not counted); "
                 f"the top 10 other holders hold {pc(h.get('top10_ex') or 0)}.")
    if (h.get("shares") or {}).get("exchange"):
        f.append(f"Exchange wallets hold {pc(h['shares']['exchange'])} of the supply.")
    n_h, kind = holder_count(h, top=bool(d.get("top")))
    if n_h:
        f.append(f"Holders: {n_h:,} ({HOLDER_KIND[kind]}).")
    au = authority(h)
    words = {"off": "revoked", "on": "still active", "conflict": "our two sources disagree"}
    for k, lab in (("mint", "Mint authority"), ("freeze", "Freeze authority")):
        if au.get(k):
            f.append(f"{lab}: {words[au[k]]}.")
    listed = [x["ex"] for x in d.get("listing") or [] if x["st"] == "da"]
    if listed:
        f.append("Listed on: " + ", ".join(listed) + ".")
    if ins.get("events"):
        f.append(f"Price jumps and calls analysed for insider trading: {ins['events']}; wallets that sold into them: "
                 f"{ins.get('sold_into') or 0}; smart-money buy signals: {ins.get('smart_sig') or 0}.")
    name, sym = (d.get("name") or "").strip(), d.get("symbol") or ""
    return {"v": BASIS_V, "note": BASIS_NOTE, "token": f"{name} ({sym})" if name and name != sym else sym, "facts": f}


HOLDER_KIND = {"jup": "Jupiter's count", "day": "our daily count", "rc": "RugCheck's count",
               "census": "our own count on the chain"}
