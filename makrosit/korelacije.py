"""What moves together (5.12.2026., vlasnik: "usporediti makro situaciju i izmisliti algoritam koji korelira koliko
su makroinfluenceri bili bullish ili bearish sa trenutnom makro situacijom i isto tako sa volumenom na najvećim
mjenjačnicama i na meme platformama; sve korelirati i izvući zaključke na makro stranici").

ANALYSIS ONLY: nothing here feeds an entry, an exit, the demo or real money; the page says it is not a signal.

Daily series, one value per UTC day d, every one KNOWN at the end of day d (no look-ahead):
  inf       macro influencers' net mood: (bullish - bearish) / accounts with a stance, of the countable calls POSTED
            during day d (makroinf/mood.sides: no jokes, promotions, conditional calls, withdrawals); a day needs
            mood.MOOD_RULES["min_accounts"] accounts with a side. Public rule: stances are public with a 7-day delay,
            so only days up to now - PUBLIC_DELAY_D are used (here and on the page).
  inf_w     the same weighted by each account's accuracy measured ONLY from outcomes finished by day d
            (makroinf/index.accuracy_at): a point-in-time weight, never today's score.
  fng       Fear & Greed of day d (market.db).
  fund      Bitcoin funding per 8 h, the day's mean (OKX settlements, Binance; makro_sit.db, archived in kor_d).
  oi        the day's change of Bitcoin open interest (log), OKX / Binance.
  stable    the day's change of the stablecoin supply (log), DefiLlama.
  dxy       the change of the US dollar index (FRED DTWEXBGS) since the previous reading; on days without it, of 100 x
            euros per dollar (the ECB proxy when FRED is unreachable, 6.12.; differenced within each source, never across).
  exvol     the day's change (log) of the spot volume of Binance, Coinbase, OKX and Bybit (CoinGecko, BTC volume x the
            BTC close), the exchanges present on both days only.
  memevol   the day's change (log) of the meme launch platforms' volume (pump.fun, PumpSwap, LaunchLab, Meteora DBC;
            market/trziste.meme_volume).
(17.12.-28.12. also "liq", the estimated liquidation pools of makrosit/likvkarta.py: gone from the pages with the map.)
Targets, from the close of day d on: btc0 / sol0 the same day's return (close d / close d-1), btc_p3 the 3 days BEFORE
(does the mood follow the price?), btc_f3 / sol_f3 the next 3 days (close d+3 / close d), exvol0 / memevol0 the same
day's volume change, memevol_f3 the next 3 days' mean volume against day d's; 17.12.: tot0 / tot_f3 the same for the
total crypto market value (CoinGecko /global, read every 6 hours, its daily mean archived as "mcap_lvl"; a year back
from /global/market_cap_chart when the plan serves it, makrosit/novac.mcap_backfill). Also 17.12.: the macro
influencers' mood per month against the month's change of the US money supply (makrosit/novac.py), said only from
M2_INF_MIN months on.

Method: Spearman rank correlation on the days both series have; MIN_N days before anything is said ("premalo
podataka" otherwise); a 99 % interval (ALPHA; about 60 pairs a night) from a moving-block bootstrap (blocks of BLOCK days keep the overlap of 3-day
returns and the autocorrelation; B resamples, a fixed seed so a night's run is reproducible); stability: the same sign
in the first and the second half of the days. A pair is "pouzdan" only with all three. The contrarian check: the days
whose inf is in the top EXTREME share of its OWN PAST (an expanding window, at least MIN_PAST earlier days: no future
quantile) against the other days, on the next 3 days of BTC; the same interval by block bootstrap.

Run nightly from the macro collector (source "korel", 01-06 Zagreb; collect.SOURCES), stored as one JSON row; the page
reads only that row. The makro_sit.db series that the source rows keep for ~40 days only are archived day by day in
kor_d, so the history grows past that.
"""
import json
import math
import random
import sqlite3
import time

D = 86400
DAYS = 180              # how far back the series are read
PUBLIC_DELAY_D = 7      # influencer stances are public with a 7-day delay (makroinf/public): the same here
MIN_N = 30              # days of overlap before a pair is judged
BLOCK = 5
B = 1000
EXTREME = 0.2
MIN_PAST = 20
MIN_EXTREME = 8
SEED = 20261205
ALPHA = 0.01           # a 99 % interval: about 60 pairs are tested each night, so 95 % would pass ~3 by chance

ROWS = ("inf", "inf_w", "fng", "fund", "oi", "stable", "dxy", "exvol", "memevol")
COLS = ("btc0", "btc_p3", "btc_f3", "sol_f3", "tot0", "tot_f3", "exvol0", "memevol0", "memevol_f3")
M2_INF_MIN = 12         # months of influencer mood before its link with M2 is judged
M2_INF_DAYS = 15        # days of mood a month needs to count
SAME = {("exvol", "exvol0"), ("memevol", "memevol0"), ("memevol", "memevol_f3")}
ARCHIVE = (("fund", "oi_okx", "oi_bn", "stable_lvl", "dxy_lvl", "dxy_eur_lvl", "mcap_lvl")
           + tuple(f"cgvol:{x}" for x in ("binance", "gdax", "okex", "bybit_spot")))
SCHEMA = "CREATE TABLE IF NOT EXISTS kor_d (day INTEGER, key TEXT, value REAL, PRIMARY KEY (day, key));"


# ---------- statistics ----------------------------------------------------------------------------------------------------

def ranks(xs):
    """Average ranks (ties share their mean rank), 1-based."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    sxx = sum((a - mx) ** 2 for a in xs)
    syy = sum((b - my) ** 2 for b in ys)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def spearman(xs, ys):
    return pearson(ranks(xs), ranks(ys))


def block_indices(n, block, rng):
    """One moving-block bootstrap resample of the indices 0..n-1 (n of them)."""
    out = []
    while len(out) < n:
        s = rng.randrange(0, max(1, n - block + 1))
        out.extend(range(s, min(n, s + block)))
    return out[:n]


def boot_ci(stat, n, b=B, block=BLOCK, seed=SEED, alpha=ALPHA):
    """(lo, hi) of stat(indices) over b block-bootstrap resamples, None values skipped; None with too few."""
    rng = random.Random(seed)
    vals = []
    for _ in range(b):
        v = stat(block_indices(n, block, rng))
        if v is not None:
            vals.append(v)
    if len(vals) < b // 2:
        return None
    vals.sort()
    lo = vals[int(alpha / 2 * (len(vals) - 1))]
    hi = vals[int((1 - alpha / 2) * (len(vals) - 1))]
    return lo, hi


def pair_stats(x, y, min_n=MIN_N, b=B):
    """x, y: {day: value}. {"n", "rho", "lo", "hi", "h1", "h2", "robust", "strong"}; rho None below min_n."""
    days = sorted(d for d in x if d in y and x[d] is not None and y[d] is not None)
    n = len(days)
    out = {"n": n, "rho": None, "robust": False}
    if n < min_n:
        return out
    xs, ys = [x[d] for d in days], [y[d] for d in days]
    rho = spearman(xs, ys)
    if rho is None:
        return out
    ci = boot_ci(lambda idx: spearman([xs[i] for i in idx], [ys[i] for i in idx]), n, b=b)
    half = n // 2
    h1, h2 = spearman(xs[:half], ys[:half]), spearman(xs[half:], ys[half:])
    out.update(rho=rho, lo=ci[0] if ci else None, hi=ci[1] if ci else None, h1=h1, h2=h2)
    stable = h1 is not None and h2 is not None and (h1 > 0) == (rho > 0) and (h2 > 0) == (rho > 0)
    excl = ci is not None and (ci[0] > 0 or ci[1] < 0)
    out["robust"] = bool(stable and excl)
    out["strong"] = bool(out["robust"] and abs(rho) >= 0.35)
    return out


def contrarian(inf, fwd, extreme=EXTREME, min_past=MIN_PAST, min_ext=MIN_EXTREME, b=B):
    """Do the days of extreme influencer optimism (top `extreme` of the mood's OWN past) precede weaker BTC 3-day
    returns than the other days? {"n_ext", "n_other", "diff" (mean ext - mean other), "lo", "hi", "robust"}."""
    days = sorted(d for d in inf if inf[d] is not None)
    tag = {}
    for i, d in enumerate(days):
        past = [inf[e] for e in days[:i]]
        if len(past) < min_past:
            continue
        past.sort()
        cut = past[min(len(past) - 1, int((1 - extreme) * len(past)))]
        tag[d] = inf[d] >= cut and inf[d] > 0
    pts = [(tag[d], fwd[d]) for d in sorted(tag) if fwd.get(d) is not None]
    ext = [v for t, v in pts if t]
    oth = [v for t, v in pts if not t]
    out = {"n_ext": len(ext), "n_other": len(oth), "diff": None, "robust": False}
    if len(ext) < min_ext or len(oth) < min_ext:
        return out
    out["diff"] = sum(ext) / len(ext) - sum(oth) / len(oth)

    def stat(idx):
        e = [pts[i][1] for i in idx if pts[i][0]]
        o = [pts[i][1] for i in idx if not pts[i][0]]
        if not e or not o:
            return None
        return sum(e) / len(e) - sum(o) / len(o)
    ci = boot_ci(stat, len(pts), b=b)
    if ci:
        out["lo"], out["hi"] = ci
        out["robust"] = ci[0] > 0 or ci[1] < 0
    return out


# ---------- series ------------------------------------------------------------------------------------------------------

def log_chg(s, lag=1):
    """{day: log(v[d] / v[d - lag days])} where both exist and are positive."""
    return {d: math.log(v / s[d - lag * D]) for d, v in s.items()
            if v and v > 0 and s.get(d - lag * D) and s[d - lag * D] > 0}


def fwd_log(s, k):
    return {d: math.log(s[d + k * D] / v) for d, v in s.items() if v and v > 0 and s.get(d + k * D)}


def fwd_mean_log(s, k):
    out = {}
    for d, v in s.items():
        nxt = [s.get(d + i * D) for i in range(1, k + 1)]
        if v and v > 0 and all(x and x > 0 for x in nxt):
            out[d] = math.log(sum(nxt) / k / v)
    return out


def diff_prev(s):
    """{day: v[d] - the previous reading} (FRED skips weekends: the previous available day)."""
    days = sorted(s)
    return {b: s[b] - s[a] for a, b in zip(days, days[1:]) if b - a <= 5 * D}


def mood_days(calls, outs, days, min_acc):
    """{day: net}, {day: weighted net} of the calls posted during each day (see the module text)."""
    from makroinf import index, mood
    cs = mood.Calls(calls)
    inf, inf_w = {}, {}
    for d in days:
        st = mood.sides(cs.window(d, d + D))
        bull = sum(1 for x in st.values() if x["s"] > 0)
        bear = sum(1 for x in st.values() if x["s"] < 0)
        if bull + bear < min_acc:
            continue
        inf[d] = (bull - bear) / len(st)
        acc = {h: a for h, (a, _n) in index.accuracy_at(outs, d).items()} if outs else {}
        w = mood.weights(st, acc, {})
        tot = sum(w.values())
        if tot > 0:
            inf_w[d] = sum(w[h] * x["s"] for h, x in st.items()) / tot
    return inf, inf_w


def load_influencers(now, days=DAYS, path=None):
    """(inf, inf_w, accounts tracked) from makroinf.db (read-only); empty without it."""
    try:
        from makroinf import index, mood, rules, store
        con = store.ro(path)
    except Exception:  # noqa: BLE001
        return {}, {}, 0
    if con is None:
        return {}, {}, 0
    try:
        calls = index.load_calls(con)
        outs = [dict(zip(("eid", "handle", "res", "w", "done_ts"), r)) for r in
                store.q(con, "SELECT eid, handle, res, w, done_ts FROM outcomes WHERE rules_v = ?",
                        (rules.RULES_VERSION,))]
    except sqlite3.Error:
        return {}, {}, 0
    finally:
        con.close()
    end = (int(now) - PUBLIC_DELAY_D * D) // D * D
    span = [end - k * D for k in range(days, 0, -1)]   # full days ending before `end`
    inf, inf_w = mood_days(calls, outs, span, mood.MOOD_RULES["min_accounts"])
    return inf, inf_w, len({c["handle"] for c in calls})


def load_market(now, path=None):
    """{"btc", "sol", "fng", "memevol"}: {day: value} from market.db (closes of finished days only)."""
    out = {"btc": {}, "sol": {}, "fng": {}, "memevol": {}}
    try:
        from market import store as mstore
        from market import trziste
        con = mstore.ro(path)
    except Exception:  # noqa: BLE001
        return out
    if con is None:
        return out
    today = int(now) // D * D
    since = today - (DAYS + 10) * D

    def q(sql):
        try:
            return con.execute(sql, (since, today)).fetchall()
        except sqlite3.Error:
            return []
    try:
        out["btc"] = {int(d): float(c) for d, c in q("SELECT day, close FROM trziste_btc WHERE day >= ? AND day < ?")
                      if c}
        out["sol"] = {int(d): float(c) for d, c in q("SELECT day, usd FROM price WHERE day >= ? AND day < ?") if c}
        out["fng"] = {int(d): float(v) for d, v in q("SELECT day, value FROM fng WHERE day >= ? AND day < ?")
                      if v is not None}
        try:
            out["memevol"] = {int(d): float(v) for d, v in trziste.meme_volume(con).items()
                              if since <= d < today and v}
        except sqlite3.Error:
            out["memevol"] = {}
    finally:
        con.close()
    return out


def _archive(con, key, pts):
    con.executemany("INSERT OR REPLACE INTO kor_d VALUES (?,?,?)",
                    [(int(d) // D * D, key, float(v)) for d, v in pts if v is not None])


def load_makro(con, now):
    """Archives today's makro_sit.db series into kor_d and returns the archive as {key: {day: value}}."""
    from makrosit import collect as C
    from makrosit import tumac
    con.executescript(SCHEMA)
    since = int(now) - 45 * D
    fh = C.latest(con, "okx_fhist")[1] or {}
    bf = C.latest(con, "povijest")[1] or {}
    fund = tumac.merge_daily((bf.get("bn_fund") or {}).get("BTC"),
                             C.daily_mean(C.field_series(con, "binance", ("funding", "BTC"), since)),
                             C.daily_mean(fh.get("BTC") or []))
    _archive(con, "fund", fund)
    okx = C.latest(con, "okx")[1] or {}
    bn = C.latest(con, "binance")[1] or {}
    _archive(con, "oi_okx", (okx.get("oi") or {}).get("BTC") or [])      # one exchange per key: a mix would fake
    _archive(con, "oi_bn", tumac.merge_daily((bf.get("bn_oi") or {}).get("BTC"), (bn.get("oi") or {}).get("BTC")))
    st = C.latest(con, "stable")[1] or {}
    _archive(con, "stable_lvl", st.get("total") or [])
    fr = C.latest(con, "fred")[1] or {}
    if fr.get("_dolar") == "eur":   # 6.12.: the ECB EUR/USD proxy (euros per dollar), its own key x 100 (a level near
        _archive(con, "dxy_eur_lvl", [(d, 100 * v) for d, v in fr.get("DTWEXBGS") or [] if v is not None])   # the index)
    else:
        _archive(con, "dxy_lvl", fr.get("DTWEXBGS") or [])
    cv = C.latest(con, "cg_vol")[1] or {}
    for ex in ("binance", "gdax", "okex", "bybit_spot"):
        _archive(con, f"cgvol:{ex}", cv.get(ex) or [])
    today = int(now) // D * D   # 17.12.: the total market value, finished days only (the 6-hourly /global readings)
    _archive(con, "mcap_lvl", [(d, v) for d, v in C.daily_mean(C.field_series(con, "cg_global", ("mcap",), since))
                               if d < today and v])
    con.commit()
    out = {}
    for d, k, v in con.execute("SELECT day, key, value FROM kor_d WHERE day >= ?", (int(now) - (DAYS + 10) * D,)):
        out.setdefault(k, {})[int(d)] = v
    return out


# ---------- 28.12.: the same rows from sources that may stand on a page ("korelacije" in izvori.json "novo") ------------------

NIZ = {"inf": ["x"], "inf_w": ["x"], "fng": ["altme"], "fund": ["hyperliquid"], "oi": ["hyperliquid"], "stable": ["coingecko"], "dxy": ["sluzbeno"], "exvol": ["coingecko"],
       "memevol": ["llama"], "liq": ["binance"], "btc": ["coingecko"], "sol": ["coingecko"], "tot": ["coingecko"]}
FUND_DOPUNA = "kor_fund_hl"


def dopuni_funding(con, now, net=None):
    """Once: Hyperliquid's hourly funding of the last DAYS days, 500 hours a request (9 requests), into kor_d."""
    con.executescript(SCHEMA)
    if con.execute("SELECT 1 FROM kv WHERE k=?", (FUND_DOPUNA,)).fetchone():
        return 0
    from makrosit import collect as C
    net = net or (lambda b: C._json(C.HL, body=b))
    od, kraj, sat, n = int(now) - DAYS * D, int(now) // D * D, {}, 0
    while od < kraj and n < 20:
        red = net({"type": "fundingHistory", "coin": "BTC", "startTime": od * 1000, "endTime": kraj * 1000})
        n += 1
        sat.update({int(x["time"]) // 3600000: float(x["fundingRate"]) for x in red})
        if len(red) < 500:                         # the last page
            break
        od = max(int(x["time"]) for x in red) // 1000 + 1
    dani = {}
    for h, v in sat.items():
        dani.setdefault(h // 24, []).append(8 * v)
    con.executemany("INSERT OR IGNORE INTO kor_d VALUES (?,?,?)", [(d * D, "fund_hl", sum(v) / len(v)) for d, v in dani.items() if len(v) >= 20])
    con.execute("INSERT OR REPLACE INTO kv VALUES (?, '1')", (FUND_DOPUNA,))
    con.commit()
    return n


def spremi_nove(con, now):
    """What the new rows are made of, archived every night whether they are shown or not, so that they are long enough on the day of the change."""
    from makrosit import collect as C, male
    con.executescript(SCHEMA)
    od, danas = int(now) - 45 * D, int(now) // D * D
    svi = C.daily_mean(C.field_series(con, "hyperliquid", ("BTC", "funding_h"), od))
    _archive(con, "fund_hl", [(d, 8 * v) for d, v in svi if d < danas])
    try:
        r = con.execute("SELECT ts, oi FROM okl WHERE coin='BTC' AND ex='hl' AND oi > 0 AND ts >= ?", (od,)).fetchall()
    except sqlite3.Error:                          # makrosit/oklade.py has not run yet
        r = []
    _archive(con, "oi_hl", [(d, v) for d, v in C.daily_mean(r) if d < danas])
    _archive(con, "stable2_lvl", (male.stabilne(con, now, DAYS + 10) or {}).get("total") or [])
    con.commit()


def nove(now, mk, arch, projekti_path=None):
    """(mk, arch) with the new rows in the places of the old ones. The pools go: their history was the other exchange's."""
    from market import cijene
    return ({**mk, "btc": dict(cijene.zatvaranja("btc", DAYS + 10, now, projekti_path)), "sol": dict(cijene.zatvaranja("sol", DAYS + 10, now, projekti_path))},
            {**arch, "fund": arch.get("fund_hl") or {}, "oi_okx": arch.get("oi_hl") or {}, "oi_bn": {}, "stable_lvl": arch.get("stable2_lvl") or {}})


def exchange_usd(arch, btc):
    """{day: summed spot volume USD} and {day: change (log) over the exchanges present on both days}."""
    exs = [k for k in arch if k.startswith("cgvol:")]
    usd = {}
    per = {}
    for k in exs:
        for d, v in arch[k].items():
            if btc.get(d):
                per.setdefault(d, {})[k] = v * btc[d]
    for d, x in per.items():
        usd[d] = sum(x.values())
    chg = {}
    for d, x in per.items():
        prev = per.get(d - D)
        if not prev:
            continue
        both = [k for k in x if k in prev and x[k] > 0 and prev[k] > 0]
        if both:
            chg[d] = math.log(sum(x[k] for k in both) / sum(prev[k] for k in both))
    return usd, chg


def m2_inf(inf, money):
    """The macro influencers' mean mood per month (months with M2_INF_DAYS days of mood) against the month's change of
    the US money supply: {"n" (months), "rho", "robust"}; rho only from M2_INF_MIN months on."""
    from makrosit import novac
    per = {}
    for d, v in inf.items():
        per.setdefault(novac.month0(d), []).append(v)
    mood = {m: sum(v) / len(v) for m, v in per.items() if len(v) >= M2_INF_DAYS}
    ch = novac.changes(money)
    ms = sorted(m for m in mood if m in ch)
    out = {"n": len(ms), "rho": None, "robust": False}
    if len(ms) >= M2_INF_MIN:
        p = pair_stats({m: mood[m] for m in ms}, {m: ch[m] for m in ms}, min_n=M2_INF_MIN)
        out.update(rho=p.get("rho"), robust=bool(p.get("robust")))
    return out


def build(now, mk, arch, inf, inf_w):
    """(features {row: {day: v}}, targets {col: {day: v}}, levels for the charts)."""
    btc, sol = mk["btc"], mk["sol"]
    ex_usd, ex_chg = exchange_usd(arch, btc)
    meme = mk["memevol"]
    rows = {"inf": inf, "inf_w": inf_w, "fng": mk["fng"], "fund": arch.get("fund") or {},
            "oi": max((log_chg(arch.get("oi_okx") or {}), log_chg(arch.get("oi_bn") or {})), key=len), "stable": log_chg(arch.get("stable_lvl") or {}),
            "dxy": {**diff_prev(arch.get("dxy_eur_lvl") or {}), **diff_prev(arch.get("dxy_lvl") or {})}, "exvol": ex_chg, "memevol": log_chg(meme)}
    tot = arch.get("mcap_lvl") or {}
    cols = {"btc0": log_chg(btc), "btc_p3": log_chg(btc, 3), "btc_f3": fwd_log(btc, 3), "sol_f3": fwd_log(sol, 3),
            "tot0": log_chg(tot), "tot_f3": fwd_log(tot, 3),
            "exvol0": ex_chg, "memevol0": log_chg(meme), "memevol_f3": fwd_mean_log(meme, 3)}
    return rows, cols, {"btc": btc, "ex_usd": ex_usd, "meme": meme}


def conclusions(pairs, contra):
    """[{"key": "row|col" or "contra", "sign": +1/-1, "n", "strong"}]: the robust pairs in a fixed order of interest
    (the influencers first), at most 5."""
    order = [("inf", "btc_f3"), ("inf", "btc_p3"), ("inf", "btc0"), ("inf", "tot_f3"), ("inf", "tot0"),
             ("inf", "memevol0"), ("inf", "exvol0"),
             ("inf", "sol_f3"), ("inf_w", "btc_f3"), ("exvol", "memevol0"), ("fng", "btc_f3"), ("fund", "btc_f3"),
             ("inf", "memevol_f3"), ("memevol", "btc0"), ("fng", "memevol_f3"), ("stable", "btc_f3"),
             ("dxy", "btc0"), ("oi", "btc0")]
    out = []
    if contra.get("robust") and contra.get("diff") is not None:
        out.append({"key": "contra", "sign": 1 if contra["diff"] > 0 else -1, "n": contra["n_ext"] + contra["n_other"],
                    "strong": False})
    for r, c in order:
        p = pairs.get(f"{r}|{c}") or {}
        if p.get("robust"):
            if r == "inf_w" and (pairs.get(f"inf|{c}") or {}).get("robust"):
                continue   # the same finding twice
            out.append({"key": f"{r}|{c}", "sign": 1 if p["rho"] > 0 else -1, "n": p["n"], "strong": p["strong"]})
    for k, p in sorted(pairs.items(), key=lambda kv: -abs(kv[1].get("rho") or 0)):
        if p.get("robust") and not any(o["key"] == k for o in out):
            out.append({"key": k, "sign": 1 if p["rho"] > 0 else -1, "n": p["n"], "strong": p["strong"]})
    return out[:5]


def analyse(rows, cols, b=B):
    pairs = {}
    for r in ROWS:
        for c in COLS:
            if (r, c) in SAME:
                continue
            p = pair_stats(rows.get(r) or {}, cols.get(c) or {}, b=b)
            pairs[f"{r}|{c}"] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in p.items()}
    contra = contrarian(rows.get("inf") or {}, cols.get("btc_f3") or {}, b=b)
    return pairs, contra


def compute(now, con, market_path=None, makroinf_path=None, b=B):
    """The nightly run: the stored result (see the module text)."""
    t0 = time.time()
    now = int(now)
    from makrosit import izvori
    novo = izvori.novo("korelacije")
    mk = load_market(now, market_path)
    if izvori.dohvat(("hyperliquid",)):
        try:
            dopuni_funding(con, now)
        except Exception as e:  # noqa: BLE001 - the next night asks again
            print(f"korelacije: funding: {type(e).__name__}", flush=True)
    spremi_nove(con, now)
    arch = load_makro(con, now)
    if novo:
        mk, arch = nove(now, mk, arch)
    inf, inf_w, n_acc = load_influencers(now, path=makroinf_path)
    rows, cols, lv = build(now, mk, arch, inf, inf_w)
    pairs, contra = analyse(rows, cols, b=b)
    since = now // D * D - 90 * D
    end_inf = (now - PUBLIC_DELAY_D * D) // D * D
    chart_inf = [(d, inf[d], lv["btc"].get(d)) for d in sorted(inf) if d >= since and d < end_inf]
    vd = sorted(d for d in lv["meme"] if d in lv["ex_usd"] and d >= since)
    chart_vol = [(d, lv["meme"][d], lv["ex_usd"][d]) for d in vd]
    return {"pairs": pairs, "contra": {k: (round(v, 5) if isinstance(v, float) else v) for k, v in contra.items()},
            "concl": conclusions(pairs, contra), "n": {k: len(v) for k, v in rows.items()},
            "n_cols": {k: len(v) for k, v in cols.items()}, "inf_days": len(inf), "inf_accounts": n_acc,
            "inf_last": max(inf) if inf else None, "chart_inf": chart_inf, "chart_vol": chart_vol,
            "btc_chart": [(d, v) for d, v in sorted(lv["btc"].items()) if d >= since],
            "m2_inf": m2_inf(inf, _money(con)), "secs": round(time.time() - t0, 1), **({"_niz": NIZ} if novo else {})}


def _money(con):
    """{month: US M2} of the newest money supply reading (makrosit/novac.py), {} without one."""
    from makrosit import collect as C
    row = C.latest(con, "novac")[1] or {}
    return {int(m): v for m, v in row.get("m2") or []}
