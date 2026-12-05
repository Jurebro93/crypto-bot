"""Macro situation: free public sources, one row per source per reading (4.12.2026., vlasnik: "makro podaci S
TUMAČENJEM: većina korisnika ne zna što znači heat map ili funding rate").

Sources (all free, keyless; every one independent: one failing source never stops the others):
  hourly
    binance      fapi premiumIndex (funding, mark), openInterestHist 1d, globalLongShortAccountRatio 1d (BTC, SOL).
                 Blocked from the US (451); expected to work from the EU server.
    bybit        v5 market tickers linear (funding, open interest) BTC, SOL. Blocked from the US (403).
    cg_deriv     FALLBACK only: CoinGecko /derivatives (one call) when binance or bybit failed in this pass, at most
                 once an hour; Binance / Bybit funding (percent there, stored as a fraction) and open interest.
    okx          funding now (BTC, SOL), open interest + volume 1D history (BTC, SOL), long/short accounts 1D (BTC)
    okx_liq      liquidation orders BTC-USDT and SOL-USDT swaps, paged back to the last one already counted (at most
                 LIQ_PAGES pages each); summed per hour in liq_h, the page sums 24 h from there
    hyperliquid  one POST metaAndAssetCtxs: funding (hourly), open interest, mark of BTC, SOL and the meme perps
    coinbase     Coinbase BTC-USD vs Binance spot BTCUSDT (data-api.binance.vision): the "Coinbase premium" now and
                 from both exchanges' daily candles for 30 days of context
  every 6 h      cg_global (CoinGecko /global: BTC dominance, total market cap)
  every 8 h      okx_fhist (OKX funding history, 100 settlements = ~33 days, BTC and SOL)
  daily, 01-06 Zagreb (ops/heavy.night_now; the first run ever also outside it, so the page is not empty for a day)
    fred         FRED CSV without a key: DGS10, DTWEXBGS, SP500, DFF (last ~100 days)
    stable       DefiLlama stablecoins: total supply and on Solana (last 60 days)
    deribit      DVOL (BTC implied volatility, 1D, 60 days) and the put/call open interest ratio of BTC options
Fear & Greed and BTC prices are already in market.db (run_market.py): read there, never fetched again here.

Every call: timeout TIMEOUT (10 s), no retry (the next hourly pass is the retry), a generic User-Agent. CoinGecko:
the hackathon key (LONGTAIL_CG_KEY) while the month's use read by longtail is under its STOP_AT, its calls counted in
longtail's calls table as job "makro"; else event_calendar/http.cg_get_json under the job "makro" (the bot's own key and
its day budget, or the public API). The key is never logged. A page view never calls any of this (ui/makrosit reads
the stored rows only).
"""
import ast
import csv
import io
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get("MAKRO_SIT_DB", os.path.join(HERE, "makro_sit.db"))
UA = "market-data-reader/1.0"   # generic; FRED refuses a "Mozilla" UA from a script (checked 4.12.)
TIMEOUT = 10
MAX_BYTES = 25 * 1024 * 1024
H, D = 3600, 86400
KEEP_D = 40
SERIES_MAX = 70          # source-provided history kept per row (points)
LIQ_PAGES = int(os.environ.get("MAKRO_LIQ_PAGES", "8"))
LIQ_CTVAL = {"BTC-USDT": 0.01, "SOL-USDT": 1.0}   # OKX contract size (checked 4.12.: ctVal 0.01 BTC, 1 SOL)
COINS = ("BTC", "SOL")
# Hyperliquid meme perps (k = 1000 units; shown without the k)
MEMES = ("WIF", "kBONK", "POPCAT", "FARTCOIN", "kPEPE", "PENGU", "MOODENG", "TRUMP", "GOAT", "SPX", "PNUT", "MELANIA")
FRED = ("DGS10", "DTWEXBGS", "SP500", "DFF")

FAPI = "https://fapi.binance.com"
BYBIT = "https://api.bybit.com/v5/market/tickers"
OKX = "https://www.okx.com/api/v5"
HL = "https://api.hyperliquid.xyz/info"
CB = "https://api.exchange.coinbase.com/products/BTC-USD"
BNS = "https://data-api.binance.vision/api/v3"
CG = "https://api.coingecko.com/api/v3"
DERIBIT = "https://www.deribit.com/api/v2/public"
LLAMA = "https://stablecoins.llama.fi"
FREDURL = "https://fred.stlouisfed.org/graph/fredgraph.csv"

SCHEMA = """
CREATE TABLE IF NOT EXISTS snap (src TEXT, ts INTEGER, ok INTEGER, data TEXT, err TEXT, PRIMARY KEY (src, ts));
CREATE TABLE IF NOT EXISTS liq_h (hour INTEGER, inst TEXT, long_usd REAL, short_usd REAL, n INTEGER,
    PRIMARY KEY (hour, inst));
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""


def connect(path=None):
    con = sqlite3.connect(path or DB, timeout=30)
    con.executescript(SCHEMA)
    return con


def ro(path=None):
    p = path or DB
    if not os.path.exists(p) or not os.path.getsize(p):
        return None
    try:
        return sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return None


# ---------- network (tests replace _get) --------------------------------------------------------------------------------

def _get(url, body=None, headers=None, timeout=TIMEOUT):
    """Raw bytes of one request (POST when body), no retry."""
    hdr = {"User-Agent": UA, **(headers or {})}   # no Accept header: FRED hangs on one (checked 4.12.)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdr["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdr)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = r.read(MAX_BYTES + 1)
    if len(out) > MAX_BYTES:
        raise ValueError("odgovor prevelik")
    return out


def _json(url, body=None, headers=None):
    return json.loads(_get(url, body, headers))


def _okx(path, **params):
    d = _json(f"{OKX}{path}?{urllib.parse.urlencode(params)}")
    if str(d.get("code")) != "0":
        raise ValueError(f"OKX code {d.get('code')}")
    return d.get("data") or []


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _series(pairs, n=SERIES_MAX):
    """[(ts s, value)] oldest first, the last n, None values dropped."""
    out = sorted((int(t), v) for t, v in pairs if v is not None and t is not None)
    return out[-n:]


def _ms(t):
    return int(int(t) // 1000)


# ---------- CoinGecko (hackathon key while allowed, else the bot's own budget) -------------------------------------------

def _longtail_ok():
    """(True, key) when the hackathon key may be used: set, a paid key, and longtail's last /key reading under its
    STOP_AT (an unreadable reading: allowed only when longtail has never read it either)."""
    key = (os.environ.get("LONGTAIL_CG_KEY") or "").strip()
    if not key or os.environ.get("COINGECKO_DEMO") == "1":
        return False, ""
    try:
        from longtail import store as lstore
        stop_at = int(os.environ.get("LONGTAIL_STOP_AT", "450000"))   # the same default as longtail/jobs.STOP_AT
        p = lstore.path()
        if not os.path.exists(p):
            return True, key
        con = sqlite3.connect(p, timeout=5)
        try:
            r = con.execute("SELECT value FROM kv WHERE key='key_usage'").fetchone()
        finally:
            con.close()
        if r and r[0]:
            k = ast.literal_eval(r[0]) if r[0].startswith("{") else {}
            used = int(k.get("current_total_monthly_calls") or 0)
            if used >= stop_at:
                return False, ""
        return True, key
    except Exception:  # noqa: BLE001 - longtail unreadable: the bot's own budget instead
        return False, ""


def _longtail_count():
    try:
        from longtail import store as lstore
        con = sqlite3.connect(lstore.path(), timeout=5)
        try:
            con.execute("CREATE TABLE IF NOT EXISTS calls (day TEXT, job TEXT, n INTEGER, PRIMARY KEY (day, job))")
            con.execute("INSERT INTO calls VALUES (?,?,1) ON CONFLICT(day, job) DO UPDATE SET n = n + 1",
                        (time.strftime("%Y-%m-%d", time.gmtime()), "makro"))
            con.commit()
        finally:
            con.close()
    except Exception:  # noqa: BLE001 - the monthly total (/key) counts it anyway
        pass


CG_CALLS = {"n": 0}


def cg(path):
    """One CoinGecko public REST path (e.g. "/global"): JSON. Counted (CG_CALLS and the budget it went through)."""
    CG_CALLS["n"] += 1
    ok, key = _longtail_ok()
    if ok:
        _longtail_count()
        try:
            return _json("https://pro-api.coingecko.com/api/v3" + path, headers={"x-cg-pro-api-key": key})
        except Exception:  # noqa: BLE001 - the bot's own route below
            pass
    from event_calendar import http
    with http.cg_job_as("makro"):
        return http.cg_get_json(CG + path, None, ttl=600, timeout=TIMEOUT, retries=0)


# ---------- sources ---------------------------------------------------------------------------------------------------

def src_binance(now):
    out = {"funding": {}, "mark": {}, "oi": {}, "ls": []}
    for c in COINS:
        pi = _json(f"{FAPI}/fapi/v1/premiumIndex?symbol={c}USDT")
        out["funding"][c] = _f(pi.get("lastFundingRate"))
        out["mark"][c] = _f(pi.get("markPrice"))
    for c in COINS:
        try:
            rows = _json(f"{FAPI}/futures/data/openInterestHist?symbol={c}USDT&period=1d&limit=30")
            out["oi"][c] = _series((_ms(r["timestamp"]), _f(r.get("sumOpenInterestValue"))) for r in rows)
        except Exception:  # noqa: BLE001 - funding is the core of this source
            pass
    try:
        rows = _json(f"{FAPI}/futures/data/globalLongShortAccountRatio?symbol=BTCUSDT&period=1d&limit=30")
        out["ls"] = _series((_ms(r["timestamp"]), _f(r.get("longShortRatio"))) for r in rows)
    except Exception:  # noqa: BLE001
        pass
    if not any(v is not None for v in out["funding"].values()):
        raise ValueError("nema fundinga")
    return out


def src_bybit(now):
    out = {"funding": {}, "oi_usd": {}}
    for c in COINS:
        d = _json(f"{BYBIT}?category=linear&symbol={c}USDT")
        if d.get("retCode") not in (0, "0"):
            raise ValueError(f"Bybit retCode {d.get('retCode')}")
        t = ((d.get("result") or {}).get("list") or [{}])[0]
        out["funding"][c] = _f(t.get("fundingRate"))
        out["oi_usd"][c] = _f(t.get("openInterestValue"))
    if not any(v is not None for v in out["funding"].values()):
        raise ValueError("nema fundinga")
    return out


CG_MARKETS = {"Binance (Futures)": "binance", "Bybit (Futures)": "bybit"}


def parse_cg_deriv(rows):
    out = {}
    for x in rows or []:
        ex = CG_MARKETS.get(x.get("market"))
        sym = x.get("symbol") or ""
        if not ex or x.get("contract_type") not in (None, "perpetual"):
            continue
        for c in COINS:
            if sym == f"{c}USDT":
                fr = _f(x.get("funding_rate"))
                out.setdefault(ex, {})[c] = {"funding": None if fr is None else fr / 100.0,   # percent there
                                             "oi_usd": _f(x.get("open_interest"))}
    return out


def src_cg_deriv(now):
    out = parse_cg_deriv(cg("/derivatives"))
    if not out:
        raise ValueError("nema Binance / Bybit u odgovoru")
    return out


def src_okx(now):
    out = {"funding": {}, "oi": {}, "ls": []}
    for c in COINS:
        d = _okx("/public/funding-rate", instId=f"{c}-USDT-SWAP")
        out["funding"][c] = _f((d or [{}])[0].get("fundingRate"))
    for c in COINS:
        try:
            d = _okx("/rubik/stat/contracts/open-interest-volume", ccy=c, period="1D")
            out["oi"][c] = _series((_ms(r[0]), _f(r[1])) for r in d)
        except Exception:  # noqa: BLE001
            pass
    try:
        d = _okx("/rubik/stat/contracts/long-short-account-ratio", ccy="BTC", period="1D")
        out["ls"] = _series((_ms(r[0]), _f(r[1])) for r in d)
    except Exception:  # noqa: BLE001
        pass
    if not any(v is not None for v in out["funding"].values()):
        raise ValueError("nema fundinga")
    return out


def src_okx_fhist(now):
    out = {}
    for c in COINS:
        d = _okx("/public/funding-rate-history", instId=f"{c}-USDT-SWAP", limit=100)
        out[c] = _series(((_ms(r["fundingTime"]), _f(r.get("realizedRate") or r.get("fundingRate"))) for r in d), 100)
    if not any(out.values()):
        raise ValueError("prazna povijest")
    return out


def liq_events(page):
    """[(ts s, side 'long'/'short', usd)] of one OKX liquidation page (one instrument family)."""
    out = []
    for blk in page or []:
        fam = blk.get("instFamily") or blk.get("uly") or ""
        ct = LIQ_CTVAL.get(fam)
        if not ct:
            continue
        for e in blk.get("details") or []:
            sz, px = _f(e.get("sz")), _f(e.get("bkPx"))
            if sz is None or px is None:
                continue
            side = e.get("posSide")
            if side not in ("long", "short"):   # net mode: a forced sell closes a long
                side = "long" if e.get("side") == "sell" else "short"
            out.append((int(e.get("ts") or e.get("time")), side, sz * ct * px))
    return out


def src_okx_liq(now, con):
    """Pages back to the newest event counted before (kv liq_wm:<fam>, in ms); first run: the last hour only. The
    events go into liq_h (per UTC hour); complete=False when the page cap ended before the mark."""
    info = {}
    for fam in LIQ_CTVAL:
        wm_row = con.execute("SELECT v FROM kv WHERE k=?", (f"liq_wm:{fam}",)).fetchone()
        wm = int(wm_row[0]) if wm_row else int((now - H) * 1000)
        after, newest, events, complete, pages = None, None, [], False, 0
        while pages < LIQ_PAGES:
            params = {"instType": "SWAP", "uly": fam, "state": "filled", "limit": 100}
            if after:
                params["after"] = after
            page = _okx("/public/liquidation-orders", **params)
            pages += 1
            ev = liq_events(page)
            if not ev:
                complete = True
                break
            newest = max(newest or 0, max(e[0] for e in ev))
            fresh = [e for e in ev if e[0] > wm]
            events += fresh
            oldest = min(e[0] for e in ev)
            if len(fresh) < len(ev) or oldest <= wm:
                complete = True
                break
            after = oldest
        buckets = {}
        for ts, side, usd in events:
            b = buckets.setdefault(ts // 1000 // H * H, [0.0, 0.0, 0])
            b[0 if side == "long" else 1] += usd
            b[2] += 1
        for hour, (lo, sh, n) in buckets.items():
            con.execute("INSERT INTO liq_h VALUES (?,?,?,?,?) ON CONFLICT(hour, inst) DO UPDATE SET "
                        "long_usd = long_usd + excluded.long_usd, short_usd = short_usd + excluded.short_usd, "
                        "n = n + excluded.n", (hour, fam, lo, sh, n))
        if newest:
            con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (f"liq_wm:{fam}", str(max(newest, wm))))
        elif not wm_row:
            con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (f"liq_wm:{fam}", str(wm)))
        if not wm_row:
            con.execute("INSERT OR IGNORE INTO kv VALUES (?,?)", (f"liq_since:{fam}", str(wm // 1000)))
        info[fam] = {"complete": complete, "pages": pages, "n": len(events),
                     "from": (min(e[0] for e in events) // 1000) if events else None}
    con.commit()
    return info


def parse_hyperliquid(d):
    meta, ctx = d[0], d[1]
    names = [u.get("name") for u in meta.get("universe") or []]
    out = {}
    for n in ("BTC", "SOL") + MEMES:
        if n not in names:
            continue
        c = ctx[names.index(n)] or {}
        mark, prev = _f(c.get("markPx")), _f(c.get("prevDayPx"))
        oi = _f(c.get("openInterest"))
        out[n] = {"funding_h": _f(c.get("funding")), "oi_usd": oi * mark if oi is not None and mark else None,
                  "mark": mark, "chg24": (mark / prev - 1) if mark and prev else None,
                  "vol24": _f(c.get("dayNtlVlm"))}
    return out


def src_hyperliquid(now):
    out = parse_hyperliquid(_json(HL, body={"type": "metaAndAssetCtxs"}))
    if "BTC" not in out:
        raise ValueError("nema BTC")
    return out


def minute_premium(cb_rows, bn_rows, n=15):
    """Median of Coinbase / Binance - 1 over the last n minutes both exchanges closed (the same minute on both, so a
    fast market does not fake a gap the way two tickers read seconds apart can)."""
    cb = {int(r[0]): _f(r[4]) for r in cb_rows or []}
    bn = {_ms(r[0]): _f(r[4]) for r in bn_rows or []}
    both = sorted(t for t in bn if t in cb and cb[t] and bn[t])[-n:]
    if len(both) < 5:
        return None
    vals = sorted(cb[t] / bn[t] - 1 for t in both)
    return vals[len(vals) // 2]


def src_coinbase(now):
    prem = None
    try:
        prem = minute_premium(_json(f"{CB}/candles?granularity=60"),
                              _json(f"{BNS}/klines?symbol=BTCUSDT&interval=1m&limit=60"))
    except Exception:  # noqa: BLE001 - the tickers below
        prem = None
    if prem is None:
        cb = _f(_json(f"{CB}/ticker").get("price"))
        bn = _f(_json(f"{BNS}/ticker/price?symbol=BTCUSDT").get("price"))
        if not cb or not bn:
            raise ValueError("nema cijene")
        prem = cb / bn - 1
    out = {"premium": prem, "hist": []}
    try:
        cbd = {int(r[0]) // D * D: _f(r[4]) for r in _json(f"{CB}/candles?granularity=86400")}
        bnd = {_ms(r[0]) // D * D: _f(r[4]) for r in _json(f"{BNS}/klines?symbol=BTCUSDT&interval=1d&limit=35")}
        today = int(now) // D * D
        out["hist"] = _series((d, cbd[d] / bnd[d] - 1) for d in bnd if d in cbd and cbd[d] and bnd[d] and d < today)
    except Exception:  # noqa: BLE001 - the history is context only
        pass
    return out


def parse_cg_global(d):
    g = (d or {}).get("data") or {}
    dom = (g.get("market_cap_percentage") or {}).get("btc")
    return {"btc_dom": _f(dom), "mcap": _f((g.get("total_market_cap") or {}).get("usd")),
            "mcap_chg24": _f(g.get("market_cap_change_percentage_24h_usd"))}


def src_cg_global(now):
    out = parse_cg_global(cg("/global"))
    if out["btc_dom"] is None:
        raise ValueError("nema dominacije")
    return out


def parse_fred(text):
    out = []
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 2 or not row[0][:1].isdigit():
            continue
        v = _f(row[1]) if row[1] not in ("", ".") else None
        if v is None:
            continue
        t = int(time.mktime(time.strptime(row[0], "%Y-%m-%d"))) - time.timezone
        out.append((t, v))
    return _series(out, 100)


def src_fred(now):
    start = time.strftime("%Y-%m-%d", time.gmtime(now - 140 * D))
    out, errs = {}, []
    for s in FRED:
        try:
            out[s] = parse_fred(_get(f"{FREDURL}?id={s}&cosd={start}").decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001 - one series failing keeps the others
            errs.append(f"{s} {type(e).__name__}")
    if not any(out.values()):
        raise ValueError("; ".join(errs) or "prazno")
    return out


def _stable_total(rows):
    out = []
    for r in rows or []:
        tot = r.get("totalCirculatingUSD") or {}
        v = sum(x for x in tot.values() if isinstance(x, (int, float)))
        if v:
            out.append((int(r["date"]), float(v)))
    return _series(out, 60)


def src_stable(now):
    out = {"total": _stable_total(_json(f"{LLAMA}/stablecoincharts/all"))}
    try:
        out["solana"] = _stable_total(_json(f"{LLAMA}/stablecoincharts/Solana"))
    except Exception:  # noqa: BLE001
        out["solana"] = []
    if not out["total"]:
        raise ValueError("prazno")
    return out


def parse_putcall(rows):
    puts = calls = 0.0
    for r in rows or []:
        name, oi = r.get("instrument_name") or "", _f(r.get("open_interest")) or 0.0
        if name.endswith("-P"):
            puts += oi
        elif name.endswith("-C"):
            calls += oi
    return puts / calls if calls else None


def src_deribit(now):
    end = int(now) * 1000
    d = _json(f"{DERIBIT}/get_volatility_index_data?currency=BTC&resolution=1D&start_timestamp={end - 62 * D * 1000}"
              f"&end_timestamp={end}")
    out = {"dvol": _series(((_ms(r[0]), _f(r[4])) for r in (d.get("result") or {}).get("data") or []), 62)}
    try:
        out["putcall"] = parse_putcall(_json(f"{DERIBIT}/get_book_summary_by_currency?currency=BTC&kind=option")
                                       .get("result"))
    except Exception:  # noqa: BLE001
        out["putcall"] = None
    if not out["dvol"]:
        raise ValueError("prazno")
    return out


# name -> (every_s, night-only daily, fn, needs con)
SOURCES = {
    "binance": (H, False, src_binance, False),
    "bybit": (H, False, src_bybit, False),
    "okx": (H, False, src_okx, False),
    "okx_liq": (H, False, src_okx_liq, True),
    "hyperliquid": (H, False, src_hyperliquid, False),
    "coinbase": (H, False, src_coinbase, False),
    "cg_global": (6 * H, False, src_cg_global, False),
    "okx_fhist": (8 * H, False, src_okx_fhist, False),
    "fred": (D, True, src_fred, False),
    "stable": (D, True, src_stable, False),
    "deribit": (D, True, src_deribit, False),
}
FALLBACK = {"cg_deriv": (H, src_cg_deriv)}
EVERY = {**{k: v[0] for k, v in SOURCES.items()}, "cg_deriv": H}
MARGIN = 600   # an hourly pass a few minutes early still counts as due


def _last(con, src, ok_only=False):
    r = con.execute(f"SELECT MAX(ts) FROM snap WHERE src=?{' AND ok=1' if ok_only else ''}", (src,)).fetchone()
    return r[0] if r and r[0] else None


def _night(now):
    try:
        from ops import heavy
        return heavy.night_now()
    except Exception:  # noqa: BLE001
        h = (time.gmtime(now).tm_hour + 1) % 24
        return 1 <= h < 6


def due(con, src, now, night=None):
    every, daily = SOURCES[src][0], SOURCES[src][1]
    last_try, last_ok = _last(con, src), _last(con, src, True)
    if not daily:
        return last_try is None or now - last_try >= every - MARGIN
    if last_ok is None:   # first run ever: at once (and then hourly retries while it keeps failing)
        return last_try is None or now - last_try >= H - MARGIN
    night = _night(now) if night is None else night
    return night and now - last_ok >= 20 * H and (last_try is None or now - last_try >= H - MARGIN)


def _store(con, src, now, data=None, err=None):
    con.execute("INSERT OR REPLACE INTO snap VALUES (?,?,?,?,?)",
                (src, int(now), 0 if err else 1, None if err else json.dumps(data, separators=(",", ":")),
                 (err or "")[:120] or None))
    con.commit()


def _err(e):
    code = f" {e.code}" if isinstance(e, urllib.error.HTTPError) else ""
    return f"{type(e).__name__}{code}"


def tick(con=None, now=None, night=None, only=None, log=print):
    """One pass: every due source (or only those named), each on its own; the CoinGecko fallback when binance or bybit
    failed now. Returns {src: "ok" / error}."""
    own = con is None
    con = con or connect()
    now = int(now or time.time())
    res = {}
    try:
        for name, (_every, _daily, fn, needs) in SOURCES.items():
            if only and name not in only:
                continue
            if not only and not due(con, name, now, night):
                continue
            try:
                data = fn(now, con) if needs else fn(now)
                _store(con, name, now, data)
                res[name] = "ok"
            except Exception as e:  # noqa: BLE001 - one source never stops the others
                _store(con, name, now, err=_err(e))
                res[name] = _err(e)
        failed = [s for s in ("binance", "bybit") if s in res and res[s] != "ok"]
        last_fb = _last(con, "cg_deriv")
        if failed and (only is None or "cg_deriv" in only) and (last_fb is None or now - last_fb >= H - MARGIN):
            try:
                _store(con, "cg_deriv", now, src_cg_deriv(now))
                res["cg_deriv"] = "ok"
            except Exception as e:  # noqa: BLE001
                _store(con, "cg_deriv", now, err=_err(e))
                res["cg_deriv"] = _err(e)
        con.execute("DELETE FROM snap WHERE ts < ?", (now - KEEP_D * D,))
        con.execute("DELETE FROM liq_h WHERE hour < ?", (now - KEEP_D * D,))
        con.commit()
    finally:
        if own:
            con.close()
    if log and res:
        log("makro situacija: " + ", ".join(f"{k} {v}" for k, v in res.items())
            + (f"; CoinGecko poziva {CG_CALLS['n']}" if CG_CALLS["n"] else ""))
    return res


# ---------- reading (the page) ----------------------------------------------------------------------------------------

def latest(con, src):
    """(ts, data) of the newest good row of src, or (None, None)."""
    r = con.execute("SELECT ts, data FROM snap WHERE src=? AND ok=1 ORDER BY ts DESC LIMIT 1", (src,)).fetchone()
    if not r:
        return None, None
    try:
        return r[0], json.loads(r[1])
    except (ValueError, TypeError):
        return None, None


def near(con, src, ts, within=3 * H):
    """data of the good row of src closest to ts (within `within` seconds), else None."""
    r = con.execute("SELECT data FROM snap WHERE src=? AND ok=1 AND ts BETWEEN ? AND ? ORDER BY ABS(ts - ?) LIMIT 1",
                    (src, ts - within, ts + within, ts)).fetchone()
    try:
        return json.loads(r[0]) if r else None
    except (ValueError, TypeError):
        return None


def before(con, src, ts, within):
    """(row ts, data) of the newest good row of src stored AT OR BEFORE ts and no older than `within` seconds, else
    (None, None). The point-in-time reader (5.12., makrosit/oznake): unlike near(), never a row from after ts."""
    r = con.execute("SELECT ts, data FROM snap WHERE src=? AND ok=1 AND ts <= ? AND ts >= ? ORDER BY ts DESC LIMIT 1",
                    (src, int(ts), int(ts - within))).fetchone()
    if not r:
        return None, None
    try:
        return r[0], json.loads(r[1])
    except (ValueError, TypeError):
        return None, None


def field_series(con, src, path, since):
    """[(ts, value)] of one field (path: keys) over the good rows of src since `since`."""
    out = []
    for ts, data in con.execute("SELECT ts, data FROM snap WHERE src=? AND ok=1 AND ts >= ? ORDER BY ts", (src, since)):
        try:
            v = json.loads(data)
            for k in path:
                v = v[k]
        except (ValueError, TypeError, KeyError, IndexError):
            continue
        if isinstance(v, (int, float)):
            out.append((ts, float(v)))
    return out


def liq_sums(con, now):
    """{"h24": {"long", "short", "hours"}, "days": [(day, total)]}: OKX BTC + SOL liquidations; hours = hours of the
    last 24 the collection covers (from its first mark on)."""
    since = min((int(r[0]) for r in con.execute("SELECT v FROM kv WHERE k LIKE 'liq_since:%'")), default=None)
    lo = sh = 0.0
    for a, b in con.execute("SELECT long_usd, short_usd FROM liq_h WHERE hour >= ?", (now - 24 * H,)):
        lo += a or 0.0
        sh += b or 0.0
    hours = None if since is None else max(0, min(24, (now - max(since, now - 24 * H)) // H))
    days = {}
    for hour, a, b in con.execute("SELECT hour, long_usd, short_usd FROM liq_h WHERE hour >= ?", (now - 31 * D,)):
        days[hour // D * D] = days.get(hour // D * D, 0.0) + (a or 0.0) + (b or 0.0)
    full = [(d, v) for d, v in sorted(days.items()) if since is not None and d >= since and d + D <= now // D * D]
    return {"h24": {"long": lo, "short": sh, "hours": hours}, "days": full}


def status(con, now):
    """{src: {"ts", "ok_ts", "err", "stale"}}: stale = the newest good row older than 2x its refresh."""
    out = {}
    for src, every in EVERY.items():
        ok_ts = _last(con, src, True)
        r = con.execute("SELECT ts, err FROM snap WHERE src=? ORDER BY ts DESC LIMIT 1", (src,)).fetchone()
        out[src] = {"ok_ts": ok_ts, "ts": r[0] if r else None, "err": r[1] if r else None,
                    "stale": ok_ts is None or now - ok_ts > 2 * every}
    return out


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=("tick", "all", "status"))
    p.add_argument("--only", nargs="*")
    a = p.parse_args(argv)
    if a.cmd == "status":
        con = connect()
        for k, v in status(con, int(time.time())).items():
            print(k, v)
        return
    only = a.only or (list(SOURCES) + ["cg_deriv"] if a.cmd == "all" else None)
    tick(only=only, log=lambda s: print(s, flush=True))


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    main()
