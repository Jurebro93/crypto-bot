"""Money supply and Bitcoin (17.12.2026., vlasnik: "dodati grafove za M2 i M3 money supply i uspostaviti korelaciju sa
influencerima i kretanjem cijene Bitcoina"; "kako se stvarno kretao Bitcoin i total market cap").

Sources (free, keyless; read once a day at night, 8 requests):
  M2 (USA)        the Federal Reserve's H.6 release, the monthly seasonally adjusted M2 (series M2.M, billions of
                  dollars) from its data download (federalreserve.gov); FRED's M2SL as the fallback (FRED does not
                  answer from the server's region most days, makrosit/collect.src_fred)
  M3 (euro area)  the ECB's data API, BSI M3 outstanding amounts, monthly, seasonally adjusted (millions of euros)
  Bitcoin         daily closes from Bitstamp since 2014 (its public OHLC, 1,000 days a call: 5 calls), the close of
                  each month's last day
  total market    CoinGecko /global/market_cap_chart (365 days), tried at most once a week (FAIL_RETRY_D) since not
  value           every plan serves it; its days are archived in kor_d under "mcap_lvl" (makrosit/korelacije.py also
                  archives the 6-hourly /global readings there, so the series grows either way)

The test: every month's change of the money supply (log) against Bitcoin's return in the same month and 1, 2 and 3
months later (the H.6 figure of a month is published about four weeks after it ends, so lag 1 is the first a reader
could have acted on). Rank correlation, a 99 % moving-block bootstrap interval (blocks of BLOCK months) and the same
sign in both halves before a lag is called reliable. Four lags of two series are eight tests: a lag that passes alone
is said as such.

ANALYSIS ONLY: nothing here feeds an entry, an exit, the demo or real money.
"""
import calendar
import csv
import io
import json
import math
import time

from makrosit import collect as C

D = 86400
FED_H6 = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H6&series=798e2796917702a5f8423426ba7e6b42"
          "&lastobs=200&from=&to=&filetype=csv&label=include&layout=seriescolumn")
FRED_M2 = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=M2SL&cosd=2013-01-01"
ECB_M3 = ("https://data-api.ecb.europa.eu/service/data/BSI/M.U2.Y.V.M30.X.1.U2.2300.Z01.E"
          "?format=csvdata&startPeriod=2013-01")
BITSTAMP = "https://www.bitstamp.net/api/v2/ohlc/btcusd/?step=86400&limit=1000&start={start}"
BTC_FROM = calendar.timegm((2014, 1, 1, 0, 0, 0))
TEST_FROM = calendar.timegm((2015, 1, 1, 0, 0, 0))
LAGS = (0, 1, 2, 3)
BLOCK = 6
MIN_MONTHS = 36
FAIL_RETRY_D = 7


def month0(ts):
    g = time.gmtime(int(ts))
    return calendar.timegm((g.tm_year, g.tm_mon, 1, 0, 0, 0))


def _ym(s):
    """'2026-10' -> the month's first second (UTC)."""
    y, m = s.strip()[:7].split("-")
    return calendar.timegm((int(y), int(m), 1, 0, 0, 0))


def parse_h6(text):
    """[(month, M2 in dollars)] of the H.6 download (the column "M2.M": seasonally adjusted, billions)."""
    rows = list(csv.reader(io.StringIO(text)))
    head = next((i for i, r in enumerate(rows) if r and r[0].strip() == "Time Period"), None)
    if head is None or "M2.M" not in rows[head]:
        raise ValueError("H.6 bez stupca M2.M")
    col = rows[head].index("M2.M")
    out = []
    for r in rows[head + 1:]:
        if len(r) > col and r[0][:4].isdigit():
            v = C._f(r[col])
            if v:
                out.append((_ym(r[0]), v * 1e9))
    return out


def parse_fred(text):
    out = []
    for r in csv.reader(io.StringIO(text)):
        if len(r) >= 2 and r[0][:4].isdigit():
            v = C._f(r[1])
            if v:
                out.append((month0(calendar.timegm(time.strptime(r[0][:10], "%Y-%m-%d"))), v * 1e9))
    return out


def parse_ecb(text):
    """[(month, M3 in euros)] of the ECB csvdata answer (millions)."""
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        v = C._f(r.get("OBS_VALUE"))
        if v and (r.get("TIME_PERIOD") or "")[:4].isdigit():
            out.append((_ym(r["TIME_PERIOD"]), v * 1e6))
    return out


def btc_months(get, now):
    """{month: the close of its last day} from Bitstamp's daily candles since BTC_FROM; the running month is left out."""
    closes = {}
    start = BTC_FROM
    while start < now:
        d = get(BITSTAMP.format(start=start))
        rows = ((d.get("data") or {}).get("ohlc") or []) if isinstance(d, dict) else []
        if not rows:
            break
        for r in rows:
            t, c = int(r.get("timestamp") or 0), C._f(r.get("close"))
            if t and c:
                closes[t // D * D] = c
        last = max(int(r.get("timestamp") or 0) for r in rows)
        if last + D <= start:
            break
        start = last + D
    cur = month0(now)
    out = {}
    for t in sorted(closes):
        m = month0(t)
        if m < cur:
            out[m] = closes[t]   # ascending: the month's last day wins
    return out


def btc_iz_serije(now, path=None):
    """{month: the close of its last day} from the daily series of the projects (market/cijene.zatvaranja); a month without its last day is left out."""
    from market import cijene
    dani = cijene.zatvaranja("btc", 6000, now, path)
    zadnji = {month0(t): c for t, c in dani if month0(t + D) != month0(t)}
    return {m: c for m, c in zadnji.items() if m < month0(now)}


def changes(s):
    """{month: log(v[m] / v[previous month])} of consecutive months."""
    ms = sorted(s)
    out = {}
    for a, b in zip(ms, ms[1:]):
        if month0(a + 32 * D) == b and s[a] > 0 and s[b] > 0:
            out[b] = math.log(s[b] / s[a])
    return out


def _next(m, k):
    for _i in range(k):
        m = month0(m + 32 * D)
    return m


def lag_stats(money, btc, b=1000):
    """{lag: {"n", "rho", "lo", "hi", "h1", "h2", "robust"}}: the money supply's change in month m against Bitcoin's
    return in month m + lag, months from TEST_FROM."""
    from makrosit import korelacije as K
    mc, br = changes(money), changes(btc)
    out = {}
    for lag in LAGS:
        ms = [m for m in sorted(mc) if m >= TEST_FROM and _next(m, lag) in br]
        xs, ys = [mc[m] for m in ms], [br[_next(m, lag)] for m in ms]
        r = {"n": len(ms), "rho": None, "robust": False}
        if len(ms) >= MIN_MONTHS:
            rho = K.spearman(xs, ys)
            ci = K.boot_ci(lambda ix: K.spearman([xs[i] for i in ix], [ys[i] for i in ix]), len(ms), b=b, block=BLOCK)
            half = len(ms) // 2
            h1, h2 = K.spearman(xs[:half], ys[:half]), K.spearman(xs[half:], ys[half:])
            r.update(rho=rho, lo=ci[0] if ci else None, hi=ci[1] if ci else None, h1=h1, h2=h2,
                     first=ms[0], last=ms[-1])
            r["robust"] = bool(rho is not None and ci and (ci[0] > 0 or ci[1] < 0) and h1 is not None
                               and h2 is not None and (h1 > 0) == (rho > 0) == (h2 > 0))
        out[str(lag)] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}
    return out


def yoy(s):
    """{month: the change against the same month a year before}."""
    return {m: s[m] / s[_prev_year(m)] - 1 for m in s if s.get(_prev_year(m))}


def _prev_year(m):
    g = time.gmtime(m)
    return calendar.timegm((g.tm_year - 1, g.tm_mon, 1, 0, 0, 0))


def mcap_backfill(con, now):
    """Tries CoinGecko's 365-day total market value chart at most once a week; its days go to kor_d ("mcap_lvl").
    The number of days stored, or the error."""
    r = con.execute("SELECT v FROM kv WHERE k = 'novac_mcap_try'").fetchone()
    if r and now - float(r[0]) < FAIL_RETRY_D * D:
        return "kasnije"
    con.execute("INSERT OR REPLACE INTO kv VALUES ('novac_mcap_try', ?)", (str(int(now)),))
    try:
        d = C.cg("/global/market_cap_chart?vs_currency=usd&days=365")
        pts = ((d or {}).get("market_cap_chart") or {}).get("market_cap") or []
        days = {}
        for t, v in pts:
            if v:
                days[int(t) // 1000 // D * D] = float(v)
        cur = int(now) // D * D
        rows = [(dd, "mcap_lvl", v) for dd, v in days.items() if dd < cur]
        from makrosit import korelacije as K
        con.executescript(K.SCHEMA)
        con.executemany("INSERT OR IGNORE INTO kor_d VALUES (?,?,?)", rows)
        con.commit()
        return len(rows)
    except Exception as e:  # noqa: BLE001
        con.commit()
        return C._err(e)


def src_novac(now, con, get_text=None, get_json=None):
    """The night's reading (see the module text): the series and the test, one row."""
    get_text = get_text or (lambda u: C._get(u, timeout=25).decode("utf-8", "replace"))
    get_json = get_json or C._json
    out, errs = {}, []
    try:
        out["m2"] = parse_h6(get_text(FED_H6))
        out["m2_src"] = "fed"
    except Exception as e:  # noqa: BLE001
        errs.append(f"M2 Fed: {C._err(e)}")
        try:
            out["m2"] = parse_fred(get_text(FRED_M2))
            out["m2_src"] = "fred"
        except Exception as e2:  # noqa: BLE001
            errs.append(f"M2 FRED: {C._err(e2)}")
    try:
        out["m3"] = parse_ecb(get_text(ECB_M3))
    except Exception as e:  # noqa: BLE001
        errs.append(f"M3 ECB: {C._err(e)}")
    try:
        from makrosit import izvori
        if izvori.novo("novac"):          # 28.12.: our own daily closes: two years now, a month more every month (MIN_MONTHS decides when they say something)
            btc = btc_iz_serije(now)
            out["_dijelovi"] = {"btc": ["coingecko"], "test": ["sluzbeno", "coingecko"]}
        else:
            btc = btc_months(get_json, now) if izvori.dohvat(("bitstamp",)) else {}
        out["btc"] = sorted(btc.items())
    except Exception as e:  # noqa: BLE001
        errs.append(f"BTC Bitstamp: {C._err(e)}")
        btc = {}
    if not out.get("m2") and not out.get("m3"):
        raise ValueError("; ".join(errs)[:110] or "bez podataka")
    test = {}
    for key in ("m2", "m3"):
        if out.get(key) and btc:
            test[key] = lag_stats(dict(out[key]), btc)
    out["test"] = test
    out["mcap"] = mcap_backfill(con, now) if con is not None else None
    out["errs"] = errs
    return out


def view(row):
    """The page's numbers of a stored row: the newest value and its month, the year's change, the best reliable lag."""
    if not row:
        return None
    v = {}
    for key in ("m2", "m3"):
        s = dict((int(a), b) for a, b in row.get(key) or [])
        if not s:
            continue
        last = max(s)
        y = yoy(s)
        t = (row.get("test") or {}).get(key) or {}
        rel = [(int(k), x) for k, x in t.items() if x.get("robust")]
        best = max(rel, key=lambda kx: abs(kx[1]["rho"]))[0] if rel else None
        n = max((x.get("n") or 0 for x in t.values()), default=0)
        v[key] = {"last": last, "value": s[last], "yoy": y.get(last), "lags": t, "best": best, "n": n,
                  "series": sorted(s.items())}
    return v


def dumps(row):
    return json.dumps(row, separators=(",", ":"))
