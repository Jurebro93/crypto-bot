"""SOL order-book walls (5.12.2026., vlasnik, "inspirirano liquidate.fun"): the biggest resting buy and sell orders
for SOL on the large exchanges, summed by price level, within +-RANGE of the price.

One hourly snapshot of the public order books (free, keyless; 5 requests an hour):
  binance      data-api.binance.vision /api/v3/depth SOLUSDT limit 5000 (spot; weight 250 of 6000 a minute)
  binance_f    fapi.binance.com /fapi/v1/depth SOLUSDT limit 1000 (futures; blocked from the US, works from the EU)
  okx          /api/v5/market/books-full SOL-USDT sz 5000
  coinbase     /products/SOL-USD/book?level=2 (the whole aggregated book, ~300 KB)
  kraken       /0/public/Depth SOLUSD count 500
Each book is turned into (price, USD) levels; the levels of every exchange are summed into price bins (a round step
near BIN_SHARE of the price), and the bins with the most USD on each side are the "walls". The snapshot stores only
the walls (top N_WALLS per side with the exchange holding most of each), the depth within +-2 % and +-5 % per side,
the mid price and how far each exchange's book reached: never the raw books.

Walls can be pulled at any moment (spoofing) and are not guaranteed support or resistance: the page says so.

25.12.: the same answers also give the balance of the orders near the price, per exchange: USD of buy and sell orders within
1 % and 2 % of that exchange's OWN mid price, one row each in si_ob (makrosit/signali.SCHEMA, never pruned). Old order
books do not exist, so what it means for the price can only be measured once enough hours are collected. One more request,
Hyperliquid's perpetual: it returns 20 price levels a side, so it is asked for rounded levels that reach far enough (2 % up
to about 100 $, 1 % up to about 200 $). It is not part of the walls. A band the book did not reach on both sides is
not stored. ANALYSIS ONLY: nothing that trades reads this.
"""
import json
import math

from makrosit import collect as C

RANGE = 0.10
BIN_SHARE = 0.004
N_WALLS = 6
URLS = {
    "binance": "https://data-api.binance.vision/api/v3/depth?symbol=SOLUSDT&limit=5000",
    "binance_f": "https://fapi.binance.com/fapi/v1/depth?symbol=SOLUSDT&limit=1000",
    "okx": "https://www.okx.com/api/v5/market/books-full?instId=SOL-USDT&sz=5000",
    "coinbase": "https://api.exchange.coinbase.com/products/SOL-USD/book?level=2",
    "kraken": "https://api.kraken.com/0/public/Depth?pair=SOLUSD&count=500",
}
EX_NAME = {"binance": "Binance", "binance_f": "Binance Futures", "okx": "OKX", "coinbase": "Coinbase",
           "kraken": "Kraken", "hyperliquid": "Hyperliquid"}
BANDS = (1, 2)         # % from the mid price
SHOWN = ("binance", "okx", "hyperliquid")     # side by side on the page, never added up


def _levels(rows):
    out = []
    for r in rows or []:
        if isinstance(r, (list, tuple)) and len(r) >= 2:
            p, q = C._f(r[0]), C._f(r[1])
            if p and q and p > 0 and q > 0:
                out.append((p, q))
    return out


def parse_book(ex, d):
    """(bids, asks) as [(price, size in SOL)] of one exchange's answer."""
    if ex == "okx":
        if str((d or {}).get("code")) != "0":
            raise ValueError(f"OKX code {(d or {}).get('code')}")
        b = ((d.get("data") or [{}])[0]) or {}
        return _levels(b.get("bids")), _levels(b.get("asks"))
    if ex == "kraken":
        if (d or {}).get("error"):
            raise ValueError("Kraken greška")
        res = (d.get("result") or {})
        b = next(iter(res.values()), {}) if res else {}
        return _levels(b.get("bids")), _levels(b.get("asks"))
    return _levels((d or {}).get("bids")), _levels((d or {}).get("asks"))


def nice_step(x):
    """A round price step near x (1, 2, 2.5 or 5 x a power of ten)."""
    if x <= 0:
        return 1.0
    e = 10 ** math.floor(math.log10(x))
    for m in (1, 2, 2.5, 5, 10):
        if x <= m * e * 1.25:
            return m * e
    return 10 * e


def walls(books, rng=RANGE, n=N_WALLS):
    """books: {ex: (bids, asks)}. The summary dict (see the module text), None without any usable book."""
    mids = []
    for bids, asks in books.values():
        if bids and asks:
            bb, ba = max(p for p, _q in bids), min(p for p, _q in asks)
            if 0 < bb < ba:
                mids.append((bb + ba) / 2)
    if not mids:
        return None
    mids.sort()
    mid = mids[len(mids) // 2]
    step = nice_step(mid * BIN_SHARE)
    lo, hi = mid * (1 - rng), mid * (1 + rng)
    bins = {"bid": {}, "ask": {}}
    depth = {"bid": {"2": 0.0, "5": 0.0}, "ask": {"2": 0.0, "5": 0.0}}
    reach = {}
    for ex, (bids, asks) in books.items():
        r = {}
        for side, lv in (("bid", bids), ("ask", asks)):
            if not lv:
                continue
            far = min(p for p, _q in lv) if side == "bid" else max(p for p, _q in lv)
            r[side] = abs(far / mid - 1)
            for p, q in lv:
                if side == "bid" and not (lo <= p < mid) or side == "ask" and not (mid < p <= hi):
                    continue
                usd = p * q
                d = abs(p / mid - 1)
                for k, lim in (("2", 0.02), ("5", 0.05)):
                    if d <= lim:
                        depth[side][k] += usd
                key = round(math.floor(p / step) * step + step / 2, 10) if side == "bid" else \
                    round(math.ceil(p / step) * step - step / 2, 10)
                x = bins[side].setdefault(key, {"usd": 0.0, "ex": {}})
                x["usd"] += usd
                x["ex"][ex] = x["ex"].get(ex, 0.0) + usd
        if r:
            reach[ex] = r
    out = {"mid": mid, "step": step, "depth": depth, "reach": reach, "ex": sorted(reach)}
    for side in ("bid", "ask"):
        top = sorted(bins[side].items(), key=lambda kv: -kv[1]["usd"])[:n]
        out[side] = [{"px": px, "usd": x["usd"], "dist": px / mid - 1,
                      "top_ex": max(x["ex"].items(), key=lambda kv: kv[1])[0],
                      "share": max(x["ex"].values()) / x["usd"]} for px, x in top]
    return out


def balance(bids, asks, band):
    """(USD of buy orders, USD of sell orders, mid) within band % of the book's own mid price; None when the book is
    empty, crossed or does not reach that far on both sides."""
    if not bids or not asks:
        return None
    bb, ba = max(p for p, _q in bids), min(p for p, _q in asks)
    mid = (bb + ba) / 2
    lo, hi = mid * (1 - band / 100), mid * (1 + band / 100)
    if bb >= ba or min(p for p, _q in bids) > lo or max(p for p, _q in asks) < hi:
        return None
    return sum(p * q for p, q in bids if p >= lo), sum(p * q for p, q in asks if p <= hi), mid


def hl_book(mid):
    """Hyperliquid's SOL book in rounded price levels (see the module text)."""
    d = C._json(C.HL, body={"type": "l2Book", "coin": "SOL", "nSigFigs": 3 if mid < 100 else 4})
    b, a = d["levels"]
    return tuple(_levels([(x.get("px"), x.get("sz")) for x in side]) for side in (b, a))


def _old_rows(con):
    """Once: the summed 2 % depth of the readings made before si_ob existed (ex "all5"); they are cleared after 40 days."""
    if con.execute("SELECT 1 FROM kv WHERE k='si_ob_old'").fetchone():
        return
    for ts, data in con.execute("SELECT ts, data FROM snap WHERE src='zidovi' AND ok=1").fetchall():
        try:
            d = json.loads(data)
            row = (ts, "all5", 2, d["depth"]["bid"]["2"], d["depth"]["ask"]["2"], d["mid"])
        except (ValueError, TypeError, KeyError):
            continue
        con.execute("INSERT OR IGNORE INTO si_ob VALUES (?,?,?,?,?,?)", row)
    con.execute("INSERT OR REPLACE INTO kv VALUES ('si_ob_old','1')")


def save_balance(con, now, books):
    _old_rows(con)
    for ex, (bids, asks) in books.items():
        for band in BANDS:
            x = balance(bids, asks, band)
            if x:
                con.execute("INSERT OR REPLACE INTO si_ob VALUES (?,?,?,?,?,?)", (int(now), ex, band, *x))
    con.commit()


def stored_balance(con):
    """The newest reading of the shown exchanges within 1 %: {"ts", "since", "ex": {ex: (buy USD, sell USD)}} or None."""
    q = f"FROM si_ob WHERE band=1 AND ex IN ({','.join('?' * len(SHOWN))})"
    since, ts = con.execute(f"SELECT MIN(ts), MAX(ts) {q}", SHOWN).fetchone()
    if ts is None:
        return None
    got = {ex: (b, a) for ex, b, a in con.execute(f"SELECT ex, bid, ask {q} AND ts=?", (*SHOWN, ts))}
    return {"ts": ts, "since": since, "ex": {ex: got[ex] for ex in SHOWN if ex in got}}


def src_zidovi(now, con=None):
    from makrosit import izvori
    books, errs = {}, []
    for ex, url in URLS.items():
        if not izvori.dohvat((izvori.BURZE[ex],)):
            continue
        try:
            books[ex] = parse_book(ex, C._json(url))
        except Exception as e:  # noqa: BLE001 - one exchange failing leaves the others
            errs.append(f"{ex} {C._err(e)}")
    out = walls(books)
    if not out:
        raise ValueError("; ".join(errs)[:100] or "prazne knjige")
    if con is not None:
        try:
            if izvori.dohvat(("hyperliquid",)):
                books["hyperliquid"] = hl_book(out["mid"])
        except Exception as e:  # noqa: BLE001
            errs.append(f"hyperliquid {C._err(e)}")
        try:
            save_balance(con, now, books)
        except Exception as e:  # noqa: BLE001 - the walls are this source's core
            errs.append(f"si_ob {C._err(e)}")
    if errs:
        out["_errs"] = errs
    return out
