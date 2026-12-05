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
"""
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
           "kraken": "Kraken"}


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


def src_zidovi(now):
    books, errs = {}, []
    for ex, url in URLS.items():
        try:
            books[ex] = parse_book(ex, C._json(url))
        except Exception as e:  # noqa: BLE001 - one exchange failing leaves the others
            errs.append(f"{ex} {C._err(e)}")
    out = walls(books)
    if not out:
        raise ValueError("; ".join(errs)[:100] or "prazne knjige")
    if errs:
        out["_errs"] = errs
    return out
