"""Macro situation: free public sources, one row per source per reading (4.12.2026., vlasnik: "makro podaci S
TUMAČENJEM: većina korisnika ne zna što znači heat map ili funding rate").

Sources (all free, keyless; every one independent: one failing source never stops the others):
  hourly (about 14 requests plus the liquidation pages)
    binance      ONE fapi premiumIndex call (every symbol: funding of BTC, ETH, SOL), openInterestHist 1d and
                 globalLongShortAccountRatio 1d with limit 2 (the newest days; the 30 days come once from "povijest").
                 Blocked from the US (451); works from the EU server.
    bybit        v5 market tickers linear (funding, open interest) BTC, SOL. Blocked from the US (403).
    cg_deriv     FALLBACK only: CoinGecko /derivatives (one call) when binance or bybit failed in this pass, at most
                 once an hour; Binance / Bybit funding (percent there, stored as a fraction) and open interest.
    okx          funding now (BTC, SOL), open interest + volume 1D history (BTC, SOL), long/short accounts 1D (BTC)
    okx_liq      liquidation orders BTC-USDT and SOL-USDT swaps, paged back to the last one already counted (at most
                 LIQ_PAGES pages each); summed per hour in liq_h, the page sums 24 h from there
    hyperliquid  one POST metaAndAssetCtxs: funding (hourly), open interest, mark of BTC, ETH, SOL and the meme perps
    coinbase     Coinbase BTC-USD vs Binance spot BTCUSDT (data-api.binance.vision): the "Coinbase premium" now
    sol_cvd      25.12.: SOL's hourly net taker buying on spot and on perpetuals (makrosit/cvd.py; 2 requests, 3 where
                 Binance futures refuses); its own table cvd_h, never deleted
  once           povijest: the history backfill (5.12., src_povijest: 23 requests, at the first pass; a failure is
                 retried after BACKFILL_RETRY), so every chart has its 30 days from the first day
  every 6 h      cg_global (CoinGecko /global: BTC dominance, total market cap)
  every 8 h      okx_fhist (OKX funding history, 100 settlements = ~33 days, BTC and SOL)
    zidovi       SOL order books of Binance spot + futures, OKX, Coinbase, Kraken (5 requests): the biggest walls
                 within +-10 % (makrosit/zidovi.py; only the walls are stored). 25.12.: also the balance of buy and
                 sell orders near the price per exchange, with Hyperliquid (one more request)
  every 6 h      hl_kitovi: Hyperliquid whales (makrosit/kitovi.py): ~120 clearinghouseState reads a pass (~480 a
                 day, weight 2 each, paced 0.3 s) + the public leaderboard once a day (read as a stream). 8.12.
                 (revizija 7.12.): was every 2 h (~1,440 reads a day); the card says when it was read
  daily, 01-06 Zagreb (ops/heavy.night_now; the first run ever also outside it, so the page is not empty for a day)
    fred         FRED CSV without a key: DGS10, DTWEXBGS, SP500, DFF (75 days; the plain-text copy as a fallback);
                 8 s timeout, a timeout skips FRED for 24 h (from Frankfurt it never answers, 6.12.); then free
                 fallbacks under the same keys: US Treasury (10y), NY Fed EFFR, Yahoo / stooq (S&P 500), ECB /
                 Frankfurter EUR/USD as euros per dollar (a labelled dollar PROXY); at most ~60 s in all
    stable       DefiLlama stablecoins: total supply and on Solana (last 60 days)
    deribit      DVOL (BTC implied volatility, 1D, 60 days), the put/call open interest ratio of BTC options and the
                 max pain of the nearest weekly and monthly expiry of BTC and ETH (one book summary per currency: 3
                 requests)
    cg_vol       CoinGecko /exchanges/<id>/volume_chart?days=90 for Binance, Coinbase, OKX, Bybit spot (4 calls)
    novac        17.12.: US M2 (Federal Reserve H.6), euro area M3 (ECB), Bitcoin monthly closes (Bitstamp) and the
                 lag test (makrosit/novac.py; 8 requests, a weekly try of CoinGecko's total market value chart)
    likv_test    17.12.: the liquidation map's history test (makrosit/likvkarta.py; local data only)
    odbijanje    18.12.: when BTC and ETH bounced after a fall, since 2021 (makrosit/odbijanje.py: Binance daily
                 candles and funding, alternative.me; the first run reads about 145 small archive files)
    korel        the correlations (makrosit/korelacije.py): local data only, ~10 s of CPU, stored as one row
  hourly         likv: 17.12. the liquidation heat map (makrosit/likvkarta.py): Binance open interest, account ratio
                 and candles of BTC and SOL (6 fapi requests) plus up to 120 files of Binance's public archive until
                 the year is in; the maps go to kv "likv_karta"
  hourly         btcminuta: 23.12. "Bitcoin in a minute" (makrosit/btcminuta.py): what carried BTC's last move; one
                 request (Binance spot 1 h candles) plus one a day (daily candles); the rest is already stored
  hourly         signali: 25.12. trend and RSI signs of the coins in MAKRO_SIG_COINS and volume by price
                 (makrosit/signali.py): Binance spot candles, 6 to 18 requests a pass for 6 coins, 186 a day
  hourly         vijesti: 25.12. official news (makrosit/vijesti.py): Fed, SEC, CFTC, White House, ECB, Federal Register;
                 conditional requests, about 81 a day, 45 s a pass; titles and links only
  hourly         top30: 25.12. the 30 largest coins (makrosit/top30.py): about 33 requests a day (one CoinGecko call, one
                 Binance price list, one daily candle a coin), nothing in the other passes
  hourly         zakljucak: 23.12. one conclusion from all of the above (makrosit/zakljucak.py): local data and at most 10
                 calls of a cheap AI model a day (own cap), a new text every 6 h or when BTC's last move changed its kind
  live           Binance and Bybit liquidations over their websockets: a separate long-running job (run_makro.py ws,
                 makrosit/wsliq.py), hourly sums only
Fear & Greed and BTC prices are already in market.db (run_market.py): read there, never fetched again here.

Every call: timeout TIMEOUT (10 s), no retry (the next hourly pass is the retry), a generic User-Agent. CoinGecko:
event_calendar/http.cg_get_json under the job "makro" (the bot's own key and its day budget, or the public API). Until
14.12. the hackathon key (LONGTAIL_CG_KEY) was used instead while its month's use was under longtail's STOP_AT, counted
in longtail's calls table as job "makro"; that route now needs MAKRO_HACKATHON_KEY=1 (the key is for the hackathon
project only). The key is never logged. A page view never calls any of this (ui/makrosit reads
the stored rows only).
"""
import ast
import calendar
import csv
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
MAJORS = ("BTC", "ETH", "SOL")   # funding per coin (5.12.): Binance (one call for all) and Hyperliquid
# Hyperliquid meme perps (k = 1000 units; shown without the k)
MEMES = ("DOGE", "WIF", "kBONK", "POPCAT", "FARTCOIN", "kPEPE", "PENGU", "MOODENG", "TRUMP", "GOAT", "SPX", "PNUT",
         "MELANIA")
BACKFILL_RETRY = 6 * 3600   # the one-off history backfill (source "povijest"): a failed attempt is retried after this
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
try:   # the websocket job's hourly sums (makrosit/wsliq.py): created here too, so the page can always read them
    from makrosit.wsliq import SCHEMA as _WS_SCHEMA
    SCHEMA += _WS_SCHEMA
except ImportError:  # pragma: no cover
    pass
from makrosit.signali import SCHEMA as _SI_SCHEMA  # noqa: E402 - 25.12.: signs and order book balance, never pruned
SCHEMA += _SI_SCHEMA
from makrosit.vijesti import SCHEMA as _VI_SCHEMA  # noqa: E402 - 25.12.: official news, never pruned
SCHEMA += _VI_SCHEMA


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
    # 14.12. (owner: "Može"): the hackathon key's terms keep it to the hackathon project, so the market page reads with
    # the bot's own key and budget (the route below); MAKRO_HACKATHON_KEY=1 is the old behaviour.
    if os.environ.get("MAKRO_HACKATHON_KEY") != "1":
        return False, ""
    from longtail import kljuc
    key = kljuc.hackathon_key()      # 22.12.: "" from the day that key ends, or once CoinGecko refused it
    if not key or os.environ.get("COINGECKO_DEMO") == "1":
        return False, ""
    try:
        from longtail import store as lstore
        stop_at = int(os.environ.get("LONGTAIL_STOP_AT", "499000"))   # the same default as longtail/jobs.STOP_AT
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


def _likv():
    from makrosit import likvkarta
    return likvkarta


def _btcm():
    from makrosit import btcminuta
    return btcminuta


def _cvd():
    from makrosit import cvd
    return cvd


def _zaklj():
    from makrosit import zakljucak
    return zakljucak


def _novac():
    from makrosit import novac
    return novac


def _odb():
    from makrosit import odbijanje
    return odbijanje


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
    """Funding of BTC, ETH and SOL from ONE premiumIndex call (every symbol), open interest and the long/short ratio:
    only the newest daily points every hour (limit 2); the 30 days come once from the backfill (src_povijest)."""
    out = {"funding": {}, "mark": {}, "oi": {}, "ls": []}
    rows = _json(f"{FAPI}/fapi/v1/premiumIndex")
    by = {r.get("symbol"): r for r in rows if isinstance(r, dict)} if isinstance(rows, list) else {}
    for c in MAJORS:
        pi = by.get(f"{c}USDT") or {}
        out["funding"][c] = _f(pi.get("lastFundingRate"))
        out["mark"][c] = _f(pi.get("markPrice"))
    for c in COINS:
        try:
            out["oi"][c] = _bn_oi(c, 2)
        except Exception:  # noqa: BLE001 - funding is the core of this source
            pass
    try:
        out["ls"] = _bn_ls(2)
    except Exception:  # noqa: BLE001
        pass
    if not any(v is not None for v in out["funding"].values()):
        raise ValueError("nema fundinga")
    return out


def _bn_oi(c, limit):
    rows = _json(f"{FAPI}/futures/data/openInterestHist?symbol={c}USDT&period=1d&limit={limit}")
    return _series((_ms(r["timestamp"]), _f(r.get("sumOpenInterestValue"))) for r in rows)


def _bn_ls(limit):
    rows = _json(f"{FAPI}/futures/data/globalLongShortAccountRatio?symbol=BTCUSDT&period=1d&limit={limit}")
    return _series((_ms(r["timestamp"]), _f(r.get("longShortRatio"))) for r in rows)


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
    for n in MAJORS + MEMES:
        if n not in names:
            continue
        c = ctx[names.index(n)] or {}
        mark, prev = _f(c.get("markPx")), _f(c.get("prevDayPx"))
        oi = _f(c.get("openInterest"))
        out[n] = {"funding_h": _f(c.get("funding")), "oi_usd": oi * mark if oi is not None and mark else None,
                  "mark": mark, "chg24": (mark / prev - 1) if mark and prev else None,
                  "vol24": _f(c.get("dayNtlVlm"))}
    return out


HL_ALL = {}   # 25.12.: funding of EVERY coin from the last answer, {"ts", "f": {name: (an hour, mark)}}: makrosit/top30.py


def src_hyperliquid(now):
    d = _json(HL, body={"type": "metaAndAssetCtxs"})
    out = parse_hyperliquid(d)
    HL_ALL.update(ts=int(now), f={u.get("name"): (_f((c or {}).get("funding")), _f((c or {}).get("markPx")))
                                  for u, c in zip(d[0].get("universe") or [], d[1])})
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
    return {"premium": prem, "hist": []}   # the 30 days of context come once from the backfill (src_povijest)


def cb_daily(now):
    """[(day, Coinbase / Binance - 1)] from both exchanges' daily closes (the last ~30 full days)."""
    cbd = {int(r[0]) // D * D: _f(r[4]) for r in _json(f"{CB}/candles?granularity=86400")}
    bnd = {_ms(r[0]) // D * D: _f(r[4]) for r in _json(f"{BNS}/klines?symbol=BTCUSDT&interval=1d&limit=35")}
    today = int(now) // D * D
    gaps = ((d, cbd[d] / bnd[d] - 1) for d in bnd if d in cbd and cbd[d] and bnd[d] and d < today)
    return _series((d, g) for d, g in gaps if abs(g) < CBP_MAX)   # a broken candle is no premium


CBP_MAX = 0.03   # a Coinbase / Binance gap of 3 % or more is a data error (a missing or partial candle), not a premium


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


def _day_ts(txt):
    """'2026-11-27' (also '2026-11-27 00:00:00' / '2026/11/27') -> that UTC midnight in seconds, else None."""
    txt = (txt or "").strip().strip('"')[:10].replace("/", "-")
    try:
        return calendar.timegm(time.strptime(txt, "%Y-%m-%d"))
    except ValueError:
        return None


def parse_fred(text):
    """[(day, value)] of one FRED series from its graph CSV ("observation_date,DGS10" or the older "DATE,DGS10"
    header, CRLF, a BOM, "." / "" / "#N/A" for days without a value) or its plain-text table (data/<id>.txt:
    "DATE  VALUE" after a free-text header). Raises ValueError on an HTML page (a block or an error page)."""
    text = (text or "").lstrip("\ufeff")
    if text.lstrip()[:1] == "<":
        raise ValueError("FRED: HTML umjesto podataka")
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line.lstrip('"')[:1].isdigit():
            continue
        parts = next(csv.reader([line])) if "," in line else line.split()
        if len(parts) < 2:
            continue
        t = _day_ts(parts[0])
        v = _f(parts[1].strip().strip('"')) if parts[1].strip() not in ("", ".", "#N/A", "NaN") else None
        if t is None or v is None:
            continue
        out.append((t, v))
    return _series(out, 100)


FRED_TXT = "https://fred.stlouisfed.org/data/{sid}.txt"   # keyless plain-text copy: the second FRED try (whole history)
FRED_TIMEOUT = 8          # 6.12.: FRED times out from Frankfurt (Render) every run; a short try, then the fallbacks
FRED_SKIP = 24 * H        # after a FRED timeout FRED is not tried again for a day (kv fred_skip_until)
FB_TIMEOUT = 15           # each free fallback call
FRED_BUDGET = 60          # the whole src_fred, worst case (each call's timeout is cut to what is left)
# Free keyless fallbacks per series (6.12., all checked live from the sandbox; stored under the same FRED keys):
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
            "{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
NYFED = "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate={a}&endDate={b}"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?range=6mo&interval=1d"
STOOQ = "https://stooq.com/q/d/l/?s=%5Espx&i=d"   # answers a JavaScript check to a script (6.12.): the last try
ECB = "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?lastNObservations=80&format=csvdata"
FRANKFURTER = "https://api.frankfurter.dev/v1/{a}..?from=USD&to=EUR"
# log names of the sources (the "_izvori" field of the row and the log line)
SRC_HR = {"fred": "FRED", "fred_txt": "FRED tekst", "riznica": "riznica", "nyfed": "njujorški Fed", "yahoo": "Yahoo",
          "stooq": "stooq", "ecb": "ECB", "frankfurter": "Frankfurter (ECB)"}
DOLLAR_PROXY = ("ecb", "frankfurter")   # DTWEXBGS from these = euros per dollar (rising = stronger dollar), not the index
_FRED_SKIP_MEM = {}   # the skip when src_fred runs without a database (tests, a manual call)


class NemaVremena(Exception):
    """src_fred's FRED_BUDGET is used up: the remaining calls are not made (not a FRED timeout: no skip)."""


def _is_timeout(e):
    import socket
    if isinstance(e, (TimeoutError, socket.timeout)):
        return True
    return isinstance(e, urllib.error.URLError) and isinstance(getattr(e, "reason", None), (TimeoutError, socket.timeout))


def parse_treasury(text):
    """[(day, 10-year yield)] from the Treasury's daily par yield curve CSV ("Date,...,"10 Yr",..." with MM/DD/YYYY
    days, newest first). Raises ValueError on HTML or a CSV without the column."""
    text = (text or "").lstrip("﻿")
    if text.lstrip()[:1] == "<":
        raise ValueError("riznica: HTML umjesto podataka")
    rows = list(csv.reader(text.splitlines()))
    if not rows:
        return []
    head = [h.strip() for h in rows[0]]
    if "10 Yr" not in head or "Date" not in head:
        raise ValueError("riznica: nema stupca 10 Yr")
    di, vi = head.index("Date"), head.index("10 Yr")
    out = []
    for r in rows[1:]:
        if len(r) <= max(di, vi):
            continue
        try:
            t = calendar.timegm(time.strptime(r[di].strip(), "%m/%d/%Y"))
        except ValueError:
            continue
        out.append((t, _f(r[vi]) if r[vi].strip() else None))
    return _series(out, 100)


def parse_nyfed(d):
    """[(day, EFFR %)] from the NY Fed's rates API ({"refRates": [{"effectiveDate", "percentRate"}]})."""
    return _series([(_day_ts(r.get("effectiveDate")), _f(r.get("percentRate")))
                    for r in (d or {}).get("refRates") or [] if (r.get("type") or "EFFR") == "EFFR"], 100)


def parse_yahoo(d):
    """[(day, close)] from Yahoo's chart API (timestamps at the US open: cut to the UTC day)."""
    res = (((d or {}).get("chart") or {}).get("result") or [None])[0] or {}
    ts = res.get("timestamp") or []
    cl = ((((res.get("indicators") or {}).get("quote") or [{}])[0]) or {}).get("close") or []
    return _series([(int(t) // D * D, None if _f(c) is None else round(_f(c), 2)) for t, c in zip(ts, cl)], 100)


def parse_stooq(text):
    """[(day, close)] from stooq's daily CSV (Date,Open,High,Low,Close,Volume). HTML (its JavaScript check) raises."""
    text = (text or "").lstrip("﻿")
    if text.lstrip()[:1] == "<":
        raise ValueError("stooq: HTML umjesto podataka")
    rows = list(csv.reader(text.splitlines()))
    if not rows or "Close" not in rows[0]:
        raise ValueError("stooq: nema stupca Close")
    ci = rows[0].index("Close")
    return _series([(_day_ts(r[0]), _f(r[ci])) for r in rows[1:] if len(r) > ci], 100)


def parse_ecb(text):
    """[(day, euros per dollar)] from the ECB's EUR/USD reference rate CSV (OBS_VALUE = dollars per euro, inverted so
    a rising line = a stronger dollar)."""
    text = (text or "").lstrip("﻿")
    if text.lstrip()[:1] == "<":
        raise ValueError("ECB: HTML umjesto podataka")
    rows = list(csv.reader(text.splitlines()))
    if not rows or "OBS_VALUE" not in rows[0] or "TIME_PERIOD" not in rows[0]:
        raise ValueError("ECB: nema stupca OBS_VALUE")
    ti, vi = rows[0].index("TIME_PERIOD"), rows[0].index("OBS_VALUE")
    out = []
    for r in rows[1:]:
        v = _f(r[vi]) if len(r) > vi else None
        out.append((_day_ts(r[ti]) if len(r) > ti else None, round(1 / v, 6) if v else None))
    return _series(out, 100)


def parse_frankfurter(d):
    """[(day, euros per dollar)] from frankfurter.dev's time series (base USD: already euros per dollar)."""
    return _series([(_day_ts(day), _f((x or {}).get("EUR"))) for day, x in ((d or {}).get("rates") or {}).items()], 100)


def _fallbacks(now, start):
    """{series: [(source name, fetch(timeout) -> [(day, value)])]} in the order tried after FRED."""
    y = time.gmtime(now).tm_year
    years = sorted({y, time.gmtime(now - 75 * D).tm_year})   # early in the year: the previous year's CSV too
    end = time.strftime("%Y-%m-%d", time.gmtime(now))

    def treasury(to):
        pts = []
        for yr in years:
            pts += parse_treasury(_get(TREASURY.format(y=yr), timeout=to()).decode("utf-8", "replace"))
        return _series(pts, 100)
    return {
        "DGS10": [("riznica", treasury)],
        "DFF": [("nyfed", lambda to: parse_nyfed(json.loads(_get(NYFED.format(a=start, b=end), timeout=to()))))],
        "SP500": [("yahoo", lambda to: parse_yahoo(json.loads(_get(YAHOO, timeout=to())))),
                  ("stooq", lambda to: parse_stooq(_get(STOOQ, timeout=to()).decode("utf-8", "replace")))],
        "DTWEXBGS": [("ecb", lambda to: parse_ecb(_get(ECB, timeout=to()).decode("utf-8", "replace"))),
                     ("frankfurter", lambda to: parse_frankfurter(
                         json.loads(_get(FRANKFURTER.format(a=start), timeout=to()))))],
    }


def _skip_until(con):
    if con is None:
        return _FRED_SKIP_MEM.get("until", 0)
    r = con.execute("SELECT v FROM kv WHERE k='fred_skip_until'").fetchone()
    try:
        return int(r[0]) if r else 0
    except (TypeError, ValueError):
        return 0


def _set_skip(con, until):
    if con is None:
        _FRED_SKIP_MEM["until"] = until
        return
    con.execute("INSERT OR REPLACE INTO kv VALUES ('fred_skip_until', ?)", (str(int(until)),))
    con.commit()


def src_fred(now, con=None, clock=time.monotonic):
    """The four series, each on its own (6.12.): FRED first (graph CSV from 75 days back, else its plain-text copy) with
    a short timeout; a FRED timeout skips FRED for the rest of this pass and for FRED_SKIP (from Frankfurt it times
    out every time). Then the free fallbacks of _fallbacks, stored under the same keys: US Treasury (DGS10), NY Fed
    EFFR (DFF), Yahoo then stooq (SP500), ECB then Frankfurter EUR/USD as euros per dollar (DTWEXBGS: a PROXY of the
    dollar, not the broad index; "_dolar" says so, the page labels it "dolar prema euru"). "_izvori" names the source
    of each series. Every call's timeout is at most FB_TIMEOUT and cut to what is left of FRED_BUDGET. The error names
    each series and why."""
    start = time.strftime("%Y-%m-%d", time.gmtime(now - 75 * D))
    deadline = clock() + FRED_BUDGET
    fred_on = now >= _skip_until(con)
    out, errs, used = {}, [], {}
    fbs = _fallbacks(now, start)

    def left(cap):
        def to():
            rest = deadline - clock()
            if rest < 1:
                raise NemaVremena()
            return max(1, min(cap, rest))
        return to

    for s in FRED:
        why = []
        tries = []
        if fred_on:
            tries += [("fred", lambda to, s=s: parse_fred(
                          _get(f"{FREDURL}?id={s}&cosd={start}", timeout=to()).decode("utf-8", "replace"))),
                      ("fred_txt", lambda to, s=s: parse_fred(
                          _get(FRED_TXT.format(sid=s), timeout=to()).decode("utf-8", "replace")))]
        else:
            why.append("FRED preskočen")
        tries += fbs[s]
        for name, fetch in tries:
            if name.startswith("fred") and not fred_on:
                continue
            try:
                pts = [p for p in fetch(left(FRED_TIMEOUT if name.startswith("fred") else FB_TIMEOUT))
                       if p[0] >= now - 100 * D]   # every source: the last 100 days, like the FRED text copy
                if not pts:
                    raise ValueError("prazno")
                out[s], used[s] = pts, name
                break
            except Exception as e:  # noqa: BLE001 - one source / series failing keeps the others
                why.append(f"{SRC_HR[name]} {_err(e)}")
                if name.startswith("fred") and _is_timeout(e):
                    fred_on = False                       # the rest of this pass without FRED
                    _set_skip(con, now + FRED_SKIP)       # and the next day too
        if s not in out:
            errs.append(f"{s} " + " / ".join(why))
    if not any(out.values()):
        raise ValueError("; ".join(errs) or "prazno")
    out["_izvori"] = used
    if used.get("DTWEXBGS") in DOLLAR_PROXY:
        out["_dolar"] = "eur"
    if errs:
        out["_errs"] = errs
    return out


def fred_log(data):
    """'DGS10 riznica, DTWEXBGS FRED, SP500 Yahoo, DFF njujorški Fed' (the proxy: 'dolar ECB') of a src_fred row."""
    used = (data or {}).get("_izvori") or {}
    return ", ".join((f"dolar {SRC_HR[used[s]]}" if used[s] in DOLLAR_PROXY else f"{s} {SRC_HR.get(used[s], used[s])}")
                     for s in FRED if s in used)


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


def _expiry_ts(code):
    """'25DEC26' -> that day 08:00 UTC (Deribit's expiry time), None when it is not a date."""
    try:
        return calendar.timegm(time.strptime(code, "%d%b%y")) + 8 * H
    except ValueError:
        return None


def max_pain(strikes):
    """strikes: {strike: (call OI, put OI)} of ONE expiry (OI in coins). The price at expiry at which the option
    holders together would be paid the least: argmin over the strikes P of sum(call OI x max(0, P - K) + put OI x
    max(0, K - P)). Returns (strike, payout in coins x USD at it) or None."""
    ks = sorted(k for k, (c, pu) in strikes.items() if (c or 0) + (pu or 0) > 0)
    if not ks:
        return None
    best = None
    for p in ks:
        pay = sum((c or 0) * max(0.0, p - k) + (pu or 0) * max(0.0, k - p) for k, (c, pu) in strikes.items())
        if best is None or pay < best[1]:
            best = (p, pay)
    return best


def _last_friday(ts):
    tm = time.gmtime(ts)
    nxt = calendar.timegm((tm.tm_year + (tm.tm_mon == 12), tm.tm_mon % 12 + 1, 1, 0, 0, 0)) - D
    while time.gmtime(nxt).tm_wday != 4:
        nxt -= D
    return nxt // D * D == ts // D * D


def options_maxpain(rows, now):
    """{"index": the coin's index price, "exp": [{"kind": "weekly"/"monthly", "ts", "strike", "oi", "calls", "puts"}]}
    of one currency's option book summary: the nearest Friday expiry (at least an hour away) and the nearest
    end-of-month expiry (the last Friday of a month; the same one is listed once, as monthly)."""
    by = {}
    index = None
    for r in rows or []:
        parts = (r.get("instrument_name") or "").split("-")
        if len(parts) != 4 or parts[3] not in ("C", "P"):
            continue
        ts, k, oi = _expiry_ts(parts[1]), _f(parts[2]), _f(r.get("open_interest")) or 0.0
        if ts is None or k is None:
            continue
        index = index or _f(r.get("estimated_delivery_price"))
        x = by.setdefault(ts, {}).setdefault(k, [0.0, 0.0])
        x[0 if parts[3] == "C" else 1] += oi
    fut = sorted(t for t in by if t > now + H and time.gmtime(t).tm_wday == 4)
    want = []
    monthly = next((t for t in fut if _last_friday(t)), None)
    weekly = next((t for t in fut if t != monthly), None)
    if weekly and (monthly is None or weekly < monthly):
        want.append(("weekly", weekly))
    if monthly:
        want.append(("monthly", monthly))
    out = []
    for kind, ts in want:
        mp = max_pain({k: tuple(v) for k, v in by[ts].items()})
        if not mp:
            continue
        calls = sum(v[0] for v in by[ts].values())
        puts = sum(v[1] for v in by[ts].values())
        out.append({"kind": kind, "ts": ts, "strike": mp[0], "oi": calls + puts, "calls": calls, "puts": puts})
    return {"index": index, "exp": out}


def src_deribit(now):
    """DVOL (BTC), the BTC put/call ratio, and the max pain of BTC and ETH options (one book summary per currency:
    the BTC one was already read for the put/call ratio, so only ETH is a new call)."""
    end = int(now) * 1000
    d = _json(f"{DERIBIT}/get_volatility_index_data?currency=BTC&resolution=1D&start_timestamp={end - 62 * D * 1000}"
              f"&end_timestamp={end}")
    out = {"dvol": _series(((_ms(r[0]), _f(r[4])) for r in (d.get("result") or {}).get("data") or []), 62),
           "maxpain": {}}
    for cur in ("BTC", "ETH"):
        try:
            rows = _json(f"{DERIBIT}/get_book_summary_by_currency?currency={cur}&kind=option").get("result")
        except Exception:  # noqa: BLE001
            rows = None
        if cur == "BTC":
            out["putcall"] = parse_putcall(rows) if rows else None
        if rows:
            mp = options_maxpain(rows, now)
            if mp["exp"]:
                out["maxpain"][cur] = mp
    if not out["dvol"]:
        raise ValueError("prazno")
    return out


CG_EXCHANGES = {"binance": "Binance", "gdax": "Coinbase", "okex": "OKX", "bybit_spot": "Bybit"}


def parse_cg_volume(rows):
    """[(UTC day, volume in BTC)] of one CoinGecko /exchanges/<id>/volume_chart answer: a point at 00:00 UTC holds the
    24 h volume of the day BEFORE it (checked 5.12.: one point a day at midnight with days=90)."""
    out = {}
    for r in rows or []:
        if not isinstance(r, (list, tuple)) or len(r) < 2:
            continue
        t, v = _ms(r[0]), _f(r[1])
        if v is None or v <= 0:
            continue
        out[(t - 1) // D * D] = v
    return sorted(out.items())


def src_cg_vol(now):
    """Spot volume of the four largest exchanges (CoinGecko, in BTC; 4 calls a day, 90 days each so a missed day fills
    in). The correlations (makrosit/korelacije.py) turn it into USD with the BTC close of the day."""
    out, errs = {}, []
    for ex in CG_EXCHANGES:
        try:
            out[ex] = parse_cg_volume(cg(f"/exchanges/{ex}/volume_chart?days=90"))[-90:]
        except Exception as e:  # noqa: BLE001
            errs.append(f"{ex} {_err(e)}")
    if not any(out.values()):
        raise ValueError("; ".join(errs)[:100] or "prazno")
    if errs:
        out["_errs"] = errs
    return out


def src_hl_kitovi(now, con):
    from makrosit import kitovi
    return kitovi.src_hl_kitovi(now, con)


def src_zidovi(now, con):
    from makrosit import zidovi
    return zidovi.src_zidovi(now, con)


def src_signali(now, con):
    from makrosit import signali
    return signali.src_signali(now, con)


def src_vijesti(now, con):
    from makrosit import vijesti
    return vijesti.src_vijesti(now, con)


def src_top30(now, con):
    from makrosit import top30
    return top30.src_top30(now, con)


def src_korel(now, con):
    from makrosit import korelacije
    return korelacije.compute(now, con)


def daily_mean(pairs):
    """[(ts, v)] (any spacing) -> [(UTC day, mean of that day)] oldest first."""
    days = {}
    for t, v in pairs:
        if v is None or t is None:
            continue
        d = int(t) // D * D
        a = days.setdefault(d, [0.0, 0])
        a[0] += v
        a[1] += 1
    return [(d, a[0] / a[1]) for d, a in sorted(days.items())]


def _hl_fund_hist(coin, now, days=20):
    """Hyperliquid hourly funding of the last `days` days (one POST; at most 500 rows come back = ~20 days)."""
    rows = _json(HL, body={"type": "fundingHistory", "coin": coin, "startTime": int((now - days * D) * 1000)})
    return daily_mean((_ms(r["time"]), _f(r.get("fundingRate"))) for r in rows or [] if isinstance(r, dict))


def src_povijest(now):
    """ONE-OFF history backfill (5.12., vlasnik: "ovdje nema skoro ništa podataka"): 30 days of context from the free
    APIs that give it in one call, so the charts are full from the first day. Runs once (source "povijest": at the first
    pass, a failed attempt again after BACKFILL_RETRY; the row ages out after KEEP_D days and is then fetched again,
    by which time the hourly rows hold the same history). Requests: Binance fundingRate x3 (BTC, ETH, SOL, 90
    settlements = 30 days), openInterestHist x2 and globalLongShortAccountRatio x1 (period 1d, limit 30), Hyperliquid
    fundingHistory x16 (BTC, ETH, SOL and the meme perps; ~20 days each), Coinbase + Binance spot daily candles x2
    (the Coinbase premium per day). Each part on its own: a blocked host (Binance from the US) leaves the others."""
    out, errs = {"bn_fund": {}, "bn_oi": {}, "bn_ls": [], "hl_fund": {}, "cbp": []}, []
    for c in MAJORS:
        try:
            rows = _json(f"{FAPI}/fapi/v1/fundingRate?symbol={c}USDT&limit=90")
            out["bn_fund"][c] = daily_mean((_ms(r["fundingTime"]), _f(r.get("fundingRate"))) for r in rows)
        except Exception as e:  # noqa: BLE001
            errs.append(f"binance {_err(e)}")
            break   # one refusal = the host is blocked here: no more Binance calls
    if out["bn_fund"]:
        for c in COINS:
            try:
                out["bn_oi"][c] = _bn_oi(c, 30)
            except Exception as e:  # noqa: BLE001
                errs.append(f"binance oi {_err(e)}")
        try:
            out["bn_ls"] = _bn_ls(30)
        except Exception as e:  # noqa: BLE001
            errs.append(f"binance ls {_err(e)}")
    for c in MAJORS + MEMES:
        try:
            out["hl_fund"][c] = _hl_fund_hist(c, now)
        except Exception as e:  # noqa: BLE001
            errs.append(f"hyperliquid {c} {_err(e)}")
    try:
        out["cbp"] = cb_daily(now)
    except Exception as e:  # noqa: BLE001
        errs.append(f"coinbase {_err(e)}")
    if not (out["bn_fund"] or out["hl_fund"] or out["cbp"]):
        raise ValueError("; ".join(errs)[:100] or "prazno")
    if errs:
        out["_errs"] = errs[:8]
    return out


# 8.12. (revizija 7.12., vlasnik odobrio prijedlog 2): the whales are read every 6 h, not every 2: 4 passes x ~120
# position reads = ~480 a day instead of ~1,440 (free, keyless; the saving is in requests and in the process's time).
# The card shows the time of its reading; it counts as late after 2 x this (12 h), like every other source.
KITOVI_EVERY_H = 6

# name -> (every_s, night-only daily, fn, needs con)
SOURCES = {
    "binance": (H, False, src_binance, False),
    "bybit": (H, False, src_bybit, False),
    "okx": (H, False, src_okx, False),
    "okx_liq": (H, False, src_okx_liq, True),
    "hyperliquid": (H, False, src_hyperliquid, False),
    "coinbase": (H, False, src_coinbase, False),
    "sol_cvd": (H, False, lambda now, con: _cvd().src_sol_cvd(now, con), True),   # SOL spot against perp (25.12.)
    "cg_global": (6 * H, False, src_cg_global, False),
    "okx_fhist": (8 * H, False, src_okx_fhist, False),
    "fred": (D, True, src_fred, True),         # con: the 24 h FRED skip (kv)
    "stable": (D, True, src_stable, False),
    "deribit": (D, True, src_deribit, False),
    "hl_kitovi": (KITOVI_EVERY_H * H, False, src_hl_kitovi, True),   # whales on Hyperliquid (makrosit/kitovi.py)
    "zidovi": (H, False, src_zidovi, True),             # SOL order-book walls and balance (makrosit/zidovi.py)
    "signali": (H, False, src_signali, True),           # signs on the chart, volume by price (makrosit/signali.py)
    "top30": (H, False, src_top30, True),               # the 30 largest coins, daily candles (makrosit/top30.py)
    "cg_vol": (D, True, src_cg_vol, False),             # big exchanges' spot volume (CoinGecko, 4 calls a day)
    "likv": (H, False, lambda now, con: _likv().src_likv(now, con), True),         # liquidation map (17.12.)
    "btcminuta": (H, False, lambda now, con: _btcm().src_btcminuta(now, con), True),   # BTC's day in one report (23.12.)
    "novac": (D, True, lambda now, con: _novac().src_novac(now, con), True),       # M2 / M3 / BTC months (17.12.)
    "zakljucak": (H, False, lambda now, con: _zaklj().src_zakljucak(now, con), True),   # up or down, and why (23.12.)
    "vijesti": (H, False, src_vijesti, True),           # official news, titles and links (makrosit/vijesti.py)
    "likv_test": (D, True, lambda now, con: _likv().src_likv_test(now, con), True),  # the map's history test
    "odbijanje": (D, True, lambda now, con: _odb().src_odbijanje(now, con), True),  # BTC / ETH bounces (18.12.)
    "korel": (D, True, src_korel, True),                # correlations, nightly (makrosit/korelacije.py), last
    "povijest": (None, False, src_povijest, False),   # one-off backfill (due(): once, a failure retried later)
}
FALLBACK = {"cg_deriv": (H, src_cg_deriv)}
EVERY = {**{k: v[0] for k, v in SOURCES.items() if v[0]}, "cg_deriv": H}
# 8.12.: a FAILED read of these is tried again this soon, not after the whole interval, so one bad pass of a six-hour
# source does not leave its card without data for half a day (a failed whale pass is at most ~10 requests)
RETRY = {"hl_kitovi": H}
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
    if every is None:   # the one-off backfill: until it has worked once, then never (until its row ages out)
        return last_ok is None and (last_try is None or now - last_try >= BACKFILL_RETRY)
    if not daily:
        if last_try is None:
            return True
        failed = last_ok is None or last_ok < last_try
        return now - last_try >= (min(every, RETRY[src]) if failed and src in RETRY else every) - MARGIN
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
    """Short error text for the row and the log: the type, the HTTP code, and for our own ValueError its message
    (never a URL, so no key can leak; the messages are ours)."""
    code = f" {e.code}" if isinstance(e, urllib.error.HTTPError) else ""
    msg = f": {str(e)[:90]}" if type(e) is ValueError and str(e) and "://" not in str(e) else ""
    return f"{type(e).__name__}{code}{msg}"


def tick(con=None, now=None, night=None, only=None, log=print):
    """One pass: every due source (or only those named), each on its own; the CoinGecko fallback when binance or bybit
    failed now. Returns {src: "ok" / error}."""
    own = con is None
    con = con or connect()
    now = int(now or time.time())
    res, notes = {}, {}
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
                if name == "fred":   # the log names the source of each series (6.12.)
                    notes[name] = fred_log(data) + (f"; {'; '.join(data['_errs'])}" if data.get("_errs") else "")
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
        # 25.12.: the whale snapshots go only after their daily row is in cuvanje.db (ops/cuvanje.py)
        from ops import cuvanje
        cuvanje.kitovi(con, now, KEEP_D, log=log)
        con.execute("DELETE FROM snap WHERE ts < ? AND src != 'hl_kitovi'", (now - KEEP_D * D,))
        con.execute("DELETE FROM liq_h WHERE hour < ?", (now - KEEP_D * D,))
        con.commit()
    finally:
        if own:
            con.close()
    if log and res:
        log("makro situacija: " + ", ".join(f"{k} {v}" + (f" ({notes[k]})" if k in notes else "") for k, v in res.items())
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
    """{"h24": {"long", "short", "hours"}, "days": [(day, total)], "since"}: OKX BTC + SOL liquidations; hours = hours of the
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
    return {"h24": {"long": lo, "short": sh, "hours": hours}, "days": full, "since": since}


def liq_multi(con, now):
    """Liquidations of every exchange we hear: OKX (REST pages, BTC and SOL only) from liq_h, Binance and Bybit (the
    websockets, makrosit/wsliq.py) from liq_x. {"today": {ex: {"long", "short", "n"}}, "h24": {ex: {...}},
    "largest": {"ex", "coin", "side", "usd"} of today, "days": [(day, {ex: total})] of the full days (30 at most),
    "cov": {ex: share of today's hours seen}, "today_ts", "hours_today"}. Empty dicts without data."""
    today = int(now) // D * D
    out = {"today": {}, "h24": {}, "largest": None, "days": [], "cov": {}, "today_ts": today,
           "hours_today": (int(now) - today) / H, "coins": {}}
    days = {}

    def add(ex, hour, lo, sh, n):
        lo, sh = lo or 0.0, sh or 0.0
        if hour >= today:
            x = out["today"].setdefault(ex, {"long": 0.0, "short": 0.0, "n": 0})
            x["long"] += lo
            x["short"] += sh
            x["n"] += n or 0
        if hour >= now - 24 * H:
            x = out["h24"].setdefault(ex, {"long": 0.0, "short": 0.0, "n": 0})
            x["long"] += lo
            x["short"] += sh
            x["n"] += n or 0
        if hour < today:
            d = days.setdefault(hour // D * D, {})
            d[ex] = d.get(ex, 0.0) + lo + sh
    since = min((int(r[0]) for r in con.execute("SELECT v FROM kv WHERE k LIKE 'liq_since:%'")), default=None)
    for hour, lo, sh, n in con.execute("SELECT hour, long_usd, short_usd, n FROM liq_h WHERE hour >= ?",
                                       (today - 31 * D,)):
        add("okx", hour, lo, sh, n)
    if since is not None:
        out["cov"]["okx"] = 1.0 if since <= today else max(0.0, (now - since) / max(1, now - today))
    try:
        rows = con.execute("SELECT hour, ex, coin, long_usd, short_usd, n, max_usd, max_side FROM liq_x "
                           "WHERE hour >= ?", (today - 31 * D,)).fetchall()
        cov = con.execute("SELECT ex, SUM(secs) FROM liq_cov WHERE hour >= ? GROUP BY ex", (today,)).fetchall()
        first = dict(con.execute("SELECT ex, MIN(hour) FROM liq_cov GROUP BY ex").fetchall())
    except sqlite3.Error:
        rows, cov, first = [], [], {}
    for hour, ex, coin, lo, sh, n, mx, ms in rows:
        add(ex, hour, lo, sh, n)
        if hour >= today:
            c = out["coins"].setdefault(coin, {"long": 0.0, "short": 0.0})
            c["long"] += lo or 0.0
            c["short"] += sh or 0.0
            if mx and (out["largest"] is None or mx > out["largest"]["usd"]):
                out["largest"] = {"ex": ex, "coin": coin, "side": ms, "usd": mx}
    elapsed = max(1.0, now - today)
    for ex, secs in cov:
        out["cov"][ex] = min(1.0, (secs or 0.0) / elapsed)
    # a full day counts for an exchange only from the first full day it was heard
    full = []
    for d, per in sorted(days.items()):
        if d + D > today:
            continue
        keep = {ex: v for ex, v in per.items() if (ex == "okx" and since is not None and d >= -(-since // D) * D)
                or (ex != "okx" and first.get(ex) is not None and d >= -(-first[ex] // D) * D)}
        if keep:
            full.append((d, keep))
    out["days"] = full[-30:]
    return out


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
