"""The 30 largest coins on the public macro page (25.12.2026., vlasnik): direction, strength against Bitcoin, who starts
the spot trades, funding, and what memecoins did after a strong move of the coin.

Source "top30" of the hourly macro pass (makrosit/collect.SOURCES). Most passes ask nothing. A day costs 2 requests for
the list (Binance's price list, one CoinGecko call) and one per coin for the daily candle that finished at 00:00 UTC, so
about 33; the first load is spread over passes (makrosit/signali.FIRST_MAX). The candles and signs go into the tables of
makrosit/signali.py (si_k, si_s) through the same code. Funding is taken from the Hyperliquid answer the same pass has
already received (collect.HL_ALL): no request of its own.

The list, once a UTC day (`eligible`, `choose`):
  1. coins by market value (CoinGecko), largest first
  2. without anything whose price stands still or follows something else: stablecoins, funds, gold, wrapped, staked or
     bridged copies (by name, or by a price that hardly moved in 7, 30 and 200 days)
  3. only with a USDT pair on Binance spot at the same price: other coins have no free candles that say who started the
     trades. The page names those it leaves out
  4. the first 30, where a coin already in the list counts as EDGE places larger, so the edge does not flicker
A list that could not be read leaves yesterday's; CoinGecko is asked at most once a UTC day, also after a failure.
A pair that stopped trading keeps its last price in Binance's list. It is known only by asking (`_stopped`): Binance answers,
Bitcoin has new candles, this coin has none for days. Old stored candles alone say nothing: only coins in the list are read,
so a coin that left it, and every coin after an outage, has old ones.

kv: top_lista (the list), top_dan (the day CoinGecko was asked), top_fund (funding, last 24 passes), top_stanje (the page),
top_stop ({coin: when its pair was found stopped}).
What followed strong moves is measured by hand (makrosit/top30povijest.py) into top30_povijest.json; here it is only read.

ANALYSIS ONLY: nothing that trades reads this.
"""
import json
import os
import re

from makrosit import signali as S
from makrosit import znacajke as Z

H, D = 3600, 86400
N, EDGE = 30, 5
FRAME = {"1d": D}
SPANS = (7, 30, 90)
SAME = 0.05            # the pair's price may differ this much from CoinGecko's: else it is another coin or a stopped pair
FUND_N, FUND_MIN = 24, 12
FULL = 0.8             # share of the coins that must have the newest candle before the page moves to it
OLD = 2 * D            # a state older than this is not shown
STOPPED, RETRY = 4 * D, 30 * D     # no candle for this long though Binance answers: the pair stopped; asked again after RETRY
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "top30_povijest.json")
CG = ("/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=120&page=1"
      "&price_change_percentage=7d,30d,200d")
COPY = re.compile(r"\b(gold|fund|wrapped|(re)?staked|staking|bridged|treasury|t-bills?|bond|heloc|tokenized)\b"
                  r"|\beur|usd|dollar|stables", re.I)
_HIST = {"v": None}


def history(mjesto=None):
    """What memecoins did after strong moves, {} without the file."""
    if _HIST["v"] is None:
        try:
            with open(OUT) as f:
                _HIST["v"] = json.load(f)
        except (OSError, ValueError):
            _HIST["v"] = {}
    from makrosit import izvori
    return izvori.datoteka("top30_povijest.json", _HIST["v"], mjesto)


# ---------- the list ---------------------------------------------------------------------------------------------------

def _still(x):
    """The price hardly moved: a stablecoin or a fund, whatever its name."""
    ch = [x.get(f"price_change_percentage_{k}_in_currency") for k in ("7d", "30d", "200d")]
    return ch[0] is not None and ch[1] is not None and abs(ch[0]) < 1.5 and abs(ch[1]) < 1 and abs(ch[2] or 0) < 3.5


def eligible(rows, prices):
    """(coins that may be in the list, symbols without good free data), both by market value. rows: CoinGecko
    /coins/markets; prices: {Binance pair: last price}."""
    good, missing, seen = [], [], set()
    for x in rows:
        s, px, mc = str(x.get("symbol") or "").upper(), x.get("current_price"), x.get("market_cap")
        name = str(x.get("name") or "")
        if not re.fullmatch(r"\w{1,20}", s) or not px or not mc or s in seen or COPY.search(f"{name} {s}") or _still(x):
            continue
        seen.add(s)
        p = prices.get(s + "USDT")
        if p and abs(p / px - 1) <= SAME:
            good.append({"s": s, "id": str(x.get("id")), "name": re.sub(r"\s*\(.*", "", name)[:40] or s, "mc": mc})
        else:
            missing.append({"s": s, "mc": mc})
    good.sort(key=lambda c: -c["mc"])
    return good, missing


def choose(good, old=(), n=N):
    """The first n; a coin of the old list (ids) counts as EDGE places larger."""
    at = {c["id"]: i - (EDGE + 0.5 if c["id"] in old else 0) for i, c in enumerate(good)}
    keep = {c["id"] for c in sorted(good, key=lambda c: at[c["id"]])[:n]}
    return [c for c in good if c["id"] in keep]


def _put(con, k, v):
    con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v, separators=(",", ":"), ensure_ascii=False)))
    con.commit()


def _load(con, k):
    v = S._get(con, k)
    return json.loads(v) if v else None


def _list(con, now):
    """(today's list or the last one, requests, error)."""
    from makrosit import collect as C
    old, day = _load(con, "top_lista"), now // D
    if _load(con, "top_dan") == day:
        return old, 0, None
    n = 1
    try:
        prices = {x["symbol"]: float(x["price"]) for x in C._json(f"{C.BNS}/ticker/price")}
        _put(con, "top_dan", day)          # before the call: a failed one is not repeated the same day
        n = 2
        good, missing = eligible(C.cg(CG), prices)
        stop = _load(con, "top_stop") or {}
        dead = [c for c in good if now - stop.get(c["s"], 0) < RETRY]
        good = [c for c in good if c not in dead]
        if len(good) < N or good[0]["s"] != "BTC":
            raise ValueError(f"only {len(good)} coins")
        got = choose(good, {c["id"] for c in (old or {}).get("rows") or []})
        out = {"ts": now, "rows": got,
               "out": [c["s"] for c in sorted(missing + dead, key=lambda c: -c["mc"]) if c["mc"] > got[-1]["mc"]]}
        _put(con, "top_lista", out)
        return out, n, None
    except Exception as e:  # noqa: BLE001 - yesterday's list stays
        return old, n, f"list {C._err(e)}"


def _stopped(con, now, empty):
    """Remember the coins of `empty` (asked, no new candle) whose pair no longer trades."""
    last = {s: con.execute("SELECT MAX(ts) FROM si_k WHERE sym=? AND tf='1d'", (s,)).fetchone()[0] for s in {*empty, "BTC"}}
    if (last["BTC"] or 0) < now - 2 * D:       # Bitcoin has none either: the exchange, not the coin
        return
    new = {s: now for s in empty if last[s] and last[s] < now - STOPPED}
    if new:
        _put(con, "top_stop", {**(_load(con, "top_stop") or {}), **new})


# ---------- numbers ----------------------------------------------------------------------------------------------------

def _funding(con, now, rows, cijena=None, kljuc="top_fund"):
    """{coin: mean funding of a day} over the last passes, from the answer the source "hyperliquid" got in this pass."""
    from makrosit import collect as C
    hist = [x for x in _load(con, kljuc) or [] if now - 26 * H < x[0] < now]
    if C.HL_ALL.get("ts") == now:
        f, one = C.HL_ALL["f"], {}
        for c in rows:
            for name, k in ((c["s"], 1), ("k" + c["s"], 1000)):
                v, mark = f.get(name) or (None, None)
                last = (cijena.get(c["s"], 0),) if cijena is not None else \
                    con.execute("SELECT c FROM si_k WHERE sym=? AND tf='1d' ORDER BY ts DESC LIMIT 1", (c["s"],)).fetchone()
                if v is not None and mark and last and last[0] and 0.5 < mark / k / last[0] < 2:       # the same coin
                    one[c["s"]] = v
        hist = (hist + [[now, one]])[-FUND_N:]
        _put(con, kljuc, hist)
    out = {}
    for c in rows:
        xs = [x[1][c["s"]] for x in hist if c["s"] in x[1]]
        if len(xs) >= FUND_MIN:
            out[c["s"]] = sum(xs) / len(xs) * 24
    return out


def _change(px, at, days):
    a, b = px.get(at - D), px.get(at - D - days * D)      # a candle is stored under its opening
    return a / b - 1 if a and b else None


def coin(rows, btc, at):
    """One coin's numbers at the close `at`; btc: {opening: close} of Bitcoin. None without that day's candle."""
    if not rows or rows[-1][0] + D != at:
        return None
    px = {r[0]: r[4] for r in rows}
    ch = {k: _change(px, at, k) for k in SPANS}
    base = {k: _change(btc, at, k) for k in SPANS}
    c = [r[4] for r in rows]
    return {"side": Z.mean_side(c, len(c) - 1), "ch": [ch[k] for k in SPANS],
            "rel": [(1 + ch[k]) / (1 + base[k]) - 1 if ch[k] is not None and base[k] is not None else None for k in SPANS],
            "net": Z.taker_net([r for r in rows if r[0] >= at - 7 * D])}


def state(con, now, lst):
    """What the page needs, from stored rows only; None before Bitcoin has candles."""
    rows = {c["s"]: S._candles(con, c["s"], "1d") for c in lst["rows"]}
    if not rows.get("BTC"):
        return None
    at = rows["BTC"][-1][0] + D
    btc, fund, out = {r[0]: r[4] for r in rows["BTC"]}, _funding(con, now, lst["rows"]), []
    for c in lst["rows"]:
        s = c["s"]
        v = coin(rows[s], btc, at)
        if v:
            v["sig"] = [[k, t] for k, t in con.execute("SELECT kind, ts FROM si_s WHERE sym=? AND tf='1d' AND ts>? "
                                                       "ORDER BY ts DESC", (s, now - S.AHEAD["1d"]))]
            v["fund"] = fund.get(s)
        out.append({"s": s, "id": c.get("id"), "name": c["name"], **(v or {"none": 1})})
    return {"ts": now, "at": at, "list": lst["ts"], "coins": out, "out": lst["out"]}


def src_top30(now, con):
    lst, req, err = _list(con, now)
    if not lst:
        raise ValueError(err or "no list yet")
    pairs = [(c["s"], c["s"] + "USDT") for c in lst["rows"]]
    empty = set()
    asked, good, errs = S._fetch(con, now, pairs, FRAME, empty)
    _stopped(con, now, empty)
    new = S._find(con, pairs, FRAME)
    st = state(con, now, lst)
    if st and sum("none" not in c for c in st["coins"]) >= FULL * len(st["coins"]):     # else the last full one stays
        _put(con, "top_stanje", st)
    if asked > 1 and errs and not good:
        raise ValueError("; ".join(errs)[:100])
    out = {"req": req + asked, "new": new, "coins": len(pairs)}
    errs = [err] * bool(err) + errs
    if errs:
        out["_errs"] = errs[:10]
    return out


def stored(con, now):
    """The state for the page; None while the first load runs and when it is old."""
    st = _load(con, "top_stanje")
    return st if st and now - st["at"] < OLD else None
